from typer.testing import CliRunner

from yt.cli import app
from yt.config import Settings
from yt.doctor import Check, check_settings

runner = CliRunner()


def full_settings(**over):
    base = {"gcp_project_id": "p", "gcp_region": "r", "gcs_bucket": "b",
            "youtube_channel_id": "c", "_env_file": None}
    return Settings(**{**base, **over})


def test_missing_settings_fail():
    results = check_settings(Settings(_env_file=None))
    assert any(not c.ok for c in results)


def test_complete_settings_pass():
    assert all(c.ok for c in check_settings(full_settings()))


def test_prod_with_dev_dataset_flagged():
    results = check_settings(full_settings(env="prod"))
    assert not next(c for c in results if c.name == "dataset matches ENV").ok


def test_doctor_exit_code_nonzero_when_unconfigured(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)  # no .env here
    for v in ("GCP_PROJECT_ID", "GCP_REGION", "GCS_BUCKET", "YOUTUBE_CHANNEL_ID"):
        monkeypatch.delenv(v, raising=False)
    monkeypatch.setattr("yt.doctor.check_adc", lambda: Check("GCP ADC login", False, "skipped", required=False))
    result = runner.invoke(app, ["doctor"])
    assert result.exit_code == 1
    assert "FAIL" in result.output
