# Decisions

| Date | Decision | Reason |
|---|---|---|
| 2026-12-06 | Use `python -m venv` + pip instead of uv | uv is not installed; CLAUDE.md allows the fallback |
| 2026-12-06 | Renamed `claude.md` to `CLAUDE.md` | Matches the repo layout and the name Claude Code looks for |
| 2026-12-06 | `yt doctor` treats ADC login and OAuth client file as warnings in M1 | They are only needed from M2/M3 |
