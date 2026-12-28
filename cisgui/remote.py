"""Audit other computers. It only audits: nothing is ever applied to another computer.

Linux, macOS and Unix: with the ssh program of this computer, so your keys, agent and ~/.ssh/config work, and no password is
asked or kept. Windows: with PowerShell remoting, from a Windows computer. The script is copied to a new temporary folder there,
runs with its audit option, and the folder is removed."""
import datetime
import os
import re
import shutil
import subprocess
import tempfile
import threading

from . import auditscript, catalog, headless, reports, store, system, trust
from .i18n import _

HERE = os.path.dirname(os.path.abspath(__file__))
ADDRESS = re.compile(r'^(?:[A-Za-z0-9_][A-Za-z0-9_.+-]*@)?(?:[A-Za-z0-9_][A-Za-z0-9_.-]*|\[[0-9A-Fa-f:.]+\]|[0-9A-Fa-f:]+)$')
DETECT = '''uname -s
if [ -r /etc/os-release ]; then ( . /etc/os-release; echo "$ID"; echo "$VERSION_ID"; echo "$PRETTY_NAME" )
elif command -v sw_vers > /dev/null; then echo macos; sw_vers -productVersion; echo "macOS $(sw_vers -productVersion)"
elif [ "$(uname -s)" = AIX ]; then echo; oslevel; echo "AIX $(oslevel)"
else echo; uname -r; echo "$(uname -s) $(uname -r)"; fi
id -u
if sudo -n true > /dev/null 2>&1; then echo sudo; else echo no; fi
if command -v bash > /dev/null; then echo bash; else echo no; fi
'''
# One line for the login shell there, whatever it is. No single quote may be in it
COPY_AND_RUN = '''sh -c 'd=$(mktemp -d) && cd "$d" && cat > %s && %sbash %s %s; echo "@@report"; cat ./*-check-*.csv 2> /dev/null; cd / && rm -rf "$d"' '''


class RemoteError(Exception):
    pass


def valid(address):
    return bool(ADDRESS.match(address))


def ssh(computer):
    """The start of every ssh command. BatchMode: never ask, so a run cannot hang on a question nobody sees"""
    port = str(computer.get('port') or '')
    return ['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=15', '-o', 'ServerAliveInterval=20', '-T'] + (['-p', port] if port else []) + [computer['address']]


def reason(address, errors, code):
    """What went wrong with ssh, and what to do about it"""
    text = errors.strip()
    if 'Host key verification failed' in text or 'host key is known' in text or 'REMOTE HOST IDENTIFICATION HAS CHANGED' in text:
        if 'HAS CHANGED' in text:
            return _('The identity of this computer has changed since the last time. Find out why before you connect again.')
        return _('This computer is new to ssh. Connect to it once in a terminal, check its key, then try again: ssh %s') % address
    if 'Permission denied' in text:
        return _('Signing in with a key did not work. Set up a key for it (ssh-copy-id %s), then try again.') % address
    return text.split('\n')[-1] if text else _('ssh ended with exit code %d.') % code


def call(command, data, timeout, on_line=None):
    """Run a command with data on standard input. Returns (lines, error text, exit code)"""
    extra = {'creationflags': 0x08000000} if system.WINDOWS else {}
    with tempfile.TemporaryFile() as errors:
        process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=errors, **extra)
        timer = threading.Timer(timeout, process.kill)
        timer.start()

        def feed():
            try:
                process.stdin.write(data)
                process.stdin.close()
            except OSError:
                pass            # it ended before it read everything
        threading.Thread(target=feed, daemon=True).start()
        lines = []
        for raw in process.stdout:
            lines.append(raw.decode('utf-8', 'replace').rstrip('\r\n'))
            if on_line:
                on_line(lines[-1])
        code = process.wait()
        timer.cancel()
        errors.seek(0)
        return lines, errors.read().decode('utf-8', 'replace'), code


def detect(computer):
    """(Computer, 'root', 'sudo' or '' for what rights the audit has there)"""
    if computer.get('kind') == 'windows':
        lines, _errors, _code = call(powershell(computer) + ['-Detect'], b'', 120)
        name = next((x[8:].strip() for x in lines if x.startswith('SYSTEM: ')), '')
        if not name:
            raise RemoteError(next((x[7:] for x in lines if x.startswith('ERROR: ')), _('PowerShell remoting did not work.')))
        return system.Computer('Windows', name=name), 'root'
    if not shutil.which('ssh'):
        raise RemoteError(_('The ssh program is not installed on this computer.'))
    lines, errors, code = call(ssh(computer) + ['sh', '-s'], DETECT.encode(), 60)
    if code or len(lines) < 7:
        raise RemoteError(reason(computer['address'], errors, code))
    kind, name_id, version, name, user, sudo, bash = lines[-7:]
    if bash != 'bash':
        raise RemoteError(_('There is no bash on that computer, which the scripts need.'))
    return system.Computer(kind, name_id, version, name), 'root' if user == '0' else 'sudo' if sudo == 'sudo' else ''


def powershell(computer):
    out = [system.find_powershell(), '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-File', os.path.join(HERE, 'remote_audit.ps1'),
           '-Computer', computer['address']]
    return out + (['-Ssh'] if computer.get('over') == 'ssh' else [])


