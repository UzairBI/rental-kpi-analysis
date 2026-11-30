"""Shared settings. ASOF is the 'today' of the dataset: all KPIs are computed as of this date."""
from datetime import date
from pathlib import Path

ROOT = Path(__file__).parent
DATA = ROOT / "data"
OUT = ROOT / "output"
SQL = ROOT / "sql"
DB = OUT / "rental_kpi.db"

ASOF = date(2026, 10, 31)
START = date(2025, 1, 1)
SEED = 42
