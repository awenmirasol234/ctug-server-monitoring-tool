import asyncio
import json
import logging
import os
import time
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone

from fastapi import FastAPI, HTTPException, Query, Request
from pydantic import BaseModel, Field, field_validator, model_validator
from fastapi.responses import JSONResponse, StreamingResponse

from app.auth import COOKIE_NAME, issue_session, valid_session, validate_config, verify_password
from app.database.connection import apply_migrations, connection
from app.services import scheduler
from app.services.alerting import OPERATORS
from app.services.health_checks import validate_url
from app.services.metrics import container_history, history, latest_metrics, latest_table, table_history

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO").upper(), format="%(asctime)s %(levelname)s %(name)s %(message)s")


@asynccontextmanager
async def lifespan(app: FastAPI):
    validate_config()
    apply_migrations()
    task = asyncio.create_task(scheduler.run_scheduler())
    app.state.scheduler_task = task
    yield
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)


app = FastAPI(title="CTUG Server Monitoring Tool", lifespan=lifespan)
login_attempts: dict[str, list[float]] = {}


@app.middleware("http")
async def require_session(request: Request, call_next):
    if request.url.path.startswith("/api/") and request.url.path not in {"/api/health", "/api/login"}:
        if not valid_session(request.cookies.get(COOKIE_NAME), os.getenv("AUTH_USERNAME", ""), os.getenv("AUTH_SESSION_SECRET", "")):
            return JSONResponse({"detail": "Authentication required"}, status_code=401)
    return await call_next(request)


class LoginInput(BaseModel):
    username: str = Field(min_length=1, max_length=128)
    password: str = Field(min_length=1, max_length=1024)


@app.post("/api/login")
def login(credentials: LoginInput, request: Request):
    now = time.monotonic()
    address = request.client.host if request.client else "unknown"
    attempts = [attempt for attempt in login_attempts.get(address, []) if now - attempt < 60]
    if len(attempts) >= 5:
        raise HTTPException(status_code=429, detail="Too many login attempts")
    username = os.getenv("AUTH_USERNAME", "")
    if credentials.username != username or not verify_password(credentials.password, os.getenv("AUTH_PASSWORD_HASH", "")):
        attempts.append(now)
        login_attempts[address] = attempts
        raise HTTPException(status_code=401, detail="Invalid username or password")
    login_attempts.pop(address, None)
    response = JSONResponse({"authenticated": True})
    response.set_cookie(
        COOKIE_NAME,
        issue_session(username, os.environ["AUTH_SESSION_SECRET"]),
        httponly=True,
        secure=os.getenv("AUTH_COOKIE_SECURE", "true").lower() == "true",
        samesite="strict",
        max_age=12 * 60 * 60,
        path="/api",
    )
    return response


@app.post("/api/logout")
def logout():
    response = JSONResponse({"authenticated": False})
    response.delete_cookie(
        COOKIE_NAME, path="/api", httponly=True,
        secure=os.getenv("AUTH_COOKIE_SECURE", "true").lower() == "true",
        samesite="strict",
    )
    return response


