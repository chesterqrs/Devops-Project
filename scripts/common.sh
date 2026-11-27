# shellcheck shell=bash
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
cluster=${TASKFLOW_CLUSTER:-taskflow-portfolio}
state=${TASKFLOW_STATE_DIR:-"$root/.taskflow"}
export KUBECONFIG="$state/kubeconfig"
demo_url=http://taskflow-demo-git.argocd.svc.cluster.local:8080/repo.git

require_commands() {
  local tool
  for tool in "$@"; do
    if ! command -v "$tool" >/dev/null; then
      printf 'Required command: %s\n' "$tool" >&2
      exit 1
    fi
  done
}

ensure_namespace() {
  kubectl create namespace "$1" --dry-run=client -o yaml | kubectl apply -f -
}
