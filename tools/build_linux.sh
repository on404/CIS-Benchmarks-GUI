#!/bin/sh
# Build the Linux app so it also starts on older systems, then go through it on a few of them. Needs Docker or Podman.
#
#     sh tools/build_linux.sh         makes dist/CIS-Benchmarks
#
# A Linux program does not start where the C library is older than on the computer that built it. So this builds in AlmaLinux 8,
# which gets updates until 2029: the app starts there and on everything newer, such as Ubuntu 20.04, Debian 11 and RHEL 8.
set -eu
cd "$(dirname "$0")/.."

case "${1:-}" in
build)      # inside the container
    dnf -q -y install python3.12 python3.12-pip python3.12-tkinter binutils
    python3.12 -m venv /tmp/venv
    /tmp/venv/bin/pip install --quiet --disable-pip-version-check -r tools/requirements.txt
    /tmp/venv/bin/python tools/build_app.py
    chown -R "$(stat -c %u:%g tools)" dist build
    ;;
open)       # inside a container: what a desktop has, with colored emoji, and nothing of Python
    if command -v apt-get > /dev/null; then
        apt-get update -qq
        DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-install-recommends xvfb fontconfig fonts-dejavu-core fonts-noto-color-emoji ca-certificates > /dev/null 2>&1
    else
        dnf -q -y install xorg-x11-server-Xvfb fontconfig dejavu-sans-fonts ca-certificates > /dev/null
        dnf -q -y install google-noto-color-emoji-fonts > /dev/null || dnf -q -y install google-noto-emoji-color-fonts > /dev/null
    fi
    Xvfb :99 -screen 0 1440x900x24 > /dev/null 2>&1 &
    sleep 3
    fc-list | grep -i -m1 emoji
    dist/CIS-Benchmarks --get-benchmarks "${BENCHMARKS:-tested}"
    DISPLAY=:99 dist/CIS-Benchmarks --self-test --results /tmp/results
    ;;
*)
    docker=${DOCKER:-docker}
    "$docker" run --rm -v "$PWD:/app" almalinux:8 sh /app/tools/build_linux.sh build
    for system in almalinux:8 ubuntu:20.04 debian:12 fedora:latest; do
        echo "== $system"
        "$docker" run --rm -v "$PWD:/app:ro" -e BENCHMARKS="${BENCHMARKS:-tested}" "$system" sh /app/tools/build_linux.sh open
    done
    ;;
esac
