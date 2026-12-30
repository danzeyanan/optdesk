#!/usr/bin/env bash
# OptDesk Unified CLI & Web Studio Launcher (Linux / macOS / WSL)
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export OPTDESK_HOME="${OPTDESK_HOME:-$SCRIPT_DIR}"
export OPTDESK_WORKDIR="${OPTDESK_WORKDIR:-$OPTDESK_HOME}"
cd "$OPTDESK_HOME"

if [[ -x "$OPTDESK_HOME/.venv-314/Scripts/python.exe" ]]; then
  PY="$OPTDESK_HOME/.venv-314/Scripts/python.exe"
elif [[ -x "$OPTDESK_HOME/.venv-314/bin/python" ]]; then
  PY="$OPTDESK_HOME/.venv-314/bin/python"
elif [[ -x "$OPTDESK_HOME/.venv/bin/python" ]]; then
  PY="$OPTDESK_HOME/.venv/bin/python"
else
  PY="${PYTHON:-python3}"
fi
export PYTHONPATH=""
export PYTHONHOME=""
export PYTHONNOUSERSITE=1
export PYTEST_DISABLE_PLUGIN_AUTOLOAD=1
export PYTHONUNBUFFERED=1
export PYTHONUTF8=1
export PYTHONIOENCODING=utf-8

run_py() {
  exec "$PY" "$@"
}

CMD="${1:-help}"
shift || true

case "$CMD" in
  help|-h|--help)
    cat <<EOF
======================================================================
  OptDesk 运筹优化与智能工作台 · 命令行主控入口
  OPTDESK_HOME    = $OPTDESK_HOME
  OPTDESK_WORKDIR = $OPTDESK_WORKDIR
======================================================================
  [1. Web Studio 与实时看板]
    ./START.sh                         一键启动 Web Studio & Live Watch (:8765)
    ./optdesk.sh studio                 启动 Web Studio 智能工作台 (:8765)
    ./optdesk.sh watch                  启动 Live Watch 服务 (--slug live-btube)
    ./optdesk.sh menu                   启动交互式控制台菜单

  [2. 核心运筹求解器]
    ./optdesk.sh tube-solve             空间异形圆管 3D 展开与四模式共切 DP 求解器
    ./optdesk.sh polyomino-solve        多联骨牌 CP-SAT 二维精确覆盖求解器
    ./optdesk.sh polyomino-q3           芯片/板材多目标排样与共边最大化求解器
    ./optdesk.sh microgrid-solve        园区光储充微电网多时段 LP 与日内滚动 MPC 求解器
    ./optdesk.sh routing-solve          最短路 / TSP / CVRP / VRPTW 车辆路径规划求解器
    ./optdesk.sh demo-m0                运行 M0 最短路端到端基准演示

  [3. 独立验证器与系统诊断]
    ./optdesk.sh validate               独立物理与数学重算验证器 (Numbers Truth)
    ./optdesk.sh doctor                 运行 Python 环境、求解器与工作台健康检查
    ./optdesk.sh setup                  初始化虚拟环境、释放演示种子并运行 doctor
    ./optdesk.sh knowledge-sync         同步本地词法知识库 (BM25 + FTS5 双语词法)
    ./optdesk.sh test                   运行核心单元测试套件 (pytest tools/)
