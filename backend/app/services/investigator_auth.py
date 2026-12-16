"""Investigator sign-in for the Investigator PWA: roster seeding, password hashing and signed session tokens.

Standard library only. Tokens are HMAC-SHA256 signed `<payload>.<signature>` strings carrying the investigator id,
name and expiry. The admin app is unaffected (it has no authentication; see README, known limitations).
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import secrets
import time

from fastapi import Depends, Header, HTTPException
from sqlalchemy import inspect, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.core.config import settings
from app.database.session import get_db
from app.models import tables as T

log = logging.getLogger("claimshield.auth")

# Synthetic SIU roster. Names match the admin app's investigator dropdown, because the admin
# stores the investigator's name in cases.assigned_to - that is the link between the two apps.
ROSTER = [
    ("dana.whitfield", "Dana Whitfield", "Senior SIU Investigator"),
    ("marcus.brennan", "Marcus Brennan", "SIU Investigator"),
    ("priya.natarajan", "Priya Natarajan", "SIU Investigator"),
    ("elena.morales", "Elena Morales", "Clinical Investigator (RN)"),
    ("samuel.okafor", "Samuel Okafor", "SIU Investigator"),
    ("ingrid.lindqvist", "Ingrid Lindqvist", "Senior SIU Investigator"),
]

_SECRET = (settings.investigator_auth_secret or secrets.token_hex(32)).encode()
if not settings.investigator_auth_secret:
    log.warning("INVESTIGATOR_AUTH_SECRET is not set; using a random per-process secret (sessions end on restart)")


def hash_password(password: str, salt: str | None = None) -> str:
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 200_000).hex()
    return f"pbkdf2_sha256${salt}${digest}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, salt, _ = stored.split("$", 2)
    except ValueError:
        return False
    return hmac.compare_digest(hash_password(password, salt), stored)


def ensure_investigator_schema(engine: Engine) -> None:
    """Additive, idempotent upgrade for databases created before self-registration:
    adds the nullable `email` column and a unique index on it. No existing rows are changed."""
    cols = {c["name"] for c in inspect(engine).get_columns("investigators")}
    with engine.begin() as conn:
        if "email" not in cols:
            conn.execute(text("ALTER TABLE investigators ADD COLUMN email VARCHAR(254)"))
        conn.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS ix_investigators_email ON investigators (email)"))


def ensure_roster(db: Session) -> None:
    """Create any missing roster accounts with the demo password. Existing accounts are left untouched."""
    existing = set(db.scalars(select(T.Investigator.investigator_id)))
    missing = [r for r in ROSTER if r[0] not in existing]
    for inv_id, name, title in missing:
        db.add(T.Investigator(investigator_id=inv_id, name=name, title=title,
                              password_hash=hash_password(settings.investigator_demo_password)))
    if missing:
        db.commit()


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def issue_token(inv: T.Investigator) -> tuple[str, int]:
    exp = int(time.time() + settings.investigator_session_hours * 3600)
    payload = _b64(json.dumps({"sub": inv.investigator_id, "name": inv.name, "exp": exp}).encode())
    sig = _b64(hmac.new(_SECRET, payload.encode(), hashlib.sha256).digest())
    return f"{payload}.{sig}", exp


def _read_token(token: str) -> dict | None:
    try:
        payload, sig = token.split(".", 1)
        expected = _b64(hmac.new(_SECRET, payload.encode(), hashlib.sha256).digest())
        if not hmac.compare_digest(sig, expected):
            return None
        data = json.loads(_unb64(payload))
        return data if data.get("exp", 0) > time.time() else None
    except Exception:
        return None


def current_investigator(authorization: str | None = Header(default=None),
                         db: Session = Depends(get_db)) -> T.Investigator:
    """FastAPI dependency: the signed-in investigator, or 401."""
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "Sign in required.")
    data = _read_token(authorization[7:].strip())
    inv = db.get(T.Investigator, data["sub"]) if data else None
    if inv is None or not inv.active:
        raise HTTPException(401, "Your session has expired. Please sign in again.")
    return inv
