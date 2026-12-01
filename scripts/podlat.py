#!/usr/bin/env python3
"""Item 6: pod start latency in kiri-k8s (S image present, imagePullPolicy Never, 10 pods)
vs docker run --rm on Kiri. Usage: python3 -I scripts/podlat.py <kubectl-context> <tag> [n]"""

import json
import os
import statistics
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bench as B

ctx = sys.argv[1] if len(sys.argv) > 1 else "kiri"
tag = sys.argv[2] if len(sys.argv) > 2 else "kiri-k8s"
n = int(sys.argv[3]) if len(sys.argv) > 3 else 10
K = (
    ["kubectl", "--context", ctx]
    if ctx != "o1"
    else [
        "kubectl",
        "--kubeconfig",
        os.environ.get("O1_KUBECONFIG", os.path.join(B.ROOT, "o1-kubeconfig")),
    ]
)
img = os.environ.get("PODLAT_IMG", "bench-s:v0")


def pct(v, p):
    s = sorted(v)
    k = max(1, -(-len(s) * p // 100))
    return s[k - 1]


wall = []
for i in range(1, n + 1):
    name = f"b-lat-{tag}-{i}"
    y = B.pod_yaml(name, img, "Never", "s")
    t0 = time.perf_counter()
    subprocess.run(
        K + ["apply", "-f", "-"], input=y, text=True, check=True, capture_output=True
    )
    subprocess.run(
        K + ["wait", "--for=condition=Ready", f"pod/{name}", "--timeout=120s"],
        check=True,
        capture_output=True,
    )
    ms = (time.perf_counter() - t0) * 1000
    wall.append(ms)
    B.log("podlat", tag, i, round(ms), "load", os.getloadavg()[0])
    subprocess.run(
        K + ["delete", "pod", name, "--grace-period=0", "--force", "--wait=true"],
        capture_output=True,
    )
    time.sleep(1)

# kubectl overhead alone: apply+get of a ConfigMap (no kubelet work)
ovh = []
for i in range(5):
    cm = json.dumps(
        {"apiVersion": "v1", "kind": "ConfigMap", "metadata": {"name": f"b-ovh-{i}"}}
    )
    t0 = time.perf_counter()
    subprocess.run(
        K + ["apply", "-f", "-"], input=cm, text=True, check=True, capture_output=True
    )
    subprocess.run(
        K + ["wait", "--for=create", f"configmap/b-ovh-{i}", "--timeout=10s"],
        check=True,
        capture_output=True,
    )
    ovh.append((time.perf_counter() - t0) * 1000)
    subprocess.run(K + ["delete", "configmap", f"b-ovh-{i}"], capture_output=True)

res = {
    "tag": tag,
    "n": n,
    "wall_ms": [round(x) for x in wall],
    "median_ms": round(statistics.median(wall)),
    "p90_ms": round(pct(wall, 90)),
    "kubectl_overhead_ms": [round(x) for x in ovh],
    "kubectl_overhead_median_ms": round(statistics.median(ovh)),
    "load1": os.getloadavg()[0],
}
print(json.dumps(res))
with open(
    os.path.join(B.ROOT, "results", "podlat.jsonl"), "a"
) as f:
    f.write(json.dumps(res) + "\n")
