# CTUG Server Monitoring Tool --- Implementation Specification

## 1. Project Overview

Build **CTUG Server Monitoring Tool**, an independent, self-hosted monitoring
platform for the CTU Ginatilan Ubuntu server (`ctugwebserver`).

The application must collect, process, store, and visualize server
metrics without depending on Netdata, Prometheus, or another monitoring
engine.

The initial deployment target is the existing Ubuntu server. The system
must monitor the host itself and its Docker workloads while keeping
resource usage low.

### Primary goals

-   Monitor host CPU, memory, storage, network, processes, and uptime.
-   Discover and monitor Docker containers.
-   Monitor deployed applications through configurable HTTP health
    checks.
-   Store historical metrics and events.
-   Display current and historical data in a custom web dashboard.
-   Evaluate configurable alert rules and maintain alert history.
-   Deploy using Docker Compose.
-   Keep the implementation lightweight, understandable, and
    maintainable.

### Non-goals for the initial release

-   Kubernetes monitoring.
-   Multi-server or distributed monitoring.
-   High-availability clustering.
-   A general-purpose metrics query language.
-   Replacing a full enterprise observability platform.
-   Arbitrary remote command execution.
-   A plugin marketplace or complex extension framework.

## 2. Technology Stack

  -----------------------------------------------------------------------
  Area                    Technology              Responsibility
  ----------------------- ----------------------- -----------------------
  Frontend                Vite, HTML, CSS,        Dashboard UI and
                          Vanilla JavaScript      frontend build

  Backend                 Python and FastAPI      HTTP API and
                                                  application
                                                  coordination

  Host metrics            Python standard         Linux metric collection
                          library, `/proc`,       
                          `/sys`                  

  Docker metrics          Docker Engine API       Container discovery and
                                                  statistics

  Database                SQLite                  Metric samples, checks,
                                                  rules, and events

  Charts                  Chart.js                Metric visualization

  Live updates            Server-Sent Events      Push updates to
                          (SSE)                   connected dashboards

  Deployment              Docker Compose          Application deployment

  Reverse proxy           Existing Nginx          Internal routing and
                                                  TLS termination
  -----------------------------------------------------------------------

Use the Python standard library wherever practical. Add dependencies
only when they materially reduce complexity or improve correctness.

## 3. Architecture

Implement a modular monolithic backend and a separate frontend service.

### Backend responsibilities

1.  Run background collectors on configured intervals.
2.  Normalize collector output into consistent metric records.
3.  Persist samples and events to SQLite.
4.  Evaluate alert rules.
5.  Run configured application health checks.
6.  Expose REST endpoints for current and historical data.
7.  Publish dashboard updates through SSE.
8.  Run database retention and cleanup tasks.

### Frontend responsibilities

1.  Display server health and current metrics.
2.  Display historical charts.
3.  Display Docker containers and their resource usage.
4.  Display application health checks.
5.  Manage alert rules and monitored applications.
6.  Display alerts and system events.
7.  Handle loading, empty, stale, and error states.

### Data flow

``` text
Ubuntu host
  ├── /proc and /sys
  ├── Filesystems
  ├── Network interfaces
  ├── Processes
  └── Docker Engine API
          |
          v
    Background collectors
          |
          v
    Metric normalization
          |
          +------> SQLite
          |
          +------> Alert evaluation
          |
          v
    FastAPI REST API and SSE
          |
          v
    Nginx reverse proxy
      ├── frontend service (static assets)
      └── /api/* -> FastAPI backend
              |
              v
    Vanilla JavaScript dashboard
```

The browser uses same-origin HTTP requests to REST endpoints under
`/api` and an `EventSource` connection to `/api/stream`. Nginx serves the
frontend and proxies API and SSE traffic to FastAPI over the private
Compose network. The browser never connects directly to SQLite, the
Docker API, or host metric sources.

Collectors must run independently. A failure in one collector must not
stop other collectors or the API.

## 4. Repository Structure

Use this structure as a starting point. Keep files focused and avoid
creating layers that do not provide a clear benefit.

