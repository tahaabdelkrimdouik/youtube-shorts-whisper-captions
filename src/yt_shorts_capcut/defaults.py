"""Shared defaults for the CapCut multisystem best-shots flow."""

# Prompt flow: one best shot matching the user's subject/prompt
BEST_SHOTS_COUNT = 1
BEST_SHOT_MIN_S = 45.0
BEST_SHOT_MAX_S = 60.0

# How many candidates to score before picking the single best match
CANDIDATE_POOL = 12

# Library folder for reusable shots (used later in other CapCut subjects)
SHOTS_FOLDER_NAME = "shots"
# Friend drops finished (ad + lipsync etc.) MP4s here
READY_FOLDER_NAME = "ready"

# Whisper model for finalize captions (tiny/base = faster)
WHISPER_MODEL = "base"

# Reels/TikTok karaoke caption design
DEFAULT_CAPTION_FONT = "Inter"
DEFAULT_CAPTION_FONT_SIZE = 14.0
DEFAULT_CAPTION_COLOR = "#FFFFFF"  # inactive / base words
DEFAULT_CAPTION_HIGHLIGHT_COLOR = "#FFE600"  # active spoken word
DEFAULT_CAPTION_SECONDARY_COLOR = "#A1A1AA"
DEFAULT_CAPTION_SECONDARY_SIZE = 12.0
DEFAULT_CAPTION_BORDER_COLOR = "#000000"
DEFAULT_CAPTION_BORDER_ALPHA = 0.85
DEFAULT_CAPTION_BG = ""
DEFAULT_CAPTION_SHADOW_COLOR = "#000000"
DEFAULT_CAPTION_MIN_WORDS = 2
DEFAULT_CAPTION_MAX_WORDS = 5
DEFAULT_CAPTION_MAX_CHARS = 28
DEFAULT_CAPTION_MAX_DURATION_S = 2.6
DEFAULT_CAPTION_Y = 0.28  # lower third, above safe/UI crop
# NOTE: CapCut's clip.transform.y is +up/-down (opposite of screen-space).
# A negative value here rendered captions at the TOP of frame — confirmed
# from an actual on-screen screenshot, not assumption. Keep this positive
# for bottom placement.
DEFAULT_CAPTION_POP_IN_US = 220000
DEFAULT_CAPTION_FADE_OUT_US = 160000
