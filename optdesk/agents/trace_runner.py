"""Isolated agent invocation, wall-clock cancellation, brief builder, and anti-cosplay guards."""
from __future__ import annotations

import json
import os
import re
import shutil
from pathlib import Path
from typing import Any, Mapping

from langchain_core.messages import AIMessage, HumanMessage

from optdesk.agents.callbacks import persist_agent_stage_log

#: Tier-A "easy-exact" problem classes (LP / convex QP / 最短路 / 最大流 / DP).
TIER_A_CLASSES = frozenset(
    {
        "shortest_path",
        "network_flow",
        "lot_sizing",
        "portfolio_opt",
        "stochastic_lp",
        "game_theory",
    }
)


def decide_tier(state: Mapping[str, Any]) -> str:
    """Deterministic tier decision: explicit override > subproblems > class map."""
    explicit = str(state.get("complexity_tier") or "").strip().upper()
    if explicit in ("A", "B", "C"):
        return explicit
    subs = [str(s).strip() for s in (state.get("subproblems") or []) if str(s).strip()]
    if subs:
        return "C"
    cls = str(state.get("problem_class") or "").strip().lower()
    if not cls:
        try:
            from optdesk.domain_registry import normalize_problem_class

            cls = normalize_problem_class(cls) or ""
        except Exception:
            pass
    return "A" if cls in TIER_A_CLASSES else "B"

_MAX_BRIEF_LEDGER_BYTES = 4000
_FORBIDDEN_SCHEMA_KEYS = frozenset(
    {
        "objective",
        "tour",
        "routes",
        "path",
        "optimal",
        "optimal_value",
        "placements",
        "answers",
        "values",
        "schedule",
    }
)
_MAXIMIZATION_CLASSES = frozenset(
    {
        "max_flow",
        "max_clique",
        "knapsack",
        "portfolio_opt",
        "interval_coverage",
    }
)

_RECURSION_LIMIT_SENTINEL = "sorry, need more steps to process this request"


def _is_recursion_exhausted_text(text: str | None) -> bool:
    """Return True when text is LangGraph's recursion-exhaustion fallback string."""
    low = str(text or "").strip().lower()
    if not low:
        return False
    return _RECURSION_LIMIT_SENTINEL in low


def _summarize_salvaged_solution(sol_path: Path, round_idx: int | None = None) -> str:
    """Build a factual concise summary from a solution artifact on disk."""
    prefix = f"R{round_idx} " if round_idx else ""
    if not sol_path.is_file():
        return f"{prefix}completed without summary note"
    try:
        doc = json.loads(sol_path.read_text(encoding="utf-8"))
        if isinstance(doc, Mapping):
            solver = str(doc.get("solver") or "custom_solver").strip()
            status = str(doc.get("status") or "-").strip()
            obj = doc.get("objective")
            return f"{prefix}{solver}: status={status}, objective={obj}"
    except Exception:
        pass
    return f"{prefix}solution artifact written to {sol_path.name}"


def _sanitize_hypothesis(raw_text: str | None, sol_path: Path, round_idx: int | None = None) -> str:
    """Replace empty/recursion-sentinel hypotheses with factual artifact metadata."""
    cleaned = str(raw_text or "").strip()
    if not cleaned or _is_recursion_exhausted_text(cleaned):
        return _summarize_salvaged_solution(sol_path, round_idx=round_idx)
    return cleaned[:160]



def _resolve_root(state: Mapping[str, Any]) -> Path:
    raw = str(state.get("workdir") or "").strip()
    if raw:
        try:
            return Path(raw).expanduser().resolve()
        except OSError:
            return Path(raw).expanduser()
    env = os.environ.get("OPTDESK_WORKDIR") or ""
    return Path(env).expanduser().resolve() if env else Path.cwd()


def _slug(state: Mapping[str, Any], root: Path) -> str:
    return str(state.get("slug") or "").strip() or root.name




