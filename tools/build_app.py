#!/usr/bin/env python3
"""Make an app that runs without Python: CIS-Benchmarks.exe, CIS-Benchmarks.app or a Linux program, in dist/.

    pip install -r tools/requirements.txt
    python3 tools/build_app.py

Run it on the system the app is for: .github/workflows/test.yml does that on Windows, macOS and Linux. The app does not hold
the benchmarks, it downloads them when it opens for the first time.
"""
import os
import platform
import plistlib
import struct
import subprocess
import sys
import sysconfig
import tempfile
import zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def png(rows):
    size = len(rows)
    data = b''.join(b'\0' + b''.join(bytes(p[:3]) + (b'\xff' if p[3] else b'\0') for p in row) for row in rows)

    def chunk(kind, body):
        return struct.pack('>I', len(body)) + kind + body + struct.pack('>I', zlib.crc32(kind + body) & 0xffffffff)
    return b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', size, size, 8, 6, 0, 0, 0)) + \
        chunk(b'IDAT', zlib.compress(data, 9)) + chunk(b'IEND', b'')


def write_icon(folder, system):
    """An .ico or .icns file: both can hold PNG pictures"""
    from cisgui.theme import icon_rows
    if system == 'Windows':
        pictures = [(size, png(icon_rows(size))) for size in (16, 32, 48, 256)]
        out, offset = struct.pack('<HHH', 0, 1, len(pictures)), 6 + 16 * len(pictures)
        for size, data in pictures:
            out += struct.pack('<BBBBHHII', size % 256, size % 256, 0, 0, 1, 32, len(data), offset)
            offset += len(data)
        out += b''.join(data for _, data in pictures)
        path = os.path.join(folder, 'icon.ico')
    else:
        parts = b''.join(kind + struct.pack('>I', len(data) + 8) + data for kind, data in (
            (b'ic07', png(icon_rows(128))), (b'ic08', png(icon_rows(256))), (b'ic09', png(icon_rows(512)))))
        out = b'icns' + struct.pack('>I', len(parts) + 8) + parts
        path = os.path.join(folder, 'icon.icns')
    with open(path, 'wb') as f:
        f.write(out)
    return path


def main():
    system = platform.system()
    with tempfile.TemporaryDirectory() as tmp:
        command = [sys.executable, '-m', 'PyInstaller', '--noconfirm', '--clean', '--windowed', '--name', 'CIS-Benchmarks',
                   '--distpath', os.path.join(ROOT, 'dist'), '--workpath', os.path.join(ROOT, 'build'), '--specpath', tmp,
                   '--paths', ROOT, '--onedir' if system == 'Darwin' else '--onefile']
        for name in sorted(os.listdir(os.path.join(ROOT, 'cisgui'))):
            if name.endswith(('.sh', '.ps1', '.conf')):
                command += ['--add-data', os.path.join(ROOT, 'cisgui', name) + os.pathsep + 'cisgui']
        command += ['--add-data', os.path.join(ROOT, 'cisgui', 'lang') + os.pathsep + os.path.join('cisgui', 'lang')]
        if system == 'Darwin' and 'universal2' in sysconfig.get_platform():
            command += ['--target-arch', 'universal2']      # one app for Intel and Apple silicon, when this Python holds both
        if system == 'Darwin' and os.environ.get('CIS_SIGN_IDENTITY'):
            # The packaged Python loads its own libraries, which the protection Apple asks for has to allow
            rights = os.path.join(tmp, 'rights.plist')
            with open(rights, 'wb') as f:
                plistlib.dump({'com.apple.security.cs.allow-unsigned-executable-memory': True, 'com.apple.security.cs.disable-library-validation': True}, f)
            command += ['--codesign-identity', os.environ['CIS_SIGN_IDENTITY'], '--osx-entitlements-file', rights,
                        '--osx-bundle-identifier', 'io.github.on404.cis-benchmarks']
        if system != 'Linux':
            command += ['--icon', write_icon(tmp, system)]
        subprocess.run(command + [os.path.join(ROOT, 'cis_gui.py')], check=True)
    print('Made in ' + os.path.join(ROOT, 'dist'))


if __name__ == '__main__':
    main()
