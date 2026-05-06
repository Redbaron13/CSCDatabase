# CSC Database

This project builds a searchable database of New Jersey Civil Service Commission decisions.

In simple terms, it does four main jobs:

1. It finds decision documents from the NJ CSC meeting pages.
2. It reads each PDF and pulls out useful information.
3. It saves the results into a SQLite database (`csc.db`).
4. It saves meeting-level commissioner vote data into a second SQLite database (`vote.db`).
5. It lets you search the decisions and run simple prediction/analysis tools.

## What The Program Is For

The goal of this project is to turn CSC decisions into something easier to search and compare than raw PDFs.

Instead of opening one PDF at a time, the program stores:

- meeting date
- case title
- CSC docket number
- decision type
- appeal type
- agency / appointing authority
- outcome
- vote
- vote breakdown by commissioner when the minutes specify it
- extracted issues and arguments
- full decision text
- timeline-style facts pulled from the document

This makes it possible to:

- search by keyword
- search by agency, issue, appeal type, or outcome
- compare similar cases
- build ML features from past decisions
- audit whether source meeting pages were fully imported
- review split votes, recusals, and abstentions by meeting item

## How It Works

The main data flow is:

1. `scraper.py` finds CSC meeting pages and linked decision PDFs.
2. `scraper.py` downloads each PDF.
3. `scraper.py` extracts text from the PDF using:
   - PyMuPDF (`fitz`) text extraction first
   - `pdftotext` as a fallback
   - OCR through `tesseract` for scanned/image-only PDFs
4. `parser.py` reads the text and tries to extract structured metadata.
5. `fact_extractor.py` pulls out timeline-style facts and date events.
6. `scraper.py` also parses meeting minutes pages to capture:
   - which commissioners were present
   - whether the meeting default was unanimous unless otherwise specified
   - per-item vote breakdowns
7. `scraper.py` reads the live CSC Office of the Chair / CEO page to save the current chair and commission roster.
8. `db.py` saves decision rows into `csc.db`, saves meeting vote rows into `vote.db`, and syncs matching vote summaries back onto decision rows.
9. `app.py` gives you a Streamlit interface to search decisions and review vote breakdowns.

## Main Files

### Core data pipeline

- `scraper.py`
  - discovers meeting pages and PDF links
  - downloads files
  - extracts text
  - parses meeting minutes
  - refreshes current chair metadata
  - inserts records into the databases

- `parser.py`
  - extracts titles, docket numbers, appeal type, outcome, vote, issues, and agency info
  - normalizes commissioner names and meeting-item codes for vote matching

- `meeting_minutes_parser.py`
  - parses minutes pages into attendance, meeting items, actions, and commissioner votes

- `fact_extractor.py`
  - extracts dates, event markers, working test period facts, extension/timeliness facts, and timeline features

- `db.py`
  - creates the `documents` table
  - creates the vote tables in `vote.db`
  - creates indexes
  - creates and rebuilds the FTS search table
  - syncs meeting vote data back into decision rows

- `run_pipeline.py`
  - main entry point for scraping

### Maintenance / repair tools

- `backfill_metadata.py`
  - re-runs parsing against text already saved in the database
  - useful after parser improvements

- `metadata_audit.py`
  - prints a database health summary with counts, issue buckets, and sample rows

- `meeting_audit.py`
  - compares live CSC meeting pages against `csc.db`
  - useful to check if meeting decisions were missed

### User interface

- `app.py`
  - Streamlit app for search, vote review, health review, case research, dashboards, prediction, and argument optimization

### Analysis / ML helpers

- `analysis_engine.py`
  - argument success summaries

- `timeline_ml_engine.py`
  - timeline-aware model training and prediction

- `ml_engine.py`, `prediction_engine.py`, `hybrid_predictor.py`
  - additional prediction helpers

- `precedent_finder.py`, `similarity_engine.py`, `clustering_engine.py`, `recommendation_engine.py`
  - finding related cases, clustering patterns, and recommending arguments

- `dashboard_engine.py`
  - case-research summaries and filtered pattern-dashboard summaries for the app

- `duplicate_resolution.py`
  - review duplicate meeting/file-code groups
  - safely delete only exact or clearly superseded duplicates

- `commissioner_engine.py`
  - commissioner stats, now using `vote.db` when available

- `embedding_engine.py`
  - embedding generation for future semantic search work

## Database Structure

There are now two SQLite databases:

- `csc.db`
  - decision-level records

- `vote.db`
  - meeting-level attendance and commissioner vote records

### `csc.db`

The main table is `documents`.

Important columns include:

- `meeting_date`
- `meeting_item`
- `source_kind`
- `decision_type`
- `appeal_type`
- `file_code`
- `csc_docket_number`
- `case_title`
- `agency_name`
- `agency_level`
- `appointing_authority`
- `outcome`
- `vote`
- `vote_breakdown`
- `yes_votes`
- `no_votes`
- `abstain_votes`
- `recuse_votes`
- `issues`
- `arguments`
- `text`
- `url`
- `source_url`
- `facts`
- `data_confidence`

There is also an FTS5 table used for full-text search in the Streamlit app.

### `vote.db`

Important tables include:

- `meetings`
  - one row per minutes page / meeting date

- `meeting_attendance`
  - one row per commissioner per meeting

- `meeting_items`
  - one row per agenda item or front-of-meeting action
  - stores vote summary, breakdown, linked decision metadata, and action text

- `commissioner_votes`
  - one row per commissioner vote per meeting item

- `source_metadata`
  - current chair / CEO page data such as the live chair name and current commission roster

## Setup

### 1. Create a virtual environment

```bash
python3 -m venv .venv
```

