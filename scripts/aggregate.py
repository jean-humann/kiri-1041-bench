#!/usr/bin/env python3
"""rows.jsonl (+ podlat.jsonl, o1.json, sizes.json) -> results.json with medians (n=3)."""

import json
import os
import statistics

R = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "results")
rows = [json.loads(l) for l in open(os.path.join(R, "rows.jsonl"))]


def med(v):
    v = [x for x in v if x is not None]
    return round(statistics.median(v), 1) if v else None


def rng(v):
    v = [x for x in v if x is not None]
    return [min(v), max(v)] if v else None


groups = {}
for r in rows:
    groups.setdefault((r["phase"], r["opt"], r["size"]), []).append(r)

summary = []
for (ph, opt, size), rs in sorted(groups.items()):
    keys = [
        k
        for k in rs[0]
        if k not in ("phase", "opt", "size", "run", "ts", "last_layer")
        and isinstance(rs[0][k], (int, float))
    ]
    s = {"phase": ph, "opt": opt, "size": size, "n": len(rs)}
    for k in keys:
        vals = [r.get(k) for r in rs]
        s[k + "_median"] = med(vals)
        s[k + "_range"] = rng(vals)
    s["load1_values"] = [r["load1"] for r in rs]
    summary.append(s)

out = {
    "generated": __import__("time").strftime("%F %T"),
    "rows": rows,
    "summary": summary,
}
for extra in ("podlat.jsonl",):
    p = os.path.join(R, extra)
    if os.path.exists(p):
        out["podlat"] = [json.loads(l) for l in open(p)]
for extra in ("docker_run.json", "o1.json", "sizes.json", "o3vm.json"):
    p = os.path.join(R, extra)
    if os.path.exists(p):
        out[extra.split(".")[0]] = json.load(open(p))
json.dump(out, open(os.path.join(R, "results.json"), "w"), indent=1)
for s in summary:
    print(
        s["phase"],
        s["opt"],
        s["size"],
        {k: v for k, v in s.items() if k.endswith("_median")},
    )
