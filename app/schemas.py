from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict


class CompanySummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    description: str


class CompanyCreate(BaseModel):
    name: str
    description: str = ""
    services: list[str] = []


class CompanyUpdate(BaseModel):
    name: str
    description: str
    # One service per entry. Omitted (None) leaves the stored services as they
    # are; an empty list clears them.
    services: list[str] | None = None


class LabelOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    value: str
    suggested: bool
    confirmed: bool


class CompanyDetail(BaseModel):
    id: uuid.UUID
    name: str
    description: str
    services: list[str]
    labels: dict[str, list[LabelOut]]


class ConfirmLabelsRequest(BaseModel):
    confirmed_ids: list[str] = []


class TenderMatchOut(BaseModel):
    tender_id: uuid.UUID
    ocid: str
    title: str
    buyer: str | None
    value: float | None
    currency: str | None
    deadline: datetime | None
    source_url: str | None
    missing_fields: list[str]
    # Raw ranker similarity, kept for eval/debugging.
    score: float
    # What the UI shows: score on a 0-100 scale. Relevance to the profile,
    # not a probability of winning.
    relevance: int
    # Description chunk that matched best (semantic method only), else None.
    matched_on: str | None
    category: str
    is_open: bool
    is_high_fit: bool
    is_closing_soon: bool
    days_left: int | None


class RecommendationsResponse(BaseModel):
    counts: dict[str, int]
    categories: list[str]
    buyers: list[str]
    page: int
    total_pages: int
    total_filtered: int
    page_size: int
    range_start: int
    range_end: int
    # A row is high fit when its relevance is above this.
    high_fit_min_relevance: int
    # Tenders below this relevance are left out (0 = none left out).
    min_relevance: int
    rows: list[TenderMatchOut]
