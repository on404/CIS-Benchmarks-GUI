"""Colors, fonts and the few widgets Tk does not have: the setting strip, tick marks, segments and dialogs."""
import os
import platform
import subprocess
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

from .i18n import _

LIGHT = dict(window='#e9edf1', surface='#ffffff', sunken='#f5f7f9', ink='#17212b', muted='#566370', line='#d0d8df',
             accepted='#a9771f', accent='#1f4e79', on_accent='#ffffff', accent_hover='#183d60', select='#d9e5f1', hover='#dfe5eb',
             off='#a3aeb9', none='#b7c1cb', manual='#64748c', review='#8a5a0c', **{'pass': '#2c7a4b', 'fail': '#b3261e'})
DARK = dict(window='#12181f', surface='#1b232c', sunken='#161d25', ink='#e3e9ef', muted='#98a6b4', line='#2e3a46',
            accepted='#c99a45', accent='#8bb8e0', on_accent='#0e1a26', accent_hover='#a6caea', select='#2a3c4f', hover='#222c37',
            off='#566370', none='#4a5866', manual='#8c9fba', review='#dba94e', **{'pass': '#5dbb84', 'fail': '#f0857c'})
RESULT_COLOR = {'pass': 'pass', 'done': 'pass', 'fail': 'fail', 'failed': 'fail', 'manual': 'manual', 'accepted': 'accepted', '': 'none'}


def system_is_dark():
    try:
        if os.name == 'nt':
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r'Software\Microsoft\Windows\CurrentVersion\Themes\Personalize') as k:
                return winreg.QueryValueEx(k, 'AppsUseLightTheme')[0] == 0
        command = ['defaults', 'read', '-g', 'AppleInterfaceStyle'] if platform.system() == 'Darwin' else \
            ['gsettings', 'get', 'org.gnome.desktop.interface', 'color-scheme']
        r = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, universal_newlines=True, timeout=3)
        return 'dark' in r.stdout.lower()
    except (OSError, subprocess.SubprocessError):
        return False


