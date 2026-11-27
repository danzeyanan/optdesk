"""Environment loading and retrieval profile helpers for knowledge_svc."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]

_ENV_LOADED: dict[Path, dict[str, str]] = {}


def _resolve_env_path(path: Path | str | None = None) -> Path:
    if path is None:
        return (ROOT / ".env").resolve()
    p = Path(path)
    if p.is_file() or p.name.startswith(".env"):
        return p.resolve()
    return (p / ".env").resolve()


def _parse_dotenv_lines(text: str) -> dict[str, str]:
    parsed: dict[str, str] = {}
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].strip()
        if "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip()
        if not key:
            continue
        if len(val) >= 2 and val[0] == val[-1] and val[0] in ('"', "'"):
            val = val[1:-1]
        parsed[key] = val
    return parsed


def load_dotenv(env_path: Path | str | None = None) -> dict[str, str]:
    """Load key=value pairs from .env once per resolved path without overwriting env."""
    target = _resolve_env_path(env_path)
    if target in _ENV_LOADED:
        return dict(_ENV_LOADED[target])

    loaded: dict[str, str] = {}
    if target.is_file():
        try:
            loaded = _parse_dotenv_lines(target.read_text(encoding="utf-8"))
        except OSError:
            loaded = {}
        for k, v in loaded.items():
            os.environ.setdefault(k, v)
    _ENV_LOADED[target] = loaded
    return dict(loaded)


load_env = load_dotenv


def resolve_knowledge_profile(requested: str | None = None) -> tuple[str, dict[str, Any]]:
    """Return active knowledge retrieval profile metadata."""
    req = (requested or os.environ.get("OPTDESK_KNOWLEDGE_PROFILE") or "").strip().lower()
    return "lexical", {"requested": req, "resolved": "lexical"}