``` text
ctug-server-monitoring-tool/
├── backend/
│   ├── app/
│   │   ├── api/
│   │   │   ├── overview.py
│   │   │   ├── metrics.py
│   │   │   ├── docker.py
│   │   │   ├── processes.py
│   │   │   ├── services.py
│   │   │   ├── alerts.py
│   │   │   └── events.py
│   │   ├── collectors/
│   │   │   ├── cpu.py
│   │   │   ├── memory.py
│   │   │   ├── disk.py
│   │   │   ├── network.py
│   │   │   ├── docker.py
│   │   │   ├── processes.py
│   │   │   └── system.py
│   │   ├── services/
│   │   │   ├── scheduler.py
│   │   │   ├── metrics.py
│   │   │   ├── alerting.py
│   │   │   ├── health_checks.py
│   │   │   └── retention.py
│   │   ├── database/
│   │   │   ├── connection.py
│   │   │   ├── schema.sql
│   │   │   └── repositories/
│   │   └── main.py
│   ├── tests/
│   ├── requirements.txt
│   └── Dockerfile
├── frontend/
│   ├── index.html
│   ├── package.json
│   ├── vite.config.js
│   ├── pages/
│   ├── css/
│   ├── js/
│   └── Dockerfile
├── data/
├── compose.yaml
├── .env.example
├── .gitignore
└── README.md
```

Do not create empty modules just to match this structure. Add files when
their implementation is needed.

## 5. Monitoring Requirements

### 5.1 CPU

Collect:

-   Overall CPU utilization.
-   Per-core utilization.
-   User, system, idle, iowait, and other available CPU time.
-   Load averages.
-   CPU core count.

Read cumulative counters from `/proc/stat`.

Calculate utilization using the difference between two readings. Do not
treat cumulative counters as percentages.

Requirements:

-   Keep the previous counter reading in memory.
-   Calculate usage from counter deltas.
-   Handle the first reading without reporting a misleading value.
-   Handle counter resets or invalid deltas safely.
-   Report unavailable data explicitly.

### 5.2 Memory and Swap

Read `/proc/meminfo`.

Collect:

-   Total memory.
-   Available memory.
-   Used memory.
-   Cached and buffered memory where available.
-   Total swap.
-   Used swap.
-   Available swap.

Use `MemAvailable` when calculating practical memory availability. Do
not calculate used memory as simply total minus free memory.

### 5.3 Disk and Filesystems

Collect:

-   Filesystem mount point.
-   Filesystem type.
-   Total capacity.
-   Used capacity.
-   Available capacity.
-   Usage percentage.
-   Disk read and write bytes.
-   Read and write operation counts where available.

Use filesystem statistics for capacity and `/proc/diskstats` for
block-device I/O.

Requirements:

-   Exclude pseudo-filesystems from the normal storage overview.
-   Handle inaccessible mounts.
-   Avoid double-counting bind mounts and duplicate devices.
-   Identify devices and mount points consistently.
-   Do not run expensive disk scans during frequent collection.

### 5.4 Network

Read `/proc/net/dev` or equivalent Linux interface counters.

Collect per interface:

-   Received bytes.
-   Transmitted bytes.
-   Received packets.
-   Transmitted packets.
-   Receive errors and drops.
-   Transmit errors and drops.
-   Receive rate.
-   Transmit rate.

Calculate rates from counter differences and elapsed time.

Requirements:

-   Identify interfaces by name.
-   Handle interface removal and reappearance.
-   Handle counter resets.
-   Do not assume a fixed interface name.
-   Include bridge interfaces where useful.
-   Avoid counting the same traffic twice in aggregate totals.

### 5.5 Processes

Collect a bounded list of processes with:

-   PID.
-   Process name.
-   CPU usage where reliably available.
-   Resident memory.
-   User where available.

Do not scan process information more frequently than necessary. Avoid
expensive full process scans on every API request.

### 5.6 System Information

Collect:

-   Hostname.
-   Operating system and version.
-   Kernel version.
-   Architecture.
-   CPU count.
-   System uptime.
-   Boot time.

Refresh relatively static system information less frequently than live
metrics.

### 5.7 Docker

