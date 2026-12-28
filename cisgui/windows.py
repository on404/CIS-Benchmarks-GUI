"""Windows for the work around an audit: accept a setting, check one by hand, compare two dates, a schedule, other computers."""
import datetime
import os
import queue
import re
import tempfile
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from . import VERSION, auditscript, catalog, headless, i18n, remote, reports, runner, schedule, source, store, system, trust
from .i18n import N_, _, n_
from .theme import Dialog, Progress, Segments, pick_from, scrolled, text_box


class SourcePanel(ttk.Frame):
    """Get the benchmarks: download them, or choose a copy. Calls on_done with the folder.
    With what=(commit, date) it downloads that version at once, for an update."""

    def __init__(self, parent, theme, on_done, what=None, on_cancel=None):
        super().__init__(parent)
        px = theme.px
        self.gap = (px(8), 0)
        self.on_done, self.on_cancel, self.first = on_done, on_cancel, not on_cancel
        self.what, self.events, self.stopped, self.busy = what or (source.TESTED, source.TESTED_DATE), queue.Queue(), False, False
        ttk.Label(self, text=_('Get the benchmarks'), style='Title.TLabel').pack(anchor='w')
        ttk.Label(self, style='Muted.TLabel', wraplength=px(520), justify='left', text=_(
            'The benchmarks and their scripts are not part of this app. They come from %s on GitHub. The download is about 65 MB and needs about 260 MB on the disk.')
                  % source.REPO).pack(anchor='w', pady=(px(6), px(14)))
        self.state_label = ttk.Label(self, text=_('Version of %s') % reports.nice(reports.when(self.what[1]), False), wraplength=px(520), justify='left')
        self.state_label.pack(anchor='w')
        self.progress = Progress(self, theme)
        self.progress.configure(width=px(520))
        self.progress.pack(fill='x', pady=(px(8), px(18)))
        bar = ttk.Frame(self)
        bar.pack(fill='x')
        self.go = ttk.Button(bar, text=_('Download'), command=self.start, style='Primary.TButton')
        self.cancel = ttk.Button(bar, text=_('Cancel'), command=self.stop)
        self.choose_button = ttk.Button(bar, text=_('Choose a folder'), command=self.choose)
        if self.first:      # on the first page there is nothing to go back to, so Cancel only shows during a download
            self.go.pack(side='left', padx=(0, px(8)))
            self.choose_button.pack(side='left')
        else:
            self.go.pack(side='right')
            self.cancel.pack(side='right', padx=px(8))
            self.choose_button.pack(side='left')
        if what:
            self.after(100, self.start)

    def choose(self):
        path = filedialog.askdirectory(parent=self, title=_('Folder with the benchmarks'), mustexist=True)
        if not path:
            return
        found = next((p for p in (path, os.path.join(path, 'CIS-Benchmarks-Scripts')) if catalog.is_repo(p)), None)
        if found:
            self.on_done(os.path.abspath(found))
        else:
            self.state_label.configure(text=_('That folder does not hold the benchmarks. It has BENCHMARKS.md and folders such as Operating Systems in it.'), style='Fail.TLabel')

    def start(self):
        if self.busy:
            return
        self.busy, self.stopped = True, False
        self.go.state(['disabled'])
        self.choose_button.state(['disabled'])
        if self.first:
            self.cancel.pack(side='left', padx=self.gap)
        self.state_label.configure(text=_('Connecting'), style='TLabel')

        def work():
            try:
                self.events.put(('done', source.download(self.what[0], self.what[1], say=lambda done, total: self.events.put(('bytes', done, total)),
                                                         stopped=lambda: self.stopped)))
            except (source.SourceError, OSError) as e:
                self.events.put(('failed', str(e)))
        threading.Thread(target=work, daemon=True).start()
        self.after(80, self.pump)

    def pump(self):
        if not self.winfo_exists():
            return
        last = None
        while True:
            try:
                last = self.events.get_nowait()
            except queue.Empty:
                break
            if last[0] != 'bytes':
                break
        if last and last[0] == 'bytes':
            # GitHub makes the zip while it sends it, so the size is often not known
            size = last[2] or 63 * 1000 * 1000
            self.progress.show(min(950, 950 * last[1] // size))
            self.state_label.configure(text=_('Downloaded %d MB') % (last[1] // 1000000) if last[1] < size else _('Unpacking'))
        elif last and last[0] == 'done':
            self.busy = False
            self.on_done(last[1])
            return
        elif last:
            self.busy = False
            self.progress.show(0)
            self.go.state(['!disabled'])
            self.choose_button.state(['!disabled'])
            self.state_label.configure(text=last[1], style='Fail.TLabel')
            if self.first:
                self.cancel.pack_forget()
            return
        self.after(80, self.pump)

    def stop(self):
        """Stop the download first, then close"""
        if self.busy and not self.stopped:
            self.stopped = True
        elif self.on_cancel and not self.busy:
            self.on_cancel()


class SourceDialog(Dialog):
    """The same in a window of its own, for an update. answer: the folder"""
    title_text = N_('Get the benchmarks')

    def __init__(self, parent, theme, what=None):
        super().__init__(parent, theme)
        self.panel = SourcePanel(self.body, theme, self.close, what, lambda: self.close(None))
        self.panel.pack(fill='both', expand=True)
        self.protocol('WM_DELETE_WINDOW', self.panel.stop)
        self.bind('<Escape>', lambda e: self.panel.stop())


class SettingsWindow(Dialog):
    """What is set once: language, colors, folders and the version of the benchmarks. Each choice works at once.
    answer: 'again' when it has to open again, in another language"""
    title_text = N_('Settings')

    def __init__(self, app):
        super().__init__(app.root, app.theme)
        self.app, px = app, app.theme.px
        body = self.body
        ttk.Label(body, text=_('Settings'), style='Title.TLabel').grid(row=0, column=0, columnspan=2, sticky='w', pady=(0, px(14)))
        body.columnconfigure(1, weight=1)
        busy = ['disabled'] if app.run or app.looking else ['!disabled']

        def row(number, name, *widgets):
            ttk.Label(body, text=name).grid(row=number, column=0, sticky='nw', padx=(0, px(28)), pady=px(9))
            box = ttk.Frame(body)
            box.grid(row=number, column=1, sticky='w', pady=px(4))
            return box

        box = row(1, _('Language'))
        self.language = tk.StringVar(value=i18n.current)
        language = pick_from(box, app.theme, i18n.languages(), self.language, self.speak)
        language.pack(side='left')
        language.state(busy)

        box = row(2, _('Colors'))
        self.colors = tk.StringVar(value={True: 'dark', False: 'light'}.get(app.config.get('dark'), 'system'))
        colors = Segments(box, self.paint)
        colors.pack(fill='x', expand=True)
        colors.configure(width=px(420))
        colors.fill([('system', _('Like the system')), ('light', _('Light')), ('dark', _('Dark'))], self.colors.get())
        self.color_choice = colors

        box = row(3, _('Reports and backups'))
        self.folder = ttk.Label(box, text=home(app.results_folder), wraplength=px(420), justify='left')
        self.folder.pack(anchor='w', pady=(px(5), px(6)))
        line = ttk.Frame(box)
        line.pack(anchor='w')
        ttk.Button(line, text=_('Open'), command=app.open_results).pack(side='left', padx=(0, px(8)))
        change = ttk.Button(line, text=_('Change'), command=self.change)
        change.pack(side='left')
        change.state(busy)

        box = row(4, _('Benchmarks'))
        mine = source.about(app.repo) if app.repo else {}
        text = _('Version of %s') % reports.nice(reports.when(mine.get('date')), False) + '\n' + _('Downloaded from %s') % source.REPO if mine else home(app.repo) if app.repo else _('There are no benchmarks yet')
        if app.repo:
            text += '\n' + self.safety(app.repo)
        ttk.Label(box, text=text, wraplength=px(420), justify='left').pack(anchor='w', pady=(px(5), px(6)))
        line = ttk.Frame(box)
        line.pack(anchor='w')
        choices = [(_('Look for newer benchmarks'), app.look_for_newer)] if app.repo else []
        if mine:            # also when something changed them after the download
            choices.append((_('Download them again') if mine.get('commit') == source.TESTED else _('Use the version this app was tested with'), app.get_benchmarks))
        choices.append((_('Choose another folder'), app.choose_repo))
        for name, command in choices:
            b = ttk.Button(line, text=name, command=lambda command=command: self.leave(command))
            b.pack(anchor='w', pady=(0, px(6)))
            b.state(busy)
        ttk.Checkbutton(box, text=_('Show archived versions'), variable=app.archived, command=app.fill_side).pack(anchor='w', pady=(px(2), 0))

        box = row(5, _('This app'))
        text = _('Version %s') % VERSION + (', ' + _('version %s is out') % app.newer if app.newer else '')
        ttk.Label(box, text=text).pack(anchor='w', pady=(px(5), px(6)))
        b = ttk.Button(box, text=_('Download page') if app.newer else _('Look for a new version'), command=lambda: self.leave(app.open_releases if app.newer else app.look_for_app))
        b.pack(anchor='w', pady=(0, px(6)))
        b.state(busy)
        self.updates = tk.BooleanVar(value=bool(app.config.get('updates')))
        ttk.Checkbutton(box, text=_('Look once a day when the app opens'), variable=self.updates,
                        command=lambda: (app.save_config(updates=self.updates.get()), app.show_footer())).pack(anchor='w')

        self.buttons((_('Close'), lambda: self.close(None), 'TButton'))

    def safety(self, repo):
        try:
            return _('Each file is checked before it runs') if trust.checked(repo) else _('Your own copy: the app does not check it before it runs')
        except OSError as e:
            return str(e)

    def speak(self):
        """The window is drawn again in the other language, and this one with it"""
        self.close('again')
        self.app.language.set(self.language.get())
        self.app.switch_language()

    def paint(self, choice):
        self.app.choose_colors(choice)
        self.configure(bg=self.theme['window'])

    def change(self):
        self.app.change_results()
        self.folder.configure(text=home(self.app.results_folder))

    def leave(self, command):
        """These open a window of their own"""
        self.close(None)
        self.app.root.after(20, command)


def home(path):
    start = os.path.expanduser('~')
    return '~' + path[len(start):] if path.startswith(start + os.sep) else path


class AcceptDialog(Dialog):
    """Accept that settings fail, with the reason. answer: (reason, until)"""
    title_text = N_('Accept')

    def __init__(self, parent, theme, settings, old=None):
        super().__init__(parent, theme)
        px, old = theme.px, old or {}
        title = '%s  %s' % (settings[0].number, settings[0].title) if len(settings) == 1 else n_('Accept %d setting', 'Accept %d settings', len(settings))
        ttk.Label(self.body, text=title, style='Heading.TLabel', wraplength=px(520), justify='left').pack(anchor='w')
        ttk.Label(self.body, style='Muted.TLabel', wraplength=px(520), justify='left', text=_(
            'An accepted setting no longer counts as failed, and Apply leaves it alone. The reason is in the report.')).pack(anchor='w', pady=(px(4), px(12)))
        ttk.Label(self.body, text=_('Why is it all right that this does not match the benchmark?')).pack(anchor='w')
        frame, self.reason = text_box(self.body, theme, editable=True, width=64, height=4)
        frame.pack(fill='x', pady=(px(4), px(12)))
        self.reason.insert('1.0', old.get('reason', ''))
        line = ttk.Frame(self.body)
        line.pack(fill='x')
        ttk.Label(line, text=_('Look at it again on (optional, year-month-day)')).pack(side='left')
        self.until = tk.StringVar(value=old.get('until', ''))
        ttk.Entry(line, textvariable=self.until, width=12, font=theme.body).pack(side='left', padx=px(8))
        self.note = ttk.Label(self.body, text=' ', style='Fail.TLabel')
        self.note.pack(anchor='w', pady=(px(6), 0))
        self.buttons((_('Cancel'), lambda: self.close(None), 'TButton'), (_('Accept'), self.accept, 'Primary.TButton'))
        self.after(50, self.reason.focus_set)

    def accept(self):
        reason, until = ' '.join(self.reason.get('1.0', 'end').split()), self.until.get().strip()
        date = store.as_date(until)
        if not reason:
            self.note.configure(text=_('Write the reason first.'))
        elif until and (not date or date < datetime.date.today()):
            self.note.configure(text=_('Write the date like %s, not before today.') % (datetime.date.today() + datetime.timedelta(days=180)).strftime(store.DATE))
        else:
            self.close((reason, until))


class ByHandDialog(Dialog):
    """The audit steps of the benchmark, a place to run their commands, and the verdict of a person.
    answer: ('pass', 'fail' or '' to take a mark back, note)"""
    title_text = N_('Check by hand')

    def __init__(self, parent, theme, app, setting, record, can_run, old=None):
        super().__init__(parent, theme)
        px = theme.px
        self.app, self.setting, self.run = app, setting, None
        ttk.Label(self.body, text='%s  %s' % (setting.number, setting.title), style='Heading.TLabel', wraplength=px(760), justify='left').pack(anchor='w', pady=(0, px(8)))
        frame, steps = text_box(self.body, theme, width=100, height=9 if can_run else 18)
        frame.pack(fill='both', expand=True)
        steps.insert('1.0', record.get('Audit') or _('The benchmark has no text for this. Check the PDF from CIS.'))
        self.commands = None
        if can_run:
            ttk.Label(self.body, text=_('Commands from these steps. Lines can be broken by the PDF, so read and correct them first.'), style='Muted.TLabel').pack(anchor='w', pady=(px(10), px(4)))
            frame, self.commands = text_box(self.body, theme, editable=True, width=100, height=6, font=theme.mono, wrap='none')
            frame.pack(fill='both', expand=True)
            self.commands.insert('1.0', auditscript.commands(record))
            line = ttk.Frame(self.body)
            line.pack(fill='x', pady=(px(6), px(6)))
            self.admin = tk.BooleanVar(value=True)
            self.go = ttk.Button(line, text=_('Run these commands'), command=self.start)
            self.go.pack(side='left')
            if not app.admin:
                ttk.Checkbutton(line, text=_('As administrator'), variable=self.admin).pack(side='left', padx=px(10))
            self.state_label = ttk.Label(line, text='', style='Muted.TLabel')
            self.state_label.pack(side='left', padx=px(6))
            frame, self.output = text_box(self.body, theme, width=100, height=6, font=theme.mono, wrap='char')
            frame.pack(fill='both', expand=True)
        line = ttk.Frame(self.low)
        line.pack(fill='x', pady=(px(10), 0))
        ttk.Label(line, text=_('Note (optional)')).pack(side='left')
        self.note = tk.StringVar(value=(old or {}).get('note', ''))
        ttk.Entry(line, textvariable=self.note, font=theme.body).pack(side='left', fill='x', expand=True, padx=(px(8), 0))
        if old:
            ttk.Button(self.bar, text=_('Take the mark back'), command=lambda: self.close(('', ''))).pack(side='left')
        self.buttons((_('Cancel'), lambda: self.close(None), 'TButton'), (_('It fails'), lambda: self.finish('fail'), 'TButton'),
                     (_('It passes'), lambda: self.finish('pass'), 'Primary.TButton'))

    def finish(self, result):
        self.close((result, ' '.join(self.note.get().split())))

    def close(self, answer):
        if self.run:
            self.run.stop()
        super().close(answer)

    def start(self):
        text = self.commands.get('1.0', 'end').strip()
        if not text or self.run:
            return
        found = auditscript.CHANGES.search(text)
        if found and not messagebox.askokcancel(_('Check by hand'), _(
                'An audit only reads, but this part can change the computer:\n\n%s\n\nRun it?') % found.group(0).strip(), parent=self, icon='warning'):
            return
        try:
            trust.check(self.app.benchmark.json_path, self.app.benchmark.mark)
        except OSError as e:
            messagebox.showerror(_('Check by hand'), str(e), parent=self)
            return
        place = tempfile.mkdtemp(prefix='.tests-', dir=store.make(self.app.folder()))
        path = os.path.join(place, 'steps.sh')
        with open(path, 'w', encoding='utf-8', newline='\n') as f:
            f.write('#!/usr/bin/env bash\n' + text + '\n')
        plan = runner.Plan(self.setting.script or self.app.any_script(), runner.STEPS, path=path, admin=self.admin.get() and not self.app.admin)
        how = self.app.authorize(plan, self)
        if not how:
            headless.clean(path)
            return
        self.output.delete('1.0', 'end')
        self.go.state(['disabled'])
        self.state_label.configure(text=_('Running'))
        self.run = runner.Run(plan, self.app.folder(), how[1], how[0])
        self.after(50, self.pump)

    def pump(self):
        if not self.winfo_exists():
            return
        ended = None
        while not ended:
            try:
                event = self.run.events.get_nowait()
            except queue.Empty:
                self.after(50, self.pump)
                return
            if event[0] == 'line':
                self.output.insert('end', event[1] + '\n')
                self.output.see('end')
            elif event[0] == 'end':
                ended = event[1]
        headless.clean(self.run.plan.path)
        self.run = None
        self.go.state(['!disabled'])
        if ended.refused:
            self.state_label.configure(text=_('Not run: administrator rights were not given.'))
        else:
            self.state_label.configure(text=_('Done, exit code %s.') % ended.code + ('' if ended.output else ' ' + _('It printed nothing.')))


class CompareDialog(Dialog):
    """What changed between two audits of one script"""
    title_text = N_('Compare audits')

    def __init__(self, parent, theme, script, folder, decisions, words, on_select):
        super().__init__(parent, theme)
        px = theme.px
        self.script, self.folder, self.decisions, self.words, self.on_select = script, folder, decisions, words, on_select
        self.numbers = [s.number for s in script.settings]
        ttk.Label(self.body, text=_('What changed between two audits'), style='Title.TLabel').pack(anchor='w', pady=(0, px(10)))
        moments = reports.full_audits(folder, script.name, len(self.numbers), 40)
        frame, self.tree = scrolled(self.body, theme, ttk.Treeview, columns=('title', 'old', 'new'), height=16, selectmode='browse', style='Compare.Treeview')
        if len(moments) < 2:
            ttk.Label(self.body, text=_('There is only one audit so far. Audit again later to see what changed.') if moments else
                      _('There is no audit yet.'), style='Muted.TLabel').pack(anchor='w', pady=px(20))
            self.buttons((_('Close'), lambda: self.close(None), 'Primary.TButton'))
            return
        self.moments = {str(i): m for i, m in enumerate(moments)}
        minutes = [reports.nice(m) for m in moments]
        names = [(k, reports.nice(m) + (m.strftime(':%S') if minutes.count(reports.nice(m)) > 1 else '')) for k, m in self.moments.items()]
        line = ttk.Frame(self.body)
        line.pack(fill='x', pady=(0, px(10)))
        self.old, self.new = tk.StringVar(value='1'), tk.StringVar(value='0')
        ttk.Label(line, text=_('From')).pack(side='left')
        pick_from(line, theme, names, self.old, self.fill).pack(side='left', padx=px(8))
        ttk.Label(line, text=_('to')).pack(side='left')
        pick_from(line, theme, names, self.new, self.fill).pack(side='left', padx=px(8))
        for name, text, size in (('#0', _('Number'), 170), ('title', _('Setting'), 430), ('old', _('Before'), 110), ('new', _('Now'), 110)):
            self.tree.heading(name, text=text, anchor='w')
            self.tree.column(name, width=px(size), stretch=name == 'title', anchor='w')
        self.tree.tag_configure('group', font=theme.strong)
        frame.pack(fill='both', expand=True)
        self.tree.bind('<Double-1>', lambda e: self.show_setting())
        self.buttons((_('Show the setting'), self.show_setting, 'TButton'), (_('Close'), lambda: self.close(None), 'Primary.TButton'))
        self.fill()

    def fill(self):
        old, new = sorted((self.moments[self.old.get()], self.moments[self.new.get()]))
        states = [reports.State(self.folder, self.script.name, len(self.numbers), until=m).results(self.numbers, self.decisions) for m in (old, new)]
        self.tree.delete(*self.tree.get_children())
        for heading, rows in zip((_('Got worse'), _('Got better'), _('Other changes')), reports.compare(states[0], states[1], self.script.settings)):
            node = self.tree.insert('', 'end', text='%s (%d)' % (heading, len(rows)), open=True, tags=('group',))
            for s, a, b in rows:
                self.tree.insert(node, 'end', text=s.number, values=(re.sub(r' \((Automated|Manual)\)$', '', s.title), _(self.words.get(a, a)), _(self.words.get(b, b))))

    def show_setting(self):
        chosen = self.tree.selection()
        number = self.tree.item(chosen[0], 'text') if chosen else ''
        found = next((s for s in self.script.settings if s.number == number), None)
        if found:
            self.close(None)
            self.on_select(found)


class ScheduleDialog(Dialog):
    """Audit by itself. answer: None, or {'on': bool, ...} for the settings file after the scheduler took it"""
    title_text = N_('Schedule audits')

    def __init__(self, parent, theme, benchmark, scripts, old, repo, results, admin):
        super().__init__(parent, theme)
        px, old = theme.px, old or {}
        self.benchmark, self.where = benchmark, (repo, results)
        ttk.Label(self.body, text=_('Audit by itself'), style='Title.TLabel').pack(anchor='w')
        how = {'windows': _('Task Scheduler'), 'launchd': 'launchd', 'systemd': 'systemd', 'cron': 'cron', '': ''}[schedule.method()]
        about = _('The app does not have to be open. When a setting that passed before fails, you get a message on the desktop.')
        if how:
            about += ' ' + _('This uses %s.') % how
        if not system.WINDOWS and not admin:
            about += ' ' + _('It runs as you, not as administrator, so settings that only root can check stay "To check".')
        ttk.Label(self.body, text=about, style='Muted.TLabel', wraplength=px(560), justify='left').pack(anchor='w', pady=(px(4), px(12)))
        self.every = tk.StringVar(value=old.get('every', 'day') if old.get('on') else 'off')
        self.day, self.time = tk.StringVar(value=str(old.get('weekday', 0))), tk.StringVar(value=old.get('time', '09:00'))
        self.vars = {}
        ttk.Radiobutton(self.body, text=_('Off'), value='off', variable=self.every).pack(anchor='w')
        ttk.Radiobutton(self.body, text=_('Every day'), value='day', variable=self.every).pack(anchor='w')
        line = ttk.Frame(self.body)
        line.pack(anchor='w', fill='x')
        ttk.Radiobutton(line, text=_('Every week on'), value='week', variable=self.every).pack(side='left')
        pick_from(line, theme, [(str(i), _(d)) for i, d in enumerate(schedule.DAYS)], self.day, lambda: self.every.set('week')).pack(side='left', padx=px(6))
        line = ttk.Frame(self.body)
        line.pack(anchor='w', fill='x', pady=(px(10), px(10)))
        ttk.Label(line, text=_('At')).pack(side='left')
        ttk.Entry(line, textvariable=self.time, width=7, font=theme.body).pack(side='left', padx=px(8))
        ttk.Label(self.body, text=_('Audit with %s') % benchmark.label, style='Heading.TLabel', wraplength=px(560), justify='left').pack(anchor='w', pady=(0, px(2)))
        chosen = old.get('scripts') if old.get('benchmark') == benchmark.folder else None
        for s in scripts:
            self.vars[s.prefix] = tk.BooleanVar(value=s.prefix in chosen if chosen else s.prefix not in ('bl', 'ng'))
            ttk.Checkbutton(self.body, text=_(s.level), variable=self.vars[s.prefix]).pack(anchor='w')
        ttk.Label(self.body, text=_('Also run this command when something got worse (optional). The text is on its standard input.'), wraplength=px(560),
                  justify='left').pack(anchor='w', pady=(px(12), px(4)))
        self.command = tk.StringVar(value=old.get('command', ''))
        ttk.Entry(self.body, textvariable=self.command, font=theme.mono).pack(fill='x')
        ttk.Label(self.body, text=_('Example: %s') % 'mail -s "$CIS_ALERT" me@example.com', style='Muted.TLabel').pack(anchor='w', pady=(px(3), 0))
        self.note = ttk.Label(self.body, text=' ', style='Fail.TLabel', wraplength=px(560), justify='left')
        self.note.pack(anchor='w', pady=(px(6), 0))
        _cancel, self.go = self.buttons((_('Cancel'), lambda: self.close(None), 'TButton'), (_('Save'), self.save, 'Primary.TButton'))
        if not how:
            self.note.configure(text=_('There is no scheduler here that the app knows (systemd or cron).'))
            self.go.state(['disabled'])

    def save(self):
        m = re.match(r'^([01]?\d|2[0-3])[:.]([0-5]\d)$', self.time.get().strip())
        scripts = [p for p, v in self.vars.items() if v.get()]
        data = {'on': self.every.get() != 'off', 'every': self.every.get(), 'weekday': int(self.day.get()), 'time': self.time.get().strip(),
                'benchmark': self.benchmark.folder, 'scripts': scripts, 'command': self.command.get().strip()}
        try:
            if not data['on']:
                schedule.turn_off()
            elif not m:
                self.note.configure(text=_('Write the time like 09:00.'))
                return
            elif not scripts:
                self.note.configure(text=_('Choose at least one level.'))
                return
            else:
                schedule.turn_on(schedule.command(*self.where), data['weekday'] if data['every'] == 'week' else None, int(m.group(1)), int(m.group(2)))
        except OSError as e:
            self.note.configure(text=_('The scheduler did not accept it: %s') % e)
            return
        self.close(data)


class ComputerDialog(Dialog):
    """One other computer. answer: {'name', 'address', 'port', 'kind', 'sudo'}"""
    title_text = N_('Add a computer')

    def __init__(self, parent, theme, names):
        super().__init__(parent, theme)
        px = theme.px
        self.names = names
        ttk.Label(self.body, text=_('Add a computer'), style='Title.TLabel').pack(anchor='w', pady=(0, px(10)))
        self.kind, self.sudo = tk.StringVar(value='ssh'), tk.BooleanVar()
        ttk.Radiobutton(self.body, text=_('Linux, macOS or Unix, over SSH'), value='ssh', variable=self.kind).pack(anchor='w')
        windows = ttk.Radiobutton(self.body, text=_('Windows, over PowerShell remoting') + ('' if system.WINDOWS else ' (%s)' % _('only from a Windows computer')),
                                  value='windows', variable=self.kind)
        windows.pack(anchor='w', pady=(0, px(10)))
        if not system.WINDOWS:
            windows.state(['disabled'])
        form = ttk.Frame(self.body)
        form.pack(fill='x')
        self.address, self.port, self.name = tk.StringVar(), tk.StringVar(), tk.StringVar()
        for i, (text, var, width) in enumerate(((_('Address, such as admin@web1'), self.address, 34), (_('Port (optional)'), self.port, 8), (_('Name in the list (optional)'), self.name, 34))):
            ttk.Label(form, text=text).grid(row=i, column=0, sticky='w', padx=(0, px(10)), pady=px(3))
            entry = ttk.Entry(form, textvariable=var, width=width, font=theme.body)
            entry.grid(row=i, column=1, sticky='w', pady=px(3))
            if i == 0:
                self.after(50, entry.focus_set)
        ttk.Checkbutton(self.body, text=_('Audit with sudo there (it has to work without a password)'), variable=self.sudo).pack(anchor='w', pady=(px(8), 0))
        ttk.Label(self.body, style='Muted.TLabel', wraplength=px(480), justify='left', text=_(
            'SSH uses the keys and the settings this computer has already. The app never asks for or keeps a password of another computer.')).pack(anchor='w', pady=(px(8), 0))
        self.note = ttk.Label(self.body, text=' ', style='Fail.TLabel', wraplength=px(480), justify='left')
        self.note.pack(anchor='w', pady=(px(6), 0))
        self.buttons((_('Cancel'), lambda: self.close(None), 'TButton'), (_('Add'), self.add, 'Primary.TButton'))

    def add(self):
        address, port = self.address.get().strip(), self.port.get().strip()
        name = self.name.get().strip() or address.rpartition('@')[2]
        if not remote.valid(address):
            self.note.configure(text=_('Write the address like admin@web1 or 192.168.1.20.'))
        elif port and not (port.isdigit() and 0 < int(port) < 65536):
            self.note.configure(text=_('The port is a number from 1 to 65535.'))
        elif store.file_name(name) in [store.file_name(n) for n in self.names]:
            self.note.configure(text=_('There is already a computer with this name.'))
        else:
            self.close({'name': name, 'address': address, 'port': port, 'kind': self.kind.get(), 'sudo': self.sudo.get()})


class ComputersWindow(tk.Toplevel):
    """The list of other computers with the result of their last audit"""

    def __init__(self, app):
        super().__init__(app.root)
        self.app, theme = app, app.theme
        px = theme.px
        self.title(_('Other computers'))
        self.configure(bg=theme['window'])
        self.geometry('%dx%d' % (min(px(1080), self.winfo_screenwidth()), px(520)))
        self.path = os.path.join(app.results_folder, 'computers.json')
        self.computers = store.read_json(self.path, [])
        self.many, self.events = None, queue.Queue()
        body = ttk.Frame(self, padding=px(20))
        body.pack(fill='both', expand=True)
        ttk.Label(body, text=_('Other computers'), style='Title.TLabel').pack(anchor='w')
        ttk.Label(body, style='Muted.TLabel', wraplength=px(1000), justify='left', text=_(
            'Each one is audited with the benchmark for its system. The script is copied to a temporary folder there and removed again. Nothing is ever applied to another computer.')
                  ).pack(anchor='w', pady=(px(4), px(12)))
        low = ttk.Frame(body)
        low.pack(side='bottom', fill='x', pady=(px(12), 0))
        frame, self.tree = scrolled(body, theme, ttk.Treeview, columns=('system', 'pass', 'fail', 'accepted', 'manual', 'worse', 'date'), selectmode='extended', style='Settings.Treeview')
        for name, text, size in (('#0', _('Computer'), 170), ('system', _('System'), 200), ('pass', _('Pass'), 70), ('fail', _('Fail'), 70), ('accepted', _('Accepted'), 100),
                                 ('manual', _('To check'), 90), ('worse', _('Got worse'), 100), ('date', _('Last audit'), 230)):
            self.tree.heading(name, text=text, anchor='w')
            self.tree.column(name, width=px(size), stretch=name == 'date', anchor='w')
        frame.pack(fill='both', expand=True)
        self.message = ttk.Label(low, style='Review.TLabel', wraplength=px(1000), justify='left')
        self.message.pack(side='top', anchor='w', pady=(0, px(10)))
        self.buttons = {}
        for name, text, command, style in (('audit', _('Audit all'), self.audit, 'Primary.TButton'), ('show', _('Show results'), self.show, 'TButton'),
                                           ('add', _('Add a computer'), self.add, 'TButton'), ('remove', _('Remove from the list'), self.remove, 'TButton')):
            self.buttons[name] = ttk.Button(low, text=text, command=command, style=style)
            self.buttons[name].pack(side='left', padx=(0, px(8)))
        self.level2 = tk.BooleanVar(value=bool(app.config.get('level2')))
        ttk.Checkbutton(low, text=_('Also Level 2'), variable=self.level2).pack(side='left', padx=px(6))
        self.tree.bind('<<TreeviewSelect>>', lambda e: self.check())
        self.tree.bind('<Double-1>', lambda e: self.show())
        self.bind('<Escape>', lambda e: self.close())
        self.protocol('WM_DELETE_WINDOW', self.close)
        self.empty = ttk.Label(self.tree, style='Surface.Muted.TLabel', text=_('No computers yet. Add the first one below.'))
        self.fill()

    def close(self):
        if self.many:
            self.many.stop()
        self.app.config['level2'] = self.level2.get()
        self.destroy()

    def save(self):
        try:
            store.write_json(self.path, self.computers)
        except OSError as e:
            messagebox.showerror(_('Other computers'), str(e), parent=self)

    def fill(self):
        chosen = self.tree.selection()
        self.tree.delete(*self.tree.get_children())
        for c in self.computers:
            self.tree.insert('', 'end', iid=c['name'], text='  ' + c['name'], values=self.row(c))
        self.tree.selection_set([x for x in chosen if self.tree.exists(x)])
        if self.computers:
            self.empty.place_forget()
        else:
            self.empty.place(relx=0.5, rely=0.45, anchor='center')
        self.check()

    def row(self, c):
        last = c.get('last') or {}
        if c.get('status'):
            return (last.get('system', ''), '', '', '', '', '', c['status'])
        if not last:
            return ('', '', '', '', '', '', _('The audit did not work') if c.get('problem') else _('Not audited yet'))
        return (last['system'], last['pass'], last['fail'], last['accepted'], last['manual'], last['worse'] or '',
                reports.nice(reports.when(last['date'])))

    def check(self):
        chosen = [c for c in self.computers if c['name'] in self.tree.selection()]
        busy = bool(self.many)
        self.message.configure(text='\n'.join('%s: %s' % (c['name'], c['problem']) for c in (chosen or self.computers) if c.get('problem'))[:600])
        self.buttons['audit'].configure(text=_('Stop') if busy else n_('Audit %d computer', 'Audit %d computers', len(chosen)) if chosen else _('Audit all'))
        self.buttons['audit'].state(['!disabled' if self.computers and not (busy and self.many.stopped) else 'disabled'])
        self.buttons['show'].state(['!disabled' if len(chosen) == 1 and chosen[0].get('last') else 'disabled'])
        self.buttons['remove'].state(['!disabled' if chosen and not busy else 'disabled'])
        self.buttons['add'].state(['disabled' if busy else '!disabled'])

    def add(self):
        answer = ComputerDialog(self, self.app.theme, [c['name'] for c in self.computers]).show()
        if answer:
            self.computers.append(answer)
            self.save()
            self.fill()

    def remove(self):
        names = self.tree.selection()
        if names and messagebox.askokcancel(_('Other computers'), _('Remove %s from the list? The reports stay in the results folder.') % ', '.join(names), parent=self):
            self.computers = [c for c in self.computers if c['name'] not in names]
            self.save()
            self.fill()

    def audit(self):
        if self.many:
            self.many.stop()
            self.check()
            return
        chosen = [c for c in self.computers if c['name'] in self.tree.selection()] or self.computers
        for c in chosen:
            c['status'] = _('Waiting')
            c.pop('problem', None)
        self.many = remote.Many(chosen, self.app.benchmarks, self.app.results_folder, self.events, self.level2.get())
        self.fill()
        self.after(80, self.pump)

    def pump(self):
        if not self.winfo_exists():
            return
        while True:
            try:
                event = self.events.get_nowait()
            except queue.Empty:
                self.after(80, self.pump)
                return
            if event[0] == 'end':
                break
            c = next((c for c in self.computers if c['name'] == event[1]), None)
            if c is None:
                continue
            if event[0] == 'status':
                c['status'] = event[2]
            else:
                c.pop('status', None)
                c['last' if event[0] == 'done' else 'problem'] = event[2]
            self.tree.item(c['name'], values=self.row(c))
        self.many = None
        for c in self.computers:
            c.pop('status', None)
        self.save()
        self.fill()

    def show(self):
        chosen = self.tree.selection()
        c = next((c for c in self.computers if chosen and c['name'] == chosen[0]), None)
        if c and c.get('last'):
            self.app.show_computer(c['name'], c['last'].get('benchmark', ''))


def can_run_steps(script):
    return script is not None and script.kind == catalog.SHELL and not system.WINDOWS
