#!/usr/bin/env python3
"""Test the code behind the window (cisgui), without opening it.

    python3 tools/test_app.py          read every script of the benchmarks, and test commands, reports, downloads and system checks
    python3 tools/test_app.py --run    also run a script the way the window does. Only for a test computer:
                                       Linux: audit, apply one setting, undo it, stop a run, fill in a value, run the tests of the
                                       benchmark, delete a backup and audit over SSH. Needs root, or sudo without a password
                                       macOS: audit. Windows: audit and preview, in a terminal that runs as administrator. On the
                                       computers of GitHub also: apply settings and undo them

It uses the benchmarks the app finds, or the ones in --repo DIR. Get them with: python3 cis_gui.py --get-benchmarks
The window itself: python3 cis_gui.py --self-test
"""
import argparse
import ast
import datetime
import getpass
import glob
import io
import json
import os
import platform
import plistlib
import re
import shutil
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from cisgui import VERSION, auditscript, catalog, headless, i18n, remote, reports, runner, schedule, source, store, system, trust      # noqa: E402


def same(have, want, what):
    if have != want:
        sys.exit('%s: got %r, expected %r' % (what, have, want))


def find(benchmarks, folder, level):
    b = next(b for b in benchmarks if b.folder.startswith(folder) and not b.archived)
    return b, next(s for s in b.scripts if s.prefix == level)


def test_scripts(benchmarks):
    """Count the settings in each file in a simple way, and compare that with what the reader finds"""
    simple = {catalog.SHELL: r'^setting \S+ \S+ (?:ready|review) ', catalog.APP: r"^    @\{ Id = '([^']+)'",
              catalog.REGISTRY: r"^    @\{ Id = '([^']+)'", catalog.COMMANDS: r'^\S+ === \S+ \|'}
    scripts = settings = 0
    for b in benchmarks:
        for s in b.scripts:
            found = re.findall(simple[s.kind], catalog.read(s.path), re.M)
            count = len(set(found)) if s.kind == catalog.REGISTRY else len(found)
            same(len(s.settings), count, s.path)
            for x in s.settings:
                if x.number not in b.records or not x.title or not x.code:
                    sys.exit('%s: setting %s has no title, commands or recommendation in the JSON' % (s.path, x.number))
            scripts += 1
            settings += count
        b.forget()
    print('Read %d scripts with %d settings in %d benchmarks.' % (scripts, settings, len(benchmarks)))


def test_commands(benchmarks):
    _, sh = find(benchmarks, 'CIS-Ubuntu-Linux-24.04-LTS-v', 'l1')
    _, ps = find(benchmarks, 'CIS-Microsoft-Windows-11-Stand-alone-v', 'l1')
    _, iis = find(benchmarks, 'CIS-Microsoft-IIS-10-v', 'l1')
    P = runner.Plan
    same(P(sh, 'audit', profile='server').options(), ['--check', '--profile', 'server'], 'audit')
    same(P(sh, 'apply', only=['1.1', '1.2'], backup=False).options(), ['--apply', '--only', '1.1', '--only', '1.2', '--no-backup'], 'apply')
    same(P(sh, 'apply', backup_paths=['/opt/x']).options(), ['--apply', '--backup-path', '/opt/x'], 'backup path')
    same(P(sh, 'undo-list', undo_from='/b').options(), ['--undo', '/b'], 'undo list')
    same(P(sh, 'undo', undo_from='/b').options(), ['--undo', '/b', '--apply'], 'undo')
    same(P(ps, 'preview', only=['1.1', '1.2'], force=True).options(), ['-Only', '1.1,1.2', '-WhatIf', '-Force'], 'preview')
    same(P(ps, 'undo', undo_from='x.json').options(), ['-Undo', 'x.json'], 'undo on Windows')
    same(P(iis, 'preview', only=['1.3']).options(), ['-Apply', '-Only', '1.3', '-WhatIf'], 'preview of an application script')
    same(P(sh, 'apply', skip=['1.1']).options(), ['--apply', '--skip', '1.1'], 'apply leaves accepted settings alone')
    same(P(sh, 'apply', only=['1.1'], skip=['1.1']).options(), ['--apply', '--only', '1.1'], 'a setting that is named runs')
    # Applying without a choice runs the ready settings of this profile, and never one marked review
    scope = P(sh, 'apply').scope()
    if not scope or any(s.state != 'ready' or s.role != 'all' for s in scope):
        sys.exit('apply without a choice has settings that are not ready')
    same([s.number for s in P(ps, 'apply').scope() if s.state != 'ready'], [], 'review settings on Windows')
    print('Commands are right.')


def test_system(benchmarks):
    _, sh = find(benchmarks, 'CIS-Ubuntu-Linux-24.04-LTS-v', 'l1')
    _, ps = find(benchmarks, 'CIS-Microsoft-Windows-11-Stand-alone-v', 'l1')
    ubuntu, old = system.Computer('Linux', 'ubuntu', '24.04'), system.Computer('Linux', 'ubuntu', '22.04')
    eleven, ten = system.Computer('Windows', name=system.windows_name(26100, False)), system.Computer('Windows', name=system.windows_name(19045, False))
    same([system.is_for(sh, c) for c in (ubuntu, old, eleven)], [True, False, False], 'which computers the Ubuntu script is for')
    same([system.is_for(ps, c) for c in (ubuntu, ten, eleven)], [False, False, True], 'which computers the Windows 11 script is for')
    same(system.windows_name(26100, True), 'Windows Server 2025', 'name of Windows Server 2025')
    same(system.why_not(ps, ten)[1], True, 'the wrong version of Windows can be forced')
    same(system.why_not(ps, ubuntu)[1], False, 'a Windows script on Linux cannot be forced')
    print('System checks are right.')


