from app.models import Tender, TenderPassage
from matching.ranking import CURRENT_EMBEDDING_MODEL


def _create_company(client, name="Acme Consulting", description="placeholder"):
    response = client.post("/api/companies", json={"name": name, "description": description})
    assert response.status_code == 201
    return response.json()["id"]


def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_list_companies_is_empty_then_shows_created_company(client):
    assert client.get("/api/companies").json() == []

    _create_company(client, name="Acme Consulting")

    companies = client.get("/api/companies").json()
    assert [c["name"] for c in companies] == ["Acme Consulting"]


def test_get_unknown_company_is_404(client):
    response = client.get("/api/companies/00000000-0000-0000-0000-000000000000")
    assert response.status_code == 404


def test_updating_description_suggests_labels_and_confirming_them_persists(client):
    company_id = _create_company(client)

    response = client.put(
        f"/api/companies/{company_id}",
        json={
            "name": "Acme Consulting",
            "description": "SME software development consultancy with cloud infrastructure experience.",
        },
    )
    assert response.status_code == 200
    body = response.json()
    activity_values = [label["value"] for label in body["labels"]["activity"]]
    assert "Software development" in activity_values
    assert all(not label["confirmed"] for label in body["labels"]["activity"])

    label_ids = [label["id"] for labels in body["labels"].values() for label in labels]
    assert label_ids

    confirm_response = client.post(f"/api/companies/{company_id}/confirm", json={"confirmed_ids": label_ids})
    assert confirm_response.status_code == 200
    confirmed_body = confirm_response.json()
    all_labels = [label for labels in confirmed_body["labels"].values() for label in labels]
    assert all_labels
    assert all(label["confirmed"] for label in all_labels)


def _seed_tender(
    client,
    *,
    ocid="ocds-e2e-1",
    title="Cloud migration consultancy",
    description="Software development and cloud infrastructure support.",
    buyer="Example Council",
    deadline=None,
):
    db = client.SessionLocal()
    try:
        tender = Tender(
            ocid=ocid,
            title=title,
            description=description,
            buyer=buyer,
            deadline=deadline,
            missing_fields=[],
        )
        db.add(tender)
        db.flush()
        db.add(
            TenderPassage(
                tender_id=tender.id,
                passage_text=f"{tender.title}\n{tender.description}",
                embedding=[0.0] * 384,
                embedding_model=CURRENT_EMBEDDING_MODEL,
            )
        )
        db.commit()
    finally:
        db.close()


def test_recommendations_keyword_method_ranks_real_tender(client):
    company_id = _create_company(
        client,
        name="CloudCo",
        description="Cloud infrastructure and software development consultancy.",
    )
    _seed_tender(client)

    response = client.get(f"/api/companies/{company_id}/recommendations?method=keyword")
    assert response.status_code == 200
    body = response.json()
    assert body["counts"]["all"] == 1
    assert body["rows"][0]["title"] == "Cloud migration consultancy"
    assert body["rows"][0]["buyer"] == "Example Council"
    assert body["rows"][0]["score"] > 0
    # Shown as 0-100 relevance, not a percentage; keyword method has no snippet.
    assert body["rows"][0]["relevance"] == round(body["rows"][0]["score"] * 100)
    assert body["rows"][0]["matched_on"] is None


def test_recommendations_semantic_method_uses_embedder(client, monkeypatch):
    import numpy as np

    class _FakeEmbedder:
        def embed(self, texts):
            return np.zeros((len(texts), 384), dtype=np.float32)

    monkeypatch.setattr("matching.ranking.get_embedder", lambda: _FakeEmbedder())

    company_id = _create_company(client, name="SemanticCo")
    response = client.get(f"/api/companies/{company_id}/recommendations?method=semantic")
    assert response.status_code == 200
    assert response.json()["counts"]["all"] == 0


def test_recommendations_search_and_pagination(client):
    company_id = _create_company(client, name="CloudCo", description="Cloud infrastructure consultancy.")
    _seed_tender(client)

    matching = client.get(f"/api/companies/{company_id}/recommendations?method=keyword&search=migration").json()
    assert matching["total_filtered"] == 1

    not_matching = client.get(f"/api/companies/{company_id}/recommendations?method=keyword&search=nonexistent").json()
    assert not_matching["total_filtered"] == 0
    assert not_matching["rows"] == []


