from pathlib import Path

PACKAGE = Path(__file__).parent
DATA = PACKAGE / "data"
OBSERVER_DATA = DATA / "observers"
WEB = PACKAGE / "web"
ROOT = PACKAGE.parent  # the pithos2 folder: everything the demo needs lives inside it
ASSETS = ROOT / "assets"
ENV_FILE = ROOT / ".env"
SESSIONS = ROOT / "sessions"
VOICE_CACHE = ROOT / "voice-cache"
