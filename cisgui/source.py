"""Where the benchmarks come from. They are not part of this app: they are in another repo, on404/CIS-Benchmarks-Scripts.

The app downloads the version it was tested with, named by its commit. A newer one comes only when you ask for it, because the
app runs these scripts, some of them as administrator. A copy you have yourself, such as a git clone, works too."""
import datetime
import http.client
import json
import os
import platform
import re
import shutil
import ssl
import stat
import tempfile
import urllib.error
import urllib.request
import zipfile

from . import VERSION, catalog, trust
from .i18n import _
from .trust import about      # noqa: F401  (which version was downloaded)

REPO = 'on404/CIS-Benchmarks-Scripts'
APP = 'on404/CIS-Benchmarks-GUI'
TESTED = '48bcd1786c98293bc0e7eb4f0f083c8d1a2c081c'      # its fingerprint is in trust.KNOWN
TESTED_DATE = '2026-12-23'
LIMIT = 500 * 1024 * 1024       # a download or a folder far over what the benchmarks need is not them


class SourceError(Exception):
    pass


class Stopped(SourceError):
    pass


def place():
    """The folder the app downloads to. Short, because Windows has a limit of 260 characters for a path"""
    if os.name == 'nt':
        base = os.environ.get('LOCALAPPDATA') or os.path.expanduser('~')
        return os.path.join(base, 'CIS-GUI', 'benchmarks')
    if platform.system() == 'Darwin':
        return os.path.expanduser('~/Library/Application Support/cis-benchmarks-gui/benchmarks')
    return os.path.join(os.environ.get('XDG_DATA_HOME') or os.path.expanduser('~/.local/share'), 'cis-benchmarks-gui', 'benchmarks')


def context():
    """Check certificates. A Python from python.org on a Mac, and a packaged app, do not know where the system keeps them"""
    out = ssl.create_default_context()
    for path in ('/etc/ssl/cert.pem', '/etc/ssl/certs/ca-certificates.crt', '/etc/pki/tls/certs/ca-bundle.crt', '/etc/ssl/ca-bundle.pem'):
        if os.path.exists(path):
            try:
                out.load_verify_locations(cafile=path)
            except (OSError, ssl.SSLError):
                pass
    return out


def fetch(url):
    try:
        return urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'CIS-Benchmarks-GUI'}), timeout=60, context=context())
    except urllib.error.HTTPError as e:
        raise SourceError(_('GitHub answered with error %d.') % e.code)
    except (urllib.error.URLError, OSError) as e:
        raise SourceError(_('GitHub could not be reached: %s') % getattr(e, 'reason', e))


def newest():
    """(commit, date) of the newest benchmarks. GitHub answers this question only 60 times an hour for one internet address, so in
    an office, or on a shared computer, it can refuse. The feed of the same commits has no such limit."""
    try:
        return ask('https://api.github.com/repos/%s/commits/main' % REPO, from_api)
    except SourceError:
        return ask('https://github.com/%s/commits/main.atom' % REPO, from_feed)


def from_api(text):
    data = json.loads(text)
    return data['sha'], data['commit']['committer']['date'][:10]


def from_feed(text):
    """The first commit in the feed is the newest"""
    found = re.search(r'<entry>.*?Commit/([0-9a-f]{40})</id>.*?<updated>(\d{4}-\d\d-\d\d)T', text, re.S)
    if not found:
        raise ValueError('no commit')
    return found.group(1), found.group(2)


def same_benchmarks(old, new):
    """True when nothing the app uses changed between two versions, for example only the README. None when GitHub does not say"""
    try:
        with fetch('https://api.github.com/repos/%s/compare/%s...%s' % (REPO, old, new)) as answer:
            files = [f['filename'] for f in json.loads(answer.read(16 * 1024 * 1024).decode('utf-8'))['files']]
    except (SourceError, OSError, http.client.HTTPException, ValueError, KeyError, TypeError):
        return None
    # GitHub names 300 files at most
    return len(files) < 300 and not any(name.split('/')[0] in catalog.CATEGORIES for name in files)


def newer_app():
    """The number of a newer version of this app, or ''. GitHub sends the address of the newest release"""
    try:
        with fetch('https://github.com/%s/releases/latest' % APP) as answer:
            found = re.search(r'/releases/tag/v(\d+(?:\.\d+){1,3})$', answer.geturl())
    except (OSError, http.client.HTTPException) as e:
        raise SourceError(_('GitHub could not be reached: %s') % e)

    def parts(text):
        return [int(x) for x in text.split('.')]
    return found.group(1) if found and parts(found.group(1)) > parts(VERSION) else ''


