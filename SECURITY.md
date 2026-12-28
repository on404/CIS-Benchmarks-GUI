# Security policy

This app runs scripts as administrator, so a mistake in it can do harm. Please report these privately, with **Report a vulnerability** in the Security tab of this repo. When that button is not there, open an issue that only asks for a private way to talk, without what you found:

- a way to make the app run something other than what it shows
- a download that is accepted when it should not be, or that writes outside its folder
- a problem with passwords, backups or undo
- anything another user on the same computer can use to get more rights

Include your system, the version (`python3 cis_gui.py --version`) and what happened.

A harmful or wrong script belongs in the [security policy of the benchmarks repo](https://github.com/on404/CIS-Benchmarks-Scripts/security/policy).

## What the app checks

- Each downloaded file has a fingerprint (SHA-256) in a list that the download writes. The app compares a script with it just before the script runs, and also the benchmark text that the extra tests come from.
- For the versions this app was tested with, the fingerprint of that list is in the code of the app (`cisgui/trust.py`). So the download has to be exactly what was tested, and the list cannot be changed afterwards.
- A newer version, or a folder of your own, is not one that was tested. For a newer version the app notices changes after the download. A folder of your own is not checked.

This finds a damaged download and a script that something changed on the disk. It does not stop someone who can already change files in your account, because they can change the app too. For that, install the app where only an administrator can write.

Reports are read on a best-effort basis: this is a volunteer project.
