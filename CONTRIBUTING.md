# Contributing

Wrong text in a benchmark, or a script that does something wrong, belongs in [on404/CIS-Benchmarks-Scripts](https://github.com/on404/CIS-Benchmarks-Scripts). Everything about the window belongs here.

## Try a change

```bash
python3 cis_gui.py --get-benchmarks      # once
python3 tools/test_app.py                # commands, reports, downloads, languages. Changes nothing
python3 cis_gui.py --self-test           # goes through every kind of screen and closes it
python3 tools/test_app.py --run          # only on a test computer: on Linux it applies a setting and undoes it
python3 tools/test_window.py --run       # only on a test computer with Ubuntu: presses the buttons, also Fix and Undo
python3 tools/picture.py picture.png     # a picture of the window after an audit
sh tools/build_linux.sh                  # the Linux app, built and opened in containers. Needs Docker or Podman
```

The `test` workflow runs all of this on Ubuntu, Windows and macOS for every push to `main` and every pull request, and keeps a picture of the window on each system.

## Where things are

| File | What it does |
| --- | --- |
| `cisgui/source.py` | Downloads the benchmarks. `TESTED` is the commit of the version the app was tested with |
| `cisgui/trust.py` | Checks each downloaded file before it is used. `KNOWN` has the fingerprints of the tested versions |
| `cisgui/catalog.py` | Reads the scripts and JSON files |
| `cisgui/runner.py`, `run_script.sh`, `run_script.ps1` | Run a script and read its lines |
| `cisgui/auditscript.py` | Tests from the audit steps in the benchmark text |
| `cisgui/reports.py`, `store.py` | Results, comparisons, decisions |
| `cisgui/headless.py`, `schedule.py`, `remote.py` | Audits without the window, on a schedule, and of other computers |
| `cisgui/app.py`, `overview.py`, `rows.py`, `actions.py`, `windows.py`, `dialogs.py` | The window, its first page, the list, what the buttons do, and the other windows |
| `cisgui/theme.py`, `draw.py` | Colors, fonts, controls, icons and the score ring |

## Rules

- Only the Python standard library, and Python 3.8 or newer.
- The app never changes a script of the benchmarks. It runs a copy when it has to leave something out.
- Show what will run before it runs as administrator, and read it through `trust`, so what runs is what was downloaded.
- Everything works with the keyboard too: what you can click takes the focus and shows it.
- The app reads the lines the scripts print, such as `[pass] 1.1 Title` and `Report: FILE`. When those change in the benchmarks repo, change `cisgui/runner.py`.
- To move to newer benchmarks, put the new commit and its date in `cisgui/source.py`. Download that version, run `python3 -m cisgui.trust DIR` on it, and add the fingerprint to `KNOWN` in `cisgui/trust.py`. Then run the tests.
- Texts go through `_()`. To add a language, copy a file in `cisgui/lang/`, translate it and add its name in `cisgui/i18n.py`. `tools/test_app.py` says what is missing.
