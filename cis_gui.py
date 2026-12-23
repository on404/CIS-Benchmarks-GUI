#!/usr/bin/env python3
"""A window for the CIS benchmarks in on404/CIS-Benchmarks-Scripts: read them, audit this computer, apply settings and undo them.

    python3 cis_gui.py                       open the window
    python3 cis_gui.py --results DIR         keep reports and backups in DIR (default: CIS-results in your home folder)
    python3 cis_gui.py --repo DIR            use your own copy of the benchmarks repo in DIR
    python3 cis_gui.py --get-benchmarks      download the benchmarks this app was tested with, without a window.
                                             --get-benchmarks newest: the newest ones
    python3 cis_gui.py --audit               audit this computer in the terminal, without a window. Exit code 0: nothing got
                                             worse, 1: a setting that passed before fails now, 2: the audit could not run
        --benchmark FOLDER --level l1,l2     with this benchmark, and only these of its scripts
        --alert                              show a message on the desktop when something got worse
        --alert-command COMMAND              run this command then, with the text on its standard input
    python3 cis_gui.py --self-test           open the window, go through its screens and close it (for CI)

Needs Python 3.8 or newer with Tk 8.6, and nothing else. It runs the scripts of the benchmarks and does not change them.
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from cisgui import VERSION      # noqa: E402


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--repo', default='')
    ap.add_argument('--results', default='')
    ap.add_argument('--version', action='version', version='CIS-Benchmarks-GUI ' + VERSION)
    ap.add_argument('--get-benchmarks', nargs='?', const='tested', default='', choices=['tested', 'newest'])
    ap.add_argument('--audit', action='store_true')
    ap.add_argument('--benchmark', default='')
    ap.add_argument('--level', default='')
    ap.add_argument('--profile', default='')
    ap.add_argument('--alert', action='store_true')
    ap.add_argument('--alert-command', default='')
    ap.add_argument('--scheduled', action='store_true', help='with --audit: what the window scheduled')
    ap.add_argument('--language', default='', help='en, de, es or fr (default: the language of this computer)')
    ap.add_argument('--self-test', action='store_true')
    ap.add_argument('--dark', action='store_true', help='start in the dark colors')
    ap.add_argument('--light', action='store_true', help='start in the light colors')
    a = ap.parse_args()
    from cisgui import i18n, system
    system.use_own_libraries()
    i18n.use(a.language or system.load_config().get('language') or ('en' if a.self_test else i18n.of_the_system()))
    if a.audit or a.get_benchmarks:
        from cisgui import headless
        code = headless.get(a.get_benchmarks) if a.get_benchmarks else 0
        if a.audit and code == 0:
            code = headless.main(a)
        sys.exit(code)
    try:
        import tkinter
    except ImportError:
        sys.exit('This Python has no Tk, which the window needs. start-gui.sh says how to install it.')
    from cisgui import app
    try:
        app.start(a)
    except tkinter.TclError as e:
        if 'display' in str(e):
            sys.exit('There is no desktop here to open a window on. On a server, use --audit: see README.md.')
        raise


if __name__ == '__main__':
    main()
