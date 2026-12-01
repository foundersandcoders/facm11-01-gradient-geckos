from pathlib import Path

PACKAGE = Path(__file__).parent
DATA = PACKAGE / "data"
WEB = PACKAGE / "web"
ROOT = PACKAGE.parents[1]
ASSETS = ROOT / "assets"
SESSIONS = PACKAGE.parent / "sessions"
VOICE_CACHE = PACKAGE.parent / "voice-cache"
