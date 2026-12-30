"""Web Studio & Live Watch API business logic, decoupled from HTTP server routing."""
from __future__ import annotations

import base64
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Protocol

from optdesk.human_steer import ALLOWED_SOLVE_MODES, find_forbidden_keys
from optdesk.watch_snapshot import build_problem_view
from optdesk.web.jobs import (
    PROBLEM_PRESETS,
    _guess_domain_info,
    _has_runnable_fixture,
    _pick_python,
    _sanitize_slug,
    run_studio_solve_job,
    start_async_studio_job,
)

ROOT = Path(__file__).resolve().parents[2]


class ApiContext(Protocol):
    home: Path
    workdir: Path
    wfile: Any

    def send_json(self, code: int, payload: object) -> None: ...
    def send_response(self, code: int, message: str | None = None) -> None: ...
    def send_header(self, keyword: str, value: str) -> None: ...
    def end_headers(self) -> None: ...


def handle_knowledge_search(ctx, qs: dict) -> None:
    raw_q = (qs.get("q") or qs.get("query") or [""])[0].strip()
    raw_cls = (qs.get("problem_class") or qs.get("class") or [""])[0].strip()
    try:
        topk = max(1, min(15, int((qs.get("topk") or ["6"])[0])))
    except ValueError:
        topk = 6

    q_eff = raw_q or raw_cls.replace("_", " ") or "operations research mathematical programming"
    hits_out: list[dict[str, Any]] = []
    lit_out: list[dict[str, Any]] = []
    skills_out: list[dict[str, str]] = []
    try:
        from knowledge_svc.retrieve import artifact_to_payload, retrieve as ks_retrieve

        art = ks_retrieve(
            q_eff,
            mode="hybrid",
            topk=topk,
            root=ctx.home,
            problem_class=raw_cls if raw_cls and raw_cls != "unregistered" else None,
        )
        pay = artifact_to_payload(art)
        for h in pay.get("hits") or []:
            sp = str(h.get("source_path") or "")
            hits_out.append({
                "chunk_id": str(h.get("chunk_id") or ""),
                "title": Path(sp).stem if sp else str(h.get("chunk_id") or ""),
                "source_path": sp,
                "backend": str(h.get("backend") or "hybrid"),
                "score": round(float(h.get("score") or 0.0), 4),
                "snippet": str(h.get("snippet") or "")[:240],
            })
    except Exception as exc:  # noqa: BLE001
        ctx.send_json(500, {"ok": False, "error": f"knowledge search failed: {exc}"})
        return

    try:
        from optdesk.agents.knowledge_pack import extract_skill_highlights, match_top_literature

        lit_out = match_top_literature(
            problem_class=raw_cls,
            query=q_eff,
            topk=min(topk, 4),
            home=ctx.home,
        )
        sk_raw, _chk, _modes = extract_skill_highlights(problem_class=raw_cls, home=ctx.home)
        skills_out = [{"id": s["id"], "path": s["path"], "excerpt": s["excerpt"][:180]} for s in sk_raw[:4]]
    except Exception:
        pass

    ctx.send_json(
        200,
        {
            "ok": True,
            "query": q_eff,
            "problem_class": raw_cls,
            "hits": hits_out,
            "literature": lit_out,
            "skills": skills_out,
        },
    )

def handle_artifact_get(ctx, slug: str, kind: str) -> None:
    wd = ctx.workdir.resolve()
    mapping: dict[str, tuple[Path, str]] = {
        "brief": (wd / "notes" / f"{slug}-problem-brief.md", "markdown"),
        "ocr_raw": (wd / "notes" / f"{slug}-ocr.raw.md", "markdown"),
        "intake": (wd / "outputs" / f"{slug}-intake.json", "json"),
        "schema": (wd / "outputs" / f"{slug}-schema.json", "json"),
        "solution": (wd / "outputs" / f"{slug}-solution.json", "json"),
        "validate": (wd / "outputs" / f"{slug}-validate.json", "json"),
        "paper": (wd / "papers" / f"{slug}.md", "markdown"),
        "explain": (wd / "notes" / f"{slug}-explain.md", "markdown"),
        "research": (wd / "notes" / f"{slug}-research.md", "markdown"),
        "provenance": (wd / "outputs" / f"{slug}.provenance.md", "markdown"),
        "plan": (wd / "outputs" / ".plans" / f"{slug}.md", "markdown"),
        "analysis": (wd / "outputs" / f"{slug}-studio-analysis.json", "json"),
        "profile": (wd / "outputs" / f"{slug}-data-profile.json", "json"),
        "knowledge_pack": (wd / "notes" / f"{slug}-knowledge-pack.md", "markdown"),
        "remediation": (wd / "notes" / f"{slug}-remediation.md", "markdown"),
    }
    if kind not in mapping:
        ctx.send_json(400, {"ok": False, "error": f"unknown artifact kind: {kind}"})
        return
    target, fmt = mapping[kind]
    target = target.resolve()
    if not target.is_relative_to(wd):
        ctx.send_json(403, {"ok": False, "error": "forbidden path traversal"})
        return
    if not target.is_file():
        ctx.send_json(404, {"ok": False, "error": f"artifact not found: {target.name}"})
        return
    try:
        text = target.read_text(encoding="utf-8", errors="replace")
        ctx.send_json(
            200,
            {
                "ok": True,
                "slug": slug,
                "kind": kind,
                "format": fmt,
                "path": str(target),
                "content": text[:120000],
            },
        )
    except Exception as exc:  # noqa: BLE001
        ctx.send_json(500, {"ok": False, "error": str(exc)})

