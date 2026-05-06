import argparse

from backfill_metadata import backfill_documents
from cli_feedback import cli_banner, cli_step, configure_cli_feedback
from db import init_db, rebuild_fts
from db_health import build_health_report, print_health_report
from scraper import scrape


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--full", action="store_true", help="Run all board, archive, zip, and chair scraping.")
    parser.add_argument("--no-zips", action="store_true", help="Skip ZIP archive files.")
    parser.add_argument("--board-only", action="store_true", help="Only scrape board meeting pages.")
    parser.add_argument("--archive-only", action="store_true", help="Only scrape archive meeting pages and archive ZIPs.")
    parser.add_argument("--chair-only", action="store_true", help="Only scrape Chair/CEO decisions.")
    parser.add_argument(
        "--years",
        nargs="+",
        type=int,
        help="Only scrape the listed meeting years, for example: --years 2024 2023 2022 2021 2020"
    )
    parser.add_argument(
        "--post-backfill",
        action="store_true",
        help="Re-run parsing against scraped rows after ingestion finishes.",
    )
    parser.add_argument(
        "--backfill-missing-only",
        action="store_true",
        help="When used with --post-backfill, only touch rows that still need cleanup.",
    )
    parser.add_argument(
        "--post-audit",
        action="store_true",
        help="Print a database health summary after the pipeline finishes.",
    )
    parser.add_argument(
        "--sample-limit",
        default=8,
        type=int,
        help="Sample size to use for the post-run health report.",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Print step-by-step CLI progress and configuration details.",
    )
    args = parser.parse_args()

    configure_cli_feedback(args.verbose)
    cli_banner("CSC pipeline run", args)

    scrape_kwargs = {
        "include_zips": not args.no_zips,
        "target_years": args.years
    }

    with cli_step("Initialize databases"):
        init_db()

    with cli_step("Scrape and ingest decision sources"):
        if args.board_only:
            scrape(
                include_board=True,
                include_archive=False,
                include_zips=False,
                include_chair=False,
                target_years=args.years
            )
        elif args.archive_only:
            scrape(
                include_board=False,
                include_archive=True,
                include_zips=not args.no_zips,
                include_chair=False,
                target_years=args.years
            )
        elif args.chair_only:
            scrape(
                include_board=False,
                include_archive=False,
                include_zips=not args.no_zips,
                include_chair=True,
                target_years=args.years
            )
        elif args.full:
            scrape(
                include_board=True,
                include_archive=True,
                include_chair=True,
                **scrape_kwargs
            )
        else:
            scrape(
                include_board=True,
                include_archive=False,
                include_zips=False,
                include_chair=True,
                target_years=args.years
            )

    if args.post_backfill:
        with cli_step("Backfill parsed metadata"):
            backfill_documents(
                years=args.years,
                missing_only=args.backfill_missing_only,
                rebuild_search_index=False,
            )

    with cli_step("Rebuild full-text search index"):
        rebuild_fts()

    if args.post_audit:
        with cli_step("Generate post-run health report"):
            report = build_health_report(
                years=args.years,
                sample_limit=args.sample_limit,
            )
            print_health_report(report)

    print("Done.")


if __name__ == "__main__":
    main()
