"""Read the reports the scripts write, put them together with what a person decided, compare two dates, and write an HTML report."""
import collections
import csv
import datetime
import html
import os
import re

from .i18n import _, n_

# how: '' for the script's own check, 'benchmark' for a test from the benchmark text, 'person' for a mark by hand
Result = collections.namedtuple('Result', 'result detail how date')
Result.__new__.__defaults__ = ('', '', None)
NONE = Result('')
MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December']


def when(stamp):
    for form in ('%Y%m%d-%H%M%S', '%Y-%m-%d %H:%M', '%Y-%m-%d'):
        try:
            return datetime.datetime.strptime(stamp, form)
        except (TypeError, ValueError):
            pass
    return None


def stamp(moment):
    return moment.strftime('%Y%m%d-%H%M%S')


def nice(moment, time=True):
    if not moment:
        return ''
    day = _('%d %s %d') % (moment.day, _(MONTHS[moment.month - 1]), moment.year)
    return _('%s, %s') % (day, moment.strftime('%H:%M')) if time else day


def files(folder, pattern):
    """[(date, path, match)], newest first"""
    out = []
    try:
        names = os.listdir(folder)
    except OSError:
        return []
    for name in names:
        m = re.match(pattern, name)
        moment = when(m.group('stamp')) if m else None
        if moment:
            out.append((moment, os.path.join(folder, name), m))
    return sorted(out, key=lambda x: (x[0], x[1]), reverse=True)


BACKUP = r'^(?P<name>.+)-backup-(?P<stamp>\d{8}-\d{6})(?P<ext>\.json)?$'


def audits(folder, name, kind='(?:check|audit)'):
    return files(folder, r'^%s-%s-(?P<stamp>\d{8}-\d{6})\.csv$' % (re.escape(name), kind))


def backups(folder):
    """Folders made by the shell scripts and .json files made by the Windows scripts. Match group 'name' is the script."""
    return files(folder, BACKUP)


def all_backups(results, benchmarks):
    """[(date, path, benchmark or None, script or None, name)] in the folder of every benchmark, and loose in the results folder"""
    known = {b.folder: b for b in benchmarks}
    out = [(moment, path, None, m.group('name')) for moment, path, m in backups(results)]
    try:
        names = [n for n in os.listdir(results) if n in known]
    except OSError:
        names = []
    for name in names:
        out += [(moment, path, known[name], m.group('name')) for moment, path, m in backups(os.path.join(results, name))]
    named = collections.defaultdict(list)
    for b in benchmarks:
        for s in b.scripts:
            named[s.name].append((b, s))
    rows = []
    for moment, path, b, name in out:
        hits = [x for x in named[name] if b is None or x[0] is b]
        b, s = hits[0] if len(hits) == 1 or b else (None, hits[0][1]) if hits else (b, None)
        rows.append((moment, path, b, s, name))
    return sorted(rows, key=lambda r: r[0], reverse=True)


def read(path):
    """{number: Result} from a report of either kind"""
    out = {}
    with open(path, encoding='utf-8-sig', newline='', errors='replace') as f:
        for row in csv.DictReader(f):
            if 'number' in row:         # shell scripts and write(): number,state,result,title,detail
                out[row['number']] = Result(row['result'], '' if row['result'] == 'manual' and row['detail'].startswith('check by hand') else row.get('detail') or '')
            elif 'Number' in row:       # Windows: one row for each registry value, so one setting can have more
                number, result = row['Number'], row['Result']
                detail = _('%s is %s, should be %s') % (row['Name'], row['Actual'], row['Expected'])
                old = out.get(number)
                if old is not None:
                    result, detail = 'fail' if 'fail' in (old.result, result) else 'pass', old.detail + '\n' + detail
                out[number] = Result(result, detail)
    return out


def write(path, settings, results):
    """Write results the app made itself, in the form of the shell scripts"""
    with open(path, 'w', encoding='utf-8', newline='') as f:
        w = csv.writer(f)
        w.writerow(['number', 'state', 'result', 'title', 'detail'])
        for s in settings:
            if s.number in results:
                r = results[s.number]
                w.writerow([s.number, s.state, r.result, s.title, r.detail])


def try_read(path):
    try:
        return read(path)
    except (OSError, KeyError, csv.Error):
        return {}               # written by root and not readable, or not a report