def handle_artifact_download(ctx, slug: str, kind: str) -> None:
    wd = ctx.workdir.resolve()
    mapping: dict[str, tuple[Path, str]] = {
        "brief": (wd / "notes" / f"{slug}-problem-brief.md", "text/markdown"),
        "ocr_raw": (wd / "notes" / f"{slug}-ocr.raw.md", "text/markdown"),
        "intake": (wd / "outputs" / f"{slug}-intake.json", "application/json"),
        "schema": (wd / "outputs" / f"{slug}-schema.json", "application/json"),
        "solution": (wd / "outputs" / f"{slug}-solution.json", "application/json"),
        "validate": (wd / "outputs" / f"{slug}-validate.json", "application/json"),
        "paper": (wd / "papers" / f"{slug}.md", "text/markdown"),
        "explain": (wd / "notes" / f"{slug}-explain.md", "text/markdown"),
        "research": (wd / "notes" / f"{slug}-research.md", "text/markdown"),
        "provenance": (wd / "outputs" / f"{slug}.provenance.md", "text/markdown"),
        "plan": (wd / "outputs" / ".plans" / f"{slug}.md", "text/markdown"),
        "analysis": (wd / "outputs" / f"{slug}-studio-analysis.json", "application/json"),
        "profile": (wd / "outputs" / f"{slug}-data-profile.json", "application/json"),
    }
    if kind not in mapping:
        ctx.send_json(400, {"ok": False, "error": f"unknown artifact kind: {kind}"})
        return
    target, mime = mapping[kind]
    target = target.resolve()
    if not target.is_relative_to(wd):
        ctx.send_json(403, {"ok": False, "error": "forbidden path traversal"})
        return
    if not target.is_file():
        ctx.send_json(404, {"ok": False, "error": f"artifact not found: {target.name}"})
        return
    try:
        data = target.read_bytes()
        ctx.send_response(200)
        ctx.send_header("Content-Type", f"{mime}; charset=utf-8")
        ctx.send_header("Content-Length", str(len(data)))
        ctx.send_header("Content-Disposition", f'attachment; filename="{target.name}"')
        ctx.send_header("Access-Control-Allow-Origin", "*")
        ctx.end_headers()
        ctx.wfile.write(data)
    except Exception as exc:  # noqa: BLE001
        ctx.send_json(500, {"ok": False, "error": str(exc)})

