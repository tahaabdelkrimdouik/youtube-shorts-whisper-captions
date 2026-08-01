"""MCP server: prompt → one best shot → shots/ library."""

from __future__ import annotations

import json
import logging
from typing import Any

from fastmcp import FastMCP

from .defaults import BEST_SHOT_MAX_S, BEST_SHOT_MIN_S, BEST_SHOTS_COUNT
from .pipeline import (
    prepare_best_shots,
    prepare_shot_for_prompt,
    youtube_find_viral,
    youtube_prepare,
    youtube_to_capcut_shorts,
)
from .finalize import finalize_ready_video
from .links import launch_capcut, write_open_page, path_to_file_url, find_capcut_exe
from .paths import list_ready_mp4s
from capcut_mcp.draft_manager import DraftManager
from capcut_mcp.config import get_drafts_folder

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
)
logger = logging.getLogger("yt_shorts_capcut")

mcp = FastMCP(
    "YouTube Shorts → CapCut",
    instructions=(
        "Two-stage CapCut multisystem helper. "
        "Stage 1: YouTube URL + prompt → one best MP4 in shots/. "
        "Stage 2 (after friend drops finished MP4 in shots/ready/): "
        "finalize_ready_video_tool creates a CapCut draft and adds fitted captions "
        "unless the prompt disables/overrides caption style."
    ),
)


def _pretty(data: Any) -> str:
    return json.dumps(data, indent=2, ensure_ascii=False)


@mcp.tool()
def prepare_shot_for_prompt_tool(
    url: str,
    prompt: str,
    subject: str = "",
) -> str:
    """
    Stage 1: find ONE best shot for a prompt and save it as MP4 under shots/.

    Args:
        url: YouTube URL.
        prompt: What kind of shot you want.
        subject: Optional folder name under shots/.

    Your friend later takes this (or their edited version) and drops the finished
    file into shots/ready/ for stage 2.
    """
    try:
        result = prepare_shot_for_prompt(
            url,
            prompt,
            subject=subject.strip() or None,
        )
        return _pretty(result)
    except Exception as e:
        return f"❌ prepare_shot_for_prompt failed: {e}"


@mcp.tool()
def list_ready_videos_tool() -> str:
    """List MP4 files waiting in shots/ready/ (friend handoff drop zone)."""
    try:
        files = list_ready_mp4s()
        if not files:
            return "No ready videos. Drop finished MP4s into shots/ready/"
        return _pretty([{"name": p.name, "path": str(p), "mtime": p.stat().st_mtime} for p in files])
    except Exception as e:
        return f"❌ list_ready_videos failed: {e}"


@mcp.tool()
def finalize_ready_video_tool(
    path_or_name: str = "",
    prompt: str = "",
    project_name: str = "",
) -> str:
    """
    Stage 2: take friend's finished MP4 from shots/ready/, make a CapCut draft,
    and add an auto transcript/captions fitted to the video.

    Returns an open_link you can click to launch CapCut.

    Args:
        path_or_name: Filename in shots/ready/, full path, or empty = newest ready MP4.
        prompt: Optional caption specs. Empty = Inter #FAFAFA defaults.
        project_name: Optional CapCut project name.
    """
    try:
        result = finalize_ready_video(
            path_or_name.strip() or None,
            prompt=prompt,
            project_name=project_name.strip() or None,
        )
        return _pretty(result)
    except Exception as e:
        return f"❌ finalize_ready_video failed: {e}"


@mcp.tool()
def open_capcut_draft_tool(project_name: str = "") -> str:
    """
    Give a clickable link to open CapCut + the draft folder.

    Args:
        project_name: CapCut project name. Empty = most recently modified draft.
    """
    try:
        mgr = DraftManager(get_drafts_folder())
        projects = mgr.list_projects()
        if not projects:
            return "❌ No CapCut projects found."
        target = None
        if project_name.strip():
            for p in projects:
                if p["name"] == project_name or project_name.lower() in p["name"].lower():
                    target = p
                    break
            if not target:
                return f"❌ Project not found: {project_name}"
        else:
            target = max(projects, key=lambda p: p.get("last_modified") or 0)

        links = write_open_page(
            project_name=target["name"],
            draft_path=target["path"],
        )
        launched = launch_capcut()
        links["capcut_launched"] = launched
        return _pretty(links)
    except Exception as e:
        return f"❌ open_capcut_draft failed: {e}"


@mcp.tool()
def prepare_best_shots_tool(url: str, prompt: str = "") -> str:
    """
    If prompt is provided: same as prepare_shot_for_prompt_tool (one shot → shots/).
    If prompt is empty: legacy path creating CapCut drafts from engagement ranking.
    """
    try:
        result = prepare_best_shots(url, prompt=prompt)
        return _pretty(result)
    except Exception as e:
        return f"❌ prepare_best_shots failed: {e}"


@mcp.tool()
def youtube_prepare_tool(url: str) -> str:
    """Download a YouTube video (≤1080p) and auto-captions."""
    try:
        return _pretty(youtube_prepare(url))
    except Exception as e:
        return f"❌ youtube_prepare failed: {e}"


@mcp.tool()
def youtube_find_viral_tool(
    url_or_id: str,
    prompt: str = "",
    num_clips: int = BEST_SHOTS_COUNT,
    min_s: float = BEST_SHOT_MIN_S,
    max_s: float = BEST_SHOT_MAX_S,
) -> str:
    """
    Rank shot candidates. With a prompt, returns the single best match.
    Without a prompt, returns top engaging windows.
    """
    try:
        return _pretty(
            youtube_find_viral(
                url_or_id,
                num_clips=num_clips,
                min_s=min_s,
                max_s=max_s,
                prompt=prompt,
            )
        )
    except Exception as e:
        return f"❌ youtube_find_viral failed: {e}"


@mcp.tool()
def youtube_to_capcut_shorts_tool(
    url_or_id: str,
    num_clips: int = BEST_SHOTS_COUNT,
    min_s: float = BEST_SHOT_MIN_S,
    max_s: float = BEST_SHOT_MAX_S,
    prompt: str = "",
    clips_json: str = "",
) -> str:
    """Legacy: write CapCut drafts for selected/found shots."""
    try:
        clips = None
        if clips_json.strip():
            clips = json.loads(clips_json)
            if not isinstance(clips, list):
                return "❌ clips_json must be a JSON array"
        return _pretty(
            youtube_to_capcut_shorts(
                url_or_id,
                clips=clips,
                num_clips=num_clips,
                min_s=min_s,
                max_s=max_s,
                prompt=prompt,
            )
        )
    except Exception as e:
        return f"❌ youtube_to_capcut_shorts failed: {e}"


def main() -> None:
    logger.info("Starting prompt → shots library MCP")
    mcp.run()


if __name__ == "__main__":
    main()