def test_reports(benchmarks):
    b, sh = find(benchmarks, 'CIS-Ubuntu-Linux-24.04-LTS-v', 'l1')
    numbers, R = [s.number for s in sh.settings], reports.Result
    with tempfile.TemporaryDirectory() as tmp:
        def write(name, text, folder=tmp):
            with open(os.path.join(folder, name), 'w', encoding='utf-8') as f:
                f.write(text)
        head = 'number,state,result,title,detail\n'
        write(sh.name + '-check-20260101-100000.csv', head + ''.join('%s,ready,%s,"T","a ""b"""\n' % (n, 'manual' if n == '1.1.1.4' else 'pass') for n in numbers))
        write(sh.name + '-check-20260102-100000.csv', head + '1.1.1.1,ready,fail,"T","new"\n')
        write(sh.name + '-extra-20260102-110000.csv', head + '1.1.1.4,ready,fail,"T","extra"\n1.1.1.2,ready,fail,"T","not used"\n')
        state, decisions = reports.State(tmp, sh.name, len(numbers)), store.Decisions(tmp)
        got = state.results(numbers, decisions)
        same((len(got), got['1.1.1.1'][:2], got['1.1.1.2'][:2], state.moment.day), (len(numbers), ('fail', 'new'), ('pass', 'a "b"'), 2), 'newest results on top of older ones')
        same(got['1.1.1.4'][:3], ('fail', 'extra', 'benchmark'), 'a test of the benchmark counts where the script has none')
        # Decisions of a person
        decisions.accept(['1.1.1.1'], 'needed', '2099-01-01')
        decisions.accept(['1.1.1.4'], 'old', '2020-01-01')
        decisions.accept(['1.1.1.2'], 'passes anyway')
        decisions = store.Decisions(tmp)
        got = state.results(numbers, decisions)
        same([got[n].result for n in ('1.1.1.1', '1.1.1.4', '1.1.1.2')], ['accepted', 'fail', 'pass'], 'accepted, no longer accepted, and passing')
        decisions.mark('1.1.1.4', 'pass', 'seen')
        same(state.result('1.1.1.4', store.Decisions(tmp))[:3:2], ('pass', 'person'), 'a newer mark by hand')
        decisions.remember({'<user>': 'admin', '<password>': 'secret', '<api token>': 'secret'})
        same(store.Decisions(tmp).values, {'<user>': 'admin'}, 'secrets are not saved')
        # Changes between two dates
        before = reports.State(tmp, sh.name, len(numbers), until=datetime.datetime(2026, 1, 1, 12)).results(numbers)
        worse, better, other = reports.compare(before, state.results(numbers), sh.settings)
        same(([x[0].number for x in worse], better, [x[0].number for x in other]), (['1.1.1.1'], [], ['1.1.1.4']), 'worse, better and other changes')
        same(reports.compare({'1.1.1.1': R('accepted')}, {'1.1.1.1': R('fail')}, sh.settings)[0][0][1:], ('accepted', 'fail'), 'no longer accepted is worse')
        # Two versions of a benchmark can have scripts with the same name
        same(len({store.folder_for(tmp, x) for x in benchmarks}), len(benchmarks), 'every benchmark has its own folder')
        write('w.csv', '\ufeff"Number","Result","Path","Name","Expected","Actual"\n"1.1","pass","P","A","1","1"\n"1.1","fail","P","B","1","0"\n')
        same(reports.read(os.path.join(tmp, 'w.csv'))['1.1'][:2], ('fail', 'A is 1, should be 1\nB is 0, should be 1'), 'Windows report')
        own = store.make(store.folder_for(tmp, b))
        os.mkdir(os.path.join(own, sh.name + '-backup-20260103-100000'))
        write('l1_x-backup-20260104-100000.json', '[]')
        same([(row[2], row[3], row[4]) for row in reports.all_backups(tmp, benchmarks)], [(None, None, 'l1_x'), (b, sh, sh.name)], 'backups, newest first')
        decisions.accept(['1.1.1.1'], '<b>why</b>')
        page = reports.to_html(b, sh, {'1.1.1.2': R('fail', '<script>'), '1.1.1.1': R('accepted')}, state.moment, 'Ubuntu', 'host', decisions, (worse, [], []))
        if '<script>' in page or '&lt;script&gt;' not in page or '&lt;b&gt;why' not in page:
            sys.exit('the HTML report does not escape text')
    print('Reports and decisions are right.')


