"""Find the benchmarks in a copy of on404/CIS-Benchmarks-Scripts and read their scripts and JSON files. No window code here."""
import hashlib
import json
import os
import re

CATEGORIES = ['Operating Systems', 'Desktop Software', 'Server Software', 'Cloud Providers', 'Network Devices',
              'Mobile Devices', 'DevSecOps Tools', 'Storage Devices', 'DISA STIG', 'Uncategorized']
LEVELS = {'l1': 'Level 1', 'l2': 'Level 2', 'bl': 'BitLocker', 'ng': 'Next Generation', 'cat1': 'Category I',
          'cat2': 'Category II', 'cat3': 'Category III', 'stig': 'STIG only', 'all': 'All settings'}
PROFILES = ['server', 'workstation', 'master', 'worker', 'edge']
ROLES = {'DC': 'domain controllers', 'MS': 'member servers'}

# The kinds of script in the benchmarks repo
SHELL = 'shell'            # .sh: --show, --check, --apply, --undo
REGISTRY = 'registry'      # .ps1 with -Audit, -WhatIf and -Undo
APP = 'app'                # .ps1 with -Show and -Apply -Only (Exchange, IIS, Microsoft 365, VMware)
COMMANDS = 'commands'      # .cfg, .sql, .txt: text to paste, every line commented out

# The same pattern as tools/check_repo.py in the benchmarks repo
BLOCK = re.compile(
    r"(?:^check_for <<'CIS_CHECK'\n(?P<check>.*?)\nCIS_CHECK\n)?"
    r"^setting (?P<id>\S+) (?P<role>\S+) (?P<state>ready|review) '(?P<title>(?:[^']|'\\'')*)' "
    r"'(?P<reason>(?:[^']|'\\'')*)' <<'CIS_COMMANDS'\n(?P<code>.*?)\nCIS_COMMANDS$", re.M | re.S)
WANT = re.compile(r"^NEED_ROOT=(\d); WANT_SYSTEM='([^']*)'; WANT_ID='([^']*)'; WANT_VERSION='([^']*)'", re.M)
APP_RULE = re.compile(r"^    @\{ Id = '(?P<id>[^']+)'; Title = '(?P<title>(?:[^']|'')*)'; Why = '(?P<why>(?:[^']|'')*)'; "
                      r"Code = @'\n(?P<code>.*?)\n'@ \}", re.M | re.S)
RULE_FIELD = re.compile(r"(\w+) = ('(?:[^']|'')*'|@\((?:'(?:[^']|'')*'|[^')])*\)|[^;}]+?)\s*(?:;|\})")
COMMAND_HEAD = re.compile(r'^(\S+) === (\S+) \| (\w+) \| (.*)$')
# A value the user has to fill in, such as <server> or {interface}. The scripts refuse to run a setting that has one,
# so these are the patterns the scripts use themselves (for COMMANDS: tools/cis_commands.py in the benchmarks repo)
HOLES = {SHELL: re.compile(r'(?<!<)<[A-Za-z][^<>\n]*>'),
         APP: re.compile(r"<'?[A-Za-z][^<>\n]*>"),
         COMMANDS: re.compile(r'<[\'"]?[A-Za-z][^<>\n]*>|\{[A-Za-z][^{}\n]*\}')}
# Filling in a value takes away the reason a script refuses a setting. So the app offers it only when the open value is all that
# is missing: not when the benchmarks repo says the commands are incomplete or examples, when they hold example text, or when they delete
UNFIT = re.compile(r'not a command|alternatives|depends on|wrapped lines|rejoined|example|has to be edited|restarts the computer|removes data|'
                   r'have to set first|can be done by hand')
UNFIT_CODE = re.compile(r'^\s*(?:[A-Z][a-z]+\b(?: |:|$)|\.\.\.|-)|\b(?:rm|mkfs\S*|dd|reboot|shutdown|halt|wipefs|fdisk|parted|lvcreate|lvremove|userdel|groupdel)\s|'
                        r'\b(?:DROP|delete|destroy|terminate)\b|Delete[A-Z]|</?em>|passwd -d', re.M)
FOLDER = re.compile(r'^(?:CIS-)?(.*?)(?:-v(\d+(?:\.\d+)*))?(-archive)?$')


def read(path):
    with open(path, encoding='utf-8-sig', errors='replace') as f:
        return f.read().replace('\r\n', '\n')


def is_repo(path):
    return bool(path) and os.path.isfile(os.path.join(path, 'BENCHMARKS.md')) and \
        os.path.isdir(os.path.join(path, 'Operating Systems'))


def number_key(number):
    """Sort 1.2 before 1.10"""
    return [(0, int(x), '') if x.isdigit() else (1, 0, x) for x in re.split(r'[.\-]', number)]