def handle_intake_import(ctx, body: dict[str, Any]) -> None:
    from optdesk.intake_nodes import standalone_intake

    mode = str(body.get("mode") or "preset").strip().lower()
    wd = ctx.workdir
    home = ctx.home

    try:
        if mode == "preset":
            preset_id = str(body.get("preset_id") or "").strip()
            preset = next((p for p in PROBLEM_PRESETS if p["id"] == preset_id), None)
            if not preset:
                ctx.send_json(400, {"ok": False, "error": f"unknown preset_id: {preset_id}"})
                return
            slug = _sanitize_slug(str(body.get("slug") or preset["slug"]))
            seed_slug = preset.get("seed_slug")
            if seed_slug and slug == seed_slug:
                from scripts.install_demo_seed import install_seeds

                install_seeds(home / "demo" / "seed", wd, slugs=(seed_slug,), force=False)
                ctx.send_json(
                    200,
                    {
                        "ok": True,
                        "mode": "seed",
                        "slug": slug,
                        "thread_id": slug,
                        "preset": preset,
                    },
                )
                return

            src_rel = str(preset.get("source_rel") or "")
            src_path = (home / src_rel).resolve()
            if not src_path.is_file():
                ctx.send_json(404, {"ok": False, "error": f"preset source missing: {src_rel}"})
                return
            res = standalone_intake(root=wd, slug=slug, sources=[src_path])
            intake_json_path = wd / "outputs" / f"{slug}-intake.json"
            if intake_json_path.is_file():
                try:
                    idoc = json.loads(intake_json_path.read_text(encoding="utf-8"))
                    if isinstance(idoc, dict):
                        if preset.get("can_solve") and preset.get("problem_id"):
                            idoc["problem_id_hint"] = preset["problem_id"]
                            idoc["problem_class_hint"] = preset["problem_class"]
                        else:
                            idoc["problem_id_hint"] = None
                            idoc["problem_class_hint"] = None
                        intake_json_path.write_text(
                            json.dumps(idoc, indent=2, ensure_ascii=False) + "\n",
                            encoding="utf-8",
                        )
                except (OSError, json.JSONDecodeError):
                    pass
            pv = build_problem_view(workdir=wd, home=home, slug=slug)
            pv["domain"] = preset.get("problem_class") if preset.get("can_solve") else "unregistered"
            ctx.send_json(
                200,
                {
                    "ok": True,
                    "mode": "preset",
                    "slug": slug,
                    "thread_id": slug,
                    "preset": preset,
                    "intake": res,
                    "problem_view": pv,
                },
            )
            return

        if mode == "upload":
            file_name = str(body.get("file_name") or "problem.txt").strip()
            safe_name = re.sub(r"[^a-zA-Z0-9._\-\u4e00-\u9fa5]+", "_", Path(file_name).name) or "problem.txt"
            slug = _sanitize_slug(str(body.get("slug") or Path(safe_name).stem or "case-upload"))
            b64 = str(body.get("file_base64") or "").strip()
            if "," in b64 and b64.startswith("data:"):
                b64 = b64.split(",", 1)[1]
            if not b64:
                ctx.send_json(400, {"ok": False, "error": "file_base64 required"})
                return
            raw_bytes = base64.b64decode(b64)
            inbox_dir = wd / "inbox" / slug
            inbox_dir.mkdir(parents=True, exist_ok=True)
            dest_path = inbox_dir / safe_name
            dest_path.write_bytes(raw_bytes)

            res = standalone_intake(root=wd, slug=slug, sources=[dest_path])
            brief_txt = ""
            if res.get("brief_path") and Path(res["brief_path"]).is_file():
                brief_txt = Path(res["brief_path"]).read_text(encoding="utf-8", errors="replace")[:4000]
            dom = _guess_domain_info(file_name + "\n" + brief_txt)
            pv = build_problem_view(workdir=wd, home=home, slug=slug)
            pv["domain"] = dom["domain"]
            ctx.send_json(
                200,
                {
                    "ok": True,
                    "mode": "upload",
                    "slug": slug,
                    "thread_id": slug,
                    "saved_path": str(dest_path),
                    "domain_guess": dom,
                    "intake": res,
                    "problem_view": pv,
                },
            )
            return

        if mode == "text":
            raw_text = str(body.get("raw_text") or "").strip()
            title = str(body.get("title") or "").strip()
            if not raw_text:
                ctx.send_json(400, {"ok": False, "error": "题面文本不能为空"})
                return
            slug = _sanitize_slug(str(body.get("slug") or "case-custom"))
            inbox_dir = wd / "inbox" / slug
            inbox_dir.mkdir(parents=True, exist_ok=True)
            dest_path = inbox_dir / "problem-statement.md"
            full_md = (f"# {title}\n\n{raw_text}\n" if title and not raw_text.startswith("#") else f"{raw_text}\n")
            dest_path.write_text(full_md, encoding="utf-8")

            res = standalone_intake(root=wd, slug=slug, sources=[dest_path])
            dom = _guess_domain_info(title + "\n" + raw_text)
            pv = build_problem_view(workdir=wd, home=home, slug=slug)
            pv["domain"] = dom["domain"]
            ctx.send_json(
                200,
                {
                    "ok": True,
                    "mode": "text",
                    "slug": slug,
                    "thread_id": slug,
                    "saved_path": str(dest_path),
                    "domain_guess": dom,
                    "intake": res,
                    "problem_view": pv,
                },
            )
            return

        if mode == "folder":
            raw_files = body.get("files")
            if not isinstance(raw_files, list) or not raw_files:
                ctx.send_json(400, {"ok": False, "error": "files list required for folder mode"})
                return
            # Server-side defense budget against disk/memory flooding (aligns with Studio)
            max_folder_files = 200
            max_single_file_bytes = 10 * 1024 * 1024  # 10MB
            max_total_bytes = 25 * 1024 * 1024        # 25MB
            if len(raw_files) > max_folder_files:
                ctx.send_json(400, {"ok": False, "error": f"too many files: max {max_folder_files} allowed, got {len(raw_files)}"})
                return

            slug = _sanitize_slug(str(body.get("slug") or "case-folder"))
            inbox_dir = wd / "inbox" / slug
            inbox_dir.mkdir(parents=True, exist_ok=True)

            saved_files: list[Path] = []
            total_bytes = 0
            for f in raw_files:
                if not isinstance(f, dict):
                    continue
                rel = str(f.get("rel_path") or f.get("name") or "").strip().replace("\\", "/")
                if (
                    not rel
                    or rel.startswith("/")
                    or rel.startswith("../")
                    or "/../" in f"/{rel}/"
                    or re.match(r"^[A-Za-z]:", rel)  # Windows drive-letter path
                    or rel.startswith("//")  # UNC path
                ):
                    ctx.send_json(400, {"ok": False, "error": f"invalid rel_path: {rel}"})
                    return
                b64 = str(f.get("content_base64") or f.get("file_base64") or "").strip()
                if "," in b64 and b64.startswith("data:"):
                    b64 = b64.split(",", 1)[1]
                raw_bytes = base64.b64decode(b64) if b64 else b""
                if len(raw_bytes) > max_single_file_bytes:
                    ctx.send_json(400, {"ok": False, "error": f"file exceeds 10MB limit: {rel}"})
                    return
                total_bytes += len(raw_bytes)
                if total_bytes > max_total_bytes:
                    ctx.send_json(400, {"ok": False, "error": "total folder size exceeds 25MB limit"})
                    return
                dest_p = (inbox_dir / rel).resolve()
                if not dest_p.is_relative_to(inbox_dir.resolve()):
                    ctx.send_json(400, {"ok": False, "error": f"invalid rel_path: {rel}"})
                    return
                dest_p.parent.mkdir(parents=True, exist_ok=True)
                dest_p.write_bytes(raw_bytes)
                saved_files.append(dest_p)

            from optdesk.studio_analyzer import profile_inbox_assets
            dp = profile_inbox_assets(inbox_dir, slug, wd / "outputs")

            stmt_sources = [
                inbox_dir / st for st in dp.get("statement_files", []) if (inbox_dir / st).is_file()
            ]
            if stmt_sources:
                res = standalone_intake(root=wd, slug=slug, sources=stmt_sources, assets_dir=inbox_dir)
            else:
                res = {
                    "ok": True,
                    "status": "data_only",
                    "note": "未上传文字/文档题面，已跳过文本 OCR，仅保留结构化数据探针。",
                    "subproblems": 0,
                }
            pv = build_problem_view(workdir=wd, home=home, slug=slug)
            pv["data_profile"] = dp
            ctx.send_json(
                200,
                {
                    "ok": True,
                    "mode": "folder",
                    "slug": slug,
                    "thread_id": slug,
                    "files_count": len(saved_files),
                    "data_profile": dp,
                    "intake": res,
                    "problem_view": pv,
                },
            )
            return

        ctx.send_json(400, {"ok": False, "error": f"unsupported import mode: {mode}"})
    except Exception as exc:  # noqa: BLE001
        ctx.send_json(500, {"ok": False, "error": str(exc)})

