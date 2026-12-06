CREATE TABLE IF NOT EXISTS `{{dataset}}.fact_traffic_source_daily` (
  video_id STRING NOT NULL,
  date DATE NOT NULL,
  traffic_source_type STRING NOT NULL,
  views INT64,
  estimated_minutes_watched FLOAT64,
  ingested_at TIMESTAMP NOT NULL,
  source_run_id STRING NOT NULL
)
PARTITION BY date
CLUSTER BY video_id;
