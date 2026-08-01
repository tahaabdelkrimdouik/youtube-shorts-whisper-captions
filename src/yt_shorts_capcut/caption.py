"""Karaoke / Reels-style captions for CapCut Shorts.

Word-level Whisper timing → 2–5 word phrases → active-word yellow highlight
→ bold outline/shadow → pop in between phrase blocks.
"""

from __future__ import annotations

import json
import os
import re
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from .defaults import (
    DEFAULT_CAPTION_BG,
    DEFAULT_CAPTION_BORDER_ALPHA,
    DEFAULT_CAPTION_BORDER_COLOR,
    DEFAULT_CAPTION_COLOR,
    DEFAULT_CAPTION_FADE_OUT_US,
    DEFAULT_CAPTION_FONT,
    DEFAULT_CAPTION_FONT_SIZE,
    DEFAULT_CAPTION_HIGHLIGHT_COLOR,
    DEFAULT_CAPTION_MAX_CHARS,
    DEFAULT_CAPTION_MAX_DURATION_S,
    DEFAULT_CAPTION_MAX_WORDS,
    DEFAULT_CAPTION_MIN_WORDS,
    DEFAULT_CAPTION_POP_IN_US,
    DEFAULT_CAPTION_SECONDARY_COLOR,
    DEFAULT_CAPTION_SECONDARY_SIZE,
    DEFAULT_CAPTION_SHADOW_COLOR,
    DEFAULT_CAPTION_Y,
    WHISPER_MODEL,
)
from .transcript import Cue

# CapCut overseas free text anims (pyCapCut metadata)
_POP_IN = {
    "name": "Zoom In",
    "id": "6724919499042066958",  # 放大
    "resource_id": "6724919499042066958",
}
_FADE_OUT = {
    "name": "Fade Out",
    "id": "6724919382104871427",
    "resource_id": "6724919382104871427",
}


@dataclass
class TimedWord:
    text: str
    start: float
    end: float


@dataclass
class CaptionStyle:
    font_name: str = DEFAULT_CAPTION_FONT
    font_size: float = DEFAULT_CAPTION_FONT_SIZE
    color: str = DEFAULT_CAPTION_COLOR
    highlight_color: str = DEFAULT_CAPTION_HIGHLIGHT_COLOR
    secondary_color: str = DEFAULT_CAPTION_SECONDARY_COLOR
    secondary_size: float = DEFAULT_CAPTION_SECONDARY_SIZE
    border_color: str = DEFAULT_CAPTION_BORDER_COLOR
    border_alpha: float = DEFAULT_CAPTION_BORDER_ALPHA
    background_color: str = DEFAULT_CAPTION_BG
    shadow_color: str = DEFAULT_CAPTION_SHADOW_COLOR
    min_words: int = DEFAULT_CAPTION_MIN_WORDS
    max_words: int = DEFAULT_CAPTION_MAX_WORDS
    max_chars: int = DEFAULT_CAPTION_MAX_CHARS
    max_duration_s: float = DEFAULT_CAPTION_MAX_DURATION_S
    y: float = DEFAULT_CAPTION_Y
    pop_in_us: int = DEFAULT_CAPTION_POP_IN_US
    fade_out_us: int = DEFAULT_CAPTION_FADE_OUT_US
    karaoke: bool = True
    animate: bool = True
    enabled: bool = True
    notes: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def parse_caption_prompt(prompt: str | None) -> CaptionStyle:
    """Parse optional overrides. Default = Reels karaoke (yellow active word)."""
    style = CaptionStyle()
    if not prompt or not prompt.strip():
        style.notes = "reels karaoke: 2-5 words, yellow active word, pop + outline"
        return style

    p = prompt.lower().strip()
    if re.search(r"\b(no captions?|without (captions?|subtitles?)|skip captions?)\b", p):
        style.enabled = False
        style.notes = "captions disabled by prompt"
        return style

    if re.search(r"\b(no karaoke|plain captions?|no highlight)\b", p):
        style.karaoke = False
    if re.search(r"\b(no anim|without anim|no transition|static captions?)\b", p):
        style.animate = False

    color_map = {
        "yellow": "#FFE600",
        "gold": "#FFD700",
        "white": "#FFFFFF",
        "cyan": "#00FFFF",
        "pink": "#FF4DCD",
        "orange": "#FF9500",
        "green": "#39FF14",
        "red": "#FF3B30",
    }
    # highlight color keywords first
    for name, hex_c in color_map.items():
        if re.search(rf"\b{name}\s+(?:highlight|active|word)\b", p) or re.search(
            rf"\bhighlight\s+{name}\b", p
        ):
            style.highlight_color = hex_c
            break
    else:
        for name, hex_c in (("yellow", "#FFE600"), ("gold", "#FFD700")):
            if re.search(rf"\b{name}\b", p):
                style.highlight_color = hex_c
                break

    m = re.search(r"#[0-9a-fA-F]{6}", prompt)
    if m:
        style.highlight_color = m.group(0).upper()

    m = re.search(r"\b(?:font\s*)?size\s*[:=]?\s*(\d+(?:\.\d+)?)\b", p)
    if m:
        style.font_size = float(m.group(1))
    elif re.search(r"\bbig(?:ger)?\s+(?:text|captions?)\b", p):
        style.font_size = 16.0
    elif re.search(r"\bsmall(?:er)?\s+(?:text|captions?)\b", p):
        style.font_size = 12.0

    if re.search(r"\binter\b", p):
        style.font_name = "Inter"

    if re.search(r"\b(one word|word by word|single word)\b", p):
        style.min_words = 1
        style.max_words = 1
        style.max_chars = 18
    elif re.search(r"\bshort(?:er)?\s+captions?\b", p):
        style.min_words = 2
        style.max_words = 3
        style.max_chars = 20

    style.notes = f"from prompt: {prompt[:120]}"
    return style


