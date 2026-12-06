# Decisions

| Date | Decision | Reason |
|---|---|---|
| 2026-12-06 | Use `python -m venv` + pip instead of uv | uv is not installed; CLAUDE.md allows the fallback |
| 2026-12-06 | Renamed `claude.md` to `CLAUDE.md` | Matches the repo layout and the name Claude Code looks for |
| 2026-12-06 | `yt doctor` treats ADC login and OAuth client file as warnings in M1 | They are only needed from M2/M3 |
| 2026-12-06 | Real project/bucket values and OAuth client file live only in git-ignored `.env` and `secrets/`; `.env.example` stays placeholders | A real client secret had been pasted into `.env.example`; rule 4 forbids secrets in git |
| 2026-12-06 | Dev dataset is `yt_dev_ingestion` (already exists, asia-south2, not created by us); prod will be `yt_prod_ingestion` | Owner decision; overrides the `yt_dev`/`yt_prod` names in CLAUDE.md |
