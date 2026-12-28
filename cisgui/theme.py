"""Colors, fonts and the few widgets Tk does not have: the setting strip, tick marks, segments and dialogs."""
import os
import platform
import subprocess
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

from . import draw
from .draw import has_focus, in_box, rgb
from .i18n import _, n_

LIGHT = dict(window='#f1f4f7', surface='#ffffff', sunken='#f4f6f9', ink='#17212b', muted='#566370', line='#d5dde5',
             accepted='#8a5d10', accent='#1d5a94', on_accent='#ffffff', accent_hover='#174a7b', select='#dbe8f4', hover='#e4eaf0',
             off='#9aa6b2', none='#c3ccd5', manual='#5d6d84', todo='#a5b3c4', review='#8a5a0c', bad='#fbe9e7', good='#e3f3ea', other='#e9edf3', warm='#f7efdd',
             side='#16304a', side_ink='#dbe5ee', side_muted='#9db3c7', side_select='#2a5177', side_field='#21405d',
             **{'pass': '#2c7a4b', 'fail': '#b3261e'})
DARK = dict(window='#141b23', surface='#1d2630', sunken='#18202a', ink='#e3e9ef', muted='#98a6b4', line='#33404d',
            accepted='#c99a45', accent='#8bb8e0', on_accent='#0e1a26', accent_hover='#a6caea', select='#2b3f54', hover='#26313d',
            off='#66737f', none='#445260', manual='#9fb0c6', todo='#64768c', review='#dba94e', bad='#43282a', good='#1e3a2c', other='#2c3947', warm='#3d3220',
            side='#0d131a', side_ink='#cfd9e3', side_muted='#8b9aa8', side_select='#223649', side_field='#1a242e',
            **{'pass': '#5dbb84', 'fail': '#f0857c'})
RESULT_COLOR = {'pass': 'pass', 'done': 'pass', 'fail': 'fail', 'failed': 'fail', 'manual': 'todo', 'accepted': 'accepted', '': 'none'}