### 2. Install Python packages

```bash
.venv/bin/pip install -r requirements.txt
```

### 3. Make sure these system tools exist

- `pdftotext`
- `tesseract`

The scraper now uses both to improve PDF extraction, especially for scanned decisions.

## Common Commands

### Run the normal board-meeting scrape

```bash
.venv/bin/python run_pipeline.py --board-only
```

### Run a scrape, then clean up parsed fields, then print a health report

```bash
.venv/bin/python run_pipeline.py --years 2026 --post-backfill --backfill-missing-only --post-audit
```

### Audit the current database health

```bash
.venv/bin/python metadata_audit.py
```

### Backfill only rows that still need cleanup

```bash
.venv/bin/python backfill_metadata.py --missing-only
```

This now also refreshes chair metadata from the live CSC Office of the Chair / CEO page.

### Run a wider scrape

```bash
.venv/bin/python run_pipeline.py --full
```

### Import the older archive years (2024 through 2020)

```bash
.venv/bin/python run_pipeline.py --archive-only --years 2024 2023 2022 2021 2020
```

This targets the archived CSC meeting pages and ZIP bundles for those years only.
Because many older PDFs are scanned documents, this run is much larger and slower than the 2026 scrape.

### Re-parse saved rows after parser changes

```bash
.venv/bin/python backfill_metadata.py
```

To clean specific archive years one at a time without re-downloading everything:

```bash
.venv/bin/python archive_year_workflow.py --mode backfill --years 2024 2023 2022 2021 2020
```

### Rebuild one archive year from source

```bash
.venv/bin/python archive_year_workflow.py --mode reload --years 2023 --backup --stop-on-validation-error
```

This purges that year from `csc.db` and `vote.db`, re-imports it from the live archive source, then validates it.

### Validate one archive year

```bash
.venv/bin/python archive_year_validation.py --year 2024
```

This checks:

- source PDF count versus `csc.db`
- missing or extra URLs
- suspicious rows such as missing agencies or unknown outcomes
- sample item matches from the live minutes page when archive minutes HTML exists

### Audit whether live meeting pages match the database

Example for January through April 2026:

```bash
python3 meeting_audit.py --start 2026-01-01 --end 2026-04-30
```

### Open the search app

```bash
.venv/bin/streamlit run app.py
```

### Backfill historical vote history

```bash
.venv/bin/python vote_history_backfill.py --years 2020 2021 2022 2025
```

### Review duplicate groups

```bash
.venv/bin/python duplicate_resolution.py review
```

### Apply only safe duplicate deletions

```bash
.venv/bin/python duplicate_resolution.py delete
```

## Search App Tabs

The Streamlit app currently exposes these main tabs:

- `Search`
  - full-text search and filtering
  - vote filter and commissioner vote breakdown display

- `Vote Review`
  - shows split votes, abstentions, and recusals by meeting item
  - lets you filter by meeting date or commissioner

- `Database Health`
  - shows missing metadata, confidence buckets, vote-link coverage, and duplicate-review status

- `Case Research`
  - starts from a case ID
  - shows similar cases, cluster patterns, and argument trends

- `Pattern Dashboard`
  - shows filtered outcome, issue, argument, and commissioner patterns

- `Timeline ML Predictor`
  - predicts outcomes using issue, argument, timeline, and metadata features

- `Predict Existing Case`
  - runs the model against a saved case id

- `Argument Optimizer`
  - suggests stronger arguments from the saved decision patterns

## What Was Updated In This Pass

This repository was updated to improve accuracy and reliability in a few important ways:

- better case title extraction for:
  - multi-party matters
  - plural “In the Matters of ...” headings
  - reconsideration / reconsideration-style headings

- better outcome extraction for:
  - dismissed matters
  - remanded matters
  - OAL referral language
  - eligible-list removal language
  - reinstatement / vacatur / enforcement-style language
  - exam-score change orders
  - classification orders that uphold or re-review a position classification

- better PDF text extraction:
  - PyMuPDF text extraction
  - `pdftotext` fallback
  - OCR support for scanned PDFs

- `meeting_item` is now saved into the database
- commissioner attendance and item-level votes are now saved into `vote.db`
- matching votes are now synced back into `csc.db`
- the pipeline now scrapes the live CSC Office of the Chair / CEO page
- the Streamlit app now has a vote-review tab for split-vote inspection
- historical vote ingestion now covers archived 2020-2022 minutes and 2025 board minutes
- documents now carry a `data_confidence` score for cleaner review and filtering
- duplicate review and safe-delete tooling was added for archive file-code collisions
- the app now includes case-research and pattern-dashboard views

- `analysis_engine.py` was cleaned up so it is valid and usable again

- `meeting_audit.py` was added so coverage checks can be repeated easily

## Current Scope And Limits

This project is useful now, but it is still rule-based in several places.

That means:

- some metadata can still be imperfect if a PDF uses unusual formatting
- ML output should be treated as assistive, not authoritative
- outcomes like `dismissed`, `remanded`, and mixed-result orders may still need future modeling decisions
- a small set of duplicate groups are intentionally left for manual review when the archive files conflict on title or outcome

## Recommended Safe Workflow

If you make parser or scraper changes later, this is the safest order:

1. Back up `csc.db`.
2. Update the code.
3. Run `backfill_metadata.py`.
4. Run `meeting_audit.py` for the dates you care about.
5. If decisions are still missing, run `run_pipeline.py --board-only` or targeted imports.
6. Open the Streamlit app and spot-check a few records.

## Backup Note

A database backup from this repair pass was saved as:

- `csc.db.backup-2026-05-04`

That gives you a rollback point if you want to compare the older records against the repaired version.
