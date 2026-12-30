"""Watch snapshot aggregator (data plane) — pure disk/event read, no LLM.

Contract (schema_version=1) — fields for GET /api/snapshot consumers:
  schema_version, generated_utc, slug, thread_id, live_subagent, status,
  current, stages, dispatches, events, thinking, artifacts, honesty,
  poll, dialogue, problem_view, evolution, error, next_actions.

Core loaders live under ``optdesk/watch/`` (``events.py``, ``problem_view.py``,
``diagnostics.py``); this module orchestrates ``build_snapshot`` and enforces
zero LLM SDK imports across the entire watch data plane.
"""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path
from typing import Any

from optdesk.human_steer import build_dialogue
from optdesk.paths import optdesk_home, optdesk_workdir
from optdesk.watch.diagnostics import (
    _build_error_block,
    _build_next_actions,
    _overall_status,
)
from optdesk.watch.events import (
    LOG_FULL_MAX_BYTES,
    LOG_TAIL_BYTES,
    MAX_EVIDENCE,
    MAX_EVENTS,
    POLL_SCHEMA,
    SCHEMA_VERSION,
    TEXT_CLIP,
    _CANONICAL_DOMAINS,
    _REQUIRED_TOP,
    _env_live_subagent,
    _read_json,
    _rel_or_str,
    _utc,
    build_dispatches,
    collect_artifacts,
    compute_source_fingerprint,
    detect_subagent_calls,
    load_stages,
    parse_lead_events,
    read_log_text,
)
from optdesk.watch.problem_view import build_problem_view


