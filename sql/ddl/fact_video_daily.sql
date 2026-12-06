-- One row per video per day. impressions and impressions_ctr stay NULL when the API gives none.
CREATE TABLE IF NOT EXISTS `{{dataset}}.fact_video_daily` (
  video_id STRING NOT NULL,
  date DATE NOT NULL,
  views INT64,
  estimated_minutes_watched FLOAT64,
  average_view_duration_s FLOAT64,
  average_view_percentage FLOAT64,
  likes INT64,
  comments INT64,
  shares INT64,
  subscribers_gained INT64,
  subscribers_lost INT64,
  impressions INT64,
  impressions_ctr FLOAT64,
  ingested_at TIMESTAMP NOT NULL,
  source_run_id STRING NOT NULL
)
PARTITION BY date
CLUSTER BY video_id;
