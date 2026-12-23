"""The questions the app asks before it changes something."""
import os
import queue
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from . import catalog, reports, store, system
from .i18n import N_, _, n_
from .theme import Dialog, text_box


class ApplyDialog(Dialog):
    """Shows every setting that will run. answer: {'backup': bool, 'paths': [...]}"""
    title_text = N_('Apply settings')

    def __init__(self, parent, theme, script, settings, computer, filled=None, accepted=0):
        super().__init__(parent, theme)
        px, shell, filled = theme.px, script.kind == catalog.SHELL, filled or {}
        n = len(settings)
        ttk.Label(self.body, text=n_('Apply %d setting to this computer?', 'Apply %d settings to this computer?', n), style='Title.TLabel').pack(anchor='w')
        where = '%s, %s' % (computer.name, _(script.level))
        if script.prefix == 'l2':
            where += '. ' + _('This script holds only Level 2, so apply Level 1 as well.')
        ttk.Label(self.body, style='Muted.TLabel', text=where).pack(anchor='w', pady=(px(2), px(12)))
        frame, box = text_box(self.body, theme, width=86, height=min(16, max(6, n * 2 + sum(filled[x].count('\n') + 1 for x in filled))))
        frame.pack(fill='both', expand=True)
        box.tag_configure('under', lmargin2=px(104) + px(1))
        for s in settings:
            box.insert('end', s.number + '\t', 'muted', s.title + '\n')
            if s.reason:
                box.insert('end', '\t' + _('Review: %s') % s.reason + '\n', ('review', 'under'))
            if s.number in filled:
                box.insert('end', filled[s.number] + '\n', 'code')
        review = sum(1 for s in settings if s.state == 'review')
        notes = []
        if review:
            notes.append(n_('%d setting is marked review. Read its commands first: they can stop software or lock you out.',
                            '%d settings are marked review. Read their commands first: they can stop software or lock you out.', review))
        if accepted:
            notes.append(n_('%d accepted setting is left out.', '%d accepted settings are left out.', accepted))
        for note in notes:
            ttk.Label(self.low, style='Review.TLabel', justify='left', wraplength=px(640), text=note).pack(anchor='w', pady=(px(10), 0))
        self.backup, self.sure, self.path = tk.BooleanVar(value=True), tk.BooleanVar(), tk.StringVar()
        options = ttk.Frame(self.low)
        options.pack(fill='x', pady=(px(12), 0))
        if script.kind == catalog.REGISTRY or shell and script.need_root:
            ttk.Checkbutton(options, variable=self.backup, text=_('Save the old values first, so it can be undone') if not shell
                            else _('Save a backup of /etc and /Library/Preferences first, so it can be undone') if computer.system == 'Darwin'
                            else _('Save a backup of /etc first, so it can be undone')).pack(anchor='w')
            if shell:
                line = ttk.Frame(options)
                line.pack(fill='x', padx=(px(22), 0), pady=(px(2), px(4)))
                ttk.Label(line, text=_('Also back up this folder (optional)'), style='Muted.TLabel').pack(side='left')
                ttk.Entry(line, textvariable=self.path, width=28, font=theme.body).pack(side='left', padx=px(8))
                ttk.Button(line, text=_('Choose'), command=self.choose).pack(side='left')
        else:
            ttk.Label(options, text=_('These settings cannot be undone from here. Save the current configuration first.'),
                      style='Review.TLabel').pack(anchor='w', pady=(0, px(4)))
        ttk.Checkbutton(options, variable=self.sure, command=self.check,
                        text=_('I can restore this computer if something breaks, for example from a snapshot')).pack(anchor='w')
        _cancel, self.go = self.buttons((_('Cancel'), lambda: self.close(None), 'TButton'),
                                        (n_('Apply %d setting', 'Apply %d settings', n), self.accept, 'Primary.TButton'))
        self.check()

    def choose(self):
        path = filedialog.askdirectory(parent=self, title=_('Folder to back up as well'))
        if path:
            self.path.set(path)

    def check(self):
        self.go.state(['!disabled' if self.sure.get() else 'disabled'])

    def accept(self):
        path = self.path.get().strip()
        if path and (' ' in path or not path.startswith('/') or path == '/'):
            messagebox.showerror(_('Folder to back up as well'), _('Give a full path without spaces, such as /opt/tomcat/conf.'), parent=self)
            return
        self.close({'backup': self.backup.get(), 'paths': [path] if path else []})