class Theme:
    def __init__(self, root, dark):
        self.root = root
        self.mac = platform.system() == 'Darwin'
        self.scale = 1.0 if self.mac else max(1.0, root.winfo_fpixels('1i') / 96.0)
        self.listeners = []         # called after a change between light and dark
        self._images, self._ticks = {}, {}
        families = set(tkfont.families(root))
        if self.mac or os.name == 'nt':
            sans = 'Segoe UI' if os.name == 'nt' and 'Segoe UI' in families else tkfont.nametofont('TkDefaultFont').actual('family')
        else:
            sans = next((f for f in ('Inter', 'Cantarell', 'Ubuntu', 'Noto Sans', 'Open Sans', 'Liberation Sans', 'DejaVu Sans')
                         if f in families), 'sans-serif')
        mono = next((f for f in ('Cascadia Mono', 'Consolas', 'Menlo', 'Ubuntu Mono', 'Noto Sans Mono', 'DejaVu Sans Mono',
                                 'Liberation Mono') if f in families), 'Courier')
        size = 13 if self.mac else 10
        self.body = tkfont.Font(root, family=sans, size=size)
        self.strong = tkfont.Font(root, family=sans, size=size, weight='bold')
        self.title = tkfont.Font(root, family=sans, size=size + 7, weight='bold')
        self.heading = tkfont.Font(root, family=sans, size=size + 2, weight='bold')
        self.mono = tkfont.Font(root, family=mono, size=size)
        self.style = ttk.Style(root)
        self.style.theme_use('clam')
        self.set(dark)

    def px(self, n):
        return int(round(n * self.scale))

    def __getitem__(self, name):
        return self.colors[name]

    def set(self, dark):
        self.dark = dark
        self.colors = c = DARK if dark else LIGHT
        self._images.clear()
        px, s = self.px, self.style
        self.root.configure(bg=c['window'])
        s.configure('.', background=c['window'], foreground=c['ink'], font=self.body, borderwidth=0, focuscolor=c['accent'],
                    bordercolor=c['line'], lightcolor=c['window'], darkcolor=c['window'], troughcolor=c['sunken'],
                    selectbackground=c['accent'], selectforeground=c['on_accent'], insertcolor=c['ink'])
        for name, back in (('', 'window'), ('Surface.', 'surface')):
            s.configure(name + 'TFrame', background=c[back])
            s.configure(name + 'TLabel', background=c[back], foreground=c['ink'])
            s.configure(name + 'Muted.TLabel', background=c[back], foreground=c['muted'])
            s.configure(name + 'Title.TLabel', background=c[back], foreground=c['ink'], font=self.title)
            s.configure(name + 'Heading.TLabel', background=c[back], foreground=c['ink'], font=self.heading)
            s.configure(name + 'Review.TLabel', background=c[back], foreground=c['review'])
            s.configure(name + 'Fail.TLabel', background=c[back], foreground=c['fail'])
        # The same tick box as in the table. An element cannot be changed later, so light and dark have one each
        tick = 'Dark.tick' if dark else 'Light.tick'
        if tick not in self._ticks:
            self._ticks[tick] = [self.box(False), self.box(True), self.box(False, True), self.box(True, True)]
            s.element_create(tick, 'image', self._ticks[tick][0], ('selected', self._ticks[tick][1]), sticky='w')
            s.element_create(tick + '.round', 'image', self._ticks[tick][2], ('selected', self._ticks[tick][3]), sticky='w')
        for name, element in (('TCheckbutton', tick), ('TRadiobutton', tick + '.round')):
            s.layout(name, [('Checkbutton.focus', {'sticky': 'nswe', 'children': [
                (element, {'side': 'left', 'sticky': ''}), ('Checkbutton.padding', {'side': 'left', 'sticky': 'nswe', 'children': [
                    ('Checkbutton.label', {'sticky': 'nswe'})]})]})])
            s.configure(name, background=c['window'], foreground=c['ink'], padding=(px(7), px(4), px(4), px(4)))
            s.map(name, background=[], foreground=[('disabled', c['off'])])
        # Buttons: one filled (the next step), the rest outlined
        s.configure('TButton', background=c['surface'], foreground=c['ink'], bordercolor=c['line'], lightcolor=c['surface'],
                    darkcolor=c['surface'], borderwidth=1, relief='flat', padding=(px(12), px(6)), anchor='center', width=0)
        s.map('TButton', background=[('disabled', c['window']), ('pressed', c['select']), ('active', c['hover'])],
              foreground=[('disabled', c['off'])], bordercolor=[('focus', c['accent'])],
              lightcolor=[('disabled', c['window']), ('pressed', c['select']), ('active', c['hover'])],
              darkcolor=[('disabled', c['window']), ('pressed', c['select']), ('active', c['hover'])])
        s.configure('Surface.TButton', background=c['window'], lightcolor=c['window'], darkcolor=c['window'])
        s.map('Surface.TButton', background=[('pressed', c['select']), ('active', c['hover'])], lightcolor=[('pressed', c['select']), ('active', c['hover'])],
              darkcolor=[('pressed', c['select']), ('active', c['hover'])])
        s.configure('Primary.TButton', background=c['accent'], foreground=c['on_accent'], bordercolor=c['accent'],
                    lightcolor=c['accent'], darkcolor=c['accent'])
        filled = [('disabled', c['window']), ('pressed', c['accent_hover']), ('active', c['accent_hover'])]
        s.map('Primary.TButton', background=filled, lightcolor=filled, darkcolor=filled, foreground=[('disabled', c['off'])],
              bordercolor=[('disabled', c['line']), ('focus', c['ink'])])
        s.configure('Link.TButton', background=c['window'], foreground=c['accent'], bordercolor=c['window'], lightcolor=c['window'],
                    darkcolor=c['window'], padding=(px(6), px(3)))
        s.map('Link.TButton', foreground=[('disabled', c['off'])], bordercolor=[('focus', c['accent'])])
        s.configure('Fail.Link.TButton', foreground=c['fail'])
        s.configure('Link.TMenubutton', background=c['window'], foreground=c['accent'], bordercolor=c['window'], lightcolor=c['window'],
                    darkcolor=c['window'], padding=(px(6), px(3)), width=0, arrowcolor=c['accent'], arrowsize=px(4), arrowpadding=px(3))
        s.configure('TMenubutton', background=c['surface'], foreground=c['ink'], bordercolor=c['line'], lightcolor=c['surface'],
                    darkcolor=c['surface'], borderwidth=1, relief='flat', padding=(px(10), px(6)), arrowcolor=c['muted'],
                    arrowsize=px(5), arrowpadding=px(4), width=0)
        s.map('TMenubutton', background=[('disabled', c['window']), ('active', c['hover'])], foreground=[('disabled', c['off'])],
              bordercolor=[('focus', c['accent'])])
        s.map('Link.TMenubutton', foreground=[('disabled', c['off'])], background=[('active', c['hover'])], bordercolor=[('focus', c['accent'])])
        # Segments: a row of choices. The chosen one stands out from the color behind it
        for name, back, front in (('Segment.TRadiobutton', 'window', 'surface'), ('Surface.Segment.TRadiobutton', 'surface', 'select')):
            s.layout(name, [('Button.border', {'sticky': 'nswe', 'children': [
                ('Radiobutton.padding', {'sticky': 'nswe', 'children': [('Radiobutton.label', {'sticky': 'nswe'})]})]})])
            s.configure(name, background=c[back], foreground=c['muted'], bordercolor=c[back], lightcolor=c[back], darkcolor=c[back],
                        borderwidth=1, relief='flat', padding=(px(10), px(5)))
            chosen = [('selected', c[front]), ('active', c['hover'])]
            s.map(name, background=chosen, lightcolor=chosen, darkcolor=chosen, foreground=[('selected', c['ink']), ('active', c['ink'])],
                  bordercolor=[('focus', c['accent']), ('selected', c['line'] if back == 'window' else c[front])])
        s.configure('TEntry', fieldbackground=c['surface'], foreground=c['ink'], bordercolor=c['line'], lightcolor=c['surface'],
                    darkcolor=c['surface'], borderwidth=1, padding=(px(8), px(6)))
        s.map('TEntry', bordercolor=[('focus', c['accent'])], lightcolor=[('focus', c['surface'])])
        for name in ('Vertical', 'Horizontal'):
            part = name + '.TScrollbar'
            s.layout(part, [(name + '.Scrollbar.trough', {'sticky': 'nswe', 'children': [
                (name + '.Scrollbar.thumb', {'expand': '1', 'sticky': 'nswe'})]})])
            s.configure(part, background=c['none'], troughcolor=c['surface'], bordercolor=c['surface'], lightcolor=c['none'],
                        darkcolor=c['none'], gripcount=0, width=px(11), arrowsize=px(11))
            s.map(part, background=[('active', c['muted']), ('disabled', c['surface'])],
                  lightcolor=[('disabled', c['surface'])], darkcolor=[('disabled', c['surface'])])
            s.configure('Window.' + part, troughcolor=c['window'], bordercolor=c['window'])
        s.configure('TProgressbar', background=c['accent'], troughcolor=c['line'], bordercolor=c['line'], lightcolor=c['accent'],
                    darkcolor=c['accent'], thickness=px(6))
        s.configure('TPanedwindow', background=c['window'])
        s.configure('Sash', sashthickness=px(8), gripcount=0, background=c['window'], bordercolor=c['window'])
        row = self.body.metrics('linespace') + px(9)
        s.configure('Treeview', background=c['surface'], fieldbackground=c['surface'], foreground=c['ink'], bordercolor=c['line'],
                    lightcolor=c['surface'], darkcolor=c['surface'], borderwidth=0, rowheight=row, font=self.body)
        s.map('Treeview', background=[('selected', c['select'])], foreground=[('selected', c['ink'])])
        s.layout('Treeview', [('Treeview.treearea', {'sticky': 'nswe'})])
        s.configure('Treeview.Heading', background=c['surface'], foreground=c['muted'], bordercolor=c['line'], lightcolor=c['surface'],
                    darkcolor=c['surface'], relief='flat', padding=(px(6), px(5)), font=self.body)
        s.map('Treeview.Heading', background=[('active', c['hover'])])
        s.configure('Side.Treeview', background=c['window'], fieldbackground=c['window'], indent=px(14))
        s.configure('Side.Treeview.Item', indicatorsize=px(9), indicatormargins=(px(4), 0, px(5), 0))
        s.map('Side.Treeview', background=[('selected', c['select'])], foreground=[('selected', c['ink'])])
        # The table of settings is flat, so it has no room for the open and close arrows
        s.layout('Settings.Treeview.Item', [('Treeitem.padding', {'sticky': 'nswe', 'children': [
            ('Treeitem.image', {'side': 'left', 'sticky': ''}), ('Treeitem.text', {'side': 'left', 'sticky': ''})]})])
        s.configure('Settings.Treeview', indent=0)
        s.configure('Compare.Treeview', indent=px(14))
        s.configure('Compare.Treeview.Item', indicatorsize=px(9), indicatormargins=(px(4), 0, px(5), 0))
        for call in self.listeners:
            call()
        self._title_bar()

    def _title_bar(self):
        """Windows draws a white title bar unless it is told the window is dark"""
        if os.name != 'nt':
            return
        import ctypes
        try:
            self.root.update_idletasks()
            handle = ctypes.windll.user32.GetParent(self.root.winfo_id())
            value = ctypes.c_int(1 if self.dark else 0)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(handle, 20, ctypes.byref(value), ctypes.sizeof(value))
        except (AttributeError, OSError):
            pass

    def mark(self, ticked, state, result):
        """The picture in front of a setting: a tick box, then the same mark as in the strip (tall: ready, short: review,
        dot: by hand) in the color of its result. ticked is None for a setting that cannot be ticked."""
        key = (ticked, state, result)
        if key not in self._images:
            self._images[key] = self._paint(ticked, state, self[RESULT_COLOR.get(result, 'none')])
        return self._images[key]

    def box(self, ticked, is_round=False):
        return self._paint(ticked, is_round=is_round)

    def _paint(self, ticked, state=None, color='#000000', is_round=False):
        size, gap, bar = self.px(15), self.px(9), max(3, self.px(4))
        width, height = (size + gap + bar + self.px(7) if state else size), size + self.px(2)
        back, line = rgb(self['surface']), rgb(self['muted'])
        fill, tick, color = rgb(self['accent']), rgb(self['on_accent']), rgb(color)
        tall = {'ready': 1.0, 'review': 0.55, 'hand': bar / float(size), None: 0}[state]
        top, left = (height - size) // 2, size + gap
        radius, edge = size * (0.5 if is_round else 0.2), max(1.0, self.scale)
        points = [(0.24, 0.52), (0.43, 0.70), (0.77, 0.31)]
        rows, clear = [], []
        for y in range(height):
            row = []
            for x in range(width):
                mix = [0.0, 0.0, 0.0]
                inside = 0
                for sy in (0.25, 0.75):
                    for sx in (0.25, 0.75):
                        dot_x, dot_y = x + sx, y + sy - top
                        c = back
                        if ticked is not None and in_box(dot_x, dot_y, 0, 0, size, size, radius):
                            inside += 1
                            inner = in_box(dot_x, dot_y, edge, edge, size - edge, size - edge, max(0, radius - edge))
                            c = fill if ticked else (back if inner else line)
                            if ticked and (((dot_x / size - 0.5) ** 2 + (dot_y / size - 0.5) ** 2) ** 0.5 < 0.2 if is_round else
                                           near_line(dot_x / size, dot_y / size, points) < 0.075):
                                c = tick
                        elif state and left <= dot_x < left + bar and size * (1 - tall) / 2 <= dot_y < size * (1 + tall) / 2:
                            inside += 1
                            c = color
                        for i in range(3):
                            mix[i] += c[i] / 4.0
                if not inside:
                    clear.append((x, y))
                row.append('#%02x%02x%02x' % tuple(int(v + 0.5) for v in mix))
            rows.append('{' + ' '.join(row) + '}')
        image = tk.PhotoImage(master=self.root, width=width, height=height)
        image.put(' '.join(rows))
        for x, y in clear:          # so the color of a chosen row shows through
            self.root.tk.call(image, 'transparency', 'set', x, y, 1)
        return image


