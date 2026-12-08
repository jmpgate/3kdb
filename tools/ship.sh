#!/bin/bash
# Ship the committed `cable` branch: gate -> GitHub backup -> game box, then verify all three tips match.
# Run from gate (analysis/mud-cable) after committing. Never commits, never touches the game box tree except ff-only.
# Usage: tools/ship.sh [--check]   (--check only compares the three tips)
set -u
cd "$(git rev-parse --show-toplevel)" || exit 1
check_only=0; [ "${1:-}" = "--check" ] && check_only=1
[ "$(git branch --show-current)" = "cable" ] || { echo "not on cable"; exit 1; }
tips() {
    gate=$(git rev-parse HEAD)
    hub=$(git ls-remote backup cable 2>/dev/null | cut -f1)
    box=$(ssh 3k 'cd ~/mud && git rev-parse HEAD' 2>/dev/null)
    echo "gate  $gate"; echo "hub   $hub"; echo "box   $box"
    [ "$gate" = "$hub" ] && [ "$gate" = "$box" ]
}
if [ $check_only = 0 ]; then
    git diff --quiet HEAD || { echo "gate has uncommitted tracked changes, commit first"; exit 1; }
    boxdirty=$(ssh 3k 'cd ~/mud && git status --porcelain --untracked-files=no')
    [ -z "$boxdirty" ] || { echo "game box tree has uncommitted tracked changes:"; echo "$boxdirty"; exit 1; }
    git -c credential.interactive=false push backup cable || exit 1
    git push 3k:mud cable:cable-gate || exit 1
    ssh 3k 'cd ~/mud && git merge --ff-only cable-gate && git branch -d cable-gate' || { echo "ff-only failed: box has commits gate lacks, fix before shipping"; exit 1; }
fi
if tips; then echo "IN SYNC"; else echo "OUT OF SYNC"; exit 1; fi
