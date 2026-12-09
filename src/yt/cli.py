"""Typer entry point: `yt ...`. Commands are added milestone by milestone."""
import typer

from yt import backup
from yt.config import get_settings
from yt.doctor import run_checks
from yt.gcp import bigquery as bq
from yt.gcp.cli import gcp_app
from yt.ingest.analytics import run_ingest_analytics
from yt.ingest.captions import run_ingest_captions
from yt.ingest.snapshots import parse_as_of, run_snapshot
from yt.ingest.thumbnails import run_ingest_thumbnails
from yt.ingest.videos import run_ingest_videos
from yt.logging_setup import setup_logging
from yt.quality import checks
from yt.youtube import auth

app = typer.Typer(help="Psychology Seekers YouTube ingestion.", no_args_is_help=True)

app.add_typer(gcp_app, name="gcp")


@app.callback()
def main() -> None:
    """Set up logging before any command runs."""
    setup_logging(get_settings().log_level)


@app.command()
def doctor() -> None:
    """Check config, tools and GCP login. Exits non-zero if a required check fails."""
    results = run_checks(get_settings())
    failed = 0
    for c in results:
        mark = "OK  " if c.ok else ("FAIL" if c.required else "WARN")
        typer.echo(f"[{mark}] {c.name}: {c.detail}")
        if not c.ok and c.required:
            failed += 1
    if failed:
        typer.echo(f"\n{failed} required check(s) failed. Fill in .env (see .env.example).")
        raise typer.Exit(code=1)
    typer.echo("\nAll required checks passed.")


@app.command("auth")
def auth_cmd(service: str = typer.Argument("youtube"),
             manual: bool = typer.Option(False, "--manual", help="Paste the redirect URL by hand."),
             captions: bool = typer.Option(False, "--captions", help="Also grant the captions scope."),
             analytics: bool = typer.Option(False, "--analytics", help="Also grant the analytics scope.")) -> None:
    """Sign in to YouTube (read-only) and save the token locally."""
    if service != "youtube":
        raise typer.BadParameter("only 'youtube' is supported")
    try:
        auth.login(get_settings(), manual=manual, captions=captions, analytics=analytics)
    except auth.AuthError as exc:
        typer.echo(str(exc))
        raise typer.Exit(code=1)
    typer.echo("Saved token. Next: yt ingest videos")


ingest_app = typer.Typer(help="Ingestion jobs.", no_args_is_help=True)
app.add_typer(ingest_app, name="ingest")


@ingest_app.command("videos")
def ingest_videos() -> None:
    """Data API -> raw (GCS) -> staging -> dim_video + fact_snapshot (adhoc)."""
    raise typer.Exit(code=run_ingest_videos(get_settings()))


@ingest_app.command("thumbnails")
def ingest_thumbnails() -> None:
    """Current thumbnails -> GCS + dim_thumbnail (all videos, any privacy status)."""
    raise typer.Exit(code=run_ingest_thumbnails(get_settings()))


@ingest_app.command("captions")
def ingest_captions(limit: int = typer.Option(None, "--limit", help="Process at most N videos."),
                    privacy: str = typer.Option(None, "--privacy", help="Only this privacy_status, e.g. public.")) -> None:
    """Caption tracks -> GCS + script_versions. Resumable; stops before the quota budget."""
    raise typer.Exit(code=run_ingest_captions(get_settings(), limit, privacy))


@ingest_app.command("analytics")
def ingest_analytics(
    backfill: bool = typer.Option(False, "--backfill", help="Analytics history for public videos."),
    incremental: bool = typer.Option(False, "--incremental", help="Re-fetch only the last --days days."),
    days: int = typer.Option(10, "--days", min=1, help="Days to re-fetch with --incremental."),
    limit: int = typer.Option(None, "--limit", help="Only the first N videos (test run)."),
) -> None:
    """Analytics API -> raw -> staging -> fact tables (public videos + channel audience)."""
    if backfill == incremental:
        raise typer.BadParameter("pass exactly one of --backfill or --incremental")
    raise typer.Exit(code=run_ingest_analytics(get_settings(), limit,
                                               days if incremental else None))


snapshot_app = typer.Typer(help="Daily stats snapshots.", no_args_is_help=True)
app.add_typer(snapshot_app, name="snapshot")