def test_copies(benchmarks):
    """Copies of a script with values filled in, or without some rules"""
    _, sh = find(benchmarks, 'CIS-Debian-Linux-12-v', 'l1')
    _, ps = find(benchmarks, 'CIS-Microsoft-Windows-11-Stand-alone-v', 'l1')
    setting = next(s for s in sh.settings if s.fillable)
    hole = setting.holes[0]
    same([store.wrong_value(hole, v, [setting]) for v in ('users', 'a;b', '$(id)', '-x', "a'b", 'a\nb', '')], [''] + ['characters'] * 6, 'which values are allowed')
    same(store.wrong_value('<x>', 'a b', [catalog.Setting('1', '', 'review', code='echo <x>', script=sh)]), 'space', 'a space without quotes')
    same(store.wrong_value('<x>', 'a b', [catalog.Setting('1', '', 'review', code='echo "<x>"', script=sh)]), '', 'a space between quotes')
    with tempfile.TemporaryDirectory() as tmp:
        copy = catalog.Script(store.prepared_copy(sh, tmp, values={h: 'users' for h in setting.holes}, only=[setting.number]))
        same((copy.name, len(copy.settings)), (sh.name, len(sh.settings)), 'the copy has the same name and settings')
        changed = [a.number for a, c in zip(sh.settings, copy.settings) if (a.code, a.check) != (c.code, c.check)]
        same((changed, next(s for s in copy.settings if s.number == setting.number).holes), ([setting.number], []), 'only the chosen setting is filled in')
        without = [s.number for s in ps.settings][3:6]
        path = store.prepared_copy(ps, tmp, without=without)
        copy = catalog.Script(path)
        same([s.number for s in copy.settings], [s.number for s in ps.settings if s.number not in without], 'the Windows copy leaves out these rules and no other')
        # "Fix what fails" on Windows: every ready rule that passes is left out, so only these two run
        failing = [s.number for s in ps.settings if s.state == 'ready'][5:60:50]
        passing = [s.number for s in ps.settings if s.state == 'ready' and s.number not in failing]
        copy = catalog.Script(store.prepared_copy(ps, tmp, without=passing))
        same([s.number for s in runner.Plan(copy, runner.APPLY).scope()], failing, 'the Windows copy runs only what fails')
        with open(path, 'rb') as f, open(ps.path, 'rb') as g:
            new, old = f.read(), g.read()
        same((new[:3], new.count(b'\n') == new.count(b'\r\n')), (old[:3], old.count(b'\n') == old.count(b'\r\n')), 'marks and line ends of the copy')
        try:
            store.prepared_copy(ps, tmp, without=['99.99'])
            sys.exit('a rule that is not in the script was left out')
        except ValueError:
            pass
    print('Copies of scripts are right.')


def test_audit_steps(benchmarks):
    """The tests from the benchmark texts: only complete ones that change nothing, and a result only without errors"""
    A, count, checked = auditscript, 0, {}
    for text in ('rm /etc/x', 'sed -i s/a/b/ f', 'echo x > /etc/f', 'x | tee f', 'systemctl restart x', 'apt-get -y install x', 'find / -delete',
                 'if true; then chmod 0 f; fi', 'sysctl -w a=1', '$(rm f)', 'usermod -L x', 'crontab -r', 'mount -o remount /'):
        same(bool(A.CHANGES.search(text)), True, 'this changes something: ' + text)
    for text in ('grep rm /etc/x', 'sed -n 1p f', 'x 2>/dev/null', 'x >&2', '[ "$a" -gt 1 ]', 'systemctl is-enabled x', 'sysctl a.b', 'awk \'$1 >= 3\'', 'mount | grep x', 'x < <(y)'):
        same(bool(A.CHANGES.search(text)), False, 'this only reads: ' + text)
    same(A.join("grep -P -- 'pam_unix\\.", "so\\h+x'")[1], False, 'a search pattern that was cut is not used')
    same(A.join('find x -', 'print0'), ('find x -print0', True), 'a word cut at its hyphen')
    same(A.join('grep --', "'x'"), ("grep -- 'x'", True), 'two hyphens and a space')
    same([A.verdict('silent', *x)[0] for x in (('', '', 1), ('x', '', 0), ('', 'grep: no file', 2), ('', '', 127))], ['pass', 'fail', 'manual', 'manual'], 'nothing should be returned')
    same([A.verdict('verdict', *x)[0] for x in (('** PASS **', '', 0), ('** FAIL **', '', 0), ('** PASS **', 'oops', 0), ('', '', 0))], ['pass', 'fail', 'manual', 'manual'], 'scripts that say it')
    for b in benchmarks:
        for s in b.scripts:
            if s.kind == catalog.SHELL:
                for x in s.settings:
                    kind, test = A.test_for(b.records[x.number])
                    if kind:
                        count += 1
                        checked[test] = (b.folder, x.number)
        b.forget()
    bash, broken = shutil.which('bash'), 0
    if bash and not system.WINDOWS:
        broken = sum(1 for t in checked if subprocess.run([bash, '-n'], input=t, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, universal_newlines=True).returncode)
        if broken * 20 > len(checked):
            sys.exit('%d of %d tests do not parse' % (broken, len(checked)))
    print('Found %d tests in the benchmark texts, %d different ones, %d that do not parse.' % (count, len(checked), broken))


