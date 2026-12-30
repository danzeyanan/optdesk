"""Background job scheduler, LLM env detection, presets, and solve runners for Web Studio."""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from optdesk.watch_snapshot import build_problem_view

ROOT = Path(__file__).resolve().parents[2]
_STUDIO_JOBS_LOCK = threading.Lock()
_STUDIO_JOBS: dict[tuple[str, str], dict[str, Any]] = {}


def _detect_env_llm_status(home: Path, workdir: Path) -> dict[str, Any]:
    """Return non-secret availability metadata for configured .env/env LLM keys."""
    from optdesk.control_plane import is_real_llm_configured

    fluxgate_key = bool(os.environ.get("FLUXGATE_API_KEY", "").strip())
    spark_key = bool(os.environ.get("XFYUN_API_KEY", "").strip())
    deepseek_key = bool(os.environ.get("DEEPSEEK_API_KEY", "").strip())
    openai_key = bool(os.environ.get("OPENAI_API_KEY", "").strip())
    fg_model = os.environ.get("FLUXGATE_MODEL", "").strip()
    ds_model = os.environ.get("DEEPSEEK_MODEL", "").strip()
    xf_model = os.environ.get("XFYUN_MODEL", "").strip()
    generic_model = os.environ.get("OPTDESK_LLM_MODEL", "").strip()
    for env_path in (workdir / ".env", home / ".env"):
        if not env_path.is_file():
            continue
        try:
            for raw in env_path.read_text(encoding="utf-8").splitlines():
                s = raw.strip()
                if not s or s.startswith("#") or "=" not in s:
                    continue
                k, _, v = s.partition("=")
                k = k.strip()
                v = v.strip().strip("'\"")
                if not v:
                    continue
                if k == "FLUXGATE_API_KEY":
                    fluxgate_key = True
                elif k == "XFYUN_API_KEY":
                    spark_key = True
                elif k == "DEEPSEEK_API_KEY":
                    deepseek_key = True
                elif k == "OPENAI_API_KEY":
                    openai_key = True
                elif k == "FLUXGATE_MODEL" and not fg_model:
                    fg_model = v
                elif k == "DEEPSEEK_MODEL" and not ds_model:
                    ds_model = v
                elif k == "XFYUN_MODEL" and not xf_model:
                    xf_model = v
                elif k == "OPTDESK_LLM_MODEL" and not generic_model:
                    generic_model = v
        except Exception:
            pass
    env_ok = bool(fluxgate_key or spark_key or deepseek_key or openai_key or is_real_llm_configured())
    provider = (
        "fluxgate"
        if fluxgate_key
        else ("deepseek" if deepseek_key else ("spark" if spark_key else ("openai" if openai_key else "none")))
    )
    if fluxgate_key:
        default_model = fg_model or generic_model or "deepseek-flash"
    elif deepseek_key:
        default_model = ds_model or generic_model or "deepseek-flash"
    elif spark_key:
        default_model = xf_model or generic_model or "spark-x2.6"
    elif env_ok:
        default_model = generic_model or "deepseek-flash"
    else:
        default_model = "offline"
    return {
        "ok": True,
        "env_configured": env_ok,
        "provider": provider,
        "default_model": default_model,
        "fluxgate_configured": fluxgate_key,
        "spark_configured": spark_key,
        "deepseek_configured": deepseek_key,
        "openai_configured": openai_key,
    }

def _load_problem_presets() -> list[dict[str, Any]]:
    """Load golden problem presets from fixtures/intake/presets.json."""
    preset_path = ROOT / "fixtures" / "intake" / "presets.json"
    if not preset_path.is_file():
        return []
    try:
        data = json.loads(preset_path.read_text(encoding="utf-8"))
        return list(data) if isinstance(data, list) else []
    except Exception:
        return []


PROBLEM_PRESETS: list[dict[str, Any]] = _load_problem_presets()


def _pick_python(home: Path) -> str:
    for rel in (
        ".venv/Scripts/python.exe",
        ".venv/bin/python",
        ".venv-314/Scripts/python.exe",
        ".venv-314/bin/python",
    ):
        cand = home / rel
        if cand.is_file():
            return str(cand)
    return sys.executable


