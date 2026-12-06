"""Typer entry point: `yt ...`. Commands are added milestone by milestone."""
import typer

from yt.config import get_settings
from yt.doctor import run_checks
from yt.gcp.cli import gcp_app
from yt.logging_setup import setup_logging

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


if __name__ == "__main__":
    app()
