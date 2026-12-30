#!/usr/bin/env python3
"""Build script for studio.html.

Assembles modular source files from `optdesk/web/src/` into the standalone
distribution file `optdesk/web/studio.html`.
"""

import sys
from pathlib import Path

WEB_DIR = Path(__file__).resolve().parent
SRC_DIR = WEB_DIR / "src"
STUDIO_OUT_FILE = WEB_DIR / "studio.html"
OUT_FILE = STUDIO_OUT_FILE

SHARED_CSS = [SRC_DIR / "css" / "base.css"]
SHARED_JS = [SRC_DIR / "js" / "common.js", SRC_DIR / "js" / "intake.js"]

PAGES = {
    "studio": {
        "out": STUDIO_OUT_FILE,
        "title": "OptDesk 多智能体运筹优化工作台 · Studio",
        "body_class": "mode-studio",
        "css": SHARED_CSS + [
            SRC_DIR / "css" / "studio" / "layout.css",
            SRC_DIR / "css" / "studio" / "pipeline_intake.css",
            SRC_DIR / "css" / "studio" / "cards.css",
            SRC_DIR / "css" / "studio" / "viz.css",
            SRC_DIR / "css" / "studio" / "drawer.css",
        ],
        "html": [
            SRC_DIR / "html" / "header.html",
            SRC_DIR / "html" / "studio" / "shell.html",
            SRC_DIR / "html" / "studio" / "analysis.html",
            SRC_DIR / "html" / "studio" / "result.html",
            SRC_DIR / "html" / "studio" / "drawer.html",
        ],
        "js": SHARED_JS + [
            SRC_DIR / "js" / "studio" / "state.js",
            SRC_DIR / "js" / "studio" / "files.js",
            SRC_DIR / "js" / "studio" / "analyze.js",
            SRC_DIR / "js" / "studio" / "result.js",
            SRC_DIR / "js" / "studio" / "viz.js",
            SRC_DIR / "js" / "studio" / "drawer.js",
            SRC_DIR / "js" / "studio" / "boot.js",
        ],
    },
}


def _page_needs_rebuild(out_path: Path, sources: list[Path]) -> bool:
    if not out_path.is_file():
        return True
    out_mtime = out_path.stat().st_mtime
    for p in sources:
        if p.is_file() and p.stat().st_mtime >= out_mtime:
            return True
    return False


def needs_rebuild() -> bool:
    return any(
        _page_needs_rebuild(spec["out"], spec["css"] + spec["html"] + spec["js"])
        for spec in PAGES.values()
    )


def _assemble_page(spec: dict, force: bool = False) -> Path:
    out_path: Path = spec["out"]
    sources: list[Path] = spec["css"] + spec["html"] + spec["js"]
    if not force and not _page_needs_rebuild(out_path, sources):
        return out_path

    for p in sources:
        if not p.is_file():
            raise FileNotFoundError(f"Missing source file: {p}")

    css_links = "\n".join(
        f'  <link rel="stylesheet" href="/static/{p.relative_to(SRC_DIR).as_posix()}" />'
        for p in spec["css"]
    )
    html_blocks = [
        f"<!-- === {p.relative_to(WEB_DIR).as_posix()} === -->\n" + p.read_text(encoding="utf-8")
        for p in spec["html"]
    ]
    js_tags = "\n".join(
        f'  <script defer src="/static/{p.relative_to(SRC_DIR).as_posix()}"></script>'
        for p in spec["js"]
    )

    joined_html = "\n\n".join(html_blocks)

    favicon_svg = (
        "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'>"
        "<defs><linearGradient id='g' x1='2' y1='2' x2='30' y2='30' gradientUnits='userSpaceOnUse'>"
        "<stop offset='0%' stop-color='%231d4ed8'/><stop offset='100%' stop-color='%230284c7'/></linearGradient></defs>"
        "<rect x='1' y='1' width='30' height='30' rx='7.5' fill='url(%23g)'/>"
        "<path d='M8.5 21.5L11.5 10.5L22.5 8.5L23.5 19.5L14.5 23.5Z' fill='rgba(255,255,255,0.16)' stroke='%23ffffff' stroke-width='1.8' stroke-linejoin='round'/>"
        "<circle cx='22.5' cy='8.5' r='2.8' fill='%2334d399' stroke='%23ffffff' stroke-width='1.4'/>"
        "</svg>"
    )

    output = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <meta http-equiv="Content-Security-Policy" content="default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self' data:;" />
  <title>{spec["title"]}</title>
  <link rel="icon" type="image/svg+xml" href="data:image/svg+xml,{favicon_svg}" />
{css_links}
</head>
<body class="{spec["body_class"]}">

{joined_html}

{js_tags}
</body>
</html>
"""
    assert "/static/js/studio/boot.js" in output, f"Build error: boot.js script tag missing from {out_path.name}"
    out_path.write_text(output, encoding="utf-8")
    return out_path


def build(force: bool = False) -> Path:
    return _assemble_page(PAGES["studio"], force=force)


if __name__ == "__main__":
    force_build = "--force" in sys.argv
    built_studio = build(force=force_build)
    print(f"studio.html assembled successfully: {built_studio} ({built_studio.stat().st_size} bytes)")
