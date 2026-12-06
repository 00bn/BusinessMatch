---
title: BusinessMatch
sdk: docker
app_port: 7860
pinned: false
---

# BusinessMatch

Tender-matching tool for UK public sector procurement: ingests Contracts
Finder OCDS data, profiles a company, ranks open tenders against that profile
(semantic + keyword baseline), and tracks shortlisted tenders through to a
decision.

See `CLAUDE.md` for the full project brief, repo layout, and conventions.
(The YAML block at the top of this file is the Hugging Face Space config.)

## Run it locally

```bash
cp .env.example .env
docker compose up --build
```

- App: <http://localhost:7860>
- Health check: <http://localhost:7860/health>
- Postgres (pgvector): localhost:5432

The image is the same one the Hugging Face Space runs. The MiniLM model is
downloaded at build time at the revision locked in `matching/embeddings.py`
(`MODEL_REVISION`), so the container needs no network to load it.

## Deploy (Hugging Face Spaces)

Production is a Docker Space built from this repo's root `Dockerfile`.

1. Create a free Postgres database on Neon and enable pgvector
   (`CREATE EXTENSION IF NOT EXISTS vector;`).
2. Create a Space with the **Docker** SDK.
3. In the Space's *Settings → Variables and secrets*, add a secret
   `DATABASE_URL` with the Neon connection string
   (`postgresql://...neon.tech/...?sslmode=require`).
4. Push this repo to the Space's git remote. The Space builds the image and
   serves the app on port 7860.

Free Spaces sleep when idle and have no persistent disk, so all data lives in
Neon. The model is baked into the image, so waking up doesn't re-download it.

## Fetch tenders

Download every tender notice Contracts Finder published in a date range (both
days included) into `data/raw/`:

```bash
source .venv/bin/activate
python -m pipeline.fetch_contracts_finder --from 2026-11-06 --to 2026-12-06
```

It fetches everything in the range, with no keyword or company filter, so the
tender pool reflects what buyers actually published. Re-running the same range
overwrites the same files.

Volume is low: since the Procurement Act 2023 took effect (Feb 2025) most new
UK tenders are published on Find a Tender, and Contracts Finder carries about
10 tender notices a day (it carried about 100 a day in late 2024). A 30-day
fetch on 2026-12-06 returned 166 distinct tenders.

## Import data

Locally, into the Compose database:

```bash
docker compose exec backend python -m pipeline.import_job --path data/raw/
```

Into production (Neon), from your laptop. Pass the Neon URL on the command
line rather than putting it in `.env`, which would point local Compose at
production:

```bash
source .venv/bin/activate
DATABASE_URL='postgresql://...neon.tech/...?sslmode=require' \
  python -m pipeline.import_job --path data/raw/
```

The first run downloads the same locked MiniLM revision the Space uses into
your local Hugging Face cache, so laptop-made tender vectors match the
Space's query vectors.

### Rebuild passages

Long descriptions are split into chunks MiniLM can read in full (it ignores
anything past 256 tokens). A normal import skips tenders that haven't changed
at the source, so after changing the chunking rules or the model revision,
re-chunk and re-embed every stored tender, in each database:

```bash
# local
docker compose exec backend python -m pipeline.import_job --rebuild-passages

# production (Neon), from your laptop
DATABASE_URL='postgresql://...neon.tech/...?sslmode=require' \
  python -m pipeline.import_job --rebuild-passages
```

It runs in one transaction: every tender is rebuilt, or nothing changes.

Fetch tenders into `data/raw/` first (see above), or place Contracts Finder
OCDS JSON (release packages or JSON lines) there yourself. A 30-tender sample
in the same format lives in `data/sample/` for tests and local experimentation.

## Run tests

```bash
docker compose exec backend pytest
```

## Run evaluation

The success criteria, reviewer guidelines and dev/test split are in
`eval/guidelines.md`. Profiles live in `eval/profiles.csv`.

```bash
# 1. Write the blind sheets for a split (dev or test)
python -m eval.run_eval pool --split dev          # relevance sheet + separate method key
python -m eval.run_eval label-sheet --split dev   # reference-label sheet

# 2. Reviewers fill eval/labels/<split>_relevance_sheet.csv and
#    eval/labels/<split>_reference_labels.csv (never the *_key.csv file)

# 3. Score every fully filled sheet into eval/results.md
python -m eval.run_eval score
```

Pooling ranks against whichever database `DATABASE_URL` points at (local
Compose by default), so pool after importing the tenders you want to judge.
`eval/results.md` is the single source of truth for evaluation numbers.

## Data licence

Contains public sector information licensed under the Open Government Licence
v3.0. Source: Contracts Finder via Open Contracting Partnership.

## Known limitations

See `eval/results.md` for current evaluation results and limitations once
Prompt 10/12 have run.
