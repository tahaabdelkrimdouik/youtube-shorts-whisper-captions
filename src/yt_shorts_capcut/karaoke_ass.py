"""
Premium Reels/TikTok karaoke captions — rendered via ASS + FFmpeg (libass),
burned directly into the video.

Why this exists: CapCut's own draft_content.json text-material format is an
undocumented, version-fragile internal schema. Multiple attempts to drive
per-word color highlighting through it (multi-range `styles`, then the
native `words`/`ktv_color` fields) were rendered inconsistently by the
installed CapCut build — sometimes showing the raw JSON as literal on-screen
text. Rather than keep patching around an opaque format, captions are now
rendered with the same underlying technology professional caption tools use
(ASS subtitles + libass), which gives full, reliable control over:

  - 2–5 word phrase segmentation
  - word-level timing (from Whisper word timestamps)
  - active-word highlight color with a smooth transition
  - pop/scale + fade entrance per caption block
  - fade-out transition between blocks
  - custom bold font, outline, shadow, safe-margin bottom placement

The result is burned into the source MP4 before it's imported into CapCut,
so CapCut never has to render the caption text itself — it just plays the
already-captioned video.
"""

from __future__ import annotations

import json
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .caption import TimedWord, _group_phrases, transcribe_words  # noqa: F401 (re-export)
from .caption import CaptionStyle as _BaseCaptionStyle

# --- Font ------------------------------------------------------------------
# Preference order: premium sans first, then best available system fallback.
_FONT_CANDIDATES = [
    "Montserrat",
    "Poppins",
    "Inter",
    "Nunito",       # confirmed installed on this machine, modern rounded bold
    "Segoe UI",
    "Arial Black",
    "Arial",
]


def _installed_font_families() -> set[str]:
    import os

    names: set[str] = set()
    for base in (
        Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts",
        Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "Windows" / "Fonts",
    ):
        if not base.is_dir():
            continue
        for f in base.glob("*.tt?"):
            stem = re.sub(r"[-_](Bold|Regular|Italic|Black|ExtraBold|SemiBold).*", "", f.stem, flags=re.I)
            names.add(stem.lower())
    return names


def pick_caption_font() -> str:
    installed = _installed_font_families()
    for name in _FONT_CANDIDATES:
        key = name.lower().replace(" ", "")
        if any(key in n.replace(" ", "").replace("-", "") for n in installed):
            return name
    return "Arial"


# --- Style -------------------------------------------------------------------
@dataclass
class KaraokeStyle:
    font_name: str = ""  # resolved lazily via pick_caption_font()
    base_color: str = "#FFFFFF"
    highlight_color: str = "#FFE600"
    outline_color: str = "#000000"
    shadow_alpha: float = 0.55
    min_words: int = 2
    max_words: int = 5
    max_chars: int = 28
    max_duration_s: float = 2.6
    font_scale: float = 0.072  # relative to video width
    margin_v_scale: float = 0.11  # relative to video height (bottom safe area)
    margin_lr_scale: float = 0.07
    pop_in_ms: int = 160
    highlight_sweep_ms: int = 90
    block_fade_out_ms: int = 130
    enabled: bool = True
    notes: str = ""


def parse_karaoke_prompt(prompt: str | None) -> KaraokeStyle:
    style = KaraokeStyle()
    if not prompt or not prompt.strip():
        style.notes = "premium reels karaoke: 2-5 words, yellow active word, pop + fade"
        return style
    p = prompt.lower().strip()
    if re.search(r"\b(no captions?|without (captions?|subtitles?)|skip captions?)\b", p):
        style.enabled = False
        style.notes = "captions disabled by prompt"
        return style

    color_map = {
        "yellow": "#FFE600",
        "gold": "#FFD700",
        "cyan": "#00E5FF",
        "pink": "#FF4DCD",
        "orange": "#FF9500",
        "green": "#39FF14",
        "red": "#FF3B30",
        "white": "#FFFFFF",
    }
    for name, hex_c in color_map.items():
        if re.search(rf"\b{name}\s+(?:highlight|active|word)\b", p) or re.search(
            rf"\bhighlight\s+{name}\b", p
        ):
            style.highlight_color = hex_c
            break
    m = re.search(r"#[0-9a-fA-F]{6}", prompt)
    if m:
        style.highlight_color = m.group(0).upper()

    if re.search(r"\b(one word|word by word|single word)\b", p):
        style.min_words = 1
        style.max_words = 1
        style.max_chars = 16
    elif re.search(r"\bshort(?:er)?\s+captions?\b", p):
        style.min_words = 2
        style.max_words = 3
        style.max_chars = 20
    elif re.search(r"\blong(?:er)?\s+captions?\b", p):
        style.max_words = 6
        style.max_chars = 40

    if re.search(r"\bbig(?:ger)?\s+(?:text|captions?)\b", p):
        style.font_scale = 0.09
    elif re.search(r"\bsmall(?:er)?\s+(?:text|captions?)\b", p):
        style.font_scale = 0.055

    style.notes = f"from prompt: {prompt[:120]}"
    return style


