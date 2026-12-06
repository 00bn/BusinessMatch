from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.db import SessionLocal, engine, ensure_schema
from app.models import Tender, TenderPassage
from matching.chunking import chunk_text
from matching.embeddings import MODEL_NAME, MODEL_REVISION, Embedder, get_embedder

CURRENT_EMBEDDING_MODEL = f"{MODEL_NAME}@{MODEL_REVISION}"

EXPECTED_FIELDS = ("title", "description", "buyer", "value", "currency", "deadline", "source_url")


def _parse_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def _source_url(tender: dict) -> str | None:
    for document in tender.get("documents", []) or []:
        url = document.get("url")
        if url:
            return url
    return None


def parse_release(release: dict) -> dict:
    """Map one OCDS release to the Tender fields we store, flagging any
    expected field that's missing rather than dropping the release."""
    tender = release.get("tender", {}) or {}
    buyer = (release.get("buyer") or {}).get("name")
    value_block = tender.get("value") or {}

    fields = {
        "ocid": release.get("ocid"),
        "title": tender.get("title") or "",
        "description": tender.get("description") or "",
        "buyer": buyer,
        "value": value_block.get("amount"),
        "currency": value_block.get("currency"),
        "publish_date": _parse_datetime(tender.get("datePublished") or release.get("date")),
        "deadline": _parse_datetime((tender.get("tenderPeriod") or {}).get("endDate")),
        "status": tender.get("status"),
        "source_url": _source_url(tender),
        "source_updated_at": _parse_datetime(release.get("date")),
    }

    fields["missing_fields"] = [name for name in EXPECTED_FIELDS if not fields.get(name)]
    return fields


def _passage_texts(title: str, description: str, embedder: Embedder) -> list[str]:
    """The title, then the description cut into chunks the model reads in
    full (see matching/chunking.py). Short text stays a single passage."""
    return chunk_text(title, embedder.count_tokens) + chunk_text(description, embedder.count_tokens)


def _embed_and_store(db: Session, embedder: Embedder, pending: list[tuple[Tender, list[str]]]) -> int:
    all_texts = [text for _, texts in pending for text in texts]
    if not all_texts:
        return 0
    vectors = embedder.embed(all_texts)
    offset = 0
    for tender, texts in pending:
        for text in texts:
            db.add(
                TenderPassage(
                    tender_id=tender.id,
                    passage_text=text,
                    embedding=vectors[offset],
                    embedding_model=CURRENT_EMBEDDING_MODEL,
                )
            )
            offset += 1
    return len(all_texts)


def load_releases(path: Path) -> list[dict]:
    releases: list[dict] = []
    for json_path in sorted(path.glob("*.json")):
        data = json.loads(json_path.read_text())
        if isinstance(data, dict) and "releases" in data:
            releases.extend(data["releases"])
        elif isinstance(data, dict):
            releases.append(data)
    return releases


def _latest_per_ocid(releases: list[dict]) -> dict[str, dict]:
    latest: dict[str, dict] = {}
    for release in releases:
        ocid = release.get("ocid")
        if not ocid:
            continue
        date = _parse_datetime(release.get("date")) or datetime.min.replace(tzinfo=timezone.utc)
        current = latest.get(ocid)
        if current is None:
            latest[ocid] = release
            continue
        current_date = _parse_datetime(current.get("date")) or datetime.min.replace(tzinfo=timezone.utc)
        if date > current_date:
            latest[ocid] = release
    return latest


def import_releases(db: Session, releases: list[dict]) -> dict[str, int]:
    """Upsert releases by ocid (keeping the latest), rebuilding passages and
    embeddings for anything new or updated. Never drops a row for missing
    fields -- they're recorded in Tender.missing_fields instead."""
    stats = {"created": 0, "updated": 0, "skipped": 0}
    embedder = get_embedder()
    pending_passages: list[tuple[Tender, list[str]]] = []

    for ocid, release in _latest_per_ocid(releases).items():
        fields = parse_release(release)
        existing = db.scalar(select(Tender).where(Tender.ocid == ocid))

        if existing is None:
            tender = Tender(**fields)
            db.add(tender)
            db.flush()
            pending_passages.append((tender, _passage_texts(fields["title"], fields["description"], embedder)))
            stats["created"] += 1
            continue

        new_updated_at = fields["source_updated_at"]
        if existing.source_updated_at is not None and new_updated_at is not None and new_updated_at <= existing.source_updated_at:
            stats["skipped"] += 1
            continue

        for key, value in fields.items():
            setattr(existing, key, value)
        existing.passages.clear()
        db.flush()
        pending_passages.append((existing, _passage_texts(fields["title"], fields["description"], embedder)))
        stats["updated"] += 1

    _embed_and_store(db, embedder, pending_passages)
    db.commit()
    return stats


def rebuild_passages(db: Session) -> dict[str, int]:
    """Re-chunk and re-embed every tender already in the database, from its
    stored title and description (no OCDS files needed).

    A normal import skips tenders whose source hasn't changed, so run this
    after changing the chunking rules or MODEL_REVISION. One transaction:
    either every tender is rebuilt or nothing changes."""
    embedder = get_embedder()
    tenders = list(db.scalars(select(Tender)).all())
    db.execute(delete(TenderPassage))
    pending = [(t, _passage_texts(t.title, t.description, embedder)) for t in tenders]
    passages = _embed_and_store(db, embedder, pending)
    db.commit()
    return {"tenders": len(tenders), "passages": passages}


def main() -> None:
    parser = argparse.ArgumentParser(description="Import OCDS tender releases into the database.")
    parser.add_argument("--path", type=Path, help="Directory of OCDS JSON files")
    parser.add_argument(
        "--rebuild-passages",
        action="store_true",
        help="Re-chunk and re-embed every tender already in the database "
        "(run after changing the chunking rules or MODEL_REVISION)",
    )
    args = parser.parse_args()
    if args.path is None and not args.rebuild_passages:
        parser.error("give --path, --rebuild-passages, or both")

    ensure_schema(engine)
    db = SessionLocal()
    try:
        if args.path is not None:
            releases = load_releases(args.path)
            stats = import_releases(db, releases)
            print(f"Loaded {len(releases)} releases from {args.path}")
            print(
                f"Created: {stats['created']}, updated: {stats['updated']}, "
                f"skipped (not newer): {stats['skipped']}"
            )
        if args.rebuild_passages:
            rebuilt = rebuild_passages(db)
            print(f"Rebuilt passages: {rebuilt['passages']} passages for {rebuilt['tenders']} tenders")
    finally:
        db.close()


if __name__ == "__main__":
    main()
