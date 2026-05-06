import argparse
import shutil
from datetime import datetime

from archive_year_validation import print_validation_summary, validate_archive_year
from backfill_metadata import backfill_documents
from cli_feedback import cli_banner, cli_step, configure_cli_feedback
from db import DB_PATH, VOTE_DB_PATH, purge_year, rebuild_fts
from scraper import scrape


DEFAULT_YEARS = [2024, 2023, 2022, 2021, 2020]


def log(msg):
    print(f"[ARCHIVE-WORKFLOW] {msg}")


def backup_databases():
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    csc_backup = f"{DB_PATH}.workflow-backup-{stamp}"
    vote_backup = f"{VOTE_DB_PATH}.workflow-backup-{stamp}"
    shutil.copy2(DB_PATH, csc_backup)
    shutil.copy2(VOTE_DB_PATH, vote_backup)
    log(f"Created backups: {csc_backup} | {vote_backup}")


def process_year(year, mode, sample_limit, stop_on_validation_error):
    year = int(year)
    log(f"Starting year {year} in mode={mode}")

    if mode == "reload":
        purge_year(year, purge_votes=True)
        scrape(
            include_board=False,
            include_archive=True,
            include_zips=True,
            include_chair=False,
            target_years={year},
            refresh_chair_office=False,
        )
        rebuild_fts()
    elif mode == "backfill":
        backfill_documents(years=[year])
    elif mode != "validate":
        raise ValueError(f"Unsupported mode: {mode}")

    summary = validate_archive_year(year, sample_limit=sample_limit)
    print_validation_summary(summary)

    has_errors = (
        summary["missing_url_count"] > 0
        or summary["extra_url_count"] > 0
    )

    if stop_on_validation_error and has_errors:
        raise RuntimeError(f"Validation failed for year {year}")

    log(f"Completed year {year}")
    return summary


def main():
    parser = argparse.ArgumentParser(
        description=(
            "Run CSC archive years one at a time. "
            "Use mode=backfill to clean the current database, "
            "mode=reload to purge and re-import from source, "
            "or mode=validate to just audit."
        )
    )
    parser.add_argument(
        "--mode",
        choices=["backfill", "reload", "validate"],
        default="backfill",
        help="Workflow mode. Default is backfill for a fast current-database cleanup.",
    )
    parser.add_argument(
        "--years",
        nargs="+",
        type=int,
        default=DEFAULT_YEARS,
        help="Years to process in order, for example: --years 2024 2023 2022",
    )
    parser.add_argument(
        "--sample-limit",
        type=int,
        default=5,
        help="Number of validation samples to print per section.",
    )
    parser.add_argument(
        "--stop-on-validation-error",
        action="store_true",
        help="Stop immediately if a year has missing or extra source URLs.",
    )
    parser.add_argument(
        "--backup",
        action="store_true",
        help="Create timestamped database backups before running.",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Print step-by-step CLI progress and configuration details.",
    )
    args = parser.parse_args()

    configure_cli_feedback(args.verbose)
    cli_banner("CSC archive year workflow", args)

    if args.backup:
        with cli_step("Create database backups"):
            backup_databases()

    for year in args.years:
        with cli_step(f"Process archive year {year}"):
            process_year(
                year=year,
                mode=args.mode,
                sample_limit=args.sample_limit,
                stop_on_validation_error=args.stop_on_validation_error,
            )


if __name__ == "__main__":
    main()
