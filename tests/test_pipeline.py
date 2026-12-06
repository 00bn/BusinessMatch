import numpy as np
from sqlalchemy import select

from app.models import Tender, TenderPassage
from matching.chunking import CHUNK_MAX_TOKENS
from pipeline.import_job import CURRENT_EMBEDDING_MODEL, import_releases, parse_release, rebuild_passages


class _FakeEmbedder:
    def embed(self, texts: list[str]) -> np.ndarray:
        rng = np.random.default_rng(0)
        return rng.random((len(texts), 384)).astype(np.float32)

    def count_tokens(self, text: str) -> int:
        return len(text.split())


def _long_description(sentences: int = 40) -> str:
    # 40 sentences x 10 tokens = 400 tokens, well over MiniLM's 256.
    return " ".join(f"Sentence {i} describes part of the required scope here." for i in range(sentences))


def _release(ocid: str, date: str, title: str = "Title", description: str = "Description", **overrides) -> dict:
    tender = {
        "title": title,
        "description": description,
        "status": "active",
        "value": {"amount": 1000, "currency": "GBP"},
        "tenderPeriod": {"endDate": "2099-01-01T00:00:00Z"},
        "datePublished": date,
        "documents": [{"url": "https://example.test/notice"}],
    }
    tender.update(overrides.pop("tender_overrides", {}))
    release = {
        "ocid": ocid,
        "date": date,
        "buyer": {"name": "Example Buyer"},
        "tender": tender,
    }
    release.update(overrides)
    return release


def test_parse_release_maps_ocds_fields():
    fields = parse_release(_release("ocds-1", "2026-01-01T00:00:00Z"))
    assert fields["ocid"] == "ocds-1"
    assert fields["title"] == "Title"
    assert fields["buyer"] == "Example Buyer"
    assert fields["value"] == 1000
    assert fields["currency"] == "GBP"
    assert fields["missing_fields"] == []


def test_parse_release_flags_missing_fields_without_dropping():
    release = _release("ocds-2", "2026-01-01T00:00:00Z", tender_overrides={})
    del release["tender"]["documents"]
    release["buyer"] = {}
    fields = parse_release(release)

    assert "buyer" in fields["missing_fields"]
    assert "source_url" in fields["missing_fields"]
    # the row itself is still fully formed, just flagged
    assert fields["ocid"] == "ocds-2"


def test_import_releases_dedupes_by_ocid_keeping_latest(db_session, monkeypatch):
    monkeypatch.setattr("pipeline.import_job.get_embedder", lambda: _FakeEmbedder())

    older = _release("ocds-dup", "2026-01-01T00:00:00Z", title="Old title")
    newer = _release("ocds-dup", "2026-02-01T00:00:00Z", title="New title")

    stats = import_releases(db_session, [older, newer])

    assert stats["created"] == 1
    tenders = db_session.scalars(select(Tender).where(Tender.ocid == "ocds-dup")).all()
    assert len(tenders) == 1
    assert tenders[0].title == "New title"


def test_import_releases_never_drops_row_for_missing_fields(db_session, monkeypatch):
    monkeypatch.setattr("pipeline.import_job.get_embedder", lambda: _FakeEmbedder())

    release = _release("ocds-missing", "2026-01-01T00:00:00Z")
    release["buyer"] = {}

    stats = import_releases(db_session, [release])

    assert stats["created"] == 1
    tender = db_session.scalar(select(Tender).where(Tender.ocid == "ocds-missing"))
    assert tender is not None
    assert "buyer" in tender.missing_fields


def test_import_releases_embeds_passages(db_session, monkeypatch):
    monkeypatch.setattr("pipeline.import_job.get_embedder", lambda: _FakeEmbedder())

    import_releases(db_session, [_release("ocds-embed", "2026-01-01T00:00:00Z")])

    tender = db_session.scalar(select(Tender).where(Tender.ocid == "ocds-embed"))
    passages = db_session.scalars(select(TenderPassage).where(TenderPassage.tender_id == tender.id)).all()

    assert len(passages) == 2  # title + description
    assert all(p.embedding_model == CURRENT_EMBEDDING_MODEL for p in passages)
    assert all(len(p.embedding) == 384 for p in passages)


def test_import_chunks_a_long_description_so_all_of_it_is_embedded(db_session, monkeypatch):
    monkeypatch.setattr("pipeline.import_job.get_embedder", lambda: _FakeEmbedder())
    description = _long_description()

    import_releases(db_session, [_release("ocds-long", "2026-01-01T00:00:00Z", description=description)])

    tender = db_session.scalar(select(Tender).where(Tender.ocid == "ocds-long"))
    texts = [p.passage_text for p in db_session.scalars(
        select(TenderPassage).where(TenderPassage.tender_id == tender.id)
    ).all()]

    assert "Title" in texts
    chunks = [t for t in texts if t != "Title"]
    assert len(chunks) >= 2
    assert all(len(c.split()) <= CHUNK_MAX_TOKENS for c in chunks)
    # every sentence of the description made it into some chunk
    for i in range(40):
        assert any(f"Sentence {i} describes" in c for c in chunks)


def test_rebuild_passages_rechunks_and_reembeds_existing_tenders(db_session, monkeypatch):
    # A tender stored the old way: the whole long description as one passage,
    # embedded by a different model revision.
    tender = Tender(ocid="ocds-old", title="Old tender", description=_long_description(), missing_fields=[])
    db_session.add(tender)
    db_session.flush()
    db_session.add(TenderPassage(
        tender_id=tender.id, passage_text=tender.description,
        embedding=[0.0] * 384, embedding_model="old-model@rev",
    ))
    db_session.commit()
    monkeypatch.setattr("pipeline.import_job.get_embedder", lambda: _FakeEmbedder())

    stats = rebuild_passages(db_session)

    passages = db_session.scalars(select(TenderPassage).where(TenderPassage.tender_id == tender.id)).all()
    assert stats["tenders"] == 1
    assert stats["passages"] == len(passages)
    assert len(passages) >= 3  # title + at least two description chunks
    assert all(p.embedding_model == CURRENT_EMBEDDING_MODEL for p in passages)
    assert all(len(p.passage_text.split()) <= CHUNK_MAX_TOKENS for p in passages)


def test_seeding_fills_missing_services_but_never_overwrites_edited_ones(db_session):
    from app.models import Company
    from pipeline.seed_companies import SEED_COMPANIES, seed_companies

    db_session.add(Company(name="Farnek", description="old", services=[]))
    db_session.add(Company(name="Masdar", description="old", services=["My own service line"]))
    db_session.commit()

    seed_companies(db_session)

    by_name = {c.name: c for c in db_session.query(Company).all()}
    expected = {name: services for name, _description, services in SEED_COMPANIES}
    assert by_name["Farnek"].services == expected["Farnek"]
    assert by_name["Masdar"].services == ["My own service line"]
    assert by_name["DP World"].services == expected["DP World"]
    assert len(by_name) == len(SEED_COMPANIES)
