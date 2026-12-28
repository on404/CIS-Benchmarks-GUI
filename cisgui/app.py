"""The main window: the list of benchmarks, the settings and their details. actions.py has what the buttons do."""
import collections
import datetime
import os
import queue
import re
import sys
import threading
import tkinter as tk
import traceback
import webbrowser
from tkinter import filedialog, messagebox, ttk

from . import VERSION, VERSION_DATE, catalog, i18n, reports, runner, source, store, system, theme, trust
from .actions import NAME, Actions
from .overview import Overview
from .rows import Line, Rows
from .i18n import N_, _, n_
from .windows import SettingsWindow, SourceDialog, SourcePanel, can_run_steps

PART = 'part '   # the lines of the list that hold a part, such as 5.1
ICON = {'audit': 'audit', 'fix': 'fix', 'tests': 'tests', 'preview': 'look', 'apply': 'apply', 'undo': 'undo', 'commands': 'commands',
        'fill': 'apply', 'hand': 'hand', 'accept': 'good', 'unaccept': 'undo', 'copy': 'copy'}
ALL = '*'       # the choice "every recommendation" next to the levels
STATE = {'ready': N_('Ready'), 'review': N_('Review'), 'hand': N_('By hand')}
RESULT = {'pass': N_('Pass'), 'fail': N_('Fail'), 'manual': N_('To check'), 'accepted': N_('Accepted'), 'done': N_('Applied'), 'failed': N_('Not applied'), '': ''}
FILTERS = [('all', N_('All')), ('ready', N_('Ready')), ('review', N_('Review')), ('hand', N_('By hand')), ('fail', N_('Fail')), ('pass', N_('Pass')),
           ('manual', N_('To check')), ('accepted', N_('Accepted')), ('worse', N_('Got worse'))]
DETAILS = [('about', N_('About')), ('commands', N_('Commands')), ('audit', N_('Audit')), ('fix', N_('Fix')), ('more', N_('References'))]


def reflow(text):
    """The JSON keeps the line ends of the PDF page. Join lines that were wrapped, keep lists and short lines."""
    out = []
    for line in (text or '').split('\n'):
        starts = re.match(r'\s*(?:[\u2022\-*o]\s|\d+[.)]\s|Note\b|Warning\b|Example\b|Caution\b)', line)
        if out and out[-1] and len(out[-1].split('\n')[-1]) > 60 and line.strip() and not starts and not out[-1].endswith(':'):
            out[-1] += ('' if out[-1].endswith('-') else ' ') + line.strip()
            wrapped = line
            if len(wrapped) <= 60:
                out.append('')
        else:
            out.append(line)
    text = '\n'.join(out)
    return re.sub(r'\n{2,}', '\n', text).strip()


def steps(text):
    """[(line, is it a command)]: the audit and remediation texts mix sentences with commands and scripts"""
    out, script = [], False
    for line in (text or '').split('\n'):
        if line.startswith('#!/'):
            script = True
        code = script or bool(re.match(r'\s*(?:[#$>] \S|PS [A-Z]:|sudo |Get-|Set-|New-)', line))
        out.append((line, code))
        if script and line.rstrip() in ('}', 'fi', 'done'):
            script = False
    return out


class Choice:
    """What refresh() found out: which buttons to show, and what to say above them"""

    def __init__(self):
        self.show, self.disabled, self.notice, self.forceable, self.admin = [], set(), '', False, False