def _brief(state: Mapping[str, Any], workdir: Path, slug: str, extra_lines: list[str]) -> str:
    """Compact pointer-only task brief — no upstream agent transcripts."""
    pc = state.get("problem_class") or ""
    lines = [
        "[OptDesk 任务简报 (Task Brief)]",
        f"workdir={workdir} slug={slug}",
        f"problem_id={state.get('problem_id') or '-'}",
        f"problem_class={pc or '-'}",
        f"domain={state.get('domain_cartridge') or '-'}",
        f"complexity_tier={state.get('complexity_tier') or decide_tier(state)}",
        "上游工件 (仅文件指针，全文请自行调用 read_problem_file):",
        f"- profile_path: {state.get('profile_path') or '-'}",
        f"- knowledge_pack_path: {state.get('knowledge_pack_path') or '-'}",
        f"- retrieval_path: {state.get('retrieval_path') or '-'}",
        f"- lessons_path: {state.get('lessons_path') or '-'}",
        f"- problem_file: {state.get('problem_file') or '-'}",
        f"- data_files: {state.get('data_files') or []}",
    ]
    if state.get("remediation_path"):
        lines.append(f"- remediation_path: {state.get('remediation_path')}")
    lines.append("允许读写目录: outputs/ notes/ papers/ runs/")
    # Inline a compact pre-digested profile + statement excerpt so specialists
    # don't waste 15 LLM calls listing the repo and reading large files piecemeal.
    prof_raw = str(state.get("profile_path") or "").strip()
    if prof_raw and Path(prof_raw).is_file():
        try:
            pdoc = json.loads(Path(prof_raw).read_text(encoding="utf-8"))
            if isinstance(pdoc, Mapping):
                p_items = []
                for inp in (pdoc.get("input_files") or [])[:6]:
                    if isinstance(inp, Mapping):
                        p_items.append(f"{inp.get('file')}(fmt={inp.get('format')},rows={inp.get('rows')},sheets={list((inp.get('sheets') or {}).keys())[:3]})")
                if p_items:
                    lines.append("数据探针摘要: " + " ; ".join(p_items)[:900])
        except Exception:
            pass
    stmt_candidates = [str(state.get("problem_file") or "").strip()] + [
        str(df) for df in (state.get("data_files") or []) if str(df).lower().endswith((".txt", ".md", ".pdf", ".docx"))
    ]
    if not any(c and c != "-" for c in stmt_candidates):
        inbox_slug = workdir / "inbox" / str(state.get("slug") or "")
        if inbox_slug.is_dir():
            stmt_candidates.extend(
                str(p) for p in sorted(inbox_slug.rglob("*")) if p.is_file() and p.suffix.lower() in {".pdf", ".docx", ".md", ".txt"}
            )
    for cand in stmt_candidates:
        if not cand or cand == "-":
            continue
        cp = Path(cand) if Path(cand).is_absolute() else (workdir / cand)
        if cp.is_file():
            try:
                if cp.suffix.lower() in {".pdf", ".docx"}:
                    from tools.intake_assets import read_statement_text

                    raw_stmt = read_statement_text(cp, max_chars=4500)
                else:
                    raw_stmt = cp.read_text(encoding="utf-8", errors="replace")
                excerpt = re.sub(r"\s+", " ", raw_stmt).strip()[:3600]
                if excerpt:
                    lines.append(f"题面核心摘录({cp.name}): {excerpt}")
                break
            except Exception:
                pass
    lines.extend(extra_lines)
    return "\n".join(lines)


def _extract_ai_text(msgs: list[Any]) -> str:
    for msg in reversed(list(msgs)):
        if isinstance(msg, AIMessage):
            text = msg.content
            if isinstance(text, list):
                text = json.dumps(text, ensure_ascii=False, default=str)
            return str(text)[:8000]
        if isinstance(msg, Mapping) and msg.get("content"):
            return str(msg.get("content"))[:8000]
    return ""


