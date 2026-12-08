#!/bin/bash
# tincheck.sh -- mechanical .tin rules from ~/3k/CHECKER.md (rules 1, 2, 9, 16, 19, 20).
#
# RULE 1: a #NOP line ends at the FIRST ';' and everything after it executes
#         as a game command. Every added #NOP line must end in ';' and contain
#         no other ';'. Checked on ADDED lines only: 19 legacy files predate
#         the rule and are grandfathered until touched.
# RULE 2: brace balance must match per changed .tin file.
# RULE 9: chars/cable/*.tin must be LF, not CRLF.
# RULE 16: added #gag lines must not contain %w or %d (silent no-match in #gag).
# RULE 19: added `#unvar name {}` lines are silent no-ops; use bare `#unvar name`.
# RULE 20: added `#math ... @max{a;b}` lines silently evaluate to 0; clamp with #if.
#
# Usage (run from the repo root; the script cds there itself):
#   tools/tincheck.sh --staged        check staged changes (pre-commit gate)
#   tools/tincheck.sh --diff <ref>    check worktree vs <ref> (checker input)
#   tools/tincheck.sh file.tin ...    whole files, rules 2+9 only
#
# Output: one line per rule:  RULE n | OK   or   RULE n | FINDING | detail
# Exit:   0 clean, 1 findings, 2 usage error.
#
# UPDATE PROTOCOL (add a lesson learned):
# - Mechanically detectable lesson: add a check here with the next free RULE
#   number AND a matching "script-owned" line in ~/3k/CHECKER.md.
# - Judgment-only lesson: add a RULE line to ~/3k/CHECKER.md only.
# - Rule numbers are append-only, never reused or renumbered. Keep this script
#   and ~/3k/CHECKER.md in sync.
set -u

cd "$(git rev-parse --show-toplevel 2>/dev/null)" || { echo "tincheck: not in a git repo"; exit 2; }

mode=""
ref=""
files=""
fail=0

case "${1:-}" in
  --staged)
    mode=staged
    files=$(git diff --cached --name-only --diff-filter=ACM | grep '\.tin$' || true)
    ;;
  --diff)
    [ -n "${2:-}" ] || { echo "usage: tools/tincheck.sh --diff <ref>"; exit 2; }
    mode=diff
    ref="$2"
    files=$(git diff "$ref" --name-only --diff-filter=ACM | grep '\.tin$' || true)
    ;;
  "")
    echo "usage: tools/tincheck.sh --staged | --diff <ref> | file.tin ..."; exit 2
    ;;
  *)
    mode=files
    files=$(printf '%s\n' "$@" | grep '\.tin$' || true)
    ;;
esac

if [ "$mode" != files ] && [ -z "$files" ]; then
  echo "tincheck: no .tin changes"
  exit 0
fi

finding() { echo "RULE $1 | FINDING | $2"; fail=1; }

# RULE 1 -- added #NOP lines: must end in ';', interior ';' = leaked command.
if [ "$mode" != files ]; then
  bad1=""
  for f in $files; do
    if [ "$mode" = staged ]; then
      added=$(git diff --cached -U0 -- "$f" | grep -E '^\+[[:space:]]*#NOP' | sed 's/^+//' || true)
    else
      added=$(git diff "$ref" -U0 -- "$f" | grep -E '^\+[[:space:]]*#NOP' | sed 's/^+//' || true)
    fi
    while IFS= read -r line; do
      [ -n "$line" ] || continue
      t=$(printf '%s' "$line" | sed 's/[[:space:]]*$//')
      if [[ "$t" != *\; ]]; then
        bad1+="$f: $line"$'\n'
      elif [[ "${t%\;}" == *\;* ]]; then
        # ends in ';': strip it, any remaining ';' is interior
        bad1+="$f: $line"$'\n'
      fi
    done <<< "$added"
  done
  if [ -n "$bad1" ]; then
    finding 1 "$(printf '%s' "$bad1" | sed '/^$/d' | head -5 | tr '\n' ' ')"
  else
    echo "RULE 1 | OK"
  fi
else
  echo "RULE 1 | SKIPPED | file mode has no diff context"
fi

