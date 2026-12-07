"""Read-only calls to the YouTube Data API v3 (each call below costs 1 quota unit)."""
import logging
import random
import time

from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

log = logging.getLogger(__name__)
RETRY_STATUSES = {429, 500, 502, 503, 504}
VIDEO_PARTS = "snippet,contentDetails,statistics,status"


class BudgetExceeded(Exception):
    """Raised when MAX_API_CALLS_PER_RUN is reached."""


class ApiCounter:
    """Counts calls and refuses to go past the per-run limit."""

    def __init__(self, limit: int):
        self.limit = limit
        self.calls = 0
        self.units = 0  # quota units spent (captions calls cost more than 1)

    def spend(self, cost: int = 1) -> None:
        if self.calls >= self.limit:
            raise BudgetExceeded(f"Reached MAX_API_CALLS_PER_RUN={self.limit}")
        self.calls += 1
        self.units += cost


def execute(request, counter: ApiCounter, max_retries: int = 5, sleep=time.sleep,
            cost: int = 1):
    """Run one request. Retry 429/5xx with exponential backoff; other errors raise at once."""
    for attempt in range(max_retries + 1):
        counter.spend(cost)  # every attempt is a real call, so count it
        try:
            return request.execute()
        except HttpError as exc:
            status = exc.resp.status
            if status not in RETRY_STATUSES or attempt == max_retries:
                raise
            wait = 2**attempt + random.random()
            log.warning("HTTP %s, retrying in %.1fs", status, wait)
            sleep(wait)
    raise RuntimeError("unreachable")


def is_quota_error(exc: HttpError) -> bool:
    """True when YouTube says the daily quota is used up (HTTP 403 quotaExceeded)."""
    return exc.resp.status == 403 and b"quotaExceeded" in (exc.content or b"")


def build_client(creds):
    return build("youtube", "v3", credentials=creds, cache_discovery=False)


def get_uploads_playlist_id(yt, counter: ApiCounter, channel_id: str) -> str:
    resp = execute(yt.channels().list(part="contentDetails", id=channel_id), counter)
    items = resp.get("items", [])
    if not items:
        raise ValueError("Channel not found. Check YOUTUBE_CHANNEL_ID (starts with UC).")
    return items[0]["contentDetails"]["relatedPlaylists"]["uploads"]


def list_video_ids(yt, counter: ApiCounter, playlist_id: str) -> list[str]:
    """Walk the uploads playlist, 50 per page."""
    ids, token = [], None
    while True:
        resp = execute(yt.playlistItems().list(part="contentDetails", playlistId=playlist_id,
                                               maxResults=50, pageToken=token), counter)
        ids += [i["contentDetails"]["videoId"] for i in resp.get("items", [])]
        token = resp.get("nextPageToken")
        if not token:
            return ids


def fetch_videos(yt, counter: ApiCounter, video_ids: list[str]) -> list[dict]:
    """videos.list in batches of 50. Returns the raw items exactly as the API sent them."""
    items = []
    for i in range(0, len(video_ids), 50):
        batch = video_ids[i:i + 50]
        resp = execute(yt.videos().list(part=VIDEO_PARTS, id=",".join(batch)), counter)
        items += resp.get("items", [])
    return items
