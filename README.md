# CapCut multisystem — You + friend handoff

## Stage 1 (you) — pick best shot → MP4
Prompt + YouTube URL → one MP4 in `shots/<subject>/`

## Stage 2 (friend) — edit elsewhere
Friend adds ad in the best part, lipsync, etc., then drops the **finished MP4** here:

`C:\Users\pc\capcut editing\capcutedit\shots\ready\`

## Stage 3 (you / AI) — CapCut + fitted transcript
When the MP4 arrives in `shots/ready/`:

*finalize the ready video*  
(optional prompt: `yellow captions`, `big text`, `no captions`, `size 14`)

AI will:
1. Create a CapCut draft (`final …`)
2. Transcribe the video (Whisper)
3. Add captions fitted to the video  
   — unless your prompt overrides or says no captions

## MCP tools

| Tool | Stage |
|------|--------|
| `prepare_shot_for_prompt_tool` | 1 — YouTube → MP4 in `shots/` |
| `list_ready_videos_tool` | 2 — see files in `shots/ready/` |
| `finalize_ready_video_tool` | 3 — CapCut draft + captions |

Close CapCut before stage 3, then reopen Home to open the new project.
