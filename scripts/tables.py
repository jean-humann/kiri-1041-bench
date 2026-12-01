#!/usr/bin/env python3
"""results/results.json -> markdown tables for report.md (printed to stdout)."""

import json
import os

R = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "results")
d = json.load(open(os.path.join(R, "results.json")))
S = {(s["phase"], s["opt"], s["size"]): s for s in d["summary"]}
o1 = d["o1"]["podtimes"]["sizes"]
SZ = ("s", "m", "l")
NAME = {"s": "S", "m": "M", "l": "L"}


def sec(ms):
    return (
        "—"
        if ms is None
        else (f"{ms / 1000:.2f} s" if ms < 10000 else f"{ms / 1000:.1f} s")
    )


def rg(s, k):
    r = s.get(k + "_range")
    return "" if not r else f" ({r[0] / 1000:.2f}–{r[1] / 1000:.2f})"


def mib(kib):
    return f"{kib / 1024:.0f} MiB" if kib < 1024 * 1024 else f"{kib / 1048576:.2f} GiB"


print("### Main table (medians of 3; range in brackets; build excluded)\n")
print(
    "| Option | Size | First delivery | Incr. delivery | Pod time (apply→Ready) first / incr | "
    "Total first | Total incr | Extra disk (first) | Extra disk (per incr) |"
)
print("|---|---|---|---|---|---|---|---|---|")
for z in SZ:
    p = o1[z]
    print(
        f"| O1 one store | {NAME[z]} | 0 | 0 | {sec(p['median_ms'])} "
        f"({min(p['pod_ms']) / 1000:.2f}–{max(p['pod_ms']) / 1000:.2f}) / ≈ same | "
        f"{sec(p['median_ms'])} | ≈ {sec(p['median_ms'])} | 0 | 0 |"
    )
for z in SZ:
    f, i = S[("first", "o2", z)], S[("incr", "o2", z)]
    ext = f["registry_kib_median"] + f["ctrd_delta_kib_median"]
    print(
        f"| O2 registry | {NAME[z]} | {sec(f['delivery_ms_median'])}{rg(f, 'delivery_ms')} push "
        f"| {sec(i['delivery_ms_median'])}{rg(i, 'delivery_ms')} push "
        f"| {sec(f['pod_ms_median'])} (pull {sec(f['pull_ms_median'])}) / {sec(i['pod_ms_median'])} "
        f"(pull {sec(i['pull_ms_median'])}) | {sec(f['total_ms_median'])} | {sec(i['total_ms_median'])} "
        f"| {mib(ext)} (reg {mib(f['registry_kib_median'])} + ctrd {mib(f['ctrd_delta_kib_median'])}) "
        f"| {i['registry_delta_kib_median'] + i['ctrd_delta_kib_median']:.0f} KiB |"
    )
for z in SZ:
    f, i = S[("first", "o3", z)], S[("incr", "o3", z)]
    print(
        f"| O3 `kiri k8s load` | {NAME[z]} | {sec(f['delivery_ms_median'])}{rg(f, 'delivery_ms')} "
        f"| {sec(i['delivery_ms_median'])}{rg(i, 'delivery_ms')} "
        f"| {sec(f['pod_ms_median'])} / {sec(i['pod_ms_median'])} | {sec(f['total_ms_median'])} "
        f"| {sec(i['total_ms_median'])} | {mib(f['ctrd_delta_kib_median'])} "
        f"| {i['ctrd_delta_kib_median']:.0f} KiB |"
    )
for z in SZ:
    i = S[("incr", "o3", z)]
    print(
        f"| O4 import every build | {NAME[z]} | = O3 | +{sec(i['delivery_ms_median'])} on **every** build "
        f"| {sec(i['pod_ms_median'])} | = O3 | {sec(i['pod_ms_median'])} at deploy (cost paid at build) "
        f"| = O3 | ≈ {i['ctrd_delta_kib_median']:.0f} KiB per build, never GC'd |"
    )

print("\n### Delivery split (medians of 3)\n")
print(
    "| Size | save → file | ctr import (unpack) | ctr import --no-unpack | tar | push | crictl pull |"
)
print("|---|---|---|---|---|---|---|")
for z in SZ:
    a, b = S[("split_o3", "o3", z)], S[("split_o2", "o2", z)]
    print(
        f"| {NAME[z]} | {sec(a['save_ms_median'])} | {sec(a['import_ms_median'])} "
        f"| {sec(a['import_nounpack_ms_median'])} | {a['tar_bytes_median'] / 1e6:.0f} MB "
        f"| {sec(b['push_ms_median'])} | {sec(b['pull_ms_median'])} |"
    )

print("\n### O2 with uncompressed layers (registry API, medians of 2)\n")
print(
    "| Size | bytes raw / gz | push raw / gz | pull raw / gz | registry raw / gz | containerd Δ raw / gz | prep (save + gunzip) |"
)
print("|---|---|---|---|---|---|---|")
for z in ("m", "l"):
    a = S[("raw_o2_api", "o2raw", z)]
    print(
        f"| {NAME[z]} | {a['raw_bytes_median'] / 1e6:.0f} / {a['gz_bytes_median'] / 1e6:.0f} MB "
        f"| {sec(a['push_raw_ms_median'])} / {sec(a['push_gz_ms_median'])} "
        f"| {sec(a['pull_raw_ms_median'])} / {sec(a['pull_gz_ms_median'])} "
        f"| {mib(a['registry_raw_kib_median'])} / {mib(a['registry_gz_kib_median'])} "
        f"| {mib(a['ctrd_delta_raw_kib_median'])} / {mib(a['ctrd_delta_gz_kib_median'])} "
        f"| {sec(a['save_ms_median'])} + {sec(a['gunzip_ms_median'])} |"
    )

print("\n### Load average (1 min) per series\n")
print("| Series | load1 values |")
print("|---|---|")
for s in d["summary"]:
    print(
        f"| {s['phase']} {s['opt']} {NAME[s['size']]} | {', '.join(str(x) for x in s['load1_values'])} |"
    )
for p in d.get("podlat", []):
    print(f"| podlat {p['tag']} | {p['load1']:.1f} |")
print(f"| docker run ×10 | {d['docker_run']['load1']:.1f} |")
for z in SZ:
    print(f"| O1 pod {NAME[z]} | {o1[z]['load1']:.1f} |")
