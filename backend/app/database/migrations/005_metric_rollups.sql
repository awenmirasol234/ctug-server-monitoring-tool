CREATE TABLE metric_rollups (
    category TEXT NOT NULL,
    source_id TEXT NOT NULL,
    metric_name TEXT NOT NULL,
    unit TEXT NOT NULL,
    bucket_start TEXT NOT NULL,
    min_value REAL NOT NULL,
    avg_value REAL NOT NULL,
    max_value REAL NOT NULL,
    sample_count INTEGER NOT NULL,
    PRIMARY KEY (category, source_id, metric_name, bucket_start)
);
CREATE INDEX metric_rollups_metric_time ON metric_rollups(metric_name, bucket_start);
