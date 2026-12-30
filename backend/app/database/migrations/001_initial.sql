CREATE TABLE metric_samples (
    id INTEGER PRIMARY KEY,
    metric_name TEXT NOT NULL,
    metric_value REAL NOT NULL,
    unit TEXT NOT NULL,
    recorded_at TEXT NOT NULL
);
CREATE INDEX metric_samples_name_time ON metric_samples(metric_name, recorded_at);

CREATE TABLE disk_samples (
    id INTEGER PRIMARY KEY,
    device TEXT,
    mount_point TEXT,
    metric_name TEXT NOT NULL,
    metric_value REAL NOT NULL,
    unit TEXT NOT NULL,
    recorded_at TEXT NOT NULL
);
CREATE INDEX disk_samples_time ON disk_samples(recorded_at);

CREATE TABLE network_samples (
    id INTEGER PRIMARY KEY,
    interface TEXT NOT NULL,
    metric_name TEXT NOT NULL,
    metric_value REAL NOT NULL,
    unit TEXT NOT NULL,
    recorded_at TEXT NOT NULL
);
CREATE INDEX network_samples_interface_time ON network_samples(interface, recorded_at);

CREATE TABLE container_samples (
    id INTEGER PRIMARY KEY,
    container_id TEXT NOT NULL,
    container_name TEXT NOT NULL,
    metric_name TEXT NOT NULL,
    metric_value REAL NOT NULL,
    unit TEXT NOT NULL,
    recorded_at TEXT NOT NULL
);
CREATE INDEX container_samples_id_time ON container_samples(container_id, recorded_at);

CREATE TABLE monitored_services (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    url TEXT NOT NULL,
    enabled INTEGER NOT NULL DEFAULT 1,
    interval_seconds INTEGER NOT NULL DEFAULT 30,
    timeout_seconds INTEGER NOT NULL DEFAULT 5,
    expected_status TEXT NOT NULL DEFAULT '200',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE service_checks (
    id INTEGER PRIMARY KEY,
    service_id INTEGER NOT NULL REFERENCES monitored_services(id) ON DELETE CASCADE,
    status TEXT NOT NULL,
    status_code INTEGER,
    response_time_ms REAL,
    error_message TEXT,
    checked_at TEXT NOT NULL
);
CREATE INDEX service_checks_service_time ON service_checks(service_id, checked_at);

CREATE TABLE alert_rules (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    metric_name TEXT NOT NULL,
    operator TEXT NOT NULL,
    threshold REAL,
    duration_seconds INTEGER NOT NULL DEFAULT 0,
    severity TEXT NOT NULL DEFAULT 'warning',
    enabled INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE alert_events (
    id INTEGER PRIMARY KEY,
    rule_id INTEGER REFERENCES alert_rules(id) ON DELETE SET NULL,
    target TEXT,
    status TEXT NOT NULL,
    message TEXT NOT NULL,
    triggered_at TEXT NOT NULL,
    resolved_at TEXT,
    last_updated_at TEXT NOT NULL
);
CREATE INDEX alert_events_status_time ON alert_events(status, triggered_at);

CREATE TABLE system_events (
    id INTEGER PRIMARY KEY,
    event_type TEXT NOT NULL,
    severity TEXT NOT NULL,
    message TEXT NOT NULL,
    details TEXT,
    recorded_at TEXT NOT NULL
);
CREATE INDEX system_events_time ON system_events(recorded_at);
