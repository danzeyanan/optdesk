#!/usr/bin/env python3
"""Tier-A / Tier-B / Tier-C adaptive routing state machine (Plan 1.5).

Replaces the polling LLM supervisor (``transfer_to_*`` round-trips) with a
**pure-Python conditional edge function** driving the 4 elite worker factories
(``optdesk.agents.workers``) and the deterministic gates
(``optdesk.agents.deterministic_nodes``):

  * **Tier-A** (easy-exact classes: LP / convex QP / shortest path / max flow
    / Wagner-Whitin DP):
      preflight → analyst → modeler(exact) → deterministic_validator →
      table_renderer → writer → deterministic_doc_gate → END
      (optional reviewer attachment for the gold-standard closure);
  * **Tier-B** (hard combinatorial classes: VRPTW / JSSP / RCPSP / CFLP /
    rostering / bin packing / tube / polyomino / microgrid):
      preflight → analyst → modeler(bound + search) → deterministic_validator
      ⇄ (failure bounces back to modeler, capped by ``max_retries``) →
      table_renderer → writer → reviewer ⇄ (FATAL bounces back to writer);
  * **Tier-C** (multi-question progressive contests, e.g.
    ``subproblems = ["q1","q2","q3","q4"]``): after the analyst a
    ``tier_c_focus`` node launches isolated modeler sub-instances per question
    in a strict dependency order, passing cross-question state artifacts
    (residual ledgers, initial SOC) through ``notes/<slug>-ledger.json``; a
    per-question deterministic validator gates each question; once every
    question passes, the merged envelope is rendered, written and reviewed.

Acceptance contracts enforced by ``tools/test_adaptive_graph.py``:

  * Tier-A / Tier-B / Tier-C flow through exactly the documented node
    sequences (fake agents + REAL deterministic validators, fully offline);
  * modeler bounce-back and reviewer FATAL bounce-back are strictly bounded by
    ``max_retries`` — the graph always terminates (no polling loop, no hang);
  * every LLM stage invokes its agent in a fresh isolated message list whose
    brief carries **only file pointers + compact ledgers** — Feynman file
    handoffs, never cross-agent chat pollution.
"""
from __future__ import annotations

import json
import os
import re
import shutil
from pathlib import Path
from typing import Any, Literal, Mapping

from langchain_core.messages import AIMessage, HumanMessage
from langgraph.graph import END, START, StateGraph

from optdesk.agents.callbacks import persist_agent_stage_log
from optdesk.agents.deterministic_nodes import (
    run_deterministic_validator,
    run_preflight_probe,
    validate_artifact,
)

__all__ = [
    "ADAPTIVE_NODES",
    "ISOLATED_PIPELINE_NODES",
    "AdaptivePipelineState",
    "AdaptiveORState",
    "MultiAgentPipelineState",
    "TIER_A_CLASSES",
    "build_adaptive_graph",
    "build_compiled_adaptive_graph",
    "build_isolated_pipeline_graph",
    "build_compiled_isolated_pipeline",
    "adaptive_stage_map",
    "decide_tier",
    "render_truth_tables",
    "run_deterministic_doc_gate",
    "parse_review_reply",
]

try:  # TypedDict base from Plan 1.2
    from optdesk.agents.core_state import CorePipelineState
except Exception:  # pragma: no cover
    from typing import TypedDict

    class CorePipelineState(TypedDict, total=False):  # type: ignore[misc]
        slug: str


class AdaptivePipelineState(CorePipelineState, total=False):  # type: ignore[misc]
    """Pointer-only state of the adaptive tier machine (superset of core)."""

    # deterministic-gate bookkeeping (Plan 1.4 outputs)
    preflight_ok: bool
    preflight_summary: str
    recomputed_objective: float | None
    validator_errors: list[str]
    # LLM stage summaries stay compact (detail lives in notes/ artifacts)
    tier: str
    analyst_summary: str
    modeler_summary: str
    reviewer_summary: str
    # artifacts
    tables_path: str
    ledger_path: str
    knowledge_pack_path: str
    retrieval_path: str
    lessons_path: str
    remediation_path: str
    analyst_brief_path: str
    tournament_path: str
    failure_report_path: str
    track_a_solution_path: str
    track_b_solution_path: str
    winning_track: str
    objective_sense: str
    # deterministic doc gate
    doc_gate_ok: bool
    doc_gate_errors: list[str]
    require_knowledge_citations: bool
    # reviewer verdict
    review_verdict: str
    subproblem_done: list[str]
    tier_c_results: dict[str, Any]
    # control & lifecycle fields shared across Deep Mode / isolated pipeline
    root: str
    solve_mode: str
    raw_problem_text: str
    summary: str
    skip_paper: bool
    run_mode: str
    enable_horse_race: bool
    enforce_anti_cosplay: bool
    cosplay_quarantined: list[str]
    lifecycle_status: str
    stage: str
    model_attempts: int
    writer_attempts: int
    model_repair_count: int
    max_model_repairs: int
    revision_count: int
    max_revisions: int
    deep_mode: bool
    deep_evolution: bool
    evo_round: int
    evo_target_rounds: int
    evo_max_rounds: int
    evo_promoted: bool
    incumbent_objective: float | None
    incumbent_available: bool
    evolution_ledger_path: str
    refinement_rounds: int
    max_refinement_rounds: int
    best_objective: float
    mutation_history: list[str]