Use the Docker Engine API. Do not expose Docker access to the frontend.

Collect:

-   Container ID.
-   Container name.
-   Image.
-   State and status.
-   Health status when available.
-   Created and started timestamps.
-   Restart count when available.
-   CPU usage.
-   Memory usage and limit.
-   Network receive and transmit counters.
-   Block read and write counters.

Requirements:

-   Discover containers dynamically.
-   Handle stopped and removed containers.
-   Handle containers without health checks.
-   Handle missing or incomplete statistics.
-   Calculate CPU percentages from successive Docker counter readings.
-   Handle container restarts and counter resets.
-   Do not assume container IDs or names are fixed.

The Docker socket must not be mounted into a public-facing frontend. If
the backend needs Docker socket access, place a restricted Docker API
proxy between the backend and the socket, or implement another
least-privilege access method. Document the security trade-off.

### 5.8 Application Health Checks

Allow administrators to configure HTTP or HTTPS health checks.

Each monitored service should support:

-   Display name.
-   URL.
-   Enabled or disabled state.
-   Check interval.
-   Timeout.
-   Expected status code or accepted status-code range.
-   Optional expected response text, if needed.

Collect:

-   Availability.
-   HTTP status code.
-   Response time.
-   Last successful check.
-   Last checked timestamp.
-   Consecutive failures.

Requirements:

-   Apply strict request timeouts.
-   Limit concurrent checks.
-   Validate URLs.
-   Prevent checks against unauthorized internal or external
    destinations.
-   Do not follow redirects to disallowed destinations.
-   Never expose arbitrary URL fetching as an unauthenticated endpoint.

## 6. Collection Scheduler

Run collectors in the backend process using a controlled background
scheduler.

Initial default intervals:

  Collector                       Interval
  --------------------------- ------------
  CPU                            5 seconds
  Memory                         5 seconds
  Network                        5 seconds
  Disk I/O                       5 seconds
  Docker                        10 seconds
  Disk capacity                 30 seconds
  Application health checks     30 seconds
  Processes                     15 seconds
  System information             5 minutes

Intervals must be configurable.

Requirements:

-   Do not start duplicate scheduler instances.
-   Do not run overlapping executions of the same collector.
-   Keep collectors independent.
-   Record the last successful collection time.
-   Record collector errors without crashing the scheduler.
-   Use bounded work queues if asynchronous tasks are needed.
-   Shut down background tasks cleanly.
-   Keep API request handlers independent from metric collection.

The dashboard must read collected data. It must never trigger a new
system collection for every page request.

## 7. Metric Model and Storage

Use SQLite initially. Keep database access centralized and use explicit
repository functions.

### 7.1 Tables

Create these tables:

#### `metric_samples`

Stores general host metrics such as CPU, memory, load, and uptime.

Suggested fields:

-   `id`
-   `metric_name`
-   `metric_value`
-   `unit`
-   `recorded_at`

#### `disk_samples`

Stores filesystem and disk metrics.

Suggested fields:

-   `id`
-   `device`
-   `mount_point`
-   `metric_name`
-   `metric_value`
-   `unit`
-   `recorded_at`

#### `network_samples`

Stores network interface counters and rates.

Suggested fields:

-   `id`
-   `interface`
-   `metric_name`
-   `metric_value`
-   `unit`
-   `recorded_at`

#### `container_samples`

Stores Docker resource metrics.

Suggested fields:

-   `id`
-   `container_id`
-   `container_name`
-   `metric_name`
-   `metric_value`
-   `unit`
-   `recorded_at`

#### `service_checks`

Stores application health-check results.

Suggested fields:

-   `id`
-   `service_id`
-   `status`
-   `status_code`
-   `response_time_ms`
-   `error_message`
-   `checked_at`

#### `monitored_services`

Stores configured application health checks.

Suggested fields:

-   `id`
-   `name`
-   `url`
-   `enabled`
-   `interval_seconds`
-   `timeout_seconds`
-   `expected_status`
-   `created_at`
-   `updated_at`

#### `alert_rules`

Stores configurable alert conditions.

