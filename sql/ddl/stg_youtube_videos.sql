-- Staging: one row per video per run, raw API item stored as JSON text, untouched.
CREATE TABLE IF NOT EXISTS `{{dataset}}.stg_youtube_videos` (
  run_id STRING NOT NULL,
  ingested_at TIMESTAMP NOT NULL,
  video_id STRING NOT NULL,
  raw_json STRING NOT NULL
)
PARTITION BY DATE(ingested_at)
CLUSTER BY video_id;