def _invoke_with_trace(
    agent: Any,
    brief: str,
    root: Path,
    slug: str,
    stage_name: str,
    *,
    wall_timeout_s: float | None = None,
    max_rec_limit: int | None = None,
) -> tuple[str, list[Any]]:
    """Invoke an elite worker in a fresh 1-message list and persist its stage JSONL log."""
    import concurrent.futures as _cf
    import contextvars as _cv
    import time as _time

    rec_limit = (
        int(max_rec_limit)
        if max_rec_limit and int(max_rec_limit) > 0
        else (48 if stage_name in ("analyst", "writer", "reviewer") else 56)
    )
    payload = {"messages": [HumanMessage(brief)]}
    try:
        import inspect

        sig = inspect.signature(agent.invoke)
        accepts_cfg = (
            "config" in sig.parameters
            or any(p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values())
        )
    except Exception:
        accepts_cfg = False

    agent_label = {
        "analyst": "or_analyst",
        "writer": "or_writer",
        "reviewer": "or_reviewer",
    }.get(stage_name, "or_modeler" if "modeler" in stage_name or "tier_c" in stage_name else f"or_{stage_name}")

    def _invoke_with_trace_abort_err(label: str, limit_s: float) -> TimeoutError:
        return TimeoutError(f"{label} exceeded {float(limit_s):.1f}s wall-clock ceiling")

    cancel_event = None
    partial_trace: list[dict[str, Any]] = []
    if wall_timeout_s is not None and float(wall_timeout_s) > 0:
        import threading as _th
        import time as _mono

        from langchain_core.callbacks import BaseCallbackHandler

        cancel_event = _th.Event()
        deadline_mono = _mono.monotonic() + float(wall_timeout_s)

        class _DeadlineCancelCallback(BaseCallbackHandler):
            raise_error: bool = True

            def _check(self, phase: str) -> None:
                if cancel_event.is_set() or _mono.monotonic() >= deadline_mono:
                    partial_trace.append({"stage": stage_name, "event": "wall_timeout_abort", "phase": phase})
                    try:
                        persist_agent_stage_log(root, slug, f"{stage_name}_timeout", partial_trace[-2:])
                    except Exception:
                        pass
                    raise _invoke_with_trace_abort_err(agent_label, float(wall_timeout_s))

            def on_llm_start(self, serialized: Any, prompts: Any, **kwargs: Any) -> Any:
                self._check("on_llm_start")

            def on_chat_model_start(self, serialized: Any, messages: Any, **kwargs: Any) -> Any:
                self._check("on_chat_model_start")

            def on_llm_new_token(self, token: str, **kwargs: Any) -> Any:
                self._check("on_llm_new_token")

            def on_tool_start(self, serialized: Any, input_str: str, **kwargs: Any) -> Any:
                name = (serialized or {}).get("name") if isinstance(serialized, Mapping) else str(serialized)
                partial_trace.append({"stage": stage_name, "event": "tool_start", "tool": name})
                self._check(f"on_tool_start:{name}")

            def on_tool_end(self, output: Any, **kwargs: Any) -> Any:
                partial_trace.append({"stage": stage_name, "event": "tool_end", "len": len(str(output or ""))})
                self._check("on_tool_end")

        deadline_cb: Any = _DeadlineCancelCallback()
    else:
        deadline_cb = None

    def _call_once() -> Any:
        if accepts_cfg:
            child_cfg: dict[str, Any] = {
                "recursion_limit": rec_limit,
                "run_name": agent_label,
                "metadata": {"agent": agent_label, "langgraph_node": stage_name},
            }
            if deadline_cb is not None:
                from langchain_core.runnables.config import merge_configs, var_child_runnable_config

                child_cfg["callbacks"] = [deadline_cb]
                child_cfg = merge_configs(var_child_runnable_config.get(), child_cfg)
            return agent.invoke(payload, config=child_cfg)
        return agent.invoke(payload)

    resp: Any = None
    for attempt in range(4):
        try:
            if wall_timeout_s is not None and float(wall_timeout_s) > 0:
                ex = _cf.ThreadPoolExecutor(max_workers=1)
                ctx = _cv.copy_context()
                fut = ex.submit(ctx.run, _call_once)
                try:
                    resp = fut.result(timeout=float(wall_timeout_s))
                except _cf.TimeoutError:
                    if cancel_event is not None:
                        cancel_event.set()
                    try:
                        persist_agent_stage_log(
                            root,
                            slug,
                            f"{stage_name}_timeout",
                            partial_trace or [{"stage": stage_name, "event": "wall_timeout", "limit_s": float(wall_timeout_s)}],
                        )
                    except Exception:
                        pass
                    raise
                finally:
                    ex.shutdown(wait=False, cancel_futures=True)
            else:
                resp = _call_once()
            break
        except _cf.TimeoutError as t_exc:
            raise _invoke_with_trace_abort_err(agent_label, float(wall_timeout_s)) from t_exc
        except TimeoutError:
            if cancel_event is not None and cancel_event.is_set():
                if partial_trace:
                    try:
                        persist_agent_stage_log(root, slug, f"{stage_name}_timeout", partial_trace)
                    except Exception:
                        pass
                raise
            if attempt < 1:
                _time.sleep(5.0 * (attempt + 1))
                continue
            raise
        except Exception as exc:
            msg = str(exc).lower()
            is_transient = (
                "429" in msg
                or "rate limit" in msg
                or "frequency limit" in msg
                or ("timed out" in msg and attempt < 1)
                or ("timeout" in msg and attempt < 1)
            )
            if is_transient and attempt < 3:
                _time.sleep(5.0 * (attempt + 1))
                continue
            raise
    msgs = list(resp.get("messages") or []) if isinstance(resp, Mapping) else [AIMessage(content=str(resp))]
    text = _extract_ai_text(msgs)
    try:
        persist_agent_stage_log(root, slug, stage_name, msgs or [{"stage": stage_name, "text": text}])
    except Exception:
        pass
    return text, msgs


