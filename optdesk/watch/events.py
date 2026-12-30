"""Stage, log, dispatch, fingerprint, and artifact loaders for Watch snapshots."""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from optdesk.paths import optdesk_workdir

_CANONICAL_DOMAINS: tuple[str, ...] = (
    "tube",
    "routing",
    "scheduling",
    "project",
    "inventory",
    "facility",
    "rostering",
    "microgrid",
    "pricing",
    "finance",
)

_SUBAGENT_DETECT_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r'"tool(?:_name|Name)?"\s*:\s*"subagent"', re.I),
    re.compile(r"\btool\s*(?:call|use|invocation)?\s*[:=]?\s*subagent\b", re.I),
    re.compile(r'"name"\s*:\s*"subagent"', re.I),
    re.compile(
        r"\bor[-_](?:analyst|verifier|reviewer|researcher|modeler|writer|verifier_writer|orchestrator|"
        r"(?:tube|routing|vrp|jssp|scheduling|project|inventory|facility|rostering|microgrid|pricing|finance)[-_a-z0-9]+|composite[-_]lead)\b",
        re.I,
    ),
    re.compile(r"\bsubagent\s*\(", re.I),
    re.compile(r'"agent"\s*:\s*"(?:or[-_][a-z0-9_-]+|supervisor)"', re.I),
    re.compile(r"transfer_to_or_", re.I),
    re.compile(r"\[subagent\]", re.I),
)


def detect_subagent_calls(log_text: str) -> tuple[bool, list[str]]:
    """Heuristic scan of log text for subagent tool / agent evidence."""
    if not log_text:
        return False, []
    evidence: list[str] = []
    for line in log_text.splitlines():
        s = line.strip()
        if not s:
            continue
        for pat in _SUBAGENT_DETECT_PATTERNS:
            if pat.search(s):
                evidence.append(s[:240])
                break
        if len(evidence) >= 12:
            break
    strong = any(
        re.search(
            r'"tool(?:_name|Name)?"\s*:\s*"subagent"|\btool\s+call\s+subagent\b|"agent"\s*:\s*"(?:or[-_]|supervisor)|transfer_to_or_',
            e,
            re.I,
        )
        for e in evidence
    )
    has_or = any(
        re.search(
            r"\bor[-_](?:verifier|reviewer|researcher|modeler|writer|verifier_writer|orchestrator|"
            r"(?:tube|routing|vrp|jssp|scheduling|project|inventory|facility|rostering|microgrid|pricing|finance)[-_a-z0-9]+|composite[-_]lead)\b",
            e,
            re.I,
        )
        for e in evidence
    )
    has_sub_word = any(
        re.search(r"\bsubagent\b", e, re.I) for e in evidence
    )
    detected = bool(strong or (has_or and has_sub_word) or len(evidence) >= 2)
    return detected, evidence


SCHEMA_VERSION = 1
# P1: bump poll contract; snapshot shape stays backward-compatible (+ optional poll).
POLL_SCHEMA = 1
MAX_EVENTS = 400
MAX_EVIDENCE = 8
# Prefer full file up to this size; else tail (P1: larger than old 256KiB).
LOG_FULL_MAX_BYTES = 1_500_000
LOG_TAIL_BYTES = 768 * 1024
# Stage/log mtime within this window → overall status may be "running".
LIVE_MTIME_S = 25.0
TEXT_CLIP = 400

_STAGE_ROLE: dict[str, str] = {
    "supervisor": "or-supervisor",
    "analyst": "or-analyst",
    "or_analyst": "or-analyst",
    "research": "or-researcher",
    "or_researcher": "or-researcher",
    "model": "or-modeler",
    "or_modeler": "or-modeler",
    "modeler_track_a": "or-modeler",
    "modeler_track_b": "or-modeler",
    "tier_c_focus": "or-modeler",
    "cite": "or-verifier",
    "validator": "or-verifier",
    "table_render": "or-verifier",
    "doc_gate": "or-verifier",
    "or_verifier": "or-verifier",
    "or_writer": "or-writer",
    "or_reviewer": "or-reviewer",
    "or_verifier_writer": "or-verifier",
    "review": "or-reviewer",
    "draft": "or-writer",
    "explain": "or-writer",
    "orchestrate": "or-orchestrator",
}

