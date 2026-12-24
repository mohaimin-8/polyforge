# PolyForge on Kubernetes (roadmap W10)

Plain manifests for a local `kind` cluster. Apply in order:

```sh
kind create cluster --name polyforge
kubectl apply -f namespace.yaml
kubectl apply -f postgres.yaml
kubectl apply -f redis.yaml
kubectl apply -f control-plane.yaml
kubectl apply -f ingress.yaml   # requires the NGINX ingress controller
```

The Helm chart under `../helm/polyforge` supersedes `control-plane.yaml`
for anything beyond a first smoke test:

```sh
helm install polyforge ../helm/polyforge --namespace polyforge
```

**Reviewed by reading, never applied.** No campaign, test or CI job uses these
manifests: every live run used the Helm charts (`eval/harness/cluster_backend.py`)
or the testbed's own manifests (`testbed/`). The `helm install` half of the
W10 gate is therefore proven for the chart, not for these files, and the
zero-downtime `kubectl rollout restart` half was never measured.

The Postgres manifest uses `POSTGRES_HOST_AUTH_METHOD: trust` to mirror the
local compose stack. That is acceptable only inside a throwaway kind cluster;
a real deployment must switch to password auth via a Secret.
