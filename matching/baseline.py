from __future__ import annotations

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
from sqlalchemy.orm import Session

from app.models import Tender
from matching.tenders import all_tenders
from matching.types import TenderMatch, ensure_utc


def _to_match(tender: Tender, score: float) -> TenderMatch:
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
    )


def rank_tenders_keyword(db: Session, profile: str | list[str], top_n: int = 10) -> list[TenderMatch]:
    """TF-IDF keyword baseline, returning the same TenderMatch shape as the
    semantic ranker so the two are directly comparable in eval/. Takes the
    same profile input; several profile texts (service lines) are joined into
    one keyword query."""
    tenders = all_tenders(db)
    if not tenders:
        return []
    profile_text = profile if isinstance(profile, str) else "\n".join(profile)

    corpus = [f"{t.title}\n{t.description}" for t in tenders]
    vectorizer = TfidfVectorizer()
    tfidf = vectorizer.fit_transform(corpus + [profile_text])
    similarities = cosine_similarity(tfidf[-1], tfidf[:-1]).flatten()

    scored = list(zip(tenders, similarities))
    scored.sort(key=lambda pair: pair[1], reverse=True)
    return [_to_match(tender, float(score)) for tender, score in scored[:top_n]]