AdaptiveORState = AdaptivePipelineState
MultiAgentPipelineState = AdaptivePipelineState


ADAPTIVE_NODES = (
    "preflight",
    "analyst",
    "modeler",
    "validator",
    "table_render",
    "writer",
    "doc_gate",
    "reviewer",
    "tier_c_focus",
    "fail_closed",
)
ISOLATED_PIPELINE_NODES: tuple[str, ...] = ADAPTIVE_NODES


from optdesk.agents.doc_gates import (
    REQUIRED_PAPER_KEYWORD_GROUPS,
    _EXPLICIT_SENSE_RE,
    _FAKE_CITE_RE,
    _FATAL_LINE_RE,
    _KNOWN_MINIMIZATION_CLASSES,
    _NO_FATAL_RE,
    _OBJ_MAX_CUE_RE,
    _OBJ_MIN_CUE_RE,
    _format_num,
    _infer_objective_sense,
    _normalize_sense_token,
    parse_review_reply,
    render_truth_tables,
    run_deterministic_doc_gate,
)
from optdesk.agents.modeler_runner import (
    execute_modeler_node,
    execute_tier_c_focus_node,
    execute_validator_node,
)
from optdesk.agents.trace_runner import (
    _FORBIDDEN_SCHEMA_KEYS,
    _MAX_BRIEF_LEDGER_BYTES,
    _MAXIMIZATION_CLASSES,
    _RECURSION_LIMIT_SENTINEL,
    TIER_A_CLASSES,
    _brief,
    _build_dynamic_role_agent,
    _check_and_quarantine_cosplay,
    _default_agents,
    _extract_ai_text,
    _has_tool_execution,
    _invoke_agent,
    _invoke_with_trace,
    _is_recursion_exhausted_text,
    _quarantine_file,
    _resolve_root,
    _sanitize_hypothesis,
    _slug,
    _summarize_salvaged_solution,
    decide_tier,
)


# --------------------------------------------------------------------------- #
# Agent runner (isolated fresh message list per invoke)
# --------------------------------------------------------------------------- #


