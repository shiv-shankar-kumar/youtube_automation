"""Snapshot logic with a fake clock (no network, no BigQuery)."""
from datetime import date, datetime, timedelta

from yt.ingest.analytics import incremental_start
from yt.ingest.snapshots import IST, parse_as_of, plan_snapshots, snapshot_day, videos_in_window

PUBLISHED = datetime(2026, 1, 1, 18, 0, tzinfo=IST)


def video(vid="v1", privacy="public", published=PUBLISHED):
    return {"video_id": vid, "published_at": published, "privacy_status": privacy}


def test_first_day_snapshots_the_video():
    assert plan_snapshots([video()], set(), PUBLISHED + timedelta(hours=3)) == ["v1"]


def test_duplicate_run_same_day_plans_nothing():
    as_of = PUBLISHED + timedelta(days=2)
    assert plan_snapshots([video()], {"v1"}, as_of) == []


def test_missed_day_is_not_caught_up():
    # Day 1 done, day 2 missed, day 3 run: only today's snapshot is planned (one row).
    day3 = PUBLISHED + timedelta(days=2)
    assert plan_snapshots([video()], set(), day3) == ["v1"]


def test_day_30_included_day_31_excluded():
    assert videos_in_window([video()], PUBLISHED + timedelta(days=30, hours=5)) == ["v1"]
    assert videos_in_window([video()], PUBLISHED + timedelta(days=31)) == []


def test_non_public_and_future_videos_are_skipped():
    as_of = PUBLISHED + timedelta(days=1)
    assert videos_in_window([video(privacy="unlisted"), video(privacy="private")], as_of) == []
    assert videos_in_window([video()], PUBLISHED - timedelta(hours=1)) == []


def test_snapshot_day_uses_kolkata_calendar():
    late_utc = datetime.fromisoformat("2026-03-01T20:00:00+00:00")  # 01:30 IST on 2 March
    assert snapshot_day(late_utc) == date(2026, 3, 2)


def test_as_of_without_zone_is_kolkata():
    assert parse_as_of("2026-03-01T10:00:00").utcoffset() == timedelta(hours=5, minutes=30)


def test_incremental_start_never_before_publish():
    today = date(2026, 12, 9)
    assert incremental_start(date(2020, 1, 1), today, 10) == "2026-11-29"
    assert incremental_start(date(2026, 12, 5), today, 10) == "2026-12-05"
