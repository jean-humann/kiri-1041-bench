#!/usr/bin/env python3
"""Item 5: O2 with uncompressed layers. skopeo --dest-decompress only applies to dir: destinations
(first attempt pushed gzip; raw size == gz size), so push by hand through the registry API:
docker save -> gunzip each layer (digest = diff_id) -> OCI manifest with layer mediaType
application/vnd.oci.image.layer.v1.tar. Same client also pushes the gzip blobs as-is (reference).
Usage: python3 -I scripts/raw_push.py <size> [n]"""

import gzip
import hashlib
import http.client
import json
import os
import shutil
import sys
import tarfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bench as B

size = sys.argv[1]
n = int(sys.argv[2]) if len(sys.argv) > 2 else 2
img = f"bench-{size}:o2f3"
work = f"/tmp/kb-raw-{size}"
REG = ("127.0.0.1", 5001)


def req(method, url, body=None, headers=None, length=None):
    c = http.client.HTTPConnection(*REG, timeout=600)
    h = dict(headers or {})
    if length is not None:
        h["Content-Length"] = str(length)
    c.request(method, url, body=body, headers=h)
    r = c.getresponse()
    data = r.read()
    c.close()
    return r.status, dict(r.getheaders()), data


def push_blob(repo, digest, path_or_bytes):
    st, _, _ = req("HEAD", f"/v2/{repo}/blobs/{digest}")
    if st == 200:
        return 0
    st, h, _ = req("POST", f"/v2/{repo}/blobs/uploads/")
    assert st == 202, st
    loc = h["Location"]
    if loc.startswith("http"):
        loc = "/" + loc.split("/", 3)[3]
    sep = "&" if "?" in loc else "?"
    if isinstance(path_or_bytes, bytes):
        body, ln = path_or_bytes, len(path_or_bytes)
    else:
        body, ln = open(path_or_bytes, "rb"), os.path.getsize(path_or_bytes)
    st, _, d = req(
        "PUT",
        f"{loc}{sep}digest={digest}",
        body=body,
        headers={"Content-Type": "application/octet-stream"},
        length=ln,
    )
    assert st == 201, (st, d[:200])
    return ln


def prepare():
    """docker save + gunzip each layer; returns (config bytes, [(gz_path, gz_digest, gz_size, raw_path, diff_id, raw_size)])"""
    shutil.rmtree(work, ignore_errors=True)
    os.makedirs(work)
    tar = os.path.join(work, "img.tar")
    t0 = time.perf_counter()
    B.run(B.D + ["save", "-o", tar, img])
    save_ms = (time.perf_counter() - t0) * 1000
    t0 = time.perf_counter()
    with tarfile.open(tar) as tf:
        tf.extractall(os.path.join(work, "x"), filter="data")
    x = os.path.join(work, "x")
    man = json.load(open(os.path.join(x, "manifest.json")))[0]
    cfg = open(os.path.join(x, man["Config"]), "rb").read()
    diff_ids = json.loads(cfg)["rootfs"]["diff_ids"]
    layers = []
    for lp, did in zip(man["Layers"], diff_ids):
        gp = os.path.join(x, lp)
        raw = os.path.join(work, "raw-" + did.split(":")[1])
        h = hashlib.sha256()
        with open(gp, "rb") as f:
            magic = f.read(2)
        if magic == b"\x1f\x8b":
            with gzip.open(gp, "rb") as src, open(raw, "wb") as dst:
                while True:
                    b = src.read(1 << 20)
                    if not b:
                        break
                    h.update(b)
                    dst.write(b)
        else:
            shutil.copy(gp, raw)
            h.update(open(raw, "rb").read())
        assert "sha256:" + h.hexdigest() == did, ("diff_id mismatch", lp)
        gd = "sha256:" + hashlib.sha256(open(gp, "rb").read()).hexdigest()
        layers.append((gp, gd, os.path.getsize(gp), raw, did, os.path.getsize(raw)))
    prep_ms = (time.perf_counter() - t0) * 1000
    return cfg, layers, save_ms, prep_ms


def push(repo, tag, cfg, layers, raw):
    t0 = time.perf_counter()
    cd = "sha256:" + hashlib.sha256(cfg).hexdigest()
    push_blob(repo, cd, cfg)
    ml = []
    for gp, gd, gs, rp, did, rs in layers:
        if raw:
            push_blob(repo, did, rp)
            ml.append(
                {
                    "mediaType": "application/vnd.oci.image.layer.v1.tar",
                    "digest": did,
                    "size": rs,
                }
            )
        else:
            push_blob(repo, gd, gp)
            ml.append(
                {
                    "mediaType": "application/vnd.oci.image.layer.v1.tar+gzip",
                    "digest": gd,
                    "size": gs,
                }
            )
    m = json.dumps(
        {
            "schemaVersion": 2,
            "mediaType": "application/vnd.oci.image.manifest.v1+json",
            "config": {
                "mediaType": "application/vnd.oci.image.config.v1+json",
                "digest": cd,
                "size": len(cfg),
            },
            "layers": ml,
        }
    ).encode()
    st, _, d = req(
        "PUT",
        f"/v2/{repo}/manifests/{tag}",
        body=m,
        headers={"Content-Type": "application/vnd.oci.image.manifest.v1+json"},
        length=len(m),
    )
    assert st == 201, (st, d[:300])
    return (time.perf_counter() - t0) * 1000


cfg, layers, save_ms, prep_ms = prepare()
raw_bytes = sum(l[5] for l in layers)
gz_bytes = sum(l[2] for l in layers)
B.log(
    "raw prep",
    size,
    "save",
    round(save_ms),
    "gunzip+verify",
    round(prep_ms),
    "raw MB",
    raw_bytes >> 20,
    "gz MB",
    gz_bytes >> 20,
)
for i in range(1, n + 1):
    out = {}
    for kind in ("raw", "gz"):
        B.reset_registry()
        B.purge_cluster()
        c0 = B.ctrd_du()
        repo = f"{kind}-bench-{size}"
        out[f"push_{kind}_ms"] = round(push(repo, "o2f3", cfg, layers, kind == "raw"))
        ms, _ = B.timed(B.NODE + ["crictl", "pull", f"localhost:5000/{repo}:o2f3"])
        out[f"pull_{kind}_ms"] = round(ms)
        out[f"registry_{kind}_kib"] = B.reg_du()
        out[f"ctrd_delta_{kind}_kib"] = B.ctrd_du() - c0
    B.row(
        phase="raw_o2_api",
        opt="o2raw",
        size=size,
        run=i,
        save_ms=round(save_ms),
        gunzip_ms=round(prep_ms),
        raw_bytes=raw_bytes,
        gz_bytes=gz_bytes,
        **out,
    )
shutil.rmtree(work, ignore_errors=True)