Suggested fields:

-   `id`
-   `name`
-   `metric_name`
-   `operator`
-   `threshold`
-   `duration_seconds`
-   `severity`
-   `enabled`
-   `created_at`
-   `updated_at`

#### `alert_events`

Stores alert state transitions and history.

Suggested fields:

-   `id`
-   `rule_id`
-   `status`
-   `message`
-   `triggered_at`
-   `resolved_at`
-   `last_updated_at`

#### `system_events`

Stores collector errors, container changes, service state changes, and
other relevant events.

Suggested fields:

-   `id`
-   `event_type`
-   `severity`
-   `message`
-   `details`
-   `recorded_at`

Add indexes for timestamps and frequently filtered fields.

### 7.2 Storage rules

-   Keep schema changes in ordered, numbered SQL migration files under
    `backend/app/database/migrations/`; do not edit migrations after they
    have been applied.
-   Track applied migration versions and UTC application timestamps in a
    `schema_migrations` table.
-   On backend startup, apply pending migrations in order, recording each
    version transactionally. Serialize migration writes and fail startup
    with a clear error if a migration fails.
-   Keep the migration runner small and SQLite-specific; do not add an
    ORM or third-party migration framework for the initial release.
-   Store timestamps in UTC.
-   Use consistent metric names and units.
-   Use transactions for related writes.
-   Use parameterized SQL queries.
-   Avoid unbounded queries.
-   Paginate event and alert history.
-   Configure SQLite for safe concurrent access.
-   Use a single controlled database write path where practical.
-   Do not keep a database transaction open while collecting metrics or
    making network requests.

### 7.3 Retention

Initial defaults:

  Data                          Retention
  --------------------------- -----------
  Raw metric samples              14 days
  Aggregated metric samples       90 days
  Service checks                  30 days
  Alert events                   180 days
  System events                   90 days

Implement periodic cleanup in bounded batches.

If historical aggregation is implemented, retain useful rollups before
deleting raw samples. Retention values must be configurable.

## 8. Metric Processing and Aggregation

Normalize all collector results before persistence.

Each metric sample must have:

-   Metric name.
-   Numeric value.
-   Unit.
-   Timestamp.
-   Optional source identifier, such as interface, mount point, or
    container ID.

Support historical query ranges such as:

-   Last 15 minutes.
-   Last hour.
-   Last 6 hours.
-   Last 24 hours.
-   Last 7 days.
-   Custom time range.

Do not return every raw sample for long time ranges. Aggregate or
downsample data to keep API responses and charts efficient.

Use consistent units in the API. Document whether values are bytes,
bytes per second, percentages, seconds, or milliseconds.

## 9. Alert Engine

Implement threshold-based alerts first.

Supported conditions:

-   Greater than.
-   Greater than or equal to.
-   Less than.
-   Less than or equal to.
-   Service unavailable.
-   Container stopped or unhealthy.

Each rule should support:

-   Name.
-   Metric or target.
-   Operator.
-   Threshold or expected state.
-   Evaluation duration.
-   Severity.
-   Enabled state.

Requirements:

-   Avoid triggering alerts from one temporary sample when a duration is
    configured.
-   Prevent duplicate active events for the same rule and target.
-   Record trigger and resolution transitions.
-   Preserve alert history.
-   Handle missing metrics as unknown, not zero.
-   Evaluate rules using collected data, not dashboard requests.

Initial alert examples:

-   CPU usage above 90% for 5 minutes.
-   Memory usage above 90% for 5 minutes.
-   Filesystem usage above 85%.
-   Docker container unexpectedly stopped.
-   Application health check failing consecutively.
-   Collector not reporting data within its expected interval.

Notifications can be added later. Do not make email, SMS, or third-party
notification integrations a requirement for the MVP.

## 10. REST API

Use versioned API routes under `/api`.

### Overview

  Method   Endpoint          Purpose
  -------- ----------------- ---------------------------------
  GET      `/api/overview`   Current host health and summary

### System

  Method   Endpoint           Purpose
  -------- ------------------ ---------------------------
  GET      `/api/system`      Static system information
  GET      `/api/processes`   Current process summary

