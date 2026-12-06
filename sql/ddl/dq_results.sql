-- One row per data quality check per run.
CREATE TABLE IF NOT EXISTS `{{dataset}}.dq_results` (
  run_id STRING NOT NULL,
  check_name STRING NOT NULL,
  table_name STRING,
  passed BOOL NOT NULL,
  details STRING,
  checked_at TIMESTAMP NOT NULL
);