def handle_intake_run(ctx, body: dict[str, Any]) -> None:
    slug = _sanitize_slug(str(body.get("slug") or "case-run"))
    thread = _sanitize_slug(str(body.get("thread_id") or slug))
    wd = ctx.workdir
    home = ctx.home

    pv = build_problem_view(workdir=wd, home=home, slug=slug)
    raw_pid = str(body.get("problem_id") or pv.get("problem_id") or "").strip()
    raw_pclass = str(body.get("problem_class") or pv.get("problem_class") or "").strip()
    solve_mode = str(body.get("solve_mode") or "").strip()
    live = bool(body.get("live", False))

    from optdesk.domain_registry import is_registered_solve_class, normalize_problem_class

    norm_class = normalize_problem_class(raw_pclass)
    has_fixture = _has_runnable_fixture(home, wd, raw_pid, norm_class)
    # Strict honesty contract: never bind custom/unregistered/intake-only problems to a golden fixture!
    if (
        not norm_class
        or norm_class in {"unknown", "unregistered", "intake_only"}
        or not is_registered_solve_class(norm_class)
        or not raw_pid
        or not has_fixture
    ):
        err_msg = (
            f"题目 '{slug}' (class={raw_pclass or '未注册'}, problem_id={raw_pid or '无算例绑定'}) "
            "尚无对应的结构化求解算例或领域求解适配器（当前已注册工业算例域：tube_cut, polyomino_cover, vrp, tsp, shortest_path）。"
            "根据系统硬法（specs/product-scope.md §4 与 specs/problem-intake.md §2.3），严禁对自定义题面或未注册域假绑内置金标（如 shortest_path=42），已诚实拦截并标记为 BLOCKED。"
        )
        out_dir = wd / "outputs"
        out_dir.mkdir(parents=True, exist_ok=True)
        blocked_sol = {
            "status": "BLOCKED",
            "objective": None,
            "solver": "none",
            "source": "no_domain_adapter_for_intake",
            "problem_id": raw_pid or None,
            "problem_class": norm_class or "unknown",
            "slug": slug,
            "meta": {
                "exact": False,
                "proven_optimal": False,
                "blocked": True,
                "method_class": "intake_blocked",
                "reason": err_msg,
            },
        }
        (out_dir / f"{slug}-solution.json").write_text(
            json.dumps(blocked_sol, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        ctx.send_json(
            400,
            {
                "ok": False,
                "status": "BLOCKED",
                "error_code": "unregistered_domain",
                "error": err_msg,
                "slug": slug,
                "domain": "unregistered",
            },
        )
        return

    problem_id = raw_pid
    problem_class = norm_class
    if not solve_mode:
        if problem_class == "tube_cut":
            solve_mode = "tube"
        elif problem_class == "polyomino_cover":
            solve_mode = "polyomino"
        elif problem_class in {"vrp", "tsp"}:
            solve_mode = "ortools"
        else:
            solve_mode = "networkx"

    py_exe = _pick_python(home)
    cmd = [
        py_exe,
        str(home / "optdesk" / "run_optdesk.py"),
        "run",
        "--fresh",
        "--slug",
        slug,
        "--thread-id",
        thread,
        "--problem-id",
        problem_id,
        "--problem-class",
        problem_class,
        "--solve-mode",
        solve_mode,
        "--workdir",
        str(wd),
        "--knowledge-mode",
        "hybrid",
        "--live-subagent" if live else "--no-live-subagent",
    ]

    cli_command = (
        f"optdesk.bat run --fresh --slug {slug} --thread-id {thread} "
        f"--problem-id {problem_id} --problem-class {problem_class} "
        f"--solve-mode {solve_mode} --workdir \"{wd}\""
    )

    # Include intake source if present under inbox/<slug>/
    inbox_slug = wd / "inbox" / slug
    if inbox_slug.is_dir():
        files = [f for f in sorted(inbox_slug.iterdir()) if f.is_file()]
        stmt_cand = None
        for f in files:
            low = f.name.lower()
            if low.endswith((".md", ".txt", ".docx", ".pdf")) or any(k in low for k in ("problem", "question", "readme", "brief", "prompt", "intake")):
                stmt_cand = f
                break
        chosen_f = stmt_cand or (files[0] if files else None)
        if chosen_f:
            cmd.extend(["--intake-in", str(chosen_f)])

    # Clear existing stages before spawning so UI shows live stage-by-stage growth
    stages_dir = wd / "runs" / thread / "stages"
    if stages_dir.is_dir():
        for old_st in stages_dir.glob("*.json"):
            try:
                old_st.unlink()
            except OSError:
                pass

    env = os.environ.copy()
    env.pop("PYTHONPATH", None)
    env.pop("PYTHONHOME", None)
    env["PYTHONNOUSERSITE"] = "1"
    env["PYTHONUNBUFFERED"] = "1"
    env["PYTHONUTF8"] = "1"
    env["OPTDESK_HOME"] = str(home)
    env["OPTDESK_WORKDIR"] = str(wd)
    env["OPTDESK_LIVE_SUBAGENT"] = "1" if live else "0"

    # Explicit replay control: do not silently force reuse
    is_replay = bool(body.get("reuse", False) or body.get("fast_demo", False))
    if solve_mode == "tube" and is_replay:
        env["OPTDESK_TUBE_REUSE"] = "1"

    def _bg_worker() -> None:
        try:
            subprocess.run(
                cmd,
                cwd=str(home),
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=300,
            )
        except Exception as exc:  # noqa: BLE001
            sys.stderr.write(f"[watch] bg run error: {exc}\n")

    t = threading.Thread(target=_bg_worker, daemon=True)
    t.start()

    ctx.send_json(
        200,
        {
            "ok": True,
            "slug": slug,
            "thread_id": thread,
            "problem_id": problem_id,
            "problem_class": problem_class,
            "solve_mode": solve_mode,
            "is_replay": is_replay,
            "command": " ".join(cmd),
            "cli_command": cli_command,
        },
    )

def handle_studio_analyze(ctx, body: dict[str, Any]) -> None:
    if not isinstance(body, dict):
        ctx.send_json(400, {"ok": False, "error": "body must be object"})
        return

    slug = _sanitize_slug(str(body.get("slug") or "studio-run"))
    prompt = str(body.get("prompt") or "").strip()

    # 1. Strictly forbid number authority in prompt & body
    forbid = find_forbidden_keys(body)
    if forbid:
        ctx.send_json(400, {"ok": False, "error": f"forbidden number key: {forbid[0]}"})
        return

    prompt_low = prompt.lower()
    for kw in ("objective", "best_cost", "tour", "routes", "proven_optimal", "global_optimal", "optima"):
        if kw in prompt_low:
            ctx.send_json(400, {"ok": False, "error": f"forbidden number key in prompt: {kw}"})
            return

    # 2. Record non-blocking initial steer context (never pause execution)
    notes_dir = ctx.workdir / "notes"
    notes_dir.mkdir(parents=True, exist_ok=True)
    steer_doc = {
        "schema_version": 1,
        "slug": slug,
        "source": "studio_analyze",
        "utc": datetime.now(timezone.utc).isoformat(),
        "lg": {
            "pause_next": False,
            "at_stage": "manual",
        },
        "pi": {
            "notes": prompt,
        },
    }
    steer_file = notes_dir / f"{slug}-human-steer.json"
    steer_file.write_text(json.dumps(steer_doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    # 3. Run deep analysis directly without pausing the pipeline
    from optdesk.studio_analyzer import run_deep_analysis

    api_key = str(body.get("api_key") or "").strip()
    model = str(
        body.get("model")
        or os.environ.get("DEEPSEEK_MODEL")
        or os.environ.get("OPTDESK_LLM_MODEL")
        or "deepseek-flash"
    ).strip()
    base_url = str(body.get("base_url") or "").strip()
    if api_key.startswith("ak-"):
        os.environ["XFYUN_API_KEY"] = api_key
        if not model or model == "deepseek-reasoner":
            model = "spark-x2.6"
    elif api_key.startswith("sk-"):
        os.environ["DEEPSEEK_API_KEY"] = api_key

    ana = run_deep_analysis(
        ctx.workdir,
        slug,
        prompt=prompt,
        home=ctx.home,
        api_key=api_key,
        model=model,
        base_url=base_url,
    )

    run_mode_raw = str(body.get("run_mode") or "fast").strip().lower()
    run_mode = "deep" if run_mode_raw == "deep" else "fast"
    data_prof = ana.get("data_profile") if isinstance(ana, dict) and isinstance(ana.get("data_profile"), dict) else {}
    data_src = "case" if data_prof.get("has_solver_dataset") else ""

    ctx.send_json(
        200,
        {
            "ok": True,
            "slug": slug,
            "run_mode": run_mode,
            "data_source": data_src,
            "analysis": ana,
            "human_required": False,
            "paused_at": "",
        },
    )



def handle_studio_confirm(ctx, body: dict[str, Any]) -> None:
    if not isinstance(body, dict):
        ctx.send_json(400, {"ok": False, "error": "body must be object"})
        return

    slug = _sanitize_slug(str(body.get("slug") or "studio-run"))
    selected_options = body.get("selected_options") if isinstance(body.get("selected_options"), dict) else {}
    extra_prompt = str(body.get("extra_prompt") or "").strip()
    run_mode_raw = str(body.get("run_mode") or "fast").strip().lower()
    run_mode = "deep" if run_mode_raw == "deep" else "fast"
    if "skip_paper" in body and body.get("skip_paper") is not None:
        skip_paper = bool(body.get("skip_paper"))
    else:
        skip_paper = (run_mode == "fast")

    # 1. Strictly forbid number authority in prompt & body
    forbid = find_forbidden_keys(body)
    if forbid:
        ctx.send_json(400, {"ok": False, "error": f"forbidden number key: {forbid[0]}"})
        return

    prompt_low = extra_prompt.lower()
    for kw in ("objective", "best_cost", "tour", "routes", "proven_optimal", "global_optimal", "optima"):
        if kw in prompt_low:
            ctx.send_json(400, {"ok": False, "error": f"forbidden number key in extra_prompt: {kw}"})
            return

    # 2. Check data profile
    from optdesk.studio_analyzer import profile_inbox_assets

    profile_path = ctx.workdir / "outputs" / f"{slug}-data-profile.json"
    if profile_path.is_file():
        try:
            prof = json.loads(profile_path.read_text(encoding="utf-8"))
        except Exception:
            prof = profile_inbox_assets(ctx.workdir / "inbox" / slug, slug, ctx.workdir / "outputs")
    else:
        prof = profile_inbox_assets(ctx.workdir / "inbox" / slug, slug, ctx.workdir / "outputs")

    has_solver_dataset = bool(prof.get("has_solver_dataset"))
    ana_file = ctx.workdir / "outputs" / f"{slug}-studio-analysis.json"
    ana_class = ""
    if ana_file.is_file():
        try:
            ana_doc = json.loads(ana_file.read_text(encoding="utf-8"))
            ana_class = str((ana_doc.get("domain_diagnosis") or {}).get("problem_class") or "").strip()
        except Exception:
            ana_class = ""
    detected_class = str(prof.get("detected_runnable_class") or ana_class or "unregistered").strip()
    raw_algo = str(selected_options.get("q_algorithm") or "").strip().lower()
    chosen_algo = raw_algo if raw_algo in ALLOWED_SOLVE_MODES else ""
    if not chosen_algo:
        from optdesk.domain_registry import normalize_problem_class
        from optdesk.pipeline.solve import _SOLVE_MODE_BY_CLASS

        canon_cls = normalize_problem_class(detected_class)
        _watch_overrides = {"tsp": "ortools", "facility_location": "facility"}
        chosen_algo = _watch_overrides.get(canon_cls) or _SOLVE_MODE_BY_CLASS.get(canon_cls, "")
    api_key = str(body.get("api_key") or "").strip()
    chosen_model = str(body.get("model") or "").strip()
    base_url = str(body.get("base_url") or "").strip()
    if api_key.startswith("ak-"):
        os.environ["XFYUN_API_KEY"] = api_key
        if not chosen_model or chosen_model == "deepseek-reasoner":
            chosen_model = "spark-x2.6"
    elif api_key.startswith("sk-"):
        os.environ["DEEPSEEK_API_KEY"] = api_key
    if base_url:
        if api_key.startswith("ak-"):
            os.environ["XFYUN_BASE_URL"] = base_url
        elif api_key.startswith("sk-"):
            os.environ["DEEPSEEK_BASE_URL"] = base_url

    if body.get("live_subagent") is not None:
        live_agent_enabled = bool(body.get("live_subagent"))
    elif body.get("force_live_agent"):
        live_agent_enabled = True
    elif chosen_model.lower() == "offline":
        live_agent_enabled = False
    elif os.environ.get("PYTEST_CURRENT_TEST"):
        live_agent_enabled = False
    else:
        from optdesk.control_plane import is_real_llm_configured

        live_agent_enabled = bool(api_key or is_real_llm_configured())

    inbox_case_dir = ctx.workdir / "inbox" / slug
    has_case_files = has_solver_dataset or (
        inbox_case_dir.is_dir() and any(p.is_file() for p in inbox_case_dir.rglob("*"))
    )
    can_run_single_agent = bool(live_agent_enabled and has_case_files)

    can_run_solver = bool(
        has_solver_dataset
        and detected_class not in {"", "unknown", "unregistered", "none"}
        and chosen_algo in ALLOWED_SOLVE_MODES
    )

    # 3. Write updated steer with pause_next=False (+ optional pinned_knowledge)
    raw_pinned = body.get("pinned_knowledge") if isinstance(body.get("pinned_knowledge"), list) else []
    pinned_clean: list[dict[str, str]] = []
    for p_item in raw_pinned[:10]:
        if not isinstance(p_item, dict):
            continue
        pid = str(p_item.get("id") or p_item.get("chunk_id") or "").strip()[:120]
        ptitle = str(p_item.get("title") or pid).strip()[:160]
        pkind = str(p_item.get("kind") or "chunk").strip()[:40]
        psnip = str(p_item.get("snippet") or "").strip()[:260]
        if pid or ptitle:
            pinned_clean.append({"id": pid, "title": ptitle, "kind": pkind, "snippet": psnip})

    notes_dir = ctx.workdir / "notes"
    notes_dir.mkdir(parents=True, exist_ok=True)
    steer_doc = {
        "schema_version": 1,
        "slug": slug,
        "source": "studio_confirm",
        "utc": datetime.now(timezone.utc).isoformat(),
        "lg": {
            "pause_next": False,
            "solve_mode": chosen_algo,
            "fresh": False,
        },
        "pi": {
            "prefer_methods": [chosen_algo],
            "notes": extra_prompt,
            "selected_options": selected_options,
            "pinned_knowledge": pinned_clean,
        },
    }
    steer_file = notes_dir / f"{slug}-human-steer.json"
    steer_file.write_text(json.dumps(steer_doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    # Assemble / refresh deterministic Knowledge Pack with human-pinned items
    try:
        from optdesk.agents.knowledge_pack import assemble_preflight_knowledge_pack

        assemble_preflight_knowledge_pack(
            ctx.workdir,
            slug,
            problem_class=detected_class,
            query_hint=extra_prompt,
            home=ctx.home,
        )
    except Exception:
        pass

    # Scenario A: Runnable dataset OR live autonomous single-agent modeling
    if can_run_solver or can_run_single_agent:
        async_run = bool(body.get("async_run"))
        async_key = (str(ctx.workdir.resolve()), slug)
        req_to = body.get("timeout")
        force_timeout = bool(body.get("force_timeout"))
        engine_param = str(body.get("engine") or "").strip().lower()
        try:
            from optdesk.agents.evolution_ledger import MAX_DEEP_ROUNDS, normalize_target_rounds

            deep_rounds = (
                normalize_target_rounds(body.get("deep_rounds"), default=5)
                if run_mode == "deep"
                else 1
            )
        except Exception:
            deep_rounds, MAX_DEEP_ROUNDS = (5 if run_mode == "deep" else 1), 10

        def _run_scenario_a() -> tuple[int, dict[str, Any]]:
            return run_studio_solve_job(
                home=ctx.home,
                workdir=ctx.workdir,
                slug=slug,
                run_mode=run_mode,
                skip_paper=skip_paper,
                deep_rounds=deep_rounds,
                MAX_DEEP_ROUNDS=MAX_DEEP_ROUNDS,
                detected_class=detected_class,
                chosen_algo=chosen_algo,
                chosen_model=chosen_model,
                selected_options=selected_options,
                extra_prompt=extra_prompt,
                live_agent_enabled=live_agent_enabled,
                has_solver_dataset=has_solver_dataset,
                can_run_solver=can_run_solver,
                can_run_single_agent=can_run_single_agent,
                req_to=req_to,
                force_timeout=force_timeout,
                engine_param=engine_param,
                prof=prof,
                body=body,
            )

        if async_run:
            ctx.send_json(
                202,
                start_async_studio_job(
                    workdir=ctx.workdir, slug=slug, run_mode=run_mode, runner=_run_scenario_a
                ),
            )
            return

        code, pay = _run_scenario_a()
        ctx.send_json(code, pay)
        return

    # Scenario B: No solver dataset or unregistered domain -> honestly BLOCKED
    out_dir = ctx.workdir / "outputs"
    out_dir.mkdir(parents=True, exist_ok=True)
    if not has_solver_dataset:
        b_reason = "题面未提供结构化坐标、距离矩阵或可解析算例附件，系统已完成定性建模研判，诚实阻断无依据的数值求解。"
        gaps = ["缺少结构化数值算例附件（CSV/JSON/Excel 算例数据）"]
    else:
        b_reason = f"识别领域为 {detected_class or 'unregistered'}，当前无已注册的匹配数值适配器或可执行求解模式（{chosen_algo or 'none'}），系统诚实阻断并禁止假绑内置金标。"
        gaps = [f"未注册可执行领域适配器: problem_class={detected_class or 'unregistered'}"]
    blocked_sol = {
        "status": "BLOCKED",
        "objective": None,
        "solver": "none",
        "source": "studio_no_solver_dataset" if not has_solver_dataset else "studio_unregistered_domain",
        "problem_id": slug,
        "problem_class": detected_class or "unregistered",
        "slug": slug,
        "meta": {
            "blocked": True,
            "is_replay": False,
            "data_source": "case",
            "reason": b_reason,
            "gap_list": gaps,
        },
    }
    (out_dir / f"{slug}-solution.json").write_text(
        json.dumps(blocked_sol, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    ctx.send_json(
        200,
        {
            "ok": True,
            "status": "BLOCKED",
            "slug": slug,
            "run_mode": run_mode,
            "skip_paper": skip_paper,
            "paper_generated": False,
            "paper_path": "",
            "paper_quality": "skipped",
            "objective": None,
            "reason": b_reason,
            "blocked_reason": b_reason,
            "gap_list": gaps,
            "data_source": "case",
            "solution": blocked_sol,
        },
    )



def handle_studio_paper(ctx, body: dict[str, Any]) -> None:
    """Deferred / on-demand academic paper generation over a validated solve."""
    if not isinstance(body, dict):
        ctx.send_json(400, {"ok": False, "error": "body must be object"})
        return

    slug_raw = str(body.get("slug") or "").strip()
    if not slug_raw:
        ctx.send_json(400, {"ok": False, "error": "slug is required"})
        return
    slug = _sanitize_slug(slug_raw)
    thread_id = str(body.get("thread_id") or "").strip() or slug
    from_stage = str(body.get("from_stage") or "draft_paper").strip()
    if from_stage not in {"explain", "draft_paper", "cite_pack", "review_pack", "provenance"}:
        from_stage = "draft_paper"

    sol_file = ctx.workdir / "outputs" / f"{slug}-solution.json"
    if not sol_file.is_file():
        ctx.send_json(
            400,
            {"ok": False, "error": f"solution missing for slug={slug!r}: {sol_file}"},
        )
        return
    try:
        sol_doc = json.loads(sol_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        ctx.send_json(400, {"ok": False, "error": f"invalid solution json: {exc}"})
        return

    sol_meta = sol_doc.get("meta") if isinstance(sol_doc, dict) and isinstance(sol_doc.get("meta"), dict) else {}
    if not isinstance(sol_doc, dict) or str(sol_doc.get("status") or "").upper() == "BLOCKED" or sol_meta.get("blocked"):
        reason = str(sol_meta.get("reason") or "solution is BLOCKED")
        ctx.send_json(
            400,
            {"ok": False, "error": f"cannot generate paper for BLOCKED solution: {reason}"},
        )
        return

    api_key = str(body.get("api_key") or "").strip()
    chosen_model = str(body.get("model") or "").strip()
    base_url = str(body.get("base_url") or "").strip()
    is_offline_model = chosen_model.lower() == "offline"
    if api_key and not is_offline_model:
        if api_key.startswith("ak-") or "spark" in chosen_model.lower():
            os.environ["XFYUN_API_KEY"] = api_key
            if not chosen_model or chosen_model == "deepseek-reasoner":
                chosen_model = "spark-x2.6"
            if base_url:
                os.environ["XFYUN_BASE_URL"] = base_url
        elif api_key.startswith("sk-") or "deepseek" in chosen_model.lower():
            os.environ["DEEPSEEK_API_KEY"] = api_key
            if base_url:
                os.environ["DEEPSEEK_BASE_URL"] = base_url
        else:
            os.environ["OPENAI_API_KEY"] = api_key
            if base_url:
                os.environ["OPENAI_BASE_URL"] = base_url
    elif base_url and not is_offline_model:
        if "spark" in chosen_model.lower():
            os.environ["XFYUN_BASE_URL"] = base_url
        elif "deepseek" in chosen_model.lower():
            os.environ["DEEPSEEK_BASE_URL"] = base_url
        else:
            os.environ["OPENAI_BASE_URL"] = base_url

    conn = None
    try:
        from optdesk.control_plane import (
            PREDECESSORS,
            build_graph,
            default_initial,
            is_real_llm_configured,
            open_sqlite_checkpointer,
            thread_config,
        )

        k_mode = os.environ.get("OPTDESK_KNOWLEDGE_MODE", "hybrid").strip().lower()
        if k_mode not in {"off", "seed", "hybrid"}:
            k_mode = "hybrid"

        live_sa: bool | None
        if is_offline_model:
            live_sa = False
        elif "live_subagent" in body and body.get("live_subagent") is not None:
            live_sa = bool(body.get("live_subagent"))
        elif api_key:
            live_sa = True
        else:
            live_sa = bool(is_real_llm_configured())

        db_file = ctx.workdir / "runs" / "optdesk.sqlite"
        db_file.parent.mkdir(parents=True, exist_ok=True)
        saver, conn = open_sqlite_checkpointer(db_file)
        app = build_graph(checkpointer=saver)
        cfg = thread_config(thread_id)

        snap = app.get_state(cfg)
        seed: dict[str, Any] | None = (
            dict(snap.values)
            if snap is not None and snap.values and snap.values.get("slug")
            else None
        )
        outputs_dir = ctx.workdir / "outputs"
        if seed is None:
            seed = default_initial(
                root=ctx.workdir,
                slug=slug,
                problem_id=str(sol_doc.get("problem_id") or slug),
                problem_class=str(sol_doc.get("problem_class") or ""),
                solve_mode=str(sol_doc.get("solver") or sol_doc.get("solve_mode") or "auto"),
                knowledge_mode=k_mode,
                live_subagent=live_sa,
                thread_id=thread_id,
                is_replay=bool(sol_meta.get("is_replay")),
                fixture_ref=str(sol_meta.get("fixture_ref") or ""),
                replay_authorized=bool(sol_meta.get("replay_authorized", True)),
                run_mode="deep",
                skip_paper=False,
            )
            if (outputs_dir / f"{slug}-schema.json").is_file():
                seed["schema_path"] = str(outputs_dir / f"{slug}-schema.json")
                seed["gate_schema_ok"] = True
            seed["solution_path"] = str(sol_file)
            if (outputs_dir / f"{slug}-validate.json").is_file():
                seed["validate_path"] = str(outputs_dir / f"{slug}-validate.json")
            seed["gate_validate_ok"] = True
            notes_dir = ctx.workdir / "notes"
            for _key, _fname in (
                ("research_path", f"{slug}-research.md"),
                ("retrieval_path", f"{slug}-retrieval.json"),
                ("explain_path", f"{slug}-explain.md"),
            ):
                if (outputs_dir / _fname).is_file():
                    seed[_key] = str(outputs_dir / _fname)
                elif (notes_dir / _fname).is_file():
                    seed[_key] = str(notes_dir / _fname)
            if (outputs_dir / f"{slug}-plan.md").is_file():
                seed["plan_path"] = str(outputs_dir / f"{slug}-plan.md")
            elif (outputs_dir / ".plans" / f"{slug}.md").is_file():
                seed["plan_path"] = str(outputs_dir / ".plans" / f"{slug}.md")
        else:
            seed["skip_paper"] = False
            seed["run_mode"] = "deep"
            seed["paper_quality"] = ""
            seed["paper_degraded_reason"] = ""
            seed["revise_count"] = 0
            seed["live_subagent"] = live_sa
            if not seed.get("solution_path"):
                seed["solution_path"] = str(sol_file)
            seed["gate_validate_ok"] = True

        if is_offline_model:
            seed["llm_model"] = ""
        elif chosen_model:
            seed["llm_model"] = chosen_model
        seed["human_required"] = False
        seed["steer_pause"] = False
        seed["last_error"] = ""
        if body.get("force_live_agent"):
            seed["force_live_agent"] = True
        seed["stage"] = from_stage
        as_node = PREDECESSORS.get(from_stage, "explain")
        app.update_state(cfg, seed, as_node=as_node)

        paper_timeout = float(os.environ.get("OPTDESK_PAPER_TIMEOUT", "180.0"))
        paper_err: list[str] = []
        final_box: dict[str, Any] = {}

        def _run_paper() -> None:
            try:
                final_box["final"] = app.invoke(None, cfg)
            except Exception as p_exc:  # noqa: BLE001
                paper_err.append(f"{type(p_exc).__name__}: {p_exc}")

        p_thread = threading.Thread(target=_run_paper, daemon=True, name=f"paper-{slug}")
        p_thread.start()
        p_thread.join(paper_timeout)
        if p_thread.is_alive():
            ctx.send_json(504, {"ok": False, "error": f"Gateway Timeout: paper generation exceeded {paper_timeout:.0f}s"})
            return
        if paper_err:
            ctx.send_json(500, {"ok": False, "error": paper_err[0]})
            return
        final = final_box.get("final") or {}
    except Exception as exc:  # noqa: BLE001
        ctx.send_json(500, {"ok": False, "error": f"paper generation failed: {exc}"})
        return
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass
            conn = None

    paper_p = str((final or {}).get("paper_path") or "")
    paper_ok = bool(paper_p and Path(paper_p).is_file())
    ctx.send_json(
        200,
        {
            "ok": bool(paper_ok and not (final or {}).get("human_required")),
            "slug": slug,
            "thread_id": thread_id,
            "paper_path": paper_p,
            "paper_generated": paper_ok,
            "paper_quality": str((final or {}).get("paper_quality") or ("template_render" if paper_ok else "skipped")),
            "paper_degraded_reason": str((final or {}).get("paper_degraded_reason") or ""),
            "gate_r1_ok": bool((final or {}).get("gate_r1_ok")),
            "gate_r2_ok": bool((final or {}).get("gate_r2_ok")),
            "provenance_path": str((final or {}).get("provenance_path") or ""),
        },
    )