### Metrics

  Method   Endpoint                 Purpose
  -------- ------------------------ -----------------
  GET      `/api/metrics/cpu`       CPU samples
  GET      `/api/metrics/memory`    Memory samples
  GET      `/api/metrics/disk`      Disk samples
  GET      `/api/metrics/network`   Network samples

Metric endpoints should accept validated time-range and interval
parameters.

### Docker

  Method   Endpoint                        Purpose
  -------- ------------------------------- -------------------------------
  GET      `/api/docker/containers`        Container list
  GET      `/api/docker/containers/{id}`   Container details and history

### Applications

  Method   Endpoint                       Purpose
  -------- ------------------------------ ----------------------------
  GET      `/api/services`                Monitored services
  POST     `/api/services`                Add a monitored service
  PATCH    `/api/services/{id}`           Update a monitored service
  DELETE   `/api/services/{id}`           Remove a monitored service
  GET      `/api/services/{id}/history`   Service check history

### Alerts and events

  Method   Endpoint                  Purpose
  -------- ------------------------- ---------------------------------
  GET      `/api/alerts`             Alert history and active alerts
  GET      `/api/alert-rules`        Configured rules
  POST     `/api/alert-rules`        Create a rule
  PATCH    `/api/alert-rules/{id}`   Update a rule
  DELETE   `/api/alert-rules/{id}`   Delete a rule
  GET      `/api/events`             System event history

### Live updates

  Method   Endpoint        Purpose
  -------- --------------- ---------------------------
  GET      `/api/stream`   Server-Sent Events stream

Requirements:

-   Validate all request parameters.
-   Return consistent JSON response shapes.
-   Use appropriate HTTP status codes.
-   Return useful error messages without exposing stack traces.
-   Protect management endpoints with authentication.
-   Apply pagination to historical records.
-   Do not expose secrets, environment variables, or unrestricted host
    details.

## 11. Frontend Requirements

Use Vite for frontend development and production builds, with HTML, CSS,
and plain JavaScript. Do not introduce a frontend framework or
TypeScript. Keep the existing `pages/`, `css/`, and `js/` organization;
Vite should build the frontend to static assets in `dist/`. Use Chart.js
for charts.

### Navigation

1.  Overview
2.  CPU
3.  Memory
4.  Storage
5.  Network
6.  Docker
7.  Processes
8.  Applications
9.  Alerts
10. Events
11. Settings

### Overview page

Display:

-   Host online or offline status.
-   CPU usage.
-   Memory usage.
-   Storage usage.
-   Network receive and transmit rates.
-   System uptime.
-   Running, stopped, and unhealthy container counts.
-   Application availability summary.
-   Active alerts.
-   Recent system events.

### Detail pages

Each metric page should display:

-   Current value.
-   Historical chart.
-   Time-range selector.
-   Relevant breakdowns.
-   Collection freshness.
-   Clear unavailable and error states.

### Docker page

Display:

-   Container name.
-   Image.
-   State.
-   Health status.
-   CPU usage.
-   Memory usage.
-   Network traffic.
-   Restart information when available.

Do not expose destructive container actions in the initial release.
Monitoring should remain read-only.

### Applications page

Allow administrators to:

-   Add monitored services.
-   Edit service configuration.
-   Enable or disable checks.
-   View availability.
-   View response-time history.
-   View recent failures.

### Alerts page

Display active and resolved alerts, severity, target, trigger time, and
resolution time.

### UI requirements

-   Responsive on desktop, tablet, and mobile.
-   Clear visual hierarchy.
-   Compact but readable information density.
-   Consistent spacing and typography.
-   Accessible labels and keyboard navigation.
-   Loading, empty, stale, and error states.
-   Avoid unnecessary animations.
-   Avoid gradients, excessive decoration, and distracting effects.
-   Use a restrained Ubuntu-inspired orange accent if appropriate.

Load current data from REST endpoints and use SSE for live updates where
useful. Reconnect SSE safely after connection loss.

### Frontend/backend communication

-   The frontend makes same-origin `fetch()` requests to backend REST
    endpoints under `/api`; it does not call collectors or the database.
