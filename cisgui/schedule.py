"""Run the audit every day or week with the scheduler of the system: Task Scheduler on Windows, launchd on macOS, a systemd
user timer or cron on Linux, cron elsewhere. The entry belongs to this user, and nothing keeps running in between."""
import os
import platform
import plistlib
import shlex
import shutil
import subprocess
import sys
import tempfile
from xml.sax.saxutils import escape

from . import system

LABEL = 'cis-benchmarks-audit'
MAC_LABEL = 'io.github.on404.cis-benchmarks-audit'
TASK = 'CIS Benchmarks audit'
MARK = '# CIS Benchmarks audit, made by CIS-Benchmarks-GUI'
OLD_MARK = '# CIS Benchmarks audit, made by tools/cis_gui.py'      # before the app had its own repo
DAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']


def command(repo, results):
    """The audit as the scheduler starts it"""
    if getattr(sys, 'frozen', False):
        start = [sys.executable]
    else:
        python = sys.executable
        quiet = os.path.join(os.path.dirname(python), 'pythonw.exe')
        start = [quiet if system.WINDOWS and os.path.exists(quiet) else python,
                 os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'cis_gui.py')]
    return start + ['--audit', '--scheduled', '--repo', repo, '--results', results]


def run(args, **kw):
    if system.WINDOWS:
        kw['creationflags'] = 0x08000000
    return subprocess.run(args, stdin=None if 'input' in kw else subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          universal_newlines=True, **kw)


def method():
    """windows, launchd, systemd, cron, or '' when there is no scheduler the app knows"""
    name = platform.system()
    if name == 'Windows':
        return 'windows'
    if name == 'Darwin':
        return 'launchd'
    if shutil.which('systemctl'):
        try:
            if run(['systemctl', '--user', 'show-environment'], timeout=10).returncode == 0:
                return 'systemd'
        except (OSError, subprocess.SubprocessError):
            pass
    return 'cron' if shutil.which('crontab') else ''


# --- what each scheduler reads -----------------------------------------------------------
def systemd_files(args, weekday, hour, minute):
    """The service and the timer. In a unit file % and $ have a meaning, so they are doubled."""
    def quote(x):
        return '"%s"' % x.replace('\\', '\\\\').replace('"', '\\"').replace('%', '%%').replace('$', '$$')
    day = '' if weekday is None else DAYS[weekday][:3] + ' '
    return {
        LABEL + '.service': '[Unit]\nDescription=CIS Benchmarks audit\n\n[Service]\nType=oneshot\n# 1 means that a setting got worse, which is not a failure of the audit\n'
                            'SuccessExitStatus=1\nExecStart=%s\n' % ' '.join(quote(x) for x in args),
        LABEL + '.timer': '[Unit]\nDescription=CIS Benchmarks audit\n\n[Timer]\nOnCalendar=%s*-*-* %02d:%02d:00\nPersistent=true\n\n[Install]\nWantedBy=timers.target\n' % (day, hour, minute)}


def cron_line(args, weekday, hour, minute):
    text = ' '.join(shlex.quote(x) for x in args).replace('%', '\\%')
    return '%d %d * * %s %s >/dev/null 2>&1' % (minute, hour, '*' if weekday is None else (weekday + 1) % 7, text)


def without_mark(table):
    """The crontab without our two lines. Every other line stays as it is."""
    out, skip = [], False
    for line in table.split('\n'):
        if skip:
            skip = False
        elif line.strip() in (MARK, OLD_MARK):
            skip = True
        else:
            out.append(line)
    return '\n'.join(out)


def launchd_plist(args, weekday, hour, minute):
    at = {'Hour': hour, 'Minute': minute}
    if weekday is not None:
        at['Weekday'] = (weekday + 1) % 7
    return plistlib.dumps({'Label': MAC_LABEL, 'ProgramArguments': args, 'StartCalendarInterval': at, 'ProcessType': 'Background'})


