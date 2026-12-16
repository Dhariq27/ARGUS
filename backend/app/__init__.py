"""ClaimShield Nexus backend.

The analytics pipeline lives in the top-level `ml` package. Make it importable
when the backend is run from the `backend/` directory.
"""
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))
