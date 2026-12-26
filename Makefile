.DEFAULT_GOAL := help
TAG  ?= 1.0.0
BASE ?= python:3.13-slim-trixie
RATE ?= 50
DURATION ?= 60

help: ## List the commands
	@grep -hE '^[a-z-]+:.*##' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  make %-12s %s\n", $$1, $$2}'

configure: ## Point Argo CD at your GitHub account: make configure OWNER=yourname
	@test -n "$(OWNER)" || (echo "usage: make configure OWNER=yourname"; exit 1)
	@perl -pi -e 's#github\.com/[^/]+/fleet-platform\.git#github.com/$(OWNER)/fleet-platform.git#' platform/root.yaml platform/apps/*.yaml
	@grep -h repoURL platform/root.yaml

cluster: ## Create the 4-node local cluster
	kind create cluster --config kind/cluster.yaml --wait 120s

image: ## Build the service image and load it: make image TAG=1.0.1
	docker build --provenance=false --build-arg BASE_IMAGE=$(BASE) -t fleet-services:$(TAG) services
	kind load docker-image fleet-services:$(TAG) --name fleet

bootstrap: ## Install Argo CD, then hand everything else to Git
	kubectl apply -f platform/namespace.yaml
	./scripts/certs.sh
	helm upgrade --install argocd argo-cd --repo https://argoproj.github.io/argo-helm --version 10.20.14 \
	  --namespace argocd --create-namespace --set dex.enabled=false --set notifications.enabled=false \
	  --wait --timeout 10m
	kubectl apply -f platform/root.yaml

sync: ## Make Argo CD look at Git now instead of within 3 minutes
	kubectl -n argocd annotate applications.argoproj.io --all argocd.argoproj.io/refresh=normal --overwrite

status: ## One-screen health check
	@kubectl get nodes
	@echo; kubectl -n argocd get applications.argoproj.io
	@echo; kubectl -n fleet get kafka,pods -o wide

load: ## Send traffic: make load DURATION=300 RATE=50
	python3 scripts/loadgen.py --rate $(RATE) --duration $(DURATION)

scan: ## Scan running images and print the patch order
	./scripts/scan.sh

grafana: ## Open Grafana on http://localhost:3000
	@echo "user: admin   password: $$(kubectl -n monitoring get secret monitoring-grafana -o jsonpath='{.data.admin-password}' | base64 -d)"
	kubectl -n monitoring port-forward svc/monitoring-grafana 3000:80

argocd: ## Open Argo CD on https://localhost:8080
	@echo "user: admin   password: $$(kubectl -n argocd get secret argocd-initial-admin-secret -o jsonpath='{.data.password}' | base64 -d)"
	kubectl -n argocd port-forward svc/argocd-server 8080:443

test: ## Unit tests
	cd services && python3 -m pytest -q tests
	python3 -m pytest -q scripts/tests

test-rules: ## Test the alert rules (needs promtool: brew install prometheus)
	python3 scripts/extract_rules.py > platform/monitoring/tests/rules.generated.yaml
	promtool test rules platform/monitoring/tests/rules_test.yaml

destroy: ## Delete the local cluster
	kind delete cluster --name fleet

.PHONY: help configure cluster image bootstrap sync status load scan grafana argocd test test-rules destroy