def test_languages():
    """Every language file has every text, with the same places to fill in"""
    one, two = set(), {}
    for path in glob.glob(os.path.join(ROOT, 'cisgui', '*.py')):
        with open(path, encoding='utf-8') as f:
            tree = ast.parse(f.read())
        for n in ast.walk(tree):
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in ('_', 'n_', 'N_'):
                words = [x.value if isinstance(x, ast.Constant) else getattr(x, 's', None) for x in n.args[:2]]
                if n.func.id == 'n_':
                    two[words[0]] = words[1]
                elif isinstance(words[0], str):
                    one.add(words[0])
    one |= set(catalog.LEVELS.values()) | set(reports.MONTHS) | set(reports.WORDS.values()) | set(schedule.DAYS)
    places = re.compile(r'%[ds%]')
    for code, _name in i18n.languages()[1:]:
        with open(os.path.join(i18n.FOLDER, code + '.json'), encoding='utf-8') as f:
            texts = json.load(f)
        missing = [t for t in sorted(one | set(two)) if not texts.get(t)]
        if missing:
            sys.exit('%s.json has no translation of: %s' % (code, missing[:5]))
        for text, value in texts.items():
            if isinstance(value, list):
                same([places.findall(v) for v in value if '%d' in v], [['%d']] * sum(1 for v in value if '%d' in v), code + ': ' + text)
            else:
                same(places.findall(value), places.findall(text), code + ': ' + text)
        i18n.use(code)
        same(bool(reports.nice(datetime.datetime(2026, 3, 1, 9, 5))), True, 'date')
    i18n.use('en')
    same((i18n.n_('%d setting', '%d settings', 1), i18n.n_('%d setting', '%d settings', 2)), ('1 setting', '2 settings'), 'one and many')
    print('Languages are complete: ' + ', '.join(n for _c, n in i18n.languages()))


def test_schedule():
    args = ['/usr/bin/python3', '/home/jo doe/100% x/cis_gui.py', '--results', '/a "b" $c']
    files = schedule.systemd_files(args, 0, 9, 5)
    same('OnCalendar=Mon *-*-* 09:05:00' in files[schedule.LABEL + '.timer'], True, 'systemd timer')
    same('"/home/jo doe/100%% x/cis_gui.py" "--results" "/a \\"b\\" $$c"' in files[schedule.LABEL + '.service'], True, 'systemd service')
    line = schedule.cron_line(args, 6, 9, 5)
    same((line.startswith('5 9 * * 0 '), '100\\% x' in line), (True, True), 'cron on Sunday')
    for mark in (schedule.MARK, schedule.OLD_MARK):
        same(schedule.without_mark('a\n%s\n5 9 * * 0 old\nb\n' % mark), 'a\nb\n', 'the other lines of the crontab stay')
    same(plistlib.loads(schedule.launchd_plist(args, None, 9, 5))['StartCalendarInterval'], {'Hour': 9, 'Minute': 5}, 'launchd every day')
    tree = xml.etree.ElementTree.fromstring(schedule.windows_xml(['C:\\a & b\\p.exe', 'x y'], 2, 9, 5).encode('utf-16'))
    same([e.text for e in tree.iter() if e.tag.endswith(('Command', 'Arguments'))], ['C:\\a & b\\p.exe', '"x y"'], 'Task Scheduler')
    same([remote.valid(x) for x in ('admin@web1', '10.0.0.1', '-oProxyCommand=x', 'a b', 'web;ls')], [True, True, False, False, False], 'addresses of computers')
    print('Schedules and addresses are right.')


def run(plan, folder, stop_after=0):
    """Run a plan as the window does. Returns (results, lines, outcome)"""
    how = 'sudo' if plan.script.kind == catalog.SHELL and (plan.action not in ('audit', 'tests') or plan.admin) and not system.is_admin() else None
    r, results, lines = runner.Run(plan, folder, how=how), {}, []
    while True:
        event = r.events.get(timeout=600)
        if event[0] == 'line':
            lines.append(event[1])
        elif event[0] == 'result':
            results[event[1]] = event[2]
            if stop_after and len(results) == stop_after:
                r.stop()
        elif event[0] == 'end':
            print('  %s: exit code %s, %s' % (plan.action, event[1].code, event[1].summary[:150]))
            return results, lines, event[1]


