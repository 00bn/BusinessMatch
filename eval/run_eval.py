"""Measure the two success criteria (see eval/guidelines.md).

    python -m eval.run_eval pool --split dev          # blind relevance sheet + separate key
    python -m eval.run_eval label-sheet --split dev   # reference-label sheet
    python -m eval.run_eval score                     # rewrites eval/results.md

Pooling and the label sheet never show reviewers which method returned a
tender or what the app suggested. Scoring only uses fully filled sheets.
"""
from __future__ import annotations

import argparse
import csv
import json
import random
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

EVAL_DIR = Path(__file__).resolve().parent
PROFILES_CSV = EVAL_DIR / "profiles.csv"
LABELS_DIR = EVAL_DIR / "labels"
RESULTS_MD = EVAL_DIR / "results.md"

K = 5
P_AT_K_TARGET = 0.80
F1_TARGET = 0.80
TEST_PROFILES_REQUIRED = 10
METHODS = ("semantic", "keyword")
LABEL_TYPES = ("sector", "activity", "capability", "keyword")
SPLITS = ("dev", "test")
SHEET_DESCRIPTION_CHARS = 2000


@dataclass
class Profile:
    profile_id: str
    split: str
    name: str
    description: str
    services: list[str]


def load_profiles(path: Path = PROFILES_CSV, split: str | None = None) -> list[Profile]:
    with path.open(newline="") as f:
        profiles = [
            Profile(
                profile_id=row["profile_id"],
                split=row["split"],
                name=row["name"],
                description=row["description"],
                services=[s.strip() for s in row["services"].split(";") if s.strip()],
            )
            for row in csv.DictReader(f)
        ]
    return [p for p in profiles if split is None or p.split == split]


