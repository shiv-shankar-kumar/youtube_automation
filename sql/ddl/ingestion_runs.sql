-- One row per job run. run_id is the key; rows are written by the job itself.
CREATE TABLE IF NOT EXISTS `{{dataset}}.ingestion_runs` (
  run_id STRING NOT NULL,
  job STRING NOT NULL,
  mode STRING,
  started_at TIMESTAMP NOT NULL,
  finished_at TIMESTAMP,
  status STRING NOT NULL,
  rows_read INT64,
  rows_written INT64,
  api_calls INT64,
  error STRING
)
PARTITION BY DATE(started_at);
