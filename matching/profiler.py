from __future__ import annotations

from pathlib import Path

import yaml

VOCAB_PATH = Path(__file__).parent / "vocabulary.yaml"


def load_vocabulary(path: Path = VOCAB_PATH) -> dict:
    with path.open() as f:
        return yaml.safe_load(f)


def suggest_labels(description: str, vocabulary: dict | None = None) -> dict[str, list[str]]:
    """Suggest sector/activity/capability/keyword labels for a free-text company description."""
    vocabulary = vocabulary if vocabulary is not None else load_vocabulary()
    text = description.lower()
    suggestions: dict[str, list[str]] = {"sector": [], "activity": [], "capability": [], "keyword": []}

    for label_type in ("sector", "activity", "capability"):
        for entry in vocabulary.get(label_type, []):
            if any(term.lower() in text for term in entry["match_terms"]):
                suggestions[label_type].append(entry["label"])

    for term in vocabulary.get("keyword", []):
        if term.lower() in text:
            suggestions["keyword"].append(term)

    return suggestions


def normalise_services(lines: list[str]) -> list[str]:
    """Trim each service line, drop blank ones and case-insensitive repeats,
    keeping the user's order."""
    seen: set[str] = set()
    services: list[str] = []
    for line in lines:
        service = " ".join(line.split())
        if service and service.lower() not in seen:
            seen.add(service.lower())
            services.append(service)
    return services


def ranking_queries(description: str, services: list[str], confirmed_labels: list[str]) -> list[str]:
    """The texts that stand for a company when ranking tenders.

    With services, each service line is its own query: the semantic ranker
    embeds them separately and a tender scores by its best service-to-passage
    match, so one strong service isn't averaged away by the others. Without
    services, fall back to the description plus confirmed labels as one query.

    Why not the description: a one-sentence company bio ("X is a Dubai-based
    company providing ...") embeds as "a company in Dubai" more than as the
    services it sells. On the 30 sample tenders, Farnek's grounds-maintenance
    and cleaning tenders scored 7-21 from its description and 59-66 from its
    service lines."""
    services = normalise_services(services)
    if services:
        return services
    return ["\n".join([description, *confirmed_labels])]
