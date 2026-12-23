"""python3 cis_gui.py --self-test: go through every kind of screen, then close. Changes nothing on the computer:
it only audits, and only when this is a system one of the shell scripts is for."""
import os
import sys
import time

from . import catalog, dialogs, i18n, reports, system, windows


def start(app):
    began = time.time()

    def pick(kind, need=lambda b, s: True):
        return next((b, s) for b in app.benchmarks for s in b.scripts if s.kind == kind and need(b, s))

    def show(dialog):
        """Draw a dialog, then close it"""
        dialog.after(80, lambda: dialog.close(None))
        dialog.show()

    def screens(benchmark, script):
        app.show_benchmark(benchmark, script.path)
        yield 10
        assert app.rows() == [s.number for s in app.settings] and len(app.strip.items) == len(script.settings), script.path
        parts = [x for x in app.table.get_children() if x not in app.rows()]
        if parts:           # fold a part, tick it, and go to a chapter of the map
            name = parts[-1].split(' ')[1]
            app.fold(True, name)
            assert not app.table.item(parts[-1], 'open')
            app.tick_part(name)
            assert app.ticked == {s.number for s in app.parts[name]}, name
            app.untick_all()
            app.show_chapter(app.settings[-1].number.split('.')[0])
            assert app.table.item(parts[-1], 'open') or app.closed
        app.tabs.value.set('commands')
        app.show_setting()
        app.copy_text()
        app.find.insert(0, 'a')
        app.find._changed()
        app.find.clear()
        yield 1
        for tab in list(app.tabs.buttons):
            app.tabs.value.set(tab)
            app.show_setting()
            assert app.text.get('1.0', 'end').strip(), (script.path, tab)
            yield 1
        some = script.settings[:3]
        app.tick([s.number for s in some], True)
        app.fill_more()
        yield 1
        show(dialogs.CommandsDialog(app.root, app.theme, script, some, 'run'))
        show(windows.AcceptDialog(app.root, app.theme, some))
        if script.kind != catalog.COMMANDS:
            show(dialogs.ApplyDialog(app.root, app.theme, script, some, app.computer, {some[0].number: 'echo'}, 2))
        if script.kind in (catalog.SHELL, catalog.REGISTRY):
            show(dialogs.UndoDialog(app.root, app.theme, app.results_folder, app.benchmarks, script))
            show(windows.CompareDialog(app.root, app.theme, script, app.folder(), app.decisions, app.words, app.select))
        held = [s for s in script.settings if s.holes][:4]
        if held:
            show(dialogs.FillDialog(app.root, app.theme, held, {}))
        app.levels.value.set('*')
        app.pick_level('*')
        yield 10

    def steps():
        while not app.benchmark:
            yield 50
        assert len(app.benchmarks) > 500, 'only %d benchmarks' % len(app.benchmarks)
        yield 300
        for name, part, least in (('side bar', app.side, 150), ('map', app.strip, 250), ('list', app.table, 200), ('details', app.text, 150)):
            assert part.winfo_ismapped() and part.winfo_width() >= app.theme.px(least), 'the %s is %d wide' % (name, part.winfo_width())
        app.show_welcome()
        yield 50
        app.use_repo(app.repo)
        app.benchmark = None
        while not app.benchmark:
            yield 50
        shell = pick(catalog.SHELL, lambda b, s: s.profiles and any(x.holes for x in s.settings))
        for target in (shell, pick(catalog.REGISTRY), pick(catalog.APP), pick(catalog.COMMANDS, lambda b, s: any(x.holes for x in s.settings))):
            for wait in screens(*target):
                yield wait
        by_hand = next(b for b in app.benchmarks if not b.scripts)
        app.show_benchmark(by_hand)
        assert all(s.state == 'hand' for s in app.settings)
        app.search.insert(0, 'ubuntu 24.04')
        app.search._changed()
        assert app.side.get_children()
        app.switch_theme()
        yield 50
        app.switch_theme()
        # Every language on the busiest screen, and the windows that do not belong to one script
        before = i18n.current
        for code, _name in i18n.languages():
            app.language.set(code)
            app.switch_language()
            for wait in screens(*shell):
                yield wait
            show(dialogs.PasswordDialog(app.root, app.theme, 'Test.'))
            show(windows.ByHandDialog(app.root, app.theme, app, app.settings[0], app.benchmark.records[app.settings[0].number], True))
            show(windows.SettingsWindow(app))
            show(windows.ScheduleDialog(app.root, app.theme, shell[0], shell[0].scripts, {}, app.repo, app.results_folder, app.admin))
            app.computers()
            yield 50
            show(windows.ComputerDialog(app.computers_window, app.theme, []))
            app.computers_window.close()
        app.language.set(before)
        app.switch_language()
        mine = [(b, s) for b in app.mine for s in b.scripts if s.kind == catalog.SHELL and system.is_for(s, app.computer)]
        if mine:
            benchmark, script = mine[0]
            app.show_benchmark(benchmark, script.path)
            app.audit()
            while app.run:
                yield 100
            assert app.states[script.path].check, 'the audit gave no results'
            assert not app.fixable(script) or app.buttons['fix'] in app.actions.shown, 'no button to fix what fails'
            assert app.score.winfo_manager(), 'no score'
            failed = next(s for s in script.settings if app.view.get(s.number, reports.NONE).result == 'fail')
            app.decisions.accept([failed.number], 'self-test')
            app.decide(lambda: None)
            assert app.view[failed.number].result == 'accepted'
            app.decisions.take_back([failed.number])
            app.decide(lambda: None)
            app.write_report(os.path.join(app.folder(), 'self-test-report.html'), app.states[script.path].moment)
            print('Audited with %s: %s' % (script.name, app.summary.cget('text')))
        print('Self-test passed on %s in %d seconds: %d benchmarks.' % (app.computer.name, time.time() - began, len(app.benchmarks)))

    walk = steps()

    def step():
        if time.time() - began > 240:
            raise RuntimeError('The self-test took longer than 4 minutes')
        try:
            app.root.after(next(walk), step)
        except StopIteration:
            if sys.stdout:          # a Windows app has none
                sys.stdout.flush()
            app.close()
    app.root.after(100, step)
