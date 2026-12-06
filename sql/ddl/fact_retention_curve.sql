CREATE TABLE IF NOT EXISTS `{{dataset}}.fact_retention_curve` (
  video_id STRING NOT NULL,
  elapsed_video_time_ratio FLOAT64 NOT NULL,
  audience_watch_ratio FLOAT64,
  relative_retention_performance FLOAT64,
  captured_at TIMESTAMP NOT NULL,
  ingested_at TIMESTAMP NOT NULL,
  source_run_id STRING NOT NULL
)
CLUSTER BY video_id;
