-- One row per transcript version. text is NULL unless status = 'ok'.
CREATE TABLE IF NOT EXISTS `{{dataset}}.script_versions` (
  video_id STRING NOT NULL,
  version INT64 NOT NULL,
  gcs_uri STRING,
  text STRING,
  text_sha256 STRING,
  word_count INT64,
  caption_track_id STRING,
  caption_language STRING,
  caption_kind STRING,   -- 'standard' or 'asr'
  status STRING NOT NULL, -- 'ok', 'unavailable', 'error'
  status_reason STRING,
  captured_at TIMESTAMP,
  ingested_at TIMESTAMP NOT NULL,
  source_run_id STRING NOT NULL
)
CLUSTER BY video_id;
