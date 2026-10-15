#!/bin/bash
# Save a character's 3Kingdoms password where the tt++ login can read it.
#   tools/setpass.sh cable              asks for cable's password
#   tools/setpass.sh --same cable ix    asks once and saves the same password for both
# The password is typed at a hidden prompt (it is not shown, not in your shell history, not on the command line).
# It is written to chars/<name>/private/password with permissions 600, in a folder only you can open (700).
# That folder is in .gitignore (chars/*/private), so git never sees it.
set -u
umask 077
cd "$(dirname "$0")/.." || exit 1
same=0
if [ "${1:-}" = "--same" ]; then same=1; shift; fi
[ $# -ge 1 ] || { echo "usage: tools/setpass.sh [--same] <character> [<character> ...]"; exit 1; }
pw=""
for name in "$@"; do
  case "$name" in *[!a-z0-9_]*|"") echo "skip '$name': use the lowercase character name"; continue;; esac
  [ -d "chars/$name" ] || { echo "skip '$name': there is no chars/$name folder"; continue; }
  if [ "$same" -eq 0 ] || [ -z "$pw" ]; then
    read -r -s -p "3Kingdoms password for $name: " pw; echo
    read -r -s -p "again to confirm: " pw2; echo
    [ "$pw" = "$pw2" ] || { echo "they did not match, nothing saved for $name"; pw=""; continue; }
    [ -n "$pw" ] || { echo "empty, nothing saved for $name"; continue; }
  fi
  mkdir -p "chars/$name/private" && chmod 700 "chars/$name/private"
  printf '%s\n' "$pw" > "chars/$name/private/password" && chmod 600 "chars/$name/private/password"
  echo "saved chars/$name/private/password ($(stat -c %a "chars/$name/private/password"))"
done
unset pw pw2
