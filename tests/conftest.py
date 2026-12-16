import os
import sys
import tempfile
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT, ROOT / "backend"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

# Tests use an isolated SQLite database so they never touch the PostgreSQL demo data.
_TMP = tempfile.mkdtemp(prefix="claimshield-tests-")
os.environ["DATABASE_URL"] = f"sqlite:///{_TMP}/test.db"
os.environ["UPLOAD_DIR"] = f"{_TMP}/uploads"
os.environ["LLM_API_KEY"] = ""          # exercise the deterministic fallback
os.environ["AUTO_LOAD_DEMO"] = "false"  # tests trigger analysis themselves; a background run would race them
os.environ.setdefault("DEMO_DATA_DIR", str(ROOT / "data" / "synthetic"))

TABLES = ["claims", "providers", "members", "facilities", "referrals", "relationships", "investigations", "locations"]


@pytest.fixture(scope="session")
def demo_tables():
    """The default synthetic dataset (generated deterministically if not on disk)."""
    from ml.generation.generator import GeneratorConfig, generate, write_dataset
    d = Path(os.environ["DEMO_DATA_DIR"])
    if not (d / "claims.csv").exists():
        cfg = GeneratorConfig(n_normal_referrals=7500)
        write_dataset(generate(cfg), d, cfg)
    t = {n: pd.read_csv(d / f"{n}.csv") for n in TABLES}
    t["ground_truth_providers"] = pd.read_csv(d / "ground_truth_providers.csv")
    t["ground_truth_claims"] = pd.read_csv(d / "ground_truth_claims.csv")
    return t


@pytest.fixture(scope="session")
def pipeline_result(demo_tables):
    from ml.pipeline import run_pipeline
    return run_pipeline({k: v for k, v in demo_tables.items() if k in TABLES})
