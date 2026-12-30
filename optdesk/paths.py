"""Resolve OptDesk install home vs case workdir (relocatable installs).

## Path contract (M1 Part 1)

| Symbol | Env | Meaning |
|--------|-----|---------|
| **home** (`optdesk_home`) | `OPTDESK_HOME` | Install root: package, `tools/`, `fixtures/` |
| **workdir** (`optdesk_workdir`) | `OPTDESK_WORKDIR` | Case data root: `outputs/`, `notes/`, `papers/`, `runs/` |

Defaults: both resolve to the directory that contains the `optdesk` package
when env is unset (single-tree developer layout).

**Rules:**

1. Artifact writers and Watch L0 must use **workdir**, never assume cwd.
2. Fixture packs and `tools/*.py` adapters resolve from **home** (and may
   fall back to workdir only if a copy exists there).
3. Call `apply_workdir(...)` at process entry so `OPTDESK_WORKDIR` and
   layout dirs stay aligned with CLI `--workdir` / `--root`.
4. Runtime artifacts (`notes/`, `outputs/`, `papers/`, `runs/`, `outputs/.agents/<slug>/`) live under workdir; install assets stay under home.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

# Package lives at <home>/optdesk/paths.py → parents[1] == install root
_DEFAULT_HOME = Path(__file__).resolve().parents[1]

# Git-bash / MSYS often mangles Windows paths into:
#   /c/Users/...  or  C:\c\Users\...  (double drive)
_MSYS_POSIX = re.compile(r"^[/\\]([A-Za-z])[/\\](.*)$")
_DOUBLE_DRIVE = re.compile(
    r"^([A-Za-z]:)[/\\]+[A-Za-z][/\\]+((?:Users|users|home)[/\\].+)$"
)


def normalize_fs_path(path: Path | str) -> Path:
    """Normalize user/CLI paths from cmd, PowerShell, or git-bash/MSYS.

    Fixes the common agent footgun where bash passes ``/c/Users/...`` and the
    Windows process ends up writing under ``C:\\c\\Users\\...``.
    """
    s = str(path).strip().strip('"').strip("'")
    if not s:
        return Path(s)
    s = s.replace("/", "\\") if "\\" in s or re.match(r"^[A-Za-z]:", s) else s
    # Prefer explicit POSIX-MSYS form first: /c/Users/foo or \c\Users\foo
    m = _MSYS_POSIX.match(s.replace("\\", "/"))
    if m and not re.match(r"^[A-Za-z]:", s):
        drive, rest = m.group(1).upper(), m.group(2).replace("/", "\\")
        s = f"{drive}:\\{rest}"
    else:
        # C:\c\Users\... → C:\Users\...
        m2 = _DOUBLE_DRIVE.match(s.replace("/", "\\"))
        if m2:
            s = f"{m2.group(1)}\\{m2.group(2).replace('/', chr(92))}"
    return Path(s)


def _resolve_user_path(raw: str | Path) -> Path:
    return normalize_fs_path(raw).expanduser().resolve()

# Relative dirs that must exist under a case workdir
ARTIFACT_DIR_RELS: tuple[str, ...] = (
    "outputs",
    "notes",
    "papers",
    "runs",
    "outputs/.plans",
    "outputs/.drafts",
    "outputs/.agents",
)


def optdesk_home() -> Path:
    """Install root: env OPTDESK_HOME, else directory containing this package."""
    raw = (os.environ.get("OPTDESK_HOME") or "").strip().strip('"')
    if raw:
        return _resolve_user_path(raw)
    return _DEFAULT_HOME


def optdesk_workdir() -> Path:
    """Case data directory (notes, outputs, papers, runs). Defaults to home."""
    raw = (os.environ.get("OPTDESK_WORKDIR") or "").strip().strip('"')
    if raw:
        return _resolve_user_path(raw)
    return optdesk_home()


def resolve_workdir(path: Path | str | None = None) -> Path:
    """Resolve an explicit path or fall back to ``optdesk_workdir()``."""
    if path is None:
        return optdesk_workdir()
    s = str(path).strip().strip('"').strip("'")
    if not s:
        return optdesk_workdir()
    return _resolve_user_path(s)


def ensure_workdir_layout(workdir: Path | None = None) -> Path:
    """Create standard artifact subdirs under workdir; return resolved workdir."""
    wd = resolve_workdir(workdir)
    for rel in ARTIFACT_DIR_RELS:
        (wd / rel).mkdir(parents=True, exist_ok=True)
    return wd


def apply_workdir(path: Path | str | None = None) -> Path:
    """Set ``OPTDESK_WORKDIR`` env, ensure layout, return resolved workdir.

    Call once at CLI entry (run / watch / watch-run) so child code and
    ``build_snapshot`` see the same case directory.
    """
    wd = resolve_workdir(path)
    os.environ["OPTDESK_WORKDIR"] = str(wd)
    return ensure_workdir_layout(wd)


def install_tools_dir(home: Path | None = None) -> Path:
    """``<home>/tools`` — adapter scripts and gates."""
    return (home or optdesk_home()) / "tools"


def resolve_tools_dir(root: Path | None = None, home: Path | None = None) -> Path:
    """Prefer ``root/tools`` if present, else install home tools."""
    home_p = home or optdesk_home()
    if root is not None:
        cand = Path(root) / "tools"
        if cand.is_dir():
            return cand
    return install_tools_dir(home_p)


def fixture_search_roots(
    root: Path | None = None, home: Path | None = None
) -> list[Path]:
    """Ordered unique roots to search for ``fixtures/t*/<problem_id>``."""
    home_p = (home or optdesk_home()).resolve()
    wd = (root or resolve_workdir()).resolve()
    out: list[Path] = []
    for p in (wd, home_p):
        if p is None:
            continue
        rp = Path(p).resolve()
        if rp not in out:
            out.append(rp)
    return out


def case_agents_dir(workdir: Path | None = None, slug: str = "") -> Path:
    """Per-case trace logs: ``workdir/outputs/.agents/<slug>``."""
    wd = resolve_workdir(workdir)
    base = wd / "outputs" / ".agents"
    return base / slug if slug else base

