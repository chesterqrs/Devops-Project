"""HTTP telemetry with bounded route labels and JSON access logs."""

import json
import logging
from datetime import UTC, datetime
from time import perf_counter

from prometheus_client import CollectorRegistry, Counter, Histogram

logger = logging.getLogger("uvicorn.error")


class HttpTelemetry:
    def __init__(self, app, registry: CollectorRegistry):
        self.app = app
        self.requests = Counter(
            "taskflow_http_requests_total",
            "HTTP responses.",
            ("method", "route", "status"),
            registry=registry,
        )
        self.duration = Histogram(
            "taskflow_http_request_duration_seconds",
            "HTTP response duration.",
            ("method", "route"),
            buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5),
            registry=registry,
        )

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["path"] == "/metrics":
            await self.app(scope, receive, send)
            return

        started = perf_counter()
        status = 500

        async def track_status(message):
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            await send(message)

        try:
            await self.app(scope, receive, track_status)
        finally:
            elapsed = perf_counter() - started
            route = getattr(scope.get("route"), "path", "unmatched")
            method = scope["method"]
            if method not in {"GET", "POST", "PATCH", "DELETE", "HEAD", "OPTIONS"}:
                method = "OTHER"
            self.requests.labels(method, route, str(status)).inc()
            self.duration.labels(method, route).observe(elapsed)
            logger.info(
                "%s",
                json.dumps(
                    {
                        "ts": datetime.now(UTC).isoformat(),
                        "level": "info",
                        "event": "http_request",
                        "method": method,
                        "route": route,
                        "status": status,
                        "duration_ms": round(elapsed * 1000, 2),
                    }
                ),
                extra={"taskflow_json": True},
            )


class JsonFormatter(logging.Formatter):
    def format(self, record):
        if getattr(record, "taskflow_json", False):
            return record.getMessage()
        entry = {
            "ts": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname.lower(),
            "logger": record.name,
            "message": record.getMessage(),
        }
        if record.exc_info:
            entry["exception"] = self.formatException(record.exc_info)
        return json.dumps(entry)