@snapshot_app.command("run")
def snapshot_run_cmd(
    dry_run: bool = typer.Option(False, "--dry-run", help="Show the plan; no API calls, no writes."),
    as_of: str = typer.Option(None, "--as-of", help="Pretend it is this time (needs --dry-run)."),
) -> None:
    """One 'daily' snapshot for every public video published in the last 30 days."""
    try:
        when = parse_as_of(as_of) if as_of else None
    except ValueError:
        raise typer.BadParameter("use an ISO timestamp, e.g. 2025-03-04T10:30:00+05:30")
    raise typer.Exit(code=run_snapshot(get_settings(), dry_run, when))


export_app = typer.Typer(help="Backups.", no_args_is_help=True)
app.add_typer(export_app, name="export")


@export_app.command("parquet")
def export_parquet() -> None:
    """Export every table to Parquet in GCS (never overwrites) with a manifest."""
    try:
        manifest = backup.run_export(get_settings())
    except backup.BackupError as exc:
        typer.echo(f"Stopped: {exc}")
        raise typer.Exit(code=1)
    typer.echo(f"Export {manifest['export_id']} -> gs://{manifest['bucket']}/{manifest['prefix']}")
    for table, f in manifest["tables"].items():
        typer.echo(f"  {table}: {f['row_count']} rows")


restore_app = typer.Typer(help="Restore from backups.", no_args_is_help=True)
app.add_typer(restore_app, name="restore")


@restore_app.command("parquet")
def restore_parquet(
    export_date: str = typer.Option(..., "--export-date", help="Export day, YYYY-MM-DD."),
    target_dataset: str = typer.Option(..., "--target-dataset", help="Dataset to restore into."),
    force: bool = typer.Option(False, "--force", help="Allow the live dev or a prod dataset."),
    create_dataset: bool = typer.Option(False, "--create-dataset", help="Create the dataset if missing."),
) -> None:
    """Load an export back into a dataset, then compare it with the manifest and the live data."""
    s = get_settings()
    try:
        manifest, prefix = backup.run_restore(s, export_date, target_dataset, force, create_dataset)
        rows, ok = backup.verify(s, manifest, target_dataset)
    except backup.BackupError as exc:
        typer.echo(f"Stopped: {exc}")
        raise typer.Exit(code=1)
    typer.echo(f"Restored gs://{s.gcs_bucket}/{prefix} into {target_dataset}\n")
    typer.echo(f"{'table':27} {'check':16} {'manifest':>16} {'restored':>16} {'live dev':>16}  result")
    for t, name, m, r, d, note in rows:
        typer.echo(f"{t:27} {name:16} {m:>16} {r:>16} {d:>16}  {note}")
    typer.echo("\nALL MATCH" if ok else "\nMISMATCH FOUND")
    raise typer.Exit(code=0 if ok else 1)


@app.command("record-failure")
def record_failure(job: str = typer.Argument(..., help="Name of the failed job, e.g. yt_daily_ingest."),
                   message: str = typer.Option("", "--message", help="Short error text."),
                   auth_expired: bool = typer.Option(False, "--auth-expired",
                                                     help="The failure was an expired login.")) -> None:
    """Write a failed row to ingestion_runs (used by Airflow's failure callback)."""
    s = get_settings()
    if auth_expired:
        message = auth.REAUTH_MSG
        typer.echo(f"LOGIN EXPIRED for {job}. Fix: run `yt auth youtube` "
                   "(add --manual if no browser opens), then re-run the DAG.")
    else:
        typer.echo(f"{job} failed: {message[:300]}. See the Airflow task log for details.")
    bq.log_run(bq.get_client(s), s, job, "airflow", "failed", error=message[:500] or "failed")


dq_app = typer.Typer(help="Data quality.", no_args_is_help=True)
app.add_typer(dq_app, name="dq")


@dq_app.command("run")
def dq_run() -> None:
    """Run quality checks, save to dq_results, exit non-zero on any failure."""
    s = get_settings()
    client = bq.get_client(s)
    results = checks.run_checks(client, s) + checks.thumbnail_checks(client, s) + checks.script_checks(client, s) + checks.analytics_checks(client, s)
    run_id = checks.new_run_id()
    checks.save_results(client, s, run_id, results)
    for name, table, passed, details in results:
        mark = "WARN" if passed and details.startswith("WARN") else ("PASS" if passed else "FAIL")
        typer.echo(f"[{mark}] {table}.{name}: {details}")
    if not all(r[2] for r in results):
        raise typer.Exit(code=1)


if __name__ == "__main__":
    app()
