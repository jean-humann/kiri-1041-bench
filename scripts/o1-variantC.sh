#!/usr/bin/env bash
# O1 variant B: k3s --docker with host PID ns (CNI can reach /proc/<pid>/ns/net) and /var/lib/kubelet shared rshared with the VM
set -u
R="$(cd "$(dirname "$0")/.." && pwd)"; D="docker --context kiri"; KC="${O1_KUBECONFIG:-$R/o1-kubeconfig}"
$D volume create kb-o1-shim >/dev/null; $D run -d --name kb-o1-shim -v /var/run/docker.sock:/var/run/docker.sock -v kb-o1-shim:/shim -v $R/scripts/sizerw_shim.py:/p.py:ro python:3.12 python -u /p.py >/dev/null; sleep 2; $D logs kb-o1-shim
echo "== start $(date +%T) load $(sysctl -n vm.loadavg)"
$D run -d --name kb-o1-k3s --privileged --pid=host \
  -v kb-o1-shim:/var/run -v /var/lib/kiri -v /var/lib/kubelet:/var/lib/kubelet:rshared \
  -p 127.0.0.1:6551:6551 rancher/k3s:v1.37.1-k3s1 server --docker --https-listen-port 6551 \
  --disable traefik --disable servicelb --disable metrics-server --disable coredns --disable local-storage --disable-helm-controller \
  --tls-san 127.0.0.1 --write-kubeconfig-mode 644 --node-name kb-o1 --cluster-cidr 10.88.0.0/16 --service-cidr 10.89.0.0/16 \
  --kubelet-arg=cgroups-per-qos=false --kubelet-arg=enforce-node-allocatable= --kubelet-arg=image-gc-high-threshold=100 --kubelet-arg=image-gc-low-threshold=99 \
  '--kubelet-arg=eviction-hard=memory.available<1Mi,nodefs.available<1%,nodefs.inodesFree<1%,imagefs.available<1%,imagefs.inodesFree<1%' || exit 1
t0=$(date +%s.%N)
for i in $(seq 1 60); do
  s=$($D inspect -f '{{.State.Status}}' kb-o1-k3s); [ "$s" != running ] && { echo "k3s state $s"; exit 2; }
  $D exec kb-o1-k3s kubectl get node kb-o1 --no-headers 2>/dev/null | grep -q ' Ready' && break; sleep 1; done
echo "node Ready after $(echo "$(date +%s.%N) - $t0" | bc) s"
umask 077; $D exec kb-o1-k3s cat /etc/rancher/k3s/k3s.yaml | sed 's#https://127.0.0.1:[0-9]*#https://127.0.0.1:6551#' > $KC
for i in $(seq 1 30); do kubectl --kubeconfig $KC get sa default >/dev/null 2>&1 && break; sleep 1; done
cat > /tmp/kb-o1-pod.json <<'J'
{"apiVersion":"v1","kind":"Pod","metadata":{"name":"b-o1-s","labels":{"bench":"1"}},
 "spec":{"terminationGracePeriodSeconds":0,"containers":[{"name":"c","image":"bench-s:v0","imagePullPolicy":"Never","command":["sleep","3600"]}]}}
J
a=$(date +%s.%N); kubectl --kubeconfig $KC apply -f /tmp/kb-o1-pod.json
kubectl --kubeconfig $KC wait --for=condition=Ready pod/b-o1-s --timeout=30s; echo "pod wait rc=$? after $(echo "$(date +%s.%N) - $a" | bc) s"
kubectl --kubeconfig $KC get pod b-o1-s -o wide
kubectl --kubeconfig $KC get events --field-selector involvedObject.name=b-o1-s -o jsonpath='{range .items[*]}{.reason}|{.message}{"\n"}{end}' | cut -c1-400
kubectl --kubeconfig $KC exec b-o1-s -- sh -c 'ls /var/run/secrets/kubernetes.io/serviceaccount; head -3 /etc/hosts; ip -o -4 addr' 2>&1 | head -8
echo "== k3s state $($D inspect -f '{{.State.Status}} {{.State.ExitCode}}' kb-o1-k3s) $(date +%T)"
