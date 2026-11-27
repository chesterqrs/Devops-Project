#!/usr/bin/env bash
set -euo pipefail
source "$(dirname -- "${BASH_SOURCE[0]}")/common.sh"

require_commands docker git kind kubectl python3 tar
operation=${1:-release}
case "$operation" in
  seed|release|rollback) ;;
  *) echo "Usage: $0 [release [docker-image] | rollback [git-revision] | seed]" >&2; exit 2 ;;
esac
repo="$state/demo-repo"
mkdir -p -- "$repo"
if [[ ! -d "$repo/.git" ]]; then
  [[ "$operation" != rollback ]] || { echo "No local release to roll back" >&2; exit 1; }
  git -C "$repo" init -q -b main
  git -C "$repo" config user.name 'Taskflow Local Demo'
  git -C "$repo" config user.email 'taskflow-demo@localhost'
fi

if [[ "$operation" == rollback ]]; then
  git -C "$repo" revert --no-edit "${2:-HEAD}"
elif [[ "$operation" == release ]] || ! git -C "$repo" rev-parse --verify HEAD >/dev/null 2>&1; then
  image=${2:-taskflow:local-build}
  if [[ $# -lt 2 ]]; then
    docker build --provenance=false --tag "$image" "$root"
  fi
  image_id=$(docker image inspect "$image" --format '{{.Id}}')
  immutable_tag="taskflow:demo-${image_id#sha256:}"
  docker tag "$image" "$immutable_tag"
  git -C "$repo" rm -qr --ignore-unmatch gitops
  cp -R "$root/gitops" "$repo/"
  python3 "$root/scripts/release_image.py" demo "$immutable_tag" --root "$repo"
  git -C "$repo" add gitops
  if ! git -C "$repo" diff --cached --quiet; then
    git -C "$repo" commit -m "Deploy $immutable_tag"
  fi
fi

image=$(python3 "$root/scripts/release_image.py" read-staging --root "$repo")
kind load docker-image --name "$cluster" "$image"
revision=$(git -C "$repo" rev-parse HEAD)

# Publish a read-only Git snapshot on the cluster's internal network.
tar -C "$repo/.git" -cf - HEAD config info objects refs |
  kubectl -n argocd exec -i deploy/taskflow-demo-git -- sh -ec '
    target=$(mktemp -d /git/snapshot.XXXXXXXX)
    tar -xf - -C "$target"
    ln -sfn "$target" "/git/$1.next"
    mv -Tf "/git/$1.next" /git/repo.git
  ' sh "$revision"

current_repo=$(kubectl -n argocd get application taskflow-staging --ignore-not-found \
  -o jsonpath='{.spec.source.repoURL}')
if [[ "$current_repo" == "$demo_url" ]]; then
  kubectl -n argocd annotate application taskflow-staging argocd.argoproj.io/refresh=hard --overwrite
  kubectl -n argocd wait application/taskflow-staging --timeout=300s \
    --for="jsonpath={.status.sync.revision}=$revision"
  kubectl -n argocd wait application/taskflow-staging --timeout=300s \
    --for='jsonpath={.status.sync.status}=Synced' --for='jsonpath={.status.health.status}=Healthy'
fi
printf 'Demo revision %s • %s\n' "$revision" "$image"
