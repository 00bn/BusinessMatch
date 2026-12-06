from matching.profiler import suggest_labels


def test_suggests_sector_activity_capability_and_keywords():
    description = (
        "We are an SME software development consultancy delivering cloud "
        "infrastructure and cybersecurity services, Cyber Essentials Plus certified."
    )
    suggestions = suggest_labels(description)

    assert "Information Technology" in suggestions["sector"]
    assert "Software development" in suggestions["activity"]
    assert "Cyber Essentials Plus" in suggestions["capability"]
    assert "cloud" in suggestions["keyword"]
    assert "cybersecurity" in suggestions["keyword"]


def test_no_matches_returns_empty_lists():
    suggestions = suggest_labels("Completely unrelated text with no vocabulary hits.")
    assert suggestions == {"sector": [], "activity": [], "capability": [], "keyword": []}


def test_normalise_services_trims_drops_blanks_and_repeats_keeping_order():
    from matching.profiler import normalise_services

    lines = ["  Grounds   maintenance ", "", "Building cleaning", "grounds maintenance", "   "]
    assert normalise_services(lines) == ["Grounds maintenance", "Building cleaning"]


def test_ranking_queries_are_the_service_lines_when_present():
    from matching.profiler import ranking_queries

    queries = ranking_queries(
        "Farnek is a Dubai-based facilities management company.",
        ["Cleaning services", " Grounds maintenance "],
        ["Facilities Management", "energy"],
    )
    # Neither the description nor the labels: each service is its own query.
    assert queries == ["Cleaning services", "Grounds maintenance"]


def test_ranking_queries_fall_back_to_description_and_labels_without_services():
    from matching.profiler import ranking_queries

    queries = ranking_queries("Cloud consultancy.", ["", "  "], ["Software development"])
    assert queries == ["Cloud consultancy.\nSoftware development"]
