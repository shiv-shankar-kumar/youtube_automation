"""`yt gcp ...` commands. Default is a dry plan; nothing is created without --apply."""
from typing import Annotated

import typer
from google.api_core.exceptions import NotFound

from yt.config import get_settings
from yt.gcp import bigquery as bq

gcp_app = typer.Typer(help="GCP setup (dev only for now).", no_args_is_help=True)


def _dev_settings(env: str):
    """Only dev is allowed in M2, and the dataset must be the dev one."""
    if env != "dev":
        typer.echo("Only --env dev is supported. prod needs an explicit owner go-ahead.")
        raise typer.Exit(code=2)
    s = get_settings()
    if s.env != "dev" or s.bq_dataset != "yt_dev_ingestion":
        typer.echo(f"Refusing: ENV={s.env}, BQ_DATASET={s.bq_dataset} (need dev / yt_dev_ingestion).")
        raise typer.Exit(code=2)
    return s


@gcp_app.command("init")
def init(
    env: Annotated[str, typer.Option(help="Environment (dev only).")] = "dev",
    apply: Annotated[bool, typer.Option("--apply", help="Actually create the tables.")] = False,
    show_sql: Annotated[bool, typer.Option("--show-sql", help="Print full DDL.")] = False,
) -> None:
    """Print the plan; create missing tables only with --apply."""
    s = _dev_settings(env)
    client = bq.get_client(s)
    try:
        have = bq.existing_tables(client, s)
    except NotFound:
        typer.echo(f"Dataset {s.bq_dataset} not found. This command never creates datasets.")
        raise typer.Exit(code=1)
    ddl = bq.load_ddl(s)
    typer.echo(f"Project {s.gcp_project_id}, dataset {s.bq_dataset} (exists, not modified).")
    for name, sql in ddl.items():
        typer.echo(f"  {'exists   ' if name in have else 'will create'}  {name}")
        if show_sql and name not in have:
            typer.echo(sql)
    todo = [n for n in ddl if n not in have]
    if not apply:
        typer.echo(f"\nPLAN ONLY: {len(todo)} table(s) to create. Re-run with --apply after approval.")
        return
    created = bq.create_tables(client, ddl, skip=have)
    typer.echo(f"\nCreated {len(created)} table(s): {', '.join(created) or 'none'}")


@gcp_app.command("dummy-run")
def dummy_run(env: Annotated[str, typer.Option()] = "dev") -> None:
    """Write one test row to ingestion_runs to prove logging works."""
    s = _dev_settings(env)
    run_id = bq.log_run(bq.get_client(s), s, job="dummy", mode="test", status="success")
    typer.echo(f"Logged dummy run {run_id} in {s.bq_dataset}.ingestion_runs")