-   The frontend opens an `EventSource` connection to `/api/stream` for
    live updates and reconnects after disconnects.
-   During local development, Vite proxies `/api/*` to the FastAPI
    development server so browser requests remain same-origin.
-   In production, the existing Nginx reverse proxy routes frontend
    requests to the frontend service and proxies `/api/*`, including SSE,
    to FastAPI over the private Compose network. Do not publish the
    backend port directly unless deployment requires it.
-   Authentication must protect API and SSE access; browser requests
    must not receive Docker socket or host-level access.

## 12. Security Requirements

This application monitors a host and must be treated as a privileged
infrastructure application.

-   Require authentication before exposing monitoring data.
-   Protect all configuration and management endpoints.
-   Do not expose the Docker socket to the browser.
-   Prefer a restricted Docker API proxy with only required read-only
    endpoints.
-   If direct Docker socket access is used, document that it grants
    substantial host control even when the socket is mounted read-only.
-   Do not provide arbitrary shell execution.
-   Validate and restrict health-check URLs to prevent SSRF.
-   Restrict dashboard access to trusted networks or an authenticated
    access layer.
-   Do not expose the API directly to the public internet.
-   Store secrets outside source control.
-   Use secure password hashing.
-   Apply request timeouts and sensible request limits.
-   Avoid returning sensitive host configuration.
-   Keep dependencies minimal and updated.

## 13. Docker Deployment

Deploy the backend and frontend as separate services using Docker
Compose.

Requirements:

-   Use a dedicated Compose network.
-   Persist SQLite data using a host directory or named volume.
-   Run containers with the least privileges possible.
-   Use non-root users where practical.
-   Add health checks.
-   Use restart policies.
-   Set reasonable CPU and memory limits after measuring actual usage.
-   Do not publish the backend API directly to the host unless required.
-   Route external access through the existing Nginx reverse proxy.
-   Configure Nginx to serve the frontend and proxy `/api/*` requests,
    including SSE, to the backend over the private Compose network.
-   Build frontend assets with Vite; the production frontend service
    serves the generated static files.
-   Document required host mounts and permissions.
-   Ensure the monitoring application can read host metrics from the
    intended host paths, not its own container namespace.

The backend may require host PID visibility and read-only mounts for
`/proc`, `/sys`, and selected host paths. Validate every mount and
permission requirement instead of adding broad privileges by default.

Docker API access must use the restricted access approach selected for
the deployment.

Provide:

-   `compose.yaml`
-   Backend `Dockerfile`
-   Frontend `Dockerfile`
-   `.env.example`
-   `.gitignore`
-   Deployment and upgrade instructions.

Do not put real credentials in `.env.example`.

## 14. Reliability and Performance

-   Collect metrics in the background.
-   Do not collect metrics inside API request handlers.
-   Keep collector failures isolated.
-   Bound memory usage and queues.
-   Avoid overlapping collector runs.
-   Avoid unnecessary database writes.
-   Use indexed queries.
-   Downsample long-range chart data.
-   Use request timeouts for Docker and HTTP health checks.
-   Record collection timestamps and errors.
-   Handle missing, stale, or invalid measurements explicitly.
-   Recover collectors after transient errors.
-   Shut down background tasks cleanly.
-   Ensure a database cleanup task cannot block metric collection for an
    extended period.

The monitoring application must have a small and predictable resource
footprint. Measure its CPU and memory usage during testing.

## 15. Testing Requirements

Testing is mandatory for every implemented module. A module is not
complete until its behavior, important edge cases, and failure handling
are tested and its tests pass independently.

### 15.1 Core principles

-   Test behavior, not implementation details.
-   Cover normal, boundary, invalid, and failure scenarios with
    deterministic test data.
-   Mock Linux files, Docker API responses, network requests, and other
    external dependencies.
-   Never depend on the production server or a real Docker daemon during
    unit tests.
-   Keep tests isolated and repeatable; avoid shared mutable state.
-   Test calculations independently from data collection.
-   Test error handling and recovery behavior.
-   Do not add meaningless tests solely to increase coverage.

