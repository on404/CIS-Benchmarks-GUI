# Changelog

## 1.2.1

- **Look for newer benchmarks** also works when GitHub refuses with error 403, which it does after many questions from one office or shared computer. The weekly test on GitHub failed because of this.

## 1.2.0

- **An overview to start on**: the score as a ring that fills while the audit runs, how the score changed over time, what to do next with one button each, and the results by chapter with the first settings that fail.
- **A new list**: the results have colors, each part has a bar with the share of its results, and long titles end in dots.
- "Every recommendation" shows the score of each level, and fixes what fails in each of them.
- The side bar and the levels show the score. Buttons have icons.
- The details of a setting start with its result, how it runs and its level.
- On Windows 11 the title bar has the color of the window.
- Titles of STIG settings are shorter in the list.

## 1.1.0

- The window looks new: a side bar with the benchmarks, rounded controls, and calmer colors in light and dark.
- The map of all settings has its chapters apart, with the number of settings that fail under each. Click a chapter to go there.
- A score says how much of what was tested passes, and how many settings got better or worse since the audit before.
- **Fix what fails**: after an audit, the main button applies only the ready settings that fail. Applying every ready setting is under **More**.
- The list is in parts that fold, such as 5.1. Tick a part to tick everything in it. What passes is gray, so what fails stands out.
- **Settings** has the language, the colors, the folder for reports and the version of the benchmarks in one place.
- The first start asks for the benchmarks on a page of its own.
- **Copy** copies the commands on the screen.
- Settings are in order of their number, also for Windows. Buttons that cannot work on this computer are left out.
- The Mac app holds the version for Intel and the one for Apple silicon.
- A release takes one click on GitHub, and the `test` workflow keeps a picture of the window on each system.

## 1.0.0

The first version in a repo of its own.

- Reads every benchmark in on404/CIS-Benchmarks-Scripts, audits this computer, applies settings and undoes them.
- Downloads the benchmarks when it opens for the first time, and looks for a newer version when you ask. Or it uses a copy you have.
- Tests about 1,100 more settings with the audit steps in the benchmark text.
- Keeps accepted exceptions with their reason, compares audits, schedules them, and audits other computers over SSH or PowerShell remoting.
- `--audit` and `--get-benchmarks` work in a terminal, without a window.
- English, German, Spanish and French.