def icon_rows(size):
    """The icon: five marks of the strip on blue. Rows of (red, green, blue, visible)"""
    marks = [('#5dbb84', 1.0), ('#5dbb84', 0.55), ('#f0857c', 1.0), ('#d0d8df', 0.55), ('#5dbb84', 1.0)]
    back, rows = rgb('#1f4e79'), []
    for y in range(size):
        row = []
        for x in range(size):
            u, v = (x + 0.5) / size, (y + 0.5) / size
            color = back
            for i, (mark, tall) in enumerate(marks):
                if 0.17 + i * 0.14 <= u < 0.27 + i * 0.14 and 0.76 - 0.52 * tall <= v < 0.76:
                    color = rgb(mark)
            row.append(color + (in_box(u, v, 0.02, 0.02, 0.98, 0.98, 0.18),))
        rows.append(row)
    return rows


def icon_image(root, size):
    image = tk.PhotoImage(master=root, width=size, height=size)
    rows = icon_rows(size)
    image.put(' '.join('{' + ' '.join('#%02x%02x%02x' % p[:3] for p in row) + '}' for row in rows))
    for y, row in enumerate(rows):
        for x, p in enumerate(row):
            if not p[3]:
                root.tk.call(image, 'transparency', 'set', x, y, 1)
    return image