class App(Actions):
    words = RESULT

    def __init__(self, root, options):
        self.root, self.options = root, options
        self.config = system.load_config()
        dark = self.config.get('dark')
        if options.dark or options.light or options.self_test:
            dark = options.dark
        elif dark is None:
            dark = theme.system_is_dark()
        self.theme = theme.Theme(root, bool(dark))
        self.computer = system.this_computer()
        self.admin = system.is_admin()
        self.results_folder = os.path.abspath(os.path.expanduser(options.results or self.config.get('results') or '~/CIS-results'))
        self.repo, self.benchmarks, self.mine = None, [], []
        self.benchmark = self.script = self.setting = None
        self.settings, self.visible, self.parts = [], [], {}
        self.source = ''                                    # '' for this computer, or the name of another one
        self.states = {}                                    # script path: reports.State
        self.changes = {}                                   # script path: what changed since the audit before
        self.live = collections.defaultdict(dict)           # script path: results of the run that is going on
        self.view = {}                                      # number: the result on the screen
        self.notes = collections.defaultdict(dict)          # script path: {number: what the last apply said}
        self.decisions = store.Decisions(self.results_folder)
        self.ticked = set()
        self.run, self.waiting, self.closing = None, [], False
        self.finished = None                                # called when no script runs any more (self-test)
        self.profile = tk.StringVar(value=self.config.get('profile', ''))
        self.force, self.as_admin = tk.BooleanVar(), tk.BooleanVar()
        self.archived = tk.BooleanVar(value=bool(self.config.get('archived')))
        self.log_open, self.looking, self.asked, self.newer = False, False, False, ''
        self.closed = set()                                 # parts of the list that are folded
        self.details_width, self.narrow = 0, None
        self.page = self.wanted = 'overview'
        self.scores, self.past, self.by_number, self.failing, self.can_audit = {}, {}, {}, [], False
        self.build()
        self.theme.listeners.append(self.recolor)
        self.recolor()
        root.protocol('WM_DELETE_WINDOW', self.close)
        root.bind('<F5>', lambda e: self.audit())
        root.bind('<Command-f>' if self.theme.mac else '<Control-f>', lambda e: (self.show_page('list'), self.find.focus_set()))
        root.after(50, self.open_repo)

    # --- the window ------------------------------------------------------------------
    def build(self):
        t, px = self.theme, self.theme.px
        self.root.title(NAME)
        if not getattr(self, 'icons', None):
            self.icons = [theme.icon_image(self.root, size) for size in (64, 32)]
            self.root.iconphoto(True, *self.icons)
            width = min(px(1400), self.root.winfo_screenwidth() - px(40))
            height = min(px(880), self.root.winfo_screenheight() - px(90))
            self.root.geometry(self.config.get('window') or '%dx%d' % (width, height))
            self.root.minsize(min(px(940), width), min(px(600), height))
        self.frame = ttk.Frame(self.root)
        self.frame.pack(fill='both', expand=True)

        self.language = tk.StringVar(value=i18n.current)
        side = ttk.Frame(self.frame, style='Side.TFrame', padding=(px(14), px(16), px(10), px(12)), width=px(312))
        main = ttk.Frame(self.frame, padding=(px(22), px(16), px(18), px(8)))
        self.welcome = ttk.Frame(self.frame, padding=px(30))
        side.pack(side='left', fill='y')
        side.pack_propagate(False)
        self.side_frame = side
        main.pack(side='left', fill='both', expand=True)
        self.main = main

        # The side: this computer, the benchmarks, and what is not about one benchmark
        ttk.Label(side, style='Side.Heading.TLabel', text=self.computer.name, wraplength=px(250), justify='left').pack(anchor='w', padx=px(4))
        ttk.Label(side, style='Side.Muted.TLabel', text=_('administrator') if self.admin else _('normal user')).pack(anchor='w', padx=px(4), pady=(px(1), px(12)))
        self.search = theme.Hint(side, t, _('Find a benchmark'), self.fill_side, style='Side.TEntry')
        self.search.pack(fill='x', padx=(0, px(4)))
        low = ttk.Frame(side, style='Side.TFrame')
        low.pack(side='bottom', fill='x', pady=(px(10), 0))
        self.update_button = ttk.Button(low, style='Side.TButton')
        t.icon(self.update_button, 'update', 'side_muted')
        self.computers_button = ttk.Button(low, style='Side.TButton', text=_('Other computers'), command=self.computers)
        self.computers_button.pack(fill='x')
        t.icon(self.computers_button, 'computers', 'side_muted')
        self.schedule_button = ttk.Button(low, style='Side.TButton', command=self.schedule)
        self.schedule_button.pack(fill='x')
        t.icon(self.schedule_button, 'clock', 'side_muted')
        b = ttk.Button(low, style='Side.TButton', text=_('Settings'), command=self.settings_window)
        b.pack(fill='x')
        t.icon(b, 'settings', 'side_muted')
        frame, self.side = theme.scrolled(side, t, ttk.Treeview, 'Side.TFrame', show='tree', columns=('score',), selectmode='browse', style='Side.Treeview')
        self.side.column('#0', width=px(200), stretch=True)
        self.side.column('score', width=1, minwidth=1, stretch=False, anchor='e')
        frame.pack(fill='both', expand=True, pady=(px(10), 0))
        self.side.bind('<<TreeviewSelect>>', lambda e: self.pick_side())
        self.show_footer()

        head = ttk.Frame(main)
        head.pack(fill='x')
        line = ttk.Frame(head)
        line.pack(fill='x')
        self.pages = theme.Segments(line, self.show_page)
        self.pages.fill([('overview', _('Overview')), ('list', _('All settings'))], self.page)
        for name in ('overview', 'list'):
            t.icon(self.pages.buttons[name], name)
        self.pages.configure(width=sum(b.winfo_reqwidth() + px(3) for b in self.pages.buttons.values()))
        self.title = ttk.Label(line, style='Title.TLabel', text=_('Reading the benchmarks'), justify='left')
        self.title.pack(side='left', anchor='w')
        self.about = ttk.Label(head, style='Muted.TLabel', text=' ')
        self.about.pack(anchor='w', pady=(px(1), px(8)))
        self.levels = theme.Segments(head, self.pick_level)
        self.levels.pack(fill='x', pady=(0, px(8)))

        self.notice = ttk.Frame(head)
        self.notice.pack(fill='x', pady=(px(2), 0))
        self.notice_text = ttk.Label(self.notice, style='Review.TLabel', justify='left')
        self.notice_force = ttk.Checkbutton(self.notice, text=_('Run it on this computer anyway'), variable=self.force, command=self.refresh)
        self.notice_admin = ttk.Button(self.notice, text=_('Restart as administrator'), command=self.restart_as_admin)
        self.notice_back = ttk.Button(self.notice, text=_('Back to this computer'), command=lambda: self.show_computer(''))

        self.actions = theme.Flow(head, px(8))
        self.actions.pack(fill='x', pady=(0, px(12)))
        self.buttons = {name: ttk.Button(self.actions, text=text, command=command) for name, text, command in (
            ('audit', '', self.audit), ('fix', '', self.fix), ('tests', '', self.run_tests), ('preview', _('Preview'), self.preview), ('apply', '', self.apply),
            ('undo', _('Undo a run'), self.undo), ('commands', _('Commands'), self.commands))}
        for name, b in self.buttons.items():
            t.icon(b, ICON[name])
        self.more_button = ttk.Menubutton(self.actions)
        self.more_menu = tk.Menu(self.more_button, tearoff=False, postcommand=self.fill_more)
        self.more_button['menu'] = self.more_menu
        self.busy = ttk.Frame(head)
        self.stop_button = ttk.Button(self.busy, text=_('Stop'), command=self.stop)
        self.stop_button.pack(side='left', padx=(0, px(12)))
        t.icon(self.stop_button, 'stop', 'fail')
        inner = ttk.Frame(self.busy)
        inner.pack(side='left', fill='x', expand=True)
        self.doing = ttk.Label(inner, text=' ')
        self.doing.pack(anchor='w')
        self.bar = theme.Progress(inner, t)
        self.bar.pack(fill='x', pady=(px(5), 0))

        # Two pages: the overview, and the list with its map
        self.overview = Overview(main, self)
        self.list_page = ttk.Frame(main)
        self.card = ttk.Frame(self.list_page, style='Card.TFrame', padding=(px(18), px(14), px(18), px(8)))
        self.card.pack(fill='x', pady=(0, px(12)))
        self.strip = theme.Strip(self.card, t, self.hover, self.select, self.show_chapter)
        self.strip.pack(fill='x')
        line = ttk.Frame(self.card, style='Surface.TFrame')
        line.pack(fill='x', pady=(px(4), 0))
        self.summary = ttk.Label(line, style='Surface.TLabel', text=' ')
        self.summary.pack(side='left')
        self.worse_button = ttk.Button(line, style='Fail.Link.TButton', command=self.show_worse)
        self.body = ttk.Panedwindow(self.list_page, orient='vertical')
        self.body.pack(fill='both', expand=True)
        middle = ttk.Panedwindow(self.body, orient='horizontal')
        self.body.add(middle, weight=4)
        left, right = ttk.Frame(middle), ttk.Frame(middle, style='Card.TFrame', padding=(px(4), px(12), px(4), px(4)))
        middle.add(left, weight=1)
        middle.add(right, weight=0)

        line = ttk.Frame(left)
        line.pack(fill='x', pady=(0, px(6)))
        self.find = theme.Hint(line, t, _('Find a setting'), lambda: self.pick_filter(''), width=15)
        self.find.pack(side='left', anchor='n', padx=(0, px(8)))
        self.filters = theme.Segments(line, self.pick_filter)
        self.filters.pack(side='left', fill='x', expand=True)
        self.filters.fill([('all', _('All'))], 'all')
        line = ttk.Frame(left)
        line.pack(side='bottom', fill='x', pady=(px(2), px(2)))
        self.tick_shown = ttk.Button(line, style='Link.TButton', text=_('Tick all shown'), command=self.tick_all)
        self.tick_shown.pack(side='left')
        self.tick_none = ttk.Button(line, style='Link.TButton', text=_('Clear ticks'), command=self.untick_all)
        self.tick_none.pack(side='left')
        self.shown = ttk.Label(line, style='Muted.TLabel')
        self.shown.pack(side='left', padx=px(8))
        self.log_button = ttk.Button(line, style='Link.TButton', text=_('Show output'), command=self.toggle_log)
        self.log_button.pack(side='right')
        box = ttk.Frame(left, style='Card.TFrame', padding=(px(8), px(5), px(5), px(6)))
        box.pack(fill='both', expand=True)
        self.table = Rows(box, t, self.pick_setting, self.tick_line, self.fold)
        self.table.pack(fill='both', expand=True)

        self.setting_title = ttk.Label(right, style='Surface.Heading.TLabel', justify='left', padding=(px(14), 0))
        self.setting_title.pack(fill='x')
        self.chips = theme.Flow(right, px(6), style='Surface.TFrame')
        self.chips.pack(fill='x', padx=px(14), pady=(px(8), 0))
        self.setting_state = ttk.Label(right, style='Surface.Muted.TLabel', justify='left', padding=(px(14), px(8), px(14), px(8)))
        self.setting_state.pack(fill='x')
        self.tabs = theme.Segments(right, lambda v: self.show_setting(), style='Surface.TFrame')
        self.tabs.pack(fill='x', padx=px(10))
        self.tabs.fill([(k, _(v)) for k, v in DETAILS], 'about')
        self.setting_actions = theme.Flow(right, px(8), style='Surface.TFrame')
        self.setting_actions.pack(side='bottom', fill='x', padx=px(14), pady=px(10))
        self.setting_buttons = {name: ttk.Button(self.setting_actions, text=text, command=command, style='Surface.TButton') for name, text, command in (
            ('fill', _('Fill in and run'), lambda: self.apply([self.setting.number])), ('hand', _('Check by hand'), self.by_hand),
            ('accept', _('Accept'), self.accept), ('unaccept', _('Accept no more'), self.accept_no_more), ('copy', _('Copy'), self.copy_text))}
        for name, b in self.setting_buttons.items():
            t.icon(b, ICON[name], size=15)
        frame, self.text = theme.text_box(right, t)
        frame.pack(fill='both', expand=True)
        head.bind('<Configure>', lambda e: (self.title.configure(wraplength=max(200, e.width - px(330))), self.notice_text.configure(wraplength=max(200, e.width - px(30)))))
        self.middle, self.details = middle, right
        for w in (middle, right, self.card):
            w.bind('<Configure>', lambda e: self.fit_list())
        self.list_page.bind('<Map>', lambda e: self.root.after_idle(self.fit_list))
        self.frame.bind('<Configure>', lambda e: self.fit_side())
        # The window can have its size before these are bound, and then no event comes
        self.root.after(200, lambda: middle.winfo_exists() and (self.fit_side(), self.fit_list()))

        self.log_frame, self.log = theme.text_box(self.body, t, font=t.mono, height=9, wrap='char')
        if self.log_open:
            self.log_open = False
            self.toggle_log()
        middle.bind('<ButtonRelease-1>', lambda e: setattr(self, 'details_width', middle.winfo_width() - middle.sashpos(0)))
        if self.repo is None and self.asked:
            self.show_welcome()
        self.refresh()

    def fit_list(self):
        """How wide the details are: two fifths, or what you made it by dragging the line between them. And where texts wrap.
        Only while the list is on the screen: a hidden page changes its size with its texts, so this would go in circles."""
        if not self.middle.winfo_exists() or not self.list_page.winfo_viewable():
            return
        px, width = self.theme.px, self.middle.winfo_width()
        wanted = self.details_width or min(px(440), max(px(290), int(width * 0.4)))
        self.middle.sashpos(0, max(width - wanted, px(290)))
        for label in (self.setting_title, self.setting_state):
            label.configure(wraplength=max(200, self.details.winfo_width() - px(46)))
        self.summary.configure(wraplength=max(200, self.card.winfo_width() - px(120)))

    def fit_side(self):
        """A small window leaves less room to the list of benchmarks"""
        wide = self.frame.winfo_width() >= self.theme.px(1180)
        self.side_frame.configure(width=self.theme.px(312 if wide else 226))
        self.side.column('score', width=self.theme.px(42) if wide and any(self.scores.values()) else 1)

    def recolor(self):
        theme.menu_colors(self.more_menu, self.theme)

    def save_config(self, **changes):
        self.config.update(changes)
        if not self.options.self_test:
            system.save_config(self.config)

    def switch_theme(self):
        self.choose_colors('light' if self.theme.dark else 'dark')

    def choose_colors(self, choice):
        """light, dark or system"""
        dark = {'light': False, 'dark': True}.get(choice)
        self.theme.set(theme.system_is_dark() if dark is None else dark)
        self.save_config(dark=dark)

    def switch_language(self):
        """Build the window again with the other texts"""
        if self.run:
            self.language.set(i18n.current)
            self.say(_('A script is running. Wait until it is done, or stop it.'))
            return
        i18n.use(self.language.get())
        self.save_config(language=self.language.get())
        self.frame.destroy()
        self.theme.listeners = [self.recolor]
        self.build()
        self.recolor()
        self.fill_side()
        if self.benchmark:
            self.show_benchmark(self.benchmark, self.script.path if self.script else ALL)

    # --- the benchmarks -----------------------------------------------------------------
    def open_repo(self):
        """Find the benchmarks, or ask for them"""
        found = self.options.repo if catalog.is_repo(self.options.repo) else system.find_repo(self.config.get('repo', ''))
        if not found and self.options.self_test:
            raise RuntimeError('The benchmarks were not found: name them with --repo')
        if found:
            self.use_repo(found)
        else:
            self.show_welcome()

    def show_welcome(self):
        """The first start: there is nothing to show yet, so only ask for the benchmarks"""
        self.asked = True
        for b in (self.computers_button, self.schedule_button):
            b.state(['disabled'])
        for w in self.welcome.winfo_children():
            w.destroy()
        self.main.pack_forget()
        self.welcome.pack(side='left', fill='both', expand=True)
        box = ttk.Frame(self.welcome)
        box.place(relx=0.5, rely=0.44, anchor='center')
        ttk.Label(box, image=self.icons[0]).pack(anchor='w', pady=(0, self.theme.px(14)))
        SourcePanel(box, self.theme, self.use_repo).pack()

    def use_repo(self, folder):
        """Read the benchmarks in this folder and show the one for this computer"""
        self.repo = os.path.abspath(folder)
        self.welcome.pack_forget()
        for b in (self.computers_button, self.schedule_button):
            b.state(['!disabled'])
        self.main.pack(side='left', fill='both', expand=True)
        self.save_config(repo=self.repo)
        self.title.configure(text=_('Reading the benchmarks'))
        self.show_footer()
        loaded = queue.Queue()

        def work():
            try:
                trust.checked(self.repo)        # here, so the first run does not wait for it
            except OSError:
                pass                            # the app says so when something is about to run
            try:
                loaded.put(catalog.load(self.repo))
            except OSError as e:
                loaded.put(e)

        def wait():
            try:
                found = loaded.get_nowait()
            except queue.Empty:
                self.root.after(40, wait)
                return
            if isinstance(found, OSError) or not found:
                messagebox.showerror(NAME, _('The benchmarks could not be read: %s') % (found or self.repo))
                return
            before = self.benchmark.folder if self.benchmark else ''
            self.benchmarks, self.benchmark = found, None
            self.states, self.changes = {}, {}
            self.mine = system.for_computer(found, self.computer, alone=not os.environ.get('USERDNSDOMAIN'))
            self.scores = {b.folder: self.score_of(b) for b in self.mine}
            self.fill_side()
            self.show_benchmark(next((b for b in found if b.folder == before), None) or
                                (self.mine[0] if self.mine and not self.mine[0].archived else found[0]))
            if not self.options.self_test:
                self.root.after(1500, self.look_by_itself)
        threading.Thread(target=work, daemon=True).start()
        self.root.after(40, wait)

    def settings_window(self):
        """Everything that is set once. A new language draws the window again, so this opens again after it"""
        again = True
        while again:
            again = SettingsWindow(self).show() == 'again'

    def choose_repo(self):
        path = filedialog.askdirectory(title=_('Folder with the benchmarks'), mustexist=True)
        if path and catalog.is_repo(path):
            self.use_repo(path)
        elif path:
            messagebox.showerror(NAME, _('That folder does not hold the benchmarks. It has BENCHMARKS.md and folders such as Operating Systems in it.'))

    def get_benchmarks(self, what=None):
        found = SourceDialog(self.root, self.theme, what or (source.TESTED, source.TESTED_DATE)).show()
        if found:
            self.use_repo(found)

    def ask_github(self, question, done):
        """Ask in the background, so the window does not wait. done gets the answer or the error"""
        self.looking, answers = True, queue.Queue()

        def work():
            try:
                answers.put(question())
            except (source.SourceError, OSError) as e:
                answers.put(e)

        def wait():
            try:
                found = answers.get_nowait()
            except queue.Empty:
                self.root.after(80, wait)
                return
            self.looking = False
            done(found)
        threading.Thread(target=work, daemon=True).start()
        self.root.after(80, wait)

    def look_for_newer(self):
        """Newer benchmarks? A version with the same benchmarks, for example with a new README, is no reason to download"""
        self.say(_('Looking for newer benchmarks'))
        mine = source.about(self.repo or '').get('commit')

        def question():
            commit, date = source.newest()
            return commit, date, commit == mine or bool(mine) and source.same_benchmarks(mine, commit)

        def done(found):
            self.show_summary()
            if isinstance(found, Exception):
                messagebox.showerror(NAME, str(found))
            elif found[2]:
                messagebox.showinfo(NAME, _('You have the newest benchmarks.'))
            elif self.run:
                self.say(_('A script is running. Wait until it is done, or stop it.'))
            elif found[0] == source.TESTED or messagebox.askokcancel(NAME, _(
                    'There are benchmarks from %s. This app was tested with the ones from %s, so read the commands before you apply a setting.\n\nDownload them?') % (
                        reports.nice(reports.when(found[1]), False), reports.nice(reports.when(source.TESTED_DATE), False))):
                self.get_benchmarks(found[:2])
        self.ask_github(question, done)

    def look_for_app(self, quiet=False):
        """Is there a newer version of this app? quiet: only show the button in the side bar when there is"""
        if self.looking or self.run:
            return

        def done(found):
            if not isinstance(found, Exception):
                self.newer = found
                self.save_config(looked=datetime.date.today().isoformat())
                self.show_footer()
            if quiet:
                return
            if isinstance(found, Exception):
                messagebox.showerror(NAME, str(found))
            elif not found:
                messagebox.showinfo(NAME, _('You have the newest version of this app: %s') % VERSION)
            elif messagebox.askokcancel(NAME, _('Version %s of this app is out. You have %s.\n\nOpen the page to download it?') % (found, VERSION)):
                self.open_releases()
        self.ask_github(source.newer_app, done)

    def look_by_itself(self):
        """Once a day, and only when you turned it on in Settings. The app never asks GitHub anything by itself otherwise"""
        if self.config.get('updates') and self.config.get('looked') != datetime.date.today().isoformat():
            self.look_for_app(quiet=True)

    def open_releases(self):
        webbrowser.open('https://github.com/%s/releases' % source.APP)

    def is_old(self):
        """This version is three months old. The app knows that without asking anybody"""
        made = reports.when(VERSION_DATE)
        return (datetime.datetime.now() - made).days > 90 and not self.config.get('updates')

    def fill_side(self):
        words = self.search.get().lower().split()
        opened = {self.side.item(i, 'tags')[1]: self.side.item(i, 'open') for i in self.side.get_children()}
        self.side.delete(*self.side.get_children())
        groups = [('mine', self.mine)] + [(c, [b for b in self.benchmarks if b.category == c]) for c in catalog.CATEGORIES]
        for key, items in groups:
            items = [(self.benchmarks.index(b), b) for b in items if (self.archived.get() or not b.archived) and
                     all(w in (b.label + ' ' + b.category).lower() for w in words)]
            if not items:
                continue
            is_open = bool(words) or opened.get(key, key == 'mine')
            node = self.side.insert('', 'end', text='%s (%d)' % (_('This computer') if key == 'mine' else key, len(items)), open=is_open, tags=('group', key))
            for i, b in items:
                self.side.insert(node, 'end', iid='%s:%d' % ('m' if key == 'mine' else 'b', i), text=re.sub(r'^(?:Microsoft (?=Windows))|(?<=^Ubuntu)( Linux)|(?<=^Debian)( Linux)', '', b.label), values=(self.scores.get(b.folder, ''),))
        self.side.tag_configure('group', font=self.theme.strong)
        self.fit_side()

    def score_of(self, benchmark):
        """The score of a benchmark on this computer, for the side bar. Empty when it was never audited"""
        folder, passed, failed = store.folder_for(self.results_folder, benchmark), 0, 0
        if not os.path.isdir(folder):
            return ''
        decisions = store.Decisions(folder)
        for s in benchmark.scripts:
            state = reports.State(folder, s.name, 40)
            found = collections.Counter(state.result(n, decisions).result for n in set(state.check) | set(state.extra))
            passed, failed = passed + found['pass'], failed + found['fail']
        return '%d%%' % (100 * passed // (passed + failed)) if passed + failed else ''

    def show_scores(self):
        """The score behind this benchmark in the side bar, and behind each of its levels"""
        if not self.source:
            score = self.scores[self.benchmark.folder] = self.score_of(self.benchmark)
            for item in ('m:%d', 'b:%d'):
                item = item % self.benchmarks.index(self.benchmark)
                if self.side.exists(item):
                    self.side.item(item, values=(score,))
            self.fit_side()
        for s in self.benchmark.scripts:
            found = collections.Counter(r.result for r in self.states[s.path].results([x.number for x in s.settings], self.decisions).values())
            tested = found['pass'] + found['fail']
            if s.path in self.levels.buttons:
                self.levels.buttons[s.path].configure(text=_(s.level) + ('  %d%%' % (100 * found['pass'] // tested) if tested else ''))
        self.levels.arrange()

    def pick_side(self):
        chosen = self.side.selection()
        if not chosen:
            return
        _kind, _sep, index = chosen[0].partition(':')
        if index:
            b = self.benchmarks[int(index)]
            if b is not self.benchmark:
                self.show_benchmark(b)
        elif not self.side.item(chosen[0], 'open'):
            self.side.item(chosen[0], open=True)

    def show_computer(self, name, folder=''):
        """Look at the results of another computer, or at this one again when name is empty"""
        if self.run:
            self.say(_('A script is running. Wait until it is done, or stop it.'))
            return
        self.source = name
        benchmark = next((b for b in self.benchmarks if b.folder == folder), None) or self.benchmark
        self.show_benchmark(benchmark)
        self.root.lift()

    def show_benchmark(self, benchmark, level=None):
        if self.run:        # keep what is on the screen while a script reports into it
            self.mark_side()
            self.say(_('A script is running. Wait until it is done, or stop it.'))
            return
        if self.benchmark and self.benchmark is not benchmark:
            self.benchmark.forget()
        self.benchmark = benchmark
        self.title.configure(text=benchmark.product)
        self.about.configure(text=', '.join(x for x in (
            _('Version %s') % benchmark.version if benchmark.version else '', _('archived: a newer version is in this list') if benchmark.archived else '',
            n_('%d recommendation', '%d recommendations', len(benchmark.records)), benchmark.category) if x))
        choices = [(s.path, _(s.level)) for s in benchmark.scripts] + [(ALL, _('Every recommendation'))]
        self.levels.fill(choices, choices[0][0] if level is None else level)
        self.live.clear()
        self.decisions = store.Decisions(self.folder())
        for s in benchmark.scripts:
            self.load_state(s)
        self.show_scores()
        self.mark_side()
        self.pick_level(self.levels.value.get())

    def load_state(self, script):
        """Read the reports of one script: the newest, and what changed since the full audit before it"""
        folder, count = self.folder(), len(script.settings)
        numbers = [s.number for s in script.settings]
        state = self.states[script.path] = reports.State(folder, script.name, count)
        self.changes[script.path] = None
        dates = reports.full_audits(folder, script.name, count, 2) if state.moment else []
        if len(dates) == 2:
            before = reports.State(folder, script.name, count, until=dates[1])
            self.changes[script.path] = reports.compare(before.results(numbers, self.decisions), state.results(numbers, self.decisions), script.settings) + (dates[1],)

    def mark_side(self):
        """Choose the benchmark that is on the screen in the list, when its group is open"""
        for item in ('m:%d', 'b:%d'):
            item = item % self.benchmarks.index(self.benchmark)
            if self.side.exists(item) and self.side.item(self.side.parent(item), 'open'):
                if self.side.selection() != (item,):
                    self.side.selection_set(item)
                self.side.see(item)
                return
        self.side.selection_set(())

    def pick_level(self, value):
        if self.run:
            self.levels.value.set(self.script.path if self.script else ALL)
            self.say(_('A script is running. Wait until it is done, or stop it.'))
            return
        self.script = next((s for s in self.benchmark.scripts if s.path == value), None)
        # In order of their number. A Windows script holds them grouped by kind
        self.settings = sorted(self.script.settings if self.script else self.benchmark.everything(), key=lambda s: catalog.number_key(s.number))
        self.ticked, self.setting = set(), None
        self.force.set(False)
        if self.script and self.script.kind == catalog.SHELL and self.profile.get() not in self.script.profiles:
            self.profile.set('')
        self.by_number = {s.number: s for s in self.settings}
        self.strip.chosen = None
        self.recompute()
        self.fill_filters('all')
        self.find.clear()
        self.strip.show(self.settings, self.view)
        self.closed = set()
        self.table.chosen = ''
        self.fill_table()
        if self.settings:
            self.table.choose(self.settings[0].number)
            self.table.box.yview_moveto(0)
        else:
            self.show_setting()
        self.page = self.wanted if self.has_overview() else 'list'
        self.refresh()
        self.show_page(self.page, False)

    # --- the two pages --------------------------------------------------------------------
    def has_overview(self):
        """There is something to say about this computer: it was audited, or it can be"""
        scripts = [self.script] if self.script else self.benchmark.scripts
        return any(s.kind in (catalog.SHELL, catalog.REGISTRY) and (self.states[s.path].moment or not self.source and self.runs_here(s)[0]) for s in scripts)

    def show_page(self, name, wanted=True):
        """overview or list. wanted: the person chose it, so the next benchmark opens there too"""
        if name == 'overview' and not self.has_overview():
            name = 'list'
        if wanted:
            self.wanted = name
        changed, self.page = self.page != name, name
        self.pages.value.set(name)
        if self.has_overview():
            self.pages.pack(side='right', anchor='n')
        else:
            self.pages.pack_forget()
        show, hide = (self.overview, self.list_page) if name == 'overview' else (self.list_page, self.overview)
        hide.pack_forget()
        show.pack(fill='both', expand=True)
        if changed:
            self.refresh()
        elif name == 'overview':
            self.overview.show()

    def show_filter(self, name, only=None):
        """The list with only these settings. only: some of them"""
        self.show_page('list')
        self.find.clear()
        self.fill_filters(name)
        self.narrow = only
        self.fill_table()
        if self.visible:
            self.table.choose(self.visible[0].number)
            self.table.see(self.visible[0].number)

    def open_chapter(self, name):
        self.show_page('list')
        self.find.clear()
        self.fill_filters('all')
        self.fill_table()
        self.show_chapter(name)

    def moment(self):
        """When the newest audit on the screen ran"""
        return max([self.states[s.path].moment for s in ([self.script] if self.script else self.benchmark.scripts) if self.states[s.path].moment], default=None)

    def changed(self):
        """(how many got better, how many worse) since the audit before"""
        changes = [self.changes.get(s.path) for s in ([self.script] if self.script else self.benchmark.scripts)]
        return sum(len(c[1]) for c in changes if c), len(self.worse())

    def history(self):
        """[(moment, passed, failed)] of the last full audits, oldest first. The tests of the benchmark run right after an audit, so
        they count with it: up to a second before the next audit"""
        script = self.script
        if not script:
            return []
        folder, count = self.folder(), len(script.settings)
        out = []
        moments = reports.full_audits(folder, script.name, count, 12)
        if not moments:
            return []
        for i in range(len(moments) - 1, 0, -1):
            moment = moments[i]
            key = (folder, script.path, moment, len(self.decisions.accepted), len(self.decisions.marked))
            if key not in self.past:
                found = collections.Counter(r.result for r in reports.State(folder, script.name, count, until=moments[i - 1] - datetime.timedelta(seconds=1)).results(
                    [s.number for s in script.settings], self.decisions).values())
                self.past[key] = (moment, found['pass'], found['fail'])
            out.append(self.past[key])
        tally = self.tally()[0]         # the newest is what the screen shows. It is not kept: its tests can still run
        return out + [(moments[0], tally['pass'], tally['fail'])]

    def unready(self):
        """The settings that fail and that the script does not repair by itself"""
        ready = {n for s in ([self.script] if self.script else self.auditable()) for n in self.fixable(s)}
        return {n for n, r in self.view.items() if r.result == 'fail' and n not in ready}

    def fix_level(self, script):
        """Go to this level, then fix what fails there"""
        self.levels.value.set(script.path)
        self.pick_level(script.path)
        self.fix()

    def next_steps(self):
        """What to do now, the most important first: [{icon, title, text, button, command}]"""
        out, count = [], self.tally()[0]
        worse, failing = len(self.worse()), self.failing
        for s in [] if self.script or self.source else self.auditable():      # every level: one card for each that has something to fix
            many = len(self.fixable(s))
            if many:
                out.append(dict(icon='fix', title=n_('Fix %d setting', 'Fix %d settings', many) + ', ' + _(s.level), button=_('Fix them'), command=lambda s=s: self.fix_level(s),
                                main=True, text=_('The script can repair what fails here. You see every setting first, and a backup is saved.')))
        if worse:
            out.append(dict(icon='worse', color='fail', title=n_('%d setting got worse', '%d settings got worse', worse), button=_('Show'), command=self.show_worse,
                            text=_('It passed in the audit before and fails now.') if worse == 1 else _('They passed in the audit before and fail now.')))
        if failing:
            out.insert(0, dict(icon='fix', title=n_('Fix %d setting', 'Fix %d settings', len(failing)), button=_('Fix them'), command=self.fix, main=True,
                               text=_('The script can repair what fails here. You see every setting first, and a backup is saved.')))
        rest = len(self.unready())
        if rest > 0:
            out.append(dict(icon='look', title=n_('Look at %d that fails', 'Look at %d that fail', rest), button=_('Show'), command=lambda: self.show_filter('fail', self.unready()),
                            text=_('These need a decision or a value from you, so read their commands before you apply them.')))
        tests = sum(len(self.tests(s)) for s in ([self.script] if self.script else self.auditable()) if s.kind == catalog.SHELL) if not self.source else 0
        if tests:
            out.append(dict(icon='tests', title=n_('Run %d more test', 'Run %d more tests', tests), button=_('Run'), command=self.run_tests,
                            text=_('They come from the audit steps in the benchmark. They change nothing, but need administrator rights.')))
        if count['manual']:
            out.append(dict(icon='hand', title=n_('Check %d by hand', 'Check %d by hand', count['manual']), button=_('Show'), command=lambda: self.show_filter('manual'),
                            text=_('The script has no test for these. The steps are with each setting.')))
        if not count['fail'] and count['pass']:
            out.insert(0, dict(icon='good', color='pass', title=_('Nothing fails'), button=_('Save report'), command=self.save_report,
                               text=_('Everything that was tested passes.')) if self.script else out.pop(0) if out else {})
        return [x for x in out if x][:4]

    def pick_filter(self, _name):
        self.narrow = None
        self.fill_table()

    def fill_filters(self, chosen):
        """Only the filters that can match something"""
        states, found = {s.state for s in self.settings}, {r.result for r in self.view.values()}
        kinds = {s.kind for s in ([self.script] if self.script else self.benchmark.scripts)}
        tested = bool(kinds & {catalog.SHELL, catalog.REGISTRY})
        shown = [(k, _(v)) for k, v in FILTERS if k == 'all' or k in states or k in found or k in ('fail', 'pass') and tested or k == 'worse' and self.worse()]
        self.filters.fill(shown, chosen if chosen in dict(shown) else 'all')
        if chosen != 'fail':
            self.narrow = None

    def recompute(self, number=None):
        """Put together what is known: reports, the run that is going on, and decisions"""
        scripts = [self.script] if self.script else self.benchmark.scripts
        if number is None:
            self.view = {}
        for s in scripts:
            state, live = self.states[s.path], self.live[s.path]
            for n in [number] if number else [x.number for x in s.settings]:
                result = live.get(n) or state.result(n, self.decisions)
                if result.result:
                    self.view[n] = result
        if number is None and not self.script:      # marks of recommendations that no script holds
            for s in self.settings:
                mark = self.decisions.marked.get(s.number)
                if s.state == 'hand' and mark:
                    self.view[s.number] = reports.Result(mark['result'], mark.get('note', ''), 'person', reports.when(mark['date']))
                if s.state == 'hand' and self.decisions.is_accepted(s.number) and self.view.get(s.number, reports.NONE).result != 'pass':
                    self.view[s.number] = reports.Result('accepted')
        self.strip.results = self.view

    def worse(self):
        """{number} of the settings that passed in the audit before and fail now"""
        out = set()
        for s in [self.script] if self.script else self.benchmark.scripts:
            out |= {x[0].number for x in (self.changes.get(s.path) or ((),))[0]}
        return {n for n in out if self.view.get(n, reports.NONE).result == 'fail'}

    def show_worse(self):
        self.show_filter('worse')

    def show_all(self):
        """Draw everything again after results or decisions changed"""
        self.strip.draw()
        self.show_scores()
        self.fill_filters(self.filters.value.get())
        self.fill_table()
        self.show_setting()
        self.refresh()

    def fill_more(self):
        menu, script = self.more_menu, self.script
        menu.delete(0, 'end')
        has = bool(script and self.states[script.path].moment)
        menu.add_command(label=_('Save report'), command=self.save_report, state='normal' if has else 'disabled')
        menu.add_command(label=_('Compare audits'), command=self.compare, state='normal' if has else 'disabled')
        if self.failing:
            many = len([s for s in runner.Plan(script, runner.APPLY, (), self.profile.get(), skip=self.accepted(script)).scope() if not s.holes])
            menu.add_separator()
            menu.add_command(label=n_('Apply every ready setting (%d)', 'Apply every ready setting (%d)', many), command=self.apply)
        if script.kind == catalog.SHELL and not self.source:
            if script.profiles:
                menu.add_separator()
                menu.add_command(label=_('Include settings only for a'), state='disabled')
                names = {'server': _('Server'), 'workstation': _('Workstation'), '': _('None of these')}
                for name in script.profiles + ['']:
                    menu.add_radiobutton(label=names.get(name, name.capitalize()), value=name, variable=self.profile, command=self.refresh)
            if script.need_root and not self.admin:
                menu.add_separator()
                menu.add_checkbutton(label=_('Audit as administrator'), variable=self.as_admin)

    # --- the table ----------------------------------------------------------------------
    def fill_table(self):
        if not self.benchmark:
            return
        words, only = self.find.get().lower().split(), self.filters.value.get()
        worse = self.worse() if only == 'worse' else ()
        self.visible = []
        for s in self.settings:
            result = self.view.get(s.number, reports.NONE).result
            if only != 'all' and only != s.state and only != result and s.number not in worse:
                continue
            if self.narrow is not None and s.number not in self.narrow:
                continue
            if words:
                text = (s.number + ' ' + s.title + ' ' + s.code + ' ' + (self.benchmark.records.get(s.number, {}).get('Description') or '')).lower()
                if not all(w in text for w in words):
                    continue
            self.visible.append(s)
        self.parts = self.find_parts()
        lines, last = [], None
        for s in self.visible:
            part = theme.chapter(s.number)[1] if self.parts else None
            if part != last:
                lines.append(self.part_line(part))
                last = part
            if part is None or words or part not in self.closed:
                lines.append(self.line(s))
        self.table.show(lines, not self.script)
        self.count()

    def find_parts(self):
        """{'5.1': its settings}, or nothing when the numbers of this benchmark do not group them"""
        parts = collections.OrderedDict()
        for s in self.settings:
            parts.setdefault(theme.chapter(s.number)[1], []).append(s)
        return parts if len(parts) > 1 and len(self.settings) >= 2 * len(parts) else {}

    def part_line(self, part):
        """The line above the settings of one part: how many fail and pass, and an arrow"""
        settings = self.parts[part]
        count = collections.Counter(self.view.get(s.number, reports.NONE).result for s in settings)
        text = ', '.join([n_('%d fail', '%d fail', count['fail'])] * bool(count['fail']) + [n_('%d pass', '%d pass', count['pass'])] * bool(count['pass'])) or \
            n_('%d setting', '%d settings', len(settings))
        ticked = sum(1 for s in settings if s.number in self.ticked)
        box = None if not self.script else True if ticked == len(settings) else 0.5 if ticked else False
        opened = part not in self.closed or bool(self.find.get())
        return Line(PART + part, part, box, 'open' if opened else 'closed', True, text, count=count)

    def line(self, s):
        result = self.view.get(s.number, reports.NONE).result
        # What passes, and what is for another kind of computer, needs no attention
        quiet = result == 'pass' or not result and s.role not in ('all', self.profile.get())
        return Line(s.number, s.number, (s.number in self.ticked) if self.script else None, s.state, title=catalog.short(s.title), how=_(STATE[s.state]), result=result,
                    word=_(RESULT.get(result, result)) if result else '' if s.role == 'all' else _('Only %s') % s.role, quiet=quiet,
                    level='' if self.script else self.benchmark.records.get(s.number, {}).get('Level', ''))

    def fold(self, key, closed):
        """Fold or unfold a part of the list. For a setting: the part it is in"""
        if not self.parts or not key:
            return
        part = key[len(PART):] if key.startswith(PART) else theme.chapter(key)[1]
        if closed and not key.startswith(PART):         # first go to the line of the part
            self.table.choose(PART + part, False)
            self.table.see(PART + part)
        elif closed != (part in self.closed):
            (self.closed.add if closed else self.closed.discard)(part)
            self.fill_table()

    def show_row(self, number):
        """Unfold the part of this setting and scroll to it"""
        part = theme.chapter(number)[1]
        if self.parts and part in self.closed:
            self.closed.discard(part)
            self.fill_table()
        self.table.see(number)

    def show_chapter(self, name):
        """Go to a chapter of the map in the list"""
        if self.find.get() or self.filters.value.get() not in ('all', 'fail'):
            self.find.clear()
            self.filters.value.set('all')
            self.fill_table()
        number = next((x for x in self.rows() if theme.chapter(x)[0] == name), None)
        if number:
            self.show_row(number)
            self.table.choose(number)
            self.table.see(PART + theme.chapter(number)[1] if self.parts else number, top=True)
        elif self.filters.value.get() != 'all':     # nothing fails there
            self.filters.value.set('all')
            self.fill_table()
            self.show_chapter(name)

    def rows(self):
        """The numbers in the list, in order, also of the folded parts"""
        return [s.number for s in self.visible]

    def update_row(self, number):
        s = self.by_number.get(number)
        if s:
            self.table.change(self.line(s))
            if self.parts:
                self.table.change(self.part_line(theme.chapter(number)[1]))
            self.strip.refresh(number)

    def count(self):
        n = len(self.ticked)
        text = _('%d of %d shown') % (len(self.visible), len(self.settings)) if len(self.visible) != len(self.settings) else \
            n_('%d setting', '%d settings', len(self.settings))
        self.shown.configure(text=text + (', ' + n_('%d ticked', '%d ticked', n) if n else ''))
        self.tick_shown.state(['!disabled' if self.script and self.visible else 'disabled'])
        self.tick_none.state(['!disabled' if n else 'disabled'])

    def tick_line(self, key):
        """A click on a box in the list, or the space bar"""
        if not self.script or not key:
            return
        if key.startswith(PART):
            self.tick_part(key[len(PART):])
        else:
            self.tick([key], key not in self.ticked)

    def tick_part(self, part):
        """Tick the settings of a part that are in the list, or clear them when they are all ticked"""
        shown = {s.number for s in self.visible}
        numbers = [s.number for s in self.parts[part] if s.number in shown]
        self.tick(numbers, not all(n in self.ticked for n in numbers))

    def tick(self, numbers, on):
        for number in numbers:
            (self.ticked.add if on else self.ticked.discard)(number)
            if len(numbers) < 12:
                self.update_row(number)
        if len(numbers) >= 12:
            self.fill_table()
        self.count()
        self.refresh()

    def tick_all(self):
        self.tick([s.number for s in self.visible], True)

    def untick_all(self):
        self.tick(sorted(self.ticked), False)

    def select(self, setting):
        self.show_page('list')
        if setting.number not in self.rows():       # hidden by the filter
            self.find.clear()
            self.fill_filters('all')
            self.fill_table()
        self.show_row(setting.number)
        self.table.choose(setting.number)
        self.table.see(setting.number)

    def hover(self, setting):
        if setting:
            result = self.view.get(setting.number, reports.NONE).result
            self.worse_button.pack_forget()
            self.summary.configure(text='%s  %s: %s' % (setting.number, setting.title, _(RESULT.get(result) or STATE[setting.state])))
        else:
            self.show_summary()

    def pick_setting(self, key):
        setting = self.by_number.get(key)
        if setting:
            self.setting = setting
            self.strip.choose(setting.number)
            self.show_setting()

    # --- one setting ----------------------------------------------------------------------
    def show_setting(self):
        s, text = self.setting, self.text
        text.delete('1.0', 'end')
        self.show_setting_actions()
        if not s:
            self.setting_title.configure(text='')
            self.setting_state.configure(text='')
            self.chips.show([])
            return
        record = self.benchmark.records.get(s.number, {})
        found = self.view.get(s.number, reports.NONE)
        self.setting_title.configure(text='%s  %s' % (s.number, re.sub(r' \((Automated|Manual)\)$', '', s.title)))
        self.show_chips(s, record, found.result)
        where = self.script or s.script
        about = {'ready': _('Ready: runs when you apply %s.') % (_(where.level) if where else ''), 'hand': _('By hand: no script does this. The steps are under Fix.'),
                 'review': _('Review first: %s.') % (s.reason or _('read the commands'))}[s.state]
        if s.role in catalog.ROLES:
            about += ' ' + (_('Only for domain controllers.') if s.role == 'DC' else _('Only for member servers.'))
        elif s.role != 'all':
            about += ' ' + _('Only with the %s profile.') % s.role
        self.setting_state.configure(text=about)
        tab = self.tabs.value.get()

        def part(heading, body):
            if body and body.strip():
                text.insert('end', heading + '\n', 'heading', reflow(body) + '\n')

        def lines(body, empty):
            for line, code in steps(body) if (body or '').strip() else [(empty, False)]:
                text.insert('end', line + '\n', 'code' if code else '')

        no_text = _('The benchmark has no text for this. Check the PDF from CIS.')
        if tab == 'about':
            self.show_result(s, found)
            note = self.notes[where.path].get(s.number) if where else ''
            if note:
                text.insert('end', _('The last apply said: %s') % note + '\n', 'fail')
            part(_('What it is'), record.get('Description'))
            part(_('Why'), record.get('Rationale'))
            part(_('What it can break'), record.get('Impact'))
            part(_('Value before any change'), record.get('Default Value'))
            part(_('Level'), record.get('Level'))
        elif tab == 'commands':
            if s.code:
                if s.holes:
                    text.insert('end', _('Values to fill in: %s') % ', '.join(s.holes) + '\n', 'review')
                    if not s.fillable and s.script.kind == catalog.SHELL:
                        text.insert('end', _('These commands also need changes by hand, so the app only copies them.') + '\n', 'review')
                text.insert('end', {catalog.REGISTRY: _('What the script sets'), catalog.COMMANDS: _('Commands to paste')}.get(
                    s.script.kind, _('What the script runs')) + '\n', 'heading')
                text.insert('end', s.code + '\n', 'code')
                if s.check:
                    text.insert('end', _('How the audit tests it') + '\n', 'heading')
                    text.insert('end', s.check + '\n', 'code')
            else:
                text.insert('end', _('No script does this. The steps are under Fix.'))
        elif tab == 'audit':
            lines(record.get('Audit'), no_text)
        elif tab == 'fix':
            lines(record.get('Remediation'), no_text)
        else:
            part(_('References'), record.get('References'))
            part(_('Additional information'), record.get('Additional Information'))
            part(_('Applies to'), record.get('Profile Applicability'))
            if text.index('end-1c') == '1.0':
                text.insert('end', _('The benchmark gives no references here.'))
        text.yview_moveto(0)

    def show_chips(self, s, record, result):
        """The facts about a setting in a few words"""
        old = self.chips.winfo_children()
        self.chips.show([])
        for w in old:
            w.destroy()
        words = [({'pass': 'Good', 'done': 'Good', 'fail': 'Bad', 'failed': 'Bad', 'accepted': 'Warm'}.get(result, 'Other'), _(RESULT[result]))] if result else []
        words += [('Other', _(STATE[s.state])), ('Other', record.get('Level', '')), ('Other', _('Only %s') % s.role if s.role != 'all' else '')]
        self.chips.show([ttk.Label(self.chips, text=text, style=style + '.Chip.TLabel') for style, text in words if text])

    def show_result(self, s, found):
        """The result, where it comes from, and the reason when it is accepted"""
        text = self.text
        if not found.result:
            return
        name = {'done': 'pass', 'failed': 'fail'}.get(found.result, found.result)
        start = text.index('end-1c')
        self.explain_result(s, found, name)
        text.tag_add('band-' + name, start, 'end-1c')

    def explain_result(self, s, found, name):
        text = self.text
        text.insert('end', _(RESULT.get(found.result, found.result)) + '\n', (name, 'result'))
        if found.result == 'accepted':
            text.insert('end', reports.accepted_text(self.decisions.accepted.get(s.number, {})) + '\n')
            below = self.states[(self.script or s.script).path].result(s.number) if (self.script or s.script) else reports.NONE
            if below.detail:
                text.insert('end', below.detail + '\n', 'muted')
            return
        if s.number in self.worse():
            text.insert('end', _('It passed in the audit before.') + '\n', 'fail')
        if found.detail:
            text.insert('end', found.detail + '\n')
        elif found.result == 'manual':
            text.insert('end', _('No test for this one. Use "Check by hand" to go through the steps.') + '\n')
        if found.how == 'benchmark':
            text.insert('end', _('Tested with the audit steps of the benchmark, %s') % reports.nice(found.date) + '\n', 'muted')
        elif found.how == 'person':
            text.insert('end', reports.nice(found.date) + '\n', 'muted')

    def copy_text(self):
        """Copy the commands on the screen, or all of the text when it has none"""
        ranges = self.text.tag_ranges('code')
        parts = [self.text.get(a, b) for a, b in zip(ranges[::2], ranges[1::2])] if ranges else [self.text.get('1.0', 'end-1c')]
        self.root.clipboard_clear()
        self.root.clipboard_append(''.join(parts).strip('\n') + '\n')
        self.setting_buttons['copy'].configure(text=_('Copied'))
        self.root.after(1500, lambda: self.setting_buttons['copy'].winfo_exists() and self.setting_buttons['copy'].configure(text=_('Copy')))

    def show_setting_actions(self):
        """The buttons that fit the result of this setting"""
        s, show = self.setting, []
        if s and not self.run:
            result = self.view.get(s.number, reports.NONE)
            many = len(self.ticked) if s.number in self.ticked else 1
            script = self.script or s.script
            if self.script and s.fillable and self.can_run(script):
                show.append('fill')
            if (result.result in ('manual', '') and (s.state == 'hand' or can_run_steps(script) or result.result) and (not script or script.kind != catalog.COMMANDS)) or \
                    s.number in self.decisions.marked:
                show.append('hand')
            if result.result == 'accepted':
                show.append('unaccept')
            elif result.result in ('fail', 'manual') or s.state == 'hand' and result.result != 'pass':
                self.setting_buttons['accept'].configure(text=n_('Accept', 'Accept %d ticked settings', many) if many > 1 else _('Accept'))
                show.append('accept')
        if s and self.tabs.value.get() in ('commands', 'audit', 'fix'):
            show.append('copy')
        self.setting_actions.show([self.setting_buttons[x] for x in show])

    # --- buttons and messages ---------------------------------------------------------------
    def refresh(self):
        """Show the buttons that fit this script, with the number of settings they work on"""
        for w in (self.notice_text, self.notice_force, self.notice_admin, self.notice_back):
            w.pack_forget()
        self.notice.configure(height=1)
        self.show_setting_actions()
        if self.run:
            self.worse_button.pack_forget()
            self.actions.pack_forget()
            self.busy.pack(fill='x', pady=(self.theme.px(2), self.theme.px(10)))
            if self.page == 'overview':
                self.overview.show()
            return
        self.busy.pack_forget()
        self.actions.pack(fill='x', pady=(self.theme.px(2), self.theme.px(10)))
        if not self.benchmark:
            self.actions.show([])
            return
        choice = self.for_other_computer() if self.source else self.for_script(self.script) if self.script else self.for_every_level()
        self.can_audit = 'audit' in choice.show
        if self.page == 'overview':         # the rest is on the cards of the page
            choice.show = [x for x in choice.show if x in ('audit', 'undo')] if self.moment() else []
            if choice.admin:
                choice.notice, choice.admin = '', False
        self.show_buttons(choice)
        self.show_notice(choice)
        self.show_summary()
        if self.page == 'overview':
            self.overview.show()

    def for_other_computer(self):
        """The results of another computer: nothing can run on it from here"""
        moment, choice = self.moment(), Choice()
        choice.notice = _('You are looking at the results of %s.') % self.source + (' ' + _('Audited %s.') % reports.nice(moment) if moment else '')
        choice.show = ['commands'] if self.script else []
        self.failing = []
        return choice

    def for_every_level(self):
        choice, self.failing = Choice(), []
        if self.auditable():
            self.buttons['audit'].configure(text=_('Audit every level'))
            choice.show = ['audit']
            tests = sum(len(self.tests(s)) for s in self.auditable())
            if tests:
                self.buttons['tests'].configure(text=n_('Run %d more test', 'Run %d more tests', tests))
                choice.show.append('tests')
        elif not self.benchmark.scripts:
            choice.notice = _('There is no script for this benchmark. The steps for each recommendation are under Fix.')
        return choice

    def for_script(self, script):
        choice, n = Choice(), len(self.ticked)
        can, local = self.may_run(script, choice), script.kind == catalog.APP and 'as administrator' in script.needs
        accepted = [] if n else self.accepted(script)
        many = len([s for s in runner.Plan(script, runner.APPLY, self.ticked, self.profile.get(), skip=accepted).scope() if n or not s.holes])
        runs = script.kind in (catalog.SHELL, catalog.REGISTRY)
        self.failing = self.fixable(script) if runs and can and not n else []
        self.name_buttons(script, n, many)
        if runs:
            choice.show = self.run_buttons(script)
        else:
            choice.show = ['preview', 'apply', 'commands'] if local else ['commands']
            if not n:
                choice.disabled.add('commands')
        if not can:         # what cannot run here is left out: the notice says why
            choice.show = [x for x in choice.show if x == 'commands']
        if not many:
            choice.disabled |= {'apply', 'preview'}
        return choice

    def may_run(self, script, choice):
        """Can this script run here, now? If not, the notice says why, and what helps"""
        can, notice, choice.forceable = self.runs_here(script)
        choice.notice = self.why(notice, script) if notice else ''
        if script.kind == catalog.APP and can:
            if 'as administrator' not in script.needs:
                choice.notice = _('These commands need %s. Tick the ones you want, then copy them to that window.') % script.needs
                return False
            choice.notice = _('Every setting here needs a review. Tick the ones you want to run.')
        if can and self.needs_admin_window(script):
            choice.admin, choice.notice = True, _('Windows needs administrator rights to audit or change these settings.')
            return False
        return can

    def name_buttons(self, script, ticked, ready):
        self.buttons['audit'].configure(text=n_('Audit %d ticked setting', 'Audit %d ticked settings', ticked) if ticked else
                                        _('Audit again') if self.states[script.path].moment else _('Audit this computer'))
        self.buttons['fix'].configure(text=n_('Fix %d setting that fails', 'Fix %d settings that fail', len(self.failing)))
        self.buttons['apply'].configure(text=n_('Apply %d ticked setting', 'Apply %d ticked settings', ticked) if ticked else
                                        n_('Apply %d ready setting', 'Apply %d ready settings', ready))

    def run_buttons(self, script):
        """The buttons of a script that audits, applies and undoes, in their order"""
        show = ['audit']
        if self.failing:            # the ready settings that pass already do not have to run again
            show.append('fix')
        if script.kind == catalog.SHELL:
            tests = len(self.tests(script, self.ticked))
            if tests:
                self.buttons['tests'].configure(text=n_('Run %d more test', 'Run %d more tests', tests))
                show.append('tests')
        else:
            show.append('preview')  # for a shell script, the Apply window and Commands show the same
        if not self.failing:
            show.append('apply')
        if script.kind != catalog.SHELL or script.need_root:
            show.append('undo')
        return show + ['commands']

    def show_buttons(self, choice):
        """One button is filled: the next step"""
        show, script = choice.show, self.script
        main = '' if self.page == 'overview' else next((x for x in ('fix', 'audit') if x in show), 'commands' if not self.source else '')
        row = []
        for name in show:
            b = self.buttons[name]
            b.configure(style='Primary.TButton' if name == main else 'TButton')
            self.theme.icon(b, ICON[name], 'on_accent' if name == main else 'muted')
            b.state(['disabled' if name in choice.disabled else '!disabled'])
            row.append(b)
        if script and script.kind in (catalog.SHELL, catalog.REGISTRY) and (self.states[script.path].moment or len(show) > 1):
            self.more_button.configure(text=_('More') + (' (%s)' % self.profile.get() if self.profile.get() and script.kind == catalog.SHELL else ''))
            row.append(self.more_button)
        self.actions.show(row)

    def show_notice(self, choice):
        px = self.theme.px
        if choice.notice:
            self.notice_text.configure(text=choice.notice)
            self.notice_text.pack(side='top' if len(choice.notice) > 110 else 'left', anchor='w', pady=(0, px(8)), padx=(0, px(14)))
        for shown, w in ((choice.forceable, self.notice_force), (choice.admin, self.notice_admin), (self.source, self.notice_back)):
            if shown:
                w.pack(side='left', pady=(0, px(8)))

    def why(self, reason, script):
        """The reason a script does not run here, in the language of the window"""
        if script.kind == catalog.COMMANDS:
            return _('These are commands to paste into the device or database. Tick the ones you want, then copy them.')
        if script.kind == catalog.SHELL and self.computer.system == 'Windows':
            return _('This is a shell script for Linux, macOS or Unix. On Windows you can read it and copy its commands.')
        if script.kind != catalog.SHELL and self.computer.system != 'Windows':
            return _('This is a PowerShell script for Windows. Here you can read it and copy its commands.')
        if 'bash' in reason:
            return _('This script needs bash, which is not installed.')
        return _('This script is for a different system. This computer runs %s.') % self.computer.name

    def tally(self):
        """(results, the settings that count here, how many are for another kind of computer and so are left out of a run)"""
        mine = [s for s in self.settings if not self.script or self.script.kind != catalog.SHELL or
                s.role in ('all', self.profile.get()) or s.number in self.view]
        return collections.Counter(self.view.get(s.number, reports.NONE).result for s in mine), mine, len(self.settings) - len(mine)

    def show_summary(self):
        self.worse_button.pack_forget()
        if not self.benchmark or self.run or self.looking:
            return
        count, mine, other = self.tally()
        states = collections.Counter(s.state for s in mine)
        moments = [self.states[s.path].moment for s in ([self.script] if self.script else self.benchmark.scripts) if self.states[s.path].moment]
        if count['pass'] or count['fail'] or count['manual'] or count['accepted']:
            parts = [n_('%d pass', '%d pass', count['pass']), n_('%d fail', '%d fail', count['fail'])]
            parts += [n_('%d accepted', '%d accepted', count['accepted'])] if count['accepted'] else []
            parts += [n_('%d to check by hand', '%d to check by hand', count['manual'])] if count['manual'] else []
            rest = len(mine) - sum(count[k] for k in ('pass', 'fail', 'manual', 'accepted'))
            parts += [n_('%d not checked', '%d not checked', rest)] if rest else []
            parts += [n_('%d for another profile', '%d for another profile', other)] if other else []
            text = ', '.join(parts) + '.' + (' ' + _('Audited %s.') % reports.nice(max(moments)) if moments else '')
        else:
            words = {'ready': n_('%d ready to apply (tall marks)', '%d ready to apply (tall marks)', states['ready']),
                     'review': n_('%d to review first (short marks)', '%d to review first (short marks)', states['review']),
                     'hand': n_('%d to do by hand (dots)', '%d to do by hand (dots)', states['hand'])}
            text = ', '.join([words[k] for k in ('ready', 'review', 'hand') if states[k]] +
                             ([n_('%d only for a profile', '%d only for a profile', other)] if other else [])) + '.'
        self.summary.configure(text=text)
        worse = len(self.worse())
        if worse:
            self.worse_button.configure(text=n_('%d got worse', '%d got worse', worse))
            self.worse_button.pack(side='left', padx=self.theme.px(6))

    def say(self, text):
        """One line about what happened, where the summary is"""
        (self.doing if self.run else self.summary).configure(text=text)
        if self.page == 'overview' and not self.run and getattr(self.overview, 'note', None) and self.overview.note.winfo_exists():
            self.overview.note.configure(text=text)

    # --- the rest --------------------------------------------------------------------------------
    def toggle_log(self):
        self.log_open = not self.log_open
        if self.log_open:
            self.body.add(self.log_frame, weight=1)
        else:
            self.body.forget(self.log_frame)
        self.log_button.configure(text=_('Hide output') if self.log_open else _('Show output'))

    def show_footer(self):
        """The buttons in the side bar: when the next audits run, and whether there is a newer version of this app"""
        self.update_button.pack_forget()
        if self.newer or self.is_old():
            self.update_button.configure(text=_('Version %s is out') % self.newer if self.newer else _('Look for a new version'),
                                         command=self.open_releases if self.newer else self.look_for_app)
            self.update_button.pack(fill='x', before=self.computers_button)
        plan = self.config.get('schedule') or {}
        self.schedule_button.configure(text=_('Schedule audits') if not plan.get('on') else (
            _('Audits every week at %s') if plan.get('every') == 'week' else _('Audits every day at %s')) % plan.get('time', ''))

    def open_results(self):
        try:
            system.open_folder(store.make(self.results_folder))
        except OSError as e:
            messagebox.showerror(NAME, str(e))

    def change_results(self):
        if self.run:
            self.say(_('A script is running. Wait until it is done, or stop it.'))
            return
        path = filedialog.askdirectory(title=_('Folder for reports and backups'), initialdir=self.results_folder if os.path.isdir(self.results_folder) else None)
        if path:
            self.results_folder = os.path.abspath(path)
            self.save_config(results=self.results_folder)
            self.show_footer()
            if self.benchmark:
                self.show_computer('')

    def restart_as_admin(self):
        if system.restart_as_admin(['--repo', self.repo or '', '--results', self.results_folder]):
            self.close()

    def close(self):
        if self.run:
            if self.closing or not messagebox.askokcancel(NAME, _('A script is running. Stop it and close?'), icon='warning'):
                return
            self.closing = True
            self.stop()
            return
        window = {'window': self.root.geometry()} if self.root.state() == 'normal' else {}
        self.save_config(archived=self.archived.get(), profile=self.profile.get(), **window)
        self.root.destroy()


def start(options):
    if os.name == 'nt':
        import ctypes
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)      # sharp text on high-resolution screens
        except (AttributeError, OSError):
            pass
    root = theme.new_window()
    failed = []

    def report(kind, value, trace):
        text = ''.join(traceback.format_exception(kind, value, trace))
        if sys.stderr:
            sys.stderr.write(text)
        failed.append(text)
        if options.self_test:
            root.after_idle(root.destroy)
        else:
            messagebox.showerror(NAME, _('Something went wrong in this window. No script was changed.') + '\n\n' + text[-700:])
    root.report_callback_exception = report
    app = App(root, options)
    if options.self_test:
        from . import selftest
        selftest.start(app)
    root.mainloop()
    if failed:
        sys.exit(1)
