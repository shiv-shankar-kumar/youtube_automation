"""Health checks behind `yt doctor`. Read-only: nothing is created or changed anywhere."""
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from yt.config import Settings

REQUIRED_SETTINGS = ["gcp_project_id", "gcp_region", "gcs_bucket", "youtube_channel_id"]


@dataclass
class Check:
    name: str
    ok: bool
    detail: str
    required: bool = True  # a failed non-required check is a warning, not an error


def check_settings(s: Settings) -> list[Check]:
    """Required values must be filled in .env (we only report names, never values)."""
    checks = []
    for field in REQUIRED_SETTINGS:
        filled = bool(getattr(s, field))
        checks.append(Check(f"setting {field.upper()}", filled, "set" if filled else "missing"))
    # Guard against dev/prod mix-ups: the dataset name should match ENV.
    expected = f"yt_{s.env}_ingestion"
    checks.append(Check("dataset matches ENV", s.bq_dataset == expected,
                        f"ENV={s.env}, BQ_DATASET={s.bq_dataset} (expected {expected})"))
    return checks


def check_tools() -> list[Check]:
    """Command-line tools we rely on."""
    return [Check(f"tool {t}", shutil.which(t) is not None,
                  shutil.which(t) or "not found") for t in ("git", "gcloud")]


def check_oauth_client_file(s: Settings) -> Check:
    """The OAuth client file is needed from M3; only a warning in M1."""
    path = Path(s.google_oauth_client_file)
    return Check("OAuth client file", path.is_file(), str(path), required=False)


def check_adc() -> Check:
    """Is Application Default Credentials login done? (Read-only token check.)"""
    if shutil.which("gcloud") is None:
        return Check("GCP ADC login", False, "gcloud missing", required=False)
    try:
        r = subprocess.run(["gcloud", "auth", "application-default", "print-access-token"],
                           check=False, capture_output=True, text=True, timeout=30)
    except subprocess.TimeoutExpired:
        return Check("GCP ADC login", False, "timed out", required=False)
    ok = r.returncode == 0
    # Never show the token itself.
    return Check("GCP ADC login", ok, "logged in" if ok else
                 "run: gcloud auth application-default login", required=False)


def run_checks(s: Settings) -> list[Check]:
    """Run every check and return the results."""
    return [*check_settings(s), *check_tools(), check_oauth_client_file(s), check_adc()]
