"""Error explanation, overall status, and next-action diagnostics for Watch snapshots."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from .events import _clip, _read_json

def _overall_status(
    *,
    has_stages: bool,
    latest: dict[str, Any] | None,
    stages: list[dict[str, Any]],
    sources_fresh: bool = False,
) -> str:
    if not has_stages:
        return "no_product_run"
    cur = latest or {}
    if cur.get("human_required") or (stages and stages[-1].get("human_required")):
        return "blocked"
    err = (cur.get("last_error") or "").strip()
    if err:
        return "fail"
    if stages and stages[-1].get("state") == "fail":
        return "fail"
    node = str(cur.get("node") or (stages[-1].get("node") if stages else ""))
    stage = str(cur.get("stage") or (stages[-1].get("stage") if stages else ""))
    if stage in {"end"} or node in {"provenance", "human_stop"}:
        return "blocked" if cur.get("human_required") else "ok"
    if sources_fresh and stage not in {"end"}:
        return "running"
    # historical complete dumps without end still "ok" if no error
    return "ok"


def _explain_error(
    *,
    last_err: str,
    node: str | None,
    stage: str | None,
    status: str,
    human: bool,
) -> dict[str, str]:
    """Human-facing Chinese explanation of machine last_error (no LLM)."""
    raw = (last_err or "").strip()
    low = raw.lower()
    node_s = str(node or "").strip()
    stage_s = str(stage or "").strip()

    node_zh = {
        "intake_ocr": "题面识别",
        "intake_parse": "题面解析",
        "orchestrate": "编排",
        "supervisor": "中心主控",
        "or_researcher": "文献研判",
        "or_modeler": "数学建模",
        "or_verifier": "独立验算",
        "or_writer": "学术论文",
        "or_reviewer": "同行评审",
        "or_verifier_writer": "验算成文",
        "or_tube_lead": "管件主控",
        "or_tube_geometry": "几何审计",
        "or_tube_q1q2": "Q1/Q2求解",
        "or_tube_q3": "Q3联合堆叠",
        "or_tube_q4": "Q4多批余料",
        "or_tube_redteam": "红队对抗验算",
        "retrieve": "检索",
        "research": "调研",
        "model": "建模",
        "gate_schema": "结构门禁",
        "solve": "求解",
        "gate_validate": "校验",
        "human_stop": "人工确认",
        "explain": "解释",
        "draft_paper": "写稿",
        "cite_pack": "引用打包",
        "review_pack": "审稿",
        "revise_or_done": "修订/完成",
        "provenance": "溯源",
        "end": "结束",
    }
    where = node_zh.get(node_s) or node_zh.get(stage_s) or (node_s or stage_s or "未知阶段")

    headline = "需要你看一下" if human else "运行出错"
    what = f"卡在「{where}」这一步。"
    why = "系统记录了一条异常信息，详情见下方日志。"
    do = "可直接点击「一键重试求解」或调整输入参数后重新运行，无需手动进入终端。"
    icon = "hand" if human else "warn"

    if "exit_code=-9" in low or "exit_code = -9" in low or "timeout after" in low:
        headline = "求解超时被中断"
        what = f"停在「{where}」，当前阶段执行超过单次时限。"
        why = "子任务或求解器运行超时，系统已安全终止该轮等待。"
        do = "可直接点击「一键重试求解」重新运行，或适当精简输入规模后重试。"
        icon = "clock"
    elif "research_gate" in low or (node_s == "research" and "subagent" in low):
        headline = "建模调研未完成"
        what = f"「{where}」未能获取完整的背景解析输出。"
        why = raw or "research_gate 失败"
        do = "可检查输入题面内容或直接点击「一键重试求解」重新分析。"
        icon = "gate"
    elif "schema" in low or "forbidden key" in low or node_s in {"gate_schema", "model"}:
        headline = "模型结构校验未通过"
        what = f"问题结构（schema）不合格，卡在「{where}」。"
        why = raw or "schema gate"
        do = "请检查题目约束与数据字段匹配关系后，点击「一键重试求解」。"
        icon = "schema"
    elif "validate" in low or node_s in {"gate_validate", "solve"}:
        headline = "求解或验算未通过"
        what = f"卡在「{where}」，数值结果未通过独立约束核验。"
        why = raw or "validate/solve"
        do = "可检查输入数据单位与约束参数后点击「一键重试求解」。"
        icon = "solve"
    elif any(k in low for k in ("cite", "claim", "r1", "r2", "whitelist", "unmapped")):
        headline = "论文引用或数值一致性校验失败"
        what = f"卡在「{where}」。"
        why = raw
        do = "可点击「一键重试求解」重新渲染与核验数值。"
        icon = "paper"
    elif "intake" in low or node_s in {"intake_ocr", "intake_parse"}:
        headline = "题面导入失败"
        what = "文件读取或格式解析未通过。"
        why = raw
        do = "请检查上传的文件格式与编码后点击「一键重试求解」。"
        icon = "intake"
    elif raw == "human_required":
        headline = "当前任务已暂停"
        what = f"停在「{where}」。"
        why = "此前运行因异常或阻塞条件停止。"
        do = "补充题面或数据文件后，直接点击「一键重试求解」即可。"
        icon = "hand"

    status_zh = {
        "ok": "正常",
        "fail": "失败",
        "blocked": "受阻",
        "running": "运行中",
        "idle": "空闲",
        "no_product_run": "尚无产品跑次",
    }.get(status, status)

    return {
        "headline": headline,
        "what": what,
        "why": why,
        "do": do,
        "where": where,
        "status_zh": status_zh,
        "icon": icon,
        "raw": raw,
    }


def _build_error_block(
    *,
    current: dict[str, Any],
    stages: list[dict[str, Any]],
    status: str,
) -> dict[str, Any]:
    """Pure-data error panel payload for Watch (no LLM)."""
    last_err = str(current.get("last_error") or "").strip()
    human = bool(current.get("human_required"))
    fail_stage: dict[str, Any] | None = None
    # Prefer last stage that carries error / fail / human
    for st in reversed(stages or []):
        st_err = str(st.get("last_error") or "").strip()
        if st_err or st.get("state") in {"fail", "blocked"} or st.get("human_required"):
            fail_stage = st
            if not last_err and st_err:
                last_err = st_err
            break
    empty_explain = {
        "headline": "",
        "what": "",
        "why": "",
        "do": "",
        "where": "",
        "status_zh": "",
        "icon": "",
        "raw": "",
    }
    if not last_err and fail_stage is None and status not in {"fail", "blocked"}:
        return {
            "has_error": False,
            "last_error": "",
            "stage_seq": None,
            "node": current.get("node"),
            "stage": current.get("stage"),
            "human_required": human,
            "status": status,
            "copy_text": "",
            "explain": empty_explain,
        }
    if not last_err and human:
        last_err = "human_required"
    if not last_err and status in {"fail", "blocked"}:
        last_err = f"status={status}"
    seq = fail_stage.get("seq") if fail_stage else current.get("error_stage_seq")
    node = (fail_stage or {}).get("node") or current.get("node")
    stage_name = (fail_stage or {}).get("stage") or current.get("stage")
    explain = _explain_error(
        last_err=last_err,
        node=str(node) if node else None,
        stage=str(stage_name) if stage_name else None,
        status=status,
        human=human,
    )
    copy_lines = [
        f"【{explain.get('headline') or '错误'}】",
        f"状态: {explain.get('status_zh') or status}",
        f"位置: {explain.get('where') or node or stage_name}",
        f"怎么了: {explain.get('what')}",
        f"为什么: {explain.get('why')}",
        f"怎么做: {explain.get('do')}",
        "",
        "—— 技术原文（排障用）——",
        f"status={status}",
        f"node={node or ''}",
        f"stage={stage_name or ''}",
        f"stage_seq={seq if seq is not None else ''}",
        f"human_required={human}",
        f"last_error={last_err}",
    ]
    return {
        "has_error": bool(last_err) or human or status in {"fail", "blocked"},
        "last_error": last_err,
        "stage_seq": seq,
        "node": node,
        "stage": stage_name,
        "human_required": human,
        "status": status,
        "copy_text": "\n".join(copy_lines),
        "explain": explain,
    }


# Product graph stages safe for --from-stage (control_plane.PREDECESSORS keys + common)
_FROM_STAGE_WHITELIST = frozenset(
    {
        "intake_ocr",
        "intake_parse",
        "orchestrate",
        "supervisor",
        "or_researcher",
        "or_modeler",
        "or_verifier",
        "or_writer",
        "or_reviewer",
        "or_verifier_writer",
        "or_tube_lead",
        "or_tube_geometry",
        "or_tube_q1q2",
        "or_tube_q3",
        "or_tube_q4",
        "or_tube_redteam",
        "retrieve",
        "research",
        "model",
        "gate_schema",
        "solve",
        "gate_validate",
        "explain",
        "draft_paper",
        "cite_pack",
        "review_pack",
        "revise_or_done",
        "provenance",
        "human_stop",
    }
)


def _detect_run_flags(workdir: Path, slug: str) -> str:
    """Optional --problem-id/--class/--solve-mode for resume CTAs (disk-only)."""
    flags = ""
    for name in (f"{slug}-schema.json", f"{slug}-solution.json"):
        p = Path(workdir) / "outputs" / name
        if not p.is_file():
            continue
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(data, dict):
            continue
        pid = str(data.get("problem_id") or "").strip()
        pc = str(data.get("problem_class") or "").strip()
        if pid:
            flags += f" --problem-id {pid}"
        if pc:
            flags += f" --problem-class {pc}"
        pc_l = pc.lower()
        pid_l = pid.lower()
        if "polyomino" in pc_l or "polyomino" in pid_l or "poly" == pc_l:
            flags += " --solve-mode polyomino"
        elif "tube" in pc_l or "tube" in pid_l:
            flags += " --solve-mode tube"
        break
    return flags


def _build_next_actions(
    *,
    slug: str,
    thread_id: str,
    workdir: Path,
    home: Path,
    current: dict[str, Any],
    stages: list[dict[str, Any]],
    status: str,
    error: dict[str, Any],
) -> list[dict[str, str]]:
    """Pure rules → actionable CLI CTAs for HUMAN/fail (no LLM, no auto-run)."""
    if not (
        error.get("has_error")
        or current.get("human_required")
        or status in {"fail", "blocked"}
    ):
        return []

    last_err = str(error.get("last_error") or current.get("last_error") or "").lower()
    node = str(error.get("node") or current.get("node") or "").lower()
    counters = current.get("counters") if isinstance(current.get("counters"), dict) else {}
    schema_repair = int(counters.get("schema_repair") or 0)
    validate_repair = int(counters.get("validate_repair") or 0)

    wd = Path(workdir).resolve()
    hm = Path(home).resolve()
    wd_flag = ""
    if wd != hm:
        wd_s = str(wd)
        if " " in wd_s:
            wd_flag = f' --workdir "{wd_s}"'
        else:
            wd_flag = f" --workdir {wd_s}"

    slug_s = slug or "run"
    tid_s = thread_id or slug_s
    run_flags = _detect_run_flags(wd, slug_s)
    # polyomino hint from slug/error even if artifacts missing
    if "polyomino" in slug_s.lower() and "--solve-mode" not in run_flags:
        run_flags += (
            " --problem-id polyomino_b_q1 --problem-class polyomino_cover"
            " --solve-mode polyomino"
        )

    def act(title: str, command: str, reason: str) -> dict[str, str]:
        return {"title": title, "command": command, "reason": reason}

    def from_stage(stage: str) -> str | None:
        st = (stage or "").strip()
        if st not in _FROM_STAGE_WHITELIST:
            return None
        return (
            f"optdesk.bat run --resume --force --slug {slug_s} --thread-id {tid_s}"
            f"{wd_flag}{run_flags} --from-stage {st}"
        )

    actions: list[dict[str, str]] = []
    seen_cmd: set[str] = set()

    def add(title: str, command: str | None, reason: str) -> None:
        if not command or command in seen_cmd:
            return
        seen_cmd.add(command)
        actions.append(act(title, command, reason))

    # 1) schema / modeler failures
    if (
        "schema" in last_err
        or "forbidden key" in last_err
        or "problem_class" in last_err
        or node in {"gate_schema", "model"}
        or schema_repair > 0
    ):
        cmd_g = from_stage("gate_schema")
        cmd_m = from_stage("model")
        if schema_repair >= 2:
            add(
                "重新建模（结构修复次数已用尽）",
                cmd_m,
                "结构字段多次不过 → 让建模节点重写 schema，再过门禁",
            )
            add("只重跑结构门禁", cmd_g, "若你已在磁盘上修好 schema.json")
        else:
            add("从结构门禁继续", cmd_g, "schema 不合格 / 还可自动修一次")
            add("从建模继续", cmd_m, "重新生成问题结构（schema）")

    # 2) validate / solve
    if (
        "validate" in last_err
        or "unknown class" in last_err
        or node in {"gate_validate", "solve"}
        or validate_repair > 0
        or "polyomino" in last_err
    ):
        add(
            "从校验继续",
            from_stage("gate_validate"),
            "重新检查求解结果是否自洽",
        )
        add(
            "从求解继续",
            from_stage("solve"),
            "重跑求解器，再用校验重算",
        )

    # 2b) research timeout / research gate — prefer model if research text likely exists
    if (
        "exit_code=-9" in last_err
        or "research_gate" in last_err
        or node == "research"
        or "timeout" in last_err
    ):
        research_p = wd / "notes" / f"{slug_s}-research.md"
        has_research = research_p.is_file() and research_p.stat().st_size > 200
        if has_research:
            add(
                "调研稿已在 → 从建模继续（推荐）",
                from_stage("model"),
                "notes 里已有调研文稿；超时多半是汇总超时，不必整段重做调研",
            )
        add(
            "加长超时后重跑调研",
            (
                f"set OPTDESK_SUBAGENT_TIMEOUT=1800&& optdesk.bat run --live --resume --force "
                f"--slug {slug_s} --thread-id {tid_s}{wd_flag}{run_flags} --from-stage research"
            ),
            "子任务多/合并慢时把 lead 时限调到 1800 秒再跑调研",
        )

    # 3) paper / cite / claim
    if any(
        k in last_err
        for k in ("cite", "claim", "r1", "r2", "paper", "numeric claim", "unmapped", "whitelist")
    ) or node in {"cite_pack", "review_pack", "draft_paper", "revise_or_done"}:
        add(
            "从引用打包继续",
            from_stage("cite_pack"),
            "引用白名单或数字主张对不上",
        )
        add(
            "从写稿继续",
            from_stage("draft_paper"),
            "只用 solution 里的数字重写草稿",
        )

    # 4) intake
    if "intake" in last_err or node in {"intake_ocr", "intake_parse"}:
        add(
            "从题面解析继续",
            from_stage("intake_parse"),
            "题面入口被挡住",
        )
        add(
            "从编排继续",
            from_stage("orchestrate"),
            "若 brief 已 OK，可跳过重新 OCR",
        )

    # 5) generic resume + always watch face
    add(
        "从断点继续整条产品链",
        f"optdesk.bat run --resume --force --slug {slug_s} --thread-id {tid_s}{wd_flag}{run_flags}",
        "接着上次检查点往下走（不会在网页里自动点）",
    )
    add(
        "只打开过程台（看脸）",
        f"optdesk.bat watch --slug {slug_s} --thread-id {tid_s}{wd_flag}",
        "只看进度，不自动开跑",
    )

    return actions[:8]
