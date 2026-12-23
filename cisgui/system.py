"""This computer: which system it is, which scripts are for it, and how to get administrator rights."""
import json
import os
import platform
import re
import shutil
import subprocess
import sys

from . import catalog, source

WINDOWS = os.name == 'nt'
# Windows builds and the names Windows gives itself, which the scripts look for
CLIENTS = [(22000, 'Windows 11'), (10240, 'Windows 10'), (9600, 'Windows 8.1'), (9200, 'Windows 8'), (7600, 'Windows 7')]
SERVERS = [(26100, 'Windows Server 2025'), (20348, 'Windows Server 2022'), (17763, 'Windows Server 2019'),
           (14393, 'Windows Server 2016'), (9600, 'Windows Server 2012 R2'), (9200, 'Windows Server 2012'),
           (7600, 'Windows Server 2008 R2')]


class Computer:
    def __init__(self, system, id='', version='', name=''):
        self.system = system        # as uname prints it: Linux, Darwin, FreeBSD, SunOS, AIX; or Windows
        self.id = id
        self.version = version
        self.name = name or ' '.join(x for x in (system, version) if x)


def windows_name(build, server):
    for least, name in (SERVERS if server else CLIENTS):
        if build >= least:
            return name
    return 'Windows'


def this_computer():
    system = platform.system()
    if WINDOWS:
        v = sys.getwindowsversion()
        return Computer('Windows', version=str(v.build), name=windows_name(v.build, v.product_type != 1))
    if system == 'Darwin':
        version = platform.mac_ver()[0]
        return Computer('Darwin', 'macos', version, 'macOS ' + version)
    if system == 'AIX':
        try:
            version = subprocess.run(['oslevel'], stdout=subprocess.PIPE, universal_newlines=True).stdout.strip()
        except OSError:
            version = ''
        return Computer('AIX', version=version)
    if system == 'Linux':
        info = {}
        try:
            with open('/etc/os-release', encoding='utf-8') as f:
                for line in f:
                    key, _, value = line.strip().partition('=')
                    info[key] = value.strip('"\'')
        except OSError:
            pass
        return Computer('Linux', info.get('ID', ''), info.get('VERSION_ID', ''), info.get('PRETTY_NAME') or 'Linux')
    return Computer(system, version=platform.release())


def is_for(script, computer):
    """Is this script made for exactly this system? (Generic scripts, such as those for a web server, are not.)"""
    if script.kind == catalog.REGISTRY:
        return computer.system == 'Windows' and bool(script.expected) and bool(re.search(script.expected, computer.name))
    if script.kind == catalog.SHELL:
        system, id, version = script.want
        return bool(id or version) and system == computer.system and (not id or id == computer.id) and \
            (not version or (computer.version + '.').startswith(version + '.'))
    return False


def for_computer(benchmarks, computer, alone=True):
    """The benchmarks made for this system, the best one first: a current version of the operating system itself"""
    out = [b for b in benchmarks if any(is_for(s, computer) for s in b.scripts)]
    return sorted(out, key=lambda b: (b.archived, catalog.CATEGORIES.index(b.category), ('Stand-alone' in b.product) != alone,
                                      'Intune' in b.product, b.product))


def why_not(script, computer):
    """(reason, can be forced): why this script cannot run here, or ('', False) when it can"""
    unix = 'Linux, macOS or Unix'
    if script.kind == catalog.COMMANDS:
        return 'These are commands to paste into the device or database. Tick the ones you want, then copy them.', False
    if script.kind == catalog.SHELL:
        if computer.system == 'Windows':
            return 'This is a shell script for %s. On Windows you can read it and copy its commands.' % unix, False
        if not find_bash():
            return 'This script needs bash, which is not installed.', False
        system, id, version = script.want
        if (system and system != computer.system) or (id and id != computer.id) or \
                (version and not (computer.version + '.').startswith(version + '.')):
            return 'This script is for a different system. This computer runs %s.' % computer.name, True
        return '', False
    if computer.system != 'Windows':
        return 'This is a PowerShell script for Windows. Here you can read it and copy its commands.', False
    if script.expected and not re.search(script.expected, computer.name):
        return 'This script is for a different version of Windows. This computer runs %s.' % computer.name, True
    return '', False