class State:
    """What is known about one script at one moment: the newest report that covers most settings, with newer reports of a few
    settings on top, and the tests from the benchmark text"""

    def __init__(self, folder, name, count, until=None):
        self.check, self.extra, self.moment = {}, {}, None
        found = [x for x in audits(folder, name) if until is None or x[0] <= until]
        newer = []
        for moment, path, _m in found[:30]:
            rows = try_read(path)
            if rows:
                newer.append((moment, rows))
                self.moment = self.moment or moment
            if len(rows) * 2 >= count:
                break
        for moment, rows in reversed(newer):
            self.check.update({n: r._replace(date=moment) for n, r in rows.items()})
        for moment, path, _m in reversed([x for x in audits(folder, name, 'extra') if until is None or x[0] <= until][:5]):
            self.extra.update({n: r._replace(how='benchmark', date=moment) for n, r in try_read(path).items()})

    def result(self, number, decisions=None):
        """Which result counts: the script's own check, else the newest of a test from the benchmark text and a mark by hand.
        A setting that may fail is 'accepted'."""
        out = self.check.get(number, NONE)
        if out.result in ('', 'manual'):
            extra = self.extra.get(number)
            if extra and (extra.result != 'manual' or out.result == 'manual'):
                out = extra
            mark = decisions.marked.get(number) if decisions else None
            if mark and (out.result in ('', 'manual') or when(mark['date']) and out.date and when(mark['date']) > out.date):
                note = _('Marked by %s') % mark['by'] if mark.get('by') else _('Marked by hand')
                out = Result(mark['result'], note + (': ' + mark['note'] if mark.get('note') else ''), 'person', when(mark['date']))
        if out.result in ('fail', 'manual', 'failed') and decisions and decisions.is_accepted(number):
            out = out._replace(result='accepted')
        return out

    def results(self, numbers, decisions=None):
        out = {n: self.result(n, decisions) for n in numbers}
        return {n: r for n, r in out.items() if r.result}


_sizes = {}         # {(path, changed, size): number of settings in this report}


def settings_in(path):
    """How many settings a report has. Remembered, because after a year of audits there are hundreds of reports"""
    try:
        info = os.stat(path)
    except OSError:
        return 0
    key = (path, info.st_mtime_ns, info.st_size)
    if key not in _sizes:
        _sizes[key] = len(try_read(path))
    return _sizes[key]


def full_audits(folder, name, count, limit=None):
    """The dates of the reports that cover most settings, newest first. limit: stop after this many"""
    out = []
    for moment, path, _m in audits(folder, name):
        if limit is not None and len(out) >= limit:
            break
        if settings_in(path) * 2 >= count:
            out.append(moment)
    return out


def compare(old, new, settings):
    """(got worse, got better, other changes): [(setting, old result, new result)]. From "To check" to "Fail" is another
    change, not a worse one: the setting was only not tested before."""
    worse, better, other = [], [], []
    good, bad = ('pass', 'accepted'), ('fail', 'failed')
    for s in settings:
        a, b = old.get(s.number, NONE).result, new.get(s.number, NONE).result
        if a == b or not a or not b:
            continue
        (worse if b in bad and a in good else better if b == 'pass' and a in bad else other).append((s, a, b))
    return worse, better, other


WORDS = {'pass': 'Pass', 'fail': 'Fail', 'manual': 'To check', 'accepted': 'Accepted', '': 'Not checked'}
STYLE = '''
:root { --ink:#17212b; --muted:#566370; --line:#d0d8df; --page:#fff; --pass:#2c7a4b; --fail:#b3261e; --manual:#64748c; --accepted:#8a5a0c; --none:#b7c1cb }
@media (prefers-color-scheme: dark) { :root { --ink:#e3e9ef; --muted:#98a6b4; --line:#2e3a46; --page:#12181f;
  --pass:#5dbb84; --fail:#f0857c; --manual:#8c9fba; --accepted:#dba94e; --none:#4a5866 } }
body { font:15px/1.5 system-ui,"Segoe UI",sans-serif; color:var(--ink); background:var(--page); max-width:1000px; margin:40px auto; padding:0 20px }
h1 { font-size:26px; margin:0 0 4px } h2 { font-size:18px; margin:36px 0 8px } p { margin:4px 0; color:var(--muted) }
.strip { display:flex; height:26px; margin:22px 0 10px; gap:1px } .strip i { flex:1; min-width:0; background:var(--none) }
.strip .pass { background:var(--pass) } .strip .fail { background:var(--fail) } .strip .manual { background:var(--manual) } .strip .accepted { background:var(--accepted) }
table { border-collapse:collapse; width:100% } td { text-align:left; vertical-align:top; padding:7px 14px 7px 0; border-top:1px solid var(--line) }
td:first-child { white-space:nowrap; font-variant-numeric:tabular-nums } td.r { white-space:nowrap; font-weight:600 }
.pass td.r { color:var(--pass) } .fail td.r { color:var(--fail) } .manual td.r { color:var(--manual) } .accepted td.r { color:var(--accepted) }
small { color:var(--muted); white-space:pre-line; overflow-wrap:anywhere } details pre { white-space:pre-wrap; overflow-wrap:anywhere; font:12px/1.5 ui-monospace,Consolas,Menlo,monospace; color:var(--muted) }
@media print { body { margin:0 } }
'''


