FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1
WORKDIR /app

COPY api/requirements.txt .
# Apply Debian's PAM fix while the pinned base still contains the older packages.
RUN apt-get update \
    && apt-get install -y --no-install-recommends --only-upgrade \
      libpam-modules libpam-modules-bin libpam-runtime libpam0g \
    && rm -rf /var/lib/apt/lists/* \
    && python -m pip install --require-hashes -r requirements.txt \
    && groupadd --gid 10001 taskflow \
    && useradd --uid 10001 --gid 10001 --no-create-home taskflow

COPY api/alembic.ini api/logging.json ./
COPY api/migrations ./migrations
COPY api/service ./service

USER 10001:10001
EXPOSE 8080
STOPSIGNAL SIGTERM
CMD ["uvicorn", "service.main:app", "--host", "0.0.0.0", "--port", "8080", "--no-access-log", "--log-config", "logging.json", "--timeout-graceful-shutdown", "20"]
