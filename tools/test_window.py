#!/usr/bin/env python3
"""Press the buttons of the window as a person does: audit, fix, tests, accept, fill in a value, undo, compare, delete backups.

    python3 tools/test_window.py --run

Only for a test computer with Ubuntu: it applies three harmless settings (kernel modules nobody uses) and undoes them. Needs a
screen, and root or sudo without a password. Without --run it does nothing.
"""
import argparse
import glob
import os
import shutil
import sys
import tempfile
import time
import traceback
from tkinter import messagebox

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from cisgui import actions, app, catalog, dialogs, i18n, reports, source, system, theme, windows      # noqa: E402

said = []           # what the message boxes said
for kind in ('showinfo', 'showwarning', 'showerror', 'askokcancel'):
    setattr(messagebox, kind, lambda *a, kind=kind, **k: said.append((kind,) + a) or True)


def same(have, want, what):
    if have != want:
        sys.exit('%s: got %r, expected %r\nMessages: %s' % (what, have, want, said))


class Person:
    """Uses the window"""

    def __init__(self, repo, results):
        i18n.use('en')
        self.root = theme.new_window()
        self.root.report_callback_exception = self.broken
        self.app = app.App(self.root, argparse.Namespace(repo=repo, results=results, self_test=True, dark=False, light=True))
        self.ran = []
        go = self.app.go

        def watched(plans, *a, **k):
            self.ran.append(plans[0].action)
            return go(plans, *a, **k)
        self.app.go = watched
        self.wait()

    def broken(self, *error):
        traceback.print_exception(*error)
        os._exit(1)

    def until(self, done, limit=240):
        began = time.time()
        while not done():
            self.root.update()
            time.sleep(0.01)
            if time.time() - began > limit:
                sys.exit('This took too long. Messages: %s' % said)

    def wait(self):
        """Until nothing runs"""
        self.until(lambda: self.app.benchmark and not self.app.run and not self.app.waiting and not self.app.looking)

    def answer(self, kind, reply):
        """Reply to the next dialog of this kind, once it is on the screen"""
        def everything(widget):
            for child in widget.winfo_children():
                yield child
                for deeper in everything(child):
                    yield deeper

        def look():
            found = next((w for w in everything(self.root) if isinstance(w, kind) and w.winfo_ismapped()), None)
            if found:
                reply(found)
            else:
                self.root.after(50, look)
        self.root.after(50, look)

    def result(self, number):
        return self.app.view.get(number, reports.NONE).result


def confirm(dialog):
    """The Apply window: tick that you read it, then press the button"""
    dialog.sure.set(True)
    dialog.check()
    dialog.accept()


