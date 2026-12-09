#!/bin/sh
# Local Kubernetes (kind) for this project, separate from any other cluster on the machine.
#   ci/kind-local.sh up       cluster + images + first release      http://127.0.0.1:8078
#   ci/kind-local.sh deploy   release the current glagol-office:local image
#   ci/kind-local.sh down     delete the cluster and its data
set -eu
cd "$(dirname "$0")/.."
C=glagol
NODE="kindest/node:v1.31.9@sha256:b94a3a6c06198d17f59cca8c6f486236fa05e2fb359cbd75dabbfc348a10b211"
k() { kubectl --context "kind-$C" -n glagol "$@"; }
load() { docker save "$1" | docker exec -i "$C-control-plane" ctr -n k8s.io images import - >/dev/null; }

up() {
    kind get clusters 2>/dev/null | grep -qx "$C" || kind create cluster --name "$C" --image "$NODE" --config=- <<YAML
kind: Cluster
apiVersion: kind.x-k8s.io/v1alpha4
nodes:
  - role: control-plane
    extraPortMappings: [{containerPort: 30080, hostPort: 8078, listenAddress: "127.0.0.1"}]
YAML
    docker update --restart=no --memory=2600m --memory-swap=3200m --cpus=2.5 "$C-control-plane" >/dev/null   # started by hand; cannot starve the laptop
    for image in postgres:15 redis:7.4.9-alpine nginx:1.30.8-alpine; do load "$image"; done
}

deploy() {
    load glagol-office:local
    k create namespace glagol --dry-run=client -o yaml | k apply -f -
    grep -E '^(OFFICE_SECRET_KEY|OFFICE_TOTP_KEYS|OFFICE_DB_OWNER_PASSWORD|OFFICE_DB_APP_PASSWORD|BACKUP_PASSPHRASE)=' .env |
        k create secret generic glagol --from-env-file=/dev/stdin --dry-run=client -o yaml | k apply -f -
    k create configmap scripts --from-file=docker/postgres/app-role.sh --from-file=docker/backup/backup.sh --dry-run=client -o yaml | k apply -f -
    # the same nginx rules as in Docker Compose; only the DNS server, the upstream name and the port differ
    dns=$(kubectl --context "kind-$C" -n kube-system get service kube-dns -o jsonpath='{.spec.clusterIP}')
    sed -e "s/resolver 127.0.0.11/resolver $dns/" -e 's/server web:8000/server web.glagol.svc.cluster.local:8000/' \
        -e 's/listen 80 /listen 8080 /' docker/nginx/default.conf |
        k create configmap nginx --from-file=default.conf=/dev/stdin --dry-run=client -o yaml | k apply -f -
    k apply -f k8s/data.yaml
    k rollout status statefulset/db --timeout=180s
    k delete job migrate --ignore-not-found
    k apply -f k8s/migrate.yaml
    k wait --for=condition=complete job/migrate --timeout=300s     # a failed migration stops the release here
    k apply -f k8s/app.yaml
    k rollout restart deployment/web deployment/worker             # same tag, new image
    for d in web worker nginx; do k rollout status "deployment/$d" --timeout=300s; done
}

case "${1:-}" in
    up) up; deploy ;;
    deploy) deploy ;;
    down) kind delete cluster --name "$C" ;;
    *) sed -n '2,6p' "$0"; exit 1 ;;
esac
