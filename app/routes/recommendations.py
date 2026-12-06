from __future__ import annotations

import csv
import io
import uuid
from datetime import datetime, timezone
from typing import Callable

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Company, CompanyProfileLabel
from app.schemas import RecommendationsResponse, TenderMatchOut
from matching.baseline import rank_tenders_keyword
from matching.profiler import load_vocabulary, ranking_queries, suggest_labels
from matching.ranking import rank_tenders_semantic
from matching.types import TenderMatch

router = APIRouter(prefix="/api")

RANKERS = {
    "semantic": rank_tenders_semantic,
    "keyword": rank_tenders_keyword,
}

# A tender is "high fit" when its relevance (0-100, see _relevance) is above
# this. Relevance to the profile, not a probability of winning. Sent to the
# UI in the response so its label always matches the rule.
HIGH_FIT_MIN_RELEVANCE = 30
# Tenders below this relevance are left out of the recommendations entirely
# (list, counts and CSV), per ranking method. Semantic only: keyword (TF-IDF)
# scores run far lower -- even each company's best keyword match is often
# under 20 -- so the same floor would leave most companies with no keyword
# results to compare against.
MIN_RELEVANCE = {"semantic": 20, "keyword": 0}
CLOSING_SOON_DAYS = 30
DEFAULT_PAGE_SIZE = 10


class _Entry:
    __slots__ = ("match", "category", "is_open", "is_high_fit", "is_closing_soon", "days_left")

    def __init__(
        self,
        match: TenderMatch,
        category: str,
        is_open: bool,
        is_high_fit: bool,
        is_closing_soon: bool,
        days_left: int | None,
    ):
        self.match = match
        self.category = category
        self.is_open = is_open
        self.is_high_fit = is_high_fit
        self.is_closing_soon = is_closing_soon
        self.days_left = days_left


def _relevance(score: float) -> int:
    """Similarity as a 0-100 relevance number for display. Deliberately not
    a percentage: it is not a probability of winning the tender."""
    return round(min(max(score, 0.0), 1.0) * 100)


def _profile(db: Session, company: Company) -> list[str]:
    """The company's service lines, or (when it has none) its description
    plus confirmed labels. Both rankers get this same input."""
    confirmed_values = db.scalars(
        select(CompanyProfileLabel.value).where(
            CompanyProfileLabel.company_id == company.id,
            CompanyProfileLabel.confirmed.is_(True),
        )
    ).all()
    return ranking_queries(company.description, company.services or [], list(confirmed_values))


def _is_high_fit(score: float) -> bool:
    return _relevance(score) > HIGH_FIT_MIN_RELEVANCE


def _is_open(deadline: datetime | None, now: datetime) -> bool:
    return deadline is None or deadline >= now


def _is_closing_soon(deadline: datetime | None, now: datetime) -> bool:
    if deadline is None:
        return False
    return (deadline - now).days <= CLOSING_SOON_DAYS


def _category(match: TenderMatch, vocabulary: dict) -> str:
    sectors = suggest_labels(match.title, vocabulary).get("sector", [])
    return sectors[0] if sectors else "General"


def _get_company_or_404(db: Session, company_id: uuid.UUID) -> Company:
    company = db.get(Company, company_id)
    if company is None:
        raise HTTPException(status_code=404, detail="Company not found")
    return company


def _ranked_and_filtered(
    db: Session,
    company: Company,
    method: str,
    status: str,
    tab: str,
    search: str | None,
    category: str | None,
    buyer: str | None,
    sort: str,
) -> tuple[list[_Entry], dict[str, int], list[str], list[str]]:
    """Shared ranking + filtering pipeline for both the JSON endpoint and CSV export."""
    rank = RANKERS.get(method)
    if rank is None:
        raise HTTPException(status_code=400, detail=f"Unknown method: {method!r}")

    all_matches = rank(db, _profile(db, company), top_n=1000)
    # Ranking itself covers every tender (see matching/tenders.py); dropping
    # low-relevance ones is a recommendations decision, made here.
    min_relevance = MIN_RELEVANCE[method]
    all_matches = [m for m in all_matches if _relevance(m.score) >= min_relevance]
    vocabulary = load_vocabulary()
    now = datetime.now(timezone.utc)

    entries = [
        _Entry(
            match=match,
            category=_category(match, vocabulary),
            is_open=_is_open(match.deadline, now),
            is_high_fit=_is_high_fit(match.score),
            is_closing_soon=_is_closing_soon(match.deadline, now),
            days_left=(match.deadline - now).days if match.deadline else None,
        )
        for match in all_matches
    ]

    # Open/closed is the outermost scope -- counts, categories, and buyers
    # below are all relative to whichever scope is selected.
    status_predicates: dict[str, Callable[[_Entry], bool]] = {
        "open": lambda e: e.is_open,
        "closed": lambda e: not e.is_open,
    }
    status_predicate = status_predicates.get(status)
    entries = entries if status_predicate is None else [e for e in entries if status_predicate(e)]

    counts = {
        "all": len(entries),
        "high_fit": sum(1 for e in entries if e.is_high_fit),
        "closing_soon": sum(1 for e in entries if e.is_closing_soon),
        "needs_review": sum(1 for e in entries if e.match.missing_fields),
    }
    categories = sorted({e.category for e in entries})
    buyers = sorted({e.match.buyer for e in entries if e.match.buyer})

    tab_predicates: dict[str, Callable[[_Entry], bool]] = {
        "high_fit": lambda e: e.is_high_fit,
        "closing_soon": lambda e: e.is_closing_soon,
        "needs_review": lambda e: bool(e.match.missing_fields),
    }
    predicate = tab_predicates.get(tab)
    filtered = entries if predicate is None else [e for e in entries if predicate(e)]

    if search:
        needle = search.lower()
        filtered = [
            e
            for e in filtered
            if needle in e.match.title.lower() or needle in (e.match.buyer or "").lower()
        ]
    if category:
        filtered = [e for e in filtered if e.category == category]
    if buyer:
        filtered = [e for e in filtered if e.match.buyer == buyer]

    if sort == "deadline":
        filtered.sort(key=lambda e: (e.match.deadline is None, e.match.deadline))
    # "relevance" (default): keep the ranker's own score-sorted order

    return filtered, counts, categories, buyers