def rgb(color):
    return tuple(int(color[i:i + 2], 16) for i in (1, 3, 5))


def in_box(x, y, x0, y0, x1, y1, r):
    if not (x0 <= x <= x1 and y0 <= y <= y1):
        return False
    dx, dy = max(x0 + r - x, 0, x - (x1 - r)), max(y0 + r - y, 0, y - (y1 - r))
    return dx * dx + dy * dy <= r * r


def near_line(x, y, points):
    best = 9.0
    for (x0, y0), (x1, y1) in zip(points, points[1:]):
        dx, dy = x1 - x0, y1 - y0
        t = min(1.0, max(0.0, ((x - x0) * dx + (y - y0) * dy) / (dx * dx + dy * dy)))
        best = min(best, ((x - x0 - t * dx) ** 2 + (y - y0 - t * dy) ** 2) ** 0.5)
    return best


def result_of(results, number):
    found = results.get(number)
    return found[0] if found else ''


class Strip(tk.Canvas):
    """Every setting of the script as one mark, in order. Height says how it runs, color says its result."""

    def __init__(self, parent, theme, on_hover, on_click):
        super().__init__(parent, height=theme.px(38), highlightthickness=0, borderwidth=0, cursor='hand2')
        self.theme = theme
        self.settings, self.results, self.chosen, self.items = [], {}, None, []
        self.on_hover, self.on_click = on_hover, on_click
        self.bind('<Configure>', lambda e: self.draw())
        self.bind('<Motion>', lambda e: on_hover(self._at(e.x)))
        self.bind('<Leave>', lambda e: on_hover(None))
        self.bind('<Button-1>', lambda e: self._at(e.x) and on_click(self._at(e.x)))
        theme.listeners.append(self.draw)

    def show(self, settings, results):
        self.settings, self.results = settings, results
        self.draw()

    def _at(self, x):
        n = len(self.settings)
        return self.settings[min(n - 1, max(0, int(x * n / max(1, self.winfo_width()))))] if n else None

    def _span(self, i):
        n, width = len(self.settings), self.winfo_width()
        x0, x1 = int(i * width / n), int((i + 1) * width / n)
        return x0, max(x0 + 1, x1 - (max(1, self.theme.px(1)) if width / n >= 3 else 0))

    def draw(self):
        t = self.theme
        self.delete('all')
        self.configure(bg=t['window'])
        self.items = []
        full = t.px(30)
        for i, s in enumerate(self.settings):
            x0, x1 = self._span(i)
            tall = {'ready': full, 'review': int(full * 0.55), 'hand': max(3, t.px(4))}[s.state]
            color = t[RESULT_COLOR.get(result_of(self.results, s.number), 'none')]
            self.items.append(self.create_rectangle(x0, full - tall, x1, full, fill=color, width=0))
        self.pointer = self.create_rectangle(0, 0, 0, 0, fill=t['ink'], width=0)
        self.choose(self.chosen)

    def refresh(self, number):
        for i, s in enumerate(self.settings):
            if s.number == number and i < len(self.items):
                self.itemconfigure(self.items[i], fill=self.theme[RESULT_COLOR.get(result_of(self.results, number), 'none')])

    def choose(self, number):
        self.chosen = number
        for i, s in enumerate(self.settings):
            if s.number == number:
                x0, x1 = self._span(i)
                self.coords(self.pointer, x0 - self.theme.px(1), self.theme.px(33), x1 + self.theme.px(1), self.theme.px(36))
                return
        self.coords(self.pointer, -9, -9, -9, -9)