def test_recommendations_status_filter_defaults_to_open(client):
    from datetime import datetime, timedelta, timezone

    company_id = _create_company(client, name="CloudCo", description="Cloud infrastructure consultancy.")
    _seed_tender(
        client,
        ocid="ocds-open",
        title="Open cloud tender",
        deadline=datetime.now(timezone.utc) + timedelta(days=30),
    )
    _seed_tender(
        client,
        ocid="ocds-closed",
        title="Closed cloud tender",
        deadline=datetime.now(timezone.utc) - timedelta(days=1),
    )

    default_view = client.get(f"/api/companies/{company_id}/recommendations?method=keyword").json()
    assert [r["title"] for r in default_view["rows"]] == ["Open cloud tender"]
    assert default_view["rows"][0]["is_open"] is True

    closed_view = client.get(f"/api/companies/{company_id}/recommendations?method=keyword&status=closed").json()
    assert [r["title"] for r in closed_view["rows"]] == ["Closed cloud tender"]
    assert closed_view["rows"][0]["is_open"] is False

    all_view = client.get(f"/api/companies/{company_id}/recommendations?method=keyword&status=all").json()
    assert {r["title"] for r in all_view["rows"]} == {"Open cloud tender", "Closed cloud tender"}


def test_export_recommendations_returns_csv(client):
    company_id = _create_company(client, name="CloudCo", description="Cloud infrastructure consultancy.")
    _seed_tender(client)

    response = client.get(f"/api/companies/{company_id}/recommendations/export?method=keyword")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert "attachment" in response.headers["content-disposition"]
    assert "Cloud migration consultancy" in response.text
    assert "Relevance (0-100)" in response.text.splitlines()[0]
    assert "Matched On" in response.text.splitlines()[0]


def test_recommendations_semantic_rows_carry_relevance_and_matched_on(client, monkeypatch):
    import numpy as np

    profile = np.zeros((1, 384), dtype=np.float32)
    profile[0, 0] = 1.0

    class _FakeEmbedder:
        def embed(self, texts):
            return profile

    monkeypatch.setattr("matching.ranking.get_embedder", lambda: _FakeEmbedder())
    company_id = _create_company(client, name="SnippetCo")

    db = client.SessionLocal()
    try:
        tender = Tender(ocid="ocds-snippet", title="Facilities contract", description="long", missing_fields=[])
        db.add(tender)
        db.flush()
        for text, hot in [("Facilities contract", False), ("Includes cyber security monitoring.", True)]:
            vector = [0.0] * 384
            vector[0 if hot else 1] = 1.0
            db.add(TenderPassage(
                tender_id=tender.id, passage_text=text, embedding=vector,
                embedding_model=CURRENT_EMBEDDING_MODEL,
            ))
        db.commit()
    finally:
        db.close()

    row = client.get(f"/api/companies/{company_id}/recommendations?method=semantic").json()["rows"][0]
    assert row["relevance"] == 100
    assert row["matched_on"] == "Includes cyber security monitoring."


def test_services_are_saved_cleaned_and_kept_when_an_update_omits_them(client):
    company_id = _create_company(client, name="Farnek")

    saved = client.put(
        f"/api/companies/{company_id}",
        json={
            "name": "Farnek",
            "description": "Facilities management company.",
            "services": [" Grounds maintenance ", "", "Building cleaning", "grounds maintenance"],
        },
    ).json()
    assert saved["services"] == ["Grounds maintenance", "Building cleaning"]

    # An older client that doesn't send services must not wipe them.
    kept = client.put(
        f"/api/companies/{company_id}",
        json={"name": "Farnek", "description": "Facilities management company."},
    ).json()
    assert kept["services"] == ["Grounds maintenance", "Building cleaning"]
    assert client.get(f"/api/companies/{company_id}").json()["services"] == kept["services"]

    cleared = client.put(
        f"/api/companies/{company_id}",
        json={"name": "Farnek", "description": "Facilities management company.", "services": []},
    ).json()
    assert cleared["services"] == []


def test_recommendations_rank_with_each_service_line_as_its_own_query(client, monkeypatch):
    import numpy as np

    seen = []

    class _RecordingEmbedder:
        def embed(self, texts):
            seen.append(list(texts))
            return np.ones((len(texts), 384), dtype=np.float32)

    monkeypatch.setattr("matching.ranking.get_embedder", lambda: _RecordingEmbedder())
    response = client.post(
        "/api/companies",
        json={
            "name": "Farnek",
            "description": "Farnek is a Dubai-based facilities management company.",
            "services": ["Cleaning services", "Grounds maintenance"],
        },
    )
    company_id = response.json()["id"]
    _seed_tender(client)

    client.get(f"/api/companies/{company_id}/recommendations?method=semantic")
    assert seen == [["Cleaning services", "Grounds maintenance"]]


