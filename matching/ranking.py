from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

import numpy as np

from app.models import Tender, TenderPassage
from matching.embeddings import MODEL_NAME, MODEL_REVISION, get_embedder
from matching.tenders import all_tenders
from matching.types import TenderMatch, ensure_utc

CURRENT_EMBEDDING_MODEL = f"{MODEL_NAME}@{MODEL_REVISION}"


def _unit_rows(vectors: np.ndarray) -> np.ndarray:
    """Scale each row to length 1; an all-zero row stays zero (scores 0)."""
    norms = np.linalg.norm(vectors, axis=1, keepdims=True)
    return vectors / np.clip(norms, 1e-12, None)


def _best_cosine(query_units: np.ndarray, vector: np.ndarray) -> float:
    """Highest cosine similarity between `vector` and any profile query."""
    norm = np.linalg.norm(vector)
    if norm == 0:
        return 0.0
    return float(np.max(query_units @ vector) / norm)


def _to_match(tender: Tender, score: float, matched_on: str | None) -> TenderMatch:
    return TenderMatch(
        tender_id=tender.id,
        ocid=tender.ocid,
        title=tender.title,
        buyer=tender.buyer,
        value=tender.value,
        currency=tender.currency,
        deadline=ensure_utc(tender.deadline),
        source_url=tender.source_url,
        missing_fields=tender.missing_fields,
        score=score,
        matched_on=matched_on,
    )


def rank_tenders_semantic(db: Session, profile: str | list[str], top_n: int = 10) -> list[TenderMatch]:
    """Rank tenders (open and closed alike -- filtering by status happens at
    the API layer) by cosine similarity between the company profile and each
    tender's passages: its title plus its description chunks (see
    matching/chunking.py).

    `profile` is one text or several (a company's service lines, see
    matching.profiler.ranking_queries); each is embedded separately. A tender
    scores as its best (profile query, passage) pair, so neither boilerplate
    in a long description nor the company's other services dilute a strong
    match."""
    queries = [profile] if isinstance(profile, str) else list(profile)
    if not queries:
        return []
    embedder = get_embedder()
    query_units = _unit_rows(np.asarray(embedder.embed(queries), dtype=np.float32))

    tender_ids = {t.id for t in all_tenders(db)}
    if not tender_ids:
        return []

    passages = db.scalars(
        select(TenderPassage)
        .options(selectinload(TenderPassage.tender))
        .where(
            TenderPassage.tender_id.in_(tender_ids),
            TenderPassage.embedding_model == CURRENT_EMBEDDING_MODEL,
        )
    ).all()

    # Passages are linked to their tender by tender_id; keep each tender's best.
    best: dict[object, tuple[float, TenderPassage]] = {}
    for passage in passages:
        score = _best_cosine(query_units, np.asarray(passage.embedding, dtype=np.float32))
        if passage.tender_id not in best or score > best[passage.tender_id][0]:
            best[passage.tender_id] = (score, passage)

    ranked = sorted(best.values(), key=lambda item: item[0], reverse=True)[:top_n]
    matches = []
    for score, passage in ranked:
        tender = passage.tender
        matched_on = None if passage.passage_text == tender.title else passage.passage_text
        matches.append(_to_match(tender, score, matched_on))
    return matches
