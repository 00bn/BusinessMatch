from datetime import datetime, timedelta, timezone

import numpy as np
import pytest

from app.models import Tender, TenderPassage
from matching.baseline import rank_tenders_keyword
from matching.ranking import CURRENT_EMBEDDING_MODEL, rank_tenders_semantic

FUTURE = datetime.now(timezone.utc) + timedelta(days=30)
PAST = datetime.now(timezone.utc) - timedelta(days=1)


def _unit_vector(index: int, dim: int = 384) -> list[float]:
    vec = [0.0] * dim
    vec[index] = 1.0
    return vec


def _add_tender(db, *, ocid, title, description, deadline, embedding, embedding_model=CURRENT_EMBEDDING_MODEL):
    tender = Tender(
        ocid=ocid,
        title=title,
        description=description,
        buyer="Buyer",
        deadline=deadline,
        missing_fields=[],
    )
    db.add(tender)
    db.flush()
    db.add(
        TenderPassage(
            tender_id=tender.id,
            passage_text=f"{title}\n{description}",
            embedding=embedding,
            embedding_model=embedding_model,
        )
    )
    db.commit()
    return tender


def test_semantic_ranker_orders_by_cosine_similarity(db_session, monkeypatch):
    close_match = _add_tender(
        db_session, ocid="ocds-close", title="Cloud software", description="cloud",
        deadline=FUTURE, embedding=_unit_vector(0),
    )
    far_match = _add_tender(
        db_session, ocid="ocds-far", title="Road maintenance", description="roads",
        deadline=FUTURE, embedding=_unit_vector(1),
    )

    class _FakeEmbedder:
        def embed(self, texts):
            return np.array([_unit_vector(0)], dtype=np.float32)

    monkeypatch.setattr("matching.ranking.get_embedder", lambda: _FakeEmbedder())

    matches = rank_tenders_semantic(db_session, "cloud software profile")

    assert [m.ocid for m in matches] == ["ocds-close", "ocds-far"]
    assert matches[0].score > matches[1].score


def test_semantic_ranker_includes_expired_tenders(db_session, monkeypatch):
    # Open/closed is a filter applied at the API layer, not an exclusion
    # inside the ranker -- see app/routes/recommendations.py.
    _add_tender(
        db_session, ocid="ocds-expired", title="Expired", description="expired",
        deadline=PAST, embedding=_unit_vector(0),
    )

    class _FakeEmbedder:
        def embed(self, texts):
            return np.array([_unit_vector(0)], dtype=np.float32)

    monkeypatch.setattr("matching.ranking.get_embedder", lambda: _FakeEmbedder())

    matches = rank_tenders_semantic(db_session, "anything")
    assert [m.ocid for m in matches] == ["ocds-expired"]


def test_semantic_ranker_ignores_passages_from_other_embedding_models(db_session, monkeypatch):
    _add_tender(
        db_session, ocid="ocds-stale", title="Stale model", description="stale",
        deadline=FUTURE, embedding=_unit_vector(0), embedding_model="some-other-model@rev",
    )

    class _FakeEmbedder:
        def embed(self, texts):
            return np.array([_unit_vector(0)], dtype=np.float32)

    monkeypatch.setattr("matching.ranking.get_embedder", lambda: _FakeEmbedder())

    matches = rank_tenders_semantic(db_session, "anything")
    assert matches == []


def test_semantic_ranker_scores_tender_by_best_passage(db_session, monkeypatch):
    tender = _add_tender(
        db_session, ocid="ocds-multi", title="Mixed", description="mixed",
        deadline=FUTURE, embedding=_unit_vector(1),
    )
    db_session.add(
        TenderPassage(
            tender_id=tender.id,
            passage_text="a strong match passage",
            embedding=_unit_vector(0),
            embedding_model=CURRENT_EMBEDDING_MODEL,
        )
    )
    db_session.commit()

    class _FakeEmbedder:
        def embed(self, texts):
            return np.array([_unit_vector(0)], dtype=np.float32)

    monkeypatch.setattr("matching.ranking.get_embedder", lambda: _FakeEmbedder())

    matches = rank_tenders_semantic(db_session, "profile")
    assert len(matches) == 1
    assert matches[0].score == pytest.approx(1.0)


def test_keyword_ranker_includes_expired_tenders_and_matches_shape(db_session):
    _add_tender(
        db_session, ocid="ocds-kw-open", title="Software development consultancy",
        description="cloud infrastructure", deadline=FUTURE, embedding=_unit_vector(0),
    )
    _add_tender(
        db_session, ocid="ocds-kw-expired", title="Software development consultancy",
        description="cloud infrastructure", deadline=PAST, embedding=_unit_vector(0),
    )

    matches = rank_tenders_keyword(db_session, "software development consultancy cloud")

    assert {m.ocid for m in matches} == {"ocds-kw-open", "ocds-kw-expired"}
    match = matches[0]
    assert hasattr(match, "tender_id")
    assert hasattr(match, "score")
    assert hasattr(match, "missing_fields")


