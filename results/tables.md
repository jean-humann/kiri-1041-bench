### Main table (medians of 3; range in brackets; build excluded)

| Option | Size | First delivery | Incr. delivery | Pod time (apply→Ready) first / incr | Total first | Total incr | Extra disk (first) | Extra disk (per incr) |
|---|---|---|---|---|---|---|---|---|
| O1 one store | S | 0 | 0 | 0.49 s (0.46–0.53) / ≈ same | 0.49 s | ≈ 0.49 s | 0 | 0 |
| O1 one store | M | 0 | 0 | 0.47 s (0.45–0.58) / ≈ same | 0.47 s | ≈ 0.47 s | 0 | 0 |
| O1 one store | L | 0 | 0 | 0.56 s (0.50–0.94) / ≈ same | 0.56 s | ≈ 0.56 s | 0 | 0 |
| O2 registry | S | 0.18 s (0.16–0.24) push | 0.12 s (0.11–0.12) push | 0.98 s (pull 0.17 s) / 0.61 s (pull 0.05 s) | 1.15 s | 0.74 s | 22 MiB (reg 6 MiB + ctrd 16 MiB) | 224 KiB |
| O2 registry | M | 1.77 s (1.75–1.80) push | 1.52 s (1.50–1.56) push | 2.13 s (pull 1.59 s) / 0.59 s (pull 0.04 s) | 3.93 s | 2.15 s | 589 MiB (reg 118 MiB + ctrd 471 MiB) | 184 KiB |
| O2 registry | L | 5.81 s (5.54–6.10) push | 4.86 s (4.77–4.92) push | 7.30 s (pull 6.44 s) / 0.65 s (pull 0.06 s) | 13.1 s | 5.57 s | 2.35 GiB (reg 472 MiB + ctrd 1.89 GiB) | 188 KiB |
| O3 `kiri k8s load` | S | 0.25 s (0.23–0.26) | 0.17 s (0.16–0.17) | 0.55 s / 0.56 s | 0.80 s | 0.73 s | 16 MiB | 136 KiB |
| O3 `kiri k8s load` | M | 3.98 s (3.71–4.09) | 2.40 s (2.38–2.51) | 0.58 s / 0.56 s | 4.56 s | 2.98 s | 471 MiB | 132 KiB |
| O3 `kiri k8s load` | L | 14.1 s (13.95–14.24) | 8.40 s (7.88–8.64) | 0.68 s / 0.58 s | 14.8 s | 8.94 s | 1.89 GiB | 88 KiB |
| O4 import every build | S | = O3 | +0.17 s on **every** build | 0.56 s | = O3 | 0.56 s at deploy (cost paid at build) | = O3 | ≈ 136 KiB per build, never GC'd |
| O4 import every build | M | = O3 | +2.40 s on **every** build | 0.56 s | = O3 | 0.56 s at deploy (cost paid at build) | = O3 | ≈ 132 KiB per build, never GC'd |
| O4 import every build | L | = O3 | +8.40 s on **every** build | 0.58 s | = O3 | 0.58 s at deploy (cost paid at build) | = O3 | ≈ 88 KiB per build, never GC'd |

### Delivery split (medians of 3)

| Size | save → file | ctr import (unpack) | ctr import --no-unpack | tar | push | crictl pull |
|---|---|---|---|---|---|---|
| S | 0.07 s | 0.24 s | 0.15 s | 6 MB | 0.23 s | 0.21 s |
| M | 1.84 s | 3.21 s | 1.06 s | 124 MB | 1.84 s | 2.19 s |
| L | 6.54 s | 14.5 s | 4.50 s | 494 MB | 6.76 s | 9.27 s |

### O2 with uncompressed layers (registry API, medians of 2)

| Size | bytes raw / gz | push raw / gz | pull raw / gz | registry raw / gz | containerd Δ raw / gz | prep (save + gunzip) |
|---|---|---|---|---|---|---|
| M | 344 / 124 MB | 2.74 s / 1.70 s | 3.63 s / 4.73 s | 328 MiB / 118 MiB | 681 MiB / 471 MiB | 2.32 s + 1.41 s |
| L | 1464 / 494 MB | 11.5 s / 3.69 s | 13.1 s / 13.4 s | 1.36 GiB / 472 MiB | 2.80 GiB / 1.89 GiB | 18.2 s + 16.4 s |

### Load average (1 min) per series

| Series | load1 values |
|---|---|
| first o2 L | 5.3, 4.82, 4.83 |
| first o2 M | 5.65, 5.16, 5.79 |
| first o2 S | 7.05, 7.05, 7.44 |
| first o3 L | 5.33, 4.95, 4.8 |
| first o3 M | 7.14, 6.82, 6.83 |
| first o3 S | 6.23, 7.1, 7.1 |
| incr o2 L | 5.09, 5.0, 5.56 |
| incr o2 M | 5.65, 5.65, 5.44 |
| incr o2 S | 7.33, 7.33, 7.33 |
| incr o3 L | 5.3, 5.55, 5.43 |
| incr o3 M | 6.53, 6.4, 6.4 |
| incr o3 S | 7.1, 7.49, 7.49 |
| raw_o2 o2raw L | 11.53, 12.44 |
| raw_o2 o2raw M | 11.97, 11.13 |
| raw_o2_api o2raw L | 25.81, 22.56 |
| raw_o2_api o2raw M | 13.67, 23.12 |
| split_o2 o2 L | 13.37, 12.02, 11.23 |
| split_o2 o2 M | 9.88, 9.57, 8.55 |
| split_o2 o2 S | 5.39, 5.67, 5.67 |
| split_o3 o3 L | 7.59, 12.68, 10.3 |
| split_o3 o3 M | 5.64, 5.97, 10.57 |
| split_o3 o3 S | 5.35, 5.25, 5.25 |
| podlat kiri-k8s | 22.1 |
| podlat o1-docker | 16.2 |
| docker run ×10 | 29.5 |
| O1 pod S | 16.7 |
| O1 pod M | 15.9 |
| O1 pod L | 15.1 |