PLAIN = set('a access all an at audit auditing authentication auto automatic events filesystem idle inactive local login logging minimum maximum no only '
            'package password permissions remote rate root running session source strong successful system the time unsuccessful update updates users weak'.split())


def short(title):
    """Nearly every title starts with "Ensure" or "The operating system must" and ends with "(Automated)". Without them the list is
    easier to scan. The details have the full title"""
    text = re.sub(r' \((Automated|Manual)\)$', '', title)
    text = re.sub(r'^Ensure (?:that )?', '', text)
    text = re.sub(r'^[A-Z][A-Z0-9]{2,}-\d[\w-]* (?=\S)', '', text)               # the ID of a STIG, such as UBTU-24-100030
    text = re.sub(r'^The operating system must ', 'Must ', text)
    first = text.split(' ')[0]
    return text[:1].upper() + text[1:] if first in PLAIN else text


class Setting:
    """One recommendation as a script holds it, or as only the JSON holds it (state 'hand')."""
    __slots__ = ('number', 'title', 'state', 'role', 'reason', 'code', 'check', 'script')

    def __init__(self, number, title, state, role='all', reason='', code='', check='', script=None):
        self.number = number
        self.title = title
        self.state = state          # ready, review or hand
        self.role = role            # all, a profile (server, workstation...), or DC / MS on Windows
        self.reason = reason        # why it is marked review
        self.code = code
        self.check = check
        self.script = script

    @property
    def holes(self):
        pattern = HOLES.get(self.script.kind) if self.script else None
        return sorted(set(pattern.findall(self.code))) if pattern else []


    @property
    def fillable(self):
        """Can the app fill in the values and run it?"""
        code = re.sub(r'\\\n\s*', ' ', self.code)      # one line for a command that goes on over more
        return bool(self.script) and self.script.kind == SHELL and bool(self.holes) and not UNFIT.search(self.reason) and not UNFIT_CODE.search(code)


class Script:
    def __init__(self, path):
        self.path = path
        self.name, ext = os.path.splitext(os.path.basename(path))
        self.prefix = self.name.split('_')[0]
        self.level = LEVELS.get(self.prefix, self.name)
        self.need_root = True
        self.want = ('', '', '')    # system, distribution, version (shell scripts)
        self.expected = ''          # pattern for the name of Windows (registry scripts)
        self.needs = ''             # what an application script has to be connected to
        self._settings = None
        with open(path, encoding='utf-8-sig', errors='replace') as f:
            head = f.read(5000).replace('\r\n', '\n')
        if ext == '.sh':
            self.kind = SHELL
            m = WANT.search(head)
            if m:
                self.need_root = m.group(1) == '1'
                self.want = m.groups()[1:]
        elif ext == '.ps1' and '[switch]$Audit' in head:
            self.kind = REGISTRY
            m = re.search(r"^\$expected = '(.*)'$", head, re.M)
            self.expected = m.group(1) if m else ''
        elif ext == '.ps1':
            self.kind = APP
            m = re.search(r'^  Needs: (.*)$', head, re.M)
            self.needs = m.group(1) if m else ''
        else:
            self.kind = COMMANDS

    @property
    def folder(self):
        return os.path.dirname(self.path)

    @property
    def settings(self):
        if self._settings is None:
            reader = {SHELL: read_shell, REGISTRY: read_registry, APP: read_app, COMMANDS: read_commands}[self.kind]
            self._settings = reader(self, read(self.path))
        return self._settings

    @property
    def profiles(self):
        return [p for p in PROFILES if any(s.role == p for s in self.settings)]


class Benchmark:
    def __init__(self, root, category, folder):
        self.category = category
        self.folder = folder
        self.path = os.path.join(root, category, folder)
        m = FOLDER.match(folder)
        self.product = m.group(1).replace('-', ' ').replace('Stand alone', 'Stand-alone')
        self.version = m.group(2) or ''
        self.archived = bool(m.group(3))
        files = sorted(os.listdir(self.path))
        self.json_path = next((os.path.join(self.path, f) for f in files if f.endswith('.json')), None)
        order = list(LEVELS)
        self.scripts = [Script(os.path.join(self.path, f)) for f in files if f.endswith(('.sh', '.ps1', '.cfg', '.sql', '.txt'))]
        self.scripts.sort(key=lambda s: (order.index(s.prefix) if s.prefix in order else 99, s.name))
        self._records, self.mark = None, None     # mark: the SHA-256 of the JSON file the records came from

    @property
    def label(self):
        return self.product + (' v' + self.version if self.version else '') + (' (archived)' if self.archived else '')

    @property
    def records(self):
        """{number: the recommendation as in the JSON file}"""
        if self._records is None:
            data = {}
            if self.json_path:
                with open(self.json_path, 'rb') as f:
                    text = f.read()
                self.mark = hashlib.sha256(text).hexdigest()
                data = json.loads(text.decode('utf-8'))
            self._records = {r['Number']: r for r in data.get('recommendations', [])}
        return self._records

    def everything(self):
        """Every recommendation once. Those no script holds have state 'hand'."""
        held = {}
        for script in self.scripts:
            for s in script.settings:
                held.setdefault(s.number, s)
        return [held.get(n) or Setting(n, r['Title'], 'hand') for n, r in self.records.items()]

    def forget(self):
        """Give back the memory of a benchmark that is no longer shown"""
        self._records = None
        for s in self.scripts:
            s._settings = None


