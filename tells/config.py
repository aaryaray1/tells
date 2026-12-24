import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("STL_DATA_DIR", ROOT.parent / "stl-hackathon-2026-grid-starter"))
CACHE_DIR = Path(os.environ.get("TELLS_CACHE_DIR", ROOT / ".cache"))