def accepted_text(entry):
    text = entry.get('reason', '')
    who = ', '.join(x for x in (entry.get('by'), nice(when(entry.get('date')), False)) if x)
    if who:
        text += ' (%s)' % who
    if entry.get('until'):
        text += '\n' + _('Accepted until %s') % nice(when(entry['until']), False)
    return text


def to_html(benchmark, script, results, moment, computer, host, decisions=None, changes=None, language='en'):
    """One page with the counts, what got worse, what failed and how to fix it, what was accepted and why, and the rest"""
    e = html.escape
    rows = [(s, results.get(s.number, NONE)) for s in script.settings]
    count = collections.Counter(r.result for _s, r in rows)
    title = '%s, %s' % (benchmark.label, _(script.level))
    parts = [_('%d of %d checked settings pass.') % (count['pass'], count['pass'] + count['fail'] + count['accepted'])]
    parts += [n_('%d fails.', '%d fail.', count['fail'])] if count['fail'] else []
    parts += [n_('%d was accepted.', '%d were accepted.', count['accepted'])] if count['accepted'] else []
    parts += [n_('%d has to be checked by hand.', '%d have to be checked by hand.', count['manual'])] if count['manual'] else []
    out = ['<!DOCTYPE html>\n<html lang="%s"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">' % language,
           '<title>%s</title><style>%s</style></head><body>' % (e(title), STYLE), '<h1>%s</h1>' % e(title),
           '<p>%s</p>' % e(_('%s, %s. Audited %s.') % (host, computer, nice(moment))),
           '<div class="strip" role="img" aria-label="%s">%s</div>' % (e(_('Result of each setting, in order')), ''.join(
               '<i class="%s" title="%s %s"></i>' % (r.result, e(s.number), e(s.title)) for s, r in rows)),
           '<p>%s</p>' % e(' '.join(parts))]
    if changes and changes[0]:
        out.append('<h2>%s (%d)</h2><table>%s</table>' % (e(_('Worse than before')), len(changes[0]), ''.join(
            '<tr class="fail"><td>%s</td><td>%s</td><td class="r">%s</td></tr>' % (e(s.number), e(s.title), e('%s, %s' % (_(WORDS.get(a, a)), _(WORDS.get(b, b)))))
            for s, a, b in changes[0])))
    for key, heading in (('fail', 'Failed'), ('accepted', 'Accepted, with the reason'), ('manual', 'To check by hand'), ('pass', 'Passed'), ('', 'Not checked')):
        part = [(s, r) for s, r in rows if r.result == key]
        if not part:
            continue
        out.append('<h2>%s (%d)</h2><table>' % (e(_(heading)), len(part)))
        for s, r in part:
            fix, detail = '', r.detail
            if key == 'accepted' and decisions:
                detail = accepted_text(decisions.accepted.get(s.number, {}))
            steps = benchmark.records.get(s.number, {}).get('Audit' if key == 'manual' else 'Remediation', '')
            if key in ('fail', 'manual') and steps:
                fix = '<details><summary>%s</summary><pre>%s</pre></details>' % (e(_('How to check it') if key == 'manual' else _('How to fix it')), e(steps))
            out.append('<tr class="%s"><td>%s</td><td>%s%s%s</td><td class="r">%s</td></tr>' % (
                key, e(s.number), e(s.title), '<br><small>%s</small>' % e(detail) if detail else '', fix, e(_(WORDS[key]))))
        out.append('</table>')
    out.append('<h2>%s</h2><p>%s</p></body></html>' % (e(_('Source')), e(_(
        'Benchmark content by the Center for Internet Security (CIS), shared under CC BY-NC-SA 4.0 and changed: see NOTICE.md in '
        'on404/CIS-Benchmarks-Scripts. This report is not made or endorsed by CIS.'))))
    return '\n'.join(out)