# --- Color helpers -----------------------------------------------------------
def _hex_to_ass_bgr(hex_color: str) -> str:
    """'#RRGGBB' -> ASS '&H00BBGGRR&' (opaque)."""
    c = hex_color.lstrip("#")
    r, g, b = c[0:2], c[2:4], c[4:6]
    return f"&H00{b}{g}{r}&".upper()


def _hex_to_ass_bgr_inline(hex_color: str) -> str:
    """Inline override color tag value: '&HBBGGRR&' (no alpha byte)."""
    c = hex_color.lstrip("#")
    r, g, b = c[0:2], c[2:4], c[4:6]
    return f"&H{b}{g}{r}&".upper()


def _fmt_time(seconds: float) -> str:
    if seconds < 0:
        seconds = 0
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = int(seconds % 60)
    cs = int(round((seconds - int(seconds)) * 100))
    if cs >= 100:
        cs = 0
        s += 1
        if s >= 60:
            s = 0
            m += 1
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def _ass_escape(text: str) -> str:
    return text.replace("\\", r"\\").replace("{", r"\{").replace("}", r"\}")


# --- ASS document build -------------------------------------------------------
def build_ass_document(
    phrases: list[list[TimedWord]],
    style: KaraokeStyle,
    *,
    video_width: int,
    video_height: int,
) -> str:
    font_name = style.font_name or pick_caption_font()
    font_size = max(28, round(video_width * style.font_scale))
    outline_w = max(2, round(video_width * 0.006))
    shadow_w = max(1, round(video_width * 0.0035))
    margin_v = max(24, round(video_height * style.margin_v_scale))
    margin_lr = max(20, round(video_width * style.margin_lr_scale))

    primary = _hex_to_ass_bgr(style.base_color)
    outline = _hex_to_ass_bgr(style.outline_color)
    back = "&H80000000"  # semi-transparent black shadow
    highlight_inline = _hex_to_ass_bgr_inline(style.highlight_color)
    base_inline = _hex_to_ass_bgr_inline(style.base_color)

    header = f"""[Script Info]
Title: Reels Karaoke Captions
ScriptType: v4.00+
PlayResX: {video_width}
PlayResY: {video_height}
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Caption,{font_name},{font_size},{primary},{primary},{outline},{back},-1,0,0,0,100,100,0,0,1,{outline_w},{shadow_w},2,{margin_lr},{margin_lr},{margin_v},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""

    lines: list[str] = [header]

    for phrase in phrases:
        if not phrase:
            continue
        n = len(phrase)
        phrase_end = max(w.end for w in phrase)

        for i, tw in enumerate(phrase):
            start = tw.start
            end = phrase[i + 1].start if i + 1 < n else max(phrase_end, tw.end)
            if end <= start:
                end = start + 0.12

            # Build the line text: all words plain, active word gets a smooth
            # color sweep from base -> highlight over highlight_sweep_ms.
            parts: list[str] = []
            for j, w in enumerate(phrase):
                token = _ass_escape(w.text)
                if j == i:
                    parts.append(
                        f"{{\\c{base_inline}\\t(0,{style.highlight_sweep_ms},\\c{highlight_inline})}}"
                        f"{token}{{\\c{base_inline}}}"
                    )
                else:
                    parts.append(token)
            text = " ".join(parts)

            prefix_tags = ""
            if i == 0:
                # Pop + fade entrance for the whole new caption block.
                prefix_tags = (
                    f"{{\\fscx72\\fscy72\\alpha&HFF&"
                    f"\\t(0,{style.pop_in_ms},\\fscx100\\fscy100\\alpha&H00&)}}"
                )
            suffix_tags = ""
            if i == n - 1:
                # Smooth exit before the next block replaces this one.
                suffix_tags = f"{{\\fad(0,{style.block_fade_out_ms})}}"

            full_text = f"{prefix_tags}{text}{suffix_tags}"
            lines.append(
                f"Dialogue: 0,{_fmt_time(start)},{_fmt_time(end)},Caption,,0,0,0,,{full_text}"
            )

    return "\n".join(lines) + "\n"


def group_words_into_phrases(
    words: list[TimedWord], style: KaraokeStyle
) -> list[list[TimedWord]]:
    """Reuse the proven 2–5 word grouping logic from the caption module."""
    base_style = _BaseCaptionStyle(
        min_words=style.min_words,
        max_words=style.max_words,
        max_chars=style.max_chars,
        max_duration_s=style.max_duration_s,
    )
    return _group_phrases(words, base_style)


def write_ass_file(
    words: list[TimedWord],
    style: KaraokeStyle,
    *,
    video_width: int,
    video_height: int,
    out_path: str | Path,
) -> Path:
    phrases = group_words_into_phrases(words, style)
    doc = build_ass_document(phrases, style, video_width=video_width, video_height=video_height)
    out = Path(out_path)
    out.write_text(doc, encoding="utf-8-sig")
    return out


def _ffprobe_dimensions(video_path: str | Path) -> tuple[int, int]:
    r = subprocess.run(
        [
            "ffprobe",
            "-v",
            "quiet",
            "-print_format",
            "json",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=width,height",
            str(video_path),
        ],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    if r.returncode != 0:
        raise RuntimeError(f"ffprobe failed: {r.stderr}")
    info = json.loads(r.stdout)
    stream = (info.get("streams") or [{}])[0]
    return int(stream.get("width") or 1080), int(stream.get("height") or 1920)


def _escape_ffmpeg_filter_path(path: str) -> str:
    """
    ffmpeg filtergraphs use ':' to separate filter options and ',' to
    separate filters, so a Windows absolute path (drive-letter colon, and
    frequently spaces) is doubly awkward to embed directly as a filter
    argument. The reliable fix used here: run ffmpeg with its working
    directory set to the ass file's folder and reference it by bare
    filename only — this avoids drive letters, colons, and spaces in the
    filtergraph string entirely. This helper is kept for completeness but
    callers should prefer the cwd + relative-filename approach.
    """
    p = path.replace("\\", "/").replace(":", r"\:")
    return p


def burn_karaoke_captions(
    input_video: str | Path,
    output_video: str | Path,
    *,
    prompt: str = "",
) -> dict[str, Any]:
    """
    Transcribe -> group into 2–5 word phrases -> build ASS -> burn into video.

    Returns metadata dict including word/phrase counts and the ASS path.
    """
    input_video = Path(input_video)
    output_video = Path(output_video)
    style = parse_karaoke_prompt(prompt)

    if not style.enabled:
        return {
            "captions_enabled": False,
            "output_video": str(input_video),
            "notes": style.notes,
        }

    width, height = _ffprobe_dimensions(input_video)
    words = transcribe_words(input_video)
    phrases = group_words_into_phrases(words, style)

    ass_path = input_video.with_suffix(".captions.ass")
    write_ass_file(
        words, style, video_width=width, video_height=height, out_path=ass_path
    )

    # Run ffmpeg with cwd = ass file's directory and reference it by bare
    # filename — sidesteps drive-letter colons / spaces in the filtergraph
    # string, which ffmpeg's ass filter parser mishandles on Windows.
    ass_dir = ass_path.resolve().parent
    vf_value = "ass=" + ass_path.resolve().name

    cmd = [
        "ffmpeg",
        "-y",
        "-i",
        str(input_video.resolve()),
        "-vf",
        vf_value,
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "18",
        "-c:a",
        "copy",
        str(output_video.resolve()),
    ]
    result = subprocess.run(
        cmd, capture_output=True, text=True, timeout=1800, check=False, cwd=str(ass_dir)
    )
    if result.returncode != 0:
        raise RuntimeError(f"ffmpeg burn-in failed:\n{result.stderr[-4000:]}")

    return {
        "captions_enabled": True,
        "output_video": str(output_video),
        "ass_path": str(ass_path),
        "words_transcribed": len(words),
        "phrase_blocks": len(phrases),
        "font": style.font_name or pick_caption_font(),
        "highlight_color": style.highlight_color,
        "video_width": width,
        "video_height": height,
        "notes": style.notes,
    }
