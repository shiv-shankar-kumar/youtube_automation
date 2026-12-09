import json
from datetime import datetime

from yt.youtube.auth import save_refreshed


class FakeCreds:
    token = "new-access-token"
    expiry = datetime(2026, 12, 9, 8, 0, 0)


def test_refresh_keeps_all_granted_scopes(tmp_path):
    path = tmp_path / "token.json"
    scopes = ["readonly", "yt-analytics.readonly", "force-ssl"]
    path.write_text(json.dumps({"token": "old", "refresh_token": "r", "scopes": scopes}))
    save_refreshed(FakeCreds(), path)
    saved = json.loads(path.read_text())
    assert saved["scopes"] == scopes and saved["refresh_token"] == "r"
    assert saved["token"] == "new-access-token" and saved["expiry"] == "2026-12-09T08:00:00Z"
