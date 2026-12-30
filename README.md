# CTUG Server Monitoring Tool

A self-hosted dashboard for host, container, and application monitoring on the CTU Ginatilan Ubuntu server. It includes background Linux collectors, SQLite history, a Vite dashboard, read-only Docker discovery, configurable HTTP checks, alerts, retention, and authenticated REST/SSE.

## Architecture

The browser talks only to the frontend's same-origin `/api` routes. The frontend Nginx serves the static Vite build and proxies REST/SSE requests to FastAPI on the private Compose network. SQLite is persisted in `./data`. The optional Linux host override gives the backend read-only host visibility and places Docker API access behind a `docker-socket-proxy`.

## Run with Docker Compose

```sh
cp .env.example .env
# Put generated values in .env:
# python -c "from app.auth import hash_password; print(hash_password(input('Password: ')))"
# python -c "import secrets; print(secrets.token_urlsafe(32))"
docker compose up --build
```

Set `AUTH_PASSWORD_HASH` and `AUTH_SESSION_SECRET` in `.env` before startup; the backend intentionally refuses to start without them. Generate the values while in `backend/`, then paste them into `.env`. For local HTTP set `AUTH_COOKIE_SECURE=false`; use `true` behind TLS in production. Open `http://<server-lan-ip>:8088` and sign in. Set `FRONTEND_PORT` if that port is taken. The backend has no published host port. For a Linux deployment, include `compose.host.yaml` to read host `/proc`, `/sys`, filesystem capacity, and Docker:

```sh
docker compose -f compose.yaml -f compose.host.yaml up --build -d
```

The standalone production runtime combines those files:

```sh
docker compose -f compose.prod.yml pull
docker compose -f compose.prod.yml up -d
```

Or run `python deploy.py` to pull the images and force-recreate the stack.

On Linux, ensure the backend's unprivileged UID can write the persistent data directory: `sudo chown 10001:10001 data`. `HEALTH_CHECK_ALLOWED_HOSTS` is an optional comma-separated exact-host allowlist for trusted internal destinations; without it, checks must resolve only to public IPs.

That override uses host PID visibility and mounts `/` read-only to calculate host filesystem capacity. It also adds a Docker socket proxy on a private network; the proxy allows Docker container reads and denies POST operations. The backend never receives the socket itself. Read-only does not mean low risk: backend compromise could expose host files, and the proxy still reveals container metadata and stats. Review these mounts before deployment and restrict dashboard access. The base Compose file remains usable for development without Linux host mounts or Docker access.

## Local development

Backend:

```sh
cd backend
python -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
uvicorn --env-file ../.env app.main:app --reload
```

Set the same `AUTH_*` variables in the root `.env`. For local development, set `DATABASE_PATH=./dev.db` there; Compose overrides/uses the container path.

Frontend, in a second terminal:

```sh
cd frontend
npm install
npm run dev
```

Vite proxies `/api` to `http://localhost:8000`.

## Database and migrations

The SQLite database defaults to `/data/ctug-monitor.db` in the backend container. On startup, numbered SQL files under `backend/app/database/migrations/` are applied in order. Applied versions and UTC timestamps are recorded in `schema_migrations`; a failed migration aborts startup and is rolled back. Collection intervals and retention days are configurable in `.env`. Back up `data/` while the backend is stopped or use SQLite's online backup API.

## Monitoring and API

- `GET /api/health` — application, database, and current schema status.
- `POST /api/login` and `/api/logout` — session authentication.
- `GET /api/overview` — latest metrics, disk/network samples, system info, and collector freshness.
- `GET /api/system` and `/api/processes` — latest cached system/process data.
- `GET /api/metrics/{cpu,memory,disk,network}?range=15m|1h|6h|24h|7d&limit=1000` — bounded history (CPU/memory also support `30d` and `90d` via hourly rollups).
- `/api/docker/containers[/{id}]` — read-only Docker inventory and history.
- `/api/services`, `/api/alert-rules`, `/api/alerts`, `/api/events` — protected monitoring configuration/history endpoints.
- `GET /api/stream` — SSE overview/freshness notifications and keepalives.

Collectors run independently in the backend (CPU, memory, network every 5 seconds; Docker every 10 seconds when the host override is enabled; disk every 30 seconds; processes every 15 seconds; system information every 5 minutes). CPU rates are unavailable until a second counter sample. Metrics are normalized and timestamped in UTC; long-range history is downsampled and old records are removed in bounded batches. Docker is read-only and has no control actions.

## Security and deployment notes

The current Compose deployment listens on all host network interfaces, so devices that can reach the server may open port `8088`. Protect it with the signed login cookie, and allow the port only from trusted LAN devices in the server firewall. Login uses PBKDF2-SHA256 password hashes and has a per-client attempt limit. HTTP traffic is not encrypted; use TLS for production. Health checks pin DNS to a validated address, reject redirects, and block non-public addresses unless the exact hostname is explicitly allowlisted. The Linux host override is intentionally separate because it requires privileged host visibility.

The Docker proxy allows container GET endpoints and denies POST operations. The socket is mounted read-only into the proxy, not the backend; a read-only socket mount alone is not an API permission boundary. Host `/` is mounted read-only for filesystem stats, so a compromised backend could still read host files. Review both privileges before production use.

## Backup, upgrade, and recovery

Before upgrades, stop the backend so SQLite can checkpoint, then copy the database:

```sh
docker compose stop backend
cp data/ctug-monitor.db "data/ctug-monitor.db.backup-$(date +%Y%m%d%H%M%S)"
docker compose up --build -d
```

Migrations run transactionally on startup and are never edited after release. Keep the backup until the new health endpoint and dashboard work. To restore, stop the stack, replace `data/ctug-monitor.db` with the backup, and start Compose again. A failed migration aborts backend startup; restore the backup or fix the migration before restarting.

The frontend is published on host port `8088`. Restrict it with the server firewall or put it behind TLS and access controls. Do not publish port 8000 or expose the Docker proxy. Verify host mounts and the proxy from the actual Ubuntu server; they cannot be validated by the Windows development runtime.

## Troubleshooting

- Backend unhealthy at startup: check `AUTH_PASSWORD_HASH`, `AUTH_SESSION_SECRET`, backend logs, and ownership of `data/` (`10001:10001`).
- No disk/process host data: confirm deployment used `compose.host.yaml` and its `/proc`, `/sys`, and `/` mounts.
- No containers: check `docker-proxy` logs and the host socket path; host Docker access is not enabled by the base Compose file.
- Application checks rejected: use an HTTP(S) URL resolving to public addresses, or add the exact trusted hostname to `HEALTH_CHECK_ALLOWED_HOSTS`.
- Collector failures and freshness are available from the authenticated overview and `/api/events`.

## Tests

```sh
cd backend
python -m unittest discover -s tests -v
```
