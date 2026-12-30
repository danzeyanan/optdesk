"""Modeler execution, fenced-script salvage, evolution recording, validator, and Tier-C focus runners."""
from __future__ import annotations

import json
import os
import re
import shutil
from pathlib import Path
from typing import Any, Callable, Mapping

from optdesk.agents.deterministic_nodes import (
    run_deterministic_validator,
    validate_artifact,
)
from optdesk.agents.doc_gates import _infer_objective_sense
from optdesk.agents.trace_runner import (
    _FORBIDDEN_SCHEMA_KEYS,
    _MAX_BRIEF_LEDGER_BYTES,
    _brief,
    _check_and_quarantine_cosplay,
    _has_tool_execution,
    _invoke_with_trace,
    _is_recursion_exhausted_text,
    _resolve_root,
    _sanitize_hypothesis,
    _slug,
    _summarize_salvaged_solution,
    decide_tier,
)


def execute_modeler_node(
    state: Mapping[str, Any],
    *,
    get_role_agent: Callable[..., Any],
    common: dict[str, Any],
    race_tracks: int | None,
    resolved_agents: Mapping[str, Any],
    using_default_agents: bool,
) -> dict[str, Any]:
    """Run modeler (single-track, dual-track race, or Deep Mode evolution round)."""
    _get_role_agent = get_role_agent
    def _maybe_run_fenced_scripts(
        text: str,
        root: Path,
        slug: str,
        sol_target: Path,
        timeout_budget_s: int,
    ) -> bool:
        """Extract ```python blocks, AST-check syntax, write to disk, and run if needed."""
        try:
            from optdesk.agents.evolution_ledger import (
                MAX_SCRIPT_TIMEOUT_SEC,
                extract_and_write_fenced_code,
            )
        except Exception:
            return False

        default_rel = f"outputs/{slug}-custom_solver.py"
        pre_mtime = sol_target.stat().st_mtime if sol_target.is_file() else 0.0
        extracted = extract_and_write_fenced_code(root, text, default_rel_path=default_rel)
        written_py = [item for item in extracted if item.get("ok") and str(item.get("path", "")).endswith(".py")]
        if not written_py:
            return False

        import subprocess as _sp
        import sys as _sys

        cap_to = min(MAX_SCRIPT_TIMEOUT_SEC, max(30, int(timeout_budget_s)))
        env = dict(os.environ)
        env["OPTDESK_WORKDIR"] = str(root)
        ran_any = False

        # Execute solver script(s) first (non-validator), then validator script(s)
        solver_paths = [
            Path(item["abs_path"])
            for item in written_py
            if "validate" not in str(item["path"]).lower()
        ]
        val_paths = [
            Path(item["abs_path"])
            for item in written_py
            if "validate" in str(item["path"]).lower()
        ]
        if not val_paths:
            cand_val = root / "outputs" / f"{slug}-custom-validate.py"
            if cand_val.is_file():
                val_paths.append(cand_val)

        canonical_sol = root / "outputs" / f"{slug}-solution.json"
        for sp_py in solver_paths:
            if not sp_py.is_file():
                continue
            try:
                _sp.run(
                    [_sys.executable, str(sp_py)],
                    cwd=str(root),
                    env=env,
                    capture_output=True,
                    text=True,
                    timeout=cap_to,
                )
                ran_any = True
            except Exception:
                pass
        if not sol_target.is_file() and canonical_sol.is_file() and sol_target != canonical_sol:
            try:
                shutil.copy2(canonical_sol, sol_target)
            except OSError:
                pass
        for vp_py in val_paths:
            if not vp_py.is_file():
                continue
            try:
                _sp.run(
                    [_sys.executable, str(vp_py)],
                    cwd=str(root),
                    env=env,
                    capture_output=True,
                    text=True,
                    timeout=min(120, cap_to),
                )
                ran_any = True
            except Exception:
                pass
        post_mtime = sol_target.stat().st_mtime if sol_target.is_file() else 0.0
        return bool(ran_any and (post_mtime > pre_mtime or sol_target.is_file()))

    def _salvage_disk_scripts(root: Path, slug: str, sol_target: Path, timeout_budget_s: int) -> bool:
        """Run existing outputs/<slug>-custom_solver.py + validator if modeler stalled mid-loop."""
        import subprocess as _sp
        import sys as _sys

        sp = root / "outputs" / f"{slug}-custom_solver.py"
        vp = root / "outputs" / f"{slug}-custom-validate.py"
        if not sp.is_file():
            return False
        cap_to = min(600, max(30, int(timeout_budget_s)))
        env = dict(os.environ)
        env["OPTDESK_WORKDIR"] = str(root)
        try:
            _sp.run([_sys.executable, str(sp)], cwd=str(root), env=env, capture_output=True, text=True, timeout=cap_to)
        except Exception:
            pass
        canonical_sol = root / "outputs" / f"{slug}-solution.json"
        if not sol_target.is_file() and canonical_sol.is_file() and sol_target != canonical_sol:
            try:
                shutil.copy2(canonical_sol, sol_target)
            except OSError:
                pass
        if vp.is_file():
            try:
                _sp.run([_sys.executable, str(vp)], cwd=str(root), env=env, capture_output=True, text=True, timeout=min(120, cap_to))
            except Exception:
                pass
        return sol_target.is_file()

    def _run_modeler_track(
        agent_obj: Any,
        base_brief: str,
        root: Path,
        slug: str,
        stage_name: str,
        sol_target: Path,
        schema_path: Path,
        *,
        enforce_cosplay: bool,
        timeout_budget_s: int = 180,
        max_rec_limit: int = 48,
    ) -> tuple[str, list[str]]:
        max_cosplay_retries = 2 if enforce_cosplay else 0
        quarantined_all: list[str] = []
        brief_cur = base_brief
        last_text = ""
        invoke_wall = min(1500.0, max(900.0, float(timeout_budget_s) + 600.0))
        timeout_retries_used = 0
        for attempt_idx in range(max_cosplay_retries + 1):
            pre_mtime = sol_target.stat().st_mtime if sol_target.is_file() else 0.0
            msgs: list[Any] = []
            try:
                last_text, msgs = _invoke_with_trace(
                    agent_obj,
                    brief_cur,
                    root,
                    slug,
                    stage_name,
                    wall_timeout_s=invoke_wall,
                    max_rec_limit=max_rec_limit,
                )
            except Exception as exc:
                err_name = type(exc).__name__.lower()
                err_msg = str(exc).lower()
                recoverable = (
                    "timeout" in err_name
                    or "timeout" in err_msg
                    or "recursion" in err_name
                    or "recursion" in err_msg
                )
                if not recoverable:
                    raise
                last_text = f"modeler stage interrupted ({type(exc).__name__}: {exc})"
                salvaged = _salvage_disk_scripts(root, slug, sol_target, timeout_budget_s)
                if salvaged:
                    return last_text + " [salvaged disk solver]", quarantined_all
                if attempt_idx < max_cosplay_retries and timeout_retries_used < 1:
                    timeout_retries_used += 1
                    brief_cur = (
                        f"RETRY (previous attempt stalled/hit step limit: {type(exc).__name__}): "
                        f"SKIP all exploration! Do NOT call list_files/read_file/grep_search/execute_python_sandbox. "
                        f"Immediately write concise `outputs/{slug}-custom_solver.py` + `outputs/{slug}-custom-validate.py` "
                        f"via `write_custom_solver_script`, run both with `execute_custom_script`, then call `validate_solution_tool`.\n\n"
                        + base_brief
                    )
                    continue
                return last_text, quarantined_all
            post_mtime = sol_target.stat().st_mtime if sol_target.is_file() else 0.0
            fenced_executed = False
            if post_mtime <= pre_mtime:
                fenced_executed = _maybe_run_fenced_scripts(
                    last_text, root, slug, sol_target, timeout_budget_s
                )
            disk_solver_p = root / "outputs" / f"{slug}-custom_solver.py"
            disk_val_p = root / "outputs" / f"{slug}-custom-validate.py"
            cur_sol_mtime = sol_target.stat().st_mtime if sol_target.is_file() else 0.0
            script_newer = (
                (disk_solver_p.is_file() and disk_solver_p.stat().st_mtime > cur_sol_mtime)
                or (disk_val_p.is_file() and disk_val_p.stat().st_mtime > cur_sol_mtime)
            )
            if (not sol_target.is_file()) or (script_newer and _is_recursion_exhausted_text(last_text)):
                _salvage_disk_scripts(root, slug, sol_target, timeout_budget_s)
            if _is_recursion_exhausted_text(last_text):
                if sol_target.is_file():
                    last_text = _summarize_salvaged_solution(sol_target)
                elif attempt_idx < max_cosplay_retries and timeout_retries_used < 1:
                    timeout_retries_used += 1
                    brief_cur = (
                        f"RETRY (previous attempt exhausted step limit without writing solution): "
                        f"SKIP all exploration! Do NOT call list_files/read_file/grep_search/execute_python_sandbox. "
                        f"Immediately write concise `outputs/{slug}-custom_solver.py` + `outputs/{slug}-custom-validate.py` "
                        f"via `write_custom_solver_script`, run both with `execute_custom_script`, then call `validate_solution_tool`.\n\n"
                        + base_brief
                    )
                    continue
                else:
                    last_text = "modeler exhausted step limit without producing a solution artifact"
            hit, reason, q_files = _check_and_quarantine_cosplay(
                msgs,
                sol_target,
                schema_path,
                enforce=enforce_cosplay,
                fenced_executed=fenced_executed,
            )
            quarantined_all.extend(q_files)
            if not hit:
                return last_text, quarantined_all
            if attempt_idx < max_cosplay_retries:
                brief_cur = (
                    f"RETRY {attempt_idx + 1}/{max_cosplay_retries}: Previous output was quarantined to "
                    f".cosplay-quarantine ({reason}). You MUST call real solver/script tools "
                    f"(execute_or_solver / write_custom_solver_script / execute_custom_script / run_shell) "
                    f"or emit `# file: outputs/{slug}-custom_solver.py` and write ONLY structural formulation fields "
                    f"(never objective/tour/routes/path/optimal) into {schema_path}.\n\n{base_brief}"
                )
        return last_text, quarantined_all



    def node_modeler(state: Mapping[str, Any]) -> dict:
        import time as _time
        from optdesk.agents.evolution_ledger import (
            MAX_DEEP_ROUNDS,
            MAX_SCRIPT_TIMEOUT_SEC,
            best_solver_path,
            best_validator_path,
            format_ledger_summary,
            get_stage_directive,
            load_ledger,
            normalize_target_rounds,
            round_timeout_budget,
        )

        root = _resolve_root(state)
        slug = _slug(state, root)
        (root / "outputs").mkdir(parents=True, exist_ok=True)
        (root / "notes").mkdir(parents=True, exist_ok=True)

        tier = decide_tier({**state, **common})
        domain = str(state.get("domain_cartridge") or "")
        pc_low = str(state.get("problem_class") or "").strip().lower()
        general_or = (
            domain in {"", "general_or", "nlp"}
            or pc_low in {"custom_mip", "custom", "general_optimization", "custom_reduced", "nlp_minlp", "interval_coverage", "general_or"}
        )
        schema_path = Path(str(state.get("schema_path") or (root / "outputs" / f"{slug}-schema.json")))
        canonical_sol = root / "outputs" / f"{slug}-solution.json"

        evo_enabled = bool(state.get("deep_evolution")) or normalize_target_rounds(state.get("evo_target_rounds"), default=1) > 1
        evo_target = normalize_target_rounds(state.get("evo_target_rounds"), default=5 if state.get("deep_evolution") else 1)
        evo_max = min(MAX_DEEP_ROUNDS, max(evo_target, int(state.get("evo_max_rounds") or MAX_DEEP_ROUNDS)))
        prev_round = int(state.get("evo_round") or 0)
        cur_round = prev_round + 1
        stage_code, stage_directive = get_stage_directive(cur_round)
        budget_s = round_timeout_budget(cur_round, max_cap=MAX_SCRIPT_TIMEOUT_SEC) if evo_enabled else 180
        round_started = _time.monotonic()

        custom_solver_p = root / "outputs" / f"{slug}-custom_solver.py"
        custom_val_p = root / "outputs" / f"{slug}-custom-validate.py"
        inc_solver_p = best_solver_path(root, slug)
        inc_val_p = best_validator_path(root, slug)
        if cur_round >= 2 and inc_solver_p.is_file():
            try:
                shutil.copy2(inc_solver_p, custom_solver_p)
            except OSError:
                pass
        if cur_round >= 2 and inc_val_p.is_file():
            try:
                shutil.copy2(inc_val_p, custom_val_p)
            except OSError:
                pass

        enforce_cosplay = bool(
            state.get("enforce_anti_cosplay")
            if state.get("enforce_anti_cosplay") is not None
            else using_default_agents
        )
        use_horse_race = bool(
            (state.get("enable_horse_race") and not (evo_enabled and cur_round >= 2))
            or race_tracks == 2
            or ("or_modeler_track_a" in resolved_agents or "or_modeler_track_b" in resolved_agents)
        )

        inbox_dir = root / "inbox" / slug
        inbox_files = (
            sorted(p.relative_to(root).as_posix() for p in inbox_dir.rglob("*") if p.is_file())[:12]
            if inbox_dir.is_dir()
            else []
        )

        has_existing_custom = bool(cur_round >= 2 and custom_solver_p.is_file())
        extra_lines: list[str] = [
            (
                f"增量修复启动: 第 {cur_round} 轮已有 `outputs/{slug}-custom_solver.py`；**严禁再重复 read_file research/knowledge_pack 或调用 `list_files('.')`**，仅按下方报错精确定位片段 `edit_file` 后立即跑通！"
                if has_existing_custom
                else (
                    f"输入文件清单(已定位): {inbox_files}；请先仅 read_file 本题研究报告 `{state.get('research_path') or f'notes/{slug}-analyst.md'}`，严禁调用 `list_files('.')` / `grep_search` 翻查无关目录或 `tools/` 源码。"
                    if inbox_files
                    else "先验参考: 仅在必要时查阅 research_path / knowledge_pack_path；简报已附题面摘要与数据路径，严禁反复调用 list_files('.')。"
                )
            ),
            *(
                [
                    f"效率纪律: 本题已匹配领域算子 ({pc_low or domain})，请构建结构化 schema.json 并优先调用 execute_or_solver 与 validate_solution_tool 闭环真算。"
                    + (
                        " 若为 polyomino_cover 多轮深化，可传入 extra_args='--hint-solution outputs/" + f"{slug}-best_solution.json --lns-window 12 --symmetry-break --time-limit-s {budget_s}'。"
                        if pc_low == "polyomino_cover" and cur_round >= 2 and (root / "outputs" / f"{slug}-best_solution.json").is_file()
                        else ""
                    )
                ]
                if not general_or
                else []
            ),
        ]
        if evo_enabled:
            sense = _infer_objective_sense(state, root, slug, [])
            ledger = load_ledger(root, slug, minimize=(sense != "max"), target_rounds=evo_target, max_rounds=evo_max)
            extra_lines.append(
                f"🚀 Deep 自主进化第 {cur_round}/{evo_target} 轮 (上限 {evo_max} 轮, 本轮脚本最长 {budget_s}s): "
                f"[{stage_code}] {stage_directive}"
            )
            if cur_round >= 2 and (ledger.get("rounds") or []):
                extra_lines.append(format_ledger_summary(ledger))
                inc_doc = ledger.get("incumbent") if isinstance(ledger.get("incumbent"), dict) else {}
                inc_val = inc_doc.get("objective")
                if sense == "max" and isinstance(inc_val, (int, float)) and abs(float(inc_val)) <= 1e-9:
                    extra_lines.append(
                        "🚨 警告: 上轮最大化目标仍停留在 0.0 退化平凡解！本轮必须先逐行核对题面坐标符号、航向角约定、离散网格步长与碰撞/遮蔽条件，并先用域内解析可行点验算得严格 > 0 的基线目标后，再启动局部或混合寻优。"
                    )
                if custom_solver_p.is_file():
                    extra_lines.append(
                        f"增量改进与契约锁死纪律: 当前快照已成对恢复到 outputs/{slug}-custom_solver.py 与 custom-validate.py；优先修复仍为 0.0 或未满足多主体约束的子问（用域内解析初值/瞬时运动学交点/低维分解替代盲目高维随机盒；多载体循环必须参数化 `for agent_id in allowed_agents:` 严禁硬编码单一载体 ID；同一载体在同一固定轨迹 `(heading, speed)` 下允许不同投放时刻**跨多个目标**服务，严禁强制硬绑一载体只打单目标或强填 `duration=0` 废弹凑满上限），"
                        f"R2+ 严禁调用 `execute_python_sandbox` / `run_shell` 或整文件重复 `read_file`：仅局部读取待改行后用 `edit_file` 做精确升级（**严禁在未同步更新 custom-validate.py 的情况下私自修改 solution.json 键名**，若更改字段口径必须紧接着在下一步同步更新 custom-validate.py），"
                        f"修改完毕后立刻执行 custom_solver -> custom-validate -> validate_solution_tool 全闭环。"
                    )
        try:
            from optdesk.human_steer import format_pi_steer_block, load_human_steer

            steer_doc = load_human_steer(root, slug)
            if isinstance(steer_doc, dict):
                steer_txt = format_pi_steer_block({"human_steer_pi": steer_doc.get("pi") or {}, "human_steer_applied": True}).strip()
                if steer_txt:
                    extra_lines.append(f"🧭 人工策略引导 (Human Steer · 严禁手改数值，仅调整建模/求解策略):\n{steer_txt}")
        except Exception:
            pass
        if state.get("remediation_path"):
            rem_digest = ""
            rem_file = Path(str(state.get("remediation_path")))
            if not rem_file.is_absolute():
                rem_file = root / rem_file
            if rem_file.is_file():
                try:
                    rem_digest = rem_file.read_text(encoding="utf-8", errors="replace")[:1100].strip()
                except OSError:
                    rem_digest = ""
            extra_lines.append(
                f"⚠️ 上轮独立验证器打回修复指令 (remediation_path={state.get('remediation_path')}): "
                f"{'; '.join(str(x) for x in (state.get('validator_errors') or [])[:4])}"
                + (f"\n--- 靶向修复摘要 ---\n{rem_digest}" if rem_digest else "")
            )
        if general_or:
            extra_lines.extend([
                "装备包: 三阶段物理离散规约 + 通用数学规划内核 (tools.or_kernels) 闭环协议:",
                f"  ① 严禁反复 read_file/grep_search 翻源码，严禁在 execute_python_sandbox 里跑计算或调试！务必精简代码（`custom_solver.py` ≤220行、`custom-validate.py` ≤120行），每次工具调用只写 1 个文件。**多问全覆与多目标覆盖律：若题面包含多个子问题（如 Q1..QK），`custom_solver.py` 与 `custom-validate.py` 必须逐一求解并独立验算全部子问，严禁遗漏任一子问，并在 `build_custom_envelope(..., subproblems={{...}})` 中完整记录各子问客观数值与附件交付文件；若包含多个服务对象/目标，Stage 1 必须为每个目标单独生成可达锚点候选列（严禁只围绕单一目标采样导致其余目标零覆盖）！** 对耦合多实体/多目标组合连续混合题，严禁把 >12 维变量直接塞进盲目 DE：应先 Stage 1 (NumPy 物理前向离散建列) -> Stage 2 (CP-SAT/HiGHS MILP 精确求组合骨架与上界) -> Stage 3 (`solve_multistart_polish` / 低维 `solve_box_nlp` 局部抛光)，全脚本控制在 {max(45, int(budget_s * 0.85))}s 内完成，多子问按比例分配 `time_limit_s`（所有子问 `time_limit_s` 之和 ≤ {max(30, int(budget_s * 0.65))}s）:",
                "     - `tools.or_kernels.milp_reduction`: `solve_general_milp(c, *, A_ub=None, b_ub=None, A_eq=None, b_eq=None, bounds=None, integrality=None, maximize=False, time_limit_s=30.0)` / `solve_budgeted_coverage_milp(item_coverages, *, universe_weights=None, item_costs=None, max_items=None, budget=None, cover_all=False, regime_groups=None, conflicts=())` / `solve_assignment_milp(...)`",
                "     - `tools.or_kernels.lns_hybrid`: `select_max_union_subset(intervals_by_item=None, *, target_intervals_by_item=None, target_weights=None, max_items=None, group_caps=None, regime_groups=None, conflicts=(), item_times=None, min_separation=0.0, warm_start=(), time_limit_s=30.0)` -> 返回 `{'selected', 'selected_regimes', 'union_length', 'union_by_target', 'proven_optimal'}`（原生支持多目标独立时间轴、同载体单一工况互斥 `regime_groups={carrier: {reg: (items, cap)}}` 与 `min_separation` 冷却间隔！）",
                "     - `tools.or_kernels.nlp_minlp`: `solve_box_nlp(obj_fn, bounds, *, maximize=False, constraints=(), n_lhs=96, global_method='de', popsize=12, maxiter=120, n_local_starts=5, time_limit_s=..., initial_points=())` -> 返回 `{'x', 'objective', 'feasible', 'ok'}`（键名是 `'objective'` 非 `'fun'`；**注意约束遵循 SciPy SLSQP 口径：可行域为 `c(x) >= 0`，切勿写反符号！**）；Stage 3 精修用 `solve_multistart_polish(obj_fn, bounds, initial_points, *, maximize=False, constraints=(), time_limit_s=10.0)`",
                "     - `tools.or_kernels.interval_coverage`: `canonical_time_grid(t_max, dt)` / `eval_projectile_detonation(origin_t0, speed, direction_xy, release_time, det_delay, g=9.8)` (其中 `origin_t0` 必须是载体 `t=0` 初始坐标，严禁提前加上 `v*release_time` 再传入导致双重位移!) -> 前向运动学强制保证 **`det_time == release_time + det_delay`** 与单位航向（严禁 clamp `release_time=max(0,...)` 却不更新 `det_time`!）；`sample_cylinder_surface(...)` / `eval_smoke_masking_intervals(...)` -> **通用离散与仿真一致律：solver 终算与 custom-validate 必须使用完全相同的时间/空间步长 `dt`、采样密度与固定随机种子**",
                f"     - `from tools.or_kernels.envelope_io import build_custom_envelope, write_solution_and_report` -> `env = build_custom_envelope(problem_id=..., slug=..., problem_class=..., objective=..., solver_name=..., source_script=..., validator_script=..., validation_report='outputs/{slug}-custom-validate.json', decision_payload=..., proven_optimal=False, subproblems=..., wall_time_s=...); write_solution_and_report('outputs/{slug}-solution.json', env)` -> **⚠️ `build_custom_envelope` 只返回 dict 不写磁盘，必须调用 `write_solution_and_report` 落盘！必填非空 `validation_report`（严禁传 `\"\"`）**；生成的 JSON 把 `decision_payload` 存在顶层键 **`\"solution\"`**（不是 `\"decision_payload\"`!；可选调用 `get_problem_formulation_template`）",
                f"  ② 依次写入：`outputs/{slug}-schema.json`（含 `\"objective_sense\": \"max\"|\"min\"`，仅结构不含解）-> `outputs/{slug}-custom_solver.py`（写入 `outputs/{slug}-solution.json`）-> `outputs/{slug}-custom-validate.py`；",
                f"  ③ 物理隔离校验脚本 `outputs/{slug}-custom-validate.py` **必须无命令行参数可直接运行**（读 `outputs/{slug}-solution.json`，取 `pl = env.get('solution') or {{}}` 匹配 solver 写入键名，写 `outputs/{slug}-custom-validate.json` `{{\"ok\": bool, \"objective\": float, \"checks\": [...]}}`），采用与 solver 一致的 `canonical_time_grid` 重算物理与区间并集，浮点比对请使用 `abs(a - b) <= max(1e-4, 1e-5 * abs(a))`（严禁 `1e-9` 自杀式容差，且不要在写出坐标时低精度四舍五入），严禁导入 scipy.optimize / ortools / highspy / pulp / custom_solver / nlp_minlp / lns_hybrid / milp_reduction；",
                f"  ④ 闭环运行：严禁在 `execute_python_sandbox` / `run_shell` 中试跑切片！依次调 `execute_custom_script('outputs/{slug}-custom_solver.py', timeout_sec={budget_s})` -> `execute_custom_script('outputs/{slug}-custom-validate.py', timeout_sec=60)` -> `validate_solution_tool`；校验通过后直接用 1 句话总结本轮算法假设与目标值，报错则用 `edit_file` 修补失败行。",
                "严禁: 不得宣称 proven_optimal=True 除非精确求解器返回 OPTIMAL 且 Gap=0; 不得抄写上游对话。",
            ])

        quarantined_files: list[str] = list(state.get("cosplay_quarantined") or [])
        retry_next = int(state.get("model_retry_count") or 0) + 1

        if not use_horse_race:
            if evo_enabled and cur_round >= 2 and (root / "outputs" / f"{slug}-best_solution.json").is_file():
                if canonical_sol.is_file():
                    try:
                        canonical_sol.unlink()
                    except OSError:
                        pass
            if tier == "A":
                focus = (
                    "求解模式: 精确求解 (成熟算子 exact)。使用 CP-SAT/HiGHS/NetworkX 等，"
                    "将可独立校验的解工件写入 SOLUTION_PATH="
                    + str(canonical_sol)
                    + " (schema 先行，proven_optimal 如实标记)。"
                )
            else:
                focus = (
                    "求解模式: 下界 + 搜索 (bound + search)。先求精确界/松弛下界再做启发式搜索，"
                    "将可独立校验的解工件写入 SOLUTION_PATH="
                    + str(canonical_sol)
                    + " (status=FEASIBLE 时如实报告 gap，严禁声称全局最优)。"
                )
            brief = _brief(state, root, slug, [
                "职责: 构建 schema.json、调用已注册求解器或编写受控沙箱求解脚本、产出真实解工件。",
                focus,
                "完成: 将可独立校验的解工件写入指定路径，回复仅给一句结果摘要+工件路径。",
                *extra_lines,
            ])
            text, q_files = _run_modeler_track(
                _get_role_agent("modeler", state),
                brief,
                root,
                slug,
                "modeler",
                canonical_sol,
                schema_path,
                enforce_cosplay=enforce_cosplay,
                timeout_budget_s=budget_s,
                max_rec_limit=64 if cur_round == 1 else 52,
            )
            quarantined_files.extend(q_files)
            (root / "notes" / f"{slug}-modeler.md").write_text(text, encoding="utf-8")
            ok = canonical_sol.is_file()
            return {
                "modeler_summary": text[:2000],
                "schema_path": str(schema_path) if schema_path.is_file() else str(state.get("schema_path") or ""),
                "solution_path": str(canonical_sol) if ok else "",
                "cosplay_quarantined": quarantined_files,
                "model_retry_count": retry_next,
                "model_attempts": retry_next,
                "evo_round": cur_round,
                "evo_target_rounds": evo_target,
                "evo_max_rounds": evo_max,
                "last_error": "" if ok else "modeler produced no solution artifact",
            }

        # Dual-Track Modeler Horse-Racing (Track A: Exact/Reduction vs Track B: Bound+Heuristic/Search)
        track_a_sol = root / "outputs" / f"{slug}-track_a-solution.json"
        track_b_sol = root / "outputs" / f"{slug}-track_b-solution.json"
        for stale in (track_a_sol, track_b_sol, canonical_sol):
            if stale.is_file():
                try:
                    stale.unlink()
                except OSError:
                    pass

        brief_a = _brief(state, root, slug, [
            "TRACK=track_a (双轨赛马 · 精确建模/数学规约轨 Exact / Reduction Track):",
            "职责: 构建不含解字段的纯结构化 schema.json；优先采用精确 MILP/LP/CP-SAT/SciPy-MILP 或数学规约映射到 27 求解器求解。",
            f"写入候选解工件: SOLUTION_PATH={track_a_sol} (如实标记 proven_optimal 与 solver)。",
            "完成: 仅回复一句 Track A 结果摘要与解路径。",
            *extra_lines,
        ])
        agent_a = _get_role_agent("modeler", state, override_name="or_modeler_track_a")
        text_a, q_a = _run_modeler_track(
            agent_a,
            brief_a,
            root,
            slug,
            "modeler_track_a",
            track_a_sol,
            schema_path,
            enforce_cosplay=enforce_cosplay,
        )
        quarantined_files.extend(q_a)
        if not track_a_sol.is_file() and canonical_sol.is_file():
            try:
                canonical_sol.replace(track_a_sol)
            except OSError:
                pass
        if canonical_sol.is_file():
            try:
                canonical_sol.unlink()
            except OSError:
                pass

        brief_b = _brief(state, root, slug, [
            "TRACK=track_b (双轨赛马 · 松弛界+启发式搜索/分解轨 Bound + Heuristic Track):",
            "职责: 求取松弛下界/上界，并采用独立启发式、邻域搜索、拉格朗日松弛或自定义分解算法独立求解（用于与 Track A 赛马交叉验证）。",
            f"写入候选解工件: SOLUTION_PATH={track_b_sol} (若为启发式/限时搜索，必须设置 proven_optimal=false, status='FEASIBLE')。",
            "完成: 仅回复一句 Track B 结果摘要与解路径。",
            *extra_lines,
        ])
        agent_b = _get_role_agent("modeler", state, override_name="or_modeler_track_b")
        text_b, q_b = _run_modeler_track(
            agent_b,
            brief_b,
            root,
            slug,
            "modeler_track_b",
            track_b_sol,
            schema_path,
            enforce_cosplay=enforce_cosplay,
        )
        quarantined_files.extend(q_b)
        if not track_b_sol.is_file() and canonical_sol.is_file():
            try:
                canonical_sol.replace(track_b_sol)
            except OSError:
                pass

        combined_summary = f"[Track A]\n{text_a}\n\n[Track B]\n{text_b}"
        (root / "notes" / f"{slug}-modeler.md").write_text(combined_summary, encoding="utf-8")

        first_candidate = ""
        if track_a_sol.is_file():
            first_candidate = str(track_a_sol)
        elif track_b_sol.is_file():
            first_candidate = str(track_b_sol)
        elif canonical_sol.is_file():
            first_candidate = str(canonical_sol)

        return {
            "modeler_summary": combined_summary[:2000],
            "schema_path": str(schema_path) if schema_path.is_file() else str(state.get("schema_path") or ""),
            "track_a_solution_path": str(track_a_sol) if track_a_sol.is_file() else "",
            "track_b_solution_path": str(track_b_sol) if track_b_sol.is_file() else "",
            "solution_path": first_candidate,
            "cosplay_quarantined": quarantined_files,
            "model_retry_count": retry_next,
            "model_attempts": retry_next,
            "evo_round": cur_round,
            "evo_target_rounds": evo_target,
            "evo_max_rounds": evo_max,
            "last_error": "" if first_candidate else "both dual-track modelers produced no solution artifact",
        }


    return node_modeler(state)


