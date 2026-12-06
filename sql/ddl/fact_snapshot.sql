-- One row per video per snapshot. offset_label: +1h +6h +24h +48h +7d +15d +30d backfill adhoc.
CREATE TABLE IF NOT EXISTS `{{dataset}}.fact_snapshot` (
  video_id STRING NOT NULL,
  captured_at TIMESTAMP NOT NULL,
  offset_label STRING NOT NULL,
  view_count INT64,
  like_count INT64,
  comment_count INT64,
  ingested_at TIMESTAMP NOT NULL,
  source_run_id STRING NOT NULL
)
PARTITION BY DATE(captured_at)
CLUSTER BY video_id;
