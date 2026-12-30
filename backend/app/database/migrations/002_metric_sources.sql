ALTER TABLE metric_samples ADD COLUMN source_id TEXT;
CREATE INDEX metric_samples_source_time ON metric_samples(source_id, recorded_at);
