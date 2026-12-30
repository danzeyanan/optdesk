# Web Studio & Watch Frontend Architecture

OptDesk serves a single unified workbench page (`optdesk/web/studio.html`) with an embedded Process Watch drawer over Python's stdlib `ThreadingHTTPServer` and Server-Sent Events (SSE).

## Frontend Separation

HTML, CSS, and JavaScript are cleanly separated under `optdesk/web/src/` and served from `/static/`:

```text
optdesk/web/
  build.py                  # Assembles pure HTML studio.html linking /static/css/* and /static/js/*
  studio.html               # Generated pure HTML (~460 lines, zero inline <style> or <script>)
  src/
    css/
      base.css              # Shared typography, variables, top navigation
      studio/               # layout.css, pipeline_intake.css, cards.css, viz.css, drawer.css
    html/
      header.html           # Top bar navigation & Watch drawer toggle
      studio/               # shell.html, analysis.html, result.html, drawer.html
    js/
      common.js             # Escaping, labels, toasts, navigation sync
      intake.js             # Shared /api/intake/import client
      studio/               # state.js, files.js, analyze.js, result.js, viz.js, drawer.js, boot.js
```

`studio.html` enforces a strict Content Security Policy: `default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self' data:;`.

Rebuild after editing templates or asset lists:

```bash
python optdesk/web/build.py --force
```

## Backend Separation

| Module | Responsibility |
| :--- | :--- |
| `scripts/optdesk_watch.py` | Thin HTTP server entrypoint, localhost/token auth, CSP/CORS headers, static asset serving, SSE loop, route dispatch |
| `optdesk/web/api.py` | Decoupled API business logic (`handle_knowledge_search`, `handle_artifact_get`, `handle_artifact_download`, `handle_intake_import`, `handle_intake_run`, `handle_studio_analyze`, `handle_studio_confirm`, `handle_studio_paper`) |
| `optdesk/web/jobs.py` | Async job registry, LLM `.env` detection, model preference persistence, preset loading, case discovery, and Fast/Deep solve runners |
| `optdesk/watch_snapshot.py` | Snapshot orchestrator (`build_snapshot`, `validate_snapshot_shape`, `assert_no_llm_imports`) |
| `optdesk/watch/events.py` | Stage loading, fingerprinting, log tailing, subagent detection, dispatch & artifact collection |
| `optdesk/watch/problem_view.py` | Problem workbench view builder |
| `optdesk/watch/diagnostics.py` | Overall status, error explanation, and next-action builders |

## HTTP Endpoints

- Pages & assets: `GET /`, `/studio`, `/watch`, `/static/*`
- Live state: `GET /api/health`, `/api/poll`, `/api/snapshot`, `/api/stream` (SSE)
- Case & artifacts: `GET /api/problems`, `/api/artifact`, `/api/artifact/download`, `/api/knowledge/search`
- Config & steering: `GET/POST /api/model`, `GET/POST /api/steer`, `GET /api/studio/env_status`, `GET /api/studio/job`
- Execution: `POST /api/intake/import`, `/api/intake/run`, `/api/studio/analyze`, `/api/studio/confirm`, `/api/studio/paper`
