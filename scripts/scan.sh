#!/usr/bin/env bash
# Scan every image the catalog knows about that is running in the cluster right now.
set -euo pipefail
rm -rf reports/scan && mkdir -p reports/scan
kubectl get pods -A -o jsonpath='{range .items[*].spec.containers[*]}{.image}{"\n"}{end}' | sort -u |
grep -E 'fleet-services|envoyproxy/|strimzi/(kafka|operator)|argoproj/argocd|prometheus/prometheus:|grafana/grafana' |
while read -r image; do
  echo "scanning $image" >&2
  trivy image --quiet --scanners vuln --format json \
    --output "reports/scan/$(echo "$image" | tr '/:@' '___').json" "$image" </dev/null
done
python3 scripts/patch_priority.py reports/scan/*.json | tee reports/patch-list.md
