# Changelog

What changed in the software PolyForge ships: the four images, the two Helm
charts and the service code. The evidence base has its own history:
`research/analysis/RECORDS_INDEX.md` lists every record and
`research/analysis/RESULTS_MASTER.md` what each campaign changed.

Install **v1.0.3**. Version numbers are the release tags; each chart also has
its own version, given in brackets.

## 1.0.3 (2027-01-02)

- Go toolchain 1.26.12, `golang.org/x/net` 0.64.0 and OpenTelemetry 1.48.0, for
  advisories GO-2026-6859, 6974, 7037, 7039, 7049, 7051 and 7052 and three on the
  OTLP trace exporter (GHSA-49pp-h3pg-v763, GHSA-fjhj-hvgg-j937,
  GHSA-g3pw-h497-xqr9), all published after v1.0.2. The v1.0.2 images carry
  them (`docs/SECURITY.md`).
- The operator chart installs the corrected planner by default: moves anchored at
  the running configuration, sweeps repeated until no tenant changes, and demand
  counted from stored requests, so that several control-plane pods no longer make
  the planner read a fraction of a tenant's traffic.
- The OpenID Connect login client (`internal/auth`) refuses an ID token without a
  subject, an expiry or a time of issue, a token made out to another client, and a
  provider that names another issuer; it reads at most 1 MiB of an answer. No
  service uses this client yet (ADR 0010).
- Dependency updates: gRPC, `golang.org/x/crypto`, `klauspost/compress`.
- Both charts install the v1.0.3 images (`polyforge` 0.2.3,
  `polyforge-operator` 0.3.3).

## 1.0.2 (2026-10-22)

- Go toolchain 1.26.10, for GO-2026-6809 (`crypto/x509`), published after v1.0.1.
- Both charts install the v1.0.2 images (`polyforge` 0.2.2,
  `polyforge-operator` 0.3.2).

## 1.0.1 (2026-10-16)

- Security: Go toolchain 1.26.9 and updated `x/net`, `x/text` and OpenTelemetry
  (13 reachable advisories in the v1.0.0 images); a wrong API key can no longer
  lock out the tenant it names; the gateway admits a request only after
  authentication and throttles repeated failures per source; the embeddings client
  goes through the egress guard, so it cannot be redirected to an internal host; an
  idempotency key belongs to the credential that used it, and refusals are never
  replayed; the application chart ships default-deny network policies, a seccomp
  profile and dropped capabilities; base images are pinned by digest.
- Deployment: a default install pulls image tags that exist, the default Ingress
  routes `/v1`, and a malformed rate limit is refused instead of switching the
  limiter off.
- Planner: a tenant that arrives late, or a planning cell, can no longer stop the
  plan loop; duplicate tenants are refused; an option counts demand from stored
  requests.
- Operator: metrics separate a plan the planner refused from a planner that could
  not be reached; status updates retry on conflict; each tenant's audit entry names
  its own cell's solver.
- The AI gateway has an OpenAPI contract, and a gate that detects drift from it.
- Both charts install the v1.0.1 images (`polyforge` 0.2.1,
  `polyforge-operator` 0.3.1).

## 1.0.0 (2026-09-17)

- First stable release: control plane, AI gateway, operator and planner as signed
  images with a software bill of materials, and both charts as OCI packages.
- Superseded: its images carry Go 1.25.14 and known advisories, and its charts
  point at image tags that do not exist.

## 0.9.0 (2026-08-31)

- First tagged release of the four images and the two charts.
