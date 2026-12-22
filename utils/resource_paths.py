import sys
from pathlib import Path

# PyInstaller unpacks bundled files under sys._MEIPASS.
ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))


def resource(*parts: str) -> Path:
    return ROOT.joinpath("assets", *parts)
