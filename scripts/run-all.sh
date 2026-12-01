#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
B="python3 -I scripts/bench.py"
for s in s m l; do
  $B first o3 $s 3
  $B incr  o3 $s 3
  $B first o2 $s 3
  $B incr  o2 $s 3
done
for s in s m l; do $B split_o3 $s; $B split_o2 $s; done
$B raw_o2 m 2
$B raw_o2 l 2
echo ALLDONE