def test_high_fit_means_relevance_above_30(client, monkeypatch):
    import numpy as np

    # Profile vector along axis 0; each tender's single passage has cosine
    # `target` with it, so its relevance is round(target * 100).
    monkeypatch.setattr(
        "matching.ranking.get_embedder",
        lambda: type("E", (), {"embed": lambda self, texts: np.eye(384, dtype=np.float32)[:1]})(),
    )
    company_id = _create_company(client, name="ThresholdCo")
    db = client.SessionLocal()
    try:
        for ocid, target in [("ocds-31", 0.31), ("ocds-30", 0.30), ("ocds-25", 0.25)]:
            tender = Tender(ocid=ocid, title=ocid, description="d", missing_fields=[])
            db.add(tender)
            db.flush()
            vector = [0.0] * 384
            vector[0], vector[1] = target, (1 - target**2) ** 0.5
            db.add(TenderPassage(
                tender_id=tender.id, passage_text=ocid, embedding=vector,
                embedding_model=CURRENT_EMBEDDING_MODEL,
            ))
        db.commit()
    finally:
        db.close()

    body = client.get(f"/api/companies/{company_id}/recommendations?method=semantic&status=all").json()
    by_ocid = {r["ocid"]: r for r in body["rows"]}
    assert [by_ocid[o]["relevance"] for o in ("ocds-31", "ocds-30", "ocds-25")] == [31, 30, 25]
    assert by_ocid["ocds-31"]["is_high_fit"] is True
    assert by_ocid["ocds-30"]["is_high_fit"] is False
    assert body["counts"]["high_fit"] == 1
    assert body["high_fit_min_relevance"] == 30

    high_fit_tab = client.get(
        f"/api/companies/{company_id}/recommendations?method=semantic&status=all&tab=high_fit"
    ).json()
    assert [r["ocid"] for r in high_fit_tab["rows"]] == ["ocds-31"]


def _seed_tenders_at_relevance(client, targets):
    """One tender per (ocid, cosine) with a single passage whose cosine with
    a profile vector along axis 0 is `cosine`, so relevance = round(cosine*100)."""
    db = client.SessionLocal()
    try:
        for ocid, cosine in targets:
            tender = Tender(ocid=ocid, title=ocid, description="d", missing_fields=[])
            db.add(tender)
            db.flush()
            vector = [0.0] * 384
            vector[0], vector[1] = cosine, (1 - cosine**2) ** 0.5
            db.add(TenderPassage(
                tender_id=tender.id, passage_text=ocid, embedding=vector,
                embedding_model=CURRENT_EMBEDDING_MODEL,
            ))
        db.commit()
    finally:
        db.close()


def test_semantic_recommendations_leave_out_relevance_below_20(client, monkeypatch):
    import numpy as np

    monkeypatch.setattr(
        "matching.ranking.get_embedder",
        lambda: type("E", (), {"embed": lambda self, texts: np.eye(384, dtype=np.float32)[:1]})(),
    )
    company_id = _create_company(client, name="FloorCo")
    _seed_tenders_at_relevance(client, [("ocds-20", 0.20), ("ocds-19", 0.19), ("ocds-05", 0.05)])

    body = client.get(f"/api/companies/{company_id}/recommendations?method=semantic&status=all").json()
    assert [r["ocid"] for r in body["rows"]] == ["ocds-20"]
    assert body["counts"]["all"] == 1
    assert body["min_relevance"] == 20

    csv_text = client.get(
        f"/api/companies/{company_id}/recommendations/export?method=semantic&status=all"
    ).text
    assert "ocds-20" in csv_text and "ocds-19" not in csv_text and "ocds-05" not in csv_text


def test_keyword_recommendations_keep_low_relevance_tenders(client):
    company_id = _create_company(client, name="CloudCo", description="Cloud infrastructure consultancy.")
    _seed_tender(client, description="Cloud hosting plus a great deal of unrelated text " * 20)

    body = client.get(f"/api/companies/{company_id}/recommendations?method=keyword&status=all").json()
    assert body["min_relevance"] == 0
    assert body["counts"]["all"] == 1
    assert body["rows"][0]["relevance"] < 20
