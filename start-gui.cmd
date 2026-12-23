@echo off
rem Double-click this file on Windows to open the window of cis_gui.py.
rem It looks for Python 3.8 or newer with Tk, and offers to install it when there is none.
setlocal
cd /d "%~dp0"
set "GOOD=import sys, tkinter; tkinter.Tcl(); sys.exit(0 if sys.version_info >= (3, 8) else 1)"

py -3 -c "%GOOD%" >nul 2>nul
if not errorlevel 1 (
    start "" pyw -3 cis_gui.py %*
    exit /b 0
)
python -c "%GOOD%" >nul 2>nul
if not errorlevel 1 (
    start "" pythonw cis_gui.py %*
    exit /b 0
)

echo The window needs Python 3.8 or newer, which was not found on this computer.
where winget >nul 2>nul
if errorlevel 1 (
    echo Install it from https://www.python.org/downloads/ and open this file again.
    pause
    exit /b 1
)
choice /c YN /m "Install Python 3.13 from python.org with winget now"
if errorlevel 2 exit /b 1
winget install --exact --id Python.Python.3.13
echo.
echo When the installation is done, open this file again.
pause
