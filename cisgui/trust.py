"""Did anything change in the downloaded benchmarks? The app runs these scripts as administrator, so it checks each file against
the fingerprint it had when it was downloaded, just before it uses it.

The download writes a list with the SHA-256 of every file (LIST). For the versions this app was tested with, the fingerprint of
that list is here in the code, so for those not even the list can be changed. A copy you chose yourself, such as a git clone, is
yours to change and is not checked.

It cannot protect against someone who can also change this app.

    python3 -m cisgui.trust DIR      print the fingerprint of the benchmarks in DIR, for KNOWN"""
import hashlib
import json
import os
import sys

from .i18n import _

NOTE = '.downloaded.json'       # which version this is: {'commit', 'date', 'files': fingerprint of the list}
LIST = '.files.sha256'          # a line for each file, in the form of sha256sum
KNOWN = {
    '3eb4705fc7d56e1d1df154b4bd2944cebc1d065c': '3aa96671ee829e76c34e8d620117821843d2dc5639dcde5849b3c067c4df2691',
    '48bcd1786c98293bc0e7eb4f0f083c8d1a2c081c': 'a6083e13fbbe82b8ac2fec6a9ac405b35f8dda5888a89936de3eaf62d0c7ff48',
}
_lists = {}                     # {folder: {path in it: SHA-256}}


class Changed(OSError):
    """A file is not what was downloaded"""


def changed_text():
    return _('The downloaded benchmarks were changed, so nothing in them runs. Download them again: Settings, Benchmarks.')


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def about(folder):
    """{'commit', 'date'} of benchmarks this app downloaded, or {} for a copy of your own"""
    try:
        with open(os.path.join(folder, NOTE), encoding='utf-8') as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def make_list(folder):
    """The text of LIST for the files that are there now. Downloads have no hidden files and no .xlsx files"""
    lines = []
    for place, folders, names in os.walk(folder):
        folders.sort()
        for name in names:
            path = os.path.join(place, name)
            inside = os.path.relpath(path, folder).replace(os.sep, '/')
            if not inside.startswith('.') and not name.endswith('.xlsx'):
                with open(path, 'rb') as f:
                    lines.append('%s  %s\n' % (sha256(f.read()), inside))
    return ''.join(sorted(lines, key=lambda line: line[66:]))


def seal(folder, commit, date):
    """Write the list and the note of a fresh download. Raises Changed when a known version has other files than it should"""
    text = make_list(folder)
    mark = sha256(text.encode('utf-8'))
    if KNOWN.get(commit, mark) != mark:
        raise Changed(changed_text())
    with open(os.path.join(folder, LIST), 'w', encoding='utf-8', newline='\n') as f:
        f.write(text)
    with open(os.path.join(folder, NOTE), 'w', encoding='utf-8') as f:
        json.dump({'commit': commit, 'date': date, 'files': mark}, f)
    forget(folder)


def forget(folder):
    """There is a new download in this folder"""
    _lists.pop(os.path.abspath(folder), None)


def checked(folder):
    """{path: SHA-256} of a download, or None for a copy of your own"""
    folder = os.path.abspath(folder)
    note = about(folder)
    if not note.get('commit'):
        return None
    if not note.get('files'):       # downloaded by version 1.2 of this app, which made no list: make it now
        seal(folder, note['commit'], note.get('date', ''))
        note = about(folder)
    if folder not in _lists:
        try:
            with open(os.path.join(folder, LIST), 'rb') as f:
                data = f.read()
        except OSError:
            data = b''
        if sha256(data) != KNOWN.get(note['commit'], note.get('files')):
            raise Changed(changed_text())
        _lists[folder] = {line[66:]: line[:64] for line in data.decode('utf-8').split('\n') if line}
    return _lists[folder]


def home_of(path):
    """The folder of the benchmarks that a script or JSON file is in: DIR/category/benchmark/file"""
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(path))))


def check(path, mark=None):
    """Raise Changed when this file is not what was downloaded. mark: the SHA-256 of what was read from it before"""
    folder = home_of(path)
    known = checked(folder)
    if known is None:
        return
    if mark is None:
        with open(path, 'rb') as f:
            mark = sha256(f.read())
    if known.get(os.path.relpath(os.path.abspath(path), folder).replace(os.sep, '/')) != mark:
        raise Changed(_('This file was changed after the download, so it does not run: %s. Download the benchmarks again: Settings, Benchmarks.') % path)


def read(path):
    """The bytes of a file, after the same check. What is used is what was checked"""
    with open(path, 'rb') as f:
        data = f.read()
    check(path, sha256(data))
    return data


if __name__ == '__main__':
    print(sha256(make_list(sys.argv[1]).encode('utf-8')))