class Flow(ttk.Frame):
    """Widgets in a row, that go on in a second row when the window is narrow"""

    def __init__(self, parent, gap, **kw):
        super().__init__(parent, height=1, **kw)
        self.gap, self.shown = gap, []
        self.bind('<Configure>', lambda e: self.arrange())

    def show(self, widgets):
        for w in self.shown:
            w.place_forget()
        self.shown = widgets
        self.update_idletasks()
        self.arrange()

    def arrange(self):
        x = y = tall = 0
        width = self.winfo_width()
        for w in self.shown:
            wide, high = w.winfo_reqwidth(), w.winfo_reqheight()
            if x and x + wide > width > 1:
                x, y, tall = 0, y + tall + self.gap, 0
            w.place(x=x, y=y)
            x, tall = x + wide + self.gap, max(tall, high)
        self.configure(height=max(1, y + tall))


class Segments(Flow):
    """A row of choices, one chosen"""

    def __init__(self, parent, on_choose, **kw):
        super().__init__(parent, 2, **kw)
        self.button_style = 'Surface.Segment.TRadiobutton' if 'Surface' in str(kw.get('style', '')) else 'Segment.TRadiobutton'
        self.value = tk.StringVar()
        self.on_choose = on_choose
        self.buttons = {}

    def fill(self, choices, chosen=None):
        """choices: [(value, text)]"""
        self.shown = []
        for b in self.buttons.values():
            b.destroy()
        self.buttons = {}
        for value, text in choices:
            b = ttk.Radiobutton(self, text=text, value=value, variable=self.value, style=self.button_style,
                                command=lambda: self.on_choose(self.value.get()))
            self.buttons[value] = b
        self.show(list(self.buttons.values()))
        self.value.set(chosen if chosen is not None else (choices[0][0] if choices else ''))


