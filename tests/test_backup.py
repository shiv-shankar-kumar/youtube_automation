import pytest

from yt.backup import BackupError, check_restore_target, export_prefix, pick_latest


def test_first_export_of_day_uses_plain_folder():
    assert export_prefix("2026-12-13", False, "abc") == "exports/dt=2026-12-13/"


def test_second_export_same_day_never_overwrites():
    assert export_prefix("2026-12-13", True, "abc") == "exports/dt=2026-12-13/run_id=abc/"


@pytest.mark.parametrize("target", ["yt_dev_ingestion", "yt_prod_ingestion", "my_PROD_copy"])
def test_restore_refuses_live_and_prod(target):
    with pytest.raises(BackupError):
        check_restore_target(target, force=False)


def test_restore_allows_scratch_and_force():
    check_restore_target("yt_restore_test", force=False)
    check_restore_target("yt_dev_ingestion", force=True)


def test_pick_latest_manifest():
    old, new = ("a/", {"exported_at": "2026-12-13T01:00:00"}), ("b/", {"exported_at": "2026-12-13T09:00:00"})
    assert pick_latest([old, new])[0] == "b/"
    with pytest.raises(BackupError):
        pick_latest([])


def test_export_refuses_while_a_job_is_running(monkeypatch):
    from yt import backup
    from yt.config import Settings
    monkeypatch.setattr(backup.bq, "get_client", lambda s: object())
    monkeypatch.setattr(backup, "running_jobs", lambda client, s: 1)
    with pytest.raises(BackupError, match="running"):
        backup.run_export(Settings())