def _sanitize_slug(raw: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9_-]+", "-", (raw or "").strip()).strip("-")
    return s[:48] or "case-1"


def _guess_domain_info(filename_or_text: str) -> dict[str, Any]:
    """Return soft class hints only for custom text/upload.

    Per specs/problem-intake.md §2.3 & specs/architecture.md §7 #11:
    NEVER invent or bind a golden fixture problem_id (shortest_path, b-tube-cut, etc.)
    from free-form text or uploaded files.
    """
    from optdesk.studio_domain_catalog import detect_problem_class_from_text

    detected = detect_problem_class_from_text(filename_or_text or "")
    if detected == "unregistered":
        low = (filename_or_text or "").lower()
        if any(k in low for k in ("电网", "调控", "smart_grid")):
            detected = "microgrid_dispatch"
    hint_class = "unknown" if detected == "unregistered" else detected
    return {
        "domain": "unregistered",
        "problem_id": "",
        "problem_class": "unknown",
        "problem_class_hint": hint_class,
        "solve_mode": "none",
        "can_solve": False,
    }


IN_MEMORY_BENCHMARKS = {
    "ww12",
    "clsp60",
    "max_cut",
    "qubo",
    "ising",
    "number_partitioning",
    "min_cost_flow",
    "bipartite_matching",
    "multi_commodity_flow",
    "max_sharpe",
    "min_volatility",
    "portfolio_default",
    "portfolio_3asset",
    "rostering_toy",
    "shift_sched",
    "binpack_1d",
    "binpack_2d",
    "binpack_3d",
    "farmer_problem",
    "farmer",
    "microgrid_campus",
    "campus_microgrid",
}


def _has_runnable_fixture(home: Path, workdir: Path, problem_id: str, norm_class: str) -> bool:
    """True only if problem_id corresponds to a real fixture/case dataset on disk or recognized in-memory benchmark."""
    pid = (problem_id or "").strip()
    if not pid:
        return False
    if pid in IN_MEMORY_BENCHMARKS:
        return True
    if norm_class == "tube_cut" and pid in {"b-tube-cut", "tube_cut_b2026"}:
        return (home / "fixtures" / "t3" / "tube_cut_b2026").is_dir()
    pid_low = pid.lower()
    for base in (workdir, home):
        for tier in ("t3", "t2", "t1"):
            if (base / "fixtures" / tier / pid).is_dir():
                return True
        bm = base / "fixtures" / "benchmarks"
        if bm.is_dir():
            for p in bm.rglob("*"):
                if p.stem.lower() == pid_low or p.name.lower() == pid_low:
                    return True
    return False


_MODEL_PRESETS: list[dict[str, str]] = [
    {"provider": "deepseek", "model": "deepseek-flash", "label": "DeepSeek · deepseek-flash (深度推理)"},
    {"provider": "deepseek", "model": "deepseek-reasoner", "label": "DeepSeek · deepseek-reasoner (R1)"},
    {"provider": "deepseek", "model": "deepseek-chat", "label": "DeepSeek · deepseek-chat (V3)"},
    {"provider": "xfyun", "model": "spark-x2.6", "label": "讯飞星火 · spark-x2.6"},
]


def _get_model_pref(home: Path, workdir: Path | None = None) -> dict[str, Any]:
    pref_dir = (workdir or home) / "outputs"
    pref_path = pref_dir / ".model_pref.json"
    env_st = _detect_env_llm_status(home, workdir or home)
    provider = "deepseek" if env_st.get("provider") in {"deepseek", "none"} else ("xfyun" if env_st.get("provider") == "spark" else str(env_st.get("provider") or "deepseek"))
    model = (
        os.environ.get("DEEPSEEK_MODEL", "").strip()
        or os.environ.get("OPTDESK_LLM_MODEL", "").strip()
        or (str(env_st.get("default_model") or "") if env_st.get("default_model") != "offline" else "")
        or "deepseek-flash"
    )
    if pref_path.is_file():
        try:
            data = json.loads(pref_path.read_text(encoding="utf-8", errors="replace"))
            provider = str(data.get("provider") or provider).strip()
            model = str(data.get("model") or model).strip()
        except Exception:  # noqa: BLE001
            pass
    return {
        "provider": provider,
        "model": model,
        "presets": list(_MODEL_PRESETS),
        "settings_path": str(pref_path),
    }


