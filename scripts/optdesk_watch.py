#!/usr/bin/env python3
"""OptDesk Live Watch & Web Studio HTTP server.

Routes:
  GET  /, /studio, /watch       -> optdesk/web/studio.html
  GET  /static/*, /src/*        -> optdesk/web/src/*
  GET  /api/health, /api/poll, /api/snapshot, /api/stream
  GET  /api/problems, /api/artifact, /api/artifact/download, /api/knowledge/search
  GET/POST /api/model, /api/steer
  GET  /api/studio/env_status, /api/studio/job
  POST /api/intake/import, /api/intake/run
  POST /api/studio/analyze, /api/studio/confirm, /api/studio/paper

Business logic lives in ``optdesk/web/api.py``; background jobs and LLM env
discovery live in ``optdesk/web/jobs.py``. Binds 127.0.0.1 by default.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time
import webbrowser
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from optdesk.human_steer import (  # noqa: E402
    build_steer_cta,
    load_human_steer,
    normalize_steer_payload,
    save_human_steer,
    steer_path,
)
from optdesk.paths import optdesk_home, optdesk_workdir  # noqa: E402
from optdesk.watch_snapshot import (  # noqa: E402
    build_snapshot,
    compute_source_fingerprint,
)
from optdesk.web import api as _api  # noqa: E402
from optdesk.web.jobs import (  # noqa: E402, F401
    PROBLEM_PRESETS,
    _STUDIO_JOBS,
    _STUDIO_JOBS_LOCK,
    _detect_env_llm_status,
    _discover_workdir_cases,
    _get_model_pref,
    _guess_domain_info,
    _has_runnable_fixture,
    _sanitize_slug,
    _set_model_pref,
)

WEB_DIR = ROOT / "optdesk" / "web"
HTML_NAME = "studio.html"
STUDIO_HTML_NAME = "studio.html"
DEFAULT_PORT = 8765
MAX_PORT_TRIES = 20
SSE_INTERVAL_S = 0.5

_STATIC_MIME = {
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".html": "text/html; charset=utf-8",
    ".htm": "text/html; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
}

_API_ENDPOINTS = [
    "/api/health",
    "/api/poll",
    "/api/snapshot",
    "/api/stream",
    "/api/model",
    "/api/steer",
    "/api/problems",
    "/api/artifact",
    "/api/intake/import",
    "/api/intake/run",
    "/api/studio/analyze",
    "/api/studio/confirm",
    "/api/studio/paper",
    "/api/studio/env_status",
    "/api/studio/job",
    "/api/knowledge/search",
    "/api/artifact/download",
]


class WatchHandler(SimpleHTTPRequestHandler):
    server_version = "OptDeskWatch/1.1.2"

    def __init__(self, *args: Any, home: Path, workdir: Path, **kwargs: Any) -> None:
        self._home = home
        self._workdir = workdir
        super().__init__(*args, **kwargs)

    @property
    def home(self) -> Path:
        return self._home

    @property
    def workdir(self) -> Path:
        return self._workdir

    def send_json(self, code: int, obj: object) -> None:
        self._send_json(code, obj)

    def log_message(self, fmt: str, *args: Any) -> None:
        sys.stderr.write("[watch] " + (fmt % args) + "\n")

    def _access_ok(self, parsed: Any) -> bool:
        """Localhost access control; requires OPTDESK_WATCH_TOKEN when configured."""
        token = (os.environ.get("OPTDESK_WATCH_TOKEN") or "").strip()
        if token:
            supplied = self.headers.get("X-OptDesk-Token") or ""
            if not supplied:
                supplied = (parse_qs(parsed.query or "").get("token") or [""])[0]
            if supplied != token:
                return False
        host = self.headers.get("Host") or ""
        allowed = (f"http://{host}", f"https://{host}")
        origin = self.headers.get("Origin")
        if origin:
            return origin in allowed
        referer = self.headers.get("Referer")
        if referer:
            rp = urlparse(referer)
            return f"{rp.scheme}://{rp.netloc}" in allowed
        return True

    def _send_json(self, code: int, obj: object) -> None:
        raw = json.dumps(obj, ensure_ascii=False, indent=2).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()
        self.wfile.write(raw)

    def _send_html_file(self, path: Path) -> None:
        if not path.is_file():
            self.send_error(404, f"missing {path.name}")
            return
        data = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self' data:;",
        )
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _qs_slug_thread(self, qs: dict[str, list[str]]) -> tuple[str, str]:
        raw_slug = (qs.get("slug") or ["test"])[0].strip() or "test"
        raw_thread = (qs.get("thread") or qs.get("thread_id") or [raw_slug])[0].strip() or raw_slug
        return _sanitize_slug(raw_slug), _sanitize_slug(raw_thread)

    def do_OPTIONS(self) -> None:  # noqa: N802
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def do_POST(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path or "/"
        if not self._access_ok(parsed):
            self._send_json(403, {"ok": False, "error": "forbidden"})
            return
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length > 0 else b"{}"
        try:
            body = json.loads(raw.decode("utf-8") or "{}")
        except json.JSONDecodeError:
            self._send_json(400, {"ok": False, "error": "invalid json"})
            return
        if not isinstance(body, dict):
            self._send_json(400, {"ok": False, "error": "body must be object"})
            return

        if path == "/api/steer":
            slug = str(body.get("slug") or "").strip()
            if not slug:
                slug = (parse_qs(parsed.query or "").get("slug") or ["test"])[0].strip() or "test"
            doc, errs = normalize_steer_payload(
                body, slug=slug, source=str(body.get("source") or "watch_form")
            )
            if errs or doc is None:
                self._send_json(400, {"ok": False, "errors": errs or ["invalid steer"]})
                return
            try:
                path_out = save_human_steer(self._workdir, slug, doc)
                self._send_json(
                    200,
                    {
                        "ok": True,
                        "path": str(path_out),
                        "steer": doc,
                        "next_actions": build_steer_cta(doc, workdir=self._workdir),
                        "note": "manual CTA only — browser never auto-resume",
                    },
                )
            except Exception as exc:  # noqa: BLE001
                self._send_json(500, {"ok": False, "error": str(exc)})
            return

        post_routes = {
            "/api/intake/import": _api.handle_intake_import,
            "/api/intake/run": _api.handle_intake_run,
            "/api/studio/analyze": _api.handle_studio_analyze,
            "/api/studio/confirm": _api.handle_studio_confirm,
            "/api/studio/paper": _api.handle_studio_paper,
        }
        handler_fn = post_routes.get(path)
        if handler_fn is not None:
            handler_fn(self, body)
            return

        if path != "/api/model":
            self.send_error(404, "not found")
            return
        provider = str(body.get("provider") or "").strip()
        model = str(body.get("model") or "").strip()
        if not model:
            self._send_json(400, {"ok": False, "error": "model required"})
            return
        try:
            info = _set_model_pref(
                provider=provider or "xfyun",
                model=model,
                home=self._home,
                workdir=self._workdir,
            )
            info["ok"] = True
            self._send_json(200, info)
        except Exception as exc:  # noqa: BLE001
            self._send_json(400, {"ok": False, "error": str(exc)})

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path or "/"
        qs = parse_qs(parsed.query or "")
        if not self._access_ok(parsed):
            self._send_json(403, {"ok": False, "error": "forbidden"})
            return

        if path == "/api/health":
            try:
                m = _get_model_pref(home=self._home, workdir=self._workdir)
            except Exception:  # noqa: BLE001
                m = {}
            self._send_json(
                200,
                {
                    "ok": True,
                    "root": str(self._home),
                    "workdir": str(self._workdir),
                    "html": str(WEB_DIR / HTML_NAME),
                    "html_exists": (WEB_DIR / HTML_NAME).is_file(),
                    "p1": True,
                    "model": m,
                    "endpoints": _API_ENDPOINTS,
                    "dialogue": True,
                    "problem_workbench": True,
                },
            )
            return

        if path == "/api/studio/env_status":
            try:
                self._send_json(200, _detect_env_llm_status(self._home, self._workdir))
            except Exception as exc:  # noqa: BLE001
                self._send_json(500, {"ok": False, "error": str(exc)})
            return

        if path == "/api/studio/job":
            slug, _thread = self._qs_slug_thread(qs)
            key = (str(self._workdir.resolve()), slug)
            with _STUDIO_JOBS_LOCK:
                job = dict(_STUDIO_JOBS.get(key) or {})
            if not job:
                self._send_json(404, {"ok": False, "error": f"no async job for slug={slug!r}"})
                return
            self._send_json(200, {"ok": True, "job": job})
            return

        if path == "/api/problems":
            try:
                cases = _discover_workdir_cases(self._workdir, self._home)
                self._send_json(200, {"ok": True, "presets": PROBLEM_PRESETS, "cases": cases})
            except Exception as exc:  # noqa: BLE001
                self._send_json(500, {"ok": False, "error": str(exc)})
            return

        if path == "/api/knowledge/search":
            _api.handle_knowledge_search(self, qs)
            return

        if path == "/api/artifact":
            slug, _thread = self._qs_slug_thread(qs)
            kind = (qs.get("kind") or ["brief"])[0].strip().lower()
            _api.handle_artifact_get(self, slug, kind)
            return

        if path == "/api/artifact/download":
            slug, _thread = self._qs_slug_thread(qs)
            kind = (qs.get("kind") or ["solution"])[0].strip().lower()
            _api.handle_artifact_download(self, slug, kind)
            return

        if path == "/api/steer":
            slug, _thread = self._qs_slug_thread(qs)
            doc = load_human_steer(self._workdir, slug)
            self._send_json(
                200,
                {
                    "ok": True,
                    "slug": slug,
                    "exists": doc is not None,
                    "path": str(steer_path(self._workdir, slug)),
                    "steer": doc,
                    "next_actions": build_steer_cta(doc, workdir=self._workdir) if doc else [],
                },
            )
            return

        if path == "/api/model":
            try:
                info = _get_model_pref(home=self._home, workdir=self._workdir)
                info["ok"] = True
                self._send_json(200, info)
            except Exception as exc:  # noqa: BLE001
                self._send_json(500, {"ok": False, "error": str(exc)})
            return

        if path == "/api/poll":
            slug, thread = self._qs_slug_thread(qs)
            try:
                info = compute_source_fingerprint(slug=slug, thread_id=thread, workdir=self._workdir)
                prev = (qs.get("prev_fp") or qs.get("prev_fingerprint") or [None])[0]
                info["dirty"] = True if not prev else (prev != info.get("fingerprint"))
                self._send_json(200, info)
            except Exception as exc:  # noqa: BLE001
                self._send_json(500, {"ok": False, "error": str(exc)})
            return

        if path == "/api/snapshot":
            slug, thread = self._qs_slug_thread(qs)
            prev_fp = (qs.get("prev_fp") or qs.get("prev_fingerprint") or [None])[0]
            prev_ev_raw = (qs.get("prev_events") or [None])[0]
            prev_events = None
            if prev_ev_raw is not None and str(prev_ev_raw).strip() != "":
                try:
                    prev_events = int(prev_ev_raw)
                except ValueError:
                    prev_events = None
            try:
                snap = build_snapshot(
                    slug=slug,
                    thread_id=thread,
                    root=self._home,
                    workdir=self._workdir,
                    prev_fingerprint=prev_fp,
                    prev_events_count=prev_events,
                )
                try:
                    snap["model_pref"] = _get_model_pref(home=self._home, workdir=self._workdir)
                except Exception:  # noqa: BLE001
                    pass
                self._send_json(200, snap)
            except Exception as exc:  # noqa: BLE001
                self._send_json(500, {"ok": False, "error": str(exc)})
            return

        if path == "/api/stream":
            slug, thread = self._qs_slug_thread(qs)
            self._sse_loop(slug, thread)
            return

        if path in {"/", "/index.html", "/studio", "/studio.html", "/watch", "/watch.html"}:
            try:
                from optdesk.web.build import build

                build()
            except Exception:
                pass
            self._send_html_file(WEB_DIR / STUDIO_HTML_NAME)
            return

        if path.startswith("/static/") or path.startswith("/src/"):
            rel_sub = path.split("/", 2)[-1]
            cand = (WEB_DIR / "src" / rel_sub).resolve()
            src_root = (WEB_DIR / "src").resolve()
            if cand.is_file() and cand.is_relative_to(src_root):
                ctype = _STATIC_MIME.get(cand.suffix.lower(), "text/plain")
                data = cand.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return

        self.send_error(404, "not found")

    def _sse_loop(self, slug: str, thread: str) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "keep-alive")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()

        last_fp: str | None = None
        last_ev = 0
        try:
            snap = build_snapshot(slug=slug, thread_id=thread, root=self._home, workdir=self._workdir)
            last_fp = (snap.get("poll") or {}).get("fingerprint")
            last_ev = int((snap.get("poll") or {}).get("events_count") or 0)
            self._sse_send("snapshot", snap)
            while True:
                time.sleep(SSE_INTERVAL_S)
                info = compute_source_fingerprint(slug=slug, thread_id=thread, workdir=self._workdir)
                fp = info.get("fingerprint")
                if fp == last_fp:
                    self._sse_send("ping", {"fingerprint": fp, "dirty": False})
                    continue
                snap = build_snapshot(
                    slug=slug,
                    thread_id=thread,
                    root=self._home,
                    workdir=self._workdir,
                    prev_fingerprint=last_fp,
                    prev_events_count=last_ev,
                )
                last_fp = (snap.get("poll") or {}).get("fingerprint")
                last_ev = int((snap.get("poll") or {}).get("events_count") or 0)
                self._sse_send("snapshot", snap)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            return
        except Exception as exc:  # noqa: BLE001
            try:
                self._sse_send("error", {"error": str(exc)})
            except Exception:
                return

    def _sse_send(self, event: str, data: object) -> None:
        payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
        self.wfile.write(f"event: {event}\ndata: {payload}\n\n".encode("utf-8"))
        self.wfile.flush()


def make_server(
    *,
    host: str = "127.0.0.1",
    port: int = DEFAULT_PORT,
    home: Path | None = None,
    workdir: Path | None = None,
    default_slug: str = "test",
    default_thread: str = "test",
) -> ThreadingHTTPServer:
    """Create an in-process Watch HTTP server instance."""
    h_resolved = (home or optdesk_home()).resolve()
    wd_resolved = (workdir or optdesk_workdir()).resolve()
    wd_resolved.mkdir(parents=True, exist_ok=True)
    handler = partial(WatchHandler, home=h_resolved, workdir=wd_resolved, directory=str(WEB_DIR))
    srv = ThreadingHTTPServer((host, port), handler)
    srv.default_slug = default_slug  # type: ignore[attr-defined]
    srv.default_thread = default_thread  # type: ignore[attr-defined]
    return srv


def serve(
    *,
    slug: str = "test",
    thread_id: str | None = None,
    host: str = "127.0.0.1",
    port: int = DEFAULT_PORT,
    open_browser: bool = True,
    home: Path | None = None,
    workdir: Path | None = None,
) -> int:
    from optdesk.paths import apply_workdir

    home = (home or optdesk_home()).resolve()
    workdir = apply_workdir(workdir if workdir is not None else optdesk_workdir())
    if host in ("0.0.0.0", "::") and not (os.environ.get("OPTDESK_WATCH_TOKEN") or "").strip():
        print(
            "[ERROR] refusing to bind non-loopback host without OPTDESK_WATCH_TOKEN; "
            "set OPTDESK_WATCH_TOKEN or bind 127.0.0.1",
            file=sys.stderr,
        )
        return 1
    os.environ["OPTDESK_HOME"] = str(home)
    os.environ["OPTDESK_WORKDIR"] = str(workdir)

    if not (WEB_DIR / HTML_NAME).is_file():
        print(f"[ERROR] missing {WEB_DIR / HTML_NAME}", file=sys.stderr)
        return 2

    handler = partial(WatchHandler, home=home, workdir=workdir, directory=str(WEB_DIR))
    httpd: ThreadingHTTPServer | None = None
    bound_port = port
    last_err: OSError | None = None
    for i in range(MAX_PORT_TRIES):
        bound_port = port + i
        try:
            httpd = ThreadingHTTPServer((host, bound_port), handler)
            break
        except OSError as e:
            last_err = e
            httpd = None
    if httpd is None:
        print(f"[ERROR] bind failed from port {port}: {last_err}", file=sys.stderr)
        return 1

    tid = (thread_id or slug).strip() or slug
    browser_host = "127.0.0.1" if host in ("0.0.0.0", "::") else host
    url = f"http://{browser_host}:{bound_port}/?slug={slug}&thread={tid}"
    print(f"[watch] home    = {home}")
    print(f"[watch] workdir = {workdir}")
    print(f"[watch] listen  = http://{host}:{bound_port}/")
    print(f"[watch] open    = {url}")
    print("[watch] Ctrl+C to stop")

    if open_browser:
        threading.Timer(0.4, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n[watch] stopped")
    finally:
        httpd.server_close()
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="OptDesk Live Watch & Web Studio server")
    p.add_argument("--slug", default="test", help="artifact slug (default test)")
    p.add_argument("--thread-id", default=None, help="runs/<thread> id (default = slug)")
    p.add_argument("--port", type=int, default=DEFAULT_PORT)
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--no-browser", action="store_true")
    p.add_argument("--workdir", type=Path, default=None, help="case data root; sets OPTDESK_WORKDIR")
    args = p.parse_args(argv)
    from optdesk.paths import apply_workdir

    wd = apply_workdir(args.workdir) if args.workdir is not None and str(args.workdir).strip() else None
    return serve(
        slug=args.slug,
        thread_id=args.thread_id,
        host=args.host,
        port=args.port,
        open_browser=not args.no_browser,
        workdir=wd,
    )


if __name__ == "__main__":
    raise SystemExit(main())