class PasswordDialog(Dialog):
    """Asks for the sudo password and tests it. answer: the password"""
    title_text = N_('Administrator rights')

    def __init__(self, parent, theme, what):
        super().__init__(parent, theme)
        px = theme.px
        ttk.Label(self.body, text=_('Your password'), style='Title.TLabel').pack(anchor='w')
        ttk.Label(self.body, text=what + ' ' + _('The password goes to sudo and is not saved.'),
                  style='Muted.TLabel', wraplength=px(420), justify='left').pack(anchor='w', pady=(px(4), px(12)))
        self.entry = ttk.Entry(self.body, show='\u2022', font=theme.body, width=44)
        self.entry.pack(fill='x')
        self.entry.bind('<Return>', lambda e: self.test())
        self.note = ttk.Label(self.body, text=' ', style='Fail.TLabel', wraplength=px(420), justify='left')
        self.note.pack(anchor='w', pady=(px(6), 0))
        _cancel, self.go = self.buttons((_('Cancel'), lambda: self.close(None), 'TButton'), (_('Continue'), self.test, 'Primary.TButton'))
        self.results = queue.Queue()
        self.after(50, self.entry.focus_set)

    def test(self):
        password = self.entry.get()
        if not password or self.go.instate(['disabled']):
            return
        self.go.state(['disabled'])
        self.note.configure(text=_('Checking the password'), style='Muted.TLabel')
        threading.Thread(target=lambda: self.results.put((system.sudo_password_ok(password), password)), daemon=True).start()
        self.after(80, self.wait)

    def wait(self):
        try:
            ok, password = self.results.get_nowait()
        except queue.Empty:
            self.after(80, self.wait)
            return
        if ok:
            self.close(password)
            return
        self.go.state(['!disabled'])
        self.entry.delete(0, 'end')
        self.note.configure(text=_('sudo did not accept that password, or this account may not use sudo.'), style='Fail.TLabel')


class UndoDialog(Dialog):
    """Lists the backups. answer: (path, script or None, 'undo', 'undo-list' or 'delete')"""
    title_text = N_('Backups')

    def __init__(self, parent, theme, results, benchmarks, script):
        super().__init__(parent, theme)
        px = theme.px
        self.windows, self.script = script.kind == catalog.REGISTRY, script
        ttk.Label(self.body, text=_('Undo a run'), style='Title.TLabel').pack(anchor='w')
        ttk.Label(self.body, style='Muted.TLabel', justify='left', wraplength=px(640), text=(
            _('Puts back the old registry values and security policies.') if self.windows else
            _('Puts back the files in the backup. Packages, services and kernel settings are not undone.'))).pack(anchor='w', pady=(px(4), px(12)))
        frame = ttk.Frame(self.body, style='Surface.TFrame')
        frame.pack(fill='both', expand=True)
        self.tree = ttk.Treeview(frame, columns=('script',), height=8, selectmode='browse', style='Settings.Treeview')
        self.tree.heading('#0', text=_('Date'), anchor='w')
        self.tree.heading('script', text=_('Script'), anchor='w')
        self.tree.column('#0', width=px(210), stretch=False)
        self.tree.column('script', width=px(470))
        self.tree.pack(fill='both', expand=True)
        self.found = {}
        for moment, path, b, s, name in reports.all_backups(results, benchmarks):
            if path.endswith('.json') == self.windows and (self.windows or os.path.isdir(path)):
                label = '%s, %s' % (b.label, _(s.level)) if b and s else name
                item = self.tree.insert('', 'end', text='  ' + reports.nice(moment), values=(label,))
                self.found[item] = (path, s)
        if not self.windows and self.found:
            ttk.Label(self.low, style='Review.TLabel', justify='left', wraplength=px(640), text=_(
                'Each backup holds a copy of /etc with the password hashes. Delete the ones you no longer need.')).pack(anchor='w', pady=(px(10), 0))
        first = next((i for i, (_p, s) in self.found.items() if s is script), None) or next(iter(self.found), None)
        if first:
            self.tree.selection_set(first)
            self.tree.focus(first)
        else:
            ttk.Label(frame, text=_('There are no backups in the results folder yet. Applying settings makes one.'),
                      style='Surface.Muted.TLabel').place(relx=0.5, rely=0.55, anchor='center')
        self.tree.bind('<<TreeviewSelect>>', lambda e: self.check())
        self.delete = ttk.Button(self.bar, text=_('Delete'), command=lambda: self.finish('delete'))
        self.delete.pack(side='left')
        ttk.Button(self.bar, text=_('Choose another backup'), command=self.choose).pack(side='left', padx=px(8))
        _cancel, self.look, self.go = self.buttons(
            (_('Cancel'), lambda: self.close(None), 'TButton'), (_('Show what it puts back'), lambda: self.finish('undo-list'), 'TButton'),
            (_('Undo this run'), lambda: self.finish('undo'), 'Primary.TButton'))
        self.check()

    def check(self):
        for b in (self.look, self.go, self.delete):
            b.state(['!disabled' if self.tree.selection() else 'disabled'])

    def choose(self):
        if self.windows:
            path = filedialog.askopenfilename(parent=self, title=_('Backup file'), filetypes=[(_('Backup made by a script'), '*-backup-*.json')])
        else:
            path = filedialog.askdirectory(parent=self, title=_('Backup folder'), mustexist=True)
        if path:
            path = os.path.normpath(path)
            item = self.tree.insert('', 0, text='  ' + _('Chosen by you'), values=(path,))
            self.found[item] = (path, None)
            self.tree.selection_set(item)

    def finish(self, action):
        path, script = self.found[self.tree.selection()[0]]
        self.close((path, script, action))


