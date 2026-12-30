# Installation & Deployment

Current version: `1.1.2` (see [`../VERSION`](../VERSION)). No Node.js or npm runtime is required.

## Requirements

| Component | Minimum | Recommended |
| :--- | :--- | :--- |
| OS | Windows 10+ / Linux / macOS | Windows 11 / Ubuntu 22.04+ (WSL2) |
| Python | 3.11 | 3.12 - 3.14 (`.venv`) |
| Disk | 1.0 GB | 2.0 GB+ |
| LLM API Key | Optional (not required for offline solving) | FluxGate, DeepSeek, or iFlytek Spark |

## Source Setup

```bash
git clone https://github.com/danzeyanan/optdesk.git
cd optdesk

python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate

# Core runtime (LangGraph, HiGHS, OR-Tools, SciPy, NetworkX, pandas, PDF/DOCX/XLSX intake)
pip install -r requirements.txt

# Optional extended solvers (PyVRP, PyJobShop, ALNS, QUBO, Nashpy), plotting, and image OCR
pip install -r requirements-optional.txt

# Configure optional LLM keys
cp .env.example .env

# Run environment diagnostics
python scripts/optdesk_doctor.py

# Start Web Studio & Watch drawer (http://127.0.0.1:8765)
./START.sh                         # Windows: START.bat
```

## Release Package (Windows PowerShell)

```powershell
irm https://github.com/danzeyanan/optdesk/releases/download/v1.1.2/install.ps1 | iex
cd "$env:LOCALAPPDATA\Programs\optdesk"
.\START.bat
```

## Building Release Archives (Maintainers)

```bash
python scripts/pack_release.py --platform win-x64
python scripts/pack_release.py --platform linux-x64
```

Archives and `SHA256SUMS` are written to `dist/` (gitignored).

## Troubleshooting

| Symptom | Fix |
| :--- | :--- |
| Native wheel/compiler error | Install Visual C++ Build Tools (Windows) or `build-essential` (Linux/WSL) |
| Missing frontend assets | Run `python optdesk/web/build.py --force` |
| Port 8765 already in use | Pass an alternate port: `./START.sh 8080` or `START.bat 8080` |
| Offline run calls an LLM | Set `OPTDESK_LIVE_SUBAGENT=0` |