_ALL_LEAD_STAGES = "|".join(re.escape(k) for k in _STAGE_ROLE.keys())
_LEAD_NAME_RE = re.compile(
    rf"^(?P<stage>{_ALL_LEAD_STAGES})(?:-lead)?(?:-(?P<ts>\d{{8}}T\d{{6}}Z))?\.log$",
    re.I,
)

_REQUIRED_TOP = (
    "schema_version",
    "generated_utc",
    "slug",
    "thread_id",
    "live_subagent",
    "status",
    "current",
    "stages",
    "dispatches",
    "events",
    "thinking",
    "artifacts",
    "honesty",
)


def _utc() -> str:
    return datetime.now(timezone.utc).isoformat()


def _rel_or_str(path: Path | None, root: Path) -> str | None:
    if path is None:
        return None
    try:
        return str(path.resolve().relative_to(root.resolve())).replace("\\", "/")
    except ValueError:
        return str(path)


def _clip(text: str, n: int = TEXT_CLIP) -> str:
    t = (text or "").replace("\r\n", "\n").strip()
    if len(t) <= n:
        return t
    return t[: n - 1] + "…"


def _read_json(path: Path) -> dict[str, Any] | None:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return None
    return raw if isinstance(raw, dict) else None


def _read_text_tail(path: Path, max_bytes: int = LOG_TAIL_BYTES) -> str:
    text, _, _ = read_log_text(path, max_full=max_bytes, max_tail=max_bytes)
    return text


def read_log_text(
    path: Path,
    *,
    max_full: int = LOG_FULL_MAX_BYTES,
    max_tail: int = LOG_TAIL_BYTES,
    from_offset: int | None = None,
) -> tuple[str, int, bool]:
    """Read lead log bytes.

    Returns (text, file_size, truncated).
    - If from_offset is set, read from that byte offset to EOF (incremental).
    - Else if size <= max_full, read whole file.
    - Else read last max_tail bytes (truncated=True).
    """
    try:
        size = path.stat().st_size
    except OSError:
        return "", 0, False
    if size <= 0:
        return "", 0, False
    try:
        with path.open("rb") as f:
            if from_offset is not None:
                off = max(0, min(int(from_offset), size))
                # re-sync to line start if mid-file
                if off > 0:
                    f.seek(off - 1)
                    prev = f.read(1)
                    if prev != b"\n":
                        # skip partial line
                        f.readline()
                        off = f.tell()
                    else:
                        f.seek(off)
                else:
                    f.seek(0)
                    off = 0
                data = f.read()
                return data.decode("utf-8", errors="replace"), size, False
            if size <= max_full:
                data = f.read()
                return data.decode("utf-8", errors="replace"), size, False
            f.seek(max(0, size - max_tail))
            data = f.read()
            # drop partial first line after seek
            if size > max_tail and b"\n" in data:
                data = data.split(b"\n", 1)[1]
            return data.decode("utf-8", errors="replace"), size, True
    except OSError:
        return "", 0, False


