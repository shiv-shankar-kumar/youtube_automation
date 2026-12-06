# youtube_automation

Ingestion pipeline (YouTube APIs -> GCS raw -> BigQuery) for the Psychology Seekers channel.
See `CLAUDE.md` for scope and milestones. Current state: **M1 Foundation**.

## Setup (Ubuntu on WSL2)

Keep the repo on the Linux filesystem (`~/projects/...`), never under `/mnt/c`.

```bash
cd ~/projects/youtube_automation
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env        # then edit .env with your project, region, bucket, channel ID
gcloud auth application-default login   # prints a URL; open it in your Windows browser
yt doctor
pytest
```

`.env`, `secrets/` and `data/` are git-ignored. Never commit credentials.