def test_source():
    """Unpacking a download: nothing lands outside its folder, and benchmarks from before stay when something is wrong"""
    def pack(path, names, comment=source.TESTED):
        with zipfile.ZipFile(path, 'w') as z:
            for name in names:
                item = zipfile.ZipInfo(name)
                item.external_attr = (0o120777 if name.endswith('link') else 0o100755 if name.endswith('.sh') else 0o100644) << 16
                z.writestr(item, 'text')
            z.comment = comment.encode()

    with tempfile.TemporaryDirectory() as tmp:
        path, out = os.path.join(tmp, 'x.zip'), os.path.join(tmp, 'out')
        pack(path, ['top/', 'top/BENCHMARKS.md', 'top/A b/run.sh', 'top/A b/big.xlsx', 'top/.github/x.yml', 'top/A b/link'])
        source.unpack(path, out, source.TESTED)
        have = sorted(os.path.relpath(os.path.join(d, f), out).replace(os.sep, '/') for d, _dirs, files in os.walk(out) for f in files)
        same(have, ['A b/run.sh', 'BENCHMARKS.md'], 'what a download unpacks')
        same(os.name == 'nt' or os.access(os.path.join(out, 'A b', 'run.sh'), os.X_OK), True, 'a script can run')
        for name in ('top/../../evil', 'top//evil', 'top/a/../evil', 'top/C:/evil', 'top/..\\evil'):
            pack(path, [name])
            try:
                source.unpack(path, os.path.join(tmp, 'bad'), source.TESTED)
            except source.SourceError:
                continue
            sys.exit('A download with %r in it was unpacked' % name)
        for damage in ('another commit', 'half a file'):
            pack(path, ['top/BENCHMARKS.md'] * 1, 'f' * 40)
            if damage == 'half a file':
                with open(path, 'r+b') as f:
                    f.truncate(40)
            try:
                source.unpack(path, os.path.join(tmp, 'bad'), source.TESTED)
            except source.SourceError:
                continue
            sys.exit('A download with %s was unpacked' % damage)
        same(os.path.exists(os.path.join(tmp, 'evil')), False, 'nothing outside the folder')
        try:
            source.check(out)
            sys.exit('A folder without benchmarks was taken as benchmarks')
        except source.SourceError:
            pass
        now = os.path.join(tmp, 'now')
        os.makedirs(now)
        try:
            source.put_in_place(os.path.join(tmp, 'missing'), now, os.path.join(tmp, 'old'))
            sys.exit('A missing folder was put in place')
        except source.SourceError:
            same(os.path.isdir(now), True, 'the benchmarks from before come back')
    print('A download unpacks safely.')


def test_trust(benchmarks):
    """A script that was changed after the download does not run, and neither do tests from a changed benchmark text"""
    b, sh = find(benchmarks, 'CIS-Ubuntu-Linux-24.04-LTS-v', 'l1')
    commit, home = 'c3' * 20, trust.home_of(sh.path)
    with tempfile.TemporaryDirectory() as tmp:
        repo = os.path.join(tmp, 'b')
        shutil.copytree(b.path, os.path.join(repo, b.category, b.folder))
        for name in ('BENCHMARKS.md',):
            shutil.copy(os.path.join(home, name), repo)
        copy = next(x for x in catalog.load(repo) if x.folder == b.folder)
        script = next(s for s in copy.scripts if s.name == sh.name)

        def refused(call):
            try:
                call()
            except trust.Changed:
                return True
            return False

        def change(path, text):
            with open(path, 'a', encoding='utf-8') as f:
                f.write(text)
        same(trust.checked(repo), None, 'a copy of your own is not checked')
        same(refused(lambda: trust.check(script.path)), False, 'a script in a copy of your own runs')
        trust.seal(repo, commit, '2026-12-23')
        same((source.about(repo)['commit'], refused(lambda: trust.check(script.path)), refused(lambda: trust.read(copy.json_path))), (commit, False, False), 'a fresh download')
        same(len(copy.records) > 100 and refused(lambda: trust.check(copy.json_path, copy.mark)), False, 'the text of a fresh download')

        # Every way a script gets to run
        change(script.path, '\n')
        plan = runner.Plan(script, runner.AUDIT)
        same(refused(lambda: runner.Run(plan, tmp)), True, 'a changed script does not run')
        same(refused(lambda: store.prepared_copy(script, tmp, without=())), True, 'a changed script is not copied')
        # The tests of the benchmark run as root and come from the JSON file
        change(copy.json_path, ' ')
        copy.forget()
        same(len(copy.records) > 100 and refused(lambda: headless.tests_plan(copy, script, {}, tmp, False)), True, 'tests from a changed text do not run')
        results, _w, _b, error = {}, [], [], ''
        try:
            results, _w, _b, error = headless.audit(copy, script, tmp)
        except OSError as e:
            error = str(e)
        same((results, bool(error)), ({}, True), 'an audit in the terminal says why')

        # The list itself, and a download by version 1.2, which made no list
        change(os.path.join(repo, trust.LIST), 'x')
        trust.forget(repo)
        same(refused(lambda: trust.checked(repo)), True, 'a changed list')
        os.remove(os.path.join(repo, trust.LIST))
        trust.forget(repo)
        same(refused(lambda: trust.checked(repo)), True, 'a list that is gone')
        with open(os.path.join(repo, trust.NOTE), 'w', encoding='utf-8') as f:
            f.write('{"commit": "%s", "date": "2026-12-23"}' % commit)
        same(len(trust.checked(repo)) > 3, True, 'a download without a list gets one')
        with open(os.path.join(repo, trust.NOTE), 'w', encoding='utf-8') as f:
            f.write('{"commit": "%s", "date": "2026-12-23"}' % source.TESTED)
        trust.forget(repo)
        same(refused(lambda: trust.checked(repo)), True, 'other files under the name of the tested version')
    same(len(trust.KNOWN[source.TESTED]), 64, 'the tested version has its fingerprint in the app')
    print('A script that was changed does not run.')