def compute_source_fingerprint(
    *,
    slug: str,
    thread_id: str | None = None,
    workdir: Path | None = None,
) -> dict[str, Any]:
    """Cheap dirty detector — no lead parse. P1 poll plane."""
    wd = (workdir or optdesk_workdir()).resolve()
    slug = (slug or "").strip() or "default"
    tid = (thread_id or slug).strip() or slug
    runs_thread = wd / "runs" / tid
    stages_dir = runs_thread / "stages"
    agents = wd / "outputs" / ".agents" / slug

    stage_files: list[tuple[str, int, float]] = []
    stages_mtime_max = 0.0
    if stages_dir.is_dir():
        for p in sorted(stages_dir.glob("*.json")):
            try:
                st = p.stat()
            except OSError:
                continue
            stage_files.append((p.name, int(st.st_size), float(st.st_mtime)))
            stages_mtime_max = max(stages_mtime_max, float(st.st_mtime))

    log_cursors: dict[str, dict[str, float | int | str]] = {}
    agents_mtime_max = 0.0
    if agents.is_dir():
        for p in sorted(agents.glob("*.log")):
            try:
                st = p.stat()
            except OSError:
                continue
            rel = _rel_or_str(p, wd) or p.name
            log_cursors[rel] = {
                "size": int(st.st_size),
                "mtime": float(st.st_mtime),
                "name": p.name,
            }
            agents_mtime_max = max(agents_mtime_max, float(st.st_mtime))
        for p in sorted(agents.glob("*.json")):
            try:
                st = p.stat()
            except OSError:
                continue
            agents_mtime_max = max(agents_mtime_max, float(st.st_mtime))

    h = hashlib.sha1()
    h.update(f"{slug}|{tid}|".encode())
    for name, sz, mt in stage_files:
        h.update(f"s:{name}:{sz}:{mt:.3f}|".encode())
    for rel in sorted(log_cursors):
        c = log_cursors[rel]
        h.update(f"l:{rel}:{c['size']}:{float(c['mtime']):.3f}|".encode())
    # Track key problem/solution artifacts so importing or solving triggers poll dirty
    for art_rel in (
        f"outputs/{slug}-intake.json",
        f"notes/{slug}-problem-brief.md",
        f"outputs/{slug}-schema.json",
        f"outputs/{slug}-solution.json",
        f"outputs/{slug}-validate.json",
        f"papers/{slug}.md",
    ):
        ap = wd / art_rel
        try:
            if ap.is_file():
                ast = ap.stat()
                h.update(f"a:{art_rel}:{int(ast.st_size)}:{float(ast.st_mtime):.3f}|".encode())
        except OSError:
            pass
    fingerprint = h.hexdigest()[:16]

    now = time.time()
    fresh = False
    if stages_mtime_max and (now - stages_mtime_max) <= LIVE_MTIME_S:
        fresh = True
    if agents_mtime_max and (now - agents_mtime_max) <= LIVE_MTIME_S:
        fresh = True

    return {
        "schema_poll": POLL_SCHEMA,
        "slug": slug,
        "thread_id": tid,
        "fingerprint": fingerprint,
        "stages_count": len(stage_files),
        "stages_mtime_max": stages_mtime_max or None,
        "agents_mtime_max": agents_mtime_max or None,
        "log_cursors": log_cursors,
        "sources_fresh": fresh,
        "generated_utc": _utc(),
    }


def _env_live_subagent() -> bool:
    raw = (os.environ.get("OPTDESK_LIVE_SUBAGENT") or "1").strip().lower()
    if raw in {"0", "false", "no", "off"}:
        return False
    return True


def _stage_state(snap: dict[str, Any], *, is_last: bool, sources_fresh: bool = False) -> str:
    if snap.get("human_required"):
        return "blocked"
    err = (snap.get("last_error") or "").strip()
    if err:
        return "fail"
    node = str(snap.get("node") or "")
    stage = str(snap.get("stage") or "")
    if is_last and node in {"human_stop", "provenance"} and stage in {"end", "human", "provenance"}:
        return "blocked" if snap.get("human_required") else "ok"
    if is_last and stage in {"end"}:
        return "ok"
    # P1: last stage with fresh mtime → running (live spine)
    if is_last and sources_fresh and stage not in {"end"}:
        return "running"
    return "ok"


def _parse_stage_file(
    path: Path, seq: int, *, is_last: bool, sources_fresh: bool = False
) -> dict[str, Any]:
    data = _read_json(path) or {}
    gates = {
        "schema": data.get("gate_schema_ok"),
        "validate": data.get("gate_validate_ok"),
    }
    return {
        "seq": seq,
        "file": path.name,
        "node": data.get("node") or path.stem.split("_", 1)[-1],
        "stage": data.get("stage"),
        "utc": data.get("utc") or "",
        "state": _stage_state(data, is_last=is_last, sources_fresh=sources_fresh),
        "human_required": bool(data.get("human_required")),
        "last_error": data.get("last_error") or "",
        "gates": gates,
        "paths": dict(data.get("paths") or {}),
        "counters": {
            "solver_tune": int(data.get("solver_tune") or 0),
            "schema_repair": int(data.get("schema_repair") or 0),
            "validate_repair": int(data.get("validate_repair") or 0),
            "revise_count": int(data.get("revise_count") or 0),
        },
    }


