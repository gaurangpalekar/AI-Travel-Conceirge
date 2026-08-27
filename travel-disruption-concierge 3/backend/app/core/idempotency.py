"""Idempotency primitives.

Two layers:
  * a durable `idempotency_keys` table - survives restarts, is the source of truth
  * a short-lived Redis lock - stops two workers racing on the same key
"""
from __future__ import annotations

import hashlib
from contextlib import contextmanager
from typing import Iterator

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import IdempotencyKey


def make_key(*parts: str) -> str:
    raw = "|".join(str(p) for p in parts)
    if len(raw) <= 150:
        return raw
    return hashlib.sha256(raw.encode()).hexdigest()


def claim(db: Session, key: str, scope: str, result: dict | None = None) -> bool:
    """Return True when this caller won the claim, False when it already existed."""
    existing = db.get(IdempotencyKey, key)
    if existing is not None:
        return False
    record = IdempotencyKey(key=key, scope=scope, result=result or {})
    db.add(record)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        return False
    return True


def stored_result(db: Session, key: str) -> dict | None:
    record = db.get(IdempotencyKey, key)
    return record.result if record else None


def remember(db: Session, key: str, scope: str, result: dict) -> None:
    record = db.get(IdempotencyKey, key)
    if record is None:
        db.add(IdempotencyKey(key=key, scope=scope, result=result))
    else:
        record.result = result
    db.flush()


@contextmanager
def redis_lock(redis_client, name: str, ttl_seconds: int = 120) -> Iterator[bool]:
    """Best-effort distributed lock. Yields False when someone else holds it."""
    if redis_client is None:
        yield True
        return
    token = hashlib.sha1(name.encode()).hexdigest()
    acquired = False
    try:
        acquired = bool(redis_client.set(f"lock:{name}", token, nx=True, ex=ttl_seconds))
        yield acquired
    finally:
        if acquired:
            try:
                redis_client.delete(f"lock:{name}")
            except Exception:  # pragma: no cover - lock cleanup is best effort
                pass
