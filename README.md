# CapCut Shorts pipeline

Turns a YouTube video into a vertical Short with word-by-word captions, ready to edit in CapCut. An AI assistant can drive the whole pipeline through an MCP server.

- Finds candidate moments: downloads the video and transcript with yt-dlp, then scores transcript windows on hooks, curiosity, punchlines, emotion and slow passages, or on how well they match a text prompt (`viral.py`).
- Cuts the chosen shot to MP4.
- Transcribes the finished clip with OpenAI Whisper at word level and groups words into 2 to 5 word phrases (`caption.py`).
- Writes a 9:16 CapCut draft with one editable text clip per word, highlighted in yellow (`capcut_export.py`).
- Exposes each step as an MCP tool (`server.py`, built with FastMCP), so Cursor or another MCP client can call `youtube_find_viral_tool`, `finalize_ready_video_tool` and the others.

Stack: Python, OpenAI Whisper, yt-dlp, FastMCP, Pydantic. Tests: `tests/test_viral.py`.

## How we use it

This project is built for a **two-person workflow**:

1. **You** find a strong YouTube shot and export it as an MP4.
2. **Your friend** edits that clip (ads, lipsync, polish) and returns a finished MP4.
3. **You / AI** create a CapCut project from that finished MP4 and add speech-synced captions.

---

## Collaboration workflow (read this first)

```
YouTube URL + prompt
        │
        ▼
┌───────────────────┐
│  STAGE 1 — You    │  Find best shot → MP4 in shots/
└───────────────────┘
        │
        ▼
┌───────────────────┐
│  STAGE 2 — Friend │  Edit (ad, lipsync, etc.) → drop finished MP4
└───────────────────┘
        │
        ▼
   shots/ready/*.mp4
        │
        ▼
┌───────────────────┐
│  STAGE 3 — You    │  CapCut draft + word-by-word captions
└───────────────────┘
```

### What your friend needs to do

1. Receive the source MP4 from stage 1 (or any clip you agree on).
2. Edit it however you need (ads, lipsync, cuts, color, etc.).
3. Export a finished vertical video when possible (**1080×1920 / 9:16** recommended).
4. Put the finished file here:

```text
shots/ready/
```

Supported formats: `.mp4`, `.mov`, `.mkv`

Example:

```text
shots/ready/friend_final_test.mp4
```

That’s it for stage 2. Stage 3 is done by the person running this tool / CapCut.

> **Important:** Close CapCut before running stage 3. Then reopen CapCut Home to see the new project.

---

## What stage 3 produces

When you finalize a ready video, the tool:

1. Transcribes speech with **Whisper** (word-level timestamps)
2. Creates a **CapCut 9:16 draft**
3. Adds **editable text captions** on a CapCut text track
4. Opens / links the new CapCut project

### Caption style (current default)

Captions are **word-by-word**:

- One CapCut text clip per spoken word
- Yellow highlight color (`#FFE600`)
- Bold modern font (CapCut Sans Text Bold when available)
- Black outline + shadow for readability
- Bottom-safe position
- Pop-in / fade-out animation per word
- Fully editable inside CapCut (click, retype, recolor, resize, move, retime)

Optional prompt examples for stage 3:

| Prompt | Effect |
|--------|--------|
| *(empty)* | Default yellow word-by-word captions |
| `no captions` | Skip captions |
| `big text` | Larger font |
| `small text` | Smaller font |
| `cyan highlight` / `pink highlight` | Change word color |
| `size 16` | Set font size |

---

## Folder structure

```text
youtube-shorts-whisper-captions/
├── README.md
├── pyproject.toml
├── src/yt_shorts_capcut/     # Python package (pipeline + MCP server)
├── tests/
├── shots/                    # Shot library (gitignored)
│   ├── <subject>/            # Stage 1 outputs
│   └── ready/                # ★ Friend drop zone (stage 2 → stage 3)
├── downloads/                # Temporary YouTube downloads (gitignored)
└── vendor/                   # Local CapCut MCP helper (gitignored)
```