def load_stages(
    runs_thread: Path, *, sources_fresh: bool = False
) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    stages_dir = runs_thread / "stages"
    if not stages_dir.is_dir():
        return [], None
    files = sorted(stages_dir.glob("*.json"), key=lambda p: p.name)
    if not files:
        return [], None
    raw_out: list[dict[str, Any]] = []
    for i, fp in enumerate(files, 1):
        raw_out.append(
            _parse_stage_file(
                fp, i, is_last=(i == len(files)), sources_fresh=sources_fresh
            )
        )
    # Collapse consecutive multi-agent step files with identical (node, last_error, human_required)
    # when a run has many granular step files (>24), preserving exact progression transitions.
    if len(raw_out) > 24:
        collapsed: list[dict[str, Any]] = []
        run_counts: list[int] = []
        for item in raw_out:
            if (
                collapsed
                and collapsed[-1].get("node") == item.get("node")
                and (collapsed[-1].get("last_error") or "") == (item.get("last_error") or "")
                and bool(collapsed[-1].get("human_required")) == bool(item.get("human_required"))
            ):
                collapsed[-1] = dict(item)
                run_counts[-1] += 1
            else:
                collapsed.append(dict(item))
                run_counts.append(1)
        out: list[dict[str, Any]] = []
        for idx, (st_item, cnt) in enumerate(zip(collapsed, run_counts), 1):
            st_item["raw_seq"] = st_item.get("seq")
            st_item["seq"] = idx
            st_item["step_count"] = cnt
            if cnt > 1 and not st_item.get("stage"):
                st_item["stage"] = f"共 {cnt} 步"
            out.append(st_item)
    else:
        out = raw_out
    latest = _read_json(runs_thread / "latest_snapshot.json")
    return out, latest


def _infer_stage_role_from_name(name: str) -> tuple[str, str]:
    m = _LEAD_NAME_RE.match(name)
    if m:
        st = m.group("stage").lower()
        return st, _STAGE_ROLE.get(st, f"or-{st}")
    lower = name.lower()
    for key, role in _STAGE_ROLE.items():
        if lower.startswith(key):
            return key, role
    return "unknown", "unknown"


def _latest_lead_logs(agents: Path) -> dict[str, Path]:
    """stage -> newest *-lead-*.log (or stage-lead.log)."""
    best: dict[str, Path] = {}
    if not agents.is_dir():
        return best
    for p in agents.glob("*.log"):
        stage, _ = _infer_stage_role_from_name(p.name)
        if stage == "unknown" and "-lead" not in p.name.lower():
            if p.stem == agents.name or p.stem in {"agent", "multiagent", "supervisor"}:
                stage = "supervisor"
            else:
                continue
        if stage == "unknown":
            # e.g. foo-lead-....log
            parts = p.name.split("-lead", 1)
            stage = parts[0].lower() if parts else "unknown"
        prev = best.get(stage)
        if prev is None or p.stat().st_mtime >= prev.stat().st_mtime:
            best[stage] = p
    return best


def _load_harness(agents: Path, stage: str) -> tuple[Path | None, dict[str, Any] | None]:
    candidates = [
        agents / f"{stage}-harness.json",
        agents / f"{stage}-subagent.json",
    ]
    for c in candidates:
        if c.is_file():
            return c, _read_json(c)
    # any *stage*harness*
    for p in sorted(agents.glob(f"{stage}*harness*.json")):
        return p, _read_json(p)
    for p in sorted(agents.glob(f"{stage}*subagent*.json")):
        return p, _read_json(p)
    return None, None


def _extract_text_blocks(obj: Any, out: list[str], *, keys: tuple[str, ...] = ("text", "thinking", "reasoning")) -> None:
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in keys and isinstance(v, str) and v.strip():
                out.append(v)
            else:
                _extract_text_blocks(v, out, keys=keys)
    elif isinstance(obj, list):
        for it in obj:
            _extract_text_blocks(it, out, keys=keys)


def _tool_name_from_obj(obj: dict[str, Any]) -> str:
    for k in ("toolName", "name", "tool_name"):
        v = obj.get(k)
        if isinstance(v, str) and v.strip():
            return v.strip()
    return "?"


def _extract_subagent_role(args: Any) -> str | None:
    if not isinstance(args, dict):
        return None
    for k in ("agent", "agentName", "name", "role"):
        v = args.get(k)
        if isinstance(v, str) and v.strip():
            return v.strip()
    # nested
    for v in args.values():
        if isinstance(v, dict):
            r = _extract_subagent_role(v)
            if r:
                return r
    return None