def windows_xml(args, weekday, hour, minute):
    if weekday is None:
        days = '<ScheduleByDay><DaysInterval>1</DaysInterval></ScheduleByDay>'
    else:
        days = '<ScheduleByWeek><DaysOfWeek><%s /></DaysOfWeek><WeeksInterval>1</WeeksInterval></ScheduleByWeek>' % DAYS[weekday]
    return ('<?xml version="1.0" encoding="UTF-16"?>\n<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">\n'
            '  <RegistrationInfo><Description>Audits this computer with the CIS benchmark chosen in the app and says when a setting got worse.</Description></RegistrationInfo>\n'
            '  <Triggers><CalendarTrigger><StartBoundary>2026-01-01T%02d:%02d:00</StartBoundary><Enabled>true</Enabled>%s</CalendarTrigger></Triggers>\n'
            '  <Principals><Principal id="Author"><LogonType>InteractiveToken</LogonType><RunLevel>HighestAvailable</RunLevel></Principal></Principals>\n'
            '  <Settings><MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy><DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>'
            '<StopIfGoingOnBatteries>false</StopIfGoingOnBatteries><StartWhenAvailable>true</StartWhenAvailable><ExecutionTimeLimit>PT2H</ExecutionTimeLimit></Settings>\n'
            '  <Actions Context="Author"><Exec><Command>%s</Command><Arguments>%s</Arguments></Exec></Actions>\n</Task>\n' % (
                hour, minute, days, escape(args[0]), escape(subprocess.list2cmdline(args[1:]))))


# --- turn it on and off ---------------------------------------------------------------------
def unit_folder():
    return os.path.join(os.environ.get('XDG_CONFIG_HOME') or os.path.expanduser('~/.config'), 'systemd', 'user')


def agent_path():
    return os.path.expanduser('~/Library/LaunchAgents/%s.plist' % MAC_LABEL)


def write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'wb') as f:
        f.write(data)


def check(result):
    if result.returncode:
        raise OSError(result.stdout.strip() or 'exit code %d' % result.returncode)


def turn_on(args, weekday, hour, minute):
    """weekday: 0 for Monday to 6 for Sunday, or None for every day. Raises OSError with the words of the scheduler."""
    how = method()
    if how == 'windows':
        handle, path = tempfile.mkstemp(suffix='.xml')
        try:
            with os.fdopen(handle, 'w', encoding='utf-16') as f:
                f.write(windows_xml(args, weekday, hour, minute))
            check(run(['schtasks', '/Create', '/TN', TASK, '/XML', path, '/F']))
        finally:
            os.remove(path)
    elif how == 'launchd':
        turn_off()
        write(agent_path(), launchd_plist(args, weekday, hour, minute))
        check(run(['launchctl', 'bootstrap', 'gui/%d' % os.getuid(), agent_path()]))
    elif how == 'systemd':
        for name, text in systemd_files(args, weekday, hour, minute).items():
            write(os.path.join(unit_folder(), name), text.encode())
        check(run(['systemctl', '--user', 'daemon-reload']))
        check(run(['systemctl', '--user', 'enable', '--now', LABEL + '.timer']))
    elif how == 'cron':
        old = run(['crontab', '-l'])
        table = without_mark(old.stdout) if old.returncode == 0 else ''
        table = table.rstrip('\n') + ('\n' if table.strip() else '') + MARK + '\n' + cron_line(args, weekday, hour, minute) + '\n'
        check(run(['crontab', '-'], input=table))
    else:
        raise OSError('There is no scheduler here that the app knows (systemd or cron).')
    return how


def turn_off():
    how = method()
    if how == 'windows':
        if run(['schtasks', '/Query', '/TN', TASK]).returncode == 0:
            check(run(['schtasks', '/Delete', '/TN', TASK, '/F']))
    elif how == 'launchd':
        run(['launchctl', 'bootout', 'gui/%d/%s' % (os.getuid(), MAC_LABEL)])
        if os.path.exists(agent_path()):
            os.remove(agent_path())
    elif how == 'systemd':
        if os.path.exists(os.path.join(unit_folder(), LABEL + '.timer')):
            run(['systemctl', '--user', 'disable', '--now', LABEL + '.timer'])
        for name in (LABEL + '.timer', LABEL + '.service'):
            if os.path.exists(os.path.join(unit_folder(), name)):
                os.remove(os.path.join(unit_folder(), name))
        run(['systemctl', '--user', 'daemon-reload'])
    elif how == 'cron':
        old = run(['crontab', '-l'])
        if old.returncode == 0 and (MARK in old.stdout or OLD_MARK in old.stdout):
            table = without_mark(old.stdout)
            check(run(['crontab', '-'], input=table if table.strip() else '') if table.strip() else run(['crontab', '-r']))
