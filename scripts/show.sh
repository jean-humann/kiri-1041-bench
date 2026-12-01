#!/bin/sh
cd "$(dirname "$0")/.."
grep ROW raw/run-all.out | python3 -c '
import sys,json
for l in sys.stdin:
    r=json.loads(l.split("ROW ",1)[1])
    if r["phase"] in ("first","incr"): print(r["ts"],r["phase"],r["opt"],r["size"],r["run"],"deliv",r.get("delivery_ms"),"pod",r.get("pod_ms"),"pull",r.get("pull_ms"),"dKiB",r.get("ctrd_delta_kib"),"load",r["load1"],"pushed",r.get("layers_pushed"), "reg", r.get("registry_kib", r.get("registry_delta_kib")))
    else: print(r)'
grep PHASE raw/run-all.out | tail -1
