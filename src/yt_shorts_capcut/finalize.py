"""Finalize friend's ready MP4: CapCut draft + native, editable karaoke captions."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from capcut_mcp.config import CANVAS_PRESETS, get_drafts_folder
from capcut_mcp.draft_manager import DraftManager

from .caption import (
    apply_caption_material_style,
    build_caption_animation,
    build_words_payload,
    find_premium_caption_font,
    fit_karaoke_captions,
    parse_caption_prompt,
    transcribe_words,
)
from .capcut_export import _ffprobe_duration_us, _safe_project_name
from .links import attach_open_links, launch_capcut
from .paths import READY_DIR, ensure_dirs, resolve_ready_video


def finalize_ready_video(
    path_or_name: str | None = None,
    *,
    prompt: str = "",
    project_name: str | None = None,
) -> dict[str, Any]:
    """
    Friend handoff stage:
      MP4 in shots/ready/
      → CapCut 9:16 draft
      → native, fully editable karaoke captions (2–5 words, yellow active
        word, pop between phrases, premium bold font)

    Captions are real CapCut text materials/clips — clickable, retypeable,
    recolorable, resizable, and re-timeable in the CapCut UI — not burned
    into the video. See apply_caption_material_style() in caption.py for
    why `content` must stay a minimal `{"text": ...}` envelope (the earlier
    "shows raw JSON on screen" bug came from embedding a `styles` array
    there).
    """
    ensure_dirs()
    video = resolve_ready_video(path_or_name)
    style = parse_caption_prompt(prompt)
    font_info = find_premium_caption_font()

    stamp = time.strftime("%m%d_%H%M")
    base_name = project_name or f"final {stamp} {_safe_project_name(video.stem, 28)}"
    name = _safe_project_name(base_name)

    mgr = DraftManager(get_drafts_folder())
    existing = {p["name"] for p in mgr.list_projects()}
    base = name
    n = 2
    while name in existing:
        name = f"{base} {n}"
        n += 1

    preset = CANVAS_PRESETS["tiktok"]
    draft = mgr.create_project(
        name=name,
        width=preset["width"],
        height=preset["height"],
        fps=30.0,
        ratio=preset["ratio"],
    )

    duration_us = _ffprobe_duration_us(str(video))
    video_track = mgr.get_or_create_track(draft, "video", 0)
    mat = mgr.add_video_material(
        draft,
        str(video.resolve()),
        duration_us,
        width=preset["width"],
        height=preset["height"],
    )
    speed_mat = mgr.add_speed_material(draft, speed=1.0)
    clip = mgr.create_clip(
        material_id=mat.id,
        clip_type="video",
        source_start_us=0,
        source_duration_us=duration_us,
        target_start_us=0,
        target_duration_us=duration_us,
        extra_material_refs=[speed_mat.id],
    )
    video_track.segments.append(clip)

    captions: list[dict[str, Any]] = []
    words_count = 0
    if style.enabled:
        words = transcribe_words(video)
        words_count = len(words)
        captions = fit_karaoke_captions(words, style=style)
        if captions:
            text_track = mgr.get_or_create_track(draft, "text", 0)
            for sub in captions:
                text = (sub.get("text") or "").strip()
                if not text:
                    continue
                start_ms = float(sub["start_ms"])
                end_ms = float(sub["end_ms"])
                if end_ms <= start_ms:
                    end_ms = start_ms + 120
                tmat = mgr.add_text_material(
                    draft, text, style.font_size, style.color
                )
                rel_words = sub.get("words") or []
                words_payload = build_words_payload(
                    [
                        (w["text"], int(w["start_ms"]) * 1000, int(w["end_ms"]) * 1000)
                        for w in rel_words
                    ]
                ) if rel_words else None
                apply_caption_material_style(
                    tmat,
                    style,
                    text=text,
                    content_json=sub.get("content_json"),
                    words_payload=words_payload,
                )
                start_us = int(start_ms * 1000)
                dur_us = int((end_ms - start_ms) * 1000)
                extra_refs: list[str] = []
                anim = build_caption_animation(
                    dur_us,
                    style,
                    phrase_start=bool(sub.get("phrase_start")),
                )
                if anim is not None:
                    draft.materials.material_animations.append(anim)
                    extra_refs.append(anim["id"])
                tclip = mgr.create_clip(
                    material_id=tmat.id,
                    clip_type="text",
                    source_start_us=0,
                    source_duration_us=dur_us,
                    target_start_us=start_us,
                    target_duration_us=dur_us,
                    extra_material_refs=extra_refs or None,
                )
                tclip.clip = {
                    "alpha": 1.0,
                    "flip": {"horizontal": False, "vertical": False},
                    "rotation": 0.0,
                    "scale": {"x": 1.0, "y": 1.0},
                    "transform": {"x": 0.0, "y": float(style.y)},
                }
                tclip.responsive_layout = {
                    "enable": False,
                    "horizontal_pos_layout": 0,
                    "size_layout": 0,
                    "target_follow": "",
                    "vertical_pos_layout": 0,
                }
                text_track.segments.append(tclip)

    mgr.recalculate_duration(draft)
    folder = mgr.get_project_folder(name)
    if folder is None:
        for entry in mgr.drafts_folder.iterdir():
            if not entry.is_dir():
                continue
            dc = entry / "draft_content.json"
            if not dc.exists():
                continue
            try:
                data = json.loads(dc.read_text(encoding="utf-8"))
                if data.get("id") == draft.id:
                    folder = entry
                    break
            except (OSError, json.JSONDecodeError):
                continue
    folder_name = folder.name if folder else name
    mgr.save_draft(folder_name, draft)

    result = {
        "goal": "finalize_ready_karaoke_captions",
        "ready_video": str(video.resolve()),
        "ready_folder": str(READY_DIR.resolve()),
        "prompt": prompt,
        "caption_engine": "capcut_native_editable_text",
        "caption_style": style.to_dict(),
        "font": font_info,
        "words_transcribed": words_count,
        "caption_steps": len(captions),
        "captions_added": len(captions),
        "draft": {
            "project_name": name,
            "folder_name": folder_name,
            "path": str(folder) if folder else None,
            "duration_s": duration_us / 1_000_000,
            "canvas": f"{preset['width']}x{preset['height']}",
        },
        "hint": (
            "Close CapCut first, then open the new project. "
            "Captions are real editable CapCut text clips: click any caption "
            "to retype, recolor, resize, move, or retime it. "
            "2-5 words per caption, yellow active-word highlight, pop-in "
            f"animation between phrases. Font: {font_info['font_name'] or '(CapCut default)'} "
            f"({font_info['source']})."
        ),
    }

    side = video.with_suffix(".finalize.json")
    result = attach_open_links(result)
    side.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    result["sidecar"] = str(side)
    return result
