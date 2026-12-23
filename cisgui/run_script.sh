#!/bin/sh
# Started by the app (runner.py), with sudo or pkexec when a script needs root.
#   run_script.sh FOLDER COMMAND [ARGUMENT...]
# Runs the command in FOLDER, where it writes its report, log and backup. A normal user cannot stop a program
# that runs as root, so the app sends the word "stop" on standard input. When the app is closed, standard input
# ends, and that also stops the command. The scripts catch this, and write their list for --undo first.
cd "$1" || exit 1
shift
exec 3<&0
"$@" < /dev/null 3<&- &
child=$!
(
    while IFS= read -r line <&3; do
        [ "$line" != stop ] || break
    done
    kill -TERM "$child" 2>/dev/null
) < /dev/null > /dev/null 2>&1 &
watcher=$!
wait "$child"
code=$?
kill "$watcher" 2>/dev/null
exit "$code"
