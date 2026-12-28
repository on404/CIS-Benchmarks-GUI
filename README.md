# CIS Benchmarks GUI

A window to read the CIS Benchmarks, audit this computer, apply settings and undo them. It runs on Windows, macOS, Linux, BSD and other Unix systems with a desktop.

![The overview after an audit of Ubuntu 24.04: the score, what to do next, and the results by chapter](docs/overview.png)

The benchmarks and the scripts are not in this repo. They are in [on404/CIS-Benchmarks-Scripts](https://github.com/on404/CIS-Benchmarks-Scripts): 535 benchmarks for operating systems, servers, databases, cloud, network and mobile devices. The app downloads them when it opens for the first time (about 65 MB), or uses a copy you have.

> [!WARNING]
> Hardening can lock you out of a computer or break software. Test on a virtual machine with a snapshot first.

## Open it

**Without Python:** download the app for Windows, macOS or Linux from [Releases](https://github.com/on404/CIS-Benchmarks-GUI/releases). The Linux app needs a system from about 2019 or newer, such as Ubuntu 20.04, Debian 11 or RHEL 8. The apps are not signed, so Windows and macOS warn the first time. The release says how to open them anyway.

**With Python**, from a copy of this repo:

| System | How to open it |
| --- | --- |
| Windows | Double-click `start-gui.cmd`. It offers to install Python when there is none |
| macOS | Double-click `start-gui.command`. When macOS blocks it, go to System Settings, Privacy & Security, and press **Open Anyway** |
| Linux, BSD, Unix | `./start-gui.sh`. It says which package to install when Tk is missing, such as `python3-tk` |

This needs Python 3.8 or newer with Tk 8.6, and nothing else. To make an app that runs without Python, run this on the system it is for. A Linux app made like this only starts on systems as new as yours; `sh tools/build_linux.sh` makes the one from the release, with Docker:

```bash
pip install -r tools/requirements.txt
python3 tools/build_app.py
```

## What it does

- It opens the benchmark for this computer. **Overview** has the score, how it changed, what to do next, and the results by chapter.
- **All settings** is the list. The map above it has one mark for each setting: tall is **ready**, short is **review**, a dot is done by hand, and the color is the result of the last audit. Click a chapter to go there.
- **Audit** changes nothing. It gives a score and says which settings got better or worse since the audit before, and **More** compares any two audits and saves an HTML report.
- **Run more tests** uses the audit steps in the benchmark text for settings the scripts have no check for. They need root, because without it a test can pass when it could not read a file. A result counts only when the test ran without an error, and steps that were damaged in the PDF are left out.
- **Check by hand** shows the audit steps of any other setting, runs their commands after you read them, and keeps your verdict.
- **Accept** says that a setting may fail, with the reason and a date to look again. It no longer counts as failed, **Apply** leaves it alone, and the reason is in the report.
- **Fix what fails** applies only the ready settings that failed in the audit. **Apply** runs every ready setting, or only the ones you tick; a tick on a part such as 5.1 ticks everything in it. Both first show what will run and save a backup, and audit again after it. When a value is all that a setting misses, **Fill in and run** asks for it.
- **Undo a run** lists the backups, shows what each one puts back, and deletes the ones you no longer need.
- **Commands** copies or saves the commands of the settings you tick, with a field for each value to fill in. This is also how network devices, databases, Exchange, Microsoft 365 and VMware work: the window never connects to them.
- **Other computers** audits a list of computers, over SSH with your own keys, or over PowerShell remoting between Windows computers. It never applies anything to another computer and never asks for a password of one.
- **Schedule audits** runs the audit every day or week with the scheduler of the system. When a setting got worse, you get a message on the desktop, and it can run a command of yours, such as one that sends mail.
- The keyboard is enough: Tab goes to the next part, the arrow keys go through the chapters, the list and the map, Space ticks, and Enter opens.
- The window speaks English, German, Spanish and French. The benchmarks stay in English.

![The list of all settings, with the details of one](docs/list.png)

Reports, logs, backups and your decisions go to `CIS-results` in your home folder, with a folder for each benchmark version.

Only the script runs as administrator, not the window: Linux and macOS ask for your password when it is needed. On Windows the scripts need administrator rights for an audit as well, so the window has a button to restart itself as administrator.

## The benchmarks

The app downloads the version it was tested with, not simply the newest one, because it runs these scripts and some of them as administrator. **Settings** looks for a newer version, goes back to the tested one, or opens another folder, such as your own clone. A copy named `CIS-Benchmarks-Scripts` next to this folder is found by itself.

Before a downloaded script runs, the app checks that it is still what was downloaded, and for the tested version that it is what was tested. It does not check a folder of your own. [SECURITY.md](SECURITY.md) says what this protects against and what not.

| System | Where the download goes |
| --- | --- |
| Windows | `%LOCALAPPDATA%\CIS-GUI\benchmarks` |
| macOS | `~/Library/Application Support/cis-benchmarks-gui/benchmarks` |
| Linux, BSD, Unix | `~/.local/share/cis-benchmarks-gui/benchmarks` |

The app connects to GitHub only when you press **Download** or look for a newer version, of the benchmarks or of the app. **Settings** can turn on a look for a new version of the app once a day; it is off at first. The app opens no port and sends nothing about your computer.

## Without a window

For a server or a script:

```bash
python3 cis_gui.py --get-benchmarks         # once. --get-benchmarks newest: the newest version
python3 cis_gui.py --audit                  # exit code 0: nothing got worse, 1: something did, 2: it could not run
python3 cis_gui.py --audit --level l1 --alert-command 'mail -s "$CIS_ALERT" me@example.com'
```

`python3 cis_gui.py --help` has every option.

## What was tested

| | |
| --- | --- |
| Ubuntu 24.04 | Everything: audit, apply, undo, more tests, other computers over SSH, a scheduled audit with cron and with systemd |
| Windows Server 2025 | Audit, preview, the window and the app. Apply and undo with three settings: one in the registry, one in the security policy and one in the audit policy. A scheduled audit |
| macOS 15 | Audit, the window and the app. Apply and undo with one setting. A scheduled audit. The app also on a Mac with Apple silicon |
| Ubuntu 20.04, Debian 12, AlmaLinux 8 | The Linux app: it opens, downloads the benchmarks and audits |
| Fedora 45 | The Linux app: it opens and downloads the benchmarks. CIS has no benchmark for Fedora here |
| Not yet | BSD, PowerShell remoting between two Windows computers |

The `test` workflow repeats this on all systems for every push to `main` and every pull request, and every week with the newest benchmarks.

## License

The code is under the [MIT License](LICENSE). The benchmarks it downloads are not: they are from the Center for Internet Security, under [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/), and so is the bit of benchmark text in the screenshot. This is not a product of CIS, and CIS does not endorse it.