def _set_model_pref(*, provider: str, model: str, home: Path, workdir: Path | None = None) -> dict[str, Any]:
    pref_dir = (workdir or home) / "outputs"
    pref_dir.mkdir(parents=True, exist_ok=True)
    pref_path = pref_dir / ".model_pref.json"
    payload = {
        "provider": (provider or "xfyun").strip(),
        "model": model.strip(),
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    pref_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return _get_model_pref(home=home, workdir=workdir)



def _discover_workdir_cases(workdir: Path, home: Path) -> list[dict[str, Any]]:
    slugs: set[str] = set()
    runs_dir = workdir / "runs"
    if runs_dir.is_dir():
        for d in runs_dir.iterdir():
            if d.is_dir() and not d.name.startswith("__"):
                slugs.add(d.name)
    out_dir = workdir / "outputs"
    if out_dir.is_dir():
        for p in out_dir.glob("*-intake.json"):
            slugs.add(p.name[: -len("-intake.json")])
        for p in out_dir.glob("*-solution.json"):
            slugs.add(p.name[: -len("-solution.json")])

    cases: list[dict[str, Any]] = []
    for s in sorted(slugs):
        pv = build_problem_view(workdir=workdir, home=home, slug=s)
        stages_dir = workdir / "runs" / s / "stages"
        st_count = len(list(stages_dir.glob("*.json"))) if stages_dir.is_dir() else 0
        sol = pv.get("solution_summary") or {}
        val = pv.get("validate_summary") or {}
        cases.append({
            "slug": s,
            "title": pv.get("title") or s,
            "problem_id": pv.get("problem_id") or "",
            "problem_class": pv.get("problem_class") or "",
            "has_intake": bool(pv.get("has_intake")),
            "has_problem": bool(pv.get("has_problem")),
            "has_solution": bool(sol.get("exists")),
            "solution_status": sol.get("status"),
            "objective": sol.get("objective"),
            "validate_ok": val.get("ok") if val.get("exists") else None,
            "stages_count": st_count,
            "subproblems_count": len(pv.get("subproblems") or []),
        })
    return cases


def get_studio_job(workdir: Path, slug: str) -> dict[str, Any] | None:
    key = (str(workdir.resolve()), slug)
    with _STUDIO_JOBS_LOCK:
        job = _STUDIO_JOBS.get(key)
        return dict(job) if job is not None else None


def run_studio_solve_job(
    *,
    home: Path,
    workdir: Path,
    slug: str,
    run_mode: str,
    skip_paper: bool,
    deep_rounds: int,
    MAX_DEEP_ROUNDS: int,
    detected_class: str,
    chosen_algo: str,
    chosen_model: str,
    selected_options: dict[str, Any],
    extra_prompt: str,
    live_agent_enabled: bool,
    has_solver_dataset: bool,
    can_run_solver: bool,
    can_run_single_agent: bool,
    req_to: Any,
    force_timeout: bool,
    engine_param: str,
    prof: dict[str, Any],
    body: dict[str, Any],
) -> tuple[int, dict[str, Any]]:
    """Execute a Fast Mode or Deep Mode Studio solve job and return (http_code, payload)."""
    def _run_scenario_a() -> tuple[int, dict[str, Any]]:
        conn = None
        try:
            from optdesk.agents.callbacks import (
                MultiAgentSnapshotCallback,
                SUPERVISOR_NAME,
            )
            from optdesk.control_plane import (
                _PROVIDER_DEFAULTS,
                _resolve_provider,
                build_compiled_multiagent,
                build_graph,
                default_initial,
                get_chat_model,
                open_sqlite_checkpointer,
                thread_config,
            )

            k_mode = os.environ.get("OPTDESK_KNOWLEDGE_MODE", "hybrid").strip().lower()
            if k_mode not in {"off", "seed", "hybrid"}:
                k_mode = "hybrid"

            eff_class = (
                detected_class
                if detected_class not in {"", "unknown", "unregistered", "none"}
                else ("custom_mip" if can_run_single_agent else detected_class)
            )
            eff_mode = chosen_algo or ("auto" if can_run_single_agent else "")
            initial = default_initial(
                root=workdir,
                slug=slug,
                problem_id=slug,
                problem_class=eff_class,
                solve_mode=eff_mode,
                knowledge_mode=k_mode,
                live_subagent=live_agent_enabled,
                thread_id=slug,
                is_replay=False,
                replay_authorized=False,
                run_mode=run_mode,
                skip_paper=skip_paper,
            )
            if body.get("force_live_agent"):
                initial["force_live_agent"] = True
            if chosen_model and chosen_model.lower() != "offline":
                initial["llm_model"] = chosen_model
            initial["deep_rounds"] = deep_rounds
            initial["deep_evolution"] = bool(run_mode == "deep")
            initial["evo_target_rounds"] = deep_rounds
            initial["evo_max_rounds"] = MAX_DEEP_ROUNDS

            engine_env = (engine_param or os.environ.get("OPTDESK_ENGINE", "multiagent")).strip().lower()
            use_multiagent = (run_mode != "fast") and (engine_env in ("", "multiagent"))
            snapshot_cb = MultiAgentSnapshotCallback(
                thread_id=slug, slug=slug, workdir=workdir
            )
            cfg = thread_config(slug)
            cfg["callbacks"] = [snapshot_cb]

            engine_used = "graph"
            final: Any = None
            if use_multiagent:
                engine_used = "multiagent"
                ma_outcome: dict[str, Any] = {}
                abort_event = threading.Event()

                env_to = os.environ.get("OPTDESK_MULTIAGENT_TIMEOUT")
                evo_floor = (
                    max(7200.0, float(deep_rounds) * 1600.0)
                    if (run_mode == "deep" and live_agent_enabled)
                    else (540.0 if live_agent_enabled else 180.0)
                )
                if env_to is not None and env_to.strip():
                    try:
                        ma_timeout = float(env_to.strip())
                    except (ValueError, TypeError):
                        ma_timeout = evo_floor
                elif req_to is not None:
                    try:
                        ma_timeout = float(req_to)
                    except (ValueError, TypeError):
                        ma_timeout = 3.0 if os.environ.get("PYTEST_CURRENT_TEST") else evo_floor
                    # Do not clamp live Deep Mode runs down to 3s/540s unless force_timeout or pytest
                    if (
                        live_agent_enabled
                        and not force_timeout
                        and not os.environ.get("PYTEST_CURRENT_TEST")
                        and ma_timeout < evo_floor
                    ):
                        ma_timeout = evo_floor
                else:
                    ma_timeout = 3.0 if os.environ.get("PYTEST_CURRENT_TEST") else (evo_floor if live_agent_enabled else 15.0)

                def _run_multiagent() -> None:
                    """Run compiled 4-agent Deep Mode graph; owns its HTTP client lifecycle strictly."""
                    nonlocal final
                    local_http: Any = None
                    try:
                        import httpx as _httpx
                        http_to = min(180.0, max(5.0, ma_timeout))
                        connect_to = min(8.0, http_to)
                        local_http = _httpx.Client(
                            timeout=_httpx.Timeout(timeout=http_to, connect=connect_to),
                            limits=_httpx.Limits(max_keepalive_connections=0),
                        )
                        ma_model = get_chat_model(
                            model_name=chosen_model if chosen_model else None,
                            http_client=local_http,
                        )
                        try:
                            # _invoke_with_trace already implements explicit 429 rate-limit backoff;
                            # keep SDK max_retries=1 so slow reasoning responses don't burn 5x180s.
                            ma_model.max_retries = 1
                        except Exception:
                            pass
                        from langgraph.checkpoint.memory import MemorySaver

                        app_ma = build_compiled_multiagent(
                            checkpointer=MemorySaver(), model=ma_model
                        )
                        ma_cfg = thread_config(f"{slug}-multiagent")
                        ma_cfg["callbacks"] = [snapshot_cb]
                        ma_input = dict(initial)
                        ma_input.setdefault("workdir", str(workdir))
                        ma_input.setdefault("skip_paper", bool(skip_paper))
                        _explicit_hr = body.get("enable_horse_race")
                        _env_hr = (os.environ.get("OPTDESK_HORSE_RACE") or "").strip().lower()
                        _has_fast_ds = bool((os.environ.get("DEEPSEEK_API_KEY") or "").strip())
                        if deep_rounds > 1:
                            _default_hr = bool(_env_hr in {"1", "true", "yes"})
                        else:
                            _default_hr = bool(
                                eff_class in {"", "custom_mip", "general_or", "unknown", "unregistered"}
                                and (_has_fast_ds or _env_hr in {"1", "true", "yes"})
                            )
                        ma_input.setdefault(
                            "enable_horse_race",
                            bool(_explicit_hr) if _explicit_hr is not None else _default_hr,
                        )
                        ma_input.setdefault("enforce_anti_cosplay", True)
                        if not abort_event.is_set():
                            snapshot_cb.write_stage_snapshot(SUPERVISOR_NAME, status="running")
                        res = app_ma.invoke(ma_input, ma_cfg)
                        if abort_event.is_set():
                            return

                        sol_p = workdir / "outputs" / f"{slug}-solution.json"
                        if not sol_p.is_file():
                            raise FileNotFoundError(
                                "multiagent run finished without producing "
                                f"outputs/{slug}-solution.json"
                            )
                        if abort_event.is_set():
                            return
                        final = res
                        snapshot_cb.write_stage_snapshot(SUPERVISOR_NAME, status="ok")
                        ma_outcome["ok"] = True
                    except Exception as ma_exc:  # noqa: BLE001
                        if abort_event.is_set():
                            return
                        ma_outcome["error"] = f"{type(ma_exc).__name__}: {ma_exc}"
                        try:
                            snapshot_cb.write_stage_snapshot(SUPERVISOR_NAME, status="error")
                        except Exception:
                            pass
                    finally:
                        if local_http is not None:
                            try:
                                local_http.close()
                            except Exception:
                                pass

                ma_thread = threading.Thread(target=_run_multiagent, daemon=True, name=f"ma-{slug}")
                ma_thread.start()
                ma_thread.join(ma_timeout)
                if ma_thread.is_alive():
                    # Signal abort cleanly; worker closes its own HTTP client in finally.
                    abort_event.set()
                    ma_outcome["error"] = f"TimeoutError: Multi-agent execution exceeded {ma_timeout:.1f}s budget"
                    ma_thread.join(0.2)

                if not ma_outcome.get("ok"):
                    ma_err = str(ma_outcome.get("error") or "")
                    print(f"[watch] multiagent fallback ({slug}): {ma_err}", flush=True)
                    if (
                        ("TimeoutError" in ma_err)
                        and eff_class in {
                            "",
                            "custom_mip",
                            "general_or",
                            "unknown",
                            "unregistered",
                            "nlp_minlp",
                            "interval_coverage",
                        }
                        and not os.environ.get("PYTEST_CURRENT_TEST")
                    ):
                        return (504, {"ok": False, "error": ma_err})
                    initial["multiagent_fallback"] = True
                    engine_used = "graph"
                    final = None

            if engine_used != "multiagent":
                db_file = workdir / "runs" / "optdesk.sqlite"
                db_file.parent.mkdir(parents=True, exist_ok=True)
                saver, conn = open_sqlite_checkpointer(db_file)
                default_graph_to = (
                    max(900.0, float(deep_rounds) * 900.0)
                    if (run_mode == "deep" and live_agent_enabled)
                    else ("660.0" if live_agent_enabled else "120.0")
                )
                graph_timeout = float(
                    os.environ.get("OPTDESK_GRAPH_TIMEOUT", str(default_graph_to))
                )
                from optdesk.pipeline.solve import clear_fast_cancel_event, register_fast_cancel_event

                graph_err: list[str] = []
                g_timed_out = False
                g_cancel_event = threading.Event()
                register_fast_cancel_event(slug, g_cancel_event)

                def _run_graph() -> None:
                    nonlocal final
                    try:
                        app = build_graph(checkpointer=saver)
                        final = app.invoke(initial, cfg)
                    except Exception as g_exc:  # noqa: BLE001
                        if g_cancel_event.is_set():
                            return
                        graph_err.append(f"{type(g_exc).__name__}: {g_exc}")
                    finally:
                        clear_fast_cancel_event(slug)

                g_thread = threading.Thread(target=_run_graph, daemon=True, name=f"graph-{slug}")
                g_thread.start()
                g_thread.join(graph_timeout)
                if g_thread.is_alive():
                    g_timed_out = True
                    g_cancel_event.set()
                    g_thread.join(0.5)
                    return (504, {"ok": False, "error": f"Gateway Timeout: solver execution exceeded {graph_timeout:.0f}s limit"})
                if graph_err:
                    raise RuntimeError(graph_err[0])

                try:
                    snapshot_cb.write_stage_snapshot("graph_solve", status="ok")
                except Exception:
                    pass
                engine_used = "graph"
        except Exception as exc:  # noqa: BLE001
            return (500, {"ok": False, "error": f"graph solve run failed: {exc}"})
        finally:
            if conn is not None and not locals().get("g_timed_out", False):
                try:
                    conn.close()
                except Exception:
                    pass
                conn = None

        sol_file = workdir / "outputs" / f"{slug}-solution.json"
        if not sol_file.is_file():
            b_reason = str(
                (final or {}).get("blocked_reason")
                or (final or {}).get("last_error")
                or "当前附件未提供可解析的结构化算例参数，无法生成数值方案。"
            )
            blocked_sol = {
                "status": "BLOCKED",
                "objective": None,
                "solver": "none",
                "source": "studio_solver_blocked",
                "problem_id": slug,
                "problem_class": detected_class or "unregistered",
                "slug": slug,
                "meta": {
                    "blocked": True,
                    "is_replay": False,
                    "data_source": "case",
                    "reason": b_reason,
                    "gap_list": [b_reason],
                },
            }
            sol_file.parent.mkdir(parents=True, exist_ok=True)
            sol_file.write_text(json.dumps(blocked_sol, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            return (
                200,
                {
                    "ok": True,
                    "status": "BLOCKED",
                    "slug": slug,
                    "engine": engine_used,
                    "run_mode": run_mode,
                    "skip_paper": skip_paper,
                    "paper_generated": False,
                    "paper_path": "",
                    "paper_quality": "skipped",
                    "objective": None,
                    "reason": b_reason,
                    "blocked_reason": b_reason,
                    "gap_list": [b_reason],
                    "data_source": "case",
                    "solution": blocked_sol,
                },
            )
        sol_doc = json.loads(sol_file.read_text(encoding="utf-8"))

        val_file = workdir / "outputs" / f"{slug}-validate.json"
        val_doc = {}
        if val_file.is_file():
            try:
                val_doc = json.loads(val_file.read_text(encoding="utf-8"))
            except Exception:
                pass

        obj = sol_doc.get("objective")
        tour = sol_doc.get("tour") or []
        val_ok = bool(val_doc.get("ok"))
        checks_count = len(val_doc.get("checks", []))

        proven_opt = bool(
            sol_doc.get("proven_optimal")
            or (isinstance(sol_doc.get("meta"), dict) and sol_doc.get("meta", {}).get("proven_optimal"))
            or (isinstance(val_doc.get("metrics"), dict) and val_doc.get("metrics", {}).get("proven_optimal"))
        )

        if obj is not None:
            if proven_opt:
                objective_str = f"严格最优目标值: {obj} 单位"
            else:
                objective_str = f"可行解目标值: {obj} 单位 (未证严格最优)"
        else:
            objective_str = "求解完成"

        if checks_count > 0:
            val_status = f"数理校验通过 ({checks_count} 项物理约束全量合格)" if val_ok else "数理校验存在警告"
        else:
            val_status = "数理校验通过 (基础结构与逻辑校验合格)" if val_ok else "数理校验未通过"

        domain_desc = detected_class.upper() if detected_class else "运筹优化"
        status_text = sol_doc.get("status", "OK")
        summary = {
            "headline": f"{domain_desc} 求解完成 (求解状态: {status_text})",
            "objective_str": objective_str,
            "solution_detail": f"节点访问顺序: {' -> '.join(tour)}" if tour else f"求解器输出: {sol_doc.get('solver')}",
            "validation_status": val_status,
            "proven_optimal": proven_opt,
        }

        sol_status_up = str(sol_doc.get("status") or "").strip().upper()
        if sol_status_up in {"BLOCKED", "ERROR", "INFEASIBLE"}:
            b_reason = str(
                (sol_doc.get("meta") or {}).get("reason")
                if isinstance(sol_doc.get("meta"), dict)
                else ""
            ) or str((final or {}).get("blocked_reason") or (final or {}).get("last_error") or f"求解器返回状态 {sol_status_up}")
            return (
                200,
                {
                    "ok": True,
                    "status": "BLOCKED",
                    "slug": slug,
                    "engine": engine_used,
                    "run_mode": run_mode,
                    "skip_paper": skip_paper,
                    "paper_generated": False,
                    "paper_path": "",
                    "paper_quality": "skipped",
                    "objective": None,
                    "reason": b_reason,
                    "blocked_reason": b_reason,
                    "gap_list": [b_reason],
                    "data_source": "case",
                    "solution": sol_doc,
                    "validation": val_doc,
                },
            )

        res_paper_path = "" if skip_paper else str((final or {}).get("paper_path") or "")
        paper_generated = bool((not skip_paper) and res_paper_path and Path(res_paper_path).is_file())
        res_paper_quality = (
            "skipped"
            if skip_paper
            else str((final or {}).get("paper_quality") or ("template_render" if paper_generated else "skipped"))
        )
        data_src = str((final or {}).get("data_source") or (sol_doc.get("meta") or {}).get("data_source") or "case")

        lifecycle_up = str((final or {}).get("lifecycle_status") or "").strip().upper()
        failure_report_path = str((final or {}).get("failure_report_path") or "")
        if engine_used == "multiagent" and (lifecycle_up == "FAILED" or bool(failure_report_path)):
            fail_reason = str(
                (final or {}).get("blocked_reason")
                or (final or {}).get("last_error")
                or f"multiagent fail-closed ({lifecycle_up or 'FAILED'})"
            )
            return (
                422,
                {
                    "ok": False,
                    "status": "FAILED",
                    "slug": slug,
                    "engine": engine_used,
                    "run_mode": run_mode,
                    "skip_paper": skip_paper,
                    "paper_generated": paper_generated,
                    "paper_path": res_paper_path if paper_generated else "",
                    "paper_quality": res_paper_quality,
                    "data_source": data_src,
                    "error": fail_reason,
                    "failure_report_path": failure_report_path,
                    "proven_optimal": proven_opt,
                    "objective": sol_doc.get("objective"),
                    "solution": sol_doc,
                    "validation": val_doc,
                },
            )

        return (
            200,
            {
                "ok": True,
                "status": "COMPLETED",
                "slug": slug,
                "engine": engine_used,
                "run_mode": run_mode,
                "skip_paper": skip_paper,
                "paper_generated": paper_generated,
                "paper_path": res_paper_path if paper_generated else "",
                "paper_quality": res_paper_quality,
                "data_source": data_src,
                "blocked_reason": "",
                "proven_optimal": proven_opt,
                "objective": sol_doc.get("objective"),
                "solution": sol_doc,
                "validation": val_doc,
                "plain_language_summary": summary,
            },
        )

    return _run_scenario_a()


def start_async_studio_job(
    *,
    workdir: Path,
    slug: str,
    run_mode: str,
    runner: Any,
) -> dict[str, Any]:
    """Register and launch a background Studio solve job thread."""
    async_key = (str(workdir.resolve()), slug)
    with _STUDIO_JOBS_LOCK:
        _STUDIO_JOBS[async_key] = {
            "status": "running",
            "slug": slug,
            "thread_id": slug,
            "run_mode": run_mode,
            "started_at": time.time(),
            "http_status": 202,
            "result": None,
        }

    def _bg_job() -> None:
        code, pay = runner()
        with _STUDIO_JOBS_LOCK:
            _STUDIO_JOBS[async_key] = {
                "status": "done" if (code == 200 and pay.get("ok")) else "error",
                "slug": slug,
                "thread_id": slug,
                "run_mode": run_mode,
                "finished_at": time.time(),
                "http_status": code,
                "result": pay,
            }

    threading.Thread(target=_bg_job, daemon=True, name=f"studio-job-{slug}").start()
    return {
        "ok": True,
        "async_started": True,
        "status": "RUNNING",
        "slug": slug,
        "thread_id": slug,
        "run_mode": run_mode,
    }
