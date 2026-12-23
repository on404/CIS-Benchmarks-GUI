#!/bin/sh
# Opens the window of cis_gui.py, on Linux, macOS, BSD and other Unix systems with a desktop.
#   ./start-gui.sh            (CIS_PYTHON=/path/to/python3 ./start-gui.sh to choose the Python)
# It looks for a Python 3.8 or newer that has Tk 8.6, and says what to install when there is none.
here=$(cd "$(dirname "$0")" && pwd) || exit 1
good='import sys, tkinter; tkinter.Tcl(); sys.exit(0 if sys.version_info >= (3, 8) and tkinter.TkVersion >= 8.6 else 1)'
system=$(uname -s)

for python in "$CIS_PYTHON" python3 /usr/local/bin/python3 /opt/homebrew/bin/python3 \
    /Library/Frameworks/Python.framework/Versions/Current/bin/python3 /usr/bin/python3 \
    python3.15 python3.14 python3.13 python3.12 python3.11 python3.10 python3.9 python3.8 python; do
    [ -n "$python" ] || continue
    path=$(command -v "$python" 2>/dev/null) || continue
    # On a Mac without the developer tools, this one only opens a window that offers to install them
    if [ "$system" = Darwin ] && [ "$path" = /usr/bin/python3 ] && ! xcode-select -p > /dev/null 2>&1; then continue; fi
    if "$path" -c "$good" > /dev/null 2>&1; then
        exec "$path" "$here/cis_gui.py" "$@"
    fi
done

echo "The window needs Python 3.8 or newer with Tk 8.6. Install it with:"
like=$system
if [ "$system" = Linux ] && [ -r /etc/os-release ]; then
    # shellcheck disable=SC1091 # this file is on the computer that runs the script
    like=$(. /etc/os-release; echo "$ID $ID_LIKE")
fi
case " $like " in
    *Darwin*) echo "  brew install python-tk        or the installer from https://www.python.org/downloads/" ;;
    *FreeBSD*) echo "  sudo pkg install python3 py311-tkinter        (use the number of your Python version)" ;;
    *OpenBSD*) echo "  doas pkg_add python-tkinter" ;;
    *debian*|*ubuntu*) echo "  sudo apt install python3-tk" ;;
    *fedora*|*rhel*|*centos*|*amzn*) echo "  sudo dnf install python3-tkinter        (RHEL 8 and its relatives: python39 python39-tkinter)" ;;
    *suse*|*sles*) echo "  sudo zypper install python3-tk" ;;
    *arch*) echo "  sudo pacman -S python tk" ;;
    *alpine*) echo "  sudo apk add python3-tkinter" ;;
    *) echo "  the packages of your system for python3 and its tkinter module" ;;
esac
exit 1
