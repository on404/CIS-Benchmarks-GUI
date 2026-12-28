"""Run one script and turn its output into results. No window code here: the app reads the events from a queue."""
import datetime
import os
import queue
import re
import shlex
import subprocess
import threading

from . import auditscript, catalog, reports, system, trust

HERE = os.path.dirname(os.path.abspath(__file__))
AUDIT, PREVIEW, APPLY, UNDO_LIST, UNDO = 'audit', 'preview', 'apply', 'undo-list', 'undo'
TESTS, DELETE, STEPS = 'tests', 'delete', 'steps'      # tests from the benchmark text, delete a backup, audit steps a person runs

SHELL_LINE = re.compile(r'^\[(pass|fail|manual|done|failed)\] (\S+) (.*)$')
WARNING_LINE = re.compile(r'^WARNING: (\S+) (?:not changed|not run|failed): (.*)$')
PROGRESS_LINE = re.compile(r'^@@ (-?\d+) (.*)$')
REPORT_LINE = re.compile(r'\bReport: (.+\.csv)$')
BACKUP_LINE = re.compile(r'(?:\bBackup: |^Old values are saved in )(.+)$')
SUDO_PROMPT = re.compile(r'^\[sudo[^\]]*\][^:]*: ?')     # sudo prints it in front of the first line
ESCAPES = re.compile(r'\x1b\[[0-9;?]*[A-Za-z]|\r')


class Plan:
    """What to run: a script, an action and its options"""

    def __init__(self, script, action, only=(), profile='', force=False, backup=True, backup_paths=(), undo_from='', admin=False,
                 skip=(), path='', tests=None):
        self.script = script
        self.action = action
        self.only = list(only)              # numbers; empty means every setting (audit) or every ready one (apply)
        self.profile = profile
        self.force = force
        self.backup = backup
        self.backup_paths = list(backup_paths)
        self.undo_from = undo_from          # a backup folder (shell) or file (Windows)
        self.admin = admin                  # shell scripts only: start it with sudo or pkexec
        self.skip = [] if only else list(skip)      # accepted settings, which Apply leaves alone
        self.path = path or script.path     # the script, or a copy with values filled in; for TESTS and STEPS the file to run
        self.tests = tests or {}            # {number: kind} for TESTS

    def scope(self):
        """The settings this run will report on"""
        if self.action == TESTS:
            return [s for s in self.script.settings if s.number in self.tests]
        if self.only:
            wanted = set(self.only)
            return [s for s in self.script.settings if s.number in wanted]
        out = self.script.settings
        if self.script.kind == catalog.SHELL:
            out = [s for s in out if s.role in ('all', self.profile)]
        if self.action == APPLY:
            out = [s for s in out if s.state == 'ready' and s.number not in self.skip]
        return out

    def options(self):
        """The options for the script itself, as in the README of the benchmarks repo"""
        if self.script.kind == catalog.SHELL:
            if self.action in (UNDO, UNDO_LIST):
                return ['--undo', self.undo_from] + (['--apply'] if self.action == UNDO else [])
            out = [{AUDIT: '--check', APPLY: '--apply', PREVIEW: '--show'}[self.action]]
            out += ['--profile', self.profile] if self.profile else []
            for number in self.only:
                out += ['--only', number]
            if self.action == APPLY:
                for number in self.skip:
                    out += ['--skip', number]
            out += ['--force'] if self.force else []
            if self.action == APPLY:
                out += [] if self.backup else ['--no-backup']
                for path in self.backup_paths:
                    out += ['--backup-path', path]
            return out
        out = []
        if self.script.kind == catalog.APP:
            out.append('-Apply')
        elif self.action == AUDIT:
            out.append('-Audit')
        elif self.action in (UNDO, UNDO_LIST):
            out += ['-Undo', self.undo_from]
        out += ['-Only', ','.join(self.only)] if self.only else []
        out += ['-WhatIf'] if self.action in (PREVIEW, UNDO_LIST) else []
        out += ['-Force'] if self.force else []
        out += ['-NoBackup'] if self.action == APPLY and not self.backup and self.script.kind == catalog.REGISTRY else []
        return out

    def typed(self):
        """The same run as a command to type in a terminal"""
        if self.action in (TESTS, STEPS):
            return ('sudo ' if self.admin else '') + 'bash ' + shlex.quote(self.path)
        if self.action == DELETE:
            return 'sudo rm -rf ' + shlex.quote(self.undo_from)
        if self.script.kind == catalog.SHELL:
            root = 'sudo ' if self.script.need_root and self.action in (APPLY, UNDO, UNDO_LIST) or self.admin else ''
            return root + ' '.join(shlex.quote(x) for x in [self.path] + self.options())

        def quote(x):
            return x if re.match(r'^[-\w.,:\\/]+$', x) else "'%s'" % x.replace("'", "''")
        if self.script.kind == catalog.APP:     # in the window that is already connected
            return ' '.join(['&'] + ["'%s'" % self.path.replace("'", "''")] + [quote(x) for x in self.options()])
        return ' '.join(['powershell', '-ExecutionPolicy', 'Bypass', '-File', '"%s"' % self.path] +
                        ['"%s"' % x if ' ' in x else x for x in self.options()])

    def command(self, folder):
        """The command the app starts"""
        helper = ['/bin/sh', os.path.join(HERE, 'run_script.sh'), folder]
        if self.action == DELETE:
            return helper + ['/bin/sh', os.path.join(HERE, 'delete_backup.sh'), self.undo_from]
        if self.action in (TESTS, STEPS):
            return helper + [system.find_bash(), self.path]
        if self.script.kind == catalog.SHELL:
            return helper + [system.find_bash(), self.path] + self.options()
        out = [system.find_powershell(), '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-File',
               os.path.join(HERE, 'run_script.ps1'), '-Script', self.path, '-Folder', folder, '-Action', self.action]
        out += ['-Only', ','.join(self.only)] if self.only else []
        out += ['-Backup', self.undo_from] if self.undo_from else []
        out += ['-Force'] if self.force else []
        out += ['-NoBackup'] if self.action == APPLY and not self.backup and self.script.kind == catalog.REGISTRY else []
        out += ['-App'] if self.script.kind == catalog.APP else []
        return out