def _invoke_agent(agent: Any, brief: str) -> str:
    """Invoke an elite worker in a brand-new isolated message list."""
    resp = agent.invoke({"messages": [HumanMessage(brief)]})
    msgs = resp.get("messages") if isinstance(resp, Mapping) else None
    if not msgs:
        return ""
    return _extract_ai_text(list(msgs))


def _has_tool_execution(msgs: list[Any]) -> bool:
    """Return True when the agent trace contains at least one real tool invocation."""
    for m in msgs:
        if getattr(m, "tool_calls", None):
            return True
        if getattr(m, "type", "") == "tool":
            return True
        if isinstance(m, Mapping):
            if m.get("tool_calls") or m.get("type") == "tool" or m.get("role") == "tool":
                return True
    return False


def _quarantine_file(path: Path) -> str | None:
    """Move an offending anti-cosplay artifact aside to ``<name>.cosplay-quarantine``."""
    if not path.is_file():
        return None
    q_path = path.with_name(path.name + ".cosplay-quarantine")
    try:
        path.replace(q_path)
        return str(q_path)
    except OSError:
        try:
            shutil.copy2(path, q_path)
            path.unlink()
            return str(q_path)
        except OSError:
            return None


def _check_and_quarantine_cosplay(
    msgs: list[Any],
    sol_path: Path,
    schema_path: Path,
    *,
    enforce: bool,
    fenced_executed: bool = False,
) -> tuple[bool, str, list[str]]:
    """Detect schema leaks or tool-free solution writes and quarantine fake artifacts."""
    if not enforce:
        return False, "", []

    reasons: list[str] = []
    quarantined: list[str] = []

    if schema_path.is_file():
        try:
            sdoc = json.loads(schema_path.read_text(encoding="utf-8"))
        except Exception:
            sdoc = {}
        if isinstance(sdoc, Mapping):
            bad_keys = sorted(k for k in sdoc if str(k).lower() in _FORBIDDEN_SCHEMA_KEYS)
            if bad_keys:
                q_p = _quarantine_file(schema_path)
                if q_p:
                    quarantined.append(q_p)
                reasons.append(f"schema.json contains forbidden solution keys: {', '.join(bad_keys)}")

    if not fenced_executed and not _has_tool_execution(msgs) and sol_path.is_file():
        q_p = _quarantine_file(sol_path)
        if q_p:
            quarantined.append(q_p)
        reasons.append("modeler finished without calling solver or script execution tools")

    return bool(reasons), "; ".join(reasons), quarantined