def load(root):
    out = []
    for category in CATEGORIES:
        base = os.path.join(root, category)
        if not os.path.isdir(base):
            continue
        for folder in sorted(os.listdir(base), key=str.lower):
            if os.path.isdir(os.path.join(base, folder)):
                out.append(Benchmark(root, category, folder))
    return out


# --- one reader for each kind of script -------------------------------------------
def read_shell(script, text):
    def plain(s):
        return s.replace("'\\''", "'")
    return [Setting(m.group('id'), plain(m.group('title')), m.group('state'), m.group('role'), plain(m.group('reason')),
                    m.group('code'), m.group('check') or '', script) for m in BLOCK.finditer(text)]


def fields(line):
    """The fields of one PowerShell rule: @{ Id = '1.1'; Key = '...'; Value = 1 }"""
    out = {}
    for name, value in RULE_FIELD.findall(line.strip()[2:]):
        value = value.strip()
        if value.startswith("'"):
            value = value[1:-1].replace("''", "'")
        elif value.startswith('@('):
            quoted = re.findall(r"'((?:[^']|'')*)'", value)
            value = [x.replace("''", "'") for x in quoted] or [x.strip() for x in value[2:-1].split(',') if x.strip()]
        out[name] = value
    return out


def describe_rule(rule, users):
    """One rule as a line a person can read"""
    value = rule.get('Value', '')
    text = ', '.join(value) if isinstance(value, list) else str(value)
    if 'Section' in rule:
        if rule['Section'] == 'Audit':
            return '%s: %s' % (rule['Name'], {'0': 'No Auditing', '1': 'Success', '2': 'Failure', '3': 'Success and Failure'}.get(text, text))
        return '%s: %s = %s' % (rule['Section'], rule['Name'], text or '(no one)')
    where = ('HKU\\<each user>\\' if users else 'HKLM\\') + rule.get('Key', '')
    if rule.get('Type') == 'Delete':
        return '%s\n    remove %s' % (where, rule.get('Name', ''))
    extra = ''
    if 'Allow' in rule:
        extra = '    (also accepted: %s)' % ', '.join(rule['Allow'])
    elif 'Min' in rule and 'Max' in rule:
        extra = '    (accepted: %s to %s)' % (rule['Min'], rule['Max'])
    elif 'Min' in rule:
        extra = '    (accepted: %s or more)' % rule['Min']
    elif 'Max' in rule:
        extra = '    (accepted: %s or less)' % rule['Max']
    return '%s\n    %s = %s  %s%s' % (where, rule.get('Name', ''), text or '(empty)', rule.get('Type', ''), extra)


def read_registry(script, text):
    """Rules with the same number are one setting. The title is in the comment above the rule."""
    out = {}
    title, users = '', False
    for line in text.split('\n'):
        m = re.match(r'^\$\w+(hklm|hku|policy) = @\($', line)
        if m:
            users = m.group(1) == 'hku'
        elif re.match(r'^    # \d', line):
            title = line[6:].partition(' ')[2]
        elif line.startswith("    @{ Id = '"):
            rule = fields(line)
            number = rule['Id']
            if number not in out:
                review = rule.get('Review') == '$true'
                out[number] = Setting(number, title, 'review' if review else 'ready', rule.get('Role') or 'all',
                                      'it can lock people out, so it runs only when you choose it' if review else '', '', '', script)
            out[number].code += ('\n' if out[number].code else '') + describe_rule(rule, users)
    return list(out.values())


def read_app(script, text):
    return [Setting(m.group('id'), m.group('title').replace("''", "'"), 'review', 'all', m.group('why').replace("''", "'"),
                    m.group('code'), '', script) for m in APP_RULE.finditer(text)]


def read_commands(script, text):
    """The same rules as tools/cis_commands.py in the benchmarks repo"""
    out, mark = [], ''
    for line in text.split('\n'):
        m = COMMAND_HEAD.match(line)
        if m:
            mark = m.group(1)
            out.append(Setting(m.group(2), m.group(4), 'review', script=script))
        elif out and line.startswith(mark + ' why: ') and not out[-1].reason:
            out[-1].reason = line[len(mark) + 6:]
        elif out and line.startswith(mark):
            out[-1].code += ('\n' if out[-1].code else '') + line[len(mark) + 1:]
    for s in out:
        s.code = s.code.strip('\n')
    return out
