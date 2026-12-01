#!/usr/bin/env python3
"""Write the O1 attempts / errors / causes into results/o1.json (measurements already there)."""

import json
import os

p = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "results", "o1.json")
d = json.load(open(p))
d["verdict"] = (
    "Not viable on Kiri 0.3.0 as-is: k3s --docker dies (cri-dockerd panic) 15-60 s after the first "
    "pod container. Works with 3 container-level workarounds + a SizeRw-injecting socket shim; then "
    "pods start from Kiri's own store with no transfer."
)
d["attempts"] = [
    {
        "id": "A1",
        "flags": "privileged, docker.sock bind",
        "result": "kubelet fatal at start",
        "error": "validate CRI v1 image API: rpc error: no such file or directory; "
        "Failed to get filesystem info for /var/lib/kiri",
        "cause": "cri-dockerd ImageFsInfo statfs()s the engine's DockerRootDir (/var/lib/kiri) "
        "inside the k3s container, where it does not exist",
        "workaround": "anonymous volume at /var/lib/kiri",
    },
    {
        "id": "A2",
        "flags": "+ -v /var/lib/kiri",
        "result": "node Ready ~6 s; every pod sandbox fails; hostNetwork pod container exits 127; "
        "k3s panics after ~40 s",
        "errors": [
            {
                "error": "networkPlugin cni failed: plugin loopback: failed to Statfs /proc/<pid>/ns/net",
                "cause": "cri-dockerd gets the sandbox's VM PID from docker inspect but runs in the "
                "k3s container's PID namespace",
                "workaround": "--pid=host",
            },
            {
                "error": "pod container Exited (127), no logs",
                "cause": "kubelet bind sources (/var/lib/kubelet/pods/<uid>/etc-hosts, SA volume, "
                "termination-log) exist only in the k3s container's mount ns; Kiri silently "
                "creates empty dirs at those VM paths (/etc/hosts becomes a directory)",
                "workaround": "-v /var/lib/kubelet:/var/lib/kubelet:rshared",
            },
            {
                "error": "panic: nil pointer dereference, cri-dockerd core/stats.go:87 (cstats.startCollect)",
                "cause": "Kiri ignores ?size=1 on GET /containers/{id}/json and /containers/json: "
                "SizeRw/SizeRootFs absent; cri-dockerd does uint64(*containerJSON.SizeRw)",
                "workaround": "socket proxy adding SizeRw:0 (scripts/sizerw_shim.py); "
                "real fix = Kiri returns SizeRw",
            },
            {
                "error": "59 dead k8s_POD_* containers in ~1 min, visible in docker ps -a",
                "cause": "sandbox crash-loop; kubelet keeps dead sandboxes",
            },
        ],
    },
    {
        "id": "B",
        "flags": "+ --pid=host, /var/lib/kubelet rshared",
        "result": "kubelet fatal",
        "error": "Failed to start ContainerManager: cannot enter cgroupv2 /sys/fs/cgroup/kubepods "
        "with domain controllers -- it is in an invalid state",
        "cause": "with --pid=host k3s is not PID 1, so its entrypoint does not move its processes "
        "out of the container's root cgroup before enabling controllers",
        "workaround": "kubelet cgroups-per-qos=false + enforce-node-allocatable= (no QoS cgroups)",
    },
    {
        "id": "B2",
        "flags": "+ cgroups-per-qos=false",
        "result": "node Ready 7.3 s; S pod Running (pod IP 10.88.0.2) 1.3 s after apply, image "
        "'already present on machine'; k3s panics ~14 s after start (SizeRw)",
    },
    {
        "id": "C",
        "flags": "B2 + SizeRw shim in front of docker.sock",
        "result": "stable for the whole series; measurements in podtimes / incr_m_build_then_pod",
        "remaining_defects": [
            {
                "error": "projected ServiceAccount token dir empty in pods",
                "cause": "kubelet tmpfs mounts under /var/lib/kubelet do not propagate to the VM "
                "despite :rshared",
            },
            {
                "error": "kubectl logs: failed to resolve symlinks /var/log/pods/...: lstat /Users: no such file",
                "cause": "Kiri reports LogPath as a macOS path under /Users, not mounted in the k3s "
                "container (kiri-k8s mounts /Users, so likely fixable)",
            },
            {
                "error": "ResolvConfPath is empty (x22)",
                "cause": "Kiri inspect has no ResolvConfPath; cri-dockerd cannot rewrite the "
                "sandbox resolv.conf, so ClusterFirst DNS is not applied",
            },
            {
                "error": "oom-score-adj ignored",
                "cause": "probe: --oom-score-adj 1000 gives /proc/self/oom_score_adj = 0; kubelet "
                "QoS OOM policy not applied",
            },
            {
                "error": "non-fatal: nf_conntrack_max sysctl permission denied; /etc/machine-id "
                "missing; pause image rancher/mirrored-pause:3.10.2 pulled into Kiri's store",
            },
        ],
    },
]
d["delivery_ms"] = 0
d["extra_disk"] = "0 for images (one store); k3s state only"
json.dump(d, open(p, "w"), indent=1)
print("ok", list(d))
