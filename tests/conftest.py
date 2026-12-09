import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import qmlite  # noqa: E402

qmlite.use_vendored()
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
