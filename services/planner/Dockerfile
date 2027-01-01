# JCAC planner service image (deploy/helm/polyforge-operator, planner.image).
# Stdlib-only HTTP service (ADR 0014) plus the shared simulator model it
# imports via a repo-relative sys.path — so the image preserves the repo
# layout (planner.py resolves ../../research/jcac_sim from its own path).
# Base images are pinned by digest (audit 2026-09-26: floating tags could change a
# rebuilt image underneath its signature). Refresh deliberately:
#   docker buildx imagetools inspect <image:tag>  -> the index digest
FROM python:3.13-slim@sha256:8ecf205d1da0963036b80808e1d91b2a92c6eb305ecf9e663b5b4934e33d0f1f
WORKDIR /app
COPY services/planner/planner.py ./services/planner/
COPY research/jcac_sim/ ./research/jcac_sim/
USER 65532:65532
EXPOSE 8090
ENTRYPOINT ["python", "services/planner/planner.py", "--port", "8090"]
