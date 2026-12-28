"""Audit without a window: for a terminal, and for the audits the app schedules.

    python3 cis_gui.py --audit                       audit this computer with the benchmark for it
    python3 cis_gui.py --audit --benchmark FOLDER    with this benchmark; --level l1,l2 for some of its scripts

Exit code 0: nothing got worse. 1: a setting that passed before fails now. 2: the audit could not run."""
import os
import platform
import shutil
import subprocess
import sys
import tempfile

from . import auditscript, catalog, reports, runner, source, store, system, trust
from .i18n import _, n_


def tests_for(benchmark, script, results):
    """{number: (kind, test)} of the settings the script could not test, for which the benchmark text has a test"""
    out = {}
    if script.kind != catalog.SHELL or not script.need_root:
        return out
    for s in script.settings:
        if results.get(s.number, reports.NONE).result == 'manual':
            kind, test = auditscript.test_for(benchmark.records.get(s.number, {}))
            if kind:
                out[s.number] = (kind, test)
    return out


def tests_plan(benchmark, script, tests, folder, admin):
    """A plan that runs these tests, from a file in a new folder only this user can open"""
    trust.check(benchmark.json_path, benchmark.mark)        # the tests come from this file, and run as root
    place = tempfile.mkdtemp(prefix='.tests-', dir=store.make(folder))
    path = os.path.join(place, 'tests.sh')
    auditscript.write_runner(path, [(n, tests[n][1]) for n in sorted(tests, key=catalog.number_key)])
    return runner.Plan(script, runner.TESTS, path=path, tests={n: kind for n, (kind, _t) in tests.items()}, admin=admin)


def clean(path):
    """Remove the folder of a file made for one run"""
    place = os.path.dirname(path)
    if os.path.basename(place).startswith(('.tests-', '.prepared-')):
        shutil.rmtree(place, ignore_errors=True)


def audit(benchmark, script, results, profile='', say=print):
    """Audit one script. Returns (results, what got worse, what got better, error)"""
    folder = store.make(store.folder_for(results, benchmark))
    decisions = store.Decisions(folder)
    numbers = [s.number for s in script.settings]
    before = reports.State(folder, script.name, len(numbers)).results(numbers, decisions)
    profile = profile if profile in script.profiles else ''
    _r, outcome = runner.wait(runner.Plan(script, runner.AUDIT, profile=profile), folder)
    if not outcome.report:
        return {}, [], [], outcome.error or outcome.summary or _('The audit ended without a report.')
    if system.is_admin():       # without root these tests could pass because they cannot read a file
        tests = tests_for(benchmark, script, reports.State(folder, script.name, len(numbers)).check)
        if tests:
            plan = tests_plan(benchmark, script, tests, folder, False)
            runner.wait(plan, folder)
            clean(plan.path)
    after = reports.State(folder, script.name, len(numbers)).results(numbers, decisions)
    worse, better, _other = reports.compare(before, after, script.settings)
    return after, worse, better, ''


def choose(benchmarks, folder='', levels=''):
    """The benchmark and the scripts to audit this computer with"""
    computer = system.this_computer()
    if folder:
        found = [b for b in benchmarks if b.folder.lower() == os.path.basename(folder.rstrip('/\\')).lower()]
    else:
        found = system.for_computer(benchmarks, computer)
    if not found:
        return None, []
    b = found[0]
    wanted = [x.strip().lower() for x in levels.split(',') if x.strip()]
    scripts = [s for s in b.scripts if s.kind in (catalog.SHELL, catalog.REGISTRY) and not system.why_not(s, computer)[0] and
               (not wanted or s.prefix in wanted or s.name in wanted)]
    return b, scripts


