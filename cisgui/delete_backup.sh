#!/bin/sh
# Started by the app, with sudo or pkexec: delete one backup folder made by --apply. It holds a copy of /etc with the
# password hashes, so it belongs to root and only root can delete it. Anything that is not such a folder stays.
#   delete_backup.sh FOLDER
folder=$1
case "$folder" in /*) ;; *) echo "Not a full path: $folder"; exit 2 ;; esac
case "$folder" in *..*) echo "Not a plain path: $folder"; exit 2 ;; esac
case "$(basename "$folder")" in
    *-backup-[0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9]-[0-9][0-9][0-9][0-9][0-9][0-9]) ;;
    *) echo "This is not a backup folder: $folder"; exit 2 ;;
esac
if [ -L "$folder" ] || [ ! -d "$folder" ]; then echo "This is not a folder: $folder"; exit 2; fi
if [ ! -f "$folder/before.txt" ] || [ ! -f "$folder/roots.txt" ]; then echo "This is not a backup made by --apply: $folder"; exit 2; fi
rm -rf "$folder" || exit 1
echo "Deleted $folder"