def test_updates():
    """A newer app, and benchmarks that did not change"""
    class Answer(io.BytesIO):
        address = ''

        def geturl(self):
            return self.address
    real = source.fetch

    def ask(call, text='', address='', error=None):
        def fetch(_url):
            if error:
                raise error
            answer = Answer(text.encode('utf-8'))
            answer.address = address
            return answer
        source.fetch = fetch
        try:
            return call()
        finally:
            source.fetch = real
    page = 'https://github.com/on404/CIS-Benchmarks-GUI/releases/tag/v'
    for number, wanted in (('99.0.0', '99.0.0'), ('1.10.0', '1.10.0'), ('1.2.9', ''), (VERSION, '')):
        same(ask(source.newer_app, address=page + number), wanted, 'version %s of the app' % number)
    same(ask(source.newer_app, address='https://github.com/on404/CIS-Benchmarks-GUI/releases'), '', 'no release')

    def files(*names):
        return json.dumps({'files': [{'filename': n} for n in names]})

    def compare():
        return source.same_benchmarks('a', 'b')
    same(ask(compare, files('README.md', 'tools/x.py', '.github/x.yml')), True, 'only the README changed')
    same(ask(compare, files('README.md', 'Operating Systems/CIS-X/l1.sh')), False, 'a script changed')
    same(ask(compare, files(*['tools/%d' % i for i in range(300)])), False, 'too many files to be sure')
    same([ask(compare, 'no JSON'), ask(compare, '{}'), ask(compare, error=source.SourceError('403'))], [None] * 3, 'GitHub does not say')
    with open(os.path.join(ROOT, 'CHANGELOG.md'), encoding='utf-8') as f:
        same('\n## %s\n' % VERSION in f.read(), True, 'CHANGELOG.md has a part about version ' + VERSION)
    print('A newer app is found, and benchmarks that did not change are not downloaded.')


def test_newest():
    """GitHub can refuse to say which benchmarks are the newest. Then the feed of the commits has to do"""
    commit, older = 'a1' * 20, 'b2' * 20
    api = '{"sha": "%s", "commit": {"committer": {"date": "2026-12-23T12:56:35Z"}}}' % commit
    feed = ('<feed><id>tag:github.com,2008:/x/commits/main</id><updated>2030-01-01T00:00:00Z</updated>' + ''.join(
        '<entry>\n<id>tag:github.com,2008:Grit::Commit/%s</id>\n<title>Fix</title>\n<updated>%sT12:56:35Z</updated></entry>' % x
        for x in ((commit, '2026-12-23'), (older, '2026-12-22'))) + '</feed>')
    refused = source.SourceError('GitHub answered with error 403.')
    asked, real = [], source.fetch

    def answer(first, second):
        def fetch(url):
            asked.append(url)
            text = first if 'api.github.com' in url else second
            if isinstance(text, Exception):
                raise text
            return io.BytesIO(text.encode('utf-8'))
        del asked[:]
        source.fetch = fetch
        try:
            return source.newest()
        except source.SourceError:
            return 'error'
    try:
        same(answer(api, refused), (commit, '2026-12-23'), 'the newest benchmarks')
        same(len(asked), 1, 'the feed is only for when GitHub refuses')
        for bad in (refused, 'no JSON', '{}', '[]', '{"sha": "../x", "commit": {"committer": {"date": "2026-12-23"}}}'):
            same(answer(bad, feed), (commit, '2026-12-23'), 'the newest benchmarks from the feed')
        for bad in (refused, '<feed></feed>', feed.replace('a1', 'zz').replace('b2', 'zz'), feed.replace('2026-', '2026-9')):
            same(answer(refused, bad), 'error', 'a clear error when nothing helps')
    finally:
        source.fetch = real
    print('The newest benchmarks are found, also when GitHub refuses.')


def test_run(benchmarks, repo):
    computer = system.this_computer()
    mine = [s for b in benchmarks if not b.archived for s in b.scripts if system.is_for(s, computer) and s.prefix == 'l1']
    if not mine:
        sys.exit('No Level 1 script is for %s' % computer.name)
    script = mine[0]
    print('Running %s on %s' % (script.name, computer.name))
    with tempfile.TemporaryDirectory(prefix='cis gui ') as tmp:
        headless.clean(script.path)         # never touches a script of the benchmarks
        results, lines, outcome = run(runner.Plan(script, 'audit'), tmp)
        if not outcome.report or not reports.read(outcome.report):
            sys.exit('\n'.join(lines[-20:]) + '\nThe audit gave no report')
        if system.WINDOWS:
            _, lines, outcome = run(runner.Plan(script, 'preview'), tmp)
            same((outcome.error, reports.backups(tmp)), ('', []), 'a preview changes nothing')
        else:
            same(set(results), set(reports.read(outcome.report)), 'the lines and the report have the same settings')
        test_alone(benchmarks, script, repo, tmp)
        if computer.system != 'Linux':
            if os.environ.get('CI'):
                test_change(script, tmp)
            else:
                print('  nothing was applied: that only happens on the computers of GitHub, which are thrown away after the test')
            return
        one = next(s.number for s in script.settings if s.state == 'ready' and 'cramfs' in s.title)
        same(results[one], 'fail', 'the test setting before the run')
        results, _, outcome = run(runner.Plan(script, 'apply', only=[one]), tmp)
        same((results, bool(outcome.backup)), ({one: 'done'}, True), 'apply')
        same(run(runner.Plan(script, 'audit', only=[one]), tmp)[0], {one: 'pass'}, 'audit after apply')
        _, lines, _ = run(runner.Plan(script, 'undo-list', undo_from=outcome.backup), tmp)
        if not any('cramfs' in x for x in lines):
            sys.exit('the undo list does not name the changed file')
        same(run(runner.Plan(script, 'undo', undo_from=outcome.backup), tmp)[2].code, 0, 'undo')
        same(run(runner.Plan(script, 'audit', only=[one]), tmp)[0], {one: 'fail'}, 'audit after undo')
        results, lines, outcome = run(runner.Plan(script, 'audit'), tmp, stop_after=5)
        if len(results) > len(script.settings) // 2 or not outcome.stopped:
            sys.exit('Stop did not stop the run')
        test_more(benchmarks, script, one, tmp)
        # The backups belong to root, so the app deletes them as root
        for _moment, path, _m in reports.backups(tmp):
            same((run(runner.Plan(script, 'delete', undo_from=path), tmp)[2].code, os.path.exists(path)), (0, False), 'delete a backup')
        keep = os.path.join(tmp, 'other-backup-20260101-000000')
        os.mkdir(keep)
        same((run(runner.Plan(script, 'delete', undo_from=keep), tmp)[2].code, os.path.exists(keep)), (2, True), 'a folder that is no backup stays')


