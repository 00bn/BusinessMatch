from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import LABEL_TYPES, Company, CompanyProfileLabel
from app.schemas import (
    CompanyCreate,
    CompanyDetail,
    CompanySummary,
    CompanyUpdate,
    ConfirmLabelsRequest,
    LabelOut,
)
from matching.profiler import normalise_services, suggest_labels

router = APIRouter(prefix="/api")


def _get_company_or_404(db: Session, company_id: uuid.UUID) -> Company:
    company = db.get(Company, company_id)
    if company is None:
        raise HTTPException(status_code=404, detail="Company not found")
    return company


def _company_detail(db: Session, company: Company) -> CompanyDetail:
    labels = db.scalars(
        select(CompanyProfileLabel).where(CompanyProfileLabel.company_id == company.id)
    ).all()
    grouped = {
        label_type: [LabelOut.model_validate(label) for label in labels if label.label_type == label_type]
        for label_type in LABEL_TYPES
    }
    return CompanyDetail(
        id=company.id,
        name=company.name,
        description=company.description,
        services=company.services or [],
        labels=grouped,
    )


@router.get("/companies", response_model=list[CompanySummary])
def list_companies(db: Session = Depends(get_db)) -> list[Company]:
    return list(db.scalars(select(Company).order_by(Company.name)).all())


@router.post("/companies", response_model=CompanySummary, status_code=201)
def create_company(payload: CompanyCreate, db: Session = Depends(get_db)) -> Company:
    company = Company(
        name=payload.name,
        description=payload.description,
        services=normalise_services(payload.services),
    )
    db.add(company)
    db.commit()
    db.refresh(company)
    return company


@router.get("/companies/{company_id}", response_model=CompanyDetail)
def get_company(company_id: uuid.UUID, db: Session = Depends(get_db)) -> CompanyDetail:
    company = _get_company_or_404(db, company_id)
    return _company_detail(db, company)


@router.put("/companies/{company_id}", response_model=CompanyDetail)
def update_company(company_id: uuid.UUID, payload: CompanyUpdate, db: Session = Depends(get_db)) -> CompanyDetail:
    company = _get_company_or_404(db, company_id)
    company.name = payload.name
    company.description = payload.description
    if payload.services is not None:
        company.services = normalise_services(payload.services)

    db.execute(
        delete(CompanyProfileLabel).where(
            CompanyProfileLabel.company_id == company.id,
            CompanyProfileLabel.confirmed.is_(False),
        )
    )

    suggestions = suggest_labels(payload.description)
    for label_type, values in suggestions.items():
        for value in values:
            db.add(
                CompanyProfileLabel(
                    company_id=company.id,
                    label_type=label_type,
                    value=value,
                    suggested=True,
                    confirmed=False,
                )
            )
    db.commit()
    return _company_detail(db, company)


@router.post("/companies/{company_id}/confirm", response_model=CompanyDetail)
def confirm_labels(
    company_id: uuid.UUID, payload: ConfirmLabelsRequest, db: Session = Depends(get_db)
) -> CompanyDetail:
    company = _get_company_or_404(db, company_id)
    labels = db.scalars(
        select(CompanyProfileLabel).where(CompanyProfileLabel.company_id == company.id)
    ).all()
    confirmed_ids = set(payload.confirmed_ids)
    for label in labels:
        label.confirmed = str(label.id) in confirmed_ids
    db.commit()
    return _company_detail(db, company)
