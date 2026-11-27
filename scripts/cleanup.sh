#!/usr/bin/env bash
set -euo pipefail
source "$(dirname -- "${BASH_SOURCE[0]}")/common.sh"

if [[ "${1:-}" != --yes ]]; then
  printf 'This deletes the kind cluster %s, including its staging database. Run %s --yes to proceed.\n' "$cluster" "$0"
  exit 2
fi
require_commands docker kind
kind delete cluster --name "$cluster" --kubeconfig "$KUBECONFIG"
