# Runbooks

One section per alert. Each starts with the user impact, then the first command to run.

## TelemetryErrorBudgetFastBurn

**Impact:** machine readings are being refused. At this rate the monthly error budget is gone in about two days.

1. `make status`. Is a node NotReady, or an ingest or Kafka pod not Running?
2. `kubectl -n fleet logs deploy/ingest --tail=50`. Kafka errors mean go to KafkaBrokerMissing.
3. `kubectl -n argocd get applications.argoproj.io`. Did something deploy in the last 30 minutes? If so, `git revert <commit>`, push, `make sync`.
4. `kubectl -n envoy-gateway-system get pods`. If Envoy is unhealthy, the problem is in front of the services.

**Resolved when:** the 5-minute error ratio on the dashboard is under 0.5%.

## KafkaBrokerMissing

**Impact:** with 2 of 3 brokers, writes still work. With 1 of 3, writes stop, because `min.insync.replicas` is 2.

1. `kubectl -n fleet get pods -l strimzi.io/pool-name=dual -o wide`
2. Pending or on a NotReady node: fix or restart the node. The broker's data is on that node's disk, so do not delete its PVC.
3. CrashLoopBackOff: `kubectl -n fleet logs <pod> --previous --tail=80`
4. Restarting one at a time during an upgrade is expected: `kubectl -n fleet get kafka fleet-kafka -o yaml | grep -A12 conditions`

**Never:** restart a second broker while the first is still catching up.

## KafkaUnderReplicated

**Impact:** none yet. A further broker loss could stop writes.

1. If a broker is missing, use KafkaBrokerMissing.
2. If all three are up, one is catching up. The count should fall every minute. If it does not, check that broker's logs and disk.

## ConsumerLagHigh

**Impact:** dashboards show old machine positions and fuel levels. No data is lost.

1. `kubectl -n fleet get pods -l app.kubernetes.io/name=fleet-state`
2. Restarting: check logs for a message it cannot handle.
3. Healthy but behind: raise `replicas` in `charts/fleet-services/values.yaml`. More than 6 does nothing, because the topic has 6 partitions.
