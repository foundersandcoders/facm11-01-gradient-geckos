from pathlib import Path

PACKAGE = Path(__file__).parent
DATA = PACKAGE / "data"
WEB = PACKAGE / "web"
ASSETS = PACKAGE.parents[1] / "assets"
SESSIONS = PACKAGE.parent / "sessions"