def test_semantic_and_keyword_rankers_return_same_shape(db_session, monkeypatch):
    _add_tender(
        db_session, ocid="ocds-shape", title="Cloud software", description="cloud",
        deadline=FUTURE, embedding=_unit_vector(0),
    )

    class _FakeEmbedder:
        def embed(self, texts):
            return np.array([_unit_vector(0)], dtype=np.float32)

    monkeypatch.setattr("matching.ranking.get_embedder", lambda: _FakeEmbedder())

    semantic_matches = rank_tenders_semantic(db_session, "cloud")
    keyword_matches = rank_tenders_keyword(db_session, "cloud")

    assert type(semantic_matches[0]) is type(keyword_matches[0])
    assert vars(semantic_matches[0]).keys() == vars(keyword_matches[0]).keys()


def _add_passage(db, tender, text, embedding):
    db.add(TenderPassage(
        tender_id=tender.id, passage_text=text, embedding=embedding,
        embedding_model=CURRENT_EMBEDDING_MODEL,
    ))
    db.commit()


class _ProfileEmbedder:
    def embed(self, texts):
        return np.array([_unit_vector(0)], dtype=np.float32)


def test_semantic_ranker_reports_the_description_chunk_that_matched(db_session, monkeypatch):
    tender = Tender(ocid="ocds-chunks", title="Facilities contract", description="...", buyer="B", missing_fields=[])
    db_session.add(tender)
    db_session.flush()
    _add_passage(db_session, tender, "Facilities contract", _unit_vector(1))
    _add_passage(db_session, tender, "Submission instructions and terms.", _unit_vector(2))
    _add_passage(db_session, tender, "Includes 24/7 cyber security monitoring.", _unit_vector(0))
    monkeypatch.setattr("matching.ranking.get_embedder", lambda: _ProfileEmbedder())

    [match] = rank_tenders_semantic(db_session, "cyber security profile")

    assert match.matched_on == "Includes 24/7 cyber security monitoring."
    assert match.score == pytest.approx(1.0)


def test_semantic_ranker_reports_no_snippet_when_the_title_matched_best(db_session, monkeypatch):
    tender = Tender(ocid="ocds-title", title="Cyber security services", description="...", buyer="B", missing_fields=[])
    db_session.add(tender)
    db_session.flush()
    _add_passage(db_session, tender, "Cyber security services", _unit_vector(0))
    _add_passage(db_session, tender, "Submission instructions and terms.", _unit_vector(2))
    monkeypatch.setattr("matching.ranking.get_embedder", lambda: _ProfileEmbedder())

    [match] = rank_tenders_semantic(db_session, "cyber security profile")

    assert match.matched_on is None


def test_keyword_ranker_never_reports_a_snippet(db_session):
    _add_tender(
        db_session, ocid="ocds-kw-snippet", title="Cloud software", description="cloud hosting",
        deadline=FUTURE, embedding=_unit_vector(0),
    )
    [match] = rank_tenders_keyword(db_session, "cloud")
    assert match.matched_on is None


class _PerTextEmbedder:
    """One vector per input text, so multi-query profiles can be tested."""

    def __init__(self, vectors_by_text):
        self.vectors_by_text = vectors_by_text
        self.calls = []

    def embed(self, texts):
        self.calls.append(list(texts))
        return np.array([self.vectors_by_text[t] for t in texts], dtype=np.float32)


def test_semantic_ranker_scores_each_tender_by_its_best_profile_query(db_session, monkeypatch):
    cleaning = _add_tender(
        db_session, ocid="ocds-cleaning", title="Building cleaning", description="cleaning",
        deadline=FUTURE, embedding=_unit_vector(0),
    )
    grounds = _add_tender(
        db_session, ocid="ocds-grounds", title="Grounds maintenance", description="grounds",
        deadline=FUTURE, embedding=_unit_vector(1),
    )
    _add_tender(
        db_session, ocid="ocds-marketing", title="Marketing partner", description="marketing",
        deadline=FUTURE, embedding=_unit_vector(2),
    )
    embedder = _PerTextEmbedder({"Cleaning services": _unit_vector(0), "Grounds maintenance": _unit_vector(1)})
    monkeypatch.setattr("matching.ranking.get_embedder", lambda: embedder)

    matches = rank_tenders_semantic(db_session, ["Cleaning services", "Grounds maintenance"])

    # Both services embedded in one call, each kept separate (not averaged):
    # each service's tender scores a full match; the unrelated one scores 0.
    assert embedder.calls == [["Cleaning services", "Grounds maintenance"]]
    scores = {m.ocid: m.score for m in matches}
    assert scores[cleaning.ocid] == pytest.approx(1.0)
    assert scores[grounds.ocid] == pytest.approx(1.0)
    assert scores["ocds-marketing"] == pytest.approx(0.0)


def test_semantic_ranker_with_an_empty_profile_returns_nothing(db_session):
    _add_tender(
        db_session, ocid="ocds-any", title="Anything", description="x",
        deadline=FUTURE, embedding=_unit_vector(0),
    )
    assert rank_tenders_semantic(db_session, []) == []


def test_keyword_ranker_accepts_several_profile_texts(db_session):
    _add_tender(
        db_session, ocid="ocds-kw-grounds", title="Grounds maintenance contract",
        description="grass cutting", deadline=FUTURE, embedding=_unit_vector(0),
    )
    _add_tender(
        db_session, ocid="ocds-kw-it", title="Software licences",
        description="desktop software", deadline=FUTURE, embedding=_unit_vector(0),
    )
    matches = rank_tenders_keyword(db_session, ["Cleaning services", "Grounds maintenance"])
    assert matches[0].ocid == "ocds-kw-grounds"
