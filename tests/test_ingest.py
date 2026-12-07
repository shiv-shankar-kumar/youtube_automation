import pytest
from googleapiclient.errors import HttpError

from yt.youtube.data_api import ApiCounter, BudgetExceeded, execute, fetch_videos


class Resp:
    def __init__(self, status): self.status, self.reason = status, "x"


class FlakyRequest:
    """Fails with the given statuses, then succeeds."""
    def __init__(self, statuses): self.statuses = list(statuses)
    def execute(self):
        if self.statuses:
            raise HttpError(Resp(self.statuses.pop(0)), b"{}")
        return {"ok": True}


def test_retries_transient_then_succeeds():
    c = ApiCounter(10)
    assert execute(FlakyRequest([429, 503]), c, sleep=lambda s: None) == {"ok": True}
    assert c.calls == 3  # every attempt counted


def test_does_not_retry_403():
    c = ApiCounter(10)
    with pytest.raises(HttpError):
        execute(FlakyRequest([403]), c, sleep=lambda s: None)
    assert c.calls == 1


def test_budget_stops_calls():
    c = ApiCounter(1)
    c.spend()
    with pytest.raises(BudgetExceeded):
        c.spend()


def test_fetch_videos_batches_of_50():
    seen = []

    class Videos:
        def list(self, part, id):
            seen.append(len(id.split(",")))
            return type("R", (), {"execute": lambda self_: {"items": [{"id": "x"}]}})()

    class YT:
        def videos(self): return Videos()

    fetch_videos(YT(), ApiCounter(10), [f"v{i}" for i in range(94)])
    assert seen == [50, 44]


def test_describe_image_hashes_and_size():
    import io

    from PIL import Image

    from yt.ingest.thumbnails import describe_image
    buf = io.BytesIO()
    Image.new("RGB", (64, 36), "red").save(buf, "JPEG")
    info = describe_image(buf.getvalue())
    assert (info["width"], info["height"], info["ext"]) == (64, 36, "jpg")
    assert len(info["sha256"]) == 64 and info["phash"]


def test_download_retries_5xx_but_not_404(monkeypatch):
    import urllib.error

    from yt.ingest import thumbnails
    codes = [503, 429]

    class Ok:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self): return b"img"

    def fake_open(url, timeout):
        if codes:
            raise urllib.error.HTTPError(url, codes.pop(0), "x", {}, None)
        return Ok()

    monkeypatch.setattr(thumbnails.urllib.request, "urlopen", fake_open)
    assert thumbnails.download("http://x", sleep=lambda s: None) == b"img"
    codes[:] = [404]
    with pytest.raises(urllib.error.HTTPError):
        thumbnails.download("http://x", sleep=lambda s: None)


SRT = b"""1
00:00:01,000 --> 00:00:03,000
Hello &amp; welcome <i>everyone</i>

2
00:00:03,500 --> 00:00:05,000
{\\an8}In 2023
we began.
"""


def test_normalise_srt_strips_timestamps_and_markup_keeps_words():
    from yt.ingest.captions import normalise_srt
    assert normalise_srt(SRT) == "Hello & welcome everyone In 2023 we began."


def test_choose_track_prefers_standard_over_asr_and_skips_failed():
    from yt.youtube.captions import choose_track
    asr = {"id": "a", "snippet": {"trackKind": "ASR", "status": "serving"}}
    std = {"id": "s", "snippet": {"trackKind": "standard", "status": "serving"}}
    bad = {"id": "f", "snippet": {"trackKind": "standard", "status": "failed"}}
    forced = {"id": "x", "snippet": {"trackKind": "forced", "status": "serving"}}
    assert choose_track([asr, std])["id"] == "s"
    assert choose_track([bad, asr])["id"] == "a"
    assert choose_track([forced, bad]) is None
    assert choose_track([]) is None


def test_counter_tracks_quota_units():
    c = ApiCounter(10)
    c.spend(50)
    c.spend(200)
    assert (c.calls, c.units) == (2, 250)


def test_quota_error_detected():
    from yt.youtube.captions import is_quota_error
    err = HttpError(Resp(403), b'{"error":{"errors":[{"reason":"quotaExceeded"}]}}')
    assert is_quota_error(err)
    assert not is_quota_error(HttpError(Resp(403), b'{"error":{"errors":[{"reason":"forbidden"}]}}'))
