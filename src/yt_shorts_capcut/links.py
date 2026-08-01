"""Open CapCut / draft folders via clickable links."""

from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path
from urllib.parse import quote

from .paths import REPO_ROOT, SHOTS_DIR, ensure_dirs


def find_capcut_exe() -> Path | None:
    local = os.environ.get("LOCALAPPDATA", "")
    candidates = [
        Path(local) / "CapCut" / "Apps" / "CapCut.exe",
        Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "CapCut" / "CapCut.exe",
    ]
    # Prefer newest Apps\<version>\CapCut.exe if present
    apps = Path(local) / "CapCut" / "Apps"
    if apps.is_dir():
        versioned = sorted(
            apps.glob("*/CapCut.exe"),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        candidates = versioned + candidates
    for c in candidates:
        if c.is_file():
            return c
    return None


def path_to_file_url(path: str | Path) -> str:
    """Windows path → file:/// URL (clickable in many clients)."""
    p = Path(path).resolve()
    # file:///C:/Users/...
    as_posix = p.as_posix()
    if len(as_posix) >= 2 and as_posix[1] == ":":
        return "file:///" + as_posix
    return "file://" + quote(as_posix)


def launch_capcut() -> dict:
    exe = find_capcut_exe()
    if not exe:
        return {"ok": False, "error": "CapCut.exe not found"}
    subprocess.Popen([str(exe)], cwd=str(exe.parent))
    return {"ok": True, "exe": str(exe)}


def write_open_page(
    *,
    project_name: str,
    draft_path: str | Path | None,
    title: str = "Open CapCut draft",
) -> dict:
    """
    Write a local HTML launcher with Inter styling and return clickable links.
    """
    ensure_dirs()
    draft = Path(draft_path).resolve() if draft_path else None
    exe = find_capcut_exe()
    stamp = time.strftime("%Y%m%d_%H%M%S")
    page = SHOTS_DIR / f"open_{stamp}.html"
    latest = SHOTS_DIR / "open_latest.html"

    draft_url = path_to_file_url(draft) if draft and draft.exists() else ""
    page_url = path_to_file_url(page)
    exe_path = str(exe) if exe else ""

    # .bat next to page launches CapCut + opens draft folder
    bat = SHOTS_DIR / f"open_{stamp}.bat"
    bat_lines = ["@echo off"]
    if exe:
        bat_lines.append(f'start "" "{exe}"')
    if draft and draft.exists():
        bat_lines.append(f'explorer "{draft}"')
    bat_lines.append("exit")
    bat.write_text("\n".join(bat_lines) + "\n", encoding="utf-8")
    bat_url = path_to_file_url(bat)

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>{title}</title>
  <link rel="preconnect" href="https://fonts.googleapis.com" />
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
  <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500&display=swap" rel="stylesheet" />
  <style>
    * {{ box-sizing: border-box; margin: 0; padding: 0; }}
    body {{
      min-height: 100vh;
      background: #0A0A0A;
      display: flex;
      align-items: center;
      justify-content: center;
      padding: 160px;
      font-family: Inter, sans-serif;
    }}
    .panel {{
      border: 1px solid rgba(255, 255, 255, 0.1);
      padding: 24px 28px;
      max-width: 480px;
      width: 100%;
      text-align: center;
    }}
    .primary {{
      font-size: 14px;
      line-height: 1.5;
      color: #FAFAFA;
      font-weight: 500;
    }}
    .secondary {{
      margin-top: 8px;
      font-size: 12px;
      line-height: 1.45;
      color: #A1A1AA;
      font-weight: 400;
      word-break: break-all;
    }}
    a.btn {{
      display: inline-block;
      margin-top: 20px;
      padding: 10px 16px;
      border: 1px solid rgba(255, 255, 255, 0.1);
      color: #FAFAFA;
      font-size: 14px;
      text-decoration: none;
    }}
    a.btn:hover {{ border-color: rgba(255, 255, 255, 0.25); }}
    a.secondary-link {{
      display: block;
      margin-top: 12px;
      font-size: 12px;
      color: #A1A1AA;
    }}
  </style>
</head>
<body>
  <div class="panel">
    <p class="primary">{project_name}</p>
    <p class="secondary">Open CapCut, then open this project from Home (or open the draft folder).</p>
    <a class="btn" href="{bat_url}">Launch CapCut</a>
    {"<a class='secondary-link' href='" + draft_url + "'>Open draft folder</a>" if draft_url else ""}
    <p class="secondary" style="margin-top:16px">{draft if draft else ""}</p>
  </div>
</body>
</html>
"""
    page.write_text(html, encoding="utf-8")
    latest.write_text(html, encoding="utf-8")

    return {
        "project_name": project_name,
        "open_page": str(page),
        "open_page_url": page_url,
        "open_latest_url": path_to_file_url(latest),
        "launch_bat_url": bat_url,
        "draft_folder_url": draft_url or None,
        "draft_path": str(draft) if draft else None,
        "capcut_exe": exe_path or None,
    }


def attach_open_links(result: dict) -> dict:
    """Add open links onto a finalize/export result dict."""
    draft = result.get("draft") or {}
    links = write_open_page(
        project_name=str(draft.get("project_name") or "CapCut draft"),
        draft_path=draft.get("path"),
    )
    result["open"] = links
    result["open_link"] = links["open_latest_url"]
    result["hint"] = (
        f"Open this link: {links['open_latest_url']} "
        "(Launch CapCut button). Project: "
        f"{draft.get('project_name')}"
    )
    return result
