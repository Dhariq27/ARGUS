"""Copy the existing ClaimShield Nexus data from the local SQLite database into PostgreSQL (e.g. Supabase).

The local database (data/processed/claimshield.db) holds the current project state: the synthetic source data
(claims, providers, members, ...) plus everything created in the apps (cases, evidence, assignments, investigator
accounts, findings, reviews, custom rules, reopen requests, audit history). This script copies all of it, table by
table, preserving primary keys and relationships.

Safe and repeatable:
  * every value is validated against the PostgreSQL column types BEFORE anything is written;
  * tables are created only if missing (the same SQLAlchemy models the app uses); nothing is dropped or deleted;
  * rows that already exist in the target (same primary key / unique value) are skipped, never overwritten,
    so re-running inserts nothing new;
  * all inserts run in ONE transaction: on any error nothing is committed and the error is reported;
  * auto-increment sequences are advanced past the copied ids so the app can keep inserting;
  * per-table counts are reported and verified (the run fails if a table has fewer rows than the source).

Run from the backend folder (target = DATABASE_URL in the project .env):
    python -m app.database.migrate_to_postgres            # migrate
    python -m app.database.migrate_to_postgres --check    # validate and report only; writes nothing
Options: --source sqlite:///path/to/claimshield.db   --target postgresql://...
"""
from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

# Ensure backend root is in sys.path when invoked directly from project root or any path
_backend_dir = Path(__file__).resolve().parents[2]
if str(_backend_dir) not in sys.path:
    sys.path.insert(0, str(_backend_dir))

from sqlalchemy import JSON, String, create_engine, func, inspect, make_url, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.core.config import REPO_ROOT, settings
from app.database.session import normalize_url
from app.models.tables import Base
from app.services.investigator_auth import ensure_investigator_schema

DEFAULT_SOURCE = f"sqlite:///{(REPO_ROOT / 'data' / 'processed' / 'claimshield.db').as_posix()}"
BATCH = 1000


class MigrationError(Exception):
    pass


def _mask(url: str) -> str:
    return make_url(url).render_as_string(hide_password=True)


def _clean_json(v, fixed: list[int]):
    """PostgreSQL JSON cannot hold NaN/Infinity; store them as null (the API already returns them as null)."""
    if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
        fixed[0] += 1
        return None
    if isinstance(v, dict):
        return {k: _clean_json(x, fixed) for k, x in v.items()}
    if isinstance(v, list):
        return [_clean_json(x, fixed) for x in v]
    return v


def read_source(src) -> tuple[list, list[str], int]:
    """Read every table the app uses from the source and validate it for PostgreSQL."""
    insp = inspect(src)
    present = set(insp.get_table_names())
    plan, problems, fixed = [], [], [0]
    with src.connect() as conn:
        for table in Base.metadata.sorted_tables:          # parents before children (foreign keys)
            if table.name not in present:
                plan.append((table, []))
                continue
            src_cols = {c["name"] for c in insp.get_columns(table.name)}
            cols = [c for c in table.columns if c.name in src_cols]
            missing_required = [c.name for c in table.columns
                                if c.name not in src_cols and not c.nullable and c.default is None and not c.primary_key]
            if missing_required:
                problems.append(f"{table.name}: source is missing required column(s) {missing_required}")
            try:
                rows = [dict(r._mapping) for r in conn.execute(select(*cols))]
            except Exception as exc:
                raise MigrationError(f"Could not read table '{table.name}' from the source: {exc}") from exc
            for c in cols:
                if isinstance(c.type, JSON):
                    for r in rows:
                        r[c.name] = _clean_json(r[c.name], fixed)
                elif isinstance(c.type, String) and c.type.length:
                    too_long = [r[c.name] for r in rows if isinstance(r[c.name], str) and len(r[c.name]) > c.type.length]
                    if too_long:
                        problems.append(f"{table.name}.{c.name}: {len(too_long)} value(s) longer than "
                                        f"{c.type.length} characters (e.g. {too_long[0][:60]!r})")
            plan.append((table, rows))
    if problems:
        raise MigrationError("Source data does not fit the PostgreSQL schema:\n  " + "\n  ".join(problems))
    return plan, sorted(present), fixed[0]


