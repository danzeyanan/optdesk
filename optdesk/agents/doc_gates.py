"""Deterministic truth-table rendering, doc gate checks, review parsing, and sense inference."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Mapping

from optdesk.agents.trace_runner import (
    _MAXIMIZATION_CLASSES,
    _is_recursion_exhausted_text,
    _resolve_root,
    _slug,
)

def _format_num(v: Any) -> str:
    if v is None:
        return "-"
    try:
        f = float(v)
        if f == int(f):
            return str(int(f))
        return f"{f:g}"
    except (TypeError, ValueError):
        return str(v)[:120]




def render_truth_tables(state: Mapping[str, Any]) -> dict[str, Any]:
    """Pre-render verified truth tables/figures around solver output (0 LLM)."""
    root = _resolve_root(state)
    slug = _slug(state, root)
    (root / "outputs").mkdir(parents=True, exist_ok=True)
    solution_path = state.get("solution_path") or ""
    if not solution_path or not (root / solution_path if not Path(solution_path).is_absolute() else Path(solution_path)).is_file():
        sol = {}
        src = str(solution_path or "-")
    else:
        p = Path(solution_path)
        sol = json.loads(p.read_text(encoding="utf-8"))
        src = str(p)
    validate_path = state.get("validate_path")
    val = {}
    if validate_path:
        vp = Path(validate_path)
        if vp.is_file():
            try:
                val = json.loads(vp.read_text(encoding="utf-8"))
            except Exception:
                val = {}

    out = [
        f"# {slug} 验证真值表 (Python 确定性渲染)",
        "",
        f"- solution: `{src}`",
        f"- validation: `{validate_path or '-'}`",
        f"- generator: `optdesk.agents.adaptive_graph.render_truth_tables` (0 LLM tokens)",
        "",
        "## 1. 解包膜 (Envelope)",
        "",
        "| 项目 | 值 |",
        "|---|---|",
        f"| problem_id | {sol.get('problem_id', '-')} |",
        f"| problem_class | {sol.get('problem_class', '-')} |",
        f"| status | {sol.get('status', '-')} |",
        f"| objective (声明值) | {_format_num(sol.get('objective'))} |",
        f"| recomputed_objective | {_format_num(val.get('recomputed_objective')) if val else _format_num(sol.get('objective'))} |",
        f"| proven_optimal | {bool((sol.get('meta') or {}).get('proven_optimal', sol.get('proven_optimal', False)))} |",
        f"| solver | {sol.get('solver', '-')} |",
        f"| solve_time_sec | {sol.get('solve_time_sec', '-')} |",
        "",
        "## 2. 独立重算校验 (Independent Recomputation)",
        "",
        "| 校验项 | ok | detail / expected |",
        "|---|---|---|",
    ]
    checks = val.get("checks") or []
    if checks:
        for c in checks:
            detail = c.get("detail") or ""
            if not detail and "expected" in c:
                detail = f"expected={c.get('expected')} got={c.get('got')}"
            out.append(f"| {c.get('name', '-')} | {c.get('ok')} | {str(detail)[:220].replace('|', '\\|') or '-'} |")
    else:
        out.append("| (no validation report present) | - | - |")
    out.append("")
    out.append(f"**validation ok:** {val.get('ok', '-')}；**errors:** {val.get('errors', '-')}")

    # domain breakdown
    out += ["", "## 3. 领域分解 (Domain Breakdown)", ""]
    routes = sol.get("routes") if isinstance(sol.get("routes"), list) else []
    if routes:
        out += ["| route | stops | distance | load | duration |", "|---|---|---|---|---|"]
        for r in routes:
            out.append(
                f"| {r.get('route_id', '-')} | {r.get('num_stops', len(r.get('visits') or []))} "
                f"| {_format_num(r.get('distance'))} | {_format_num(r.get('load'))} | {_format_num(r.get('duration'))} |"
            )
        out.append("")
    allocations = sol.get("allocations") if isinstance(sol.get("allocations"), dict) else None
    if allocations:
        out += ["| asset | weight |", "|---|---|"]
        for k, v in list(allocations.items())[:50]:
            out.append(f"| {k} | {_format_num(v)} |")
        out.append("")
    subs_raw = sol.get("subproblems")
    subs_rows: list[tuple[str, str, str]] = []
    if isinstance(subs_raw, dict):
        for q, v in subs_raw.items():
            if isinstance(v, dict):
                val = None
                for vk in (
                    "objective",
                    "value",
                    "total_cost",
                    "total",
                    "duration_s",
                    "total_duration_s",
                    "recomputed_duration_s",
                    "coverage",
                    "coverage_M1",
                    "cost",
                    "score",
                ):
                    if v.get(vk) is not None:
                        val = v.get(vk)
                        break
                if val is None:
                    for k2, v2 in v.items():
                        if k2 not in ("id", "name", "status") and isinstance(v2, (int, float)) and not isinstance(v2, bool):
                            val = v2
                            break
                subs_rows.append((str(q), _format_num(val), str(v.get("status", "-"))))
            else:
                subs_rows.append((str(q), _format_num(v), "-"))
    elif isinstance(subs_raw, list):
        for idx, item in enumerate(subs_raw):
            if not isinstance(item, dict):
                subs_rows.append((f"sub_{idx + 1}", _format_num(item), "-"))
                continue
            sid = str(item.get("id") or item.get("name") or f"sub_{idx + 1}")
            val = None
            for vk in ("objective", "total", "total_cost", "coverage_M1", "coverage", "value"):
                if item.get(vk) is not None:
                    val = item.get(vk)
                    break
            if val is None:
                for k, v in item.items():
                    if k not in ("id", "name", "status") and isinstance(v, (int, float)) and not isinstance(v, bool):
                        val = v
                        break
            subs_rows.append((sid, _format_num(val), str(item.get("status", "-"))))
    if subs_rows:
        out += ["| subproblem | objective | status |", "|---|---|---|"]
        for sid, val_str, st_str in subs_rows:
            out.append(f"| {sid} | {val_str} | {st_str} |")
        out.append("")
    if not (routes or allocations or subs_rows):
        out.append("(无领域分解数据；空真值表由确定性渲染器如实记录。)")

    # Section 3.5: Deep Evolution multi-round ledger if present (0 LLM)
    exp_p = root / "notes" / f"{slug}-experiments.json"
    if exp_p.is_file():
        try:
            from optdesk.agents.evolution_ledger import format_ledger_summary

            exp_doc = json.loads(exp_p.read_text(encoding="utf-8"))
            if isinstance(exp_doc, dict) and (exp_doc.get("rounds") or []):
                out += ["", format_ledger_summary(exp_doc), ""]
        except Exception:
            pass

    # Section 4: deterministic knowledge & bibliography anchors (0 LLM)
    out += ["", "## 4. 知识库方法先验与真实文献锚点 (Verified Knowledge & Literature Anchors)", ""]
    ret_raw = str(state.get("retrieval_path") or "").strip()
    ret_file = Path(ret_raw) if ret_raw else (root / "notes" / f"{slug}-retrieval.json")
    ret_hits: list[dict[str, Any]] = []
    if ret_file.is_file():
        try:
            ret_doc = json.loads(ret_file.read_text(encoding="utf-8"))
            ret_hits = [h for h in (ret_doc.get("hits") or []) if isinstance(h, dict)]
        except Exception:
            ret_hits = []
    if ret_hits:
        out += ["| chunk_id | source_path | score |", "|---|---|---|"]
        for rh in ret_hits[:5]:
            out.append(
                f"| `{rh.get('chunk_id', '-')}` | `{rh.get('source_path', '-')}` | {_format_num(rh.get('score'))} |"
            )
        out.append("")

    lit_items: list[dict[str, Any]] = []
    try:
        from optdesk.agents.knowledge_pack import match_top_literature

        pc_lit = str(sol.get("problem_class") or state.get("problem_class") or "")
        dom_lit = str(state.get("domain_cartridge") or "")
        lit_items = match_top_literature(pc_lit, dom_lit, topk=3)
    except Exception:
        lit_items = []
    if lit_items:
        for lit in lit_items:
            doi_part = f" (DOI: `{lit['doi']}`)" if lit.get("doi") else ""
            out.append(f"- **{lit['cite_label']}**: *{lit['title']}*, {lit['venue']}.{doi_part}")
    if not (ret_hits or lit_items):
        out.append("(无召回文献锚点；严禁编造外部引用。)")

    # Section 5: Dual-Track Tournament Comparison (only when tournament.json exists)
    tourn_raw = str(state.get("tournament_path") or "").strip()
    tourn_file = Path(tourn_raw) if tourn_raw else (root / "notes" / f"{slug}-tournament.json")
    if tourn_file.is_file():
        try:
            tdoc = json.loads(tourn_file.read_text(encoding="utf-8"))
        except Exception:
            tdoc = None
        if isinstance(tdoc, dict) and isinstance(tdoc.get("tracks"), dict):
            out += [
                "",
                "## 5. 双轨算法赛马实证对比 (Dual-Track Tournament Comparison)",
                "",
                f"- objective_sense: `{tdoc.get('objective_sense', 'min')}` | winning_track: `{tdoc.get('winner') or '-'}`",
                "",
                "| Track | Strategy | Solver | Status | Declared Objective | Recomputed Objective | Proven Optimal | Validator Gate | Tournament Result |",
                "|---|---|---|---|---|---|---|---|---|",
            ]
            for tname in ("track_a", "track_b"):
                tr = (tdoc["tracks"] or {}).get(tname) or {}
                out.append(
                    f"| {tname} | {tr.get('strategy', '-')} | {tr.get('solver', '-')} | {tr.get('status', '-')} "
                    f"| {_format_num(tr.get('declared_objective'))} | {_format_num(tr.get('recomputed_objective'))} "
                    f"| {bool(tr.get('proven_optimal'))} | {tr.get('validation_ok')} | {tr.get('tournament_result', '-')} |"
                )

    text = "\n".join(out) + "\n"
    tables_path = (root / "outputs" / f"{slug}-tables.md").resolve()
    tables_path.write_text(text, encoding="utf-8")
    return {"tables_path": str(tables_path)}


REQUIRED_PAPER_KEYWORD_GROUPS: tuple[tuple[str, ...], ...] = (
    ("摘要",),
    ("假设",),
    ("数学规划模型",),
    ("求解策略",),
    ("敏感性",),
    ("局限性", "优缺点", "落地建议"),
)

_FAKE_CITE_RE = re.compile(r"\[FakeRef[^\]]*\]|\bFakeRef\b|\(\s*2099\s*\)|\[\s*[^\]]*2099[^\]]*\]", re.IGNORECASE)


def run_deterministic_doc_gate(state: Mapping[str, Any]) -> dict[str, Any]:
    """Deterministic closure gate for the writer artifact (0 LLM).

    Checks: paper exists; the six SOP chapters are all present (chapter-titled
    keywords, grouped with tolerant alternatives); declared objective value
    appears in the text (Numbers Truth binding); unproven-optimality papers
    must not claim 全局最优; fabricated placeholder citations are rejected;
    optional strict retrieval-anchor binding when require_knowledge_citations=True.
    """
    root = _resolve_root(state)
    slug = _slug(state, root)
    paper_raw = state.get("paper_path") or ""
    paper = Path(paper_raw) if paper_raw else (root / "papers" / f"{slug}.md")
    if not paper.is_file():
        return {"doc_gate_ok": False, "doc_gate_errors": [f"paper not found: {paper}"], "last_error": "paper not found"}
    text = paper.read_text(encoding="utf-8", errors="replace")
    if not text.strip() or _is_recursion_exhausted_text(text):
        return {
            "doc_gate_ok": False,
            "doc_gate_errors": ["paper is empty or contains recursion-limit fallback placeholder"],
            "last_error": "invalid paper content",
        }
    errors: list[str] = []
    for group in REQUIRED_PAPER_KEYWORD_GROUPS:
        if not any(kw in text for kw in group):
            errors.append(f"missing required section keywords: {'/'.join(group)}")
    objective = state.get("objective_value")
    if objective is not None:
        v = float(objective)
        candidates = {str(v), f"{v:.2f}", f"{v:.4f}", f"{v:.6f}", f"{v:.10g}"}
        if v == int(v):
            candidates.add(str(int(v)))
        if not any(c in text for c in candidates):
            errors.append(f"declared objective {v} not present in paper (Numbers Truth binding)")
    if not state.get("proven_optimal"):
        from optdesk.agents.optimality_claim_auditor import ClaimSeverity, OptimalityClaimAuditor

        auditor = OptimalityClaimAuditor()
        audit_res = auditor.audit_text(
            text,
            solver_metadata={"proven_optimal": False},
            solution_envelope={"proven_optimal": False},
        )
        if not audit_res.passed:
            viol_terms = ", ".join(
                sorted({c.term for c in audit_res.claims if c.severity == ClaimSeverity.VIOLATION})
            )
            errors.append(
                f"proven_optimal=False but paper claims unproven optimality ({viol_terms}) (optimality honesty violation)"
            )
    if _FAKE_CITE_RE.search(text):
        errors.append("fabricated citation placeholder detected in paper (伪造引用占位符)")
    if state.get("require_knowledge_citations"):
        ret_raw = str(state.get("retrieval_path") or "").strip()
        ret_file = Path(ret_raw) if ret_raw else (root / "notes" / f"{slug}-retrieval.json")
        anchors: set[str] = set()
        if ret_file.is_file():
            try:
                rdoc = json.loads(ret_file.read_text(encoding="utf-8"))
                for h in rdoc.get("hits") or []:
                    if not isinstance(h, dict):
                        continue
                    cid = str(h.get("chunk_id") or "").strip()
                    sp = str(h.get("source_path") or "").strip()
                    if cid:
                        anchors.add(cid)
                    if sp:
                        stem = Path(sp).stem
                        if len(stem) >= 4:
                            anchors.add(stem)
            except Exception:
                pass
        if anchors and not any(a in text for a in anchors):
            errors.append("missing verified knowledge/literature citation anchor from retrieval_path (缺少知识库真实文献锚点)")
    return {"doc_gate_ok": not errors, "doc_gate_errors": errors, "paper_path": str(paper.resolve())}


_FATAL_LINE_RE = re.compile(r"\[W\d+[)\]]\s*\**\s*FATAL|FATAL\s*[:：]|\*\*FATAL\*\*")
_NO_FATAL_RE = re.compile(r"(无|没有|未发现|未检出|未见)\s*FATAL|no FATAL|without FATAL")


def parse_review_reply(text: str) -> tuple[str, list[str]]:
    """Deterministically parse a reviewer reply: verdict + FATAL defects.

    Verdict resolution is strictly deterministic (no LLM): empty or
    recursion-exhausted replies force REVISE; any genuine FATAL defect line
    (``[W*] FATAL:`` / ``**FATAL**`` / ``FATAL:``, excluding "未发现 FATAL"
    disclaimers) forces REVISE; otherwise an explicit ``Verdict`` line wins
    (PASS > REVISE). MAJOR/MINOR-only replies without an explicit verdict are
    treated as PASS so the boilerplate "Revision Plan" heading cannot generate
    false REVISE verdicts.
    """
    if not text or not text.strip() or _is_recursion_exhausted_text(text):
        return "REVISE", ["FATAL: reviewer produced empty or recursion-exhausted response"]
    fatal_lines: list[str] = []
    for line in text.splitlines():
        if _NO_FATAL_RE.search(line):
            continue
        if _FATAL_LINE_RE.search(line):
            fatal_lines.append(line.strip().lstrip("-* ").strip()[:200])
    fatal_lines = fatal_lines[:5]
    verdict_line: str | None = None
    for line in text.splitlines():
        low = line.lower().lstrip("#* ").strip()
        if low.startswith("verdict"):
            verdict_line = line
            break
    if fatal_lines:
        verdict = "REVISE"
    elif verdict_line:
        up = verdict_line.upper()
        verdict = "PASS" if "PASS" in up else ("REVISE" if "REVISE" in up else ("PASS"))
    else:
        # No explicit Verdict line: a bare "REVISE 打回" reply without any
        # FATAL tag still counts as rejection (the boilerplate "Revision
        # Plan" heading does not contain the token "REVISE").
        verdict = "REVISE" if "REVISE" in text.upper() else "PASS"
    if verdict == "REVISE" and not fatal_lines:
        fatal_lines = ["reviewer requested REVISE without explicit FATAL tag"]
    return verdict, fatal_lines


# --------------------------------------------------------------------------- #
# Graph builder
# --------------------------------------------------------------------------- #
_EXPLICIT_SENSE_RE = re.compile(
    r"""(?:["']?objective_sense["']?|["']?sense["']?)\s*[:=]\s*["']?(min(?:imize|imise)?|max(?:imize|imise)?)["']?""",
    re.IGNORECASE,
)
_OBJ_MAX_CUE_RE = re.compile(
    r"(?:\bmaximize\b|\bmaximise\b|\bmaximization\b|\bmax\s*[_{(]|max_\{|最大化|尽可能长|尽可能大|尽可能多|尽可能高|有效.{0,8}时间.{0,8}长)",
    re.IGNORECASE,
)
_OBJ_MIN_CUE_RE = re.compile(
    r"(?:\bminimize\b|\bminimise\b|\bminimization\b|\bmin\s*[_{(]|min_\{|最小化|尽可能短|尽可能小|尽可能少|尽可能低|总(?:成本|费用|距离|耗时)最小)",
    re.IGNORECASE,
)
_KNOWN_MINIMIZATION_CLASSES = frozenset(
    {
        "shortest_path",
        "tsp",
        "cvrp",
        "vrptw",
        "jssp",
        "fjssp",
        "rcpsp",
        "binpack",
        "cflp",
        "facility_location",
        "hub_location",
        "lotsizing",
        "staff_rostering",
        "microgrid",
    }
)


def _normalize_sense_token(raw: Any) -> str | None:
    low = str(raw or "").strip().lower()
    if low in {"min", "minimize", "minimise"}:
        return "min"
    if low in {"max", "maximize", "maximise"}:
        return "max"
    return None


def _infer_objective_sense(
    state: Mapping[str, Any],
    root: Path,
    slug: str,
    candidate_docs: list[Mapping[str, Any]],
) -> str:
    """Deterministically infer optimization direction ('min' or 'max')."""
    if (s := _normalize_sense_token(state.get("objective_sense"))):
        return s

    sdoc: Mapping[str, Any] = {}
    schema_p = Path(str(state.get("schema_path") or (root / "outputs" / f"{slug}-schema.json")))
    if schema_p.is_file():
        try:
            loaded = json.loads(schema_p.read_text(encoding="utf-8"))
            if isinstance(loaded, Mapping):
                sdoc = loaded
        except Exception:
            sdoc = {}
    if (s := _normalize_sense_token(sdoc.get("objective_sense") or sdoc.get("sense"))):
        return s

    for doc in candidate_docs:
        meta = doc.get("meta") if isinstance(doc.get("meta"), Mapping) else {}
        if (s := _normalize_sense_token(doc.get("objective_sense") or doc.get("sense") or meta.get("objective_sense"))):
            return s

    pc = str(state.get("problem_class") or sdoc.get("problem_class") or "").strip().lower()
    if pc in _MAXIMIZATION_CLASSES:
        return "max"

    analyst_texts: list[str] = []
    for cand_ap in (
        Path(str(state.get("analyst_brief_path") or "")),
        Path(str(state.get("research_path") or "")),
        root / "notes" / f"{slug}-analyst.md",
    ):
        if cand_ap.name and cand_ap.is_file():
            try:
                analyst_texts.append(cand_ap.read_text(encoding="utf-8", errors="replace")[:12000])
                break
            except OSError:
                pass
    if state.get("analyst_summary"):
        analyst_texts.append(str(state.get("analyst_summary")))

    for atext in analyst_texts:
        m = _EXPLICIT_SENSE_RE.search(atext)
        if m and (s := _normalize_sense_token(m.group(1))):
            return s

    if pc in _KNOWN_MINIMIZATION_CLASSES:
        return "min"

    # Generic / custom / NLP classes: inspect objective text in schema, analyst report, and statement.
    cue_sources: list[str] = []
    for k in ("objective", "objective_description", "goal"):
        if sdoc.get(k):
            cue_sources.append(json.dumps(sdoc.get(k), ensure_ascii=False))
    cue_sources.extend(analyst_texts)
    if state.get("raw_problem_text"):
        cue_sources.append(str(state.get("raw_problem_text"))[:8000])
    pf = str(state.get("problem_file") or "").strip()
    if pf and Path(pf).is_file():
        try:
            cue_sources.append(Path(pf).read_text(encoding="utf-8", errors="replace")[:8000])
        except OSError:
            pass

    max_hits = 0
    min_hits = 0
    for blob in cue_sources:
        max_hits += len(_OBJ_MAX_CUE_RE.findall(blob))
        min_hits += len(_OBJ_MIN_CUE_RE.findall(blob))
    if max_hits > min_hits:
        return "max"
    return "min"
