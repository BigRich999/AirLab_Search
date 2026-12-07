"""AirLab Search — 대기환경·AI×환경 논문 수집/필터 (요약·발간은 Claude 예약 작업)."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "config"
RAW = ROOT / "raw"
STATE = ROOT / "state"
DATA = ROOT / "data"
NOTES = ROOT / "notes"

__version__ = "0.3.0"