class Outcome:
    def __init__(self):
        self.code = None
        self.summary = ''           # the last line the script printed
        self.report = ''            # path of the CSV report
        self.backup = ''            # path of the backup
        self.stopped = False        # the user pressed Stop
        self.refused = ''           # administrator rights were not given: 'cancelled' or 'no window'
        self.error = ''
        self.output = []            # of STEPS


class Run:
    """One running script. Events: ('line', text), ('progress', done, total, text), ('result', number, result, detail),
    ('end', outcome)"""

    def __init__(self, plan, folder, password=None, how=None):
        if plan.path == plan.script.path and plan.action not in (TESTS, STEPS, DELETE):
            trust.check(plan.path)          # a copy was checked when it was made
        self.plan = plan
        self.folder = folder
        self.events = queue.Queue()
        self.outcome = Outcome()
        self.how = how                      # None, 'sudo', 'password' or 'pkexec'
        self.titles = {s.number: s.title for s in plan.script.settings}
        self.total = max(1, len(plan.scope()))
        self.done = 0
        self.lines = 0
        self.results = {}                   # of TESTS
        self._write = threading.Lock()
        prefix = {None: [], 'sudo': ['sudo', '-n'], 'password': ['sudo', '-S'], 'pkexec': ['pkexec']}[how]
        extra = {'env': dict(os.environ, SUDO_PROMPT='[sudo] password: ')} if how == 'password' else {}
        if system.WINDOWS:
            extra['creationflags'] = 0x08000000     # CREATE_NO_WINDOW
        self.process = subprocess.Popen(prefix + plan.command(folder), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        stderr=subprocess.STDOUT, cwd=folder, **extra)
        if how == 'password':
            self._send(password)
        elif system.WINDOWS:
            self.process.stdin.close()
        threading.Thread(target=self._read, daemon=True).start()

    def _send(self, text):
        with self._write:
            try:
                self.process.stdin.write(text.encode() + b'\n')
                self.process.stdin.flush()
            except (OSError, ValueError):
                pass        # it has already ended

    def stop(self):
        """Shell scripts end after the setting they are at, and write their undo list. The Windows scripts save each old
        value before they change it, so they can be ended at any moment."""
        self.outcome.stopped = True
        if self.plan.script.kind == catalog.SHELL:
            self._send('stop')
        else:
            self.process.kill()

    def _read(self):
        for raw in self.process.stdout:
            line = ESCAPES.sub('', raw.decode('utf-8', 'replace')).rstrip('\n')
            if self.how == 'password' and not self.lines:
                line = SUDO_PROMPT.sub('', line)
            self._line(line)
        self.outcome.code = self.process.wait()
        try:
            self.process.stdin.close()
        except OSError:
            pass
        if self.results:
            path = os.path.join(self.folder, '%s-extra-%s.csv' % (self.plan.script.name, reports.stamp(datetime.datetime.now())))
            try:
                reports.write(path, self.plan.script.settings, self.results)
                self.outcome.report = path
            except OSError as e:
                self.outcome.error = str(e)
        if self.how == 'pkexec' and self.outcome.code in (126, 127) and not self.done and not self.outcome.report:
            self.outcome.refused = 'cancelled' if self.outcome.code == 126 else 'no window'
        elif self.how == 'password' and self.outcome.code == 1 and self.lines and not self.done and 'sudo:' in self.outcome.summary:
            self.outcome.refused = 'cancelled'
        self.events.put(('end', self.outcome))

    def _line(self, line):
        m = PROGRESS_LINE.match(line)
        if m:
            percent = int(m.group(1))
            self.events.put(('progress', max(0, percent), 100, m.group(2)))
            return
        if line.startswith('#< CLIXML') or line.startswith('<Objs '):
            return
        self.lines += 1
        if self.plan.action == TESTS:
            found = auditscript.read_line(line, self.plan.tests)
            if found:
                number, result, detail = found
                self.results[number] = reports.Result(result, detail, 'benchmark')
                self.done += 1
                self.events.put(('line', '[%s] %s %s' % (result, number, self.titles.get(number, ''))))
                self.events.put(('result', number, result, detail))
                self.events.put(('progress', min(self.done, self.total), self.total, number + ' ' + self.titles.get(number, '')))
                return
        if self.plan.action == STEPS:       # output of commands, not of a benchmark script
            self.outcome.output.append(line)
            self.events.put(('line', line))
            return
        if line.strip():
            self.outcome.summary = line.strip()
        m = REPORT_LINE.search(line)
        if m:
            self.outcome.report = m.group(1)
        m = BACKUP_LINE.search(line)
        if m:
            self.outcome.backup = m.group(1)
        if line.startswith('ERROR: '):
            self.outcome.error = line[7:]
        self.events.put(('line', line))
        m = SHELL_LINE.match(line)
        if m:
            result, number, rest = m.groups()
            title = self.titles.get(number, '')
            detail = rest[len(title) + 3:] if title and rest.startswith(title + ' - ') else ('' if rest == title else rest)
            self.events.put(('result', number, result, detail))
            if self.plan.script.kind != catalog.REGISTRY:
                self.done += 1
                self.events.put(('progress', min(self.done, self.total), self.total, number + ' ' + title))
            return
        m = WARNING_LINE.match(line)
        if m and m.group(1) in self.titles:
            self.events.put(('result', m.group(1), 'failed', m.group(2)))


def wait(plan, folder, how=None, on_line=None):
    """Run a plan and wait for it, without a window. Returns (results, outcome)"""
    run, results = Run(plan, folder, how=how), {}
    while True:
        event = run.events.get()
        if event[0] == 'line' and on_line:
            on_line(event[1])
        elif event[0] == 'result':
            results[event[1]] = event[2:]
        elif event[0] == 'end':
            return results, event[1]
