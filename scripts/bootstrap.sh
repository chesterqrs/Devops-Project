#!/usr/bin/env bash
set -euo pipefail
source "$(dirname -- "${BASH_SOURCE[0]}")/common.sh"

mode=${1:-local}
case "$mode" in
  local|github) ;;
  *) echo "Usage: $0 [local|github]" >&2; exit 2 ;;
esac
require_commands docker kind kubectl helm openssl python3 git
umask 077
mkdir -p -- "$state"

if kind get clusters | grep -Fx "$cluster" >/dev/null; then
  kind export kubeconfig --name "$cluster" --kubeconfig "$KUBECONFIG"
else
  kind create cluster --name "$cluster" --config "$root/infra/kind.yaml" \
    --kubeconfig "$KUBECONFIG" --wait 180s
fi

for component in daemonset/kube-proxy deployment/coredns; do
  kubectl -n kube-system rollout status "$component" --timeout=180s
done
for ns in argocd monitoring taskflow-staging; do
  ensure_namespace "$ns"
done
if ! kubectl -n taskflow-staging get secret taskflow-db-credentials >/dev/null 2>&1; then
  openssl rand -hex 24 | tr -d '\n' |
    kubectl -n taskflow-staging create secret generic taskflow-db-credentials \
      --from-literal=POSTGRES_USER=taskflow --from-file=POSTGRES_PASSWORD=/dev/stdin
fi
if ! kubectl -n monitoring get secret taskflow-grafana-admin >/dev/null 2>&1; then
  openssl rand -hex 24 | tr -d '\n' |
    kubectl -n monitoring create secret generic taskflow-grafana-admin \
      --from-literal=admin-user=admin --from-file=admin-password=/dev/stdin
fi

helm upgrade --install taskflow-monitoring victoria-metrics-k8s-stack \
  --repo https://victoriametrics.github.io/helm-charts/ --version 0.99.1 \
  -n monitoring --values "$root/infra/monitoring/values.yaml" --wait --timeout 8m
kubectl apply -k "$root/infra/monitoring"
kubectl -n monitoring wait --for=create statefulset/vmalertmanager-taskflow-vm --timeout=300s
kubectl -n monitoring wait --for='jsonpath={.status.readyReplicas}=1' \
  statefulset/vmalertmanager-taskflow-vm --timeout=300s

kubectl -n argocd apply --server-side --force-conflicts \
  -f https://raw.githubusercontent.com/argoproj/argo-cd/v3.6.3/manifests/install.yaml
for component in argocd-server argocd-repo-server; do
  kubectl -n argocd rollout status "deployment/$component" --timeout=300s
done
kubectl -n argocd rollout status statefulset/argocd-application-controller --timeout=300s

if [[ "$mode" == local ]]; then
  docker build --provenance=false --tag taskflow-demo-git:local "$root/infra/demo-git"
  git_image_id=$(docker image inspect taskflow-demo-git:local --format '{{.Id}}')
  git_image="taskflow-demo-git:demo-${git_image_id#sha256:}"
  docker tag taskflow-demo-git:local "$git_image"
  kind load docker-image --name "$cluster" "$git_image"
  sed "s|image: taskflow-demo-git:local|image: $git_image|" "$root/infra/demo-git/kubernetes.yaml" \
    | kubectl apply -f -
  kubectl -n argocd rollout status deployment/taskflow-demo-git --timeout=180s
  "$root/scripts/demo-release.sh" seed
  python3 - "$root" "$demo_url" <<'PY' | kubectl apply -f -
import sys
from pathlib import Path

root, demo_url = Path(sys.argv[1]), sys.argv[2]
for file in ("project.yaml", "staging.yaml"):
    print((root / "gitops" / "argocd" / file).read_text().replace(
        "https://github.com/chesterqrs/CI-CD-GitHub-Actions.git", demo_url
    ))
    print("---")
PY
else
  kubectl apply -f "$root/gitops/argocd/project.yaml" -f "$root/gitops/argocd/staging.yaml"
fi

kubectl -n argocd annotate application taskflow-staging argocd.argoproj.io/refresh=hard --overwrite
kubectl -n argocd wait application/taskflow-staging --timeout=300s \
  --for='jsonpath={.status.sync.status}=Synced' --for='jsonpath={.status.health.status}=Healthy'
printf '\nKubeconfig: %s\n' "$KUBECONFIG"