### 15.2 Mandatory coverage

Prioritize tests for:

-   CPU, memory, disk, and network calculations and Linux metric parsing.
-   Docker statistics calculations.
-   Metric normalization and aggregation.
-   Alert thresholds, durations, and state transitions.
-   Database transactions and data integrity.
-   Retention and cleanup.
-   Scheduler execution and collector failure isolation.
-   Health-check validation and timeout handling.
-   API authentication, authorization, and input validation.

Every collector must cover missing and malformed source data, empty
results, invalid values, counter resets, zero elapsed time, first
collection, unavailable sources, temporary failures, and recovery after
failure where applicable.

### 15.3 Test isolation

-   Use temporary SQLite databases.
-   Mock filesystem and Linux system inputs, Docker API responses, and
    HTTP health-check responses.
-   Freeze or control time when testing durations and retention.
-   Avoid shared mutable state between tests.

### 15.4 Coverage targets

Measure branch coverage where practical. Target:

-   Metric calculations: 100%.
-   Alert engine: at least 95%.
-   Collectors: at least 90%.
-   Database operations: at least 90%.
-   Scheduler: at least 85%.
-   API: at least 85%.

### 15.5 Completion requirements

-   Test each module's normal behavior, important edge cases, and
    failure handling.
-   Verify its tests pass independently and related existing tests
    continue to pass.
-   Run the full test suite before completing each implementation phase.

## 16. Implementation Phases

Implement the project incrementally. Each phase must leave the
application in a working state.

### Phase 1 --- Project foundation

-   Inspect the repository and existing project conventions.
-   Set up the backend and frontend.
-   Set up Vite with plain JavaScript, Chart.js, and a development proxy
    for backend `/api/*` routes.
-   Set up FastAPI and SQLite.
-   Add SQLite connection handling and the initial versioned SQL
    migration for the schema.
-   Apply pending migrations during backend startup and test the
    migration runner.
-   Add Docker Compose deployment.
-   Route production frontend REST and SSE requests through Nginx to
    FastAPI.
-   Add basic health endpoints.
-   Add a minimal responsive dashboard.

Acceptance criteria:

-   Application starts using Docker Compose.
-   Vite builds the plain-JavaScript frontend, and production REST/SSE
    requests reach the backend through Nginx.
-   Database persists after container recreation.
-   Migrations apply once and the recorded schema version is available.
-   Health endpoint reports application status.

### Phase 2 --- Host monitoring MVP

Implement CPU, memory, disk, network, and system collectors.

-   Add background scheduling.
-   Normalize and persist samples.
-   Add overview and metric APIs.
-   Display current metrics and historical charts.
-   Add collection freshness indicators.

Acceptance criteria:

-   Metrics are collected without dashboard requests.
-   Current metrics update automatically.
-   Historical samples are stored and queried.
-   Missing metrics are not represented as zero.
-   One collector failure does not stop other collectors.

### Phase 3 --- Docker monitoring

-   Add Docker API access.
-   Discover containers dynamically.
-   Collect container state and resource statistics.
-   Persist container samples.
-   Add Docker API endpoints.
-   Add the Docker dashboard.

Acceptance criteria:

-   Running and stopped containers are represented correctly.
-   Container resource metrics are displayed.
-   Container restarts and missing statistics are handled.
-   Docker monitoring failure does not affect host collectors.

### Phase 4 --- Historical data and retention

-   Add time-range filtering.
-   Add bounded queries and pagination.
-   Add aggregation or downsampling.
-   Add configurable retention.
-   Add periodic cleanup.

Acceptance criteria:

-   Long time ranges do not return excessive raw samples.
-   Retention runs automatically.
-   Historical data remains available according to configured retention.

### Phase 5 --- Application monitoring

-   Add monitored-service configuration.
-   Add HTTP health checks.
-   Store status and response-time history.
-   Add application dashboard.

Acceptance criteria:

-   Administrators can add, edit, enable, and disable checks.
-   Timeouts and invalid URLs are handled safely.
-   Failed checks do not block other collectors.

### Phase 6 --- Alerting and events