def record_evo_round(
    state: Mapping[str, Any],
    root: Path,
    slug: str,
    updates: dict[str, Any],
) -> dict[str, Any]:
    """Record a Deep Mode evolution round in the experiment ledger."""
    def _record_evo_round(
        state: Mapping[str, Any],
        root: Path,
        slug: str,
        updates: dict[str, Any],
    ) -> dict[str, Any]:
        from optdesk.agents.evolution_ledger import (
            MAX_SCRIPT_TIMEOUT_SEC,
            best_solution_path,
            get_stage_directive,
            ledger_path,
            normalize_target_rounds,
            record_experiment,
            round_timeout_budget,
        )

        evo_enabled = bool(state.get("deep_evolution")) or normalize_target_rounds(state.get("evo_target_rounds"), default=1) > 1
        if not evo_enabled:
            return updates
        cur_r = max(1, int(state.get("evo_round") or 1))
        t_r = normalize_target_rounds(state.get("evo_target_rounds"), default=5)
        stage_code, _ = get_stage_directive(cur_r)
        sol_p_raw = str(updates.get("solution_path") or state.get("solution_path") or "").strip()
        sol_p = Path(sol_p_raw) if sol_p_raw else (root / "outputs" / f"{slug}-solution.json")
        cdocs: list[Mapping[str, Any]] = []
        wall_t = 0.0
        if sol_p.is_file():
            try:
                cdoc = json.loads(sol_p.read_text(encoding="utf-8"))
                if isinstance(cdoc, dict):
                    cdocs.append(cdoc)
                    wall_t = float((cdoc.get("meta") or {}).get("wall_time_s") or cdoc.get("solve_time_sec") or 0.0)
            except Exception:
                pass
        sense = str(updates.get("objective_sense") or _infer_objective_sense(state, root, slug, cdocs))
        obj_v = updates.get("recomputed_objective")
        if obj_v is None:
            obj_v = updates.get("objective_value")
        obj_f = float(obj_v) if isinstance(obj_v, (int, float)) and not isinstance(obj_v, bool) else None
        val_ok = bool(updates.get("validation_ok") and obj_f is not None)
        solver_script = root / "outputs" / f"{slug}-custom_solver.py"
        val_script = root / "outputs" / f"{slug}-custom-validate.py"
        gap_raw = updates.get("optimality_gap")
        gap_f = float(gap_raw) if isinstance(gap_raw, (int, float)) and not isinstance(gap_raw, bool) else None
        rec_res = record_experiment(
            root,
            slug,
            round_idx=cur_r,
            strategy_stage=stage_code,
            hypothesis=_sanitize_hypothesis(
                updates.get("modeler_summary") or state.get("modeler_summary"),
                sol_p,
                round_idx=cur_r,
            ),
            timeout_budget_s=round_timeout_budget(cur_r, max_cap=MAX_SCRIPT_TIMEOUT_SEC),
            wall_time_s=wall_t,
            objective=obj_f,
            best_bound=None,
            gap=gap_f,
            proven_optimal=bool(updates.get("proven_optimal")),
            validation_ok=val_ok,
            minimize=(sense != "max"),
            target_rounds=t_r,
            solver_script=solver_script if solver_script.is_file() else None,
            validator_script=val_script if val_script.is_file() else None,
            solution_path=sol_p if val_ok and sol_p.is_file() else None,
            error_summary="; ".join(str(x) for x in (updates.get("validator_errors") or [])[:2]),
        )
        inc = (rec_res.get("ledger") or {}).get("incumbent") or {}
        b_sol = best_solution_path(root, slug)
        updates["evo_promoted"] = bool(rec_res.get("promoted"))
        updates["incumbent_objective"] = inc.get("objective")
        updates["incumbent_available"] = bool(b_sol.is_file())
        updates["evolution_ledger_path"] = str(ledger_path(root, slug))
        return updates


    return _record_evo_round(state, root, slug, updates)