def test(repo, results):
    person = Person(repo, results)
    window = person.app
    script = window.script
    one, two, three = [next(s.number for s in script.settings if s.state == 'ready' and name + ' kernel' in s.title) for name in ('cramfs', 'freevxfs', 'jffs2')]
    print('Using %s on %s' % (script.name, window.computer.name))

    window.audit()
    person.wait()
    same([person.result(n) for n in (one, two, three)], ['fail'] * 3, 'the audit')
    before = window.tally()[0]
    tests = len(window.tests(script))
    window.run_tests()
    person.wait()
    same((person.ran, window.tally()[0]['manual'] < before['manual'], tests > 0), (['audit', 'tests'], True, True), 'the tests of the benchmark')

    # Accept a setting: it no longer fails, and Fix leaves it alone
    window.select(next(s for s in script.settings if s.number == one))

    def why(dialog):
        dialog.reason.insert('1.0', 'Old disks are still read here')
        dialog.accept()
    person.answer(windows.AcceptDialog, why)
    window.accept()
    same((person.result(one), one in window.fixable(script), two in window.fixable(script)), ('accepted', False, True), 'accept')

    # Fix what fails, but only one setting of it
    everything = actions.Actions.fixable
    window.fixable = lambda s: [n for n in everything(window, s) if n == two]
    del person.ran[:]
    person.answer(dialogs.ApplyDialog, confirm)
    window.fix()
    person.wait()
    del window.fixable
    same((person.result(two), person.result(three), person.ran[:2]), ('pass', 'fail', ['apply', 'audit']), 'fix')
    better, worse = window.changed()
    same((better, worse), (1, 0), 'better and worse')

    # The same with a tick, and with a value to fill in. No script leaves a value open in a harmless setting, so make one
    place = os.path.join(tempfile.mkdtemp(), os.path.basename(script.path))
    with open(script.path, encoding='utf-8') as f, open(place, 'w', encoding='utf-8') as g:
        g.write(f.read().replace('"blacklist jffs2"', '"blacklist <module>"'))
    opened = catalog.Script(place)
    same(next(s.fillable for s in opened.settings if s.number == three), True, 'a value to fill in')
    window.states[place] = window.states[script.path]
    window.benchmark.scripts = [opened] + window.benchmark.scripts[1:]
    window.show_benchmark(window.benchmark)
    window.untick_all()
    window.tick([three], True)

    def fill(dialog):
        value = dialog.values[list(dialog.values)[0]]
        value.set('a; rm')
        same(dialog.go.instate(['disabled']), True, 'a value with a command in it')
        value.set('jffs2')
        dialog.accept()
    person.answer(dialogs.FillDialog, fill)
    person.answer(dialogs.ApplyDialog, confirm)
    window.apply()
    person.wait()
    same(glob.glob(os.path.join(results, '*', '.prepared-*')), [], 'the copy with the value is gone')
    window.benchmark.scripts = [script] + window.benchmark.scripts[1:]
    window.show_benchmark(window.benchmark)
    window.untick_all()
    window.audit()
    person.wait()
    same(person.result(three), 'pass', 'fill in and run')

    # Undo both, then delete the backups
    for _again in range(2):
        def undo(dialog, row=_again):
            dialog.tree.selection_set(dialog.tree.get_children()[row])
            dialog.finish('undo')
        person.answer(dialogs.UndoDialog, undo)
        window.undo()
        person.wait()
    same([person.result(n) for n in (one, two, three)], ['accepted', 'fail', 'fail'], 'undo')
    for _again in range(2):
        person.answer(dialogs.UndoDialog, lambda dialog: dialog.finish('delete'))
        window.undo()
        person.wait()
    same(reports.backups(window.folder()), [], 'delete the backups')

    # Compare the first audit with the last one
    def compare(dialog):
        dialog.old.set(max(dialog.moments))
        dialog.fill()
        dialog.close(None)
    person.answer(windows.CompareDialog, compare)
    window.compare()

    # Check one by hand, with commands of the benchmark that a person read first
    window.select(next(s for s in script.settings if person.result(s.number) == 'manual'))

    def look(dialog):
        dialog.commands.delete('1.0', 'end')
        dialog.commands.insert('1.0', 'echo seen')
        dialog.start()
        person.until(lambda: dialog.run is None)
        same('seen' in dialog.output.get('1.0', 'end'), True, 'the output of the steps')
        dialog.note.set('Looked at it')
        dialog.finish('pass')
    person.answer(windows.ByHandDialog, look)
    window.by_hand()
    same(person.result(window.setting.number), 'pass', 'a verdict by hand')

    # Updates, without asking GitHub
    del said[:]
    source.newer_app, source.newest = lambda: '99.0.0', lambda: ('f' * 40, '2030-01-01')
    source.same_benchmarks = lambda old, new: True
    window.open_releases = lambda: said.append('page')
    window.look_for_app()
    person.wait()
    same((said[-1], '99.0.0' in window.update_button.cget('text'), bool(window.update_button.winfo_manager())), ('page', True, True), 'a newer app')
    window.look_for_newer()
    person.wait()
    same(said[-1][0], 'showinfo', 'benchmarks that did not change')
    same([x for x in said if x[0] in ('showerror', 'showwarning')], [], 'messages about errors')
    window.close()
    print('Test passed.')


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--repo', default='')
    ap.add_argument('--run', action='store_true')
    a = ap.parse_args()
    if not a.run:
        ap.print_help()
        return
    if system.this_computer().name[:6] != 'Ubuntu' or not (system.is_admin() or system.sudo_ready()):
        sys.exit('This test is for Ubuntu, as root or with sudo without a password')
    place = tempfile.mkdtemp()          # stays when the test fails: a backup in it belongs to root
    test(a.repo, os.path.join(place, 'CIS-results'))
    shutil.rmtree(place)


if __name__ == '__main__':
    main()
