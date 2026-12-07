"""Read-only calls to the YouTube Analytics API (reports.query; 1 quota unit per request)."""
from googleapiclient.discovery import build

from yt.youtube.data_api import ApiCounter, execute

PAGE_SIZE = 1000  # rows per request; we page with startIndex until a short page comes back

DAILY_METRICS = ("views,estimatedMinutesWatched,averageViewDuration,averageViewPercentage,"
                 "likes,comments,shares,subscribersGained,subscribersLost")
TRAFFIC_METRICS = "views,estimatedMinutesWatched"
RETENTION_METRICS = "audienceWatchRatio,relativeRetentionPerformance"


def build_client(creds):
    return build("youtubeAnalytics", "v2", credentials=creds, cache_discovery=False)


def query_pages(yt, counter: ApiCounter, **params) -> list[dict]:
    """Run one report and return every page exactly as received (usually just one)."""
    pages, start = [], 1
    while True:
        resp = execute(yt.reports().query(ids="channel==MINE", maxResults=PAGE_SIZE,
                                          startIndex=start, **params), counter)
        pages.append(resp)
        if len(resp.get("rows", [])) < PAGE_SIZE:
            return pages
        start += PAGE_SIZE
