-- One row per thumbnail version. A new sha256 for the same video = a new version.
CREATE TABLE IF NOT EXISTS `{{dataset}}.dim_thumbnail` (
  video_id STRING NOT NULL,
  version INT64 NOT NULL,
  gcs_uri STRING,
  sha256 STRING,
  phash STRING,
  width INT64,
  height INT64,
  source_url STRING,
  captured_at TIMESTAMP,
  ingested_at TIMESTAMP NOT NULL,
  source_run_id STRING NOT NULL
)
CLUSTER BY video_id;
