#!/usr/bin/env python3
"""Kiri #1041 bench: O2 (registry) vs O3 (save | ctr import) for S/M/L images.

Run: python3 -I scripts/bench.py <phase> [args]   (from the bundle root)
Every measurement is appended as one JSON line to results/rows.jsonl.
"""

import json
import os
import re
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KIRI = os.path.expanduser("~/.kiri/bin/kiri")
D = ["docker", "--context", "kiri"]
K = ["kubectl", "--context", "kiri"]
NODE = D + ["exec", "kiri-k8s"]
CTRD = "/var/lib/rancher/k3s/agent/containerd"
ROWS = os.path.join(ROOT, "results", "rows.jsonl")
LOG = open(os.path.join(ROOT, "raw", "bench.log"), "a")
CMD = {"s": ["sleep", "3600"], "m": None, "l": None}  # None = image CMD
DIRS = {"s": "img/S", "m": "img/M", "l": "img/L"}
BENCH_RE = re.compile(r"/(raw-|gz-)?bench-[sml][:@]")


def log(*a):
    line = time.strftime("%H:%M:%S ") + " ".join(str(x) for x in a)
    print(line, flush=True)
    LOG.write(line + "\n")
    LOG.flush()


def run(cmd, check=True, input=None, shell=False):
    r = subprocess.run(cmd, capture_output=True, text=True, input=input, shell=shell)
    if check and r.returncode != 0:
        raise RuntimeError(
            f"{cmd!r} rc={r.returncode}\n{r.stdout[-2000:]}\n{r.stderr[-2000:]}"
        )
    return r.stdout


def timed(cmd, shell=False, input=None):
    t0 = time.perf_counter()
    out = run(cmd, shell=shell, input=input)
    return (time.perf_counter() - t0) * 1000.0, out


def load():
    return os.getloadavg()[0]


def row(**kw):
    kw.setdefault("ts", time.strftime("%H:%M:%S"))
    kw.setdefault("load1", round(load(), 2))
    with open(ROWS, "a") as f:
        f.write(json.dumps(kw) + "\n")
    log("ROW", json.dumps(kw))


def du_k(path):
    out = run(NODE + ["du", "-sk", path])
    return int(out.split()[0])


def ctrd_du():
    return du_k(CTRD)


def reg_du():
    out = run(K + ["exec", "bench-registry", "--", "du", "-sk", "/var/lib/registry"])
    return int(out.split()[0])


# ---------------------------------------------------------------- cluster ops
def bench_refs():
    """Every k8s.io ref belonging to a bench image (names and CRI's sha256: ids)."""
    imgs = json.loads(run(NODE + ["crictl", "images", "-o", "json"]))["images"]
    ids, names = set(), set()
    for im in imgs:
        tags = (im.get("repoTags") or []) + (im.get("repoDigests") or [])
        if not tags or all(BENCH_RE.search(t) for t in tags):
            ids.add(im["id"])
            names.update(tags)
    out = run(NODE + ["ctr", "-n", "k8s.io", "images", "ls", "-q"])
    for ref in out.split():
        if BENCH_RE.search(ref):
            names.add(ref)
    return sorted(ids), sorted(names)


def delete_pods():
    run(
        K
        + [
            "delete",
            "pod",
            "-l",
            "bench=1",
            "--grace-period=0",
            "--force",
            "--wait=true",
            "--ignore-not-found",
        ],
        check=False,
    )
    for _ in range(60):
        if not run(K + ["get", "pod", "-l", "bench=1", "-o", "name"]).strip():
            return
        time.sleep(0.5)
    raise RuntimeError("bench pods did not go away")