class FillDialog(Dialog):
    """A field for each value the commands leave open. answer: {'<user>': 'admin'}"""
    title_text = N_('Values to fill in')

    def __init__(self, parent, theme, settings, known):
        super().__init__(parent, theme)
        px = theme.px
        self.settings, self.values = settings, {}
        ttk.Label(self.body, text=_('Values to fill in'), style='Title.TLabel').pack(anchor='w')
        ttk.Label(self.body, style='Muted.TLabel', justify='left', wraplength=px(640), text=_(
            'The benchmark leaves these to you. The commands below show where each value goes.')).pack(anchor='w', pady=(px(4), px(12)))
        form = ttk.Frame(self.body)
        form.pack(fill='x', pady=(0, px(12)))
        for i, hole in enumerate(sorted({h for s in settings for h in s.holes})):
            var = tk.StringVar(value=known.get(hole, ''))
            var.trace_add('write', lambda *_args: self.check())
            self.values[hole] = var
            row, col = divmod(i, 2)
            ttk.Label(form, text=hole[1:-1].strip('\'"')[:44]).grid(row=row, column=col * 2, sticky='w', padx=(0, px(8)), pady=px(2))
            entry = ttk.Entry(form, textvariable=var, width=26, font=theme.body, show='\u2022' if store.SECRET.search(hole) else '')
            entry.grid(row=row, column=col * 2 + 1, sticky='we', padx=(0, px(20)), pady=px(2))
            form.columnconfigure(col * 2 + 1, weight=1)
            if i == 0:
                self.after(50, entry.focus_set)
        frame, self.box = text_box(self.body, theme, width=96, height=14)
        frame.pack(fill='both', expand=True)
        self.note = ttk.Label(self.low, text='', style='Review.TLabel', justify='left', wraplength=px(640))
        self.note.pack(anchor='w', pady=(px(8), 0))
        _cancel, self.go = self.buttons((_('Cancel'), lambda: self.close(None), 'TButton'), (_('Continue'), self.accept, 'Primary.TButton'))
        self.check()

    def filled(self, setting, hide=True):
        text = setting.code
        for hole, var in self.values.items():
            value = var.get().strip()
            if value:
                text = text.replace(hole, '\u2022' * 8 if hide and store.SECRET.search(hole) else value)
        return text

    def check(self):
        self.box.delete('1.0', 'end')
        for s in self.settings:
            self.box.insert('end', '%s  %s\n' % (s.number, s.title), 'heading', self.filled(s) + '\n', 'code')
        note, ready = '', True
        for hole, var in self.values.items():
            value = var.get().strip()
            if not value:
                ready = False
            else:
                why = store.wrong_value(hole, value, self.settings)
                if why:
                    ready = False
                    note = note or (_('%s cannot have a space here, because the command has it without quotes.') if why == 'space' else
                                    _('%s can have letters, numbers and . _ - / : @ , + = %% ~ but cannot start with a hyphen.')) % hole
        empty = sum(1 for v in self.values.values() if not v.get().strip())
        self.note.configure(text=note or (n_('%d value still to fill in.', '%d values still to fill in.', empty) if empty else ' '))
        self.go.state(['!disabled' if ready else 'disabled'])

    def accept(self):
        self.close({hole: var.get().strip() for hole, var in self.values.items()})


