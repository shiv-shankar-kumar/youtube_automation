"""Captions: the ONLY two calls allowed with the youtube.force-ssl scope.

captions.list costs 50 quota units and captions.download costs 200 (official quota table).
Nothing here can insert, update or delete a caption track.
"""
from googleapiclient.errors import HttpError

from yt.youtube.data_api import ApiCounter, execute

LIST_COST = 50
DOWNLOAD_COST = 200
COST_PER_VIDEO = LIST_COST + DOWNLOAD_COST  # worst case: one list + one download


class QuotaExceeded(Exception):
    """YouTube says today's quota is used up. Stop cleanly and resume tomorrow."""


def is_quota_error(exc: HttpError) -> bool:
    return exc.resp.status == 403 and b"quotaExceeded" in (exc.content or b"")


def list_tracks(yt, counter: ApiCounter, video_id: str) -> dict:
    """Raw captions.list response for one video."""
    try:
        return execute(yt.captions().list(part="id,snippet", videoId=video_id), counter,
                       cost=LIST_COST)
    except HttpError as exc:
        if is_quota_error(exc):
            raise QuotaExceeded from exc
        raise


def choose_track(items: list[dict]) -> dict | None:
    """Best downloadable track: uploaded ('standard') beats auto-generated ('ASR').

    Skips 'forced' tracks and tracks YouTube marks as failed. Ties: serving first,
    then non-draft, then the order the API gave.
    """
    def rank(item: dict) -> tuple:
        snip = item["snippet"]
        kind = {"standard": 0, "asr": 1}.get(snip.get("trackKind", "standard").lower(), 9)
        return (kind, snip.get("status") != "serving", bool(snip.get("isDraft")))

    usable = [i for i in items if i["snippet"].get("trackKind", "standard").lower()
              in ("standard", "asr") and i["snippet"].get("status") != "failed"]
    return min(usable, key=rank) if usable else None  # min is stable: API order breaks ties


def download_track(yt, counter: ApiCounter, track_id: str) -> bytes:
    """Raw caption file as SRT (a documented tfmt value, so the format is predictable)."""
    try:
        return execute(yt.captions().download_media(id=track_id, tfmt="srt"), counter,
                       cost=DOWNLOAD_COST)
    except HttpError as exc:
        if is_quota_error(exc):
            raise QuotaExceeded from exc
        raise
