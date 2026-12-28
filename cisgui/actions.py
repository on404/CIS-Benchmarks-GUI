"""What the buttons of the main window do: start a script, follow it, and show what it found. App in app.py uses this class."""
import datetime
import os
import platform
import queue
import shutil
import webbrowser
from tkinter import filedialog, messagebox

from . import catalog, headless, i18n, reports, runner, store, system
from .dialogs import ApplyDialog, CommandsDialog, FillDialog, PasswordDialog, UndoDialog
from .i18n import _, n_
from .windows import AcceptDialog, ByHandDialog, CompareDialog, ComputersWindow, ScheduleDialog, can_run_steps

NAME = 'CIS Benchmarks'


class Actions:
    # --- what fits this script and this computer ----------------------------------------
    def runs_here(self, script):
        """(can it run, why not, can that be skipped)"""
        why, forceable = system.why_not(script, self.computer)
        return not why or forceable and self.force.get(), why, forceable

    def needs_admin_window(self, script):
        """The Windows scripts need PowerShell as administrator, also to audit, so the whole app has to be started that way"""
        return self.computer.system == 'Windows' and not self.admin and (
            script.kind == catalog.REGISTRY or script.kind == catalog.APP and 'as administrator' in script.needs)

    def can_run(self, script):
        return bool(script) and not self.source and script.kind != catalog.COMMANDS and self.runs_here(script)[0] and \
            not self.needs_admin_window(script) and (script.kind != catalog.APP or 'as administrator' in script.needs)

    def any_script(self):
        return self.script or next((s for s in self.benchmark.scripts if s.kind == catalog.SHELL), None)

    def auditable(self):
        return [s for s in (self.benchmark.scripts if self.benchmark else []) if s.kind in (catalog.SHELL, catalog.REGISTRY) and self.can_run(s)]

    def folder(self):
        return store.folder_for(self.results_folder, self.benchmark, self.source)

    def plan(self, script, action, **kw):
        profile = self.profile.get() if self.profile.get() in script.profiles else ''
        return runner.Plan(script, action, profile=profile, force=self.force.get(), **kw)

    def tests(self, script, only=()):
        """{number: (kind, test)}: tests from the benchmark text for the settings the script could not test"""
        state = self.states[script.path]
        found = headless.tests_for(self.benchmark, script, state.check) if self.can_run(script) else {}
        # Not again when they ran after the audit
        return {n: t for n, t in found.items() if (not only or n in only) and not (n in state.extra and state.extra[n].date >= state.check[n].date)}

    def accepted(self, script):
        """The ready settings that are accepted, which Apply leaves alone"""
        return [s.number for s in script.settings if self.decisions.is_accepted(s.number)]

    def fixable(self, script):
        """The ready settings that failed in the audit, without the accepted ones and those for another profile"""
        scope = {s.number for s in self.plan(script, runner.APPLY, skip=self.accepted(script)).scope() if not s.holes}
        return [s.number for s in script.settings if s.number in scope and s.state == 'ready' and self.view.get(s.number, reports.NONE).result == 'fail']

    # --- buttons ---------------------------------------------------------------------------
    def audit(self):
        if self.run or not self.benchmark or not self.can_audit:
            return
        scripts = [self.script] if self.script else self.auditable()
        only = sorted(self.ticked, key=catalog.number_key) if self.script else []
        admin = self.as_admin.get() and not self.admin
        self.go([self.plan(s, runner.AUDIT, only=only, admin=admin and s.kind == catalog.SHELL and s.need_root) for s in scripts])

    def run_tests(self):
        """Tests from the benchmark text. As root: without it, a test can pass because it could not read a file"""
        scripts = [self.script] if self.script else self.auditable()
        plans = []
        for s in scripts:
            tests = self.tests(s, self.ticked if self.script else ())
            if tests:
                plans += self.tests_plans(s, tests)
        if plans:
            self.go(plans)

    def tests_plans(self, script, tests):
        """[the plan that runs these tests], or nothing when their text was changed after the download"""
        try:
            return [headless.tests_plan(self.benchmark, script, tests, self.folder(), not self.admin)]
        except OSError as e:
            messagebox.showerror(NAME, str(e))
            return []

    def fix(self):
        """Apply only the ready settings that fail"""
        numbers = self.fixable(self.script)
        if self.script.kind == catalog.SHELL:
            self.apply(numbers)
        elif numbers:
            self.apply(leave=[s.number for s in self.script.settings if s.state == 'ready' and s.number not in numbers])

    def apply(self, only=(), leave=()):
        """Ready settings, or the ticked ones, or the ones in only. Asks for the values they leave open first.
        leave: ready settings that pass already, for a Windows script"""
        script, only = self.script, set(only) or set(self.ticked)
        settings = self.plan(script, runner.APPLY, only=only).scope()
        accepted = [] if only else [n for n in self.accepted(script) if n in {s.number for s in settings}]
        settings = [s for s in settings if s.number not in accepted and s.number not in leave]
        found = self.fill_in(settings, bool(only))
        if not found:
            return
        settings, values, filled = found
        if not settings:
            return
        answer = ApplyDialog(self.root, self.theme, script, settings, self.computer, filled, len(accepted)).show()
        if not answer:
            return
        path, numbers = '', [s.number for s in settings] if only else []
        try:
            if values:
                path = store.prepared_copy(script, self.folder(), values=values, only=numbers)
            elif (accepted or leave) and script.kind == catalog.REGISTRY:
                # -Only would name every other setting, and a setting that is named also takes rights from accounts without asking.
                # So the script runs as usual, from a copy without the accepted rules
                path = store.prepared_copy(script, self.folder(), without=sorted(set(accepted) | set(leave)))
        except (OSError, ValueError) as e:
            messagebox.showerror(NAME, _('The script did not start: %s') % e)
            return
        self.go([self.plan(script, runner.APPLY, only=numbers, backup=answer['backup'], backup_paths=answer['paths'], skip=accepted, path=path)])

    def fill_in(self, settings, named):
        """Settings that leave a value open only run when they are named, after you fill it in.
        Returns (the settings that can run, {open value: your value}, {number: its commands with the values}), or None: stop"""
        unfit = [s for s in settings if s.holes and not s.fillable]
        settings = [s for s in settings if s not in unfit]
        open_values = [s for s in settings if s.holes]
        if not named:
            return [s for s in settings if not s.holes], {}, {}
        if unfit:
            messagebox.showinfo(_('Values to fill in'), n_(
                '%d ticked setting has a value to fill in, and its commands also need changes by hand. Use Commands to copy them.',
                '%d ticked settings have values to fill in, and their commands also need changes by hand. Use Commands to copy them.', len(unfit)) + '\n\n' +
                '\n'.join('%s  %s' % (s.number, ', '.join(s.holes)) for s in unfit[:12]))
        if not open_values:
            return settings, {}, {}
        values = FillDialog(self.root, self.theme, open_values, self.decisions.values).show()
        if not values:
            return None
        self.decisions.remember(values)
        filled = {}
        for s in open_values:
            filled[s.number] = s.code
            for hole, value in values.items():
                filled[s.number] = filled[s.number].replace(hole, '\u2022' * 8 if store.SECRET.search(hole) else value)
        return settings, values, filled

    def preview(self):
        settings = [s for s in self.plan(self.script, runner.APPLY, only=self.ticked).scope()]
        if settings:
            self.go([self.plan(self.script, runner.PREVIEW, only=[s.number for s in settings] if self.ticked else [])])

    def undo(self):
        answer = UndoDialog(self.root, self.theme, self.results_folder, self.benchmarks, self.script).show()
        if not answer:
            return
        path, script, action = answer
        script = script or self.script
        if action == 'delete':
            self.delete_backup(script, path)
            return
        if action == runner.UNDO and not messagebox.askokcancel(_('Undo a run'), _(
                'Put back what this run changed?\n\n%s\n\nChanges made to the same files or values after that run are lost.') % path, icon='warning'):
            return
        self.go([runner.Plan(script, action, undo_from=path, force=script.kind == catalog.REGISTRY and self.force.get())])

    def delete_backup(self, script, path):
        if not messagebox.askokcancel(_('Backups'), _('Delete this backup? That run can no longer be undone.\n\n%s') % path, icon='warning'):
            return
        if script.kind == catalog.REGISTRY:
            try:
                os.remove(path)
                self.say(_('The backup was deleted.'))
            except OSError as e:
                messagebox.showerror(_('Backups'), str(e))
        else:
            self.go([runner.Plan(script, runner.DELETE, undo_from=path)])

    def commands(self):
        settings = [s for s in self.settings if s.number in self.ticked] or [s for s in self.settings if s.state == 'ready'] or self.settings
        line = ''
        if self.script.kind != catalog.COMMANDS:
            line = self.plan(self.script, runner.APPLY, only=[s.number for s in settings] if self.ticked else [], skip=self.accepted(self.script)).typed()
        CommandsDialog(self.root, self.theme, self.script, settings, line).show()

    def accept(self):
        """Accept the ticked settings, or the one that is shown"""
        numbers = self.ticked if self.setting.number in self.ticked and self.script else {self.setting.number}
        settings = [s for s in self.settings if s.number in numbers]
        answer = AcceptDialog(self.root, self.theme, settings, self.decisions.accepted.get(self.setting.number)).show()
        if answer:
            self.decide(lambda: self.decisions.accept([s.number for s in settings], *answer))

    def accept_no_more(self):
        self.decide(lambda: self.decisions.take_back([self.setting.number]))

    def by_hand(self):
        s = self.setting
        script = self.script or s.script or self.any_script()
        can = can_run_steps(script) and not self.source and self.runs_here(script)[0]
        answer = ByHandDialog(self.root, self.theme, self, s, self.benchmark.records.get(s.number, {}), can, self.decisions.marked.get(s.number)).show()
        if answer:
            self.decide(lambda: self.decisions.mark(s.number, *answer))

    def decide(self, change):
        try:
            change()
        except OSError as e:
            messagebox.showerror(NAME, str(e))
        self.recompute()
        self.show_all()

    def compare(self):
        CompareDialog(self.root, self.theme, self.script, self.folder(), self.decisions, self.words, self.select).show()

    def save_report(self):
        moment = self.states[self.script.path].moment or datetime.datetime.now()
        path = filedialog.asksaveasfilename(title=_('Save report'), defaultextension='.html', filetypes=[(_('Web page'), '*.html')],
                                            initialdir=self.folder() if os.path.isdir(self.folder()) else None,
                                            initialfile='%s-report-%s.html' % (self.script.name, reports.stamp(moment)))
        if path:
            self.write_report(path, moment)
            webbrowser.open('file://' + os.path.abspath(path))

    def write_report(self, path, moment):
        last = (self.computer.name, platform.node())
        if self.source:
            known = next((c for c in store.read_json(os.path.join(self.results_folder, 'computers.json'), []) if c.get('name') == self.source), {})
            last = ((known.get('last') or {}).get('system', ''), self.source)
        page = reports.to_html(self.benchmark, self.script, self.view, moment, last[0], last[1], self.decisions, self.changes.get(self.script.path), i18n.current)
        with open(path, 'w', encoding='utf-8') as f:
            f.write(page)

    def computers(self):
        old = getattr(self, 'computers_window', None)
        if not self.benchmarks:
            return
        if old and old.winfo_exists():
            old.lift()
        else:
            self.computers_window = ComputersWindow(self)

    def schedule(self):
        if not self.benchmarks:
            return
        if self.computer.system == 'Windows' and not self.admin:
            if messagebox.askokcancel(NAME, _('Windows needs administrator rights to audit. Restart the app as administrator?')):
                self.restart_as_admin()
            return
        old = self.config.get('schedule') or {}
        benchmark = next((b for b in self.benchmarks if b.folder == old.get('benchmark') and old.get('on')), None) or \
            (self.benchmark if self.auditable() else next(iter(self.mine), None))
        scripts = [s for s in benchmark.scripts if s.kind in (catalog.SHELL, catalog.REGISTRY) and not system.why_not(s, self.computer)[0]] if benchmark else []
        if not scripts:
            messagebox.showinfo(NAME, _('There is no script to audit this computer with: %s') % self.computer.name)
            return
        answer = ScheduleDialog(self.root, self.theme, benchmark, scripts, old, self.repo, self.results_folder, self.admin).show()
        if answer:
            answer['profile'] = self.profile.get()
            self.save_config(schedule=answer)
            self.show_footer()

    # --- running ------------------------------------------------------------------------------
    def authorize(self, plan, parent=None):
        """How to start this plan as root: (method, password), or None when it cannot or may not"""
        root = plan.admin if plan.action in (runner.TESTS, runner.STEPS, runner.AUDIT) else plan.script.kind == catalog.SHELL and plan.script.need_root
        if not root or self.admin:
            return None, None
        if system.sudo_ready():
            return 'sudo', None
        if system.has_pkexec():
            return 'pkexec', None
        return self.ask_password(plan, parent)

    def ask_password(self, plan, parent=None):
        if not shutil.which('sudo'):
            messagebox.showerror(_('Administrator rights'), _('This needs root, and sudo is not installed. Run this as root in a terminal:') + '\n\n' + plan.typed())
            return False
        what = {runner.AUDIT: _('This audit needs administrator rights.'), runner.TESTS: _('These tests need administrator rights to read every file.'),
                runner.APPLY: _('Applying settings needs administrator rights.'), runner.UNDO: _('Undoing a run needs administrator rights.'),
                runner.DELETE: _('Deleting a backup needs administrator rights.'), runner.STEPS: _('These commands run with administrator rights.')}
        password = PasswordDialog(parent or self.root, self.theme, what.get(plan.action, _('Reading a backup needs administrator rights.'))).show()
        return ('password', password) if password else False

    def go(self, plans, how=None):
        self.waiting = plans[1:]
        plan = plans[0]
        how = how or self.authorize(plan)
        if not how:
            for p in plans:
                headless.clean(p.path)
            self.waiting = []
            self.refresh()
            return
        try:
            self.run = runner.Run(plan, store.make(self.folder()), how[1], how[0])
        except OSError as e:
            self.run, self.waiting = None, []
            messagebox.showerror(NAME, _('The script did not start: %s') % e)
            self.refresh()
            return
        if plan.action == runner.APPLY:
            self.notes[plan.script.path] = {}
        if plan.action not in (runner.AUDIT, runner.TESTS) and not self.log_open:
            self.toggle_log()
        self.log.insert('end', '%s%s\n' % ('\n' if self.log.index('end-1c') != '1.0' else '', plan.typed()), 'muted')
        self.log.see('end')
        self.stop_button.state(['!disabled'])
        self.bar.show(0)
        self.doing.configure(text={runner.AUDIT: _('Auditing %s') % _(plan.script.level), runner.TESTS: _('Running the tests of the benchmark'),
                                   runner.APPLY: _('Saving a backup') if plan.backup else _('Applying'), runner.PREVIEW: _('Previewing'), runner.UNDO: _('Undoing'),
                                   runner.UNDO_LIST: _('Reading the backup'), runner.DELETE: _('Deleting the backup')}[plan.action])
        self.refresh()
        self.root.after(40, self.pump)

    def pump(self):
        """Take what the running script reported and show it"""
        run, lines, ended = self.run, [], None
        for _i in range(400):
            try:
                event = run.events.get_nowait()
            except queue.Empty:
                break
            if event[0] == 'line':
                lines.append(event[1])
            elif event[0] == 'progress':
                self.bar.show(1000.0 * event[1] / event[2])
                if not run.outcome.stopped:
                    word = {runner.AUDIT: _('Auditing %s'), runner.TESTS: _('Testing %s'), runner.APPLY: _('Applying %s')}.get(run.plan.action, _('Working on %s'))
                    self.doing.configure(text=word % event[3][:110])
            elif event[0] == 'result':
                self.take(run.plan, *event[1:])
            else:
                ended = event[1]
        for line in lines:
            tag = {'[pass]': 'pass', '[done]': 'pass', '[fail]': 'fail', '[failed]': 'fail', 'ERROR:': 'fail', 'WARNING:': 'review'}.get(line.split(' ')[0], '')
            self.log.insert('end', line + '\n', tag)
        if lines:
            self.log.see('end')
        if ended:
            self.ended(run, ended)
        else:
            self.root.after(40, self.pump)

    def take(self, plan, number, result, detail):
        if plan.action not in (runner.AUDIT, runner.TESTS, runner.APPLY):
            return          # a preview says what it would do; that is not a result
        if result == 'failed':
            self.notes[plan.script.path][number] = detail
        self.live[plan.script.path][number] = reports.Result(result, detail, 'benchmark' if plan.action == runner.TESTS else '', datetime.datetime.now())
        self.recompute(number)
        self.update_row(number)
        self.overview.live()

    def keep(self, run, outcome):
        """An audit as root can write a report only root can read. Write the results that came line by line instead."""
        script, live = run.plan.script, self.live[run.plan.script.path]
        if outcome.report and not reports.try_read(outcome.report) and live:
            moment = datetime.datetime.now() + datetime.timedelta(seconds=1)
            try:
                reports.write(os.path.join(run.folder, '%s-check-%s.csv' % (script.name, reports.stamp(moment))), script.settings, live)
            except OSError:
                pass

    def ended(self, run, outcome):
        plan, self.run = run.plan, None
        script, path = plan.script, plan.script.path
        if outcome.refused == 'no window':          # no desktop password window: ask here
            how = self.ask_password(plan)
            if how:
                self.go([plan] + self.waiting, how)
                return
            outcome.refused = 'cancelled'
        headless.clean(plan.path)
        shown = path in [s.path for s in self.benchmark.scripts]
        if plan.action == runner.AUDIT and not outcome.stopped:
            self.keep(run, outcome)
        if plan.action in (runner.AUDIT, runner.TESTS, runner.UNDO) or outcome.stopped:
            self.live[path].clear()
        if shown and plan.action in (runner.AUDIT, runner.TESTS):
            self.load_state(script)
        waiting, self.waiting = self.waiting, []
        more = self.follow_up(plan, outcome, waiting) if shown else waiting
        self.recompute()
        self.show_all()
        if self.closing:
            self.root.destroy()
            return
        if self.tell_outcome(plan, outcome) and more:
            self.go(more)
        elif self.finished:
            self.finished()

    def follow_up(self, plan, outcome, waiting):
        """What runs after this: the plans that wait, and what belongs to the one that ended"""
        script = plan.script
        if plan.action in (runner.APPLY, runner.UNDO) and not outcome.refused and script.kind in (catalog.SHELL, catalog.REGISTRY):
            # Audit again, so the screen shows how the computer is now
            audit = runner.Plan(script, runner.AUDIT, profile=plan.profile, force=plan.force)
            audit.after_change = True
            return [audit]
        if plan.action == runner.AUDIT and not outcome.stopped and outcome.report:
            # With root, the tests of the benchmark follow by themselves
            root = self.admin or plan.admin or getattr(plan, 'after_change', False) and self.states[script.path].extra and system.sudo_ready()
            tests = self.tests(script, plan.only) if root else {}
            if tests:
                return self.tests_plans(script, tests) + waiting
        return waiting

    def tell_outcome(self, plan, outcome):
        """Say how it ended. Returns whether the rest may run"""
        reads, failed = plan.action in (runner.AUDIT, runner.TESTS), self.notes[plan.script.path]
        if outcome.refused:
            self.say(_('Nothing was changed: administrator rights were not given.'))
            return False
        if outcome.error:
            messagebox.showerror(_(plan.script.level), outcome.error)
            return not reads
        if outcome.stopped:
            if reads:
                self.say(_('It was stopped, so you see the results from before.'))
            return plan.action in (runner.APPLY, runner.UNDO)
        if plan.action == runner.AUDIT and not outcome.report:
            messagebox.showerror(_('Audit'), _('The audit ended without a report.') + '\n\n' + outcome.summary)
        elif plan.action == runner.APPLY and failed:
            messagebox.showwarning(_('Apply'), n_('%d setting was not applied. The reason is in the output and with the setting:',
                                                  '%d settings were not applied. The reason is in the output and with each setting:', len(failed)) +
                                   '\n\n' + ', '.join(sorted(failed, key=catalog.number_key)[:20]))
        elif plan.action == runner.DELETE:
            self.say(_('The backup was deleted.') if outcome.code == 0 else outcome.summary)
        return True

    def stop(self):
        if self.run:
            self.run.stop()
            for plan in self.waiting:
                headless.clean(plan.path)
            self.waiting = []
            self.stop_button.state(['disabled'])
            self.doing.configure(text=_('Stopping after this setting'))

