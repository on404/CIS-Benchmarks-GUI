A window for the CIS benchmarks in [on404/CIS-Benchmarks-Scripts](https://github.com/on404/CIS-Benchmarks-Scripts). No Python needed. The app downloads the benchmarks when it opens for the first time (about 65 MB).

| System | Download | Open |
| --- | --- | --- |
| Windows | `...-Windows.exe` | Open it |
| macOS | `...-macOS.zip` | Unzip it, then open `CIS-Benchmarks.app` |
| Linux | `...-Linux.tar.gz` | Unpack it, then run `./CIS-Benchmarks`. For Ubuntu 20.04, Debian 11, RHEL 8 and newer |

The apps are not signed, so the system warns the first time:

- **Windows:** press **More info**, then **Run anyway**.
- **macOS:** try to open it once, then go to System Settings, Privacy & Security, and press **Open Anyway**.

Check a download: compare it with `SHA256SUMS`, or run `gh attestation verify FILE --repo OWNER/REPO`, which proves that it was built from this repo.

Hardening can lock you out of a computer or break software. Test on a virtual machine with a snapshot first.