def audit(computer, benchmarks, results, say=lambda text: None, level2=False):
    """Audit one computer with the benchmark for its system. Returns a summary: {system, benchmark, pass, fail, manual, accepted, worse, date}"""
    say(_('Connecting'))
    found, rights = detect(computer)
    fit = [b for b in system.for_computer(benchmarks, found) if not b.archived] or system.for_computer(benchmarks, found)
    if not fit:
        raise RemoteError(_('There is no benchmark here for %s.') % found.name)
    benchmark = fit[0]
    scripts = [s for s in benchmark.scripts if system.is_for(s, found) and (s.prefix != 'l2' or level2) and s.prefix not in ('bl', 'ng')]
    folder = store.make(store.folder_for(results, benchmark, computer['name']))
    decisions = store.Decisions(folder)
    total = {'system': found.name, 'benchmark': benchmark.folder, 'pass': 0, 'fail': 0, 'manual': 0, 'accepted': 0, 'worse': 0,
             'date': datetime.datetime.now().strftime('%Y-%m-%d %H:%M')}
    as_root = rights == 'root' or rights == 'sudo' and computer.get('sudo')
    for script in scripts:
        numbers = [s.number for s in script.settings]
        before = reports.State(folder, script.name, len(numbers)).results(numbers, decisions)
        count = [0]

        def line(text, count=count, script=script):
            if text.startswith(('[pass]', '[fail]', '[manual]', '@@test')):
                count[0] += 1
                if count[0] % 5 == 0:
                    say(_('%s: %d of %d') % (_(script.level), min(count[0], len(script.settings)), len(script.settings)))
        say(_(script.level))
        stamp = reports.stamp(datetime.datetime.now())
        if script.kind == catalog.REGISTRY:
            trust.check(script.path)
            path = os.path.join(folder, '%s-audit-%s.csv' % (script.name, stamp))
            lines, _errors, _code = call(powershell(computer) + ['-Script', script.path, '-Report', path], b'', 1800, line)
            if not os.path.isfile(path):
                raise RemoteError(next((x[7:] for x in lines if x.startswith('ERROR: ')), _('The audit gave no report.')))
        else:
            data = trust.read(script.path)
            name = script.name + '.sh'
            sudo = 'sudo -n ' if as_root and rights == 'sudo' else ''
            lines, errors, code = call(ssh(computer) + [COPY_AND_RUN % (name, sudo, name, '--check')], data, 1800, line)
            table = lines[lines.index('@@report') + 1:] if '@@report' in lines else []
            if len(table) < 2:
                raise RemoteError(reason(computer['address'], errors, code) if not lines else ' '.join(lines[:3]))
            with open(os.path.join(folder, '%s-check-%s.csv' % (script.name, stamp)), 'w', encoding='utf-8', newline='\n') as f:
                f.write('\n'.join(table) + '\n')
            tests = headless.tests_for(benchmark, script, reports.State(folder, script.name, len(numbers)).check) if as_root else {}
            if tests:
                plan = headless.tests_plan(benchmark, script, tests, folder, False)
                with open(plan.path, 'rb') as f:
                    data = f.read()
                headless.clean(plan.path)
                lines, _errors, _code = call(ssh(computer) + [COPY_AND_RUN % ('tests.sh', sudo, 'tests.sh', '')], data, 1800, line)
                rows = [x for x in (auditscript.read_line(x, plan.tests) for x in lines) if x]
                if rows:
                    reports.write(os.path.join(folder, '%s-extra-%s.csv' % (script.name, stamp)), script.settings,
                                  {n: reports.Result(result, detail) for n, result, detail in rows})
        after = reports.State(folder, script.name, len(numbers)).results(numbers, decisions)
        for r in after.values():
            if r.result in total:
                total[r.result] += 1
        total['worse'] += len(reports.compare(before, after, script.settings)[0])
    return total


class Many:
    """Audit a list of computers, four at a time. events gets ('status', name, text), ('done', name, summary), ('failed', name, text)
    and at the end ('end',)"""

    def __init__(self, computers, benchmarks, results, events, level2=False):
        self.waiting, self.lock, self.stopped = list(computers), threading.Lock(), False
        self.work = (benchmarks, results, events, level2)
        self.left = min(4, len(self.waiting))
        for _i in range(self.left):
            threading.Thread(target=self.worker, daemon=True).start()

    def stop(self):
        """The audits that run now end by themselves; no new one starts"""
        self.stopped = True

    def worker(self):
        benchmarks, results, events, level2 = self.work
        while True:
            with self.lock:
                computer = self.waiting.pop(0) if self.waiting and not self.stopped else None
            if computer is None:
                break
            name = computer['name']
            try:
                events.put(('done', name, audit(computer, benchmarks, results, lambda text, name=name: events.put(('status', name, text)), level2)))
            except (RemoteError, OSError, ValueError, subprocess.SubprocessError) as e:
                events.put(('failed', name, str(e)))
        with self.lock:
            self.left -= 1
            last = self.left == 0
        if last:
            events.put(('end',))
