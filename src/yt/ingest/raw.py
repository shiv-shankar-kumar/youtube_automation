"""Write raw API responses to GCS. Raw files are never overwritten or edited."""
import json
from datetime import datetime

from google.cloud import storage

from yt.config import Settings


def raw_path(entity: str, run_dt: datetime, run_id: str, filename: str,
             source: str = "youtube_data") -> str:
    return (f"raw/{source}/{entity}/dt={run_dt:%Y-%m-%d}/run_id={run_id}/{filename}")


def write_raw_json(s: Settings, path: str, payload: object) -> str:
    """Upload JSON; if_generation_match=0 makes GCS refuse to replace an existing object."""
    blob = storage.Client(project=s.gcp_project_id).bucket(s.gcs_bucket).blob(path)
    blob.upload_from_string(json.dumps(payload, ensure_ascii=False),
                            content_type="application/json", if_generation_match=0)
    return f"gs://{s.gcs_bucket}/{path}"