def test_alone(benchmarks, script, repo, tmp):
    """An audit without the window: in the terminal, and on the computers of GitHub also started by the scheduler of the system"""
    b = next(b for b in benchmarks if script in b.scripts)
    options = argparse.Namespace(repo=repo, results=os.path.join(tmp, 'alone'), benchmark='', level='l1', profile='', alert=False, alert_command='', scheduled=False)
    same([headless.main(options), headless.main(options)], [0, 0], 'an audit in the terminal, twice: nothing got worse')
    same(headless.main(argparse.Namespace(**dict(vars(options), benchmark='no such benchmark'))), 2, 'no benchmark')
    how = schedule.method()
    start = {'windows': ['schtasks', '/Run', '/TN', schedule.TASK], 'systemd': ['systemctl', '--user', 'start', '--no-block', schedule.LABEL + '.service'],
             'launchd': ['launchctl', 'kickstart', 'gui/%s/%s' % (getattr(os, 'getuid', int)(), schedule.MAC_LABEL)]}.get(how)
    if not os.environ.get('CI') or not start:
        return
    results = os.path.join(tmp, 'planned')
    before = system.load_config()
    system.save_config(dict(before, schedule={'on': True, 'benchmark': b.folder, 'scripts': [script.name]}))
    try:
        schedule.turn_on(schedule.command(repo, results), None, 3, 0)
        schedule.check(schedule.run(start))
        folder, began = store.folder_for(results, b), time.time()
        while not (os.path.isdir(folder) and reports.full_audits(folder, script.name, len(script.settings))):
            time.sleep(2)
            if time.time() - began > 300:
                sys.exit('The scheduled audit (%s) made no report in 5 minutes' % how)
        print('  a scheduled audit with %s made its report in %d seconds' % (how, time.time() - began))
        time.sleep(10)      # it reads the report once more before it ends
    finally:
        schedule.turn_off()
        system.save_config(before)


# Settings for test_change: harmless, "ready", and not like this on a new computer. For Windows one of each way it is written:
# in the registry, with secedit and with auditpol
HARMLESS = {'Windows': ('lock screen camera', "'Enforce password history'", "'Audit IPsec Driver'"),
            'Darwin': ('Login Window Displays as Name and Password',)}
NAMED = {'Windows': 'NoLockScreenCamera', 'Darwin': 'com.apple.loginwindow'}       # what the undo list has to name


def test_change(script, tmp):
    """Apply settings and undo them, on a real Windows or macOS"""
    def audit():
        time.sleep(1.1)         # the reports have the time in their name
        found = reports.read(run(runner.Plan(script, 'audit', only=numbers), tmp)[2].report)
        return {n: r.result for n, r in found.items()}
    numbers = [next(s.number for s in script.settings if s.state == 'ready' and title in s.title) for title in HARMLESS[platform.system()]]
    before = audit()
    print('  before: %s' % before)
    same((sorted(before), 'fail' in before.values()), (sorted(numbers), True), 'one of the test settings fails before the run')
    if system.WINDOWS:          # as the window does: a copy without the settings that have to stay as they are
        path = store.prepared_copy(script, tmp, without=[s.number for s in script.settings if s.number not in numbers])
        plan = runner.Plan(script, 'apply', path=path)
    else:
        plan = runner.Plan(script, 'apply', only=numbers)
    _, lines, outcome = run(plan, tmp)
    headless.clean(plan.path)
    if not outcome.backup or outcome.code:
        sys.exit('\n'.join(lines[-30:]) + '\napply did not work')
    same(audit(), dict.fromkeys(numbers, 'pass'), 'audit after apply')
    _, lines, _ = run(runner.Plan(script, 'undo-list', undo_from=outcome.backup), tmp)
    print('\n'.join('    ' + x for x in lines[:12]))
    same((any(NAMED[platform.system()] in x for x in lines), any('Alias' in x for x in lines)), (True, False), 'the undo list')
    _, lines, undone = run(runner.Plan(script, 'undo', undo_from=outcome.backup), tmp)
    if undone.code:
        sys.exit('\n'.join(lines[-30:]) + '\nundo did not work')
    same(audit(), before, 'audit after undo')
    if script.kind == catalog.SHELL:        # this backup belongs to root
        same((run(runner.Plan(script, 'delete', undo_from=outcome.backup), tmp)[2].code, os.path.exists(outcome.backup)), (0, False), 'delete the backup')
    print('  applied and undone: ' + ', '.join(numbers))