def kill_bench_runtime():
    """Remove the bench pods' dead containers and sandboxes now (kubelet does it lazily,
    and until then they pin the image's snapshots, so GC can't free them)."""
    for _ in range(60):
        cs = [
            c["id"]
            for c in json.loads(run(NODE + ["crictl", "ps", "-a", "-o", "json"]))[
                "containers"
            ]
            if c["labels"].get("io.kubernetes.pod.name", "").startswith("b-")
        ]
        ps = [
            p["id"]
            for p in json.loads(run(NODE + ["crictl", "pods", "-o", "json"]))["items"]
            if p["metadata"]["name"].startswith("b-")
        ]
        if not cs and not ps:
            return
        if cs:
            run(NODE + ["crictl", "rm", "-f"] + cs, check=False)
        if ps:
            run(NODE + ["crictl", "rmp", "-f"] + ps, check=False)
        time.sleep(0.3)
    raise RuntimeError("bench containers/sandboxes would not go away")


def purge_cluster():
    delete_pods()
    kill_bench_runtime()
    ids, names = bench_refs()
    refs = [n for n in names] + ids
    if refs:
        run(
            NODE + ["ctr", "-n", "k8s.io", "images", "rm", "--sync"] + refs, check=False
        )
    ids2, names2 = bench_refs()
    assert not ids2 and not names2, (ids2, names2)
    # wait for GC to settle (sync rm already waits; guard anyway)
    prev = -1
    for _ in range(20):
        cur = ctrd_du()
        if cur == prev:
            return cur
        prev = cur
        time.sleep(0.5)
    return prev


def reset_registry():
    run(
        K
        + [
            "delete",
            "pod",
            "bench-registry",
            "--grace-period=0",
            "--force",
            "--wait=true",
            "--ignore-not-found",
        ],
        check=False,
    )
    run(K + ["apply", "-f", os.path.join(ROOT, "k8s", "registry.yaml")])
    run(K + ["wait", "--for=condition=Ready", "pod/bench-registry", "--timeout=120s"])
    for _ in range(50):
        r = subprocess.run(
            [
                "curl",
                "-s",
                "-m",
                "2",
                "-o",
                "/dev/null",
                "-w",
                "%{http_code}",
                "http://localhost:5001/v2/",
            ],
            capture_output=True,
            text=True,
        )
        if r.stdout == "200":
            return
        time.sleep(0.2)
    raise RuntimeError("registry not reachable on localhost:5001")


def pod_yaml(name, image, policy, size):
    c = {"name": "c", "image": image, "imagePullPolicy": policy}
    if CMD[size]:
        c["command"] = CMD[size]
    return json.dumps(
        {
            "apiVersion": "v1",
            "kind": "Pod",
            "metadata": {"name": name, "labels": {"bench": "1"}},
            "spec": {"terminationGracePeriodSeconds": 0, "containers": [c]},
        }
    )


def pod_time(name, image, policy, size):
    """kubectl apply -> Ready, wall ms; also pull time from the kubelet event."""
    y = pod_yaml(name, image, policy, size)
    t0 = time.perf_counter()
    run(K + ["apply", "-f", "-"], input=y)
    run(K + ["wait", "--for=condition=Ready", f"pod/{name}", "--timeout=600s"])
    ms = (time.perf_counter() - t0) * 1000.0
    ev = run(
        K
        + [
            "get",
            "events",
            "--field-selector",
            f"involvedObject.name={name}",
            "-o",
            'jsonpath={range .items[*]}{.reason}|{.message}{"\\n"}{end}',
        ]
    )
    pull = None
    m = re.search(r"Successfully pulled image .* in ([0-9.]+)(ms|s) ", ev)
    if m:
        pull = float(m.group(1)) * (1 if m.group(2) == "ms" else 1000)
    return ms, pull


# ------------------------------------------------------------- deliveries
def deliver_o3(img):
    cmd = f"docker --context kiri save {img} | docker --context kiri exec -i kiri-k8s ctr -n k8s.io images import -"
    ms, out = timed(["bash", "-o", "pipefail", "-c", cmd])
    return ms


