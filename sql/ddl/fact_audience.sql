-- scope = 'channel' (video_id NULL) or 'video'. dimension: age, gender, country, device.
CREATE TABLE IF NOT EXISTS `{{dataset}}.fact_audience` (
  scope STRING NOT NULL,
  video_id STRING,
  date_range STRING NOT NULL,
  dimension STRING NOT NULL,
  value STRING NOT NULL,
  viewer_percentage FLOAT64,
  ingested_at TIMESTAMP NOT NULL,
  source_run_id STRING NOT NULL
);