def use_own_libraries():
    """The packaged Linux app brings its own libraries. The programs it starts have to use those of the system."""
    if getattr(sys, 'frozen', False) and platform.system() == 'Linux':
        old = os.environ.pop('LD_LIBRARY_PATH_ORIG', None)
        os.environ.pop('LD_LIBRARY_PATH', None)
        if old:
            os.environ['LD_LIBRARY_PATH'] = old


# --- programs ----------------------------------------------------------------------
def find_bash():
    found = shutil.which('bash')
    if not found:
        found = next((p for p in ('/bin/bash', '/usr/bin/bash', '/usr/local/bin/bash', '/opt/freeware/bin/bash') if os.path.exists(p)), None)
    return found


def find_powershell():
    """Windows PowerShell 5.1 comes first: it is the oldest version the scripts support and the one they are tested with"""
    base = os.path.join(os.environ.get('SystemRoot', r'C:\Windows'), 'System32', 'WindowsPowerShell', 'v1.0', 'powershell.exe')
    return base if os.path.exists(base) else shutil.which('powershell') or shutil.which('pwsh')


def is_admin():
    if WINDOWS:
        import ctypes
        try:
            return bool(ctypes.windll.shell32.IsUserAnAdmin())
        except (AttributeError, OSError):
            return False
    return os.geteuid() == 0


def restart_as_admin(arguments):
    """Windows only: start this program again with administrator rights. False when the user said no."""
    import ctypes
    args = arguments if getattr(sys, 'frozen', False) else [os.path.abspath(sys.argv[0])] + arguments
    return ctypes.windll.shell32.ShellExecuteW(None, 'runas', sys.executable, subprocess.list2cmdline(args), os.getcwd(), 1) > 32


def sudo_ready():
    """Can sudo run without asking for a password?"""
    if not shutil.which('sudo'):
        return False
    r = subprocess.run(['sudo', '-n', 'true'], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return r.returncode == 0


def sudo_password_ok(password):
    """Ask sudo itself. It keeps nothing (-k), so this does not leave the user signed in."""
    r = subprocess.run(['sudo', '-S', '-k', 'true'], input=password + '\n', stdout=subprocess.DEVNULL,
                       stderr=subprocess.PIPE, universal_newlines=True)
    return r.returncode == 0


def has_pkexec():
    """The password window of the Linux desktop. Only of use when a desktop is running to show it."""
    return platform.system() == 'Linux' and bool(shutil.which('pkexec')) and \
        bool(os.environ.get('DISPLAY') or os.environ.get('WAYLAND_DISPLAY')) and bool(os.environ.get('XDG_CURRENT_DESKTOP'))


def open_folder(path):
    if WINDOWS:
        os.startfile(path)
    else:
        opener = 'open' if platform.system() == 'Darwin' else 'xdg-open'
        if not shutil.which(opener):
            raise OSError('There is no program to open a folder. The path is ' + path)
        subprocess.Popen([opener, path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


# --- the app's own settings ----------------------------------------------------------
def config_path():
    if WINDOWS:
        base = os.environ.get('APPDATA') or os.path.expanduser('~')
    elif platform.system() == 'Darwin':
        base = os.path.expanduser('~/Library/Application Support')
    else:
        base = os.environ.get('XDG_CONFIG_HOME') or os.path.expanduser('~/.config')
    return os.path.join(base, 'cis-benchmarks-gui', 'settings.json')


def load_config():
    try:
        with open(config_path(), encoding='utf-8') as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_config(data):
    path = config_path()
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=2)
    except OSError:
        pass        # the app works without it


def find_repo(saved=''):
    """The folder with the benchmarks: the one chosen before, a copy next to the app, or the one the app downloaded"""
    if catalog.is_repo(saved):
        return os.path.abspath(saved)
    folder = os.path.dirname(os.path.abspath(sys.executable if getattr(sys, 'frozen', False) else __file__))
    for _i in range(6):
        for name in ('', 'CIS-Benchmarks-Scripts', 'CIS-Benchmarks-Scripts-main', 'benchmarks'):
            if catalog.is_repo(os.path.join(folder, name)):
                return os.path.join(folder, name) if name else folder
        folder = os.path.dirname(folder)
    for folder in (os.getcwd(), source.place()):
        if catalog.is_repo(folder):
            return os.path.abspath(folder)
    return None