class Hint(ttk.Entry):
    """An entry that says what it is for while it is empty"""

    def __init__(self, parent, theme, hint, on_change, **kw):
        super().__init__(parent, font=theme.body, **kw)
        self.hint = ttk.Label(self, text=hint, style='Surface.Muted.TLabel', cursor='xterm')
        self.on_change = on_change
        self.hint.bind('<Button-1>', lambda e: self.focus_set())
        self.bind('<KeyRelease>', self._changed)
        self.bind('<<Paste>>', lambda e: self.after_idle(self._changed))
        self.bind('<<Cut>>', lambda e: self.after_idle(self._changed))
        self.bind('<Escape>', lambda e: self.clear())
        self.pad = theme.px(9)
        self.last = ''
        self.hint.place(x=self.pad, rely=0.5, anchor='w')

    def _changed(self, event=None):
        text = self.get()
        if text:
            self.hint.place_forget()
        else:
            self.hint.place(x=self.pad, rely=0.5, anchor='w')
        if text != self.last:
            self.last = text
            self.on_change()

    def clear(self):
        self.delete(0, 'end')
        self._changed()


def scrolled(parent, theme, widget_class, frame_style='Surface.TFrame', **kw):
    """(frame, widget): a widget with a scroll bar"""
    frame = ttk.Frame(parent, style=frame_style)
    widget = widget_class(frame, **kw)
    bar = ttk.Scrollbar(frame, orient='vertical', command=widget.yview, 
                        style='Window.Vertical.TScrollbar' if frame_style == 'TFrame' else 'Vertical.TScrollbar')
    bar.pack(side='right', fill='y')
    widget.pack(side='left', fill='both', expand=True)

    def moved(first, last):
        bar.set(first, last)
        if widget_class is ttk.Treeview:        # a list that fits needs no scroll bar
            fits = float(first) <= 0 and float(last) >= 1
            if fits and bar.winfo_manager():
                bar.pack_forget()
            elif not fits and not bar.winfo_manager():
                bar.pack(side='right', fill='y', before=widget)
    widget.configure(yscrollcommand=moved)
    return frame, widget


def menu_colors(menu, theme):
    menu.configure(bg=theme['surface'], fg=theme['ink'], activebackground=theme['select'], activeforeground=theme['ink'],
                   disabledforeground=theme['muted'], selectcolor=theme['ink'], font=theme.body, relief='flat', borderwidth=1)


def pick_from(parent, theme, choices, value, on_choose=None, style='TMenubutton'):
    """A button with a list to choose from. choices: [(value, text)]. value: a StringVar"""
    button = ttk.Menubutton(parent, style=style)
    menu = tk.Menu(button, tearoff=False)
    menu_colors(menu, theme)
    names = dict(choices)

    def show(*_args):
        if button.winfo_exists():
            button.configure(text=names.get(value.get(), ''))
    for key, text in choices:
        menu.add_radiobutton(label=text, value=key, variable=value, command=on_choose)
    value.trace_add('write', show)
    button['menu'] = menu
    show()
    return button