def _build_dynamic_role_agent(
    role_key: str,
    model: Any,
    state: Mapping[str, Any],
    base_cartridge_tools: Any = None,
    base_directive: str = "",
) -> Any:
    """Construct an elite role worker dynamically bound to the active DomainCartridge."""
    from optdesk.agents.cartridges import cartridge_tools as _get_cart_tools, resolve_cartridge
    from optdesk.agents.tools_or import GENERAL_OR_TOOLS
    from optdesk.agents.workers import (
        create_analyst_agent,
        create_modeler_agent,
        create_reviewer_agent,
        create_writer_agent,
    )

    pc_or_dom = str(state.get("domain_cartridge") or state.get("problem_class") or "").strip()
    cartridge = resolve_cartridge(pc_or_dom)
    ct_map = _get_cart_tools(cartridge.domain)
    domain_tools: list[Any] = [t for t in (ct_map.get("profile_tool"), ct_map.get("inspect_tool")) if t is not None]
    if base_cartridge_tools:
        extra_ct = base_cartridge_tools if isinstance(base_cartridge_tools, (list, tuple, set)) else [base_cartridge_tools]
        domain_tools.extend(extra_ct)

    checklist = " | ".join(cartridge.modeling_checklist)
    directive_parts = [p for p in (
        base_directive.strip(),
        f"DomainCartridge={cartridge.domain}; solver_modes={','.join(cartridge.solver_modes)}" + (f"; checklist={checklist}" if checklist else ""),
    ) if p]
    directive = "\n".join(directive_parts)

    if role_key == "analyst":
        return create_analyst_agent(model=model, cartridge_tools=domain_tools or None, domain_directive=directive)
    if role_key == "modeler":
        return create_modeler_agent(
            model=model,
            cartridge_tools=domain_tools or None,
            domain_directive=directive,
            extra_tools=list(GENERAL_OR_TOOLS),
        )
    if role_key == "writer":
        return create_writer_agent(
            model=model,
            cartridge_tools=domain_tools or None,
            domain_directive=directive,
        )
    if role_key == "reviewer":
        return create_reviewer_agent(
            model=model,
            cartridge_tools=domain_tools or None,
            domain_directive=directive,
        )
    raise ValueError(f"Unknown role key: {role_key}")


def _default_agents(model: Any, cartridge_tools: Any, domain_directive: str) -> dict[str, Any]:
    from optdesk.agents.workers import (
        ANALYST_NAME,
        MODELER_NAME,
        REVIEWER_NAME,
        WRITER_NAME,
    )

    empty_state: dict[str, Any] = {}
    return {
        ANALYST_NAME: _build_dynamic_role_agent("analyst", model, empty_state, cartridge_tools, domain_directive),
        MODELER_NAME: _build_dynamic_role_agent("modeler", model, empty_state, cartridge_tools, domain_directive),
        WRITER_NAME: _build_dynamic_role_agent("writer", model, empty_state, cartridge_tools, domain_directive),
        REVIEWER_NAME: _build_dynamic_role_agent("reviewer", model, empty_state, cartridge_tools, domain_directive),
    }