def _write_csv(path: Path, fieldnames: list[str], rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def _read_csv(path: Path) -> list[dict]:
    with path.open(newline="") as f:
        return list(csv.DictReader(f))


def _paths(split: str) -> dict[str, Path]:
    return {
        "sheet": LABELS_DIR / f"{split}_relevance_sheet.csv",
        "key": LABELS_DIR / f"{split}_relevance_key.csv",
        "pool_info": LABELS_DIR / f"{split}_pool_info.json",
        "labels": LABELS_DIR / f"{split}_reference_labels.csv",
    }


# ---------------------------------------------------------------- ranking

SHEET_FIELDS = ["item_id", "profile_id", "profile_name", "profile_services",
                "tender_title", "buyer", "tender_description", "relevant"]
KEY_FIELDS = ["item_id", "profile_id", "ocid", "method", "rank"]


def build_pool(
    profiles: list[Profile],
    ranked: dict[str, dict[str, list[str]]],
    tenders: dict[str, dict],
    seed: int,
) -> tuple[list[dict], list[dict]]:
    """Blind sheet rows and key rows from each profile's top-K ocids per
    method (`ranked[profile_id][method]`). A tender returned by both methods
    for the same profile becomes one sheet row (reviewed once) with two key
    rows. Rows are shuffled so item order reveals neither method nor rank."""
    by_id = {p.profile_id: p for p in profiles}
    pairs = sorted({(pid, ocid) for pid, methods in ranked.items()
                    for ocids in methods.values() for ocid in ocids[:K]})
    random.Random(seed).shuffle(pairs)
    item_ids = {pair: f"R{i:03d}" for i, pair in enumerate(pairs, start=1)}

    sheet = []
    for (pid, ocid), item_id in item_ids.items():
        tender, profile = tenders[ocid], by_id[pid]
        description = " ".join((tender.get("description") or "").split())
        if len(description) > SHEET_DESCRIPTION_CHARS:
            description = description[:SHEET_DESCRIPTION_CHARS] + " …"
        sheet.append({
            "item_id": item_id, "profile_id": pid, "profile_name": profile.name,
            "profile_services": "; ".join(profile.services),
            "tender_title": tender.get("title") or "", "buyer": tender.get("buyer") or "",
            "tender_description": description, "relevant": "",
        })
    key = [
        {"item_id": item_ids[(pid, ocid)], "profile_id": pid, "ocid": ocid,
         "method": method, "rank": rank}
        for pid, methods in sorted(ranked.items())
        for method, ocids in sorted(methods.items())
        for rank, ocid in enumerate(ocids[:K], start=1)
    ]
    return sheet, key


def _parse_relevant(value: str) -> bool | None:
    value = value.strip().lower()
    if value in ("1", "y", "yes"):
        return True
    if value in ("0", "n", "no"):
        return False
    return None


def precision_at_k(relevant_by_rank: dict[int, bool], k: int = K) -> float:
    """Relevant results among ranks 1..k, over k. Ranks with no result (the
    method returned fewer than k) count as not relevant."""
    return sum(1 for rank in range(1, k + 1) if relevant_by_rank.get(rank)) / k


def score_relevance(
    profile_ids: list[str], sheet: list[dict], key: list[dict]
) -> dict[str, dict[str, float]]:
    """P@K per method per profile. Raises if any sheet row is unlabelled."""
    labels = {row["item_id"]: _parse_relevant(row["relevant"]) for row in sheet}
    missing = [item for item, label in labels.items() if label is None]
    if missing:
        raise ValueError(f"{len(missing)} of {len(labels)} rows have no 1/0 in 'relevant'")

    by_profile_method: dict[tuple[str, str], dict[int, bool]] = {}
    for row in key:
        by_profile_method.setdefault((row["profile_id"], row["method"]), {})[int(row["rank"])] = labels[row["item_id"]]
    return {
        method: {pid: precision_at_k(by_profile_method.get((pid, method), {})) for pid in profile_ids}
        for method in METHODS
    }


# ---------------------------------------------------------------- labels

LABEL_SHEET_FIELDS = ["profile_id", "name", "description", "services", *LABEL_TYPES, "reviewed"]


def vocabulary_options(vocabulary: dict) -> dict[str, list[str]]:
    options = {t: [entry["label"] for entry in vocabulary.get(t, [])] for t in ("sector", "activity", "capability")}
    options["keyword"] = list(vocabulary.get("keyword", []))
    return options


def label_sheet_rows(profiles: list[Profile]) -> list[dict]:
    return [
        {"profile_id": p.profile_id, "name": p.name, "description": p.description,
         "services": "; ".join(p.services), **{t: "" for t in LABEL_TYPES}, "reviewed": ""}
        for p in profiles
    ]


def parse_reference_labels(rows: list[dict], options: dict[str, list[str]]) -> dict[str, dict[str, set[str]]]:
    """Reference labels per profile and type, mapped to the vocabulary's own
    spelling. Raises if a row isn't reviewed or names an unknown label."""
    unreviewed = [r["profile_id"] for r in rows if r["reviewed"].strip().lower() != "yes"]
    if unreviewed:
        raise ValueError(f"{len(unreviewed)} of {len(rows)} profiles not marked reviewed=yes")
    canonical = {t: {o.lower(): o for o in opts} for t, opts in options.items()}
    reference: dict[str, dict[str, set[str]]] = {}
    for row in rows:
        reference[row["profile_id"]] = {}
        for label_type in LABEL_TYPES:
            chosen = set()
            for value in (v.strip() for v in row[label_type].split(";")):
                if not value:
                    continue
                if value.lower() not in canonical[label_type]:
                    raise ValueError(
                        f"{row['profile_id']}: {value!r} is not a {label_type} label in matching/vocabulary.yaml"
                    )
                chosen.add(canonical[label_type][value.lower()])
            reference[row["profile_id"]][label_type] = chosen
    return reference


def label_metrics(
    suggested: dict[str, dict[str, set[str]]], reference: dict[str, dict[str, set[str]]]
) -> dict[str, dict]:
    """Micro-averaged precision, recall and F1 per label type over all
    profiles, with support = number of reference labels. None where a ratio
    has no denominator (nothing suggested, or nothing to find)."""
    metrics = {}
    for label_type in LABEL_TYPES:
        tp = fp = fn = 0
        for pid, ref in reference.items():
            got, want = suggested.get(pid, {}).get(label_type, set()), ref[label_type]
            tp, fp, fn = tp + len(got & want), fp + len(got - want), fn + len(want - got)
        precision = tp / (tp + fp) if tp + fp else None
        recall = tp / (tp + fn) if tp + fn else None
        f1 = (2 * precision * recall / (precision + recall)
              if precision is not None and recall is not None and precision + recall else
              (0.0 if precision is not None and recall is not None else None))
        metrics[label_type] = {"tp": tp, "fp": fp, "fn": fn, "support": tp + fn,
                               "precision": precision, "recall": recall, "f1": f1}
    return metrics


def suggest_for_profiles(profiles: list[Profile]) -> dict[str, dict[str, set[str]]]:
    """What the app suggests for each profile before any user correction:
    the same call the profile API makes on save."""
    from matching.profiler import suggest_labels

    return {p.profile_id: {t: set(v) for t, v in suggest_labels(p.description).items()} for p in profiles}


# ---------------------------------------------------------------- results.md

def _fmt(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.2f}"


def render_results(sections: dict[str, dict]) -> str:
    lines = [
        "# Evaluation results",
        "",
        "Generated by `python -m eval.run_eval score`; do not edit by hand. "
        "This file is the single source of truth for evaluation numbers. "
        "Method and guidelines: `eval/guidelines.md`.",
        "",
        f"Targets: mean P@{K} >= {P_AT_K_TARGET:.2f} on the {TEST_PROFILES_REQUIRED} test profiles; "
        f"label F1 >= {F1_TARGET:.2f} per type on the test profiles. "
        "Only the **test** split is the reported result; **dev** is for tuning.",
    ]
    for split in SPLITS:
        section = sections.get(split, {})
        lines += ["", f"## {split} split", ""]

        ranking = section.get("ranking", "Not run yet.")
        lines += [f"### Ranking (P@{K})", ""]
        if isinstance(ranking, str):
            lines.append(ranking)
        else:
            info = ranking["pool_info"]
            lines += [
                f"Pooled {info['pooled_at']} over {info['tenders_in_pool']} tenders "
                f"(open and closed), model `{info['embedding_model']}`, "
                f"semantic list leaves out relevance below {info['semantic_min_relevance']}.",
                "",
                "| Profile | " + " | ".join(METHODS) + " |",
                "|---|" + "---|" * len(METHODS),
            ]
            for pid, name in ranking["profiles"]:
                lines.append(f"| {pid} {name} | " + " | ".join(f"{ranking['scores'][m][pid]:.2f}" for m in METHODS) + " |")
            means = {m: sum(ranking["scores"][m].values()) / len(ranking["scores"][m]) for m in METHODS}
            lines.append("| **Mean** | " + " | ".join(f"**{means[m]:.2f}**" for m in METHODS) + " |")
            verdict = "meets" if means["semantic"] >= P_AT_K_TARGET else "does not meet"
            lines += ["", f"Semantic mean P@{K} {means['semantic']:.2f} {verdict} the {P_AT_K_TARGET:.2f} target."]

        labels = section.get("labels", "Not run yet.")
        lines += ["", "### Profile labels (suggestions before user correction)", ""]
        if isinstance(labels, str):
            lines.append(labels)
        else:
            lines += ["| Type | Precision | Recall | F1 | Support | Meets F1 target |", "|---|---|---|---|---|---|"]
            for label_type in LABEL_TYPES:
                m = labels[label_type]
                meets = "yes" if m["f1"] is not None and m["f1"] >= F1_TARGET else "no"
                lines.append(f"| {label_type} | {_fmt(m['precision'])} | {_fmt(m['recall'])} | "
                             f"{_fmt(m['f1'])} | {m['support']} | {meets} |")
    return "\n".join(lines) + "\n"


def collect_sections() -> dict[str, dict]:
    from matching.profiler import load_vocabulary

    options = vocabulary_options(load_vocabulary())
    sections: dict[str, dict] = {}
    for split in SPLITS:
        profiles = load_profiles(split=split)
        paths = _paths(split)
        section: dict = {}

        if not paths["sheet"].exists():
            section["ranking"] = f"Not pooled yet: run `python -m eval.run_eval pool --split {split}`."
        else:
            try:
                scores = score_relevance([p.profile_id for p in profiles],
                                         _read_csv(paths["sheet"]), _read_csv(paths["key"]))
                section["ranking"] = {
                    "scores": scores, "profiles": [(p.profile_id, p.name) for p in profiles],
                    "pool_info": json.loads(paths["pool_info"].read_text()),
                }
            except ValueError as error:
                section["ranking"] = f"Not scored: `{paths['sheet'].name}` is incomplete ({error})."

        if not paths["labels"].exists():
            section["labels"] = f"No reference labels yet: run `python -m eval.run_eval label-sheet --split {split}`."
        else:
            try:
                reference = parse_reference_labels(_read_csv(paths["labels"]), options)
                section["labels"] = label_metrics(suggest_for_profiles(profiles), reference)
            except ValueError as error:
                section["labels"] = f"Not scored: `{paths['labels'].name}` is incomplete ({error})."
        sections[split] = section
    return sections


# ---------------------------------------------------------------- CLI

def _refuse_to_overwrite_labels(path: Path, column: str) -> None:
    if path.exists() and any(row.get(column, "").strip() for row in _read_csv(path)):
        raise SystemExit(f"{path} already has labels in '{column}'; move it aside first to start over.")


def _pool(split: str, seed: int) -> None:
    from app.db import SessionLocal
    from app.models import Tender
    from app.routes.recommendations import MIN_RELEVANCE, RANKERS, _relevance
    from matching.profiler import ranking_queries
    from matching.ranking import CURRENT_EMBEDDING_MODEL

    profiles = load_profiles(split=split)
    if split == "test" and len(profiles) != TEST_PROFILES_REQUIRED:
        raise SystemExit(f"Need exactly {TEST_PROFILES_REQUIRED} test profiles in {PROFILES_CSV}, found {len(profiles)}.")
    paths = _paths(split)
    _refuse_to_overwrite_labels(paths["sheet"], "relevant")

    db = SessionLocal()
    try:
        ranked: dict[str, dict[str, list[str]]] = {}
        for profile in profiles:
            queries = ranking_queries(profile.description, profile.services, [])
            ranked[profile.profile_id] = {}
            for method in METHODS:
                matches = RANKERS[method](db, queries, top_n=50)
                kept = [m.ocid for m in matches if _relevance(m.score) >= MIN_RELEVANCE[method]]
                ranked[profile.profile_id][method] = kept[:K]
        ocids = {o for methods in ranked.values() for os in methods.values() for o in os}
        rows = db.query(Tender).filter(Tender.ocid.in_(ocids)).all() if ocids else []
        tenders = {t.ocid: {"title": t.title, "buyer": t.buyer, "description": t.description} for t in rows}
        tenders_in_pool = db.query(Tender).count()
    finally:
        db.close()

    sheet, key = build_pool(profiles, ranked, tenders, seed)
    _write_csv(paths["sheet"], SHEET_FIELDS, sheet)
    _write_csv(paths["key"], KEY_FIELDS, key)
    paths["pool_info"].write_text(json.dumps({
        "pooled_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "tenders_in_pool": tenders_in_pool,
        "embedding_model": CURRENT_EMBEDDING_MODEL,
        "semantic_min_relevance": MIN_RELEVANCE["semantic"],
        "k": K,
    }, indent=2) + "\n")
    print(f"{len(sheet)} unique (profile, tender) rows to review in {paths['sheet']}")
    print(f"Method/rank key (reviewers must not open it): {paths['key']}")


def _label_sheet(split: str) -> None:
    paths = _paths(split)
    _refuse_to_overwrite_labels(paths["labels"], "reviewed")
    profiles = load_profiles(split=split)
    _write_csv(paths["labels"], LABEL_SHEET_FIELDS, label_sheet_rows(profiles))
    print(f"{len(profiles)} profiles to label in {paths['labels']}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Measure the success criteria (eval/guidelines.md).")
    commands = parser.add_subparsers(dest="command", required=True)
    pool = commands.add_parser("pool", help="write the blind relevance sheet and its separate key")
    pool.add_argument("--split", choices=SPLITS, required=True)
    pool.add_argument("--seed", type=int, default=20261206, help="shuffle seed for row order")
    label_sheet = commands.add_parser("label-sheet", help="write the reference-label sheet")
    label_sheet.add_argument("--split", choices=SPLITS, required=True)
    commands.add_parser("score", help=f"score filled sheets into {RESULTS_MD.name}")
    args = parser.parse_args()

    if args.command == "pool":
        _pool(args.split, args.seed)
    elif args.command == "label-sheet":
        _label_sheet(args.split)
    else:
        RESULTS_MD.write_text(render_results(collect_sections()))
        print(f"Wrote {RESULTS_MD}")


if __name__ == "__main__":
    main()