def execute_validator_node(
    state: Mapping[str, Any],
    *,
    common: dict[str, Any],
) -> dict[str, Any]:
    """Validate single or dual-track modeler outputs and record evolution metrics."""
    _record_evo_round = record_evo_round
    def node_validator(state: Mapping[str, Any]) -> dict:
        root = _resolve_root(state)
        slug = _slug(state, root)
        (root / "outputs").mkdir(parents=True, exist_ok=True)
        (root / "notes").mkdir(parents=True, exist_ok=True)

        track_a_raw = str(state.get("track_a_solution_path") or "").strip()
        track_b_raw = str(state.get("track_b_solution_path") or "").strip()

        if not track_a_raw and not track_b_raw:
            updates = run_deterministic_validator(state)
            if updates.get("validation_ok"):
                val_src = Path(str(updates.get("validate_path") or (root / "outputs" / f"{slug}-validation.json")))
                val_alias = root / "outputs" / f"{slug}-validate.json"
                if val_src.is_file() and val_src.resolve() != val_alias.resolve():
                    try:
                        shutil.copy2(val_src, val_alias)
                    except OSError:
                        pass
                updates["lifecycle_status"] = "INDEPENDENTLY_VALIDATED"
            else:
                updates["lifecycle_status"] = "FAILED"
                updates["last_error"] = (
                    updates.get("last_error")
                    or "; ".join(updates.get("validator_errors") or [])[:400]
                    or "validation failed"
                )
            updates = _record_evo_round(state, root, slug, updates)
            return {
                k: v for k, v in updates.items()
                if k not in ("domain_audit", "validator_took_sec")
            }

        # Dual-Track Deterministic Tournament Gate
        track_defs = [
            ("track_a", "Exact / Reduction", Path(track_a_raw) if track_a_raw else root / "outputs" / f"{slug}-track_a-solution.json"),
            ("track_b", "Bound + Heuristic / Search", Path(track_b_raw) if track_b_raw else root / "outputs" / f"{slug}-track_b-solution.json"),
        ]
        cand_docs: list[Mapping[str, Any]] = []
        track_records: dict[str, dict[str, Any]] = {}
        valid_candidates: list[dict[str, Any]] = []
        canonical_validation = root / "outputs" / f"{slug}-validation.json"
        canonical_validate = root / "outputs" / f"{slug}-validate.json"
        canonical_sol = root / "outputs" / f"{slug}-solution.json"

        for tname, strategy, cpath in track_defs:
            if not cpath.is_file():
                track_records[tname] = {
                    "strategy": strategy,
                    "path": str(cpath),
                    "solver": "-",
                    "status": "MISSING",
                    "declared_objective": None,
                    "recomputed_objective": None,
                    "proven_optimal": False,
                    "validation_ok": False,
                    "tournament_result": "MISSING",
                    "errors": ["candidate solution artifact missing"],
                }
                continue

            try:
                cdoc = json.loads(cpath.read_text(encoding="utf-8"))
                if isinstance(cdoc, dict):
                    cand_docs.append(cdoc)
                else:
                    cdoc = {}
            except Exception:
                cdoc = {}

            res = run_deterministic_validator({**dict(state), "solution_path": str(cpath)})
            t_val_path = root / "outputs" / f"{slug}-{tname}-validate.json"
            if canonical_validation.is_file():
                try:
                    shutil.copy2(canonical_validation, t_val_path)
                except OSError:
                    pass

            ok = bool(res.get("validation_ok"))
            obj_cmp = res.get("recomputed_objective")
            if obj_cmp is None:
                obj_cmp = res.get("objective_value")
            is_num = isinstance(obj_cmp, (int, float)) and not isinstance(obj_cmp, bool)
            val_ok = bool(ok and is_num)

            rec = {
                "strategy": strategy,
                "path": str(cpath),
                "validate_path": str(t_val_path) if t_val_path.is_file() else "",
                "solver": str(cdoc.get("solver") or "-"),
                "status": str(cdoc.get("status") or "-"),
                "declared_objective": res.get("objective_value"),
                "recomputed_objective": res.get("recomputed_objective"),
                "proven_optimal": bool(res.get("proven_optimal")),
                "optimality_gap": res.get("optimality_gap"),
                "validation_ok": val_ok,
                "tournament_result": "PENDING" if val_ok else "DISQUALIFIED",
                "errors": list(res.get("validator_errors") or []),
                "remediation_path": str(res.get("remediation_path") or ""),
            }
            track_records[tname] = rec
            if val_ok:
                valid_candidates.append({"track": tname, "score_obj": float(obj_cmp), **rec})

        sense = _infer_objective_sense(state, root, slug, cand_docs)
        winner_rec: dict[str, Any] | None = None
        if valid_candidates:
            winner_rec = valid_candidates[0]
            for cand in valid_candidates[1:]:
                diff = cand["score_obj"] - winner_rec["score_obj"]
                better = (diff > 1e-6) if sense == "max" else (diff < -1e-6)
                tie_opt = abs(diff) <= 1e-6 and cand["proven_optimal"] and not winner_rec["proven_optimal"]
                if better or tie_opt:
                    winner_rec = cand

            wname = winner_rec["track"]
            for tname, rec in track_records.items():
                if rec["validation_ok"]:
                    rec["tournament_result"] = "WINNER" if tname == wname else "RUNNER_UP"
        else:
            wname = ""

        tournament_path = root / "notes" / f"{slug}-tournament.json"
        tournament_doc = {
            "slug": slug,
            "objective_sense": sense,
            "winner": wname or None,
            "tracks": track_records,
        }
        tournament_path.write_text(json.dumps(tournament_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

        if winner_rec is not None:
            w_sol_p = Path(winner_rec["path"])
            if w_sol_p.is_file():
                shutil.copy2(w_sol_p, canonical_sol)
            w_val_p = Path(winner_rec.get("validate_path") or "")
            if w_val_p.is_file():
                shutil.copy2(w_val_p, canonical_validate)
                shutil.copy2(w_val_p, canonical_validation)
            updates_dual = {
                "solution_path": str(canonical_sol),
                "validate_path": str(canonical_validate if canonical_validate.is_file() else canonical_validation),
                "tournament_path": str(tournament_path),
                "winning_track": wname,
                "objective_sense": sense,
                "validation_ok": True,
                "proven_optimal": bool(winner_rec["proven_optimal"]),
                "objective_value": winner_rec["declared_objective"],
                "recomputed_objective": winner_rec["recomputed_objective"],
                "optimality_gap": winner_rec["optimality_gap"],
                "validator_errors": [],
                "remediation_path": "",
                "lifecycle_status": "INDEPENDENTLY_VALIDATED",
                "last_error": "",
            }
            return _record_evo_round(state, root, slug, updates_dual)

        all_errs: list[str] = []
        rem_path = ""
        for tname in ("track_a", "track_b"):
            tr = track_records.get(tname) or {}
            if tr.get("errors"):
                all_errs.extend(f"{tname}: {e}" for e in tr["errors"][:3])
            if not rem_path and tr.get("remediation_path"):
                rem_path = str(tr["remediation_path"])
        fail_dual = {
            "tournament_path": str(tournament_path),
            "winning_track": "",
            "objective_sense": sense,
            "validation_ok": False,
            "proven_optimal": False,
            "validator_errors": all_errs,
            "remediation_path": rem_path,
            "lifecycle_status": "FAILED",
            "last_error": "; ".join(all_errs)[:400] or "all dual-track candidates failed validation",
        }
        return _record_evo_round(state, root, slug, fail_dual)


    return node_validator(state)


def execute_tier_c_focus_node(
    state: Mapping[str, Any],
    *,
    get_role_agent: Callable[..., Any],
    common: dict[str, Any],
) -> dict[str, Any]:
    """Run sequential isolated modeler sub-instances across Tier-C subproblems."""
    _get_role_agent = get_role_agent
    def node_tier_c_focus(state: Mapping[str, Any]) -> dict:
        root = _resolve_root(state)
        slug = _slug(state, root)
        subs = [str(s).strip() for s in (state.get("subproblems") or []) if str(s).strip()]
        done = [str(q) for q in (state.get("subproblem_done") or [])]
        root_out = root / "outputs"
        root_nt = root / "notes"
        root_out.mkdir(parents=True, exist_ok=True)
        root_nt.mkdir(parents=True, exist_ok=True)
        ledger_path = root_nt / f"{slug}-ledger.json"
        ledger: dict[str, Any] = {}
        if ledger_path.is_file():
            try:
                ledger = json.loads(ledger_path.read_text(encoding="utf-8")) or {}
            except Exception:
                ledger = {}

        todo = [q for q in subs if q not in done]
        failed: list[str] = []
        summaries: list[str] = []
        for q in todo:
            qpath = root_out / f"{slug}-{q}.json"
            brief = _brief(state, root, slug, [
                f"任务: 攻坚 Tier-C 第 {q} 问 (第 {done.index(q) + 1 if q in done else len(done) + 1}/{len(subs)} 批)。",
                f"跨问状态工件账本 ledger: {ledger_path}",
                f"上一批账本内容: {json.dumps(ledger, ensure_ascii=False)[:_MAX_BRIEF_LEDGER_BYTES]}",
                "要求: 继承上一批余料/初始 SOC 等状态，将本题解工件写入 SOLUTION_PATH="
                + str(qpath)
                + " 并同步更新账本；禁止回头篡改已通过子问。",
                "完成后回复: 结果摘要+本题工件路径+账本更新摘要。",
            ])
            # Fresh isolated message list per question — zero cross-question context pollution.
            try:
                text, _msgs = _invoke_with_trace(
                    _get_role_agent("modeler", state),
                    brief,
                    root,
                    slug,
                    f"tier_c_{q}",
                    wall_timeout_s=600.0,
                )
            except TimeoutError as exc:
                text = f"tier_c_{q} timeout: {exc}"
            summaries.append(text[:800])
            if not qpath.is_file():
                failed.append(q)
                ledger[q] = {"ok": False, "error": "artifact missing"}
                ledger_path.write_text(json.dumps(ledger, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                continue
            try:
                sol = json.loads(qpath.read_text(encoding="utf-8"))
            except Exception:
                sol = {}
            ok, data, _raw = validate_artifact(root, str(state.get("problem_id") or slug), qpath, root_out / f"{slug}-{q}-validation.json")
            obj = sol.get("objective")
            try:
                obj = float(obj) if obj is not None else None
            except (TypeError, ValueError):
                obj = None
            if ok:
                done.append(q)
                ledger[q] = {"ok": True, "objective": obj, "status": sol.get("status", "-")}
            else:
                failed.append(q)
                q_errs = (data.get("errors") or [])[:3]
                rem_p = ""
                try:
                    from optdesk.agents import knowledge_pack as _kp

                    rem_res = _kp.build_error_remediation_pack(
                        root,
                        f"{slug}-{q}",
                        problem_class=str(state.get("problem_class") or ""),
                        validator_errors=q_errs,
                        retry_round=int(state.get("model_retry_count") or 0) + 1,
                    )
                    rem_p = str(rem_res.get("remediation_path") or "")
                except Exception:
                    rem_p = ""
                ledger[q] = {"ok": False, "objective": obj, "errors": q_errs, "remediation_path": rem_p}
            ledger_path.write_text(json.dumps(ledger, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

        merged: dict[str, Any] = {}
        if not failed:
            objs = [ledger[q]["objective"] for q in subs if isinstance(ledger.get(q, {}).get("objective"), (int, float))]
            merged = {
                "problem_id": state.get("problem_id") or slug,
                "problem_class": state.get("problem_class") or "",
                "status": "OPTIMAL" if all(
                    str(ledger.get(q, {}).get("status", "-")).upper() == "OPTIMAL" for q in subs
                ) else "FEASIBLE",
                "objective": sum(float(o) for o in objs) if len(objs) == len(subs) else None,
                "solver": "adaptive_graph.tier_c_merge",
                "source": "collective subproblem envelopes",
                "proven_optimal": False,
                "subproblems": {q: dict(ledger[q]) for q in subs if q in ledger},
            }
            merged_path = root_out / f"{slug}-solution.json"
            merged_path.write_text(json.dumps(merged, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            try:
                from optdesk import process_memory as _pm

                _pm.auto_draft_after_validate(
                    root,
                    {
                        **dict(state),
                        "slug": slug,
                        "problem_class": str(state.get("problem_class") or "general_or"),
                        "solution_path": str(merged_path),
                        "solve_mode": "adaptive_graph.tier_c_merge",
                    },
                    gate_ok=True,
                )
            except Exception:
                pass

        last_err = ""
        if failed:
            last_err = f"tier-c subproblem(s) failed: {failed}"
        retry_next = int(state.get("model_retry_count") or 0) + 1
        return {
            "subproblem_done": done,
            "ledger_path": str(ledger_path),
            "tier_c_results": ledger,
            "modeler_summary": "\n---\n".join(summaries)[:4000],
            "solution_path": str(root_out / f"{slug}-solution.json") if merged else "",
            "objective_value": merged.get("objective"),
            "validation_ok": bool(merged),
            "lifecycle_status": "INDEPENDENTLY_VALIDATED" if merged else "FAILED",
            "model_retry_count": retry_next,
            "model_attempts": retry_next,
            "last_error": last_err,
        }


    return node_tier_c_focus(state)
