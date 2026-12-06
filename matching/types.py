from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timezone


def ensure_utc(dt: datetime | None) -> datetime | None:
    """Stored datetimes are always UTC, but SQLite (used in tests) drops
    tzinfo on round-trip, unlike Postgres' timestamptz. Normalise so callers
    can always safely compare against datetime.now(timezone.utc)."""
    if dt is not None and dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


@dataclass
class TenderMatch:
    tender_id: uuid.UUID
    ocid: str
    title: str
    buyer: str | None
    value: float | None
    currency: str | None
    deadline: datetime | None
    source_url: str | None
    missing_fields: list[str]
    # Raw similarity from the ranker (cosine, 0-1 in practice). How closely the
    # tender's text matches the profile -- not a probability of winning.
    score: float
    # Semantic ranker only: the description chunk that scored best, so the UI
    # can show why the tender matched. None when the title was the best match
    # (it's already on screen) and always None for the keyword baseline.
    matched_on: str | None = None
