from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Tender


def all_tenders(db: Session) -> list[Tender]:
    """Every tender, open or closed. Both rankers rank over all of them;
    open/closed is a filter applied at the API layer (see
    app/routes/recommendations.py), not an exclusion baked into ranking."""
    return list(db.scalars(select(Tender)).all())