def deliver_o2(img):
    reg = f"localhost:5001/{img}"
    run(D + ["tag", img, reg])
    ms, out = timed(D + ["push", reg])
    pushed = len(re.findall(r": Pushed", out))
    exist = len(re.findall(r"already exists", out))
    return ms, pushed, exist


def build(size, ver):
    d = os.path.join(ROOT, DIRS[size])
    with open(os.path.join(d, "stamp.txt"), "w") as f:
        f.write(f"{ver} {time.time()}\n")
    ms, out = timed([KIRI, "build", "-q", "-t", f"bench-{size}:{ver}", d])
    layers = json.loads(
        run(
            D
            + [
                "image",
                "inspect",
                "-f",
                "{{json .RootFS.Layers}}",
                f"bench-{size}:{ver}",
            ]
        )
    )
    return ms, layers


# ----------------------------------------------------------------- phases
def phase_first(opt, size, n=3, start=1):
    for i in range(start, start + n):
        ver = f"{opt}f{i}"
        bms, _ = build(size, ver)
        img = f"bench-{size}:{ver}"
        if opt == "o2":
            reset_registry()
        base = purge_cluster()
        l0 = load()
        name = f"b-{opt}-{size}-f{i}"
        if opt == "o3":
            dms = deliver_o3(img)
            extra = {}
            pod_img, pol = img, "Never"
        else:
            dms, pushed, exist = deliver_o2(img)
            extra = {"layers_pushed": pushed, "layers_existing": exist}
            pod_img, pol = f"localhost:5000/{img}", "IfNotPresent"
        pms, pull = pod_time(name, pod_img, pol, size)
        after = ctrd_du()
        if opt == "o2":
            extra["registry_kib"] = reg_du()
        row(
            phase="first",
            opt=opt,
            size=size,
            run=i,
            build_ms=round(bms),
            delivery_ms=round(dms),
            pod_ms=round(pms),
            pull_ms=pull,
            total_ms=round(dms + pms),
            ctrd_base_kib=base,
            ctrd_after_kib=after,
            ctrd_delta_kib=after - base,
            load_start=round(l0, 2),
            **extra,
        )
        delete_pods()


def phase_incr(opt, size, n=3):
    """Assumes the last first-delivery version is present in the cluster (and registry)."""
    for i in range(1, n + 1):
        ver = f"{opt}i{i}"
        bms, layers = build(size, ver)
        img = f"bench-{size}:{ver}"
        before = ctrd_du()
        rb = reg_du() if opt == "o2" else None
        l0 = load()
        name = f"b-{opt}-{size}-i{i}"
        if opt == "o3":
            dms = deliver_o3(img)
            extra = {}
            pod_img, pol = img, "Never"
        else:
            dms, pushed, exist = deliver_o2(img)
            extra = {"layers_pushed": pushed, "layers_existing": exist}
            pod_img, pol = f"localhost:5000/{img}", "IfNotPresent"
        pms, pull = pod_time(name, pod_img, pol, size)
        after = ctrd_du()
        if opt == "o2":
            extra["registry_delta_kib"] = reg_du() - rb
        row(
            phase="incr",
            opt=opt,
            size=size,
            run=i,
            build_ms=round(bms),
            delivery_ms=round(dms),
            pod_ms=round(pms),
            pull_ms=pull,
            total_ms=round(dms + pms),
            ctrd_before_kib=before,
            ctrd_after_kib=after,
            ctrd_delta_kib=after - before,
            last_layer=layers[-1][:19],
            load_start=round(l0, 2),
            **extra,
        )
        delete_pods()