| Path | Who uses it | Purpose |
|------|-------------|---------|
| `shots/<subject>/` | You | Best-shot MP4s from YouTube |
| `shots/ready/` | Friend | Finished edited MP4s waiting for CapCut |
| CapCut drafts folder | CapCut app | Final editable projects (created by stage 3) |

Typical CapCut drafts location on Windows:

```text
%LOCALAPPDATA%\CapCut\User Data\Projects\com.lveditor.draft\
```

---

## Requirements

### Software

- **Python 3.10+**
- **FFmpeg** (and `ffprobe`) on PATH
- **CapCut desktop** (Windows)
- **yt-dlp** (installed via Python deps)
- **OpenAI Whisper** (`pip install openai-whisper`) for transcription

### Python install

From the repo root:

```bash
pip install -e .
pip install openai-whisper
```

Optional extras if needed by your environment:

```bash
pip install torch   # if Whisper needs it
```

### Run the MCP server (Cursor / AI tools)

```bash
yt-shorts-capcut
```

Or:

```bash
python -m yt_shorts_capcut.server
```

---

## Main tools (MCP)

| Tool | Stage | What it does |
|------|-------|--------------|
| `prepare_shot_for_prompt_tool` | 1 | YouTube URL + prompt → one best MP4 in `shots/` |
| `list_ready_videos_tool` | 2 | List MP4s waiting in `shots/ready/` |
| `finalize_ready_video_tool` | 3 | Ready MP4 → CapCut draft + captions |
| `open_capcut_draft_tool` | 3 | Open CapCut / latest draft link |

### Stage 1 example (you)

```text
prepare_shot_for_prompt_tool(
  url="https://www.youtube.com/watch?v=...",
  prompt="emotional family moment",
  subject="girl_crying"
)
```

Output goes under `shots/girl_crying/` (or similar).

### Stage 3 example (you / AI)

After your friend drops a file into `shots/ready/`:

```text
finalize_ready_video_tool(
  path_or_name="friend_final_test.mp4",
  prompt="",
  project_name="final girl crying captions"
)
```

If `path_or_name` is empty, the newest file in `shots/ready/` is used.

---

## Python API (without MCP)

```python
from yt_shorts_capcut.finalize import finalize_ready_video

result = finalize_ready_video(
    "friend_final_test.mp4",   # file in shots/ready/
    prompt="",                 # optional caption prompt
    project_name="final demo",
)
print(result["draft"]["path"])
print(result.get("open_link"))
```

---

## Environment variables (optional)

| Variable | Default | Meaning |
|----------|---------|---------|
| `YT_SHORTS_LIBRARY` | `./shots` | Shot library root |
| `YT_SHORTS_READY` | `./shots/ready` | Friend drop folder |
| `YT_SHORTS_DOWNLOADS` | `./downloads` | YouTube download cache |
| `YT_SHORTS_CLIPS` | `./.clips` | Temp clip work folder |

---

## Friend checklist

- [ ] Got the source MP4 from your collaborator
- [ ] Edited / added ads / lipsync / polish
- [ ] Exported final MP4 (prefer 9:16 vertical)
- [ ] Copied it into `shots/ready/`
- [ ] Told your collaborator the filename is ready

You do **not** need to install CapCut tooling for stage 2. Just drop the finished video.

---

## Notes / limitations

- Captions are **native CapCut text clips** (editable), not burned into the video pixels.
- Because CapCut’s rich multi-color text format is unreliable in some desktop builds, the current default is **one yellow word at a time**, synced to speech.
- Always **close CapCut** before generating a new draft, then reopen it.
- Large videos take longer because Whisper transcription runs locally.

---

## Repo

https://github.com/tahaabdelkrimdouik/youtube-shorts-whisper-captions
