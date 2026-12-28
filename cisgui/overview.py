"""The first page of a benchmark: the score, how it changed, what to do next, and the results by chapter."""
import collections
import tkinter as tk
from tkinter import ttk

from . import catalog, draw, reports, theme as looks
from .i18n import _, n_

ORDER = (('pass', 'pass'), ('fail', 'fail'), ('accepted', 'accepted'), ('manual', 'todo'))         # result, color


class Overview(ttk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent)
        self.app, self.theme = app, app.theme
        self.key, self.width, self.waiting, self.cards, self.top = None, 0, None, [], []
        self.box = tk.Canvas(self, highlightthickness=0, borderwidth=0, yscrollincrement=1)
        self.bar = ttk.Scrollbar(self, orient='vertical', command=self.box.yview, style='Window.Vertical.TScrollbar')
        self.bar.pack(side='right', fill='y')
        self.box.pack(side='left', fill='both', expand=True)
        self.inner = ttk.Frame(self.box)
        self.item = self.box.create_window(0, 0, window=self.inner, anchor='nw')
        self.box.configure(yscrollcommand=self.bar.set)
        self.box.bind('<Configure>', lambda e: self.fit())
        self.inner.bind('<Configure>', lambda e: self.box.configure(scrollregion=(0, 0, 1, self.inner.winfo_reqheight())))
        for name in ('<MouseWheel>', '<Button-4>', '<Button-5>'):
            self.bind_all(name, self.wheel, add='+')
        self.bind_all('<FocusIn>', self.follow_focus, add='+')
        self.theme.listeners.append(self.repaint)

    # --- scrolling and size -------------------------------------------------------------
    def wheel(self, event):
        """The wheel works wherever the mouse is on this page"""
        if not self.winfo_exists() or not self.winfo_ismapped() or not str(event.widget).startswith(str(self)):
            return
        way = (-1 if event.num == 4 else 1) if event.num in (4, 5) else -event.delta / (120.0 if abs(event.delta) >= 120 else 3.0)
        if self.inner.winfo_reqheight() > self.box.winfo_height():
            self.box.yview_scroll(int(way * self.theme.px(70)), 'units')

    def follow_focus(self, event):
        """The Tab key can go to something below the edge of the window: scroll to it"""
        if self.winfo_exists() and self.winfo_ismapped() and str(event.widget).startswith(str(self.inner) + '.'):
            self.reveal(event.widget, 0, min(event.widget.winfo_height(), self.theme.px(60)))

    def reveal(self, widget, top, bottom):
        """Scroll until this part of a widget is on the screen"""
        start, whole = widget.winfo_rooty() - self.inner.winfo_rooty(), float(max(1, self.inner.winfo_reqheight()))
        first, high, edge = self.box.canvasy(0), self.box.winfo_height(), self.theme.px(12)
        if start + top < first:
            self.box.yview_moveto(max(0.0, start + top - edge) / whole)
        elif start + bottom > first + high:
            self.box.yview_moveto((start + bottom + edge - high) / whole)

    def by_keyboard(self, canvas, count, now, point, choose, high=0):
        """The arrow keys go through the lines of a drawing, Enter opens one. now: the line it is at, point: go to a line"""
        canvas.configure(takefocus=True)

        def move(step):
            i = min(count - 1, max(0, (-1 if now() is None else now()) + step))
            point(i)
            if high:
                self.reveal(canvas, i * high, (i + 1) * high)
            return 'break'
        for key, step in (('Up', -1), ('Left', -1), ('Down', 1), ('Right', 1), ('Home', -count), ('End', count)):
            canvas.bind('<%s>' % key, lambda e, step=step: move(step))
        canvas.bind('<FocusIn>', lambda e: point(now() or 0))
        canvas.bind('<FocusOut>', lambda e: point(None))
        for key in ('Return', 'space'):
            canvas.bind('<%s>' % key, lambda e: now() is not None and choose(now()))

    def fit(self):
        width = self.box.winfo_width()
        if width != self.width and width > 1:
            self.width = width
            self.box.itemconfigure(self.item, width=width)
            self.place_cards()

    def repaint(self):
        if self.winfo_exists():
            self.key = None
            self.box.configure(bg=self.theme['window'])
            if self.winfo_ismapped():
                self.show()

    # --- the page --------------------------------------------------------------------------
    def show(self):
        """Build the page again when something on it changed"""
        app = self.app
        if not app.benchmark:
            return
        count, _mine, other = app.tally()
        key = (app.benchmark.folder, app.script and app.script.path, bool(app.run), tuple(sorted(count.items())), other, app.source, app.admin,
               app.profile.get(), tuple(sorted(app.worse())), str(app.moment()))
        if key == self.key:
            return
        same = self.key and self.key[:2] == key[:2]
        self.key = key
        for w in self.inner.winfo_children():
            w.destroy()
        self.cards, self.top = [], []
        self.box.configure(bg=self.theme['window'])
        if count['pass'] or count['fail'] or app.run:
            top = ttk.Frame(self.inner)
            top.pack(fill='x')
            self.top = [self.score_card(top, count)] + ([self.history_card(top) if app.script else self.levels_card(top)] if not app.run else [])
            if not app.run:
                self.steps(app.next_steps())
            self.chapters()
        else:
            self.before(count)
        self.place_cards()
        if not same:
            self.box.yview_moveto(0)

    def live(self):
        """While a script runs: the ring and the numbers follow it, a few times a second"""
        if not self.waiting and self.winfo_ismapped():
            self.waiting = self.after(250, self.follow)

    def follow(self):
        self.waiting = None
        if self.winfo_exists() and self.app.run and getattr(self, 'ring', None) and self.ring.winfo_exists():
            count = self.app.tally()[0]
            self.draw_ring(count)
            for name, button in self.numbers.items():
                button.configure(text=self.words(name, count[name]))
            if self.map.winfo_exists():
                self.draw_chapters()

    def heading(self, text):
        px = self.theme.px
        ttk.Label(self.inner, text=text, style='Heading.TLabel').pack(anchor='w', pady=(px(20), px(8)))

    def card(self, parent):
        px = self.theme.px
        return ttk.Frame(parent, style='Card.TFrame', padding=(px(18), px(16), px(18), px(16)))

    # --- the score -----------------------------------------------------------------------------
    def words(self, name, n):
        return {'pass': n_('%d pass', '%d pass', n), 'fail': n_('%d fail', '%d fail', n), 'accepted': n_('%d accepted', '%d accepted', n),
                'manual': n_('%d to check by hand', '%d to check by hand', n)}[name]

    def score_card(self, parent, count):
        px, app = self.theme.px, self.app
        card = self.card(parent)
        self.ring = tk.Canvas(card, width=px(136), height=px(136), highlightthickness=0, borderwidth=0)
        self.ring.pack(side='left', padx=(px(2), px(22)))
        self.draw_ring(count)
        right = ttk.Frame(card, style='Surface.TFrame')
        right.pack(side='left', fill='both', expand=True)
        self.numbers = {}
        for name, color in ORDER:
            if count[name] or name in ('pass', 'fail') or app.run and name == 'manual':
                b = ttk.Button(right, style='Surface.Link.TButton', text=self.words(name, count[name]), command=lambda name=name: app.show_filter(name))
                self.theme.icon(b, 'dot', color, 13)
                b.pack(anchor='w')
                self.numbers[name] = b
        lines = []
        moment = app.moment()
        if moment and not app.run:
            lines.append(_('Audited %s.') % reports.nice(moment))
        other = app.tally()[2]
        if other:
            lines.append(n_('%d for another profile', '%d for another profile', other) + '.')
        self.note = ttk.Label(right, style='Surface.Muted.TLabel', text='\n'.join(lines), justify='left', wraplength=px(330))
        self.note.pack(anchor='w', padx=px(8), pady=(px(6), 0))
        return card

    def draw_ring(self, count):
        """What was tested: how much passes and fails. 100 only when nothing fails"""
        t, px, c = self.theme, self.theme.px, self.ring
        size, tested = px(132), count['pass'] + count['fail']
        parts = [(count['pass'] / float(tested), t['pass']), (count['fail'] / float(tested), t['fail'])] if tested else []
        self.ring_image = draw.ring(c, size, px(12), parts, t['surface'], t['hover'])
        c.delete('all')
        c.configure(bg=t['surface'])
        c.create_image(px(2), px(2), image=self.ring_image, anchor='nw')
        middle = px(2) + size // 2
        c.create_text(middle, middle - px(7), text='%d%%' % (100 * count['pass'] // tested) if tested else '\u2013', font=t.score, fill=t['ink'])
        c.create_text(middle, middle + px(19), text=_('pass'), font=t.small, fill=t['muted'])

    def history_card(self, parent):
        """One column for each audit, as high as its score"""
        px, t = self.theme.px, self.theme
        card = self.card(parent)
        self.history = self.app.history()
        ttk.Label(card, text=_('Over time'), style='Surface.Heading.TLabel').pack(anchor='w')
        self.told = ttk.Label(card, style='Surface.Muted.TLabel', justify='left', wraplength=px(330))
        self.told.pack(anchor='w', pady=(px(2), px(6)))
        if len(self.history) < 2:
            self.told.configure(text=_('After the next audit you see here how the score changes.'))
            return card
        c = tk.Canvas(card, width=px(200), height=px(78), highlightthickness=0, borderwidth=0, cursor='hand2', bg=t['surface'])
        c.pack(fill='x', side='bottom')
        c.bind('<Configure>', lambda e: self.draw_history(c))
        c.bind('<Motion>', lambda e: self.tell(int(e.x) // self.step))
        c.bind('<Leave>', lambda e: self.tell(None))
        c.bind('<Button-1>', lambda e: self.app.script and self.app.compare())
        self.step, self.told_of, self.columns = 1, None, c
        self.by_keyboard(c, len(self.history), lambda: self.told_of, self.tell, lambda i: self.app.compare())
        self.tell(None)
        return card

    def levels_card(self, parent):
        """The score of each level. A click opens it"""
        px, t, app = self.theme.px, self.theme, self.app
        card = self.card(parent)
        ttk.Label(card, text=_('By level'), style='Surface.Heading.TLabel').pack(anchor='w', pady=(0, px(6)))
        high, rows = px(30), []
        for s in app.benchmark.scripts:
            found = collections.Counter(r.result for r in app.states[s.path].results([x.number for x in s.settings], app.decisions).values())
            rows.append((s, found['pass'], found['pass'] + found['fail']))
        c = tk.Canvas(card, width=px(200), height=high * len(rows), highlightthickness=0, borderwidth=0, cursor='hand2', bg=t['surface'])
        c.pack(fill='x')

        at = [None]

        def paint(_event=None):
            c.delete('all')
            first = max(t.body.measure(_(s.level)) for s, _p, _n in rows) + px(16)
            room = max(t.body.measure('100%' if n else _('Not audited yet')) for _s, _p, n in rows) + px(16)
            for i, (s, passed, tested) in enumerate(rows):
                y, right = i * high + high // 2, c.winfo_width() - room
                if i == at[0]:
                    c.create_rectangle(0, i * high, c.winfo_width(), (i + 1) * high, fill=t['select'], width=0)
                c.create_text(0, y, text=_(s.level), anchor='w', font=t.body, fill=t['ink'])
                c.create_rectangle(first, y - px(4), right, y + px(4), fill=t['hover'], width=0)
                if tested:
                    c.create_rectangle(first, y - px(4), first + (right - first) * passed // tested, y + px(4), fill=t['pass'], width=0)
                c.create_text(c.winfo_width(), y, text='%d%%' % (100 * passed // tested) if tested else _('Not audited yet'), anchor='e',
                              font=t.body, fill=t['ink' if tested else 'muted'])
        def point(i):
            at[0] = i
            paint()

        def choose(i):
            if 0 <= i < len(rows):
                app.levels.value.set(rows[i][0].path)
                app.pick_level(rows[i][0].path)
        c.bind('<Configure>', paint)
        c.bind('<Motion>', lambda e: point(int(e.y) // high))
        c.bind('<Leave>', lambda e: point(None))
        c.bind('<Button-1>', lambda e: choose(int(e.y) // high))
        self.by_keyboard(c, len(rows), lambda: at[0], point, choose)
        return card

    def draw_history(self, c):
        px, t = self.theme.px, self.theme
        c.delete('all')
        self.step = step = max(px(8), min(px(46), c.winfo_width() // len(self.history)))
        for i, (_moment, passed, failed) in enumerate(self.history):
            share, last = passed / float(max(1, passed + failed)), i == len(self.history) - 1
            high = max(px(3), int(px(76) * share))
            c.create_rectangle(i * step, px(2), (i + 1) * step - px(4), px(78), fill=t['sunken'], width=0)
            c.create_rectangle(i * step, px(78) - high, (i + 1) * step - px(4), px(78), fill=t['accent' if last else 'none'], width=0)
            if i == self.told_of and draw.has_focus(c):
                c.create_rectangle(i * step, px(2), (i + 1) * step - px(4), px(4), fill=t['ink'], width=0)

    def tell(self, i):
        """The audit under the mouse, or what changed since the one before"""
        self.told_of = i if i is not None and 0 <= i < len(self.history) else None
        if self.columns.winfo_width() > 1:
            self.draw_history(self.columns)
        if self.told_of is not None:
            moment, passed, failed = self.history[i]
            self.told.configure(text='%s: %d%%, %s' % (reports.nice(moment), 100 * passed // max(1, passed + failed), n_('%d fail', '%d fail', failed)))
            return
        better, worse = self.app.changed()
        parts = ([n_('%d better', '%d better', better)] if better else []) + ([n_('%d got worse', '%d got worse', worse)] if worse else [])
        before, now = [100 * passed // max(1, passed + failed) for _moment, passed, failed in self.history[-2:]]
        self.told.configure(text=_('%d%% in the audit before, %d%% now.') % (before, now) + (' ' + ', '.join(parts) + '.' if parts else ''))

    # --- what to do next -------------------------------------------------------------------------
    def steps(self, steps):
        if not steps:
            return
        px = self.theme.px
        self.heading(_('What to do next'))
        self.shelf = ttk.Frame(self.inner)
        self.shelf.pack(fill='x')
        for i, step in enumerate(steps):
            card = self.card(self.shelf)
            line = ttk.Frame(card, style='Surface.TFrame')
            line.pack(fill='x')
            picture = ttk.Label(line, style='Surface.TLabel')
            self.theme.icon(picture, step['icon'], step.get('color', 'accent'), 22)
            picture.pack(side='left', padx=(0, px(10)))
            title = ttk.Label(line, text=step['title'], style='Surface.Heading.TLabel', justify='left')
            title.pack(side='left', fill='x', expand=True)
            text = ttk.Label(card, text=step['text'], style='Surface.Muted.TLabel', justify='left')
            text.pack(anchor='w', pady=(px(8), px(12)))
            button = ttk.Button(card, text=step['button'], command=step['command'], style='Surface.Primary.TButton' if i == 0 and step.get('main') else 'Surface.TButton')
            button.pack(side='bottom', anchor='w')
            self.cards.append((card, title, text))

    def place_cards(self):
        """As many cards next to each other as there is room for"""
        px, n = self.theme.px, len(self.cards)
        if self.width < 2:
            return
        if self.top and self.top[0].winfo_exists():
            beside = len(self.top) == 1 or self.width >= px(760)
            for i, card in enumerate(self.top):
                card.grid(row=0 if beside else i, column=i if beside else 0, sticky='nsew', padx=(px(12) if i and beside else 0, 0), pady=(px(12) if i and not beside else 0, 0))
                self.inner.nametowidget(card.winfo_parent()).columnconfigure(i, weight=1 if i == 0 or beside else 0, uniform='top' if beside else '')
        if not self.cards or not self.cards[0][0].winfo_exists():
            return
        room = max(1, self.width // px(236))
        columns = n if room >= n else 2 if room >= 2 else 1
        for i, (card, title, text) in enumerate(self.cards):
            card.grid(row=i // columns, column=i % columns, sticky='nsew', padx=(0, px(12) if i % columns < columns - 1 else 0), pady=(0, px(12) if i // columns < (n - 1) // columns else 0))
            wide = self.width // columns - px(54)
            title.configure(wraplength=max(px(100), wide - px(34)))
            text.configure(wraplength=max(px(120), wide))
        for i in range(4):
            self.shelf.columnconfigure(i, weight=1 if i < columns else 0, uniform='card' if i < columns else '')

    # --- by chapter -------------------------------------------------------------------------------
    def chapters(self):
        px = self.theme.px
        groups = collections.OrderedDict()
        for s in self.app.settings:
            groups.setdefault(looks.chapter(s.number)[0], []).append(s)
        self.groups = groups
        by_chapter = 1 < len(groups) <= 40
        if not by_chapter:
            # Numbers without chapters: the settings that fail say more than one long bar
            self.groups = collections.OrderedDict((s.number, [s]) for s in self.app.settings if self.app.view.get(s.number, reports.NONE).result == 'fail')
        self.by_chapter = by_chapter
        if not self.groups and not self.app.run:
            self.map = ttk.Frame(self.inner)
            return
        self.heading(_('By chapter') if by_chapter else _('What fails'))
        card = self.card(self.inner)
        card.pack(fill='x', pady=(0, px(12)))
        self.high = px(46) if by_chapter else px(32)
        shown = min(len(self.groups), 40 if by_chapter else 12)
        self.map = tk.Canvas(card, height=max(1, shown) * self.high, highlightthickness=0, borderwidth=0, cursor='hand2', bg=self.theme['surface'])
        self.map.pack(fill='x')
        self.over = None
        self.map.bind('<Configure>', lambda e: self.draw_chapters())
        self.map.bind('<Motion>', lambda e: self.point(int(e.y) // self.high))
        self.map.bind('<Leave>', lambda e: self.point(None))
        self.map.bind('<Button-1>', lambda e: self.open(int(e.y) // self.high))
        self.by_keyboard(self.map, shown, lambda: self.over, self.point, self.open, self.high)

    def point(self, i):
        if i != self.over:
            self.over = i
            self.draw_chapters()

    def open(self, i):
        names = list(self.groups)
        if 0 <= i < len(names):
            if self.by_chapter:
                self.app.open_chapter(names[i])
            else:
                self.app.select(self.groups[names[i]][0])

    def draw_chapters(self):
        """The length of a bar is the number of settings, its colors are their results"""
        t, px, c, view = self.theme, self.theme.px, self.map, self.app.view
        if not isinstance(c, tk.Canvas):
            return
        c.delete('all')
        width, longest = c.winfo_width(), max([len(x) for x in self.groups.values()] or [1])
        first = px(12) + max([t.heading.measure(name) for name in self.groups] or [0]) + px(16)
        room = px(34) + t.body.measure('%s, %s' % (n_('%d fail', '%d fail', 88), n_('%d pass', '%d pass', 188)))
        for i, (name, settings) in enumerate(self.groups.items()):
            top = i * self.high
            if top >= int(c['height']):
                break
            if i == self.over:
                c.create_rectangle(0, top, width, top + self.high, fill=t['sunken'], width=0)
                if draw.has_focus(c):
                    c.create_rectangle(0, top, px(3), top + self.high, fill=t['accent'], width=0)
            if not self.by_chapter:
                c.create_text(px(12), top + self.high // 2, text=name, anchor='w', font=t.strong, fill=t['fail'])
                c.create_text(first, top + self.high // 2, text=catalog.short(settings[0].title), anchor='w', font=t.body, fill=t['ink'])
                continue
            count = collections.Counter(view.get(s.number, reports.NONE).result for s in settings)
            words = [n_('%d fail', '%d fail', count['fail'])] if count['fail'] else []
            words += [n_('%d pass', '%d pass', count['pass'])] if count['pass'] else []
            words = ', '.join(words) or n_('%d setting', '%d settings', len(settings))
            c.create_text(px(12), top + self.high // 2, text=name, anchor='w', font=t.heading, fill=t['ink'])
            right = width - room
            x, y = float(first), top + px(13)
            for result in ('fail', 'pass', 'accepted', 'manual', ''):
                wide = (right - first) * count[result] / float(longest)
                if wide:
                    color = {'fail': 'fail', 'pass': 'pass', 'accepted': 'accepted', 'manual': 'none'}.get(result, 'line')
                    c.create_rectangle(round(x), y - px(5), max(round(x) + 1, round(x + wide) - 1), y + px(5), fill=t[color], width=0)
                    x += wide
            c.create_text(width - px(12), y, text=words, anchor='e', font=t.body, fill=t['ink'])
            bad = [s for s in settings if view.get(s.number, reports.NONE).result == 'fail']
            if bad:
                text = _('Fails: %s') % ', '.join(catalog.short(s.title) for s in bad[:4])
                while t.small.measure(text) > width - first - px(14) and len(text) > 8:
                    text = text[:-6].rstrip(' ,\u2026') + '\u2026'
            else:
                text = _('Nothing that was tested fails here.') if count['pass'] else ''
            c.create_text(first, top + px(32), text=text, anchor='w', font=t.small, fill=t['muted'])

    # --- before the first audit ---------------------------------------------------------------------
    def before(self, _count):
        app, px = self.app, self.theme.px
        card = ttk.Frame(self.inner, style='Card.TFrame', padding=(px(30), px(28), px(30), px(28)))
        card.pack(fill='x')
        picture = ttk.Label(card, style='Surface.TLabel')
        self.theme.icon(picture, 'audit', 'accent', 40)
        picture.pack(anchor='w')
        ttk.Label(card, text=_('Not audited yet'), style='Surface.Title.TLabel').pack(anchor='w', pady=(px(12), px(4)))
        mine = [s for s in app.settings if s.role in ('all', app.profile.get())]
        text = n_('An audit compares this computer with %d setting. It changes nothing and is done in a minute or so.',
                  'An audit compares this computer with %d settings. It changes nothing and is done in a minute or so.', len(mine))
        command, word = app.audit, _('Audit this computer')
        if app.script and app.needs_admin_window(app.script):
            text += ' ' + _('Windows needs administrator rights to audit or change these settings.')
            command, word = app.restart_as_admin, _('Restart as administrator')
        ttk.Label(card, text=text, style='Surface.Muted.TLabel', justify='left', wraplength=px(560)).pack(anchor='w', pady=(0, px(16)))
        ttk.Button(card, text=word, command=command, style='Surface.Primary.TButton').pack(anchor='w')
        states = collections.Counter(s.state for s in mine)
        facts = [('ready', 'apply', n_('%d ready', '%d ready', states['ready']), _('The script can apply these for you.')),
                 ('review', 'look', n_('%d to review', '%d to review', states['review']), _('Read the commands before you apply these.')),
                 ('hand', 'hand', n_('%d by hand', '%d by hand', states['hand']), _('No script does these. The steps are under Fix.'))]
        self.heading(_('What is in it'))
        self.shelf = ttk.Frame(self.inner)
        self.shelf.pack(fill='x')
        for state, icon, title, text in facts:
            if states[state]:
                fact = self.card(self.shelf)
                line = ttk.Frame(fact, style='Surface.TFrame')
                line.pack(fill='x')
                picture = ttk.Label(line, style='Surface.TLabel')
                self.theme.icon(picture, icon, 'muted', 22)
                picture.pack(side='left', padx=(0, px(10)))
                a = ttk.Label(line, text=title, style='Surface.Heading.TLabel', justify='left')
                a.pack(side='left', fill='x', expand=True)
                b = ttk.Label(fact, text=text, style='Surface.Muted.TLabel', justify='left')
                b.pack(anchor='w', pady=(px(8), px(12)))
                ttk.Button(fact, text=_('Show'), style='Surface.TButton', command=lambda state=state: app.show_filter(state)).pack(side='bottom', anchor='w')
                self.cards.append((fact, a, b))