def main(options):
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(errors='replace')        # a terminal that cannot show a letter must not stop the audit
    repo = options.repo if catalog.is_repo(options.repo) else system.find_repo(system.load_config().get('repo', ''))
    if not repo:
        print(_('There are no benchmarks yet. Get them with --get-benchmarks, or name a folder with --repo.'))
        return 2
    results = os.path.abspath(os.path.expanduser(options.results or system.load_config().get('results') or '~/CIS-results'))
    folder, levels, profile, alert, command = options.benchmark, options.level, options.profile, options.alert, options.alert_command
    if options.scheduled:
        plan = system.load_config().get('schedule') or {}
        folder, levels, profile = plan.get('benchmark', ''), ','.join(plan.get('scripts', [])), plan.get('profile', '')
        alert, command = True, plan.get('command', '')
    benchmark, scripts = choose(catalog.load(repo), folder, levels)
    if not scripts:
        print(_('There is no script to audit this computer with: %s') % system.this_computer().name)
        return 2
    print('%s, %s' % (benchmark.label, system.this_computer().name))
    lines, failed = [], False
    for script in scripts:
        try:
            after, worse, better, error = audit(benchmark, script, results, profile)
        except OSError as e:            # such as a script that was changed after the download
            after, worse, better, error = {}, [], [], str(e)
        if error:
            failed = True
            print('%s: %s' % (_(script.level), error))
            lines.append('%s: %s' % (_(script.level), error))
            continue
        count = {k: sum(1 for r in after.values() if r.result == k) for k in ('pass', 'fail', 'manual', 'accepted')}
        print('%s: %s' % (_(script.level), _('%d pass, %d fail, %d to check by hand, %d accepted') % tuple(count[k] for k in ('pass', 'fail', 'manual', 'accepted'))))
        for s, _a, _b in worse:
            print('  %s  %s %s' % (_('Worse'), s.number, s.title))
            lines.append('%s %s' % (s.number, s.title))
        for s, _a, _b in better:
            print('  %s  %s %s' % (_('Better'), s.number, s.title))
    print(_('Reports are in %s') % store.folder_for(results, benchmark))
    if lines and (alert or command):
        title = _('The CIS audit could not run') if failed else n_('CIS audit: %d setting got worse', 'CIS audit: %d settings got worse', len(lines))
        if alert:
            notify(title, '\n'.join(lines[:5]) + ('\n...' if len(lines) > 5 else ''))
        if command:
            tell(command, title, lines)
    return 2 if failed else 1 if lines else 0


def get(which):
    """Download the benchmarks in the terminal: the version this app was tested with, or the newest"""
    try:
        commit, date = source.newest() if which == 'newest' else (source.TESTED, source.TESTED_DATE)
        print(_('Downloading the benchmarks from %s') % reports.nice(reports.when(date), False))
        folder = source.download(commit, date)
        system.save_config(dict(system.load_config(), repo=folder))
        print(folder)
        return 0
    except (source.SourceError, OSError) as e:
        print(e)
        return 2


def tell(command, title, lines):
    """Run the command the user gave for alerts, such as one that sends mail. The text is on its standard input."""
    text = '%s (%s)\n\n%s\n' % (title, platform.node(), '\n'.join(lines))
    try:
        subprocess.run(command, shell=True, input=text, universal_newlines=True, env=dict(os.environ, CIS_ALERT=title), timeout=120)
    except (OSError, subprocess.SubprocessError) as e:
        print('%s: %s' % (command, e))


def notify(title, text):
    """A message on the desktop. The audit does not fail when there is no desktop to show it."""
    system_name, extra = platform.system(), {}
    if system_name == 'Windows':
        script = ("Add-Type -AssemblyName System.Windows.Forms, System.Drawing; $n = New-Object System.Windows.Forms.NotifyIcon; "
                  "$n.Icon = [System.Drawing.SystemIcons]::Warning; $n.Visible = $true; "
                  "$n.ShowBalloonTip(20000, $env:CIS_TITLE, $env:CIS_TEXT, 'Warning'); Start-Sleep 20; $n.Dispose()")
        command = [system.find_powershell(), '-NoProfile', '-NonInteractive', '-Command', script]
        extra['creationflags'] = 0x08000000
    elif system_name == 'Darwin':
        command = ['osascript', '-e', 'on run a', '-e', 'display notification (item 2 of a) with title (item 1 of a)', '-e', 'end run', title, text]
    else:
        if not shutil.which('notify-send'):
            return False
        command = ['notify-send', '--urgency=critical', '--app-name=CIS Benchmarks', '--', title, text]
        bus = '/run/user/%d/bus' % os.getuid()
        if not os.environ.get('DBUS_SESSION_BUS_ADDRESS') and os.path.exists(bus):      # cron does not set it
            extra['env'] = dict(os.environ, DBUS_SESSION_BUS_ADDRESS='unix:path=' + bus)
    env = dict(extra.pop('env', os.environ), CIS_TITLE=title, CIS_TEXT=text)
    try:
        return subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env,
                              timeout=60, **extra).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


if __name__ == '__main__':
    sys.exit('Use cis_gui.py --audit')