def test_more(benchmarks, script, one, tmp):
    """Fill in a value and run it, the tests of the benchmark, and an audit over SSH"""
    b = next(b for b in benchmarks if script in b.scripts)
    with open(script.path, encoding='utf-8') as f:
        text = f.read()
    source = os.path.join(tmp, script.name + '.sh')
    with open(source, 'w', encoding='utf-8') as f:      # no script leaves a value open in a harmless setting, so make one
        f.write(text.replace('"blacklist cramfs"', '"blacklist <module>"'))
    opened = catalog.Script(source)
    same(run(runner.Plan(opened, 'apply', only=[one], path=source), tmp)[0], {one: 'failed'}, 'the script refuses an open value')
    path = store.prepared_copy(opened, tmp, values={'<module>': 'cramfs'}, only=[one])
    same(run(runner.Plan(opened, 'apply', only=[one], path=path), tmp)[0], {one: 'done'}, 'apply with the value filled in')
    headless.clean(path)
    same(os.path.exists(path), False, 'the copy is gone after the run')
    same(run(runner.Plan(script, 'audit', only=[one]), tmp)[0], {one: 'pass'}, 'the value is on the disk')
    same(run(runner.Plan(script, 'undo', undo_from=reports.backups(tmp)[0][1]), tmp)[2].code, 0, 'undo it')

    time.sleep(1.1)
    run(runner.Plan(script, 'audit'), tmp)
    state = reports.State(tmp, script.name, len(script.settings))
    tests = headless.tests_for(b, script, state.check)
    plan = headless.tests_plan(b, script, tests, tmp, not system.is_admin())
    results, _lines, outcome = run(plan, tmp)
    headless.clean(plan.path)
    good = sum(1 for r in results.values() if r != 'manual')
    same((set(results), good * 2 > len(tests), bool(outcome.report)), (set(tests), True, True), 'the tests of the benchmark')

    sshd = shutil.which('sshd') or '/usr/sbin/sshd'
    if not (os.path.exists(sshd) and shutil.which('ssh') and shutil.which('ssh-keygen')):
        print('  no SSH server here, so no audit over SSH')
        return
    place = tempfile.mkdtemp()
    try:
        for name in ('host', 'key'):
            subprocess.run(['ssh-keygen', '-q', '-t', 'ed25519', '-N', '', '-f', os.path.join(place, name)], check=True)
        shutil.copy(os.path.join(place, 'key.pub'), os.path.join(place, 'allowed'))
        with open(os.path.join(place, 'host.pub')) as f, open(os.path.join(place, 'known'), 'w') as g:
            g.write('[127.0.0.1]:22422 ' + ' '.join(f.read().split()[:2]) + '\n')
        with open(os.path.join(place, 'server'), 'w') as f:
            f.write('Port 22422\nListenAddress 127.0.0.1\nHostKey %s/host\nAuthorizedKeysFile %s/allowed\nStrictModes no\nPidFile none\nUsePAM no\n'
                    'PasswordAuthentication no\n' % (place, place))
        with open(os.path.join(place, 'client'), 'w') as f:
            f.write('IdentityFile %s/key\nIdentitiesOnly yes\nUserKnownHostsFile %s/known\n' % (place, place))
        if system.is_admin():
            os.makedirs('/run/sshd', exist_ok=True)
        server = subprocess.Popen([sshd, '-D', '-f', os.path.join(place, 'server')], stderr=subprocess.DEVNULL)
        time.sleep(1)
        plain = remote.ssh
        remote.ssh = lambda c: plain(c)[:1] + ['-F', os.path.join(place, 'client')] + plain(c)[1:]
        try:
            there = {'name': 'there', 'address': getpass.getuser() + '@127.0.0.1', 'port': '22422', 'sudo': True}
            total = remote.audit(there, benchmarks, tmp)
            same((total['benchmark'], total['pass'] + total['fail'] > 20), (b.folder, True), 'audit over SSH')
            print('  over SSH: %d pass, %d fail, %d to check' % (total['pass'], total['fail'], total['manual']))
            try:
                remote.audit(dict(there, port='22423'), benchmarks, tmp)
                sys.exit('an audit of a computer that is not there did not fail')
            except remote.RemoteError:
                pass
        finally:
            remote.ssh = plain
            server.terminate()
    finally:
        shutil.rmtree(place)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--repo', default='')
    ap.add_argument('--run', action='store_true')
    a = ap.parse_args()
    repo = a.repo or system.find_repo(system.load_config().get('repo', ''))
    if not catalog.is_repo(repo):
        sys.exit('There are no benchmarks to test with. Get them with: python3 cis_gui.py --get-benchmarks')
    benchmarks = catalog.load(repo)
    test_scripts(benchmarks)
    test_commands(benchmarks)
    test_system(benchmarks)
    test_reports(benchmarks)
    test_copies(benchmarks)
    test_audit_steps(benchmarks)
    test_languages()
    test_schedule()
    test_source()
    test_newest()
    test_trust(benchmarks)
    test_updates()
    if a.run:
        test_run(benchmarks, repo)
    print('Test passed.')


if __name__ == '__main__':
    main()