def parse_lead_events(
    text: str,
    *,
    dispatch_id: str,
    max_events: int = MAX_EVENTS,
) -> tuple[list[dict[str, Any]], bool, list[str]]:
    """Parse agent JSONL lead stream into compact events.

    Returns (events, thinking_found, subagent_roles_seen).
    """
    events: list[dict[str, Any]] = []
    thinking_found = False
    roles_seen: list[str] = []
    if not text:
        return events, thinking_found, roles_seen

    def push(kind: str, body: str, t: str = "", **extra: Any) -> None:
        nonlocal thinking_found
        if kind == "thinking" and body.strip():
            thinking_found = True
        ev: dict[str, Any] = {
            "t": t or "",
            "source": "lead",
            "kind": kind,
            "text": _clip(body),
            "dispatch_id": dispatch_id,
        }
        ev.update(extra)
        events.append(ev)
        if len(events) > max_events * 2:
            del events[: len(events) - max_events]

    def note_role(args: Any) -> None:
        r = _extract_subagent_role(args)
        if r and r not in roles_seen:
            roles_seen.append(r)

    for line in text.splitlines():
        s = line.strip()
        if not s:
            continue
        if s.startswith("stage=") or s.startswith("slug=") or s.startswith("cmd="):
            if not s.startswith("cmd="):
                push("meta", s)
            continue
        try:
            obj = json.loads(s)
        except json.JSONDecodeError:
            if len(s) < 300:
                push("meta", s)
            continue
        if not isinstance(obj, dict):
            continue
        et = str(obj.get("type") or obj.get("event") or "")
        ts = str(obj.get("timestamp") or obj.get("utc") or "")

        # Multi-agent callback events
        if et in {"stage", "agent_start", "agent_end"}:
            ag = obj.get("agent") or "supervisor"
            step = obj.get("step")
            push(et, f"{et} step={step} agent={ag}", ts, agent=ag)
            continue

        if et == "tool_start":
            tool_name = str(obj.get("tool") or "")
            ag = obj.get("agent") or "agent"
            push("tool", f"{tool_name} agent={ag}", ts, tool=tool_name, agent=ag)
            continue

        # P2: native toolCall shape
        if et in {"toolCall", "tool_call"}:
            name = _tool_name_from_obj(obj)
            args = obj.get("arguments") or obj.get("args") or {}
            if name == "subagent":
                note_role(args)
                role = _extract_subagent_role(args) or "?"
                push("tool", f"subagent agent={role}", ts, tool="subagent", agent=role)
            else:
                push(
                    "tool",
                    f"{name} {_clip(json.dumps(args, ensure_ascii=False), 240)}",
                    ts,
                    tool=name,
                )
            continue

        if et == "tool_execution_start":
            name = _tool_name_from_obj(obj)
            args = obj.get("args") or obj.get("arguments") or {}
            if name == "subagent":
                note_role(args)
                role = _extract_subagent_role(args) or "?"
                push("tool", f"subagent start agent={role}", ts, tool="subagent", agent=role)
            else:
                push(
                    "tool",
                    f"{name} {_clip(json.dumps(args, ensure_ascii=False), 240)}",
                    ts,
                    tool=name,
                )
            continue
        if et == "tool_execution_end":
            name = _tool_name_from_obj(obj)
            res = obj.get("result")
            bits: list[str] = []
            _extract_text_blocks(res, bits, keys=("text",))
            body = bits[0] if bits else json.dumps(res, ensure_ascii=False)[:200]
            if name == "subagent":
                # try agent in result
                note_role(res if isinstance(res, dict) else {})
            push("tool_result", f"{name}: {_clip(str(body), 280)}", ts, tool=name)
            continue
        if et == "tool_execution_update":
            name = str(obj.get("toolName") or "")
            if name == "subagent":
                args = obj.get("args") or {}
                note_role(args)
                agent = _extract_subagent_role(args) or "?"
                # high-signal status lines only
                status = ""
                if isinstance(args, dict):
                    status = str(args.get("status") or args.get("action") or "")
                push(
                    "tool",
                    f"subagent update agent={agent} {status}".strip(),
                    ts,
                    tool="subagent",
                    agent=agent,
                )
            continue
        if et in {"turn_end", "message_end"}:
            msg = obj.get("message") or {}
            if not isinstance(msg, dict):
                continue
            role = msg.get("role") or ""
            content = msg.get("content")
            thinks: list[str] = []
            texts: list[str] = []
            _extract_text_blocks(content, thinks, keys=("thinking", "reasoning"))
            _extract_text_blocks(content, texts, keys=("text",))
            # also toolCall blocks inside content
            if isinstance(content, list):
                for block in content:
                    if not isinstance(block, dict):
                        continue
                    bt = str(block.get("type") or "")
                    if bt in {"toolCall", "tool_use", "toolcall"}:
                        tn = block.get("name") or block.get("toolName") or "?"
                        args = block.get("arguments") or block.get("input") or {}
                        if tn == "subagent":
                            note_role(args)
                            ar = _extract_subagent_role(args) or "?"
                            push("tool", f"subagent agent={ar}", ts, tool="subagent", agent=ar)
                        else:
                            push(
                                "tool",
                                f"{tn} {_clip(json.dumps(args, ensure_ascii=False), 200)}",
                                ts,
                                tool=str(tn),
                            )
            for th in thinks:
                if th.strip():
                    push("thinking", th, ts)
            if role == "assistant" and texts:
                push("assistant", texts[-1], ts)
            continue
        if et == "message_update":
            ame = obj.get("assistantMessageEvent") or {}
            if not isinstance(ame, dict):
                continue
            at = str(ame.get("type") or "")
            if at in {"thinking_start", "thinking_delta"}:
                partial = ame.get("partial") or ame.get("delta") or {}
                thinks = []
                _extract_text_blocks(partial, thinks, keys=("thinking", "reasoning"))
                # also direct fields
                for k in ("thinking", "text", "content"):
                    v = ame.get(k)
                    if isinstance(v, str) and v.strip():
                        thinks.append(v)
                if thinks and thinks[0].strip():
                    if at == "thinking_delta":
                        # collapse spam: only if last wasn't thinking
                        if not events or events[-1].get("kind") != "thinking":
                            push("thinking", thinks[0], ts)
                    else:
                        if not any(e.get("kind") == "thinking" for e in events[-5:]):
                            push("thinking", thinks[0], ts)
            elif at in {"toolcall_start", "tool_call_start"}:
                partial = ame.get("partial") or {}
                blob = json.dumps(partial, ensure_ascii=False)
                # extract name if present
                name = "?"
                if isinstance(partial, dict):
                    content = partial.get("content")
                    if isinstance(content, list):
                        for block in content:
                            if isinstance(block, dict) and block.get("type") in {
                                "toolCall",
                                "tool_use",
                                "toolcall",
                            }:
                                name = str(block.get("name") or block.get("toolName") or name)
                                args = block.get("arguments") or block.get("input") or {}
                                if name == "subagent":
                                    note_role(args)
                if "subagent" in blob or name == "subagent":
                    role = roles_seen[-1] if roles_seen else "?"
                    push(
                        "tool",
                        f"toolcall_start subagent agent={role}",
                        ts,
                        tool="subagent",
                        agent=role if role != "?" else None,
                    )
                elif name != "?":
                    push("tool", f"toolcall_start {name}", ts, tool=name)
            elif at in {"text_start", "text_delta"}:
                # skip streaming text spam; final on turn_end
                pass
            continue
        if et in {"agent_start", "agent_end", "turn_start", "session", "agent_settled"}:
            push("meta", et, ts)
            continue

    if len(events) > max_events:
        events = events[-max_events:]
    return events, thinking_found, roles_seen


