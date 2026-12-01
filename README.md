# Kiri #1041 benchmark: scripts, fixtures and raw results

This bundle has the scripts, image fixtures and raw results behind the #1041 numbers. It compares ways to run an image built in Kiri as a pod in Kiri's Kubernetes. Use it to rerun the same fixtures with the same timing boundaries.

## Setup used

- Kiri 0.3.0, engine 27.5.1. The VM had the default 2 vCPUs and 8.4 GB of memory.
- Kiri's Kubernetes: k3s v1.37.1+k3s1 in the privileged `kiri-k8s` container, containerd v2.3.4-k3s1. The kubectl context is `kiri`.
- macOS 27.3 on an Apple M3 Pro, 2026-11-30.
- The Mac was busy with other work. The 1-minute load average is logged on every row (`load1`, `load_start`). It was 5–7 during the main series and higher during the split, raw and pod latency runs.

## The options compared

- **O1, one store:** k3s with `--docker` (cri-dockerd) uses Kiri's own image store, so nothing is delivered. It does not work on Kiri 0.3.0 as-is; `results/o1.json` has the attempts, the workarounds and the verdict.
- **O2, a registry in the cluster:** a `registry:2.8.3` pod with hostNetwork on :5000, plus a LoadBalancer service on :5001. The image is pushed to `localhost:5001/IMG`, and the pod pulls `localhost:5000/IMG` with `imagePullPolicy: IfNotPresent`.
- **O3, save and import:** `docker --context kiri save IMG | docker --context kiri exec -i kiri-k8s ctr -n k8s.io images import -`. The pod uses `imagePullPolicy: Never`.
- **O4, import at every build:** not run separately. Its cost is O3's rebuild delivery, paid on every build instead of at deploy.

## Images (`img/`)

| Image | Base | Content | Size |
|---|---|---|---|
| S | `alpine:3.21` | 2 MiB random file `static.bin` | 6 MB, 3 layers |
| M | `node:22-slim` | `npm ci` of a small Express app | 344 MB, 124 MB gzipped, 10 layers |
| L | `python:3.12` | numpy 2.2.1, pandas 2.2.3, scipy 1.15.1 | 1.46 GB, 494 MB gzipped, 9 layers |

The last layer of each image is `stamp.txt`. Every build writes `"<tag> <unix time>"` into it, so a rebuild changes only that layer. A rebuild adds about 90 KiB to the registry (88–92 KiB measured) and 88–140 KiB to containerd.

`img/S/static.bin` is not included because it is 2 MiB of random bytes. Create it before you build:

```sh
head -c 2097152 /dev/urandom > img/S/static.bin
```

## Timing boundaries

All times are wall clock in ms, from `time.perf_counter()` around a subprocess. See `scripts/bench.py`.

**Outside every timer:**

- the build: `kiri build -q -t bench-<size>:<tag> img/<S|M|L>`. Its time is logged as `build_ms` but is not part of any total;
- the registry reset (O2): the registry pod is deleted and recreated empty, and the scripts wait until `/v2/` answers;
- the cluster purge: delete the bench pods, `crictl rm`/`rmp` their containers and sandboxes, `ctr images rm --sync` every bench image, then wait until containerd's disk use stops changing;
- `docker tag` before a push (O2);
- the disk measures (`du -sk`), the read of the kubelet events, and pod deletion.

**Inside the timers:**

- `delivery_ms`:
  - O3: the whole `save | ctr import` pipe, run as `bash -o pipefail -c`;
  - O2: `docker push localhost:5001/IMG` only.
- `pod_ms`: from just before `kubectl apply -f -` to just after `kubectl wait --for=condition=Ready pod/<name>` returns. It includes the start of two kubectl processes; `podlat.py` measures that overhead.
- `pull_ms` (O2): the time from the kubelet event "Successfully pulled image … in X". It is part of `pod_ms`, not added to it.
- `total_ms = delivery_ms + pod_ms`.

**Phases:**

- `first`: first delivery. Before each run, containerd holds no bench image and, for O2, the registry is empty.
- `incr`: rebuild delivery. A new `stamp.txt` is built and delivered while the previous version is still in containerd and the registry. There is no purge between runs.
- `split_o3`: `docker save` to a file alone, then `ctr import` from that file alone. After another purge, `ctr import --no-unpack` is timed too, to separate the unpack cost.
- `split_o2`: `docker push` alone, then `crictl pull` inside the node alone.
- `raw_o2`: an attempt at O2 with uncompressed layers through `skopeo copy --dest-decompress`. **It is not valid:** that flag only applies to `dir:` destinations, so skopeo pushed gzip. It is kept for completeness.
- `raw_o2_api` (`raw_push.py`): O2 with uncompressed layers done right. It runs `docker save`, gunzips each layer, and pushes through the registry API with OCI `layer.v1.tar` layers. The same client also pushes the gzip layers as a reference.

The pod is `sleep 3600` for S; M and L run the image's own CMD.

**Disk:**

- `ctrd_*_kib`: `du -sk /var/lib/rancher/k3s/agent/containerd` in `kiri-k8s`;
- `registry_kib` and `registry_delta_kib`: `du -sk /var/lib/registry` in the registry pod.

## Medians

Each (phase, option, size) ran 3 times; `raw_o2` and `raw_o2_api` ran 2 times. The tables report the median (`statistics.median`), with the minimum and maximum in brackets. `aggregate.py` computes them and `tables.py` prints them.

