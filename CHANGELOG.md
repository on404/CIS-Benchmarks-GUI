# Changelog

## 1.0.0

The first version in a repo of its own.

- Reads every benchmark in on404/CIS-Benchmarks-Scripts, audits this computer, applies settings and undoes them.
- Downloads the benchmarks when it opens for the first time, and looks for a newer version when you ask. Or it uses a copy you have.
- Tests about 1,100 more settings with the audit steps in the benchmark text.
- Keeps accepted exceptions with their reason, compares audits, schedules them, and audits other computers over SSH or PowerShell remoting.
- `--audit` and `--get-benchmarks` work in a terminal, without a window.
- English, German, Spanish and French.
