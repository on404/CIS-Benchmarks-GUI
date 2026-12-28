"""The list of settings. The list Tk has cannot give one word its own color, so this one draws the lines itself. It draws only
the lines on the screen, so its length does not matter."""
import tkinter as tk
from tkinter import ttk

from .draw import has_focus
from .i18n import _

TINT = {'pass': 'good', 'done': 'good', 'fail': 'bad', 'failed': 'bad', 'manual': 'other', 'accepted': 'warm'}
INK = {'pass': 'pass', 'done': 'pass', 'fail': 'fail', 'failed': 'fail', 'manual': 'manual', 'accepted': 'accepted'}
AREA = {'pass': 'pass', 'fail': 'fail', 'manual': 'todo', 'accepted': 'accepted'}


class Line:
    """One line. A part such as 5.1 has parts=True and count {result: number}, a setting has a title, how and a result"""

    def __init__(self, key, number, ticked, state, parts=False, title='', how='', result='', word='', quiet=False, count=None, level=''):
        self.key, self.number, self.ticked, self.state, self.parts = key, number, ticked, state, parts
        self.title, self.how, self.result, self.word, self.quiet, self.count, self.level = title, how, result, word, quiet, count or {}, level


class Rows(ttk.Frame):
    def __init__(self, parent, theme, on_choose, on_tick, on_fold):
        super().__init__(parent, style='Surface.TFrame')
        px = theme.px
        self.theme, self.on_choose, self.on_tick, self.on_fold = theme, on_choose, on_tick, on_fold
        self.lines, self.places, self.chosen, self.over, self.levels, self.waiting = [], {}, '', None, False, None
        self.high = theme.body.metrics('linespace') + px(14)
        self.arranged = 0       # how often, so the self-test sees a layout that goes in circles
        self.head = tk.Canvas(self, height=self.high - px(4), highlightthickness=0, borderwidth=0)
        self.head.pack(side='top', fill='x')
        self.bar = ttk.Scrollbar(self, orient='vertical', command=self.scroll)
        self.box = tk.Canvas(self, highlightthickness=0, borderwidth=0, takefocus=True, yscrollincrement=1)
        # The bar keeps its place, and has the color behind it when everything fits
        self.bar.pack(side='right', fill='y')
        self.box.pack(side='left', fill='both', expand=True)
        self.box.configure(yscrollcommand=self.bar.set)
        self.box.bind('<Configure>', lambda e: self.arrange())
        self.box.bind('<Button-1>', self.click)
        self.box.bind('<Motion>', lambda e: self.hover(self.at(e.y)))
        self.box.bind('<Leave>', lambda e: self.hover(None))
        self.box.bind('<FocusIn>', lambda e: self.draw())
        self.box.bind('<FocusOut>', lambda e: self.draw())
        self.box.bind('<MouseWheel>', self.wheel)
        for button, way in (('<Button-4>', -1), ('<Button-5>', 1)):
            self.box.bind(button, lambda e, way=way: self.scroll('scroll', way * 3 * self.high, 'units'))
        for key, move in (('Up', -1), ('Down', 1)):
            self.box.bind('<%s>' % key, lambda e, move=move: self.step(move))
        self.box.bind('<Prior>', lambda e: self.step(1 - max(2, self.box.winfo_height() // self.high)))
        self.box.bind('<Next>', lambda e: self.step(max(2, self.box.winfo_height() // self.high) - 1))
        self.box.bind('<Home>', lambda e: self.step(-len(self.lines)))
        self.box.bind('<End>', lambda e: self.step(len(self.lines)))
        self.box.bind('<space>', lambda e: self.chosen and self.on_tick(self.chosen) or 'break')
        self.box.bind('<Left>', lambda e: self.on_fold(self.chosen, True) or 'break')
        self.box.bind('<Right>', lambda e: self.on_fold(self.chosen, False) or 'break')
        theme.listeners.append(self.arrange)

    # --- what is in it ---------------------------------------------------------------
    def show(self, lines, levels=False):
        """levels: also show the level of each setting"""
        self.lines, self.levels = lines, levels
        self.places = {line.key: i for i, line in enumerate(lines)}
        self.over = None
        self.arrange()

    def change(self, line):
        """Draw one line again"""
        i = self.places.get(line.key)
        if i is not None:
            self.lines[i] = line
            self.paint(i)

    def has(self, key):
        return key in self.places

    def choose(self, key, tell=True):
        old, self.chosen = self.places.get(self.chosen), key
        for i in {old, self.places.get(key)} - {None}:
            self.paint(i)
        if tell:
            self.on_choose(key)

    # --- moving ------------------------------------------------------------------------
    def at(self, y):
        i = int(self.box.canvasy(y)) // self.high
        return i if 0 <= i < len(self.lines) else None

    def scroll(self, *args):
        self.box.yview(*args)
        self.later()

    def wheel(self, event):
        steps = event.delta / 120.0 if abs(event.delta) >= 120 else event.delta / 3.0
        self.scroll('scroll', int(-steps * 3 * self.high), 'units')
        return 'break'

    def see(self, key, top=False):
        """Scroll until this line is on the screen, or at the top"""
        i = self.places.get(key)
        if i is None:
            return
        self.update_idletasks()
        whole, high = max(1, len(self.lines) * self.high), self.box.winfo_height()
        first = self.box.canvasy(0)
        if top or i * self.high < first:
            first = i * self.high
        elif (i + 1) * self.high > first + high:
            first = (i + 1) * self.high - high
        else:
            return
        self.box.yview_moveto(max(0.0, first) / whole)
        self.later()

    def step(self, move):
        if self.lines:
            now = self.places.get(self.chosen, 0 if move > 0 else len(self.lines) - 1)
            key = self.lines[min(len(self.lines) - 1, max(0, now + move))].key
            self.choose(key)
            self.see(key)
        return 'break'

    def click(self, event):
        self.box.focus_set()
        i = self.at(event.y)
        if i is None:
            return
        line = self.lines[i]
        if line.ticked is not None and event.x < self.theme.px(28):
            self.on_tick(line.key)
        elif line.parts:
            self.choose(line.key, False)
            self.on_fold(line.key, line.state == 'open')
        else:
            self.choose(line.key)

    def hover(self, i):
        if i != self.over:
            old, self.over = self.over, i
            for n in {old, i} - {None}:
                self.paint(n)

    # --- drawing -------------------------------------------------------------------------
    def arrange(self):
        """Work out the columns. The titles get what the others leave"""
        if not self.winfo_exists():
            return
        self.arranged += 1
        t, px = self.theme, self.theme.px
        self.box.configure(bg=t['surface'], scrollregion=(0, 0, 1, max(1, len(self.lines) * self.high)))
        self.head.configure(bg=t['surface'])
        width = self.box.winfo_width()
        icon = t.mark(True, 'ready', '').width()
        numbers = max([t.strong.measure(line.number) for line in self.lines] or [0])
        self.x_number = px(8) + icon + px(4)
        self.x_title = self.x_number + max(numbers, t.body.measure(_('Number'))) + px(18)
        words = max([t.small.measure(line.word) for line in self.lines if line.word] + [t.small.measure(_('Result'))])
        self.x_result = width - words - px(30)
        hows = max([t.body.measure(line.how) for line in self.lines if line.how] + [t.body.measure(_('Fix'))]) + px(20)
        self.x_how = self.x_result - hows
        if self.x_how - self.x_title < px(210):         # a small window: the height of the mark says the same
            self.x_how = None
        self.x_level = None
        if self.levels and self.x_how:
            levels = max([t.body.measure(line.level) for line in self.lines] + [0]) + px(20)
            if self.x_how - levels - self.x_title >= px(210):
                self.x_level = self.x_how - levels
        self.end = self.x_level or self.x_how or self.x_result
        self.head.delete('all')
        y = (self.high - px(4)) // 2
        for x, word in ((self.x_number, _('Number')), (self.x_title, _('Setting')), (self.x_level, _('Level')), (self.x_how, _('Fix')), (self.x_result + px(9), _('Result'))):
            if x:
                self.head.create_text(x, y, text=word, anchor='w', font=t.body, fill=t['muted'])
        self.head.create_line(0, self.high - px(5), 5000, self.high - px(5), fill=t['line'])
        self.draw()

    def later(self):
        if not self.waiting:
            self.waiting = self.after_idle(self.draw)

    def draw(self):
        self.waiting = None
        if not self.winfo_exists():
            return
        self.box.delete('all')
        first = max(0, int(self.box.canvasy(0)) // self.high)
        for i in range(first, min(len(self.lines), first + self.box.winfo_height() // self.high + 2)):
            self.paint(i)

    def cut(self, text, width, font):
        """Shorten a text that does not fit"""
        if font.measure(text) <= width:
            return text
        low, high = 0, len(text)
        while low < high:
            middle = (low + high + 1) // 2
            if font.measure(text[:middle].rstrip() + '\u2026') <= width:
                low = middle
            else:
                high = middle - 1
        return text[:low].rstrip() + '\u2026'

    def paint(self, i):
        t, px, box, line, high = self.theme, self.theme.px, self.box, self.lines[i], self.high
        top, tag, width = i * high, 'row%d' % i, self.box.winfo_width()
        if not self.box.canvasy(0) - high <= top <= self.box.canvasy(0) + self.box.winfo_height():
            return
        box.delete(tag)
        chosen = line.key == self.chosen
        back = 'select' if chosen else 'hover' if i == self.over else 'surface'
        y = top + high // 2
        if back != 'surface':
            box.create_rectangle(0, top, width, top + high, fill=t[back], width=0, tags=tag)
        if chosen and has_focus(self.box):
            box.create_rectangle(0, top, px(3), top + high, fill=t['accent'], width=0, tags=tag)
        box.create_image(px(8), y, image=t.mark(line.ticked, line.state, line.result), anchor='w', tags=tag)
        ink = t['muted' if line.quiet and not chosen else 'ink']
        box.create_text(self.x_number, y, text=line.number, anchor='w', font=t.strong if line.parts else t.body, fill=ink, tags=tag)
        if line.parts:
            self.paint_part(line, y, tag)
            return
        box.create_text(self.x_title, y, text=self.cut(line.title, self.end - self.x_title - px(12), t.body), anchor='w', font=t.body, fill=ink, tags=tag)
        if self.x_level:
            box.create_text(self.x_level, y, text=line.level, anchor='w', font=t.body, fill=t['muted'], tags=tag)
        if self.x_how:
            box.create_text(self.x_how, y, text=line.how, anchor='w', font=t.body, fill=t['muted'], tags=tag)
        if line.word and line.result:
            image = t.pill(t.small.measure(line.word) + px(18), TINT.get(line.result, 'other'), back)
            box.create_image(self.x_result, y, image=image, anchor='w', tags=tag)
            box.create_text(self.x_result + px(9), y, text=line.word, anchor='w', font=t.small, fill=t[INK.get(line.result, 'muted')], tags=tag)
        elif line.word:
            box.create_text(self.x_result + px(9), y, text=line.word, anchor='w', font=t.small, fill=t['muted'], tags=tag)

    def paint_part(self, line, y, tag):
        """The words, and a bar with the share of each result"""
        t, px = self.theme, self.theme.px
        self.box.create_text(self.x_title, y, text=line.title, anchor='w', font=t.strong, fill=t['ink'], tags=tag)
        x0, x1 = self.x_result + px(1), self.box.winfo_width() - px(12)
        whole, x, thick = float(sum(line.count.values())), x0, max(2, px(3))
        if not (line.count.get('pass') or line.count.get('fail')) or x1 - x0 < px(30):
            return
        for name in ('fail', 'pass', 'accepted', 'manual', ''):
            wide = (x1 - x0) * line.count.get(name, 0) / whole
            if wide:
                self.box.create_rectangle(round(x), y - thick, round(x + wide), y + thick, fill=t[AREA.get(name, 'none')], width=0, tags=tag)
                x += wide
