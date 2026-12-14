#!/bin/bash
# bulk render: every config in parallel.  usage: run_all.sh DIR cfg1.json cfg2.json ...
D=$1; shift
for c in "$@"; do python3 "$(dirname "$0")/render.py" "$D/$c" > "$D/out/$c.log" 2>&1 & done
wait; echo ALLDONE > "$D/out/done.txt"
