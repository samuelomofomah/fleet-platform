# Fleet Platform

A small Kubernetes platform that accepts readings from simulated construction
machines and keeps accepting them through a zero-day patch, a Kafka upgrade and
a node failure. It runs on a laptop with kind. The AWS part is Terraform for two regions.

    machines -> Envoy Gateway -> ingest -> Kafka (3 brokers) -> fleet-state
                      \____________ Prometheus and Grafana ____________/
             Argo CD deploys all of it from this repository

This is a lab. The machines are simulated and the names are made up.

## Run it

Needs Docker with 10 GB of memory, and `kind kubectl helm trivy` (Terraform for the AWS part).

    make configure OWNER=<your GitHub name>   # then commit and push
    make cluster
    make image TAG=1.0.0
    make bootstrap
    make status                               # repeat until everything is Healthy
    make load

## Where things are

| Path | What |
|---|---|
| `platform/` | Argo CD applications, Kafka, gateway, alerts and dashboard |
| `charts/fleet-services/` | Helm chart for the two services |
| `services/` | Python code and Dockerfile |
| `infra/aws/` | Terraform: network and image registry in two regions, CI login |
| `scripts/patch_priority.py` | Orders vulnerabilities by exploitation, exposure and blast radius |
| `scripts/loadgen.py`, `check_loss.py` | Measure failed requests and lost data during drills |
| `docs/runbooks.md` | One section per alert |

## Drill results

| Drill | Requests sent | Failed | Readings lost | Notes |
|---|---|---|---|---|
| Zero-day base image patch | | | | |
| Kafka 4.3.2 to 4.4.0 | | | | |
| Worker node stopped | | | | |

## Patch drill: before and after

Rebuilt the service image on a current Python base image and deployed it through Argo CD.
Scanned with Trivy on 26 December 2026, then ranked with `scripts/patch_priority.py`.

| | Old image (1.0.0) | New image (1.0.1) |
|---|---|---|
| P0, patch today | 0 | 0 |
| P1, within 72 hours | 10 | 0 |
| P2, monthly cycle | 46 | 21 |
| P3, track | 263 | 119 |
| **Total** | **319** | **140** |
| Fixable P1 and P2 | 40 | 5 |

The old base image was chosen on purpose, to practise the patching process.

## Limits

- Kafka brokers share the controller role to fit on a laptop.
- `fleet-state` keeps its view in memory. After a restart it continues from its last offset, so it only knows machines it has heard from since.
- The second AWS region has a network and images but runs nothing yet.
