"""Settings read from environment variables (and a local .env during development)."""
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """All configuration lives here. Nothing is hard-coded, so the same code can run
    later as a Cloud Run job where only environment variables are available."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    env: Literal["dev", "prod"] = "dev"  # default dev: prod must be chosen on purpose
    gcp_project_id: str = ""
    gcp_region: str = ""
    gcs_bucket: str = ""
    bq_dataset: str = "yt_dev_ingestion"
    youtube_channel_id: str = ""
    google_oauth_client_file: str = "secrets/client_secret.json"
    oauth_token_file: str = "secrets/token.json"  # local dev only; Secret Manager in the cloud
    oauth_token_secret_name: str = "yt-oauth-token"
    max_api_calls_per_run: int = 200
    # Captions cost 50 (list) + 200 (download) units; default daily quota is 10,000.
    caption_quota_budget: int = 9000
    log_level: str = "INFO"


def get_settings() -> Settings:
    """Load settings fresh each call (cheap, and keeps tests simple)."""
    return Settings()
