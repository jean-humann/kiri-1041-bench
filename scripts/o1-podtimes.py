#!/usr/bin/env python3
"""O1 (k3s --docker + SizeRw shim): pod time (apply -> Ready) for S/M/L with imagePullPolicy Never,
image taken straight from Kiri's store (delivery = 0). 3 runs per size, v0 then o3f3/o2f3 tags so
each run uses an image never started by this kubelet. Appends to results/o1.json."""

import json
import os
import statistics
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bench as B

KC = os.environ.get("O1_KUBECONFIG", os.path.join(B.ROOT, "o1-kubeconfig"))
K = ["kubectl", "--kubeconfig", KC]
res = {"sizes": {}}
for size in ("s", "m", "l"):
    runs = []
    for i, tag in enumerate(("v0", "o3f3", "o2f3"), 1):
        name = f"b-o1-{size}-{i}"
        img = f"bench-{size}:{tag}"
        y = B.pod_yaml(name, img, "Never", size)
        t0 = time.perf_counter()
        subprocess.run(
            K + ["apply", "-f", "-"],
            input=y,
            text=True,
            check=True,
            capture_output=True,
        )
        subprocess.run(
            K + ["wait", "--for=condition=Ready", f"pod/{name}", "--timeout=180s"],
            check=True,
            capture_output=True,
        )
        ms = round((time.perf_counter() - t0) * 1000)
        runs.append(ms)
        B.log("o1 pod", size, img, ms, "load", os.getloadavg()[0])
        subprocess.run(
            K + ["delete", "pod", name, "--grace-period=0", "--force", "--wait=true"],
            capture_output=True,
        )
        time.sleep(1)
    res["sizes"][size] = {
        "pod_ms": runs,
        "median_ms": statistics.median(runs),
        "load1": os.getloadavg()[0],
    }
print(json.dumps(res))
p = os.path.join(B.ROOT, "results", "o1.json")
old = json.load(open(p)) if os.path.exists(p) else {}
old["podtimes"] = res
json.dump(old, open(p, "w"), indent=1)
