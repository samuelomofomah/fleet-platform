#!/usr/bin/env bash
# Self-signed certificate for https://localhost:8443. Production would use cert-manager.
set -euo pipefail
mkdir -p certs
[ -f certs/tls.crt ] || openssl req -x509 -newkey rsa:2048 -nodes -days 90 \
  -keyout certs/tls.key -out certs/tls.crt -subj "/CN=localhost" \
  -addext "subjectAltName=DNS:localhost" 2>/dev/null
kubectl -n fleet create secret tls fleet-tls --cert=certs/tls.crt --key=certs/tls.key \
  --dry-run=client -o yaml | kubectl apply -f -
