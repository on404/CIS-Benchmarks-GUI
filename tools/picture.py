#!/usr/bin/env python3
"""Take a picture of the window after an audit: docs/overview.png and docs/list.png, and in the test workflow of each system.

    python3 tools/picture.py FILE.png [--page list] [--dark] [--language de] [--repo DIR] [--size 1440x880]

On Linux it needs the import command of ImageMagick. It audits this computer and changes nothing.
"""
import argparse
import os
import subprocess
import sys
import tempfile
import time
import tkinter as tk

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from cisgui import app, i18n, system       # noqa: E402

WINDOWS = """Add-Type -AssemblyName System.Windows.Forms, System.Drawing
$all = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
$picture = New-Object System.Drawing.Bitmap $all.Width, $all.Height
[System.Drawing.Graphics]::FromImage($picture).CopyFromScreen($all.Location, [System.Drawing.Point]::Empty, $all.Size)
$picture.Save($env:CIS_PICTURE)"""


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('file')
    ap.add_argument('--page', default='overview', choices=['overview', 'list'])
    ap.add_argument('--dark', action='store_true')
    ap.add_argument('--language', default='en')
    ap.add_argument('--repo', default='')
    ap.add_argument('--size', default='1440x880')
    a = ap.parse_args()
    path = os.path.abspath(a.file)
    i18n.use(a.language)
    root = tk.Tk(className='cis-benchmarks')
    with tempfile.TemporaryDirectory() as tmp:
        window = app.App(root, argparse.Namespace(repo=a.repo, results=os.path.join(tmp, 'CIS-results'), self_test=True, dark=a.dark, light=not a.dark))

        def wait(done, limit=180):
            began = time.time()
            while not done():
                root.update()
                time.sleep(0.01)
                if time.time() - began > limit:
                    sys.exit('The window took too long')

        def pause(seconds):
            end = time.time() + seconds
            wait(lambda: time.time() > end)
        wait(lambda: window.benchmark and not window.run)
        root.geometry(a.size + '+0+0')
        root.lift()
        pause(1)
        for _i in range(2 if window.can_audit else 0):      # two, so there is something to compare
            window.audit()
            wait(lambda: not window.run and not window.waiting)
            pause(1.2)
        window.show_page(a.page)
        pause(1)
        if os.name == 'nt':
            command = [system.find_powershell(), '-NoProfile', '-Command', WINDOWS]
        elif sys.platform == 'darwin':
            command = ['screencapture', '-x', path]
        else:
            command = ['import', '-window', str(root.winfo_id()), path]
        shot = subprocess.Popen(command, env=dict(os.environ, CIS_PICTURE=path))
        wait(lambda: shot.poll() is not None, 60)
        root.destroy()
    if shot.returncode or not os.path.exists(path):
        sys.exit('The picture could not be taken')
    print(path)


if __name__ == '__main__':
    main()
