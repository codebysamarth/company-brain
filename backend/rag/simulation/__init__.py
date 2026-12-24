"""Simulation package initialization."""
import sys
from pathlib import Path

# ponytail: ensure simulation root is in sys.path so simulation modules can be imported directly
_sim_root = Path(__file__).resolve().parent
if str(_sim_root) not in sys.path:
    sys.path.insert(0, str(_sim_root))