def extract_plain_caption_text(value: str) -> str:
    """Unwrap CapCut double-encoded content until we get real caption words."""
    s = (value or "").strip()
    for _ in range(4):
        if not (s.startswith("{") and '"text"' in s):
            break
        try:
            obj = json.loads(s)
        except json.JSONDecodeError:
            break
        if not isinstance(obj, dict) or "text" not in obj:
            break
        nxt = obj.get("text")
        if not isinstance(nxt, str):
            break
        s = nxt
    return s.strip()


def hex_to_rgb01(color: str) -> list[float]:
    c = color.lstrip("#")
    if len(c) != 6:
        return [1.0, 1.0, 1.0]
    return [int(c[i : i + 2], 16) / 255.0 for i in (0, 2, 4)]


def _utf16_len(s: str) -> int:
    """CapCut range units ≈ JS UTF-16 code units (not Python len for rare emoji)."""
    return len(s.encode("utf-16-le")) // 2


def find_capcut_system_font() -> str:
    local = os.environ.get("LOCALAPPDATA", "")
    apps = Path(local) / "CapCut" / "Apps"
    if apps.is_dir():
        fonts = sorted(
            apps.glob("*/Resources/Font/SystemFont/en.ttf"),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        if fonts:
            return str(fonts[0]).replace("\\", "/")
    return ""


# Windows-system fallback search, only used if CapCut's own bundled premium
# font can't be found for some reason.
_PREMIUM_SYSTEM_FONT_CANDIDATES = [
    ("Montserrat", ["montserrat-extrabold", "montserrat-bold", "montserrat"]),
    ("Poppins", ["poppins-extrabold", "poppins-bold", "poppins"]),
    ("Inter", ["inter-bold", "inter-extrabold", "inter"]),
    ("Manrope", ["manrope-extrabold", "manrope-bold", "manrope"]),
    ("Urbanist", ["urbanist-bold", "urbanist-extrabold", "urbanist"]),
]


def find_premium_caption_font() -> dict[str, Any]:
    """
    Resolve the best available modern/bold font for social-media captions.

    Priority:
      1. CapCut's own bundled `CapCutSansText-Bold` — this is literally the
         font CapCut's own default/Auto-Caption text style uses, guaranteed
         present alongside the installed app and guaranteed to render
         correctly since it ships with CapCut itself.
      2. A premium family installed as a Windows system font (Montserrat,
         Poppins, Inter, Manrope, Urbanist — extrabold/bold weight
         preferred).
      3. CapCut's default system font (en.ttf) as a last resort, with a note
         explaining what to install for a better result.
    """
    local = os.environ.get("LOCALAPPDATA", "")
    apps = Path(local) / "CapCut" / "Apps"
    if apps.is_dir():
        candidates = sorted(
            apps.glob("*/Resources/Font/SystemFont/CapCutSansText-Bold.otf"),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        if candidates:
            return {
                "font_name": "CapCut Sans Text",
                "font_path": str(candidates[0]).replace("\\", "/"),
                "source": "capcut_bundled",
                "note": "Using CapCut's own bundled premium font (CapCutSansText-Bold).",
            }

    win_fonts_dirs = [
        Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts",
        Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "Windows" / "Fonts",
    ]
    installed: dict[str, Path] = {}
    for d in win_fonts_dirs:
        if not d.is_dir():
            continue
        for f in d.glob("*.tt?"):
            installed[f.stem.lower()] = f

    for family, stems in _PREMIUM_SYSTEM_FONT_CANDIDATES:
        for stem in stems:
            for key, path in installed.items():
                if stem in key:
                    return {
                        "font_name": family,
                        "font_path": str(path).replace("\\", "/"),
                        "source": "windows_system",
                        "note": f"Using system-installed {family}.",
                    }

    fallback = find_capcut_system_font()
    return {
        "font_name": "",
        "font_path": fallback,
        "source": "capcut_default",
        "note": (
            "No premium font found (CapCutSansText-Bold missing and none of "
            "Montserrat/Poppins/Inter/Manrope/Urbanist are installed). "
            "Falling back to CapCut's default system font. To get a punchier "
            "look, install Montserrat ExtraBold, Poppins ExtraBold, or "
            "Inter Bold as a Windows font (double-click the .ttf > Install) "
            "and re-run — it will be auto-detected."
        ),
    }


def build_words_payload(
    words: list[tuple[str, int, int]],
) -> dict[str, list[Any]]:
    """
    CapCut's native per-word timing field (used by its own karaoke/highlight
    caption style). Times are µs relative to the segment's own start.
    """
    return {
        "text": [w[0] for w in words],
        "start_time": [int(w[1]) for w in words],
        "end_time": [int(w[2]) for w in words],
    }


def build_rich_content_json(
    text: str,
    style: CaptionStyle,
    *,
    font_path: str,
    font_name: str,
) -> str:
    """
    Build `content` matching CapCut's *actual* internal TextMaterialContent
    schema (reverse-engineered shape, confirmed via the vendored capcut_mcp
    model): `{"text": ..., "styles": [{...}]}` where each style entry needs
    EXACTLY these keys — `range`, `font{id,path,name}`, `size`,
    `fill.content.solid.color` as **4**-channel RGBA (not 3), `bold`,
    `italic`, `underline`, and critically `useLetterColor`.

    Earlier attempts failed for two different reasons that both produced the
    same symptom (literal JSON printed on screen):
      1. A `styles` array missing `useLetterColor` and using 3-channel RGB —
         CapCut couldn't validate the shape and fell back to echoing raw
         content.
      2. An even more minimal `{"text": "..."}` with no `styles` key at
         all — still didn't validate, same fallback.
    This is the schema-correct middle ground: fully valid per the model
    CapCut's own format was reverse-engineered from, single style range
    spanning the whole phrase (so it stays one uniform, fully editable
    caption — not multi-run rich text).
    """
    plain = extract_plain_caption_text(text)
    r, g, b = hex_to_rgb01(style.color)
    style_obj = {
        "range": [0, _utf16_len(plain)],
        "font": {"id": "", "path": font_path or "", "name": font_name or ""},
        "size": float(style.font_size),
        "fill": {"content": {"solid": {"color": [r, g, b, 1.0]}}},
        "bold": True,
        "italic": False,
        "underline": False,
        "useLetterColor": True,
    }
    return json.dumps({"text": plain, "styles": [style_obj]}, ensure_ascii=False)


def apply_caption_material_style(
    mat: Any,
    style: CaptionStyle,
    text: str = "",
    *,
    content_json: str | None = None,
    words_payload: dict[str, list[Any]] | None = None,
) -> None:
    """Apply Reels caption material look: bold, outline, shadow, no box.

    `content` uses the schema-correct single-style JSON (see
    build_rich_content_json) with `is_rich_text=True` so CapCut actually
    parses it as styled text instead of falling back to a literal echo of
    the raw string. The caption stays a single uniform style (one range
    covering the whole phrase) so it remains a normal, fully editable
    CapCut text clip — clickable, retypeable, recolorable, resizable, and
    re-timeable — not fragmented into multiple runs.

    Per-word active-word coloring uses CapCut's native `words` + `ktv_color`
    fields, which are independent of `content`.
    """
    plain = extract_plain_caption_text(text or getattr(mat, "base_content", "") or "")
    if not plain and content_json:
        plain = extract_plain_caption_text(content_json)

    font_info = find_premium_caption_font()
    font_path = font_info["font_path"]
    font_name = font_info["font_name"] or style.font_name

    mat.base_content = plain
    # See NOTE below `apply_caption_material_style` docstring: two different
    # JSON shapes for `content` (styled multi-key, then minimal {"text":..})
    # both rendered as literal on-screen JSON in this CapCut build. The only
    # untried option left is a raw, unwrapped plain string — no JSON at all.
    mat.content = plain

    if words_payload and style.karaoke:
        mat.words = words_payload
        mat.ktv_color = style.highlight_color
    else:
        mat.words = {"text": [], "start_time": [], "end_time": []}
        mat.ktv_color = ""

    mat.font_name = font_name
    mat.font_title = font_name
    mat.font_path = font_path
    mat.font_size = float(style.font_size)
    mat.text_size = int(style.font_size)
    mat.text_color = style.color
    mat.alignment = 1
    mat.letter_spacing = 0.015
    mat.line_spacing = 0.06
    mat.line_max_width = 0.78
    mat.global_alpha = 1.0
    mat.text_alpha = 1.0
    mat.initial_scale = 1.0
    mat.is_rich_text = False
    mat.bold_width = 0.08
    mat.check_flag = 7 | 8 | 32

    mat.border_color = style.border_color
    mat.border_alpha = style.border_alpha
    mat.border_width = 0.08

    mat.background_color = ""
    mat.background_alpha = 1.0
    mat.background_style = 0
    mat.background_round_radius = 0.0
    mat.background_width = 0.0
    mat.background_height = 0.0

    mat.has_shadow = True
    mat.shadow_color = style.shadow_color
    mat.shadow_alpha = 0.8
    mat.shadow_distance = 0.04
    mat.shadow_smoothing = 0.5
    mat.shadow_angle = -45.0
    mat.shadow_point = {"x": 0.0, "y": 0.0}
    mat.type = "subtitle"


def build_caption_animation(
    duration_us: int,
    style: CaptionStyle,
    *,
    phrase_start: bool,
) -> dict[str, Any] | None:
    """Pop-in on new phrase blocks; short fade-out on every block."""
    if not style.animate:
        return None

    anims: list[dict[str, Any]] = []
    if phrase_start:
        fade_in = min(style.pop_in_us, max(100000, duration_us // 3))
        anims.append(
            {
                "anim_adjust_params": None,
                "platform": "all",
                "panel": "",
                "material_type": "sticker",
                "name": _POP_IN["name"],
                "id": _POP_IN["id"],
                "type": "in",
                "resource_id": _POP_IN["resource_id"],
                "start": 0,
                "duration": fade_in,
                "request_id": "",
                "path": "",
                "category_id": "",
                "category_name": "",
                "source_platform": 0,
                "third_resource_id": "",
            }
        )

    fade_out = min(style.fade_out_us, max(80000, duration_us // 4))
    if fade_out + (anims[0]["duration"] if anims else 0) < duration_us:
        anims.append(
            {
                "anim_adjust_params": None,
                "platform": "all",
                "panel": "",
                "material_type": "sticker",
                "name": _FADE_OUT["name"],
                "id": _FADE_OUT["id"],
                "type": "out",
                "resource_id": _FADE_OUT["resource_id"],
                "start": max(0, duration_us - fade_out),
                "duration": fade_out,
                "request_id": "",
                "path": "",
                "category_id": "",
                "category_name": "",
                "source_platform": 0,
                "third_resource_id": "",
            }
        )

    if not anims:
        return None
    return {
        "id": uuid.uuid4().hex.upper(),
        "type": "sticker_animation",
        "multi_language_current": "none",
        "animations": anims,
    }


def transcribe_words(
    video_path: str | Path,
    *,
    model_name: str = WHISPER_MODEL,
) -> list[TimedWord]:
    """Whisper with word-level timestamps."""
    os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")
    import whisper

    path = Path(video_path)
    if not path.is_file():
        raise FileNotFoundError(path)

    model = whisper.load_model(model_name)
    result = model.transcribe(str(path), verbose=False, word_timestamps=True)
    words: list[TimedWord] = []
    for seg in result.get("segments") or []:
        seg_words = seg.get("words") or []
        if seg_words:
            for w in seg_words:
                token = re.sub(r"\s+", "", str(w.get("word", "")).strip())
                if not token:
                    continue
                ws = float(w.get("start") if w.get("start") is not None else seg.get("start") or 0)
                we = float(w.get("end") if w.get("end") is not None else ws + 0.25)
                if we <= ws:
                    we = ws + 0.12
                words.append(TimedWord(text=token, start=ws, end=we))
            continue
        # Fallback: evenly split segment text
        text = re.sub(r"\s+", " ", str(seg.get("text", "")).strip())
        parts = text.split()
        if not parts:
            continue
        start = float(seg.get("start") or 0)
        end = float(seg.get("end") or start + 1.0)
        step = max(0.08, (end - start) / len(parts))
        for i, p in enumerate(parts):
            ws = start + i * step
            words.append(TimedWord(text=p, start=ws, end=ws + step))
    return words


def transcribe_video(
    video_path: str | Path,
    *,
    model_name: str = WHISPER_MODEL,
) -> list[Cue]:
    """Segment-level cues (compat). Prefer transcribe_words for karaoke."""
    words = transcribe_words(video_path, model_name=model_name)
    if not words:
        return []
    # Pack into loose cues for legacy callers
    cues: list[Cue] = []
    buf: list[TimedWord] = []
    for w in words:
        buf.append(w)
        if len(buf) >= 8 or re.search(r"[.!?…]$", w.text):
            cues.append(
                Cue(
                    start=buf[0].start,
                    end=buf[-1].end,
                    text=" ".join(x.text for x in buf),
                )
            )
            buf = []
    if buf:
        cues.append(
            Cue(start=buf[0].start, end=buf[-1].end, text=" ".join(x.text for x in buf))
        )
    return cues


def _group_phrases(words: list[TimedWord], style: CaptionStyle) -> list[list[TimedWord]]:
    """Split into 2–5 word Reels phrases (never one giant sentence)."""
    phrases: list[list[TimedWord]] = []
    buf: list[TimedWord] = []

    def flush() -> None:
        nonlocal buf
        if buf:
            phrases.append(buf)
            buf = []

    for w in words:
        tentative = buf + [w]
        text = " ".join(x.text for x in tentative)
        dur = (w.end - buf[0].start) if buf else (w.end - w.start)
        too_many = len(tentative) > style.max_words
        too_long = len(text) > style.max_chars
        too_slow = buf and dur > style.max_duration_s
        # Strong sentence-enders always break the phrase (never merge across
        # them, even if that yields a short caption — a hard sentence
        # boundary reads worse merged than short). Soft punctuation only
        # breaks once the phrase already has a comfortable word count.
        strong_punct = bool(re.search(r"[.!?…]$", w.text))
        soft_punct = bool(re.search(r"[,;:]$", w.text))

        if buf and (too_many or too_long or too_slow):
            flush()
            buf = [w]
            if strong_punct or (soft_punct and len(buf) >= style.min_words):
                flush()
            continue

        buf.append(w)
        if strong_punct or (soft_punct and len(buf) >= style.min_words):
            flush()
        elif len(buf) >= style.max_words:
            flush()

    flush()
    # Merge tiny trailing 1-word leftovers into previous when possible —
    # but never glue a standalone sentence-ending fragment onto a phrase
    # that belongs to a different sentence.
    merged: list[list[TimedWord]] = []
    for ph in phrases:
        prev_ends_sentence = bool(merged) and bool(
            re.search(r"[.!?…]$", merged[-1][-1].text)
        )
        if (
            merged
            and len(ph) == 1
            and not prev_ends_sentence
            and not re.search(r"[.!?…]$", ph[0].text)
            and len(merged[-1]) < style.max_words
            and len(" ".join(x.text for x in merged[-1] + ph)) <= style.max_chars
        ):
            merged[-1] = merged[-1] + ph
        else:
            merged.append(ph)
    return merged


def fit_karaoke_captions(
    words: list[TimedWord],
    *,
    style: CaptionStyle | None = None,
) -> list[dict[str, Any]]:
    """
    Build CapCut-ready caption blocks: one segment per 2–5 word phrase.

    Each item:
      text, start_ms, end_ms, phrase_start, content_json,
      words: [{"text", "start_ms", "end_ms"}] with times relative to the
             block's own start_ms — feeds CapCut's native ktv_color/words
             per-word highlight.
    """
    style = style or CaptionStyle()
    if not style.enabled or not words:
        return []

    steps: list[dict[str, Any]] = []
    phrases = _group_phrases(words, style)

    for phrase in phrases:
        tokens = [w.text for w in phrase]
        phrase_start = phrase[0].start
        phrase_end = max(phrase[-1].end, phrase_start + 0.2)
        text = " ".join(tokens)
        # Minimal, style-free envelope — CapCut renders this as plain
        # editable text; see apply_caption_material_style for why.
        content = json.dumps({"text": text}, ensure_ascii=False)

        rel_words: list[dict[str, Any]] = []
        for i, tw in enumerate(phrase):
            w_start = max(0.0, tw.start - phrase_start)
            if i + 1 < len(phrase):
                w_end = max(w_start + 0.05, phrase[i + 1].start - phrase_start)
            else:
                w_end = max(w_start + 0.05, phrase_end - phrase_start)
            rel_words.append(
                {
                    "text": tw.text,
                    "start_ms": int(w_start * 1000),
                    "end_ms": int(w_end * 1000),
                }
            )

        steps.append(
            {
                "text": text,
                "start_ms": int(phrase_start * 1000),
                "end_ms": int(phrase_end * 1000),
                "phrase_start": True,
                "content_json": content,
                "words": rel_words,
            }
        )
    return steps


def fit_captions(
    cues: list[Cue],
    *,
    style: CaptionStyle | None = None,
) -> list[dict[str, Any]]:
    """Legacy cue-based fit — converts to TimedWord then karaoke pipeline."""
    style = style or CaptionStyle()
    if not style.enabled or not cues:
        return []
    words: list[TimedWord] = []
    for c in cues:
        parts = c.text.split()
        if not parts:
            continue
        span = max(0.05, c.end - c.start)
        step = span / len(parts)
        for i, w in enumerate(parts):
            ws = c.start + i * step
            words.append(TimedWord(text=w, start=ws, end=ws + step))
    return fit_karaoke_captions(words, style=style)