def phase_split_o3(size, n=3):
    """docker save alone (to a file on the Mac), then ctr import alone (from that file)."""
    img = f"bench-{size}:o3f3"
    tar = f"/tmp/kb-split-{size}.tar"
    for i in range(1, n + 1):
        purge_cluster()
        sms, _ = timed(
            [
                "bash",
                "-c",
                f"docker --context kiri save {img} > {tar}",
            ]
        )
        ims, _ = timed(
            [
                "bash",
                "-c",
                f"docker --context kiri exec -i kiri-k8s ctr -n k8s.io images import - < {tar}",
            ]
        )
        # import again with --no-unpack on a purged store: isolates unpack cost
        purge_cluster()
        nms, _ = timed(
            [
                "bash",
                "-c",
                f"docker --context kiri exec -i kiri-k8s ctr -n k8s.io images import --no-unpack - < {tar}",
            ]
        )
        row(
            phase="split_o3",
            opt="o3",
            size=size,
            run=i,
            save_ms=round(sms),
            import_ms=round(ims),
            import_nounpack_ms=round(nms),
            tar_bytes=os.path.getsize(tar),
        )
    os.remove(tar)
    purge_cluster()


def phase_split_o2(size, n=3):
    """push alone, then crictl pull alone (registry empty / cluster purged each time)."""
    img = f"bench-{size}:o2f3"
    for i in range(1, n + 1):
        reset_registry()
        purge_cluster()
        pms, pushed, exist = deliver_o2(img)
        lms, _ = timed(NODE + ["crictl", "pull", f"localhost:5000/{img}"])
        row(
            phase="split_o2",
            opt="o2",
            size=size,
            run=i,
            push_ms=round(pms),
            pull_ms=round(lms),
            layers_pushed=pushed,
        )
    purge_cluster()


def phase_raw_o2(size, n=3):
    """O2 with uncompressed layers: skopeo --dest-decompress from Kiri's daemon to the registry."""
    img = f"bench-{size}:o2f3"
    sock = "unix://" + os.path.expanduser("~/.kiri/run/docker.sock")
    for i in range(1, n + 1):
        reset_registry()
        purge_cluster()
        pms, _ = timed(
            [
                "skopeo",
                "copy",
                "-q",
                "--src-daemon-host",
                sock,
                "--dest-tls-verify=false",
                "--dest-decompress",
                f"docker-daemon:docker.io/library/{img}",
                f"docker://localhost:5001/raw-{img}",
            ]
        )
        lms, _ = timed(NODE + ["crictl", "pull", f"localhost:5000/raw-{img}"])
        rk = reg_du()
        # compressed reference through the same tool
        reset_registry()
        purge_cluster()
        cms, _ = timed(
            [
                "skopeo",
                "copy",
                "-q",
                "--src-daemon-host",
                sock,
                "--dest-tls-verify=false",
                f"docker-daemon:docker.io/library/{img}",
                f"docker://localhost:5001/gz-{img}",
            ]
        )
        gms, _ = timed(NODE + ["crictl", "pull", f"localhost:5000/gz-{img}"])
        row(
            phase="raw_o2",
            opt="o2raw",
            size=size,
            run=i,
            push_raw_ms=round(pms),
            pull_raw_ms=round(lms),
            registry_raw_kib=rk,
            push_gz_skopeo_ms=round(cms),
            pull_gz_ms=round(gms),
            registry_gz_kib=reg_du(),
        )
    purge_cluster()


if __name__ == "__main__":
    ph = sys.argv[1]
    a = sys.argv[2:]
    log("PHASE", ph, a, "load", load())
    if ph == "first":
        phase_first(a[0], a[1], int(a[2]) if len(a) > 2 else 3)
    elif ph == "incr":
        phase_incr(a[0], a[1], int(a[2]) if len(a) > 2 else 3)
    elif ph == "split_o3":
        phase_split_o3(a[0])
    elif ph == "split_o2":
        phase_split_o2(a[0])
    elif ph == "raw_o2":
        phase_raw_o2(a[0], int(a[1]) if len(a) > 1 else 2)
    elif ph == "purge":
        print(purge_cluster())
    elif ph == "refs":
        print(bench_refs())
    log("PHASE done", ph, a)