class CommandsDialog(Dialog):
    """The commands of some settings, with a field for each value to fill in. Copies or saves them."""
    title_text = N_('Commands')

    def __init__(self, parent, theme, script, settings, run_line=''):
        super().__init__(parent, theme)
        px = theme.px
        self.script, self.settings, self.values = script, settings, {}
        ttk.Label(self.body, text=n_('Commands of %d setting', 'Commands of %d settings', len(settings)), style='Title.TLabel').pack(anchor='w')
        note = {catalog.COMMANDS: _('Paste these into the device or database. Save its configuration first: there is no undo.'),
                catalog.REGISTRY: _('The values the script sets. To change them, use Apply.'),
                catalog.APP: _('Paste these into a PowerShell window that is connected to the application. There is no undo.'),
                catalog.SHELL: _('The commands the script runs, in this order.')}[script.kind]
        ttk.Label(self.body, text=note, style='Muted.TLabel').pack(anchor='w', pady=(px(4), px(12)))
        holes = sorted({h for s in settings for h in s.holes})
        if holes:
            ttk.Label(self.body, text=_('Values to fill in'), style='Heading.TLabel').pack(anchor='w', pady=(0, px(4)))
            form = ttk.Frame(self.body)
            form.pack(fill='x', pady=(0, px(12)))
            for i, hole in enumerate(holes[:12]):
                var = tk.StringVar()
                var.trace_add('write', lambda *_args: self.fill())
                self.values[hole] = var
                row, col = divmod(i, 2)
                ttk.Label(form, text=hole[1:-1].strip('\'"')[:40]).grid(row=row, column=col * 2, sticky='w', padx=(0, px(8)), pady=px(2))
                ttk.Entry(form, textvariable=var, width=26, font=theme.body).grid(row=row, column=col * 2 + 1, sticky='we', padx=(0, px(20)), pady=px(2))
                form.columnconfigure(col * 2 + 1, weight=1)
            if len(holes) > 12:
                ttk.Label(form, text=_('And %d more. Fill those in after you copy the commands.') % (len(holes) - 12),
                          style='Muted.TLabel').grid(row=7, column=0, columnspan=4, sticky='w')
        frame, self.box = text_box(self.body, theme, width=96, height=20, font=theme.mono, wrap='none')
        frame.pack(fill='both', expand=True)
        self.left = ttk.Label(self.low, text='', style='Review.TLabel')
        self.left.pack(anchor='w', pady=(px(8), 0))
        pairs = [(_('Close'), lambda: self.close(None), 'TButton'), (_('Save as a file'), self.save, 'TButton')]
        if run_line:
            pairs.append((_('Copy the line that runs the script'), lambda: self.copy(run_line), 'TButton'))
        pairs.append((_('Copy commands'), lambda: self.copy(self.text()), 'Primary.TButton'))
        self.buttons(*pairs)
        self.fill()

    def text(self):
        mark = self.mark() if self.script.kind == catalog.COMMANDS else '#'
        text = '\n\n'.join('%s %s %s\n%s' % (mark, s.number, s.title, s.code) for s in self.settings) + '\n'
        for hole, var in self.values.items():
            if var.get():
                text = text.replace(hole, var.get())
        return text

    def mark(self):
        """The comment mark of this device or database: the first word of the file"""
        with open(self.script.path, encoding='utf-8-sig') as f:
            return f.readline().split(' ')[0].strip()

    def fill(self):
        self.box.delete('1.0', 'end')
        self.box.insert('1.0', self.text())
        n = len({h for s in self.settings for h in s.holes if not (h in self.values and self.values[h].get())})
        self.left.configure(text=n_('%d value still to fill in.', '%d values still to fill in.', n) if n else ' ')

    def copy(self, text):
        top = self.master.winfo_toplevel()
        top.clipboard_clear()
        top.clipboard_append(text)
        self.left.configure(text=_('Copied.'))

    def save(self):
        ext = os.path.splitext(self.script.path)[1] if self.script.kind != catalog.REGISTRY else '.txt'
        path = filedialog.asksaveasfilename(parent=self, defaultextension=ext, initialfile=self.script.name + '-selected' + ext)
        if path:
            with open(path, 'w', encoding='utf-8', newline='\n') as f:
                f.write(self.text())
            self.left.configure(text=_('Saved in %s') % path)
