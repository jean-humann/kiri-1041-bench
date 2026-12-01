#!/usr/bin/env bash
# O1 stage A: does Kiri's engine accept what cri-dockerd asks of it?
# Every container here is named kb-o1-*; removed at the end of the script.
set -u
D="docker --context kiri"
I=alpine:3.21
p() { local name="$1"; shift; local out rc; out=$("$@" 2>&1); rc=$?; printf '%-28s rc=%s %s\n' "$name" "$rc" "$(echo "$out" | tr '\n' ' ' | cut -c1-220)"; }
echo "== $(date +%T) load $(sysctl -n vm.loadavg)"
$D run -d --name kb-o1-sb $I sleep 600 >/dev/null
p "state.pid"            $D inspect -f '{{.State.Pid}}' kb-o1-sb
p "net=container:"       $D run --rm --network container:kb-o1-sb $I ip -o addr
p "ipc=container:"       $D run --rm --ipc container:kb-o1-sb $I true
p "pid=container:"       $D run --rm --pid container:kb-o1-sb $I ps
p "ipc=shareable"        $D run --rm --ipc shareable $I true
p "net=none"             $D run --rm --network none $I true
p "cgroup-parent"        $D run --rm --cgroup-parent /kubepods/besteffort/podtest $I cat /proc/self/cgroup
p "cgroup-parent.slice"  $D run --rm --cgroup-parent kubepods-besteffort.slice $I cat /proc/self/cgroup
p "oom-score-adj"        $D run --rm --oom-score-adj 1000 $I cat /proc/self/oom_score_adj
p "security-opt"         $D run --rm --security-opt seccomp=unconfined --security-opt apparmor=unconfined $I true
p "label io.kubernetes"  $D run --rm --label io.kubernetes.docker.type=podsandbox $I true
p "stats --no-stream"    $D stats --no-stream --format '{{.Name}} {{.CPUPerc}} {{.MemUsage}}' kb-o1-sb
p "API /containers/id/stats" $D exec kb-o1-sb true
p "events (2s)"          timeout 2 $D events --since 1s
p "info.CgroupDriver"    $D info -f '{{.CgroupDriver}} {{.CgroupVersion}}'
p "exec in sandbox"      $D exec kb-o1-sb cat /proc/1/cgroup
p "inspect HostConfig"   $D inspect -f '{{.HostConfig.IpcMode}} {{.HostConfig.PidMode}} {{.HostConfig.NetworkMode}}' kb-o1-sb
p "docker.sock in ctr"   $D run --rm -v /var/run/docker.sock:/var/run/docker.sock $I sh -c 'ls -l /var/run/docker.sock && printf "GET /_ping HTTP/1.0\r\n\r\n" | nc -U /var/run/docker.sock 2>&1 | tail -1'
$D rm -f kb-o1-sb >/dev/null
echo "== done $(date +%T)"