## Scripts

| Script | What it does |
|---|---|
| `scripts/bench.py` | The O2/O3 harness. Phases: `first`, `incr`, `split_o3`, `split_o2`, `raw_o2`, plus `purge` and `refs` as helpers. Appends one JSON row per run to `results/rows.jsonl` and logs to `raw/bench.log`. |
| `scripts/run-all.sh` | The full series. For each size: `first` and `incr` for O3, then for O2, 3 runs each. Then `split_o3` and `split_o2` for each size, then `raw_o2` for M and L (2 runs). |
| `scripts/show.sh` | Prints the ROW lines from `raw/run-all.out` in short form. |
| `scripts/raw_push.py` | O2 with uncompressed layers through the registry API (`raw_o2_api` rows). |
| `scripts/podlat.py` | Pod start latency: 10 S pods with `Never`, apply to Ready, plus kubectl's own overhead (a ConfigMap apply and `wait --for=create`, 5 times). Appends to `results/podlat.jsonl`. |
| `scripts/o1-probe.sh` | O1 step 1: checks which Docker API features cri-dockerd needs from Kiri's engine. |
| `scripts/o1-variantB.sh` | Starts k3s `--docker` in a container on Kiri's engine, with the container-level workarounds, and starts one pod. |
| `scripts/o1-variantC.sh` | Variant B plus `sizerw_shim.py` in front of the Docker socket. This is the variant that works. |
| `scripts/sizerw_shim.py` | A socket proxy that adds `SizeRw`/`SizeRootFs` to container inspect replies. Kiri 0.3.0 ignores `?size=1`, and cri-dockerd panics on the missing field. |
| `scripts/o1-podtimes.py` | O1 pod times (apply to Ready) for S, M and L, 3 runs each, written into `results/o1.json`. |
| `scripts/o1-summary.py` | Writes the O1 attempts, errors and verdict into `results/o1.json`. |
| `scripts/aggregate.py` | Reads `rows.jsonl`, `podlat.jsonl`, `o1.json`, `sizes.json` and `docker_run.json`, and writes medians and ranges to `results/results.json`. |
| `scripts/tables.py` | Prints the markdown tables in `results/tables.md` from `results/results.json`. |

`k8s/registry.yaml` is the O2 registry pod and service. `k8s/o1-pod-hn.json` is an O1 test pod (host network, S image, `Never`).

## How to run

Prerequisites: Kiri with its Kubernetes running, so that `kubectl --context kiri get nodes` works; `docker` with a `kiri` context; Kiri at its default paths (`~/.kiri/bin/kiri`, `~/.kiri/run/docker.sock`); Python 3 (3.13 was used); bash; curl. `raw_o2` also needs `skopeo`. The O1 scripts use `date +%s.%N`, which needs GNU date.

From the bundle root:

```sh
head -c 2097152 /dev/urandom > img/S/static.bin
for i in alpine:3.21 node:22-slim python:3.12 registry:2.8.3; do docker --context kiri pull "$i"; done

python3 -I scripts/bench.py first o3 s 3     # one series: phase, option, size, runs
python3 -I scripts/bench.py incr o3 s 3      # needs the image from the series above
scripts/run-all.sh > raw/run-all.out 2>&1    # or the whole series (11 minutes here)

python3 -I scripts/raw_push.py m 2
python3 -I scripts/podlat.py kiri kiri-k8s 10
python3 -I scripts/aggregate.py
python3 -I scripts/tables.py
```

The scripts append to the files in `results/` and `raw/`. To start from empty results, move those files away first.

O1: run `scripts/o1-variantC.sh`. It writes the O1 cluster's kubeconfig to `o1-kubeconfig` in the bundle root; set `O1_KUBECONFIG` to put it elsewhere. Then run `python3 -I scripts/o1-podtimes.py`. Remove the `kb-o1-*` containers and the kubeconfig afterwards.

The scripts create pods named `b-*`, images tagged `bench-<size>:*`, and files `/tmp/kb-*` on the Mac. `purge` removes the bench images from containerd.

## Files in `results/` and `raw/`

- `results/rows.jsonl`: every O2/O3 run, one JSON object per line. This is the main raw data.
- `results/discarded-run1-not-cold.jsonl`: the first S series, thrown away: the purge had left the base layers in containerd, so its runs 2 and 3 were not cold.
- `results/smoke.jsonl`, `results/smoke2.jsonl`: trial runs of the harness, not used in the tables.
- `results/podlat.jsonl`: pod latency, Kiri's Kubernetes (`kiri-k8s`) and O1 (`o1-docker`).
- `results/docker_run_rm.json`, `results/docker_run_d.json`: hyperfine, 10 runs each of `docker --context kiri run --rm bench-s:v0 true` and `run -d … sleep 60`. `results/docker_run.json` has the same runs in short form (ms, median, p90), with the load average.
- `results/o1.json`: the O1 attempts, pod times and verdict. `results/sizes.json`: image sizes and Kiri's storage status.
- `results/results.json`, `results/tables.md`: the aggregated medians and tables.
- `raw/bench.log`, `raw/run-all.out`: the logs of the main series.
- `raw/*.txt`: the console output of each step, numbered in the order it ran.

The pod latency and `docker run` runs were taken at a load average of 16–29, so compare them with each other, not with the main series.