# RULE 2 -- brace balance per changed file.
rule2=1
for f in $files; do
  [ -f "$f" ] || continue
  counts=$(awk '{o+=gsub(/{/,"x");c+=gsub(/}/,"y")}END{print o,c}' "$f")
  set -- $counts
  if [ "$1" != "$2" ]; then
    finding 2 "$f braces $1/$2"
    rule2=0
  fi
done
[ "$rule2" = 1 ] && echo "RULE 2 | OK"

# RULE 9 -- chars/cable/*.tin must be LF.
rule9=1
for f in $files; do
  [ -f "$f" ] || continue
  case "$f" in
    *chars/cable/*.tin)
      if grep -q $'\r' "$f"; then
        finding 9 "$f contains CR (chars/cable files are LF)"
        rule9=0
      fi
      ;;
  esac
done
[ "$rule9" = 1 ] && echo "RULE 9 | OK"

# RULE 16 -- added #gag lines must not use %w or %d: those wildcard forms silently
#            never fire in #gag (2.02.61, rig probed 2026-12-04); %* forms only.
if [ "$mode" != files ]; then
  bad16=""
  for f in $files; do
    if [ "$mode" = staged ]; then
      added=$(git diff --cached -U0 -- "$f" | grep -E '^\+[[:space:]]*#gag' || true)
    else
      added=$(git diff "$ref" -U0 -- "$f" | grep -E '^\+[[:space:]]*#gag' || true)
    fi
    while IFS= read -r line; do
      [ -n "$line" ] || continue
      if printf '%s' "$line" | grep -qE '%[wd]'; then
        bad16+="$f: ${line#+}"$'\n'
      fi
    done <<< "$added"
  done
  if [ -n "$bad16" ]; then
    finding 16 "$(printf '%s' "$bad16" | sed '/^$/d' | head -5 | tr '\n' ' ')"
  else
    echo "RULE 16 | OK"
  fi
else
  echo "RULE 16 | SKIPPED | file mode has no diff context"
fi

# RULE 19 -- `#unvar name {}` is a SILENT NO-OP (2.02.61, rig probed 2026-12-06):
#            the var keeps its value. Only bare `#unvar name` unsets. Flag added
#            #unvar lines that carry a {} argument.
if [ "$mode" != files ]; then
  bad19=""
  for f in $files; do
    if [ "$mode" = staged ]; then
      added=$(git diff --cached -U0 -- "$f" | grep -E '^\+[[:space:]]*#unvar' || true)
    else
      added=$(git diff "$ref" -U0 -- "$f" | grep -E '^\+[[:space:]]*#unvar' || true)
    fi
    while IFS= read -r line; do
      [ -n "$line" ] || continue
      if printf '%s' "$line" | grep -qE '#unvar[^;]*\{\}'; then
        bad19+="$f: ${line#+}"$'\n'
      fi
    done <<< "$added"
  done
  if [ -n "$bad19" ]; then
    finding 19 "$(printf '%s' "$bad19" | sed '/^$/d' | head -5 | tr '\n' ' ')"
  else
    echo "RULE 19 | OK"
  fi
else
  echo "RULE 19 | SKIPPED | file mode has no diff context"
fi

# RULE 20 -- @max{a;b} inside #math silently evaluates to 0 on 2.02.61 (rig probed
#            2026-12-07, every target/brace form). Flag added #math lines that use it;
#            clamp with #if instead.
if [ "$mode" != files ]; then
  bad20=""
  for f in $files; do
    if [ "$mode" = staged ]; then
      added=$(git diff --cached -U0 -- "$f" | grep -E '^\+.*#math.*@max\{' || true)
    else
      added=$(git diff "$ref" -U0 -- "$f" | grep -E '^\+.*#math.*@max\{' || true)
    fi
    while IFS= read -r line; do
      [ -n "$line" ] || continue
      bad20+="$f: ${line#+}"$'\n'
    done <<< "$added"
  done
  if [ -n "$bad20" ]; then
    finding 20 "$(printf '%s' "$bad20" | sed '/^$/d' | head -5 | tr '\n' ' ')"
  else
    echo "RULE 20 | OK"
  fi
else
  echo "RULE 20 | SKIPPED | file mode has no diff context"
fi

exit $fail
