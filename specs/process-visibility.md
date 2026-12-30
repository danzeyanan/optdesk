# Process Visibility Specification

OptDesk exposes real execution state read strictly from disk artifacts (`runs/`, `outputs/`, `notes/`, `papers/`) through an embedded Watch drawer inside Web Studio (`optdesk/web/studio.html`).

## Transport & Modules

- **HTTP + SSE Server**: `scripts/optdesk_watch.py` (`ThreadingHTTPServer`, binds `127.0.0.1` by default; non-loopback requires `OPTDESK_WATCH_TOKEN`).
- **API Layer**: `optdesk/web/api.py` and `optdesk/web/jobs.py`.
- **Snapshot Data Plane**: `optdesk/watch_snapshot.py` + `optdesk/watch/{events,problem_view,diagnostics}.py` (zero LLM SDK imports, enforced by `assert_no_llm_imports()`).
- **Frontend**: `optdesk/web/studio.html` (pure HTML) linking `/static/css/*` and `/static/js/*`, including `drawer.html`, `drawer.css`, and `drawer.js`. Routes `/`, `/studio`, and `/watch` all serve this unified page.

## Snapshot Contract (`schema_version = 1`)

`GET /api/snapshot?slug=<slug>&thread=<thread>` returns:

- `schema_version`, `generated_utc`, `slug`, `thread_id`, `live_subagent`
- `status`: `idle | running | ok | fail | blocked | no_product_run`
- `current`: `{ node, stage, human_required, last_error, counters }`
- `stages`: ordered list loaded from `runs/<thread>/stages/*.json`
- `dispatches`: per-stage agent invocation evidence and log paths
- `events`: capped tail of structured events from agent JSONL logs
- `thinking`: `{ status: "available" | "thinking_unavailable", note }`
- `artifacts`: resolved paths for `solution`, `validate`, `schema`, `intake`, `paper`, etc.
- `honesty`: flags indicating missing stages or offline mode
- `poll`: `{ fingerprint, stages_count, events_count }`
- `problem_view`, `evolution`, `dialogue`, `error`, `next_actions`

## Honesty Rules

1. Never fabricate collaboration transcripts, tool calls, or chain-of-thought logs.
2. When no `runs/<thread>/stages` exist, return `no_product_run` honestly.
3. Live updates push via SSE (`GET /api/stream`) with fingerprint-based dirty checking (`GET /api/poll`).
4. Only artifacts inside `OPTDESK_WORKDIR` / `OPTDESK_HOME` are served via `/api/artifact` and `/api/artifact/download`.
