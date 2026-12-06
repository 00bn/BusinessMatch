import pytest

from eval.run_eval import (
    KEY_FIELDS,
    SHEET_FIELDS,
    Profile,
    build_pool,
    label_metrics,
    parse_reference_labels,
    precision_at_k,
    render_results,
    score_relevance,
)

PROFILES = [
    Profile("p1", "test", "Caterer", "School caterer.", ["School catering"]),
    Profile("p2", "test", "Roofer", "Roofing firm.", ["Re-roofing"]),
]
TENDERS = {o: {"title": f"Tender {o}", "buyer": "Council", "description": "Some scope. " * 5}
           for o in ("a", "b", "c", "d", "e", "f", "g")}


def test_precision_at_5_counts_missing_positions_as_not_relevant():
    assert precision_at_k({1: True, 2: True, 3: True, 4: True, 5: False}) == pytest.approx(0.8)
    # Only three results returned, all relevant: still 3/5.
    assert precision_at_k({1: True, 2: True, 3: True}) == pytest.approx(0.6)
    assert precision_at_k({}) == 0.0


def test_pool_is_blind_and_reviews_each_profile_tender_pair_once():
    ranked = {
        "p1": {"semantic": ["a", "b", "c"], "keyword": ["b", "d"]},
        "p2": {"semantic": ["a"], "keyword": []},
    }
    sheet, key = build_pool(PROFILES, ranked, TENDERS, seed=1)

    # Nothing in the reviewer's sheet reveals method or rank.
    assert set(SHEET_FIELDS).isdisjoint({"method", "rank", "ocid", "score"})
    assert all(set(row) == set(SHEET_FIELDS) for row in sheet)
    # (p1, b) came from both methods: one row to review, two key entries.
    pairs = [(r["profile_id"], r["tender_title"]) for r in sheet]
    assert len(pairs) == len(set(pairs)) == 5
    b_items = {k["item_id"] for k in key if k["profile_id"] == "p1" and k["ocid"] == "b"}
    assert len(b_items) == 1
    assert sorted((k["method"], k["rank"]) for k in key if k["item_id"] in b_items) == [("keyword", 1), ("semantic", 2)]
    # The same tender for a different profile is a separate review.
    assert {k["item_id"] for k in key if k["ocid"] == "a"} == {
        k["item_id"] for k in key if k["ocid"] == "a"
    } and len({k["item_id"] for k in key if k["ocid"] == "a"}) == 2
    assert all(set(k) == set(KEY_FIELDS) for k in key)


def test_pool_order_does_not_follow_rank():
    ranked = {"p1": {"semantic": list("abcde"), "keyword": []}}
    orders = set()
    for seed in range(5):
        sheet, _ = build_pool(PROFILES, ranked, TENDERS, seed=seed)
        orders.add(tuple(r["tender_title"] for r in sheet))
    assert len(orders) > 1


def test_scoring_uses_the_key_and_fills_short_lists_with_non_relevant():
    ranked = {
        "p1": {"semantic": list("abcde"), "keyword": ["f"]},
        "p2": {"semantic": ["g"], "keyword": []},
    }
    sheet, key = build_pool(PROFILES, ranked, TENDERS, seed=3)
    relevant = {("p1", "Tender a"), ("p1", "Tender b"), ("p1", "Tender c"), ("p1", "Tender d"), ("p2", "Tender g")}
    for row in sheet:
        row["relevant"] = "1" if (row["profile_id"], row["tender_title"]) in relevant else "0"

    scores = score_relevance(["p1", "p2"], sheet, key)

    assert scores["semantic"] == {"p1": pytest.approx(0.8), "p2": pytest.approx(0.2)}
    assert scores["keyword"] == {"p1": 0.0, "p2": 0.0}


def test_scoring_refuses_an_incomplete_sheet():
    sheet, key = build_pool(PROFILES, {"p1": {"semantic": ["a", "b"], "keyword": []}}, TENDERS, seed=1)
    sheet[0]["relevant"] = "1"
    with pytest.raises(ValueError, match="1 of 2 rows"):
        score_relevance(["p1"], sheet, key)


OPTIONS = {
    "sector": ["Facilities Management", "Education and Training"],
    "activity": ["Catering and hospitality", "Cleaning services"],
    "capability": ["SME"],
    "keyword": ["catering", "cleaning"],
}


def _reference_row(pid, **labels):
    row = {"profile_id": pid, "sector": "", "activity": "", "capability": "", "keyword": "", "reviewed": "yes"}
    row.update(labels)
    return row


def test_reference_labels_are_matched_case_insensitively_and_validated():
    rows = [_reference_row("p1", activity="catering and hospitality; ", keyword="Catering")]
    reference = parse_reference_labels(rows, OPTIONS)
    assert reference["p1"]["activity"] == {"Catering and hospitality"}
    assert reference["p1"]["keyword"] == {"catering"}
    assert reference["p1"]["sector"] == set()

    with pytest.raises(ValueError, match="not a sector label"):
        parse_reference_labels([_reference_row("p1", sector="Food")], OPTIONS)
    with pytest.raises(ValueError, match="not marked reviewed"):
        parse_reference_labels([_reference_row("p1", reviewed="")], OPTIONS)


def test_label_metrics_are_micro_averaged_per_type_with_support():
    reference = {
        "p1": {"sector": {"Education and Training"}, "activity": {"Catering and hospitality"},
               "capability": set(), "keyword": {"catering"}},
        "p2": {"sector": {"Facilities Management"}, "activity": {"Cleaning services"},
               "capability": set(), "keyword": {"cleaning"}},
    }
    suggested = {
        "p1": {"sector": {"Education and Training"}, "activity": set(), "capability": set(), "keyword": {"catering"}},
        "p2": {"sector": {"Education and Training"}, "activity": {"Cleaning services"},
               "capability": {"SME"}, "keyword": {"cleaning"}},
    }
    m = label_metrics(suggested, reference)

    assert (m["sector"]["tp"], m["sector"]["fp"], m["sector"]["fn"]) == (1, 1, 1)
    assert m["sector"]["precision"] == m["sector"]["recall"] == m["sector"]["f1"] == pytest.approx(0.5)
    assert m["activity"]["precision"] == 1.0 and m["activity"]["recall"] == 0.5
    assert m["activity"]["f1"] == pytest.approx(2 / 3)
    assert m["activity"]["support"] == 2
    assert m["keyword"]["f1"] == 1.0
    # Nothing to find but one wrong suggestion: precision 0, recall undefined.
    assert m["capability"]["support"] == 0
    assert m["capability"]["precision"] == 0.0 and m["capability"]["recall"] is None and m["capability"]["f1"] is None


def test_results_page_marks_pass_and_fail_and_unscored_sections():
    ranking = {
        "scores": {"semantic": {"p1": 0.8, "p2": 1.0}, "keyword": {"p1": 0.4, "p2": 0.6}},
        "profiles": [("p1", "Caterer"), ("p2", "Roofer")],
        "pool_info": {"pooled_at": "2026-12-06 12:00 UTC", "tenders_in_pool": 166,
                      "embedding_model": "m@r", "semantic_min_relevance": 20},
    }
    text = render_results({"test": {"ranking": ranking, "labels": "No reference labels yet."}})
    assert "| **Mean** | **0.90** | **0.50** |" in text
    assert "Semantic mean P@5 0.90 meets the 0.80 target." in text
    assert "No reference labels yet." in text
    assert "## dev split" in text
