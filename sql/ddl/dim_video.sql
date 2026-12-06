-- One row per video. {{dataset}} is filled in by `yt gcp init`.
CREATE TABLE IF NOT EXISTS `{{dataset}}.dim_video` (
  video_id STRING NOT NULL,
  title STRING,
  description STRING,
  published_at TIMESTAMP,
  duration_s INT64,
  tags ARRAY<STRING>,
  category_id STRING,
  privacy_status STRING,
  current_thumbnail_url STRING,
  ingested_at TIMESTAMP NOT NULL,
  source_run_id STRING NOT NULL
)
CLUSTER BY video_id;
