-- Staging: one row per API response page, stored as received (JSON text) with the query used.
CREATE TABLE IF NOT EXISTS `{{dataset}}.stg_youtube_analytics` (
  run_id STRING NOT NULL,
  ingested_at TIMESTAMP NOT NULL,
  report_type STRING NOT NULL,  -- video_daily, traffic_daily, retention, audience_<dimension>
  video_id STRING,              -- NULL for channel-level reports
  range_label STRING,           -- audience only: lifetime or last_365d
  query_json STRING NOT NULL,
  response_json STRING NOT NULL
)
PARTITION BY DATE(ingested_at)
CLUSTER BY report_type, video_id;