def ask(url, read):
    try:
        with fetch(url) as answer:
            commit, date = read(answer.read(4 * 1024 * 1024).decode('utf-8'))
        datetime.datetime.strptime(date, '%Y-%m-%d')
        if not re.match(r'[0-9a-f]{40}$', commit):
            raise ValueError(commit)
        return commit, date
    except (ValueError, KeyError, TypeError):
        raise SourceError(_('GitHub gave an answer the app does not understand.'))
    except (OSError, http.client.HTTPException) as e:       # the connection broke while reading
        raise SourceError(_('GitHub could not be reached: %s') % e)


def download(commit=TESTED, date=TESTED_DATE, folder=None, say=lambda done, total: None, stopped=lambda: False):
    """Download one version and put it in place of the one before. say gets the bytes so far. Returns the folder."""
    folder = folder or place()
    parent = os.path.dirname(folder)
    os.makedirs(parent, mode=0o700, exist_ok=True)
    work = tempfile.mkdtemp(prefix='new', dir=parent)
    try:
        path, done = os.path.join(work, 'z'), 0
        with fetch('https://codeload.github.com/%s/zip/%s' % (REPO, commit)) as answer, open(path, 'wb') as f:
            total = int(answer.headers.get('Content-Length') or 0)
            while True:
                try:
                    part = answer.read(256 * 1024)
                except (OSError, http.client.HTTPException) as e:
                    raise SourceError(_('GitHub could not be reached: %s') % e)
                if not part:
                    break
                if stopped():
                    raise Stopped(_('The download was stopped.'))
                f.write(part)
                done += len(part)
                if done > LIMIT:
                    raise SourceError(_('This download is not the benchmarks.'))
                say(done, total)
        fresh = os.path.join(work, 'b')
        unpack(path, fresh, commit, stopped)
        check(fresh)
        try:
            trust.seal(fresh, commit, date)
        except trust.Changed:           # GitHub sent something else than the version this app was tested with
            raise SourceError(_('This download is not the benchmarks.'))
        put_in_place(fresh, folder, os.path.join(work, 'old'))
        trust.forget(folder)
        return folder
    finally:
        shutil.rmtree(work, ignore_errors=True)


def unpack(path, folder, commit, stopped=lambda: False):
    """Unpack the zip from GitHub without the spreadsheets, which hold the same text as the JSON files. Only plain files and
    folders inside the one folder of the zip: nothing in it can be written somewhere else."""
    try:
        with zipfile.ZipFile(path) as z:
            if z.comment.decode('ascii', 'replace') != commit:
                raise SourceError(_('This download is not the benchmarks.'))
            size = 0
            for item in z.infolist():
                if stopped():
                    raise Stopped(_('The download was stopped.'))
                parts = item.filename.split('/')[1:]
                if not parts or not parts[-1]:
                    continue                    # a folder
                if any(p in ('', '.', '..') or '\\' in p or ':' in p for p in parts):
                    raise SourceError(_('This download is not the benchmarks.'))
                mode = item.external_attr >> 16
                if parts[0].startswith('.') or parts[-1].endswith('.xlsx') or stat.S_ISLNK(mode):
                    continue
                size += item.file_size
                if size > LIMIT:
                    raise SourceError(_('This download is not the benchmarks.'))
                target = os.path.join(folder, *parts)
                os.makedirs(os.path.dirname(target), exist_ok=True)
                with z.open(item) as source, open(target, 'wb') as f:
                    shutil.copyfileobj(source, f)
                if mode & 0o111:
                    os.chmod(target, 0o755)
    except (zipfile.BadZipFile, EOFError, ValueError) as e:
        raise SourceError(_('The download is damaged: %s') % e)


def check(folder):
    """Can this version of the app read them? A newer script with another layout would show no settings"""
    if not catalog.is_repo(folder):
        raise SourceError(_('This download is not the benchmarks.'))
    benchmarks = catalog.load(folder)
    scripts = [s for b in benchmarks for s in b.scripts]
    empty = sum(1 for s in scripts if not s.settings)
    if not scripts or empty * 50 > len(scripts):
        raise SourceError(_('These benchmarks need a newer version of the app.'))


def put_in_place(fresh, folder, old):
    """Swap the folders. When the second step fails, the benchmarks from before come back"""
    there = os.path.isdir(folder)
    try:
        if there:
            os.rename(folder, old)
        try:
            os.rename(fresh, folder)
        except OSError:
            if there:
                os.rename(old, folder)
            raise
    except OSError as e:
        raise SourceError(_('The benchmarks could not be saved: %s') % e)