def _to_row(entry: _Entry) -> TenderMatchOut:
    match = entry.match
    return TenderMatchOut(
        tender_id=match.tender_id,
        ocid=match.ocid,
        title=match.title,
        buyer=match.buyer,
        value=match.value,
        currency=match.currency,
        deadline=match.deadline,
        source_url=match.source_url,
        missing_fields=match.missing_fields,
        score=match.score,
        relevance=_relevance(match.score),
        matched_on=match.matched_on,
        category=entry.category,
        is_open=entry.is_open,
        is_high_fit=entry.is_high_fit,
        is_closing_soon=entry.is_closing_soon,
        days_left=entry.days_left,
    )


@router.get("/companies/{company_id}/recommendations", response_model=RecommendationsResponse)
def recommendations(
    company_id: uuid.UUID,
    method: str = "semantic",
    status: str = "open",
    tab: str = "all",
    search: str | None = None,
    category: str | None = None,
    buyer: str | None = None,
    sort: str = "relevance",
    page: int = Query(1, ge=1),
    page_size: int = Query(DEFAULT_PAGE_SIZE, ge=1, le=100),
    db: Session = Depends(get_db),
) -> RecommendationsResponse:
    company = _get_company_or_404(db, company_id)
    filtered, counts, categories, buyers = _ranked_and_filtered(
        db, company, method, status, tab, search, category, buyer, sort
    )

    total_pages = max((len(filtered) + page_size - 1) // page_size, 1)
    page = min(page, total_pages)
    start = (page - 1) * page_size
    page_entries = filtered[start : start + page_size]

    return RecommendationsResponse(
        counts=counts,
        categories=categories,
        buyers=buyers,
        page=page,
        total_pages=total_pages,
        total_filtered=len(filtered),
        page_size=page_size,
        range_start=start + 1 if page_entries else 0,
        range_end=start + len(page_entries),
        high_fit_min_relevance=HIGH_FIT_MIN_RELEVANCE,
        min_relevance=MIN_RELEVANCE[method],
        rows=[_to_row(e) for e in page_entries],
    )


@router.get("/companies/{company_id}/recommendations/export")
def export_recommendations(
    company_id: uuid.UUID,
    method: str = "semantic",
    status: str = "open",
    tab: str = "all",
    search: str | None = None,
    category: str | None = None,
    buyer: str | None = None,
    sort: str = "relevance",
    db: Session = Depends(get_db),
) -> StreamingResponse:
    company = _get_company_or_404(db, company_id)
    filtered, _counts, _categories, _buyers = _ranked_and_filtered(
        db, company, method, status, tab, search, category, buyer, sort
    )

    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(
        [
            "Title",
            "Buyer",
            "Category",
            "Relevance (0-100)",
            "Matched On",
            "Status",
            "Deadline",
            "Value",
            "Currency",
            "Missing Fields",
            "Source URL",
        ]
    )
    for entry in filtered:
        match = entry.match
        writer.writerow(
            [
                match.title,
                match.buyer or "",
                entry.category,
                _relevance(match.score),
                match.matched_on or "",
                "Open" if entry.is_open else "Closed",
                match.deadline.date().isoformat() if match.deadline else "",
                match.value if match.value is not None else "",
                match.currency or "",
                "; ".join(match.missing_fields),
                match.source_url or "",
            ]
        )
    buffer.seek(0)

    safe_name = "".join(c if c.isalnum() else "_" for c in company.name) or "recommendations"
    headers = {"Content-Disposition": f'attachment; filename="{safe_name}_recommendations.csv"'}
    return StreamingResponse(iter([buffer.getvalue()]), media_type="text/csv", headers=headers)
