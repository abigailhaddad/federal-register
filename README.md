# federal-register

Two things, both built on the official [FederalRegister.gov API](https://www.federalregister.gov/developers/documentation/api/v1) (no key):

1. **A mirror of the whole Federal Register** on Hugging Face,
   [abigailhaddad/federal-register](https://huggingface.co/datasets/abigailhaddad/federal-register): every
   document since 1994 (rules, proposed rules, notices, presidential documents, and the API's "uncategorized"
   documents), with metadata and full text, as Parquet partitioned by year. Refreshed daily.
2. **"AI safety in the Federal Register"**, a weekly topic of the Federal Data Stories newsletter
   ([data-stories.abigailhaddad.com/fr-ai](https://data-stories.abigailhaddad.com/fr-ai/)).

## The mirror (`src/fr_mirror`)

| Path on the Hub | What |
|---|---|
| `data/year=YYYY/YYYY-MM.parquet` | one row per document published that month |
| `checks/months/YYYY-MM.json` | per-day completeness checks for that month, and every document whose text couldn't be fetched |
| `checks/daily_counts.parquet`, `checks/failures.parquet`, `checks/summary.json` | all months' checks in one place |

Metadata is every field the API's document list returns except `page_views` and images. Full text is the
document's `raw_text_url` (GPO's plain text) with its HTML wrapper removed; `text_status` says `ok` or why not.

**Checks, every month, every day:**
- rows held = the API's own per-day count (`facets/daily`) = the `count` the day's listing reports;
- every document number in FederalRegister.gov's table of contents for that day's issue (`/issues/DATE.json`) is in the listing;
- document numbers are unique (the listing is deduped by document number);
- text failures are recorded, not dropped: the row stays with `full_text` empty.

A month is marked complete only when every day passes. The backfill (`.github/workflows/mirror-backfill.yml`)
works newest month first and skips complete months, so it resumes where it stopped. FederalRegister.gov serves
full text at about one file a second per client, so the full archive takes days of runs.

```bash
pip install -e ".[test]"
fr-mirror month 2026-11 --dry      # build one month without uploading
HF_TOKEN=... fr-mirror daily
HF_TOKEN=... fr-mirror backfill --from-year 1994 --minutes 330
```

## The weekly topic (`src/fr_ai`)

Regex screen in code ([`src/fr_ai/patterns.py`](src/fr_ai/patterns.py), one commented group per topic) ->
screen model -> pick model -> code checks. Prompts, scope, models and the cost cap are in
[`config/fr-ai.yaml`](config/fr-ai.yaml). Each week's full list (every document Claude read, its decision and
the supporting passage) is committed to [`lists/`](lists/). `tests/test_recall.py` holds known positives that don't say "AI" (CIRCIA, BIS advanced
computing rules, CISA critical-infrastructure notices and others); the screen must pass all of them.
Exploration: each week a seeded, term-stratified sample of documents the main screen missed (25 matching the
looser EXPLORE list in patterns.py, 8 matching nothing) gets the same classification; results go to
`exploration/log.csv`, up to two in-scope finds go in the email in their normal section (never the lead; marked `[explore]` in
the full list), and
terms that pass the threshold (3+ in-scope, 30%+, last 8 weeks) or frequent uncovered phrases in in-scope picks
become GitHub issues labelled `screen-proposal`. Nothing edits the main patterns automatically.
Method: [methods/fr-ai.md](methods/fr-ai.md). Schedule: Mondays 14:00 UTC (`.github/workflows/fr-ai-weekly.yml`).

```bash
fr-ai --week 2026-11-16 --mode dry-run --out out     # ANTHROPIC_API_KEY for the model stages
```