def build_adaptive_graph(
    model: Any = None,
    agents: Mapping[str, Any] | None = None,
    cartridge_tools: Any = None,
    domain_directive: str = "",
    max_retries: int = 3,
    tier_a_with_reviewer: bool = False,
    checkpointer: Any = None,
    race_tracks: int | None = None,
    compile_graph: bool = True,
) -> Any:
    """Compile the Tier-A/B/C adaptive state machine.

    Args:
        model: shared chat model for default agent construction.
        agents: optional per-name agent overrides
            (``{"or_analyst": ..., "or_modeler": ..., "or_writer": ...,
            "or_reviewer": ...}``) — test seams inject offline fake agents.
        cartridge_tools / domain_directive: DomainCartridge injection passed
            to the analyst / modeler factories.
        max_retries: strict bounce-back ceiling for modeler & writer loops.
        tier_a_with_reviewer: attach the reviewer after the Tier-A doc gate.
        checkpointer: optional LangGraph checkpointer.
        race_tracks: optional override for dual-track modeler horse-racing (2=dual, 1=single, None=auto).

    Returns:
        Compiled ``StateGraph`` over ``AdaptivePipelineState``.
    """
    using_default_agents = agents is None
    if using_default_agents:
        from optdesk.control_plane import get_chat_model

        model = model if model is not None else get_chat_model()
        resolved_agents = _default_agents(model, cartridge_tools, domain_directive)
    else:
        resolved_agents = dict(agents or {})

    agent_map = {
        "analyst": resolved_agents.get("or_analyst"),
        "modeler": resolved_agents.get("or_modeler"),
        "writer": resolved_agents.get("or_writer"),
        "reviewer": resolved_agents.get("or_reviewer"),
    }
    for name, a in agent_map.items():
        if a is None:
            raise ValueError(f"agents['{name}'] (or_*) is required for the adaptive machine")

    dynamic_agent_cache: dict[tuple[str, str], Any] = {}

    def _get_role_agent(role_key: str, state: Mapping[str, Any], override_name: str = "") -> Any:
        if override_name and override_name in resolved_agents:
            return resolved_agents[override_name]
        if not using_default_agents:
            return agent_map[role_key]
        dom_key = str(state.get("domain_cartridge") or state.get("problem_class") or "").strip().lower()
        cache_key = (role_key, dom_key)
        if dom_key and dom_key != "general_or":
            if cache_key not in dynamic_agent_cache:
                dynamic_agent_cache[cache_key] = _build_dynamic_role_agent(
                    role_key,
                    model,
                    state,
                    base_cartridge_tools=cartridge_tools,
                    base_directive=domain_directive,
                )
            return dynamic_agent_cache[cache_key]
        return agent_map[role_key]

    common = {"max_retries": int(max_retries)}

    # --------------------------------------------------------------- nodes

    def node_preflight(state: AdaptivePipelineState) -> dict:
        updates = run_preflight_probe(state)
        root = _resolve_root({**dict(state), **updates})
        slug = _slug({**dict(state), **updates}, root)
        pc = str(updates.get("problem_class") or state.get("problem_class") or "").strip()
        pid = str(state.get("problem_id") or slug).strip()
        if not updates.get("lessons_path"):
            try:
                from optdesk import process_memory as _pm

                _, md_path, _ = _pm.write_retrieve_artifacts(
                    root,
                    slug,
                    query=f"{pc} {pid}".strip() or slug,
                    problem_class=pc or None,
                )
                updates["lessons_path"] = str(md_path)
            except Exception:
                pass
        updates.setdefault("research_path", str(root / "notes" / f"{slug}-analyst.md"))
        return updates

    def node_analyst(state: AdaptivePipelineState) -> dict:
        root = _resolve_root(state)
        slug = _slug(state, root)
        brief = _brief(state, root, slug, [
            "职责: 题面精读 + 数据画像核对 + 领域规约确认 + 数学分类与 Tier 分档 (严禁求解/猜解)。",
            "效率纪律: 简报已附数据探针摘要与题面摘录，严禁调用 `list_files('.')` 或 `read_file` 重读 `profile.json`！仅在缺失参数时调用 `profile_<domain>_data(problem_id=slug)` 或 `read_problem_file(..., max_chars=2500)`（合计 ≤1 次工具调用），随后直接输出精简结构化 JSON 工程规格。",
            "优化方向要求: 必须在 JSON 中显式输出 `\"objective_sense\": \"max\"` 或 `\"min\"`（最大化目标填 `\"max\"`，最小化目标填 `\"min\"`）。",
            "分问拆解约束: 仅当题目确属必须跨批继承动态物理状态的序贯规划 (排除 microgrid_dispatch / tube_cut / 可在同一套 Python 脚本内共核求解的多问赛题如几何轨迹/规划), 才在末尾另起一行输出 SUBPROBLEMS=[\"q1\",\"q2\",...]；常规多问建模题请勿输出 SUBPROBLEMS, 交由后续 modeler 统一编写一体化求解器闭环完成。",
            "输出: 结构化分析结论, 交 modeler 承接。",
        ])
        try:
            text, _msgs = _invoke_with_trace(
                _get_role_agent("analyst", state),
                brief,
                root,
                slug,
                "analyst",
                wall_timeout_s=360.0,
            )
        except TimeoutError as exc:
            text = f"# analyst interrupted ({exc})\n"
        (root / "notes").mkdir(parents=True, exist_ok=True)
        analyst_p = root / "notes" / f"{slug}-analyst.md"
        analyst_p.write_text(text, encoding="utf-8")

        subs = list(state.get("subproblems") or [])
        if not subs and text:
            m_sub = re.search(r"SUBPROBLEMS\s*=\s*(\[[^\]]+\])", text)
            if m_sub:
                try:
                    parsed_subs = json.loads(m_sub.group(1))
                    if isinstance(parsed_subs, list) and len(parsed_subs) > 1:
                        subs = [str(x).strip() for x in parsed_subs if str(x).strip()]
                except Exception:
                    pass

        merged_state = {**state, **common, "subproblems": subs, "analyst_brief_path": str(analyst_p)}
        inferred_sense = _infer_objective_sense(merged_state, root, slug, [])
        out: dict[str, Any] = {
            "analyst_summary": text[:2000],
            "analyst_brief_path": str(analyst_p),
            "research_path": str(analyst_p),
            "objective_sense": inferred_sense,
            "tier": decide_tier(merged_state),
        }
        if subs:
            out["subproblems"] = subs
        return out


    def node_modeler(state: AdaptivePipelineState) -> dict:
        return execute_modeler_node(
            state,
            get_role_agent=_get_role_agent,
            common=common,
            race_tracks=race_tracks,
            resolved_agents=resolved_agents,
            using_default_agents=using_default_agents,
        )

    def node_validator(state: AdaptivePipelineState) -> dict:
        return execute_validator_node(state, common=common)

    def node_table_render(state: AdaptivePipelineState) -> dict:
        root = _resolve_root(state)
        slug = _slug(state, root)
        effective_state: dict[str, Any] = dict(state)
        evo_enabled = bool(effective_state.get("deep_evolution")) or int(effective_state.get("evo_target_rounds") or 1) > 1
        if evo_enabled:
            from optdesk.agents.evolution_ledger import best_solution_path

            best_sol = best_solution_path(root, slug)
            canonical_sol = root / "outputs" / f"{slug}-solution.json"
            if best_sol.is_file():
                try:
                    shutil.copy2(best_sol, canonical_sol)
                    effective_state["solution_path"] = str(canonical_sol)
                    v_updates = run_deterministic_validator(effective_state)
                    effective_state.update({
                        k: v for k, v in v_updates.items()
                        if k not in ("domain_audit", "validator_took_sec")
                    })
                except Exception:
                    pass
        try:
            rendered = render_truth_tables(effective_state)
            if effective_state.get("skip_paper"):
                rendered["lifecycle_status"] = "INDEPENDENTLY_VALIDATED"
            for sync_k in ("solution_path", "validate_path", "validation_ok", "objective_value", "recomputed_objective", "proven_optimal", "optimality_gap"):
                if sync_k in effective_state and sync_k not in rendered:
                    rendered[sync_k] = effective_state[sync_k]
            return rendered
        except Exception as exc:  # noqa: BLE001
            return {"tables_path": "", "last_error": f"table renderer failed: {type(exc).__name__}: {exc}"}

    def node_writer(state: AdaptivePipelineState) -> dict:
        root = _resolve_root(state)
        slug = _slug(state, root)
        tables = state.get("tables_path") or str(root / "outputs" / f"{slug}-tables.md")
        paper = root / "papers" / f"{slug}.md"
        obj = state.get("objective_value")
        prov = state.get("proven_optimal")
        rev_notes: list[str] = []
        if state.get("doc_gate_errors"):
            rev_notes.append(f"上轮 doc_gate 缺陷: {'; '.join(str(x) for x in state['doc_gate_errors'])}")
        if state.get("fatal_defects"):
            rev_notes.append(f"上轮审稿打回 FATAL 缺陷: {'; '.join(str(x) for x in state['fatal_defects'])}")
        if rev_notes and paper.is_file():
            rev_notes.append(f"请用 read_file 阅读 {paper} 并用 edit_file 或 export_paper_markdown 逐项外科修复上述缺陷。")
        brief = _brief(state, root, slug, [
            "职责: 严格基于预渲染真值表撰写六章学术论文 (docs/or-paper-sop.md)。",
            "效率纪律: 务必精简工具步数！只需调用 `read_file` 阅读一次真值表（返修时可再读一次现有论文），随后立即调用 `export_paper_markdown` 一次性写出完整六章论文到 PAPER_PATH；严禁浏览仓库目录或大量翻读源码脚本。",
            f"真值表唯一数据来源: {tables}",
            f"双轨赛马结果: tournament_path={state.get('tournament_path') or '-'} winner={state.get('winning_track') or '-'}",
            "文献引用纪律: 仅可引用真值表第4节与 knowledge_pack_path 中的真实文献锚点，严禁编造任何未验证外部文献。",
            f"目标值(以校验器为准): objective={obj} proven_optimal={prov}"
            + (" (未证明最优，严禁使用全局最优措辞，必须如实声明)" if not prov else ""),
            f"必须调用 export_paper_markdown / edit_file 写入: PAPER_PATH={paper}",
            *rev_notes,
        ])
        pre_mtime = paper.stat().st_mtime if paper.is_file() else 0.0
        try:
            text, _msgs = _invoke_with_trace(
                _get_role_agent("writer", state),
                brief,
                root,
                slug,
                "writer",
                wall_timeout_s=600.0,
                max_rec_limit=48,
            )
        except TimeoutError as exc:
            text = paper.read_text(encoding="utf-8", errors="replace") if paper.is_file() else f"# (writer timeout: {exc})\n"

        # Guard against LangGraph recursion-limit exhaustion without leaving bogus placeholder on disk.
        fresh_paper = paper.is_file() and paper.stat().st_mtime > pre_mtime
        if paper.is_file():
            try:
                disk_text = paper.read_text(encoding="utf-8", errors="replace")
                if _is_recursion_exhausted_text(disk_text):
                    paper.unlink()
                    fresh_paper = False
            except OSError:
                pass
        if (not fresh_paper) and _is_recursion_exhausted_text(text):
            tables_excerpt = ""
            tables_p = Path(tables)
            if tables_p.is_file():
                try:
                    tables_excerpt = tables_p.read_text(encoding="utf-8", errors="replace")[:12000]
                except OSError:
                    tables_excerpt = ""
            retry_brief = _brief(state, root, slug, [
                "RETRY (上次因工具步数耗尽未落盘论文): 严禁调用 read_file / list_files / grep_search / run_shell！",
                f"请直接依据下方完整真值表，立刻调用一次 `export_paper_markdown` 将完整六章学术论文写入 PAPER_PATH={paper}！",
                f"目标值: objective={obj} proven_optimal={prov}",
                *rev_notes,
                "--- 预渲染真值表全文/摘要 ---",
                tables_excerpt or "(真值表为空，请如实写明)",
            ])
            try:
                text, _msgs = _invoke_with_trace(
                    _get_role_agent("writer", state),
                    retry_brief,
                    root,
                    slug,
                    "writer_retry",
                    wall_timeout_s=420.0,
                    max_rec_limit=24,
                )
            except TimeoutError as exc:
                text = f"# (writer retry timeout: {exc})\n"
            fresh_paper = paper.is_file() and paper.stat().st_mtime > pre_mtime

        if not paper.is_file():
            cleaned_w = (text or "").strip()
            if cleaned_w and not _is_recursion_exhausted_text(cleaned_w) and not cleaned_w.startswith("# (writer"):
                paper.parent.mkdir(parents=True, exist_ok=True)
                paper.write_text(text, encoding="utf-8")
        retry_w = int(state.get("paper_retry_count") or 0) + 1
        writer_err = "" if paper.is_file() else "writer exhausted steps or timed out before writing paper"
        return {
            "paper_path": str(paper),
            "paper_retry_count": retry_w,
            "writer_attempts": retry_w,
            "revision_count": retry_w,
            "last_error": writer_err,
        }

    def node_doc_gate(state: AdaptivePipelineState) -> dict:
        updates = run_deterministic_doc_gate(state)
        if updates.get("doc_gate_ok") and decide_tier(state) == "A" and not tier_a_with_reviewer:
            updates["lifecycle_status"] = "ACCEPTED"
        return updates

    def node_reviewer(state: AdaptivePipelineState) -> dict:
        root = _resolve_root(state)
        slug = _slug(state, root)
        paper = Path(state.get("paper_path") or (root / "papers" / f"{slug}.md"))
        tables = Path(state.get("tables_path") or (root / "outputs" / f"{slug}-tables.md"))
        review_path = root / "papers" / f"{slug}-review.md"

        # Hard pre-check: missing, empty, or recursion-sentinel paper is an automatic FATAL rejection.
        paper_body = ""
        if paper.is_file():
            try:
                paper_body = paper.read_text(encoding="utf-8", errors="replace")
            except OSError:
                paper_body = ""
        if not paper.is_file() or not paper_body.strip() or _is_recursion_exhausted_text(paper_body):
            err_rev = (
                "## Summary\n待审论文缺失、为空或仅包含步数耗尽占位符，无法通过学术评审。\n\n"
                "## Weaknesses\n- [W1] **FATAL:** 待审论文未完整生成（缺失或为空）。\n\n"
                "## Verdict\nREVISE\n\n"
                "## Revision Plan\n请重新运行 writer 生成完整六章论文并写入指定路径。\n"
            )
            review_path.parent.mkdir(parents=True, exist_ok=True)
            review_path.write_text(err_rev, encoding="utf-8")
            verdict, fatal = parse_review_reply(err_rev)
            return {
                "review_path": str(review_path),
                "review_verdict": verdict,
                "fatal_defects": fatal,
                "reviewer_summary": err_rev[:2000],
                "lifecycle_status": "PROPOSED",
                "last_error": "missing or invalid paper rejected before review",
            }

        brief = _brief(state, root, slug, [
            "职责: 扮演严苛同行审稿人，按十项核对表检查论文与解工件并出具分级评审意见。",
            f"效率纪律: 确定性验证已执行 (`validation_ok={state.get('validation_ok')}`)。严禁陷入漫长重算循环！仅调用 `read_file` 阅读 `{paper}` 与 `{tables}`（最多2~4次工具调用），随后立即调用 `export_paper_markdown` 写入 `REVIEW_PATH={review_path}`！",
            "包膜约定说明: 对包含多个独立子问题 (subproblems: Q1..Qk) 的建模案例，校验包膜中的标量 `objective` 常为校验器核对用的子问题分项汇总值；只要论文清晰分列各子问独立指标并如实界定汇总检验口径，不应以『校验包膜使用了汇总 scalar』单独判定 FATAL。",
            f"待审论文: {paper}",
            f"真值表路径: {tables}",
            f"确定性校验结论: validation_ok={state.get('validation_ok')} proven_optimal={state.get('proven_optimal')}",
            f"必须调用 export_paper_markdown 写入评审报告: REVIEW_PATH={review_path}",
            "输出 FATAL/MAJOR/MINOR 分级缺陷与 Verdict (PASS/REVISE)。",
        ])
        pre_rev_mtime = review_path.stat().st_mtime if review_path.is_file() else 0.0
        try:
            text, _msgs = _invoke_with_trace(
                _get_role_agent("reviewer", state),
                brief,
                root,
                slug,
                "reviewer",
                wall_timeout_s=360.0,
                max_rec_limit=52,
            )
        except TimeoutError as exc:
            text = f"Verdict: REVISE\n- [FATAL] reviewer timed out: {exc}\n"

        fresh_rev = review_path.is_file() and review_path.stat().st_mtime > pre_rev_mtime
        if review_path.is_file():
            try:
                disk_chk = review_path.read_text(encoding="utf-8", errors="replace")
                if _is_recursion_exhausted_text(disk_chk):
                    review_path.unlink()
                    fresh_rev = False
            except OSError:
                pass
        if (not fresh_rev) and _is_recursion_exhausted_text(text):
            tables_excerpt = ""
            if tables.is_file():
                try:
                    tables_excerpt = tables.read_text(encoding="utf-8", errors="replace")[:5000]
                except OSError:
                    tables_excerpt = ""
            paper_excerpt = (
                paper_body
                if len(paper_body) <= 16000
                else (paper_body[:10000] + "\n\n... [middle truncated for size] ...\n\n" + paper_body[-6000:])
            )
            retry_brief = _brief(state, root, slug, [
                "RETRY (上次因工具步数耗尽未写入评审报告): 严禁调用 read_file / list_files / grep_search / run_shell！",
                f"请直接基于下方论文与真值表摘要，立即调用一次 `export_paper_markdown` 写入评审报告到 REVIEW_PATH={review_path}！",
                f"确定性校验结论: validation_ok={state.get('validation_ok')} proven_optimal={state.get('proven_optimal')}",
                "--- 待审论文内容 ---",
                paper_excerpt,
                "--- 真值表摘要 ---",
                tables_excerpt or "-",
            ])
            try:
                text, _msgs = _invoke_with_trace(
                    _get_role_agent("reviewer", state),
                    retry_brief,
                    root,
                    slug,
                    "reviewer_retry",
                    wall_timeout_s=300.0,
                    max_rec_limit=24,
                )
            except TimeoutError as exc:
                text = f"Verdict: REVISE\n- [FATAL] reviewer retry timed out: {exc}\n"
            fresh_rev = review_path.is_file() and review_path.stat().st_mtime > pre_rev_mtime

        if not fresh_rev:
            cleaned_r = (text or "").strip()
            if not cleaned_r or _is_recursion_exhausted_text(cleaned_r):
                text = (
                    "## Summary\n审稿人未能完成评审报告（步数耗尽或输出为空）。\n\n"
                    "## Weaknesses\n- [W1] **FATAL:** reviewer failed to produce valid review report.\n\n"
                    "## Verdict\nREVISE\n"
                )
            review_path.parent.mkdir(parents=True, exist_ok=True)
            review_path.write_text(text, encoding="utf-8")
        review_body = text
        if fresh_rev and review_path.is_file():
            try:
                disk_rev = review_path.read_text(encoding="utf-8", errors="replace")
                if disk_rev.strip():
                    review_body = disk_rev
            except OSError:
                pass
        verdict, fatal = parse_review_reply(review_body)
        return {
            "review_path": str(review_path),
            "review_verdict": verdict,
            "fatal_defects": fatal,
            "reviewer_summary": review_body[:2000],
            "lifecycle_status": "ACCEPTED" if (verdict == "PASS" and not fatal) else "PROPOSED",
            "last_error": "",
        }


    def node_tier_c_focus(state: AdaptivePipelineState) -> dict:
        return execute_tier_c_focus_node(state, get_role_agent=_get_role_agent, common=common)

    def node_fail_closed(state: AdaptivePipelineState) -> dict:
        root = _resolve_root(state)
        slug = _slug(state, root)
        reasons = [str(state.get("last_error") or "pipeline failed")]
        if state.get("doc_gate_errors"):
            reasons.append("doc_gate: " + " | ".join(str(e) for e in state["doc_gate_errors"]))
        if state.get("validator_errors"):
            reasons.append("validator: " + " | ".join(str(e) for e in state["validator_errors"])[:400])
        reason = "; ".join(reasons)[:800]
        (root / "notes").mkdir(parents=True, exist_ok=True)
        failure_file = root / "notes" / f"{slug}-failure.md"
        failure_file.write_text(
            json.dumps(
                {
                    "reason": reason,
                    "last_error": reason,
                    "fatal_defects": state.get("fatal_defects") or [],
                    "validator_errors": state.get("validator_errors") or [],
                    "doc_gate_errors": state.get("doc_gate_errors") or [],
                    "cosplay_quarantined": state.get("cosplay_quarantined") or [],
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        return {
            "last_error": reason,
            "failure_report_path": str(failure_file),
            "lifecycle_status": "FAILED",
        }

    # --------------------------------------------------------------- edges
    g: StateGraph = StateGraph(AdaptivePipelineState)
    g.add_node("preflight", node_preflight)
    g.add_node("analyst", node_analyst)
    g.add_node("modeler", node_modeler)
    g.add_node("validator", node_validator)
    g.add_node("table_render", node_table_render)
    g.add_node("writer", node_writer)
    g.add_node("doc_gate", node_doc_gate)
    g.add_node("reviewer", node_reviewer)
    g.add_node("tier_c_focus", node_tier_c_focus)
    g.add_node("fail_closed", node_fail_closed)

    g.add_edge(START, "preflight")
    g.add_edge("preflight", "analyst")
    g.add_conditional_edges(
        "analyst",
        _after_analyst,
        {"tier_c_focus": "tier_c_focus", "modeler": "modeler"},
    )
    g.add_conditional_edges(
        "modeler",
        _after_modeler,
        {"validator": "validator", "modeler": "modeler", "fail_closed": "fail_closed"},
    )
    g.add_conditional_edges(
        "validator",
        _after_validator,
        {"table_render": "table_render", "modeler": "modeler", "fail_closed": "fail_closed"},
    )
    g.add_conditional_edges(
        "tier_c_focus",
        _after_focus,
        {"table_render": "table_render", "tier_c_focus": "tier_c_focus", "fail_closed": "fail_closed"},
    )
    g.add_conditional_edges(
        "table_render",
        _after_table_render,
        {"writer": "writer", "fail_closed": "fail_closed", "END_H": END},
    )
    g.add_conditional_edges(
        "writer",
        _after_writer,
        {"doc_gate": "doc_gate", "reviewer": "reviewer"},
    )
    g.add_conditional_edges(
        "doc_gate",
        lambda s: _after_doc_gate(s, bool(tier_a_with_reviewer)),
        {"writer": "writer", "reviewer": "reviewer", "fail_closed": "fail_closed", "END_H": END},
    )
    g.add_conditional_edges(
        "reviewer",
        _after_reviewer,
        {"writer": "writer", "fail_closed": "fail_closed", "END_H": END},
    )
    g.add_edge("fail_closed", END)

    if not compile_graph:
        return g
    if checkpointer is not None:
        return g.compile(checkpointer=checkpointer)
    return g.compile()


# --------------------------------------------------------------------------- #
# pure-Python routers (replace LLM supervisor polling)
# --------------------------------------------------------------------------- #
def _cap(state: Mapping[str, Any], counter_key: str = "model_retry_count") -> int:
    try:
        return int(state.get(counter_key) or 0)
    except (TypeError, ValueError):
        return 0


def _after_analyst(state: Mapping[str, Any]) -> Literal["tier_c_focus", "modeler"]:
    return "tier_c_focus" if decide_tier(state) == "C" else "modeler"


def _after_modeler(state: Mapping[str, Any]) -> Literal["validator", "modeler", "fail_closed"]:
    if state.get("solution_path"):
        return "validator"
    evo_enabled = bool(state.get("deep_evolution")) or int(state.get("evo_target_rounds") or 1) > 1
    if evo_enabled:
        # Always pass through node_validator in evolution mode so failed rounds are
        # recorded in the experiment ledger and incumbent restoration stays centralized.
        return "validator"
    if _cap(state) < int(state.get("max_retries") or 3):
        return "modeler"
    return "fail_closed"


def _after_validator(state: Mapping[str, Any]) -> Literal["table_render", "modeler", "fail_closed"]:
    evo_enabled = bool(state.get("deep_evolution")) or int(state.get("evo_target_rounds") or 1) > 1
    if not evo_enabled:
        if state.get("validation_ok"):
            return "table_render"
        if _cap(state) < int(state.get("max_retries") or 3):
            return "modeler"
        return "fail_closed"

    cur_r = max(1, int(state.get("evo_round") or 1))
    t_r = max(1, min(10, int(state.get("evo_target_rounds") or 5)))
    m_r = max(t_r, min(10, int(state.get("evo_max_rounds") or 10)))

    # Early exit ONLY when exact optimality with zero gap is genuinely proven
    # (never early-exit on a degenerate 0.0 maximization outcome).
    obj_val = state.get("recomputed_objective")
    if obj_val is None:
        obj_val = state.get("objective_value")
    zero_max_degenerate = (
        str(state.get("objective_sense") or "").strip().lower() == "max"
        and isinstance(obj_val, (int, float))
        and not isinstance(obj_val, bool)
        and abs(float(obj_val)) <= 1e-9
    )
    if (
        not zero_max_degenerate
        and state.get("validation_ok")
        and (state.get("proven_optimal") is True or state.get("optimality_gap") == 0.0)
    ):
        return "table_render"

    if cur_r < t_r:
        return "modeler"
    if t_r <= cur_r < m_r and bool(state.get("evo_promoted")):
        return "modeler"

    if state.get("validation_ok") or state.get("incumbent_available"):
        return "table_render"
    return "fail_closed"


def _after_focus(state: Mapping[str, Any]) -> Literal["table_render", "tier_c_focus", "fail_closed"]:
    subs = [str(s).strip() for s in (state.get("subproblems") or []) if str(s).strip()]
    done = {str(q) for q in (state.get("subproblem_done") or [])}
    if subs and all(q in done for q in subs):
        return "table_render"
    if _cap(state) < int(state.get("max_retries") or 3):
        return "tier_c_focus"
    return "fail_closed"


def _after_table_render(state: Mapping[str, Any]) -> Literal["writer", "fail_closed", "END_H"]:
    if not state.get("tables_path"):
        return "fail_closed"
    if state.get("skip_paper"):
        return "END_H"
    return "writer"


def _after_writer(state: Mapping[str, Any]) -> Literal["doc_gate", "reviewer"]:
    return "doc_gate" if decide_tier(state) == "A" else "reviewer"


def _after_doc_gate(state: Mapping[str, Any], tier_a_with_reviewer: bool = False) -> Literal["writer", "reviewer", "fail_closed", "END_H"]:
    if not state.get("doc_gate_ok"):
        if _cap(state, "paper_retry_count") < int(state.get("max_retries") or 3):
            return "writer"
        return "fail_closed"
    if decide_tier(state) == "A" and bool(tier_a_with_reviewer):
        return "reviewer"
    return "END_H"


def _after_reviewer(state: Mapping[str, Any]) -> Literal["writer", "fail_closed", "END_H"]:
    fatal = list(state.get("fatal_defects") or [])
    if not fatal:
        return "END_H"
    if _cap(state, "paper_retry_count") < int(state.get("max_retries") or 3):
        return "writer"
    return "fail_closed"


def build_compiled_adaptive_graph(
    model: Any = None,
    agents: Mapping[str, Any] | None = None,
    cartridge_tools: Any = None,
    domain_directive: str = "",
    max_retries: int = 3,
    tier_a_with_reviewer: bool = False,
    checkpointer: Any = None,
    race_tracks: int | None = None,
) -> Any:
    """Compile + freeze defaults (product seam analogous to ADR-0003)."""
    return build_adaptive_graph(
        model=model,
        agents=agents,
        cartridge_tools=cartridge_tools,
        domain_directive=domain_directive,
        max_retries=max_retries,
        tier_a_with_reviewer=tier_a_with_reviewer,
        checkpointer=checkpointer,
        race_tracks=race_tracks,
    )


def build_isolated_pipeline_graph(
    model: Any = None,
    checkpointer: Any = None,
    *,
    agents: Mapping[str, Any] | None = None,
    cartridge_tools: Any = None,
    domain_directive: str = "",
    max_retries: int = 3,
    tier_a_with_reviewer: bool = False,
    race_tracks: int | None = None,
) -> StateGraph:
    """Unified Deep Mode uncompiled StateGraph alias backed by :func:`build_adaptive_graph`."""
    return build_adaptive_graph(
        model=model,
        agents=agents,
        cartridge_tools=cartridge_tools,
        domain_directive=domain_directive,
        max_retries=max_retries,
        tier_a_with_reviewer=tier_a_with_reviewer,
        checkpointer=checkpointer,
        race_tracks=race_tracks,
        compile_graph=False,
    )


def build_compiled_isolated_pipeline(
    checkpointer: Any = None,
    model: Any = None,
    *,
    agents: Mapping[str, Any] | None = None,
    cartridge_tools: Any = None,
    domain_directive: str = "",
    max_retries: int = 3,
    tier_a_with_reviewer: bool = False,
    race_tracks: int | None = None,
) -> Any:
    """Compiled Deep Mode pipeline alias backed by :func:`build_compiled_adaptive_graph`."""
    return build_compiled_adaptive_graph(
        model=model,
        agents=agents,
        cartridge_tools=cartridge_tools,
        domain_directive=domain_directive,
        max_retries=max_retries,
        tier_a_with_reviewer=tier_a_with_reviewer,
        checkpointer=checkpointer,
        race_tracks=race_tracks,
    )


def adaptive_stage_map() -> dict[str, Any]:
    _END = "__end__"
    return {
        "name": "optdesk_adaptive",
        "state": "AdaptivePipelineState (CorePipelineState superset)",
        "nodes": list(ADAPTIVE_NODES),
        "edges": [
            {"from": "START", "to": "preflight"},
            {"from": "preflight", "to": "analyst"},
            {"from": "analyst", "to": ["tier_c_focus|C", "modeler|A/B"], "cond": "decide_tier"},
            {"from": "modeler", "to": ["validator", "fail_closed|missing artifact"]},
            {
                "from": "validator",
                "to": ["table_render|ok", "modeler|fail & retry budget", "fail_closed|capped"],
                "cond": "validation_ok / model_retry_count",
            },
            {
                "from": "tier_c_focus",
                "to": [
                    "table_render|all questions ok",
                    "tier_c_focus|partial & budget left",
                    "fail_closed|capped",
                ],
                "cond": "subproblem_done / model_retry_count",
            },
            {"from": "table_render", "to": ["writer", "fail_closed|render error"]},
            {"from": "writer", "to": ["doc_gate|tier A", "reviewer|tier B/C"]},
            {
                "from": "doc_gate",
                "to": ["writer|gate fail & budget", "fail_closed|capped", "reviewer|tier A opt-in", _END + "|pass"],
                "cond": "doc_gate_ok / paper_retry_count",
            },
            {
                "from": "reviewer",
                "to": ["writer|FATAL & budget", "fail_closed|capped", _END + "|PASS"],
                "cond": "fatal_defects / paper_retry_count",
            },
            {"from": "fail_closed", "to": _END},
        ],
        "retry_budget": "model_retry_count & paper_retry_count < max_retries (never unbounded)",
    }


if __name__ == "__main__":  # pragma: no cover - manual smoke
    import warnings

    warnings.simplefilter("ignore")
    print(json.dumps(adaptive_stage_map(), ensure_ascii=False, indent=2))