def text_box(parent, theme, editable=False, **kw):
    """A text that can be read, selected and copied. It can be changed only when editable"""
    options = dict(wrap='word', borderwidth=0, tabs=(theme.px(104),), highlightthickness=0, padx=theme.px(14), pady=theme.px(10), font=theme.body,
                   cursor='arrow', undo=False, takefocus=True, width=20, height=4)
    options.update(kw)
    frame, text = scrolled(parent, theme, tk.Text, **options)

    def keys(event):
        if event.keysym in ('Tab', 'ISO_Left_Tab'):
            back = event.keysym == 'ISO_Left_Tab' or event.state & 0x1
            (text.tk_focusPrev() if back else text.tk_focusNext()).focus_set()
            return 'break'
        copy = event.state & (0x8 if theme.mac else 0x4) and event.keysym.lower() in ('c', 'a')
        move = event.keysym in ('Up', 'Down', 'Prior', 'Next', 'Home', 'End', 'Left', 'Right', 'Escape', 'F5')
        return None if copy or move else 'break'
    if not editable:
        for name in ('<<Paste>>', '<<PasteSelection>>', '<<Cut>>', '<<Clear>>'):
            text.bind(name, lambda e: 'break')
        text.bind('<Key>', keys)

    def recolor():
        if not text.winfo_exists():
            return
        text.configure(bg=theme['surface'], fg=theme['ink'], insertbackground=theme['ink'] if editable else theme['surface'], selectbackground=theme['select'],
                       selectforeground=theme['ink'], inactiveselectbackground=theme['select'])
        text.tag_configure('heading', font=theme.strong, spacing1=theme.px(12), spacing3=theme.px(3))
        text.tag_configure('code', font=theme.mono, background=theme['sunken'], lmargin1=theme.px(8), lmargin2=theme.px(20),
                           lmargincolor=theme['sunken'], wrap='char')
        text.tag_configure('muted', foreground=theme['muted'])
        for name in ('pass', 'fail', 'review', 'manual', 'accepted'):
            text.tag_configure(name, foreground=theme[name])
    recolor()
    theme.listeners.append(recolor)
    return frame, text


class Dialog(tk.Toplevel):
    """A window that has to be answered first. show() gives self.answer."""
    title_text = ''

    def __init__(self, parent, theme):
        super().__init__(parent)
        self.withdraw()
        self.theme, self.answer = theme, None
        self.title(_(self.title_text))
        self.configure(bg=theme['window'])
        self.transient(parent)
        px = theme.px
        # The buttons and self.low are placed first, so on a small screen the list in the middle shrinks, not they
        self.bar = ttk.Frame(self, padding=(px(20), px(18), px(20), px(20)))
        self.bar.pack(side='bottom', fill='x')
        self.low = ttk.Frame(self, padding=(px(20), 0))
        self.low.pack(side='bottom', fill='x')
        self.body = ttk.Frame(self, padding=(px(20), px(20), px(20), 0))
        self.body.pack(fill='both', expand=True)
        self.bind('<Escape>', lambda e: self.close(None))
        self.protocol('WM_DELETE_WINDOW', lambda: self.close(None))

    def buttons(self, *pairs):
        """(text, command, style), the main one last"""
        made = []
        for text, command, style in reversed(pairs):
            b = ttk.Button(self.bar, text=text, command=command, style=style)
            b.pack(side='right', padx=(self.theme.px(8), 0))
            made.insert(0, b)
        return made

    def close(self, answer):
        self.answer = answer
        self.grab_release()
        self.destroy()

    def show(self):
        self.update_idletasks()
        parent = self.master.winfo_toplevel()
        w = min(self.winfo_reqwidth(), self.winfo_screenwidth())
        h = min(self.winfo_reqheight(), self.winfo_screenheight() - self.theme.px(90))
        x = parent.winfo_rootx() + (parent.winfo_width() - w) // 2
        y = parent.winfo_rooty() + max(self.theme.px(30), (parent.winfo_height() - h) // 3)
        self.geometry('%dx%d+%d+%d' % (w, h, max(0, x), max(0, min(y, self.winfo_screenheight() - h - self.theme.px(60)))))
        self.deiconify()
        self.wait_visibility()
        self.grab_set()
        self.focus_set()
        self.wait_window()
        return self.answer