def migrate(source_url: str, target_url: str, check_only: bool = False) -> list[tuple]:
    target_url = normalize_url(target_url)
    if not target_url.startswith("postgresql"):
        raise MigrationError("The target must be a PostgreSQL URL. Set DATABASE_URL in the project .env to your "
                             "Supabase connection string (or pass --target).")
    if "[YOUR-PASSWORD]" in target_url:
        raise MigrationError("Replace [YOUR-PASSWORD] in DATABASE_URL (project .env) with your Supabase database password.")
    if source_url.startswith("sqlite:///") and not Path(source_url[len("sqlite:///"):]).exists():
        raise MigrationError(f"Source database not found: {source_url[len('sqlite:///'):]}")

    src = create_engine(source_url)
    # Same connection settings as the app: fail fast, and no prepared statements (Supabase transaction pooler)
    tgt = create_engine(target_url, pool_pre_ping=True, connect_args={"connect_timeout": 6, "prepare_threshold": None})
    print(f"Source: {_mask(source_url)}")
    print(f"Target: {_mask(target_url)}")
    try:
        with tgt.connect() as conn:
            version = conn.execute(text("select version()")).scalar()
    except Exception as exc:
        raise MigrationError(f"Could not connect to the target database: {exc}") from exc
    print(f"Connected: {version.split(' on ')[0]}")

    plan, _, fixed = read_source(src)
    print(f"Validated {sum(len(r) for _, r in plan):,} rows from {sum(1 for _, r in plan if r)} tables"
          + (f" ({fixed} NaN/Infinity JSON value(s) will be stored as null)" if fixed else "") + ".")
    if check_only:
        return [(t.name, len(rows), 0, 0, None) for t, rows in plan]

    # Create any missing tables (never drops or alters existing ones), plus the additive investigator email column
    Base.metadata.create_all(tgt)
    ensure_investigator_schema(tgt)

    report = []
    try:
        with tgt.begin() as conn:                          # one transaction: all or nothing
            for table, rows in plan:
                before = conn.execute(select(func.count()).select_from(table)).scalar()
                for i in range(0, len(rows), BATCH):
                    conn.execute(pg_insert(table).on_conflict_do_nothing(), rows[i:i + BATCH])
                after = conn.execute(select(func.count()).select_from(table)).scalar()
                report.append((table.name, len(rows), after - before, len(rows) - (after - before), after))
            # Advance auto-increment sequences past the copied ids
            for table in Base.metadata.sorted_tables:
                col = table.autoincrement_column
                if col is None:
                    continue
                seq = conn.execute(text("select pg_get_serial_sequence(:t, :c)"), {"t": table.name, "c": col.name}).scalar()
                if seq:
                    conn.execute(text(f'select setval(:s, coalesce((select max("{col.name}") from "{table.name}"), 0) + 1, false)'),
                                 {"s": seq})
    except Exception as exc:
        raise MigrationError(f"Import failed and was rolled back (nothing was written): {exc}") from exc

    short = [r for r in report if r[4] < r[1]]
    if short:
        raise MigrationError("Verification failed - target has fewer rows than the source for: "
                             + ", ".join(f"{t} ({tot} < {n})" for t, n, _, _, tot in short))
    return report


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Copy ClaimShield Nexus data from SQLite into PostgreSQL / Supabase.")
    p.add_argument("--source", default=DEFAULT_SOURCE, help="source SQLAlchemy URL (default: the project's SQLite database)")
    p.add_argument("--target", default=None, help="target PostgreSQL URL (default: DATABASE_URL from .env)")
    p.add_argument("--check", action="store_true", help="validate and report only; write nothing")
    a = p.parse_args(argv)
    try:
        report = migrate(a.source, a.target or settings.database_url, a.check)
    except MigrationError as exc:
        print(f"\nMIGRATION FAILED: {exc}", file=sys.stderr)
        return 1
    if a.check:
        print(f"\n{'table':<24}{'source rows':>12}")
        for name, n, *_ in report:
            print(f"{name:<24}{n:>12,}")
        print("\nCheck complete. Nothing was written.")
        return 0
    print(f"\n{'table':<24}{'source':>9}{'inserted':>10}{'existing':>10}{'in target':>11}")
    for name, n, ins, skip, tot in report:
        print(f"{name:<24}{n:>9,}{ins:>10,}{skip:>10,}{tot:>11,}")
    print("\nMigration complete and verified. Existing rows were left unchanged; re-running is safe.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