def build_snapshot(
    *,
    slug: str,
    thread_id: str | None = None,
    root: Path | None = None,
    workdir: Path | None = None,
    prev_fingerprint: str | None = None,
    prev_events_count: int | None = None,
) -> dict[str, Any]:
    """Aggregate L0–L4 watch snapshot for one slug/thread. Never calls an LLM."""
    home = (root or optdesk_home()).resolve()
    wd = (workdir or optdesk_workdir()).resolve()
    slug = (slug or "").strip() or "default"
    tid = (thread_id or slug).strip() or slug

    fp_info = compute_source_fingerprint(slug=slug, thread_id=tid, workdir=wd)
    sources_fresh = bool(fp_info.get("sources_fresh"))

    runs_thread = wd / "runs" / tid
    agents = wd / "outputs" / ".agents" / slug
    live = _env_live_subagent()

    stages, latest = load_stages(runs_thread, sources_fresh=sources_fresh)
    has_stages = bool(stages)
    honesty_msgs: list[str] = []

    if not has_stages:
        honesty_msgs.append("no_product_run: missing runs/<thread>/stages")

    status = _overall_status(
        has_stages=has_stages,
        latest=latest,
        stages=stages,
        sources_fresh=sources_fresh,
    )

    # current from latest_snapshot or last stage
    if latest:
        cur_src = latest
    elif stages:
        last = stages[-1]
        cur_src = {
            "node": last.get("node"),
            "stage": last.get("stage"),
            "human_required": last.get("human_required"),
            "last_error": last.get("last_error"),
            **(last.get("counters") or {}),
        }
    else:
        cur_src = {}

    current = {
        "node": cur_src.get("node"),
        "stage": cur_src.get("stage"),
        "human_required": bool(cur_src.get("human_required")),
        "last_error": cur_src.get("last_error") or "",
        "counters": {
            "solver_tune": int(cur_src.get("solver_tune") or 0),
            "schema_repair": int(cur_src.get("schema_repair") or 0),
            "validate_repair": int(cur_src.get("validate_repair") or 0),
            "revise_count": int(cur_src.get("revise_count") or 0),
        },
    }
    if stages and stages[-1].get("counters") and not latest:
        current["counters"] = dict(stages[-1]["counters"])

    # M1 Part3: stable error surface for UI (banner / copy / stage jump)
    err_block = _build_error_block(current=current, stages=stages, status=status)
    if err_block.get("stage_seq") is not None:
        current["error_stage_seq"] = err_block["stage_seq"]
    current["has_error"] = bool(err_block.get("has_error"))

    next_actions = _build_next_actions(
        slug=slug,
        thread_id=tid,
        workdir=wd,
        home=home,
        current=current,
        stages=stages,
        status=status,
        error=err_block,
    )
    err_block = dict(err_block)
    err_block["next_actions"] = next_actions

    dispatches: list[dict[str, Any]] = []
    events: list[dict[str, Any]] = []
    thinking_any = False
    events_truncated = False
    events_cap_hit = False
    log_cursors: dict[str, dict[str, Any]] = {}
    transcript_missing = False
    if agents.is_dir():
        (
            dispatches,
            events,
            thinking_any,
            dmsgs,
            events_truncated,
            log_cursors,
            events_cap_hit,
            transcript_missing,
        ) = build_dispatches(agents, root=wd, home=home, slug=slug)
        honesty_msgs.extend(dmsgs)
    elif has_stages:
        honesty_msgs.append("agents_dir_missing: no outputs/.agents/<slug>")

    # summary stats for P2 UI / gates
    event_kind_totals: dict[str, int] = {}
    for e in events:
        k = str(e.get("kind") or "")
        event_kind_totals[k] = event_kind_totals.get(k, 0) + 1
    sub_event_count = sum(1 for e in events if e.get("source") == "sub")
    lead_event_count = sum(1 for e in events if e.get("source") == "lead")
    children_n = sum(len(d.get("children") or []) for d in dispatches)

    thinking = (
        {
            "status": "available",
            "note": "thinking/reasoning present in lead stream",
        }
        if thinking_any
        else {
            "status": "thinking_unavailable",
            "note": (
                "thinking_unavailable — 模型未返回思维链；以下为工具与回复轨迹（L2）"
            ),
        }
    )

    stage_paths = None
    if latest:
        stage_paths = dict(latest.get("paths") or {})
    elif stages:
        stage_paths = dict(stages[-1].get("paths") or {})

    artifacts = collect_artifacts(wd, slug, tid, stage_paths)

    honesty = {
        "missing_stages": not has_stages,
        "live_off": not live,
        "transcript_missing": transcript_missing,
        "messages": honesty_msgs,
        "events_truncated": events_truncated,
        "events_cap_hit": events_cap_hit,
    }

    if not live:
        honesty["messages"] = list(honesty["messages"]) + ["LIVE=0: no live subagent expected"]
    if events_truncated:
        honesty["messages"] = list(honesty["messages"]) + [
            "events_truncated: large lead log tailed and/or events capped"
        ]

    ev_count = len(events)
    prev_ev = prev_events_count if prev_events_count is not None else None
    events_added = (ev_count - prev_ev) if prev_ev is not None else None
    dirty = True
    if prev_fingerprint is not None:
        dirty = prev_fingerprint != fp_info["fingerprint"]

    poll = {
        "schema_poll": POLL_SCHEMA,
        "fingerprint": fp_info["fingerprint"],
        "dirty": dirty,
        "stages_count": len(stages),
        "stages_mtime_max": fp_info.get("stages_mtime_max"),
        "agents_mtime_max": fp_info.get("agents_mtime_max"),
        "sources_fresh": sources_fresh,
        "log_cursors": log_cursors or fp_info.get("log_cursors") or {},
        "events_count": ev_count,
        "events_added": events_added,
        "events_truncated": events_truncated,
        "events_cap_hit": events_cap_hit,
        "max_events": MAX_EVENTS,
        "event_kinds": event_kind_totals,
        "lead_events": lead_event_count,
        "sub_events": sub_event_count,
        "children_count": children_n,
    }

    process = {
        "subagent_dispatches": sum(1 for d in dispatches if d.get("subagent_detected")),
        "cosplay_dispatches": sum(1 for d in dispatches if d.get("cosplay")),
        "children_count": children_n,
        "transcript_missing": transcript_missing,
        "event_kinds": event_kind_totals,
        "lead_events": lead_event_count,
        "sub_events": sub_event_count,
    }

    tier2 = {
        "pi_session_env": False,
        "sessions_root": "",
        "sessions_root_exists": False,
        "recent": [],
        "kanban_hint": "START.bat / START.sh 启动 Web Studio",
        "supervise_hint": "tools/validate_solution.py 独立数学与物理校验",
        "deep_links": [],
        "honesty": [],
    }

    # Optional Langfuse — surface only; does not replace Watch
    lf_raw = (os.environ.get("OPTDESK_LANGFUSE") or os.environ.get("LANGFUSE_ENABLED") or "0").strip().lower()
    lf_on = lf_raw in {"1", "true", "yes", "on"}
    tier3 = {
        "enabled": lf_on,
        "note": (
            "Langfuse wired (env on) — still secondary to Watch"
            if lf_on
            else "optional portfolio/debug graph; set OPTDESK_LANGFUSE=1 + keys to enable spans"
        ),
        "host": (os.environ.get("LANGFUSE_HOST") or os.environ.get("LANGFUSE_BASE_URL") or ""),
        "replaces_watch": False,
    }

    dialogue = build_dialogue(
        workdir=wd,
        slug=slug,
        stages=stages if isinstance(stages, list) else [],
        current=current if isinstance(current, dict) else {},
        status=str(status or ""),
        artifacts=artifacts if isinstance(artifacts, dict) else {},
        honesty_messages=list(honesty.get("messages") or [])
        if isinstance(honesty, dict)
        else [],
    )

    problem_view = build_problem_view(
        workdir=wd,
        home=home,
        slug=slug,
        stage_paths=stage_paths,
    )

    # Infer active domain
    active_domain = "generic"
    for d_name in _CANONICAL_DOMAINS:
        if d_name in slug.lower() or (isinstance(problem_view, dict) and d_name in str(problem_view.get("problem_id", "")).lower()):
            active_domain = d_name
            break
    if active_domain == "generic" and isinstance(dispatches, list):
        for disp in dispatches:
            role_str = str(disp.get("role", "")).lower()
            for d_name in _CANONICAL_DOMAINS:
                if f"or-{d_name}" in role_str or f"or_{d_name}" in role_str:
                    active_domain = d_name
                    break
            if active_domain != "generic":
                break

    domain_roles: list[dict[str, Any]] = []

    evolution_ledger: dict[str, Any] | None = None
    evo_path = wd / "notes" / f"{slug}-experiments.json"
    if evo_path.is_file():
        try:
            _evo_raw = json.loads(evo_path.read_text(encoding="utf-8"))
            if isinstance(_evo_raw, dict) and isinstance(_evo_raw.get("rounds"), list):
                evolution_ledger = _evo_raw
        except (OSError, json.JSONDecodeError):
            evolution_ledger = None

    snap: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "generated_utc": _utc(),
        "slug": slug,
        "thread_id": tid,
        "live_subagent": live,
        "status": status,
        "current": current,
        "stages": stages,
        "dispatches": dispatches,
        "events": events,
        "thinking": thinking,
        "artifacts": artifacts,
        "honesty": honesty,
        "poll": poll,
        "process": process,
        "tier2": tier2,
        "tier3": tier3,
        "dialogue": dialogue,
        "problem_view": problem_view,
        "domain": active_domain,
        "domain_roles": domain_roles,
        "evolution": evolution_ledger,
        "ui": {"phase": "P5", "event_cap_server": MAX_EVENTS, "dialogue": True, "problem_workbench": True},
        # M1 path contract: root alias = workdir (case data); home = install
        "root": str(wd),
        "workdir": str(wd),
        "home": str(home),
        "error": err_block,
        "next_actions": next_actions,
    }
    return snap