======================================================================
EOF
    ;;
  env)
    echo "OPTDESK_HOME=$OPTDESK_HOME"
    echo "OPTDESK_WORKDIR=$OPTDESK_WORKDIR"
    echo "PY=$PY"
    ;;
  studio|web)
    exec "$OPTDESK_HOME/START.sh" "$@"
    ;;
  face)
    if [[ $# -eq 0 ]]; then
      run_py scripts/optdesk_watch.py --slug live-btube --thread-id live-btube --host "${OPTDESK_HOST:-127.0.0.1}" --port 8765
    else
      run_py scripts/optdesk_watch.py "$@"
    fi
    ;;
  watch)
    if [[ $# -eq 0 ]]; then
      run_py scripts/optdesk_watch.py --slug live-btube --thread-id live-btube --host "${OPTDESK_HOST:-127.0.0.1}" --port 8765
    else
      run_py scripts/optdesk_watch.py "$@"
    fi
    ;;
  watch-run)
    run_py scripts/optdesk_watch_run.py "$@"
    ;;
  menu)
    run_py scripts/optdesk_menu.py "$@"
    ;;
  setup|bootstrap)
    run_py scripts/bootstrap_optdesk.py "$@"
    ;;
  doctor)
    run_py scripts/optdesk_doctor.py "$@"
    ;;
  demo-seed|seed)
    run_py scripts/install_demo_seed.py "$@"
    ;;
  tube-solve|tube)
    run_py scripts/b_tube_solve.py "$@"
    ;;
  polyomino-solve|polyomino)
    run_py tools/solve_polyomino.py "$@"
    ;;
  polyomino-q3)
    run_py tools/solve_polyomino_q3.py "$@"
    ;;
  microgrid-solve|microgrid)
    run_py tools/solve_microgrid.py "$@"
    ;;
  routing-solve|routing)
    run_py tools/solve_ortools.py "$@"
    ;;
  demo-m0|m0-demo|m0)
    run_py scripts/optdesk_demo_m0.py "$@"
    ;;
  validate)
    run_py tools/validate_solution.py "$@"
    ;;
  run)
    run_py optdesk/run_optdesk.py run "$@"
    ;;
  run-full)
    run_py optdesk/run_optdesk.py run --auto-intake --fresh "$@"
    ;;
  resume)
    run_py optdesk/run_optdesk.py run --resume "$@"
    ;;
  intake)
    run_py optdesk/run_optdesk.py intake "$@"
    ;;
  intake-auto)
    run_py scripts/optdesk_intake_auto.py "$@"
    ;;
  status)
    run_py optdesk/run_optdesk.py status "$@"
    ;;
  list)
    run_py optdesk/run_optdesk.py list "$@"
    ;;
  gui-demo)
    run_py optdesk/run_optdesk.py run --fresh --auto-intake --no-live-subagent --workdir "$OPTDESK_WORKDIR" --slug gui-demo --thread-id gui-demo --problem-id shortest_path --solve-mode mock --intake-in "$OPTDESK_HOME/fixtures/intake/ok/source.txt"
    ;;
  paper)
    run_py scripts/optdesk_paper.py "$@"
    ;;
  knowledge-sync|knowledge-rebuild)
    echo "[OptDesk] $CMD = allowlist export --clear-exports + ingest --clear"
    "$PY" scripts/export_agent_knowledge_corpus.py --clear-exports
    run_py -m knowledge_svc.ingest --clear "$@"
    ;;
  knowledge-export)
    run_py scripts/export_agent_knowledge_corpus.py "$@"
    ;;
  knowledge-ingest)
    if [[ $# -eq 0 ]]; then
      run_py -m knowledge_svc.ingest --clear
    else
      run_py -m knowledge_svc.ingest "$@"
    fi
    ;;
  knowledge-retrieve)
    run_py -m knowledge_svc.retrieve "$@"
    ;;
  knowledge-smoke)
    run_py scripts/knowledge_smoke.py "$@"
    ;;
  knowledge-eval)
    run_py scripts/knowledge_eval.py "$@"
    ;;
  promote-run)
    run_py scripts/promote_run_to_skill.py "$@"
    ;;
  memory-search)
    run_py -m optdesk.process_memory search "$@"
    ;;
  memory-record)
    run_py -m optdesk.process_memory record "$@"
    ;;
  memory-list)
    run_py -m optdesk.process_memory list "$@"
    ;;
  tools-list)
    run_py -m optdesk.tool_catalog "$@"
    ;;
  mcp)
    echo "[OptDesk] MCP stdio: $PY -m optdesk.mcp_server"
    run_py -m optdesk.mcp_server
    ;;
  pack-release)
    run_py scripts/pack_release.py "$@"
    ;;
  test|pytest)
    if compgen -G "$OPTDESK_HOME/tools/test_*.py" >/dev/null; then
      run_py -m pytest tools/ -q -p no:langsmith "$@"
    else
      echo "[OptDesk] Local pytest suites (tools/test_*.py) are not included in this repository."
      echo "          Run: ./optdesk.sh bench   or   ./optdesk.sh doctor"
    fi
    ;;
  tube-benchmark)
    run_py eval_or_bench/run_tube_synthetic_benchmark.py "$@"
    ;;
  bench)
    "$PY" eval_or_bench/contract_probe.py
    run_py eval_or_bench/run_full_benchmark.py
    ;;
  vrp-baseline)
    run_py eval_or_bench/run_cvrp_baseline.py "$@"
    ;;
  *)
    echo "unknown command: $CMD" >&2
    exit 2
    ;;
esac