-   Add alert rules.
-   Add threshold evaluation.
-   Add alert state transitions.
-   Record collector and service events.
-   Add alert and event pages.

Acceptance criteria:

-   Rules support thresholds and evaluation duration.
-   Duplicate active alerts are prevented.
-   Resolved alerts retain their history.
-   Missing metrics do not trigger false threshold values.

### Phase 7 --- Production hardening

-   Add authentication and authorization.
-   Restrict network access.
-   Review Docker API permissions.
-   Add health checks and resource limits.
-   Add database backup instructions.
-   Test restart and recovery behavior.
-   Document deployment, configuration, upgrades, and troubleshooting.

Acceptance criteria:

-   Unauthenticated users cannot access protected data or management
    endpoints.
-   Backend and frontend are not unnecessarily exposed.
-   Persistent data survives container recreation.
-   The application recovers after a backend restart.
-   Resource consumption is measured and documented.

## 17. Configuration

Use environment variables only for deployment-specific settings and
secrets.

Provide documented defaults for:

-   Database path.
-   Collection intervals.
-   Metric retention.
-   Application host and port.
-   Authentication configuration.
-   Docker API endpoint.
-   Logging level.

Do not create unnecessary environment-variable fallbacks or duplicate
configuration sources.

Use a clear configuration validation step during application startup.

## 18. Logging and Diagnostics

Use structured application logs.

Log:

-   Application startup and shutdown.
-   Collector success or failure.
-   Database errors.
-   Docker API errors.
-   Health-check failures.
-   Alert state changes.
-   Retention execution.

Do not log passwords, tokens, or sensitive configuration.

Provide a diagnostic endpoint that reports application health, database
availability, and collector freshness without exposing sensitive
information.

## 19. Documentation

The README must explain:

-   Project purpose and architecture.
-   Requirements.
-   Repository structure.
-   Local development setup.
-   Docker Compose deployment.
-   Environment configuration.
-   Host metric access and permissions.
-   Docker API security model.
-   Database persistence and backup.
-   Schema migration behavior and safe upgrade procedure.
-   Metric collection intervals.
-   Retention behavior.
-   API overview.
-   Troubleshooting.
-   Upgrade and recovery procedures.

Document important design decisions and operational limitations.

## 20. Coding-Agent Instructions

Before making changes:

1.  Inspect the existing repository, files, dependencies, and
    conventions.
2.  Read and follow the repository's `AGENTS.md` and applicable agent
    skills.
3.  Identify existing functionality that should be preserved.
4.  Present a concise implementation plan before substantial changes.

While implementing:

-   Follow KISS, YAGNI, DRY, and separation of concerns.
-   Prefer clear, beginner-readable code.
-   Use descriptive names.
-   Keep functions focused and reasonably short.
-   Keep frontend, backend, collectors, and database responsibilities
    separate.
-   Prefer standard-library functionality when practical.
-   Avoid unnecessary abstractions, layers, dependencies, and
    configuration.
-   Avoid broad rewrites and unrelated changes.
-   Do not leave placeholder implementations presented as complete
    functionality.
-   Add tests for important calculations, error cases, and API behavior.
-   Keep documentation aligned with actual implementation.

Implement one phase at a time. Run the full test suite before completing
each phase, fix failures, and verify that existing functionality remains
intact.

Do not claim a phase is complete unless its acceptance criteria have
been tested.

## 21. Definition of Done

The initial production-ready release is complete when:

-   The application deploys using Docker Compose.
-   Host CPU, memory, disk, network, and uptime are monitored.
-   Docker containers and their resource usage are monitored.
-   Configured applications receive health checks.
-   Current and historical metrics are available.
-   Retention and cleanup work automatically.
-   Alert rules trigger and resolve correctly.
-   The dashboard updates without full-page reloads.
-   Authentication protects monitoring and management endpoints.
-   Docker access is restricted and documented.
-   Persistent data survives container recreation and restart.
-   Tests cover important collectors, calculations, database behavior,
    and APIs.
-   Deployment, backup, upgrade, and troubleshooting documentation is
    complete.