def validate_snapshot_shape(snap: dict[str, Any]) -> list[str]:
    errs: list[str] = []
    for k in _REQUIRED_TOP:
        if k not in snap:
            errs.append(f"missing top key: {k}")
    if snap.get("schema_version") != SCHEMA_VERSION:
        errs.append(f"schema_version != {SCHEMA_VERSION}")
    if not isinstance(snap.get("stages"), list):
        errs.append("stages must be list")
    if not isinstance(snap.get("dispatches"), list):
        errs.append("dispatches must be list")
    if not isinstance(snap.get("events"), list):
        errs.append("events must be list")
    th = snap.get("thinking") or {}
    if th.get("status") not in {"available", "thinking_unavailable"}:
        errs.append("thinking.status invalid")
    poll = snap.get("poll")
    if poll is not None:
        if not isinstance(poll, dict):
            errs.append("poll must be dict")
        else:
            for pk in ("fingerprint", "stages_count", "events_count"):
                if pk not in poll:
                    errs.append(f"poll missing {pk}")
    return errs


def assert_no_llm_imports(source_path: Path | None = None) -> None:
    """Gate helper: watch_snapshot and optdesk/watch/*.py must not pull LLM SDKs."""
    targets = [source_path] if source_path is not None else [
        Path(__file__),
        *sorted((Path(__file__).resolve().parent / "watch").glob("*.py")),
    ]
    patterns = (
        re.compile(r"(?m)^\s*import\s+openai\b"),
        re.compile(r"(?m)^\s*from\s+openai\b"),
        re.compile(r"(?m)^\s*import\s+anthropic\b"),
        re.compile(r"(?m)^\s*from\s+anthropic\b"),
        re.compile(r"(?m)^\s*import\s+litellm\b"),
        re.compile(r"(?m)^\s*from\s+litellm\b"),
        re.compile(r"(?m)^\s*import\s+google\.generativeai\b"),
        re.compile(r"(?m)^\s*from\s+google\.generativeai\b"),
    )
    for path in targets:
        text = path.read_text(encoding="utf-8")
        for pat in patterns:
            if pat.search(text):
                raise AssertionError(f"LLM import banned in {path.name}: {pat.pattern}")


__all__ = [
    "SCHEMA_VERSION",
    "POLL_SCHEMA",
    "build_snapshot",
    "build_problem_view",
    "compute_source_fingerprint",
    "validate_snapshot_shape",
    "parse_lead_events",
    "read_log_text",
    "detect_subagent_calls",
    "assert_no_llm_imports",
]
