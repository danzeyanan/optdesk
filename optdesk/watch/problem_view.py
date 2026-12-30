"""Problem workbench view builder for Watch snapshots (disk-only, zero LLM imports)."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from .events import _clip, _read_json, _rel_or_str

_CLASS_TITLES_ZH: dict[str, str] = {
    "tube_cut": "异形圆管工件激光下料优化 (Tube Cutting)",
    "polyomino_cover": "异形多联骨牌覆盖与板材排样 (Polyomino Cover)",
    "shortest_path": "网络流最短路径规划 (Shortest Path)",
    "tsp": "多节点旅行商巡检规划 (TSP)",
    "vrp": "多车带容量路径调度 (VRP)",
}


def _find_fixture_problem_md(home: Path, workdir: Path, problem_id: str, problem_class: str, slug: str) -> Path | None:
    cands: list[Path] = []
    for base in (workdir, home):
        if problem_id:
            for tier in ("t3", "t2", "t1"):
                cands.append(base / "fixtures" / tier / problem_id / "problem.md")
        if problem_class == "tube_cut" or "tube" in slug.lower():
            cands.append(base / "fixtures" / "intake" / "tube_cut_b2026" / "problem-surface.md")
            cands.append(base / "fixtures" / "t3" / "tube_cut_b2026" / "problem.md")
        if problem_class == "polyomino_cover" or "poly" in slug.lower():
            cands.append(base / "fixtures" / "t3" / "polyomino_b_q1" / "problem.md")
        if problem_class == "shortest_path" or slug in {"m0", "test"}:
            cands.append(base / "fixtures" / "t1" / "shortest_path" / "problem.md")
    for p in cands:
        if p.is_file():
            return p
    return None


def _extract_heading_title(md_text: str) -> str:
    for line in (md_text or "").splitlines():
        s = line.strip()
        if not s:
            continue
        if s.startswith("#"):
            t = s.lstrip("#").strip()
            if t and not t.lower().startswith("problem brief") and not t.lower().startswith("sources"):
                return t
        if "B 题" in s or "A 题" in s or "C 题" in s or "优化问题" in s:
            return s[:80]
    for line in (md_text or "").splitlines():
        s = line.strip()
        if s.startswith("#"):
            return s.lstrip("#").strip()[:80]
    return ""


def build_problem_view(
    *,
    workdir: Path,
    home: Path,
    slug: str,
    stage_paths: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Deterministic disk reader for Problem Intake & Solution Workbench (zero LLM)."""
    intake_file = workdir / "outputs" / f"{slug}-intake.json"
    brief_file = workdir / "notes" / f"{slug}-problem-brief.md"
    ocr_raw_file = workdir / "notes" / f"{slug}-ocr.raw.md"
    schema_file = workdir / "outputs" / f"{slug}-schema.json"
    solution_file = workdir / "outputs" / f"{slug}-solution.json"
    validate_file = workdir / "outputs" / f"{slug}-validate.json"
    paper_file = workdir / "papers" / f"{slug}.md"
    explain_file = workdir / "notes" / f"{slug}-explain.md"
    research_file = workdir / "notes" / f"{slug}-research.md"

    if stage_paths:
        if not intake_file.is_file() and stage_paths.get("intake_path"):
            p = Path(str(stage_paths["intake_path"]))
            if p.is_file():
                intake_file = p
        if not brief_file.is_file() and stage_paths.get("brief_path"):
            p = Path(str(stage_paths["brief_path"]))
            if p.is_file():
                brief_file = p
        if not schema_file.is_file() and stage_paths.get("schema_path"):
            p = Path(str(stage_paths["schema_path"]))
            if p.is_file():
                schema_file = p
        if not solution_file.is_file() and stage_paths.get("solution_path"):
            p = Path(str(stage_paths["solution_path"]))
            if p.is_file():
                solution_file = p
        if not validate_file.is_file() and stage_paths.get("validate_path"):
            p = Path(str(stage_paths["validate_path"]))
            if p.is_file():
                validate_file = p

    intake_doc = _read_json(intake_file) if intake_file.is_file() else None
    schema_doc = _read_json(schema_file) if schema_file.is_file() else None
    solution_doc = _read_json(solution_file) if solution_file.is_file() else None
    validate_doc = _read_json(validate_file) if validate_file.is_file() else None

    intake_pid_hint = str((intake_doc or {}).get("problem_id_hint") or "").strip()
    intake_pclass_hint = str((intake_doc or {}).get("problem_class_hint") or "").strip()

    problem_id = (
        (schema_doc or {}).get("problem_id")
        or (solution_doc or {}).get("problem_id")
        or (validate_doc or {}).get("problem_id")
        or intake_pid_hint
        or ""
    )
    # Per specs/problem-intake.md §6.4: problem_class_hint is a soft hint, NOT a validated schema class,
    # unless paired with an explicit solvable preset problem_id_hint.
    problem_class = (
        (schema_doc or {}).get("problem_class")
        or (solution_doc or {}).get("problem_class")
        or (validate_doc or {}).get("problem_class")
        or (intake_pclass_hint if intake_pid_hint else "")
        or ""
    )
    slug_l = slug.lower()
    if not problem_class and intake_doc is None:
        if "tube" in slug_l or "tube" in str(problem_id).lower():
            problem_class = "tube_cut"
        elif "poly" in slug_l or "poly" in str(problem_id).lower():
            problem_class = "polyomino_cover"
        elif "vrp" in slug_l or "cvrp" in slug_l:
            problem_class = "vrp"
        elif "tsp" in slug_l:
            problem_class = "tsp"
        elif slug_l in {"m0", "test", "sp", "shortest_path"} or "shortest" in str(problem_id).lower():
            problem_class = "shortest_path"

    brief_text = ""
    brief_source_rel = None
    if brief_file.is_file():
        try:
            brief_text = brief_file.read_text(encoding="utf-8", errors="replace")[:20000]
            brief_source_rel = _rel_or_str(brief_file, workdir)
        except OSError:
            brief_text = ""
    elif ocr_raw_file.is_file():
        try:
            brief_text = ocr_raw_file.read_text(encoding="utf-8", errors="replace")[:20000]
            brief_source_rel = _rel_or_str(ocr_raw_file, workdir)
        except OSError:
            brief_text = ""
    else:
        fx_md = _find_fixture_problem_md(home, workdir, str(problem_id), str(problem_class), slug)
        if fx_md is not None:
            try:
                brief_text = fx_md.read_text(encoding="utf-8", errors="replace")[:20000]
                brief_source_rel = _rel_or_str(fx_md, home)
            except OSError:
                brief_text = ""

    title = _extract_heading_title(brief_text)
    if not title:
        title = _CLASS_TITLES_ZH.get(str(problem_class), "") or str(problem_id or slug)

    subproblems: list[dict[str, Any]] = []
    sources: list[dict[str, Any]] = []
    data_assets: list[dict[str, Any]] = []
    deliverables: list[str] = []
    objectives_text = ""
    constraints_text = ""
    ocr_backend = "none"
    intake_status = "none"

    if isinstance(intake_doc, dict):
        intake_status = str(intake_doc.get("status") or "ok")
        ocr_backend = str(intake_doc.get("ocr_backend") or "manual_stub")
        for sp in intake_doc.get("subproblems") or []:
            if isinstance(sp, dict):
                subproblems.append({
                    "id": str(sp.get("id") or ""),
                    "title": str(sp.get("title") or ""),
                    "notes": str(sp.get("notes") or ""),
                    "must_deliver": list(sp.get("must_deliver") or []),
                    "data_refs": list(sp.get("data_refs") or [])[:10],
                })
        for src in intake_doc.get("sources") or []:
            if isinstance(src, dict):
                sources.append({
                    "path": str(src.get("path") or ""),
                    "kind": str(src.get("kind") or ""),
                    "pages": src.get("pages"),
                })
        raw_assets = intake_doc.get("data_assets") or []
        for a in raw_assets[:40]:
            if isinstance(a, dict):
                data_assets.append({
                    "path": str(a.get("path") or ""),
                    "kind": str(a.get("kind") or ""),
                    "role": str(a.get("role") or ""),
                })
        deliverables = [str(x) for x in (intake_doc.get("deliverables") or [])]
        objectives_text = str(intake_doc.get("objectives_text") or "")
        constraints_text = str(intake_doc.get("constraints_text") or "")
    elif brief_text:
        intake_status = "fixture"
        ocr_backend = "fixture"

    # Fallback to data-profile.json for sources & data_assets when intake.json is absent
    data_profile_file = workdir / "outputs" / f"{slug}-data-profile.json"
    if not sources and not data_assets and data_profile_file.is_file():
        dp_doc = _read_json(data_profile_file)
        if isinstance(dp_doc, dict):
            if intake_status == "none":
                intake_status = "ok"
                ocr_backend = "studio_profile"
            for sf in dp_doc.get("statement_files") or []:
                if sf:
                    sources.append({"path": str(sf), "kind": Path(str(sf)).suffix.lstrip(".") or "doc", "pages": None})
            for df in dp_doc.get("data_files") or []:
                if isinstance(df, dict) and df.get("rel_path"):
                    data_assets.append({
                        "path": str(df.get("rel_path")),
                        "kind": str(df.get("kind") or "xlsx"),
                        "role": f"{len(df.get('columns') or [])} 列数据表" if df.get("columns") else "数据附件",
                    })

    if not subproblems and isinstance(solution_doc, dict) and isinstance(solution_doc.get("questions"), dict):
        for qk in sorted(solution_doc["questions"].keys()):
            qv = solution_doc["questions"][qk]
            if isinstance(qv, dict):
                obj_v = qv.get("total_effective_time_s") or qv.get("effective_time_s") or qv.get("objective")
                notes_s = str(qv.get("summary") or qv.get("method") or "")
                if obj_v is not None:
                    notes_s = f"求得指标：{obj_v}" + (f" · {notes_s}" if notes_s else "")
                subproblems.append({
                    "id": qk.upper(),
                    "title": f"子问题 {qk.upper()}",
                    "notes": notes_s,
                    "must_deliver": [],
                    "data_refs": [],
                })

    if not objectives_text and isinstance(schema_doc, dict):
        objectives_text = str(schema_doc.get("objective") or "")
    if not constraints_text and isinstance(schema_doc, dict):
        c_list = schema_doc.get("constraints") or []
        if isinstance(c_list, list):
            parts_c: list[str] = []
            for x in c_list[:8]:
                if isinstance(x, dict):
                    nm = str(x.get("name") or "").strip()
                    ex = str(x.get("expr") or x.get("description") or "").strip()
                    parts_c.append(f"{nm}: {ex}" if (nm and ex) else (ex or nm))
                else:
                    parts_c.append(str(x))
            constraints_text = "；".join(p for p in parts_c if p)

    # Schema summary
    schema_summary: dict[str, Any] = {"exists": isinstance(schema_doc, dict)}
    if isinstance(schema_doc, dict):
        params = schema_doc.get("parameters") if isinstance(schema_doc.get("parameters"), dict) else {}
        schema_summary.update({
            "problem_id": schema_doc.get("problem_id"),
            "problem_class": schema_doc.get("problem_class"),
            "sense": schema_doc.get("sense") or "minimize",
            "objective": schema_doc.get("objective"),
            "variables": schema_doc.get("variables") or {},
            "constraints": list(schema_doc.get("constraints") or [])[:20],
            "param_keys": list(params.keys())[:20],
            "nodes_count": len(params.get("nodes") or []) if isinstance(params.get("nodes"), list) else None,
            "edges_count": len(params.get("edges") or []) if isinstance(params.get("edges"), list) else None,
        })

    # Solution summary
    solution_summary: dict[str, Any] = {"exists": isinstance(solution_doc, dict)}
    if isinstance(solution_doc, dict):
        sol_questions: list[dict[str, Any]] = []
        q_dict = solution_doc.get("questions")
        if isinstance(q_dict, dict):
            for qk in sorted(q_dict.keys()):
                qv = q_dict[qk]
                if not isinstance(qv, dict):
                    continue
                stocks = qv.get("stocks") if isinstance(qv.get("stocks"), list) else []
                batches = qv.get("batches") if isinstance(qv.get("batches"), list) else []
                sol_questions.append({
                    "id": qk.upper(),
                    "status": qv.get("status") or solution_doc.get("status"),
                    "total_stock_length_mm": qv.get("total_stock_length_mm") or qv.get("total_stock_length") or qv.get("total_new_standard_stock_mm"),
                    "total_cocut_gain_mm": qv.get("total_cocut_gain_mm") or qv.get("total_cocut_gain") or qv.get("cocut_gain_mm"),
                    "total_switches": qv.get("total_switches") or qv.get("switches"),
                    "overall_utilization": qv.get("overall_utilization") or qv.get("utilization"),
                    "stocks_count": len(stocks),
                    "batches_count": len(batches),
                    "stocks_preview": [
                        {
                            "id": st.get("id"),
                            "stock_length_mm": st.get("stock_length_mm"),
                            "used_length_mm": st.get("used_length_mm"),
                            "leftover_mm": st.get("leftover_mm"),
                            "utilization": st.get("utilization"),
                            "switches": st.get("switches"),
                            "parts_count": len(st.get("sequence") or []),
                            "sequence_head": (st.get("sequence") or [])[:12],
                        }
                        for st in stocks[:12]
                        if isinstance(st, dict)
                    ],
                })
        solution_summary.update({
            "status": solution_doc.get("status"),
            "objective": solution_doc.get("objective"),
            "solver": solution_doc.get("solver"),
            "source": solution_doc.get("source"),
            "path": solution_doc.get("path"),
            "tour": solution_doc.get("tour"),
            "routes": solution_doc.get("routes"),
            "placements": (solution_doc.get("placements") or [])[:30] if isinstance(solution_doc.get("placements"), list) else None,
            "questions": sol_questions,
            "metrics": solution_doc.get("metrics") if isinstance(solution_doc.get("metrics"), dict) else None,
        })

    # Validate summary
    validate_summary: dict[str, Any] = {"exists": isinstance(validate_doc, dict)}
    if isinstance(validate_doc, dict):
        checks = validate_doc.get("checks") if isinstance(validate_doc.get("checks"), list) else []
        passed = sum(1 for c in checks if isinstance(c, dict) and c.get("ok"))
        validate_summary.update({
            "ok": bool(validate_doc.get("ok")),
            "total_checks": len(checks),
            "passed_checks": passed,
            "failed_checks": len(checks) - passed,
            "checks": [
                {
                    "name": c.get("name"),
                    "ok": bool(c.get("ok")),
                    "expected": c.get("expected"),
                    "got": c.get("got"),
                    "detail": c.get("detail"),
                }
                for c in checks[:40]
                if isinstance(c, dict)
            ],
            "errors": list(validate_doc.get("errors") or []),
        })

    paper_preview = ""
    paper_rel = None
    if paper_file.is_file():
        try:
            paper_preview = paper_file.read_text(encoding="utf-8", errors="replace")[:12000]
            paper_rel = _rel_or_str(paper_file, workdir)
        except OSError:
            pass
    elif explain_file.is_file():
        try:
            paper_preview = explain_file.read_text(encoding="utf-8", errors="replace")[:12000]
            paper_rel = _rel_or_str(explain_file, workdir)
        except OSError:
            pass

    has_problem = bool(
        intake_doc is not None
        or brief_text
        or schema_doc is not None
        or solution_doc is not None
    )

    return {
        "has_problem": has_problem,
        "has_intake": intake_doc is not None,
        "title": title,
        "problem_id": str(problem_id or ""),
        "problem_class": str(problem_class or ""),
        "intake_status": intake_status,
        "ocr_backend": ocr_backend,
        "brief_path": brief_source_rel,
        "brief_text": brief_text,
        "subproblems": subproblems,
        "sources": sources,
        "data_assets": data_assets,
        "data_assets_total": len((intake_doc or {}).get("data_assets") or []) if isinstance(intake_doc, dict) else 0,
        "deliverables": deliverables,
        "objectives_text": objectives_text,
        "constraints_text": constraints_text,
        "schema_summary": schema_summary,
        "solution_summary": solution_summary,
        "validate_summary": validate_summary,
        "paper_path": paper_rel,
        "paper_preview": paper_preview,
        "research_exists": research_file.is_file(),
    }