class ServiceInput(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    url: str = Field(min_length=8, max_length=2048)
    enabled: bool = True
    interval_seconds: int = Field(default=30, ge=30, le=86400)
    timeout_seconds: int = Field(default=5, ge=1, le=10)
    expected_status: str = Field(default="200", pattern=r"^[1-5][0-9]{2}(?:-[1-5][0-9]{2})?$")
    expected_body: str | None = Field(default=None, max_length=256)

    @field_validator("url")
    @classmethod
    def safe_url(cls, value):
        return validate_url(value)

    @field_validator("expected_status")
    @classmethod
    def valid_status_range(cls, value):
        if "-" in value:
            low, high = map(int, value.split("-", 1))
            if low > high:
                raise ValueError("Status range start must not exceed its end")
        return value


class RuleInput(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    metric_name: str = Field(min_length=1, max_length=100)
    operator: str = Field(min_length=1, max_length=20)
    threshold: float | None = None
    duration_seconds: int = Field(default=0, ge=0, le=86400)
    severity: str = Field(default="warning", pattern="^(info|warning|critical)$")
    enabled: bool = True
    target: str | None = Field(default=None, max_length=128)

    @field_validator("operator")
    @classmethod
    def supported_operator(cls, value):
        if value not in OPERATORS:
            raise ValueError("Unsupported alert operator")
        return value

    @model_validator(mode="after")
    def matching_condition(self):
        numeric = {">", ">=", "<", "<="}
        if self.metric_name == "service.unavailable":
            if self.operator != "unavailable":
                raise ValueError("Service rules require the unavailable operator")
        elif self.metric_name == "container.state":
            if self.operator not in {"stopped", "unhealthy"}:
                raise ValueError("Container rules require stopped or unhealthy")
        elif self.metric_name in {"cpu.usage_percent", "memory.usage_percent", "disk.usage_percent"}:
            if self.operator not in numeric or self.threshold is None:
                raise ValueError("Metric rules require a numeric operator and threshold")
        else:
            raise ValueError("Unsupported alert metric")
        return self


@app.get("/api/health")
def health():
    with connection() as db:
        db.execute("SELECT 1").fetchone()
        version = db.execute(
            "SELECT version FROM schema_migrations ORDER BY version DESC LIMIT 1"
        ).fetchone()
    return {"status": "ok", "database": "ok", "schema_version": version["version"] if version else None}


@app.get("/api/diagnostics")
def diagnostics():
    with connection() as db:
        db.execute("SELECT 1").fetchone()
    return {"status": "ok", "database": "ok", "collectors": scheduler.freshness.copy()}


@app.get("/api/system")
def get_system():
    return {"system": scheduler.latest_system or None}


@app.get("/api/processes")
def get_processes():
    return {"processes": scheduler.latest_processes, "limit": 100}


@app.get("/api/overview")
def overview():
    values = latest_metrics()
    containers = scheduler.latest_containers
    return {
        "metrics": values,
        "disk": scheduler.latest_disk,
        "network": scheduler.latest_network,
        "containers": {
            "running": sum(item["state"] == "running" for item in containers),
            "stopped": sum(item["state"] != "running" for item in containers),
            "unhealthy": sum(item.get("health") == "unhealthy" for item in containers),
        },
        "services": service_summary(),
        "collectors": scheduler.freshness.copy(),
        "system": scheduler.latest_system or None,
    }


def service_summary():
    with connection() as db:
        services = db.execute(
            """SELECT service.*, check_result.status, check_result.checked_at, check_result.response_time_ms
               FROM monitored_services service LEFT JOIN service_checks check_result
               ON check_result.id = (SELECT MAX(id) FROM service_checks WHERE service_id = service.id)
               ORDER BY service.id"""
        ).fetchall()
        result = []
        for service in services:
            failures = db.execute(
                "SELECT status FROM service_checks WHERE service_id = ? ORDER BY id DESC LIMIT 100",
                (service["id"],),
            ).fetchall()
            consecutive = 0
            for check in failures:
                if check["status"] != "up":
                    consecutive += 1
                else:
                    break
            result.append({**dict(service), "consecutive_failures": consecutive})
        return result


@app.get("/api/services")
def get_services():
    return {"services": service_summary()}


@app.post("/api/services", status_code=201)
def create_service(service: ServiceInput):
    now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    with connection() as db:
        count = db.execute("SELECT COUNT(*) FROM monitored_services").fetchone()[0]
        if count >= 100:
            raise HTTPException(status_code=409, detail="Maximum monitored service count reached")
        cursor = db.execute(
            """INSERT INTO monitored_services(name, url, enabled, interval_seconds, timeout_seconds,
                 expected_status, created_at, updated_at, expected_body)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (service.name, service.url, service.enabled, service.interval_seconds, service.timeout_seconds,
             service.expected_status, now, now, service.expected_body),
        )
        service_id = cursor.lastrowid
    return {"id": service_id, **service.model_dump()}


@app.patch("/api/services/{service_id}")
def update_service(service_id: int, updates: dict):
    allowed = set(ServiceInput.model_fields)
    if not updates or set(updates) - allowed:
        raise HTTPException(status_code=400, detail="No valid service fields supplied")
    with connection() as db:
        current = db.execute("SELECT * FROM monitored_services WHERE id = ?", (service_id,)).fetchone()
        if current is None:
            raise HTTPException(status_code=404, detail="Service not found")
        merged = {key: current[key] for key in allowed}
        merged.update(updates)
        try:
            validated = ServiceInput.model_validate(merged)
        except Exception as exc:
            raise HTTPException(status_code=422, detail="Invalid service configuration") from exc
        values = validated.model_dump()
        now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        db.execute(
            """UPDATE monitored_services SET name=?, url=?, enabled=?, interval_seconds=?, timeout_seconds=?,
               expected_status=?, expected_body=?, updated_at=? WHERE id=?""",
            (values["name"], values["url"], values["enabled"], values["interval_seconds"], values["timeout_seconds"],
             values["expected_status"], values["expected_body"], now, service_id),
        )
    return {"id": service_id, **values}


@app.delete("/api/services/{service_id}", status_code=204)
def delete_service(service_id: int):
    with connection() as db:
        cursor = db.execute("DELETE FROM monitored_services WHERE id = ?", (service_id,))
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Service not found")


@app.get("/api/services/{service_id}/history")
def service_history(service_id: int, limit: int = Query(default=100, ge=1, le=1000)):
    with connection() as db:
        exists = db.execute("SELECT 1 FROM monitored_services WHERE id = ?", (service_id,)).fetchone()
        if exists is None:
            raise HTTPException(status_code=404, detail="Service not found")
        rows = db.execute(
            """SELECT status, status_code, response_time_ms, error_message, checked_at FROM service_checks
               WHERE service_id = ? ORDER BY checked_at DESC LIMIT ?""",
            (service_id, limit),
        )
        return {"service_id": service_id, "checks": list(reversed([dict(row) for row in rows]))}


@app.get("/api/alert-rules")
def get_alert_rules():
    with connection() as db:
        return {"rules": [dict(row) for row in db.execute("SELECT * FROM alert_rules ORDER BY id")]}


@app.post("/api/alert-rules", status_code=201)
def create_alert_rule(rule: RuleInput):
    now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    with connection() as db:
        cursor = db.execute(
            """INSERT INTO alert_rules(name, metric_name, operator, threshold, duration_seconds, severity,
               enabled, created_at, updated_at, target) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (rule.name, rule.metric_name, rule.operator, rule.threshold, rule.duration_seconds,
             rule.severity, rule.enabled, now, now, rule.target),
        )
        rule_id = cursor.lastrowid
    return {"id": rule_id, **rule.model_dump()}


@app.patch("/api/alert-rules/{rule_id}")
def update_alert_rule(rule_id: int, updates: dict):
    allowed = set(RuleInput.model_fields)
    if not updates or set(updates) - allowed:
        raise HTTPException(status_code=400, detail="No valid rule fields supplied")
    with connection() as db:
        current = db.execute("SELECT * FROM alert_rules WHERE id = ?", (rule_id,)).fetchone()
        if current is None:
            raise HTTPException(status_code=404, detail="Rule not found")
        merged = {key: current[key] for key in allowed}
        merged.update(updates)
        try:
            rule = RuleInput.model_validate(merged)
        except Exception as exc:
            raise HTTPException(status_code=422, detail="Invalid alert rule") from exc
        values = rule.model_dump()
        now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        db.execute(
            """UPDATE alert_rules SET name=?, metric_name=?, operator=?, threshold=?, duration_seconds=?,
               severity=?, enabled=?, updated_at=?, target=? WHERE id=?""",
            (values["name"], values["metric_name"], values["operator"], values["threshold"], values["duration_seconds"],
             values["severity"], values["enabled"], now, values["target"], rule_id),
        )
    return {"id": rule_id, **values}


@app.delete("/api/alert-rules/{rule_id}", status_code=204)
def delete_alert_rule(rule_id: int):
    with connection() as db:
        now = datetime.now(timezone.utc).isoformat()
        db.execute(
            """UPDATE alert_events SET status='resolved', resolved_at=?, last_updated_at=?
               WHERE rule_id=? AND status='active'""",
            (now, now, rule_id),
        )
        cursor = db.execute("DELETE FROM alert_rules WHERE id = ?", (rule_id,))
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Rule not found")


@app.get("/api/alerts")
def get_alerts(limit: int = Query(default=100, ge=1, le=1000), offset: int = Query(default=0, ge=0)):
    with connection() as db:
        rows = db.execute(
            "SELECT * FROM alert_events ORDER BY triggered_at DESC LIMIT ? OFFSET ?",
            (limit, offset),
        )
        return {"alerts": [dict(row) for row in rows], "limit": limit, "offset": offset}


@app.get("/api/events")
def get_events(limit: int = Query(default=100, ge=1, le=1000), offset: int = Query(default=0, ge=0)):
    with connection() as db:
        rows = db.execute(
            "SELECT * FROM system_events ORDER BY recorded_at DESC LIMIT ? OFFSET ?",
            (limit, offset),
        )
        return {"events": [dict(row) for row in rows], "limit": limit, "offset": offset}


@app.get("/api/docker/containers")
def docker_containers():
    return {
        "containers": [
            {key: value for key, value in item.items() if key != "raw_stats"}
            for item in scheduler.latest_containers
        ],
        "collector": scheduler.freshness.get("docker"),
    }


@app.get("/api/docker/containers/{container_id}")
def docker_container(container_id: str, limit: int = Query(default=500, ge=1, le=5000)):
    container = next((item for item in scheduler.latest_containers if item["id"] == container_id), None)
    if container is None:
        raise HTTPException(status_code=404, detail="Container not found")
    return {
        "container": {key: value for key, value in container.items() if key != "raw_stats"},
        "history": container_history(container_id, limit),
    }


def _range_start(range: str) -> str:
    seconds = {"15m": 900, "1h": 3600, "6h": 21600, "24h": 86400, "7d": 604800, "30d": 2592000, "90d": 7776000}[range]
    return (datetime.now(timezone.utc) - timedelta(seconds=seconds)).isoformat(timespec="milliseconds").replace("+00:00", "Z")


@app.get("/api/metrics/cpu")
def cpu_history(
    range: str = Query(default="15m", pattern="^(15m|1h|6h|24h|7d|30d|90d)$"),
    limit: int = Query(default=1000, ge=1, le=5000),
):
    return {"metric": "cpu.usage_percent", "range": range, "samples": history("cpu.usage_percent", _range_start(range), limit)}


@app.get("/api/metrics/memory")
def memory_history(
    range: str = Query(default="15m", pattern="^(15m|1h|6h|24h|7d|30d|90d)$"),
    limit: int = Query(default=1000, ge=1, le=5000),
):
    return {"metric": "memory.usage_percent", "range": range, "samples": history("memory.usage_percent", _range_start(range), limit)}


@app.get("/api/metrics/disk")
def disk_history(
    range: str = Query(default="15m", pattern="^(15m|1h|6h|24h|7d)$"),
    limit: int = Query(default=1000, ge=1, le=5000),
):
    return {"metric": "disk.usage_percent", "range": range, "samples": table_history("disk_samples", "usage_percent", _range_start(range), limit)}


@app.get("/api/metrics/network")
def network_history(
    range: str = Query(default="15m", pattern="^(15m|1h|6h|24h|7d)$"),
    limit: int = Query(default=1000, ge=1, le=5000),
):
    since = _range_start(range)
    return {
        "metric": "network.bytes_per_second",
        "range": range,
        "receive_samples": table_history("network_samples", "rx_bytes_per_second", since, limit),
        "transmit_samples": table_history("network_samples", "tx_bytes_per_second", since, limit),
    }


@app.get("/api/stream")
async def stream():
    async def events():
        yield f"data: {json.dumps({'type': 'connected'})}\n\n"
        while True:
            await asyncio.sleep(5)
            yield f"data: {json.dumps({'type': 'overview', 'collectors': scheduler.freshness})}\n\n"

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
