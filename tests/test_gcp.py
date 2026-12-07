from typer.testing import CliRunner

from yt.cli import app
from yt.config import Settings
from yt.gcp.bigquery import load_ddl

runner = CliRunner()
EXPECTED = {"dim_video", "dim_thumbnail", "script_versions", "fact_snapshot", "fact_video_daily",
            "fact_traffic_source_daily", "fact_retention_curve", "fact_audience",
            "ingestion_runs", "dq_results", "stg_youtube_videos",
            "stg_youtube_analytics"}


def test_ddl_covers_all_tables_and_fills_dataset():
    s = Settings(gcp_project_id="proj", _env_file=None)
    ddl = load_ddl(s)
    assert set(ddl) == EXPECTED
    for name, sql in ddl.items():
        assert "{{" not in sql
        assert f"`proj.yt_dev_ingestion.{name}`" in sql
        assert "IF NOT EXISTS" in sql  # safe to re-run


def test_every_table_has_lineage_columns():
    for name, sql in load_ddl(Settings(gcp_project_id="p", _env_file=None)).items():
        if name not in ("dq_results", "ingestion_runs", "stg_youtube_videos", "stg_youtube_analytics"):
            assert "ingested_at" in sql and "source_run_id" in sql, name


def test_prod_is_refused():
    assert runner.invoke(app, ["gcp", "init", "--env", "prod"]).exit_code == 2