def build_dispatches(
    agents_dir: Path,
    *,
    root: Path,
    home: Path | None = None,
    slug: str = "",
) -> tuple[
    list[dict[str, Any]],
    list[dict[str, Any]],
    bool,
    list[str],
    bool,
    dict[str, dict[str, Any]],
    bool,
    bool,
]:
    """Returns dispatches, events, thinking_found, honesty_msgs, events_truncated,
    log_cursors, events_cap_hit, transcript_missing_any.
    """
    dispatches: list[dict[str, Any]] = []
    all_events: list[dict[str, Any]] = []
    thinking_any = False
    messages: list[str] = []
    events_truncated = False
    log_cursors: dict[str, dict[str, Any]] = {}
    transcript_missing_any = False
    leads = _latest_lead_logs(agents_dir)

    for stage, log_path in sorted(leads.items(), key=lambda kv: kv[0]):
        role = _STAGE_ROLE.get(stage, f"or-{stage}")
        harness_path, harness = _load_harness(agents_dir, stage)
        text, fsize, trunc = read_log_text(log_path)
        if trunc:
            events_truncated = True
        rel = _rel_or_str(log_path, root) or log_path.name
        try:
            mtime = float(log_path.stat().st_mtime)
        except OSError:
            mtime = 0.0
        log_cursors[rel] = {
            "size": int(fsize),
            "mtime": mtime,
            "truncated_read": trunc,
            "stage": stage,
        }
        hit, evidence = detect_subagent_calls(text)
        if harness and harness.get("subagent_calls_detected") is True:
            hit = True
            hev = harness.get("call_evidence") or []
            if isinstance(hev, list) and hev and not evidence:
                evidence = [str(x)[:220] for x in hev[:MAX_EVIDENCE]]
        if harness and harness.get("lead", {}).get("subagent_calls_detected") is True:
            hit = True

        claimed_ma = False
        if harness:
            if harness.get("gate_subagent_ok") is True:
                claimed_ma = True
            tools = str(harness.get("tools") or "")
            if "subagent" in tools:
                claimed_ma = True
            if stage in {"research", "model", "cite", "review"}:
                claimed_ma = True

        cosplay = bool(claimed_ma and not hit and harness and not harness.get("skipped"))
        if harness and (harness.get("skipped") or (harness.get("error") or "") == "dry_run"):
            cosplay = False

        if cosplay:
            messages.append(f"cosplay_or_no_toolcall: stage={stage} log={log_path.name}")

        evs, th, roles_seen = parse_lead_events(text, dispatch_id=stage)
        if th:
            thinking_any = True

        children: list[dict[str, Any]] = []

        # event kind counts for UI
        kind_counts: dict[str, int] = {}
        for e in evs:
            k = str(e.get("kind") or "")
            kind_counts[k] = kind_counts.get(k, 0) + 1

        disp = {
            "id": stage,
            "stage": stage,
            "role": role,
            "log_path": rel,
            "harness_path": _rel_or_str(harness_path, root) if harness_path else None,
            "subagent_detected": bool(hit),
            "evidence": list(evidence)[:MAX_EVIDENCE],
            "cosplay": cosplay,
            "skipped": bool(harness.get("skipped")) if harness else False,
            "gate_subagent_ok": harness.get("gate_subagent_ok") if harness else None,
            "log_size": int(fsize),
            "log_truncated_read": trunc,
            "roles_seen": roles_seen,
            "children": children,
            "event_kinds": kind_counts,
            "lead_event_count": len(evs),
        }
        dispatches.append(disp)
        all_events.extend(evs)

    events_cap_hit = False
    if len(all_events) > MAX_EVENTS:
        all_events = all_events[-MAX_EVENTS:]
        events_cap_hit = True
        events_truncated = True
    return (
        dispatches,
        all_events,
        thinking_any,
        messages,
        events_truncated,
        log_cursors,
        events_cap_hit,
        transcript_missing_any,
    )


