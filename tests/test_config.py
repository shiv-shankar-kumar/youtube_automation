from yt.config import Settings


def test_defaults_to_dev(monkeypatch):
    monkeypatch.delenv("ENV", raising=False)
    s = Settings(_env_file=None)
    assert s.env == "dev"
    assert s.bq_dataset == "yt_dev_ingestion"


def test_reads_environment(monkeypatch):
    monkeypatch.setenv("GCP_PROJECT_ID", "my-proj")
    monkeypatch.setenv("MAX_API_CALLS_PER_RUN", "50")
    s = Settings(_env_file=None)
    assert s.gcp_project_id == "my-proj"
    assert s.max_api_calls_per_run == 50
