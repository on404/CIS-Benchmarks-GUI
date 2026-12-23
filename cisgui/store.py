"""What the app keeps for each benchmark: decisions of a person. A folder for each benchmark version keeps the reports of
two versions apart, because their scripts can have the same name."""
import datetime
import getpass
import json
import os
import re
import tempfile

from . import catalog

DATE = '%Y-%m-%d'
# A value with one of these words in its name is never saved
SECRET = re.compile(r'pass|secret|key|token|hash|encrypted|credential|private', re.I)


def folder_for(results, benchmark, computer=''):
    """The folder with the reports and backups of one benchmark, on this computer or another one"""
    base = os.path.join(results, 'computers', file_name(computer)) if computer else results
    return os.path.join(base, benchmark.folder)


def file_name(text):
    return re.sub(r'[^A-Za-z0-9._@-]', '_', text).lstrip('.-') or '_'


def make(folder):
    """Reports can say how a computer is set up, and backups hold more, so only this user can open the folder"""
    if not os.path.isdir(folder):
        os.makedirs(folder, mode=0o700)
    return folder


def write_json(path, data):
    """Write it next to the file first, so a full disk or a crash does not leave half a file"""
    make(os.path.dirname(path))
    handle, part = tempfile.mkstemp(prefix='.part-', dir=os.path.dirname(path))
    try:
        with os.fdopen(handle, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=2, ensure_ascii=False, sort_keys=True)
        os.replace(part, path)
    except OSError:
        if os.path.exists(part):
            os.remove(part)
        raise


def read_json(path, default):
    try:
        with open(path, encoding='utf-8') as f:
            data = json.load(f)
        return data if isinstance(data, type(default)) else default
    except (OSError, ValueError):
        return default


def user():
    try:
        return getpass.getuser()
    except (KeyError, OSError, ImportError):
        return ''


def as_date(text):
    try:
        return datetime.datetime.strptime(text, DATE).date()
    except (TypeError, ValueError):
        return None


class Decisions:
    """decisions.json in the folder of a benchmark:
    accepted: {number: {reason, by, date, until}}   settings that may fail, and why
    marked:   {number: {result, note, by, date}}    settings a person checked by hand
    values:   {'<user>': 'admin'}                   values filled in before, except secrets"""

    def __init__(self, folder):
        self.path = os.path.join(folder, 'decisions.json')
        data = read_json(self.path, {})
        self.accepted, self.marked, self.values = (data.get(k) if isinstance(data.get(k), dict) else {} for k in ('accepted', 'marked', 'values'))

    def save(self):
        write_json(self.path, {'accepted': self.accepted, 'marked': self.marked, 'values': self.values})

    def accept(self, numbers, reason, until=''):
        for number in numbers:
            self.accepted[number] = {'reason': reason, 'by': user(), 'date': datetime.date.today().strftime(DATE), 'until': until}
        self.save()

    def take_back(self, numbers):
        for number in numbers:
            self.accepted.pop(number, None)
        self.save()

    def mark(self, number, result, note=''):
        if result:
            self.marked[number] = {'result': result, 'note': note, 'by': user(), 'date': datetime.datetime.now().strftime(DATE + ' %H:%M')}
        else:
            self.marked.pop(number, None)
        self.save()

    def remember(self, values):
        self.values.update({k: v for k, v in values.items() if v and not SECRET.search(k)})
        self.save()

    def is_accepted(self, number, today=None):
        entry = self.accepted.get(number)
        until = as_date(entry.get('until')) if entry else None
        return bool(entry) and (until is None or until >= (today or datetime.date.today()))


# --- copies of a script, changed for one run -----------------------------------------------
VALUE = re.compile(r'[^\W_][\w./:@,+=%~-]*(?: [\w./:@,+=%~-]+)*|[/.~_][\w./:@,+=%~-]*')


def wrong_value(hole, value, settings):
    """Why this value cannot be filled in, or ''. The value ends up in commands that run as root, so only plain characters are
    allowed, and spaces only where the command has it between quotes."""
    from .auditscript import open_quote
    if not VALUE.fullmatch(value):
        return 'characters'
    if ' ' in value:
        for s in settings:
            for line in (s.code + '\n' + s.check).split('\n'):
                at = line.find(hole)
                while at >= 0:
                    if not open_quote(line[:at]):
                        return 'space'
                    at = line.find(hole, at + 1)
    return ''


def prepared_copy(script, folder, values=None, only=(), without=()):
    """Write a copy of a script with values filled in for the settings in only, or without the rules in without.
    It keeps its name, because the script names its report and backup after it. Returns the path."""
    with open(script.path, encoding='utf-8-sig', newline='') as f:
        text = f.read()
    ends = '\r\n' if '\r\n' in text else '\n'
    text = text.replace('\r\n', '\n')
    only, without = set(only), set(without)

    def fill(m):
        block = m.group(0)
        if m.group('id') in only:
            for hole, value in (values or {}).items():
                block = block.replace(hole, value)
        return block
    if values:
        text = (catalog.BLOCK if script.kind == catalog.SHELL else catalog.APP_RULE).sub(fill, text)
    if without:
        kept, left_out = [], set()
        for line in text.split('\n'):
            m = re.match(r"    @\{ Id = '([^']+)'", line)
            if m and m.group(1) in without:
                left_out.add(m.group(1))
            else:
                kept.append(line)
        if left_out != without:         # never run a script that would change what it has to leave alone
            raise ValueError('Not in this script: ' + ', '.join(sorted(without - left_out)))
        text = '\n'.join(kept)
    place = tempfile.mkdtemp(prefix='.prepared-', dir=make(folder))
    path = os.path.join(place, os.path.basename(script.path))
    with open(path, 'w', encoding='utf-8-sig' if script.path.endswith('.ps1') else 'utf-8', newline='') as f:
        f.write(text.replace('\n', ends))
    os.chmod(path, 0o700)
    return path
