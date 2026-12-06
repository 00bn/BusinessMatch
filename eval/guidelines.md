# Evaluation guidelines

These are the fixed guidelines for the two success criteria. Reviewers read
this file before labelling; nothing in it changes once test labelling starts.

## Success criteria

1. **Ranking:** mean precision at 5 (P@5) of at least **0.80** across **10
   held-out company profiles**, i.e. on average at least four relevant tenders
   in each profile's top five. If a method returns fewer than five tenders, the
   empty positions count as not relevant. (The criterion calls this "Average
   Precision"; its own definition, four of five on average, is mean P@5, which
   is what we report.)
2. **Profile labels:** F1 of at least **0.80**, separately for sectors,
   activities, capabilities and keywords, comparing the labels the app
   suggests (before any user correction) with manually reviewed reference
   labels. Precision, recall and support (number of reference labels) are
   reported alongside F1.

## Development and test profiles

`eval/profiles.csv` lists every profile with a `split` column.

- **dev**: the 20 seeded demo companies. Use these to tune anything
  (thresholds, vocabulary, profile wording rules). Their numbers are
  diagnostic, never the reported result. The 10 fictional UK companies were
  written to fit the current tender pool, so dev precision is optimistic.
- **test**: 10 held-out profiles, written and committed **before** any ranking
  or label suggestion is run for them, and never edited afterwards. They are
  never used for tuning. Test numbers in `eval/results.md` are the reported
  result.

Choosing or editing profiles after seeing how they score would make the result
meaningless, so profiles are never swapped to improve a number.

## Ranking review (relevance)

`python -m eval.run_eval pool --split <dev|test>` writes two files:

- `eval/labels/<split>_relevance_sheet.csv`: what reviewers fill in. Each row
  is one unique (profile, tender) pair, pooled from the top five of both
  ranking methods, in shuffled order. It shows no method and no rank.
- `eval/labels/<split>_relevance_key.csv`: which method returned each row, at
  what rank. **Reviewers must not open this file.**

The pool covers every tender in the database at pooling time, open or closed,
so the snapshot doesn't change as deadlines pass. Each method's list is what
the app would show: the semantic list leaves out relevance below 20.

Fill the `relevant` column with `1` or `0` for every row:

**Relevant (1)** when a company with exactly this profile could credibly bid
for this tender as the main supplier: what the buyer is buying is one of the
profile's services, or a normal part of delivering one.

**Not relevant (0)** when:

- only a minor part of the scope matches (for example a building contract that
  includes some cleaning, for a cleaning company);
- the match is the type of buyer or setting, not the work (a school buying
  audit services is not relevant to a school caterer);
- the profile would need someone else to deliver the main scope;
- the text shown is too vague to tell what is being bought.

Judge only from the text in the sheet. Ignore location, contract value,
deadline and whether the tender is still open. Judge each row on its own, even
when two notices look alike.

## Label review (reference labels)

`python -m eval.run_eval label-sheet --split <dev|test>` writes
`eval/labels/<split>_reference_labels.csv`, one row per profile. It does not
show the app's suggestions.

For each profile, fill the four label columns with every label that applies,
separated by `;`, using only labels from `matching/vocabulary.yaml` (sector,
activity and capability `label` values, and the `keyword` list). Then set
`reviewed` to `yes`, including when a column is left empty because nothing
applies.

- **Sector / activity:** applies when the description or services state or
  clearly imply that the company works in it.
- **Capability:** applies only when explicitly stated (an accreditation,
  employer scheme or delivery commitment is never assumed).
- **Keyword:** applies when the company's work is about that term, not merely
  when the word appears.

## Scoring

`python -m eval.run_eval score` reads every fully filled sheet and rewrites
`eval/results.md`, the single source of truth for evaluation numbers. A sheet
with any unlabelled row is reported as incomplete and not scored.