def _resolve_artifact(workdir: Path, slug: str, suffixes: tuple[str, ...]) -> str | None:
    for suf in suffixes:
        p = workdir / "outputs" / f"{slug}{suf}"
        if p.is_file():
            return _rel_or_str(p, workdir)
    return None


def collect_artifacts(
    workdir: Path,
    slug: str,
    thread_id: str,
    stage_paths: dict[str, Any] | None,
) -> dict[str, Any]:
    art: dict[str, Any] = {
        "solution": _resolve_artifact(workdir, slug, ("-solution.json",)),
        "validate": _resolve_artifact(workdir, slug, ("-validate.json",)),
        "schema": _resolve_artifact(workdir, slug, ("-schema.json",)),
        "intake": _resolve_artifact(workdir, slug, ("-intake.json",)),
        "paper": None,
        "provenance": None,
        "plan": None,
        "runs_dir": _rel_or_str(workdir / "runs" / thread_id, workdir),
        "agents_dir": _rel_or_str(workdir / "outputs" / ".agents" / slug, workdir),
    }
    prov = workdir / "outputs" / f"{slug}.provenance.md"
    if prov.is_file():
        art["provenance"] = _rel_or_str(prov, workdir)
    plan = workdir / "outputs" / ".plans" / f"{slug}.md"
    if plan.is_file():
        art["plan"] = _rel_or_str(plan, workdir)
    paper = workdir / "papers" / f"{slug}.md"
    if paper.is_file():
        art["paper"] = _rel_or_str(paper, workdir)

    # merge stage path pointers (prefer existing files)
    if stage_paths:
        mapping = {
            "solution_path": "solution",
            "validate_path": "validate",
            "schema_path": "schema",
            "plan_path": "plan",
            "intake_path": "intake",
            "provenance_path": "provenance",
        }
        for src, dst in mapping.items():
            raw = stage_paths.get(src)
            if not raw or art.get(dst):
                continue
            p = Path(str(raw))
            if p.is_file():
                art[dst] = _rel_or_str(p, workdir)
    return art
