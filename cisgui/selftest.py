"""python3 cis_gui.py --self-test: go through every kind of screen, then close. Changes nothing on the computer:
it only audits, and only when this is a system one of the shell scripts is for."""
import os
import sys
import time

from . import draw, catalog, dialogs, i18n, reports, system, windows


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
        parts = [line.key for line in app.table.lines if line.parts]
        if parts:           # fold a part, tick it, and go to a chapter of the map
            name, last = parts[-1].split(' ')[1], app.rows()[-1]
            app.fold(parts[-1], True)
            assert name in app.closed and not app.table.has(last)
            app.tick_part(name)
            assert app.ticked == {s.number for s in app.parts[name]}, name
            app.untick_all()
            app.show_chapter(app.settings[-1].number.split('.')[0])
            app.select(app.settings[-1])
            assert app.table.has(last) and app.table.chosen == last and app.setting.number == last
            for key in ('<Up>', '<Down>', '<Left>', '<Left>', '<Right>', '<space>', '<space>', '<Prior>', '<Next>', '<Home>', '<End>'):
                app.table.box.event_generate(key)
            assert not app.ticked
        app.tabs.value.set('commands')
        app.show_setting()
        app.copy_text()
        app.find.insert(0, 'a')
        app.find._changed()
        app.find.clear()
        yield 1
        if app.has_overview():
            app.show_page('overview')
            yield 5
            assert app.overview.inner.winfo_children(), 'the overview is empty'
            app.show_page('list')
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
        app.show_page('list')
        yield 100
        for name, part, least in (('side bar', app.side, 150), ('map', app.strip, 250), ('list', app.table.box, 200), ('details', app.text, 150)):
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
        app.search.insert(0, '\u2705 \U0001f512')     # some versions of Tk end the program when they draw a colored emoji
        app.search._changed()
        yield 100
        app.search.delete(0, 'end')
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
            app.show_page('overview')
            assert app.page == 'overview' and app.can_audit
            app.audit()
            while app.run:
                yield 100
            yield 100
            assert app.overview.map.winfo_exists() and app.overview.numbers['pass'].winfo_ismapped(), 'no results on the overview'
            for page in ('overview', 'list', 'overview'):
                app.show_page(page)
                yield 200
                before = app.table.arranged
                yield 300
                assert app.table.arranged - before < 5, 'the layout goes in circles on the page %s' % page
            kept = app.history()
            app.past.clear()
            assert kept == app.history(), 'the history kept an old score'
            for step in app.next_steps():
                assert step['title'] and step['text'] and callable(step['command'])
            app.show_page('overview')
            yield 50
            app.overview.map.focus_force()
            yield 200
            if draw.has_focus(app.overview.map):        # not when another program keeps the keyboard
                for key in ('<Home>', '<Down>', '<Down>', '<Up>'):
                    app.overview.map.event_generate(key)
                assert app.overview.over == 1, 'the arrow keys do not go through the chapters'
            app.overview.open(1)
            assert app.page == 'list' and app.setting.number.split('.')[0] == list(app.overview.groups)[1], 'a chapter does not open'
            first = app.setting.number
            app.strip.step(1)
            assert app.setting.number != first, 'the arrow keys do not go through the map'
            app.strip.step_chapter(-1)
            assert app.setting == app.settings[0]
            app.show_filter('fail', app.unready())
            assert all(app.view[n].result == 'fail' for n in app.rows())
            app.open_chapter(script.settings[-1].number.split('.')[0])
            app.show_page('overview')
            app.levels.value.set('*')
            app.pick_level('*')
            yield 100
            assert app.page == 'overview'
            app.levels.value.set(script.path)
            app.pick_level(script.path)
            app.show_page('list')
            yield 100
            assert app.states[script.path].check, 'the audit gave no results'
            assert not app.fixable(script) or app.buttons['fix'] in app.actions.shown, 'no button to fix what fails'
            assert '%' in app.scores[benchmark.folder] and '%' in app.levels.buttons[script.path].cget('text'), 'no score'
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