def new_window():
    """The main window of the app. On Linux it starts without the fonts with colored emoji: with an older libXft, such as the one in
    our own Linux app, one emoji you type somewhere ends the whole program. Only for this program: what it starts has all fonts"""
    name, ours = 'FONTCONFIG_FILE', platform.system() == 'Linux' and os.path.exists('/etc/fonts/fonts.conf') and not os.environ.get('FONTCONFIG_FILE')
    if ours:
        os.environ[name] = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fonts.conf')
    try:
        root = tk.Tk(className='cis-benchmarks')
        root.tk.call('font', 'families')        # reads the rules for fonts, once
        return root
    finally:
        if ours:
            del os.environ[name]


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
        self._images, self._parts, self._icons = {}, {}, {}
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
        large = 'Segoe UI Variable Display' if 'Segoe UI Variable Display' in families and os.name == 'nt' else sans
        self.title = tkfont.Font(root, family=large, size=size + 8, weight='bold')
        self.heading = tkfont.Font(root, family=sans, size=size + 2, weight='bold')
        self.score = tkfont.Font(root, family=large, size=size + 16, weight='bold')
        self.small = tkfont.Font(root, family=sans, size=size - 1)
        self.mono = tkfont.Font(root, family=mono, size=size)
        self.style = ttk.Style(root)
        self.style.theme_use('clam')
        self.set(dark)

    def px(self, n):
        return int(round(n * self.scale))

    def __getitem__(self, name):
        return self.colors[name]

    def part(self, name, back, normal, *states, **options):
        """A rounded part of a widget, once for light and once for dark, because an element cannot be changed later.
        back: the color around it. normal and the others: (fill, line) names of colors, None for nothing. states: [(state, (fill, line))]"""
        full = ('Dark.' if self.dark else 'Light.') + name
        if full not in self._parts:
            radius, tile = options.get('radius', 5), options.get('tile', 160)

            def picture(look):
                fill, line = [self[c] if c else None for c in look]
                return draw.rounded(self.root, self.px(tile), self.px(tile), self.px(radius), self[back], fill, line, max(1.0, self.scale))
            pictures = [picture(normal)] + [picture(look) for _state, look in states]
            self._parts[full] = pictures
            self.style.element_create(full, 'image', pictures[0], *[state + (image,) for (state, _look), image in zip(states, pictures[1:])],
                                      border=self.px(radius) + 1, padding=0, sticky='nswe', width=1, height=1)
        return full

    def button_style(self, name, back, ink, normal, hover, pressed, off=None, focus='accent', padding=(12, 6), **options):
        """A rounded button. back: the color around it. The looks are (fill, line)"""
        s, c, px = self.style, self.colors, self.px
        part = self.part(name.lower().replace('.t', '.'), back, normal, (('disabled',), off or (None, None)), (('pressed',), pressed),
                         (('active', 'focus'), (hover[0], focus)), (('active',), hover), (('focus',), (normal[0], focus)))
        kind = 'Menubutton' if name.endswith('TMenubutton') else 'Button'
        label = [(kind + '.padding', {'sticky': 'nswe', 'children': ([('Menubutton.indicator', {'side': 'right', 'sticky': ''})] if kind == 'Menubutton' else []) +
                                      [(kind + '.label', {'sticky': options.get('anchor', '') + 'ns', 'side': 'left', 'expand': 1})]})]
        s.layout(name, [(part, {'sticky': 'nswe', 'children': label})])
        s.configure(name, background=c[back], foreground=c[ink], padding=tuple(px(n) for n in padding), anchor=options.get('anchor') or 'center', width=0,
                    borderwidth=0, relief='flat', arrowcolor=c[ink], arrowsize=px(4), arrowpadding=px(5), font=self.body, space=px(7))
        # The color behind stays the same in every state: the rounded part has the state
        s.map(name, background=[], foreground=[('disabled', c['off'])], lightcolor=[], darkcolor=[], bordercolor=[], relief=[], arrowcolor=[('disabled', c['off'])])

    def set(self, dark):
        self.dark = dark
        self.colors = c = DARK if dark else LIGHT
        self._images.clear()
        self._icons = {name: found for name, found in self._icons.items() if found[0].winfo_exists()}
        for widget, name, color, size in list(self._icons.values()):
            self.icon(widget, name, color, size)
        px, s = self.px, self.style
        self.root.configure(bg=c['window'])
        s.configure('.', background=c['window'], foreground=c['ink'], font=self.body, borderwidth=0, focuscolor=c['accent'],
                    bordercolor=c['line'], lightcolor=c['window'], darkcolor=c['window'], troughcolor=c['sunken'],
                    selectbackground=c['accent'], selectforeground=c['on_accent'], insertcolor=c['ink'])
        for name, back in (('', 'window'), ('Surface.', 'surface'), ('Side.', 'side')):
            side = back == 'side'
            s.configure(name + 'TFrame', background=c[back])
            s.configure(name + 'TLabel', background=c[back], foreground=c['side_ink' if side else 'ink'])
            s.configure(name + 'Muted.TLabel', background=c[back], foreground=c['side_muted' if side else 'muted'])
            s.configure(name + 'Title.TLabel', background=c[back], foreground=c['ink'], font=self.title)
            s.configure(name + 'Heading.TLabel', background=c[back], foreground=c['side_ink' if side else 'ink'], font=self.heading)
            s.configure(name + 'Score.TLabel', background=c[back], foreground=c['ink'], font=self.score)
            s.configure(name + 'Pass.TLabel', background=c[back], foreground=c['pass'])
            s.configure(name + 'Review.TLabel', background=c[back], foreground=c['review'])
            s.configure(name + 'Fail.TLabel', background=c[back], foreground=c['fail'])
        s.configure('Field.TLabel', background=c['side_field'], foreground=c['side_muted'])
        s.layout('Card.TFrame', [(self.part('card', 'window', ('surface', 'line'), radius=8, tile=640), {'sticky': 'nswe'})])
        s.configure('Card.TFrame', background=c['window'])
        # The same tick box as in the table
        tick = ('Dark.' if dark else 'Light.') + 'tick'
        if tick not in self._parts:
            self._parts[tick] = [self.box(False), self.box(True), self.box(False, True), self.box(True, True)]
            s.element_create(tick, 'image', self._parts[tick][0], ('selected', self._parts[tick][1]), sticky='w')
            s.element_create(tick + '.round', 'image', self._parts[tick][2], ('selected', self._parts[tick][3]), sticky='w')
        for name, element in (('TCheckbutton', tick), ('TRadiobutton', tick + '.round')):
            s.layout(name, [('Checkbutton.focus', {'sticky': 'nswe', 'children': [
                (element, {'side': 'left', 'sticky': ''}), ('Checkbutton.padding', {'side': 'left', 'sticky': 'nswe', 'children': [
                    ('Checkbutton.label', {'sticky': 'nswe'})]})]})])
            s.configure(name, background=c['window'], foreground=c['ink'], padding=(px(7), px(4), px(4), px(4)))
            s.map(name, background=[], foreground=[('disabled', c['off'])])
        # Buttons: one filled (the next step), the rest outlined. A link has no outline until the mouse is on it
        plain, off = ('surface', 'line'), (None, 'line')
        self.button_style('TButton', 'window', 'ink', plain, ('hover', 'line'), ('select', 'line'), off)
        self.button_style('TMenubutton', 'window', 'ink', plain, ('hover', 'line'), ('select', 'line'), off)
        self.button_style('Surface.TButton', 'surface', 'ink', plain, ('hover', 'line'), ('select', 'line'), off, padding=(10, 5))
        self.button_style('Primary.TButton', 'window', 'on_accent', ('accent', 'accent'), ('accent_hover', 'accent_hover'), ('accent_hover', 'accent_hover'),
                          off, focus='ink')
        self.button_style('Link.TButton', 'window', 'accent', (None, None), ('hover', None), ('select', None), padding=(6, 3))
        self.button_style('Surface.Link.TButton', 'surface', 'ink', (None, None), ('hover', None), ('select', None), padding=(8, 4), anchor='w')
        self.button_style('Surface.Primary.TButton', 'surface', 'on_accent', ('accent', 'accent'), ('accent_hover', 'accent_hover'), ('accent_hover', 'accent_hover'),
                          off, focus='ink')
        self.button_style('Fail.Link.TButton', 'surface', 'fail', (None, None), ('bad', None), ('bad', None), padding=(6, 2))
        self.button_style('Side.TButton', 'side', 'side_ink', (None, None), ('side_field', None), ('side_select', None), focus='side_muted',
                          padding=(9, 6), anchor='w')
        # Chips: a few words on a color
        for name, fill, ink in (('Good', 'good', 'pass'), ('Bad', 'bad', 'fail'), ('Warm', 'warm', 'accepted'), ('Other', 'other', 'muted')):
            name += '.Chip.TLabel'
            s.layout(name, [(self.part(name.lower(), 'surface', (fill, None), radius=8), {'sticky': 'nswe', 'children': [
                ('Label.padding', {'sticky': 'nswe', 'children': [('Label.label', {'sticky': 'nswe'})]})]})])
            s.configure(name, background=c['surface'], foreground=c[ink], font=self.small, padding=(px(9), px(2), px(9), px(3)))
        # Segments: a row of choices. The chosen one stands out from the color behind it
        for name, back, chosen in (('Segment.TRadiobutton', 'window', ('surface', 'line')), ('Surface.Segment.TRadiobutton', 'surface', ('select', None))):
            part = self.part(name.lower(), back, (None, None), (('selected', 'focus'), (chosen[0], 'accent')), (('selected',), chosen), (('focus',), (None, 'accent')),
                             (('active',), ('hover', None)))
            s.layout(name, [(part, {'sticky': 'nswe', 'children': [('Radiobutton.padding', {'sticky': 'nswe', 'children': [('Radiobutton.label', {'sticky': 'nswe'})]})]})])
            s.configure(name, background=c[back], foreground=c['muted'], borderwidth=0, padding=(px(10), px(5)), space=px(7))
            s.map(name, background=[], foreground=[('selected', c['ink']), ('active', c['ink'])])
        for name, back, normal, ink in (('TEntry', 'window', ('surface', 'line'), 'ink'), ('Side.TEntry', 'side', ('side_field', None), 'side_ink')):
            part = self.part(name.lower(), back, normal, (('focus',), (normal[0], 'accent' if back == 'window' else 'side_muted')))
            s.layout(name, [(part, {'sticky': 'nswe', 'children': [('Entry.padding', {'sticky': 'nswe', 'children': [('Entry.textarea', {'sticky': 'nswe'})]})]})])
            s.configure(name, background=c[back], fieldbackground=c[normal[0]], foreground=c[ink], insertcolor=c[ink], borderwidth=0, padding=(px(9), px(6)))
            s.map(name, background=[], fieldbackground=[], foreground=[('disabled', c['off'])])
        for name in ('Vertical', 'Horizontal'):
            part = name + '.TScrollbar'
            s.layout(part, [(name + '.Scrollbar.trough', {'sticky': 'nswe', 'children': [
                (name + '.Scrollbar.thumb', {'expand': '1', 'sticky': 'nswe'})]})])
            s.configure(part, background=c['none'], troughcolor=c['surface'], bordercolor=c['surface'], lightcolor=c['none'],
                        darkcolor=c['none'], gripcount=0, width=px(9), arrowsize=px(9))
            s.map(part, background=[('active', c['muted']), ('disabled', c['surface'])],
                  lightcolor=[('disabled', c['surface'])], darkcolor=[('disabled', c['surface'])])
            s.configure('Window.' + part, troughcolor=c['window'], bordercolor=c['window'])
            s.map('Window.' + part, background=[('disabled', c['window']), ('active', c['muted'])], lightcolor=[('disabled', c['window'])], darkcolor=[('disabled', c['window'])])
            s.configure('Side.' + part, troughcolor=c['side'], bordercolor=c['side'], background=c['side_select'], lightcolor=c['side_select'], darkcolor=c['side_select'])
            s.map('Side.' + part, background=[('active', c['side_muted'])], lightcolor=[], darkcolor=[])
        s.configure('TPanedwindow', background=c['window'])
        s.configure('Sash', sashthickness=px(10), gripcount=0, background=c['window'], bordercolor=c['window'])
        row = self.body.metrics('linespace') + px(10)
        s.configure('Treeview', background=c['surface'], fieldbackground=c['surface'], foreground=c['ink'], bordercolor=c['line'],
                    lightcolor=c['surface'], darkcolor=c['surface'], borderwidth=0, rowheight=row, font=self.body)
        s.map('Treeview', background=[('selected', c['select'])], foreground=[('selected', c['ink'])])
        s.layout('Treeview', [('Treeview.treearea', {'sticky': 'nswe'})])
        s.configure('Treeview.Heading', background=c['surface'], foreground=c['muted'], bordercolor=c['line'], lightcolor=c['surface'],
                    darkcolor=c['surface'], relief='flat', padding=(px(6), px(5)), font=self.body)
        s.map('Treeview.Heading', background=[('active', c['hover'])])
        s.configure('Side.Treeview', background=c['side'], fieldbackground=c['side'], foreground=c['side_ink'], indent=px(12))
        s.configure('Side.Treeview.Item', indicatorsize=px(8), indicatormargins=(px(4), 0, px(6), 0), foreground=c['side_muted'])
        s.map('Side.Treeview', background=[('selected', c['side_select'])], foreground=[('selected', '#ffffff')])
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
            for part, name in ((35, 'window'), (36, 'ink')):        # Windows 11 only: the bar and its text in the colors of the window
                red, green, blue = rgb(self[name])
                value = ctypes.c_int(red | green << 8 | blue << 16)
                ctypes.windll.dwmapi.DwmSetWindowAttribute(handle, part, ctypes.byref(value), ctypes.sizeof(value))
        except (AttributeError, OSError):
            pass

    def mark(self, ticked, state, result):
        """The picture in front of a setting: a tick box, then the same mark as in the map (tall: ready, short: review,
        dot: by hand) in the color of its result. ticked is None for a setting that cannot be ticked, 0.5 for a chapter with
        some of its settings ticked. state 'open' or 'closed': the arrow of a chapter."""
        key = (ticked, state, result)
        if key not in self._images:
            self._images[key] = self._paint(ticked, state, self['muted' if state in ('open', 'closed') else RESULT_COLOR.get(result, 'none')])
        return self._images[key]

    def picture(self, name, color, size=16):
        key = ('icon', name, color, size)
        if key not in self._images:
            self._images[key] = draw.icon(self.root, name, self.px(size), self[color])
        return self._images[key]

    def icon(self, widget, name, color='muted', size=16):
        """Give a button or label an icon. It gets the new color by itself when the app goes from light to dark"""
        self._icons[str(widget)] = (widget, name, color, size)
        widget.configure(image=(self.picture(name, color, size), 'disabled', self.picture(name, 'off', size)), compound='left')

    def pill(self, width, fill, back):
        """The color behind a result"""
        key = ('pill', width, fill, back)
        if key not in self._images:
            high = self.small.metrics('linespace') + self.px(5)
            self._images[key] = draw.rounded(self.root, width, high, high // 2 - 1, self[back], self[fill], None, 1)
        return self._images[key]

    def box(self, ticked, is_round=False):
        return self._paint(ticked, is_round=is_round)

    def _paint(self, ticked, state=None, color='#000000', is_round=False):
        size, gap, bar = self.px(15), self.px(9), max(3, self.px(4))
        width, height = (size + gap + bar + self.px(7) if state else size), size + self.px(2)
        back, line = rgb(self['surface']), rgb(self['muted'])
        fill, tick, color = rgb(self['accent']), rgb(self['on_accent']), rgb(color)
        tall = {'ready': 1.0, 'review': 0.55, 'hand': bar / float(size)}.get(state, 0)
        arrow = {'open': [(-0.05, 0.38), (0.28, 0.66), (0.61, 0.38)], 'closed': [(0.12, 0.2), (0.42, 0.5), (0.12, 0.8)]}.get(state)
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
                            if ticked == 0.5 and in_box(dot_x, dot_y, size * 0.25, size * 0.43, size * 0.75, size * 0.57, 0):
                                c = tick
                            if ticked and ticked != 0.5 and (((dot_x / size - 0.5) ** 2 + (dot_y / size - 0.5) ** 2) ** 0.5 < 0.2 if is_round else
                                           near_line(dot_x / size, dot_y / size, points) < 0.075):
                                c = tick
                        elif arrow and near_line((dot_x - left) / size, dot_y / size, arrow) < 0.06:
                            inside += 1
                            c = color
                        elif tall and left <= dot_x < left + bar and size * (1 - tall) / 2 <= dot_y < size * (1 + tall) / 2:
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


def chapter(number):
    """(chapter, part) of a setting: 5.1.12 is in chapter 5, part 5.1"""
    parts = number.split('.')
    return parts[0], '.'.join(parts[:2]) if len(parts) > 2 else parts[0]


class Strip(tk.Canvas):
    """The map: every setting of the script as one mark, in order, with a space between the chapters. Height says how it
    runs, color says its result. Under each chapter: its number and how many settings fail."""

    def __init__(self, parent, theme, on_hover, on_click, on_chapter):
        super().__init__(parent, height=theme.px(58), highlightthickness=0, borderwidth=0, cursor='hand2')
        self.theme = theme
        self.settings, self.results, self.chosen, self.items = [], {}, None, []
        self.spans, self.chapters = [], []          # [(x0, x1)] of the marks, [(x0, x1, chapter)] of the labels
        self.on_hover, self.on_click, self.on_chapter = on_hover, on_click, on_chapter
        self.bind('<Configure>', lambda e: self.draw())
        self.bind('<Motion>', lambda e: on_hover(self._at(e.x) if e.y < theme.px(38) else None))
        self.bind('<Leave>', lambda e: on_hover(None))
        self.bind('<Button-1>', self._click)
        self.configure(takefocus=True)
        for key, step in (('Left', -1), ('Right', 1)):
            self.bind('<%s>' % key, lambda e, step=step: self.step(step))
        for key, step in (('Up', -1), ('Down', 1)):
            self.bind('<%s>' % key, lambda e, step=step: self.step_chapter(step))
        for name in ('<FocusIn>', '<FocusOut>'):
            self.bind(name, lambda e: self.choose(self.chosen))
        theme.listeners.append(self.draw)

    def show(self, settings, results):
        self.settings, self.results = settings, results
        self.draw()

    def step(self, move):
        """The arrow keys: the setting before or after this one"""
        if self.settings:
            now = next((i for i, s in enumerate(self.settings) if s.number == self.chosen), 0)
            self.on_click(self.settings[min(len(self.settings) - 1, max(0, now + move))])
        return 'break'

    def step_chapter(self, move):
        names = []
        for s in self.settings:
            if chapter(s.number)[0] not in names:
                names.append(chapter(s.number)[0])
        if names:
            now = names.index(chapter(self.chosen)[0]) if self.chosen else 0
            name = names[min(len(names) - 1, max(0, now + move))]
            self.on_click(next(s for s in self.settings if chapter(s.number)[0] == name))
        return 'break'

    def _click(self, event):
        self.focus_set()
        if event.y < self.theme.px(38):
            found = self._at(event.x)
            if found:
                self.on_click(found)
        else:
            for x0, x1, name in self.chapters:
                if x0 <= event.x < x1:
                    self.on_chapter(name)

    def _at(self, x):
        """The setting whose mark is nearest"""
        if not self.spans or x > self.spans[-1][1] + self.theme.px(6):
            return None
        return self.settings[min(range(len(self.spans)), key=lambda i: max(self.spans[i][0] - x, x - self.spans[i][1], 0))]

    def _lay(self):
        """Where each mark goes. The spaces get smaller when there are many settings"""
        px, width, n = self.theme.px, self.winfo_width(), len(self.settings)
        keys = [chapter(s.number) for s in self.settings]
        big = sum(1 for a, b in zip(keys, keys[1:]) if a[0] != b[0])
        small = sum(1 for a, b in zip(keys, keys[1:]) if a[0] == b[0] and a[1] != b[1])
        for wide, narrow in ((14, 4), (8, 2), (3, 0), (0, 0)):
            pitch = (width - big * px(wide) - small * px(narrow)) / float(max(1, n))
            if pitch >= 2:
                break
        pitch = min(pitch, px(13))
        self.spans, x = [], 0.0
        for i, key in enumerate(keys):
            if i and key[0] != keys[i - 1][0]:
                x += px(wide)
            elif i and key[1] != keys[i - 1][1]:
                x += px(narrow)
            x0, x1 = int(x), int(x + pitch)
            self.spans.append((x0, max(x0 + 1, x1 - (max(1, px(1)) if pitch >= 3 else 0))))
            x += pitch

    def draw(self):
        t = self.theme
        self.delete('all')
        self.configure(bg=t['surface'])
        self.items, self.chapters = [], []
        self._lay()
        full = t.px(32)
        for (x0, x1), s in zip(self.spans, self.settings):
            tall = {'ready': full, 'review': int(full * 0.55), 'hand': max(3, t.px(4))}[s.state]
            color = t[RESULT_COLOR.get(result_of(self.results, s.number), 'none')]
            self.items.append(self.create_rectangle(x0, full - tall, x1, full, fill=color, width=0))
        self.pointer = self.create_rectangle(0, 0, 0, 0, fill=t['ink'], width=0)
        self.label()
        self.choose(self.chosen)

    def label(self):
        """The chapters. A label that has no room is left out"""
        t = self.theme
        self.delete('label')
        self.chapters = []
        groups = []
        for (x0, _x1), s in zip(self.spans, self.settings):
            name = chapter(s.number)[0]
            if not groups or groups[-1][0] != name:
                groups.append([name, x0, 0, 0])
            groups[-1][2] += result_of(self.results, s.number) == 'fail'
            groups[-1][3] += 1
        plain = len(groups) < 2 or len(groups) > 40         # nothing to name
        self.configure(height=t.px(40 if plain else 58))
        if plain:
            return
        tested = any(result_of(self.results, s.number) in ('pass', 'fail') for s in self.settings)
        free = 0
        for i, (name, x0, fails, count) in enumerate(groups):
            end = groups[i + 1][1] - t.px(6) if i + 1 < len(groups) else self.winfo_width()
            wide = t.strong.measure(name)
            if x0 < free:
                continue
            free = x0 + wide + t.px(5)
            text = n_('%d fail', '%d fail', fails) if fails else '' if tested else str(count)
            fits = free + t.small.measure(text) <= end
            self.create_text(x0, t.px(41), text=name, anchor='nw', font=t.strong, fill=t['fail' if fails and not fits else 'ink'], tags='label')
            if text and fits:
                self.create_text(free, t.px(41) + (t.strong.metrics('ascent') - t.small.metrics('ascent')), text=text, anchor='nw', font=t.small,
                                 fill=t['fail' if fails else 'muted'], tags='label')
                free += t.small.measure(text) + t.px(5)
            self.chapters.append((x0, max(free, end), name))

    def refresh(self, number):
        for i, s in enumerate(self.settings):
            if s.number == number and i < len(self.items):
                self.itemconfigure(self.items[i], fill=self.theme[RESULT_COLOR.get(result_of(self.results, number), 'none')])

    def choose(self, number):
        self.chosen = number
        here = has_focus(self)          # then the mark is larger, so you see where the arrow keys start
        self.itemconfigure(self.pointer, fill=self.theme['accent' if here else 'ink'])
        for i, s in enumerate(self.settings):
            if s.number == number and i < len(self.spans):
                x0, x1 = self.spans[i]
                side = self.theme.px(5 if here else 1)
                self.coords(self.pointer, x0 - side, self.theme.px(35), x1 + side, self.theme.px(39 if here else 38))
                return
        self.coords(self.pointer, -9, -9, -9, -9)


class Progress(tk.Canvas):
    """A thin bar. configure(value=...) of 1000"""

    def __init__(self, parent, theme):
        super().__init__(parent, height=theme.px(6), highlightthickness=0, borderwidth=0)
        self.theme, self.value = theme, 0
        self.bind('<Configure>', lambda e: self.draw())
        theme.listeners.append(self.draw)

    def show(self, value):
        self.value = min(1000, max(0, value))
        self.draw()

    def draw(self):
        if self.winfo_exists():
            self.delete('all')
            self.configure(bg=self.theme['line'])
            self.create_rectangle(0, 0, self.winfo_width() * self.value / 1000.0, self.theme.px(6), fill=self.theme['accent'], width=0)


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
        self.hint = ttk.Label(self, text=hint, style='Field.TLabel' if 'Side' in str(kw.get('style', '')) else 'Surface.Muted.TLabel', cursor='xterm')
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
                        style={'TFrame': 'Window.', 'Side.TFrame': 'Side.'}.get(frame_style, '') + 'Vertical.TScrollbar')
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
        text.tag_configure('result', font=theme.strong)
        text.tag_configure('heading', font=theme.strong, spacing1=theme.px(12), spacing3=theme.px(3))
        text.tag_configure('code', font=theme.mono, background=theme['sunken'], lmargin1=theme.px(8), lmargin2=theme.px(20),
                           lmargincolor=theme['sunken'], wrap='char')
        text.tag_configure('muted', foreground=theme['muted'])
        # The result of a setting, on a band in its color
        for name, back in (('pass', 'good'), ('fail', 'bad'), ('manual', 'other'), ('accepted', 'other')):
            text.tag_configure('band-' + name, background=theme[back], lmargin1=theme.px(8), lmargin2=theme.px(8), lmargincolor=theme[back], rmargin=theme.px(6),
                               rmargincolor=theme[back], spacing1=theme.px(3), spacing3=theme.px(3))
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
