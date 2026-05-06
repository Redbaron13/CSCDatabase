import argparse
import json
import sqlite3

from cli_feedback import cli_banner, cli_step, configure_cli_feedback
from db import VOTE_DB_PATH, init_db
from scraper import sync_vote_history


DEFAULT_YEARS = [2020, 2021, 2022, 2025]


def summarize_vote_db():
    conn = sqlite3.connect(VOTE_DB_PATH)
    rows = conn.execute(
        """
        SELECT
            substr(meeting_date, 1, 4) AS year,
            COUNT(*) AS meetings
        FROM meetings
        GROUP BY substr(meeting_date, 1, 4)
        ORDER BY year
        """
    ).fetchall()

    item_rows = conn.execute(
        """
        SELECT
            substr(meeting_date, 1, 4) AS year,
            COUNT(*) AS items
        FROM meeting_items
        GROUP BY substr(meeting_date, 1, 4)
        ORDER BY year
        """
    ).fetchall()

    vote_rows = conn.execute(
        """
        SELECT
            substr(meeting_date, 1, 4) AS year,
            COUNT(*) AS votes
        FROM commissioner_votes
        GROUP BY substr(meeting_date, 1, 4)
        ORDER BY year
        """
    ).fetchall()
    conn.close()

    return {
        "meetings_by_year": rows,
        "items_by_year": item_rows,
        "votes_by_year": vote_rows,
    }


def main():
    parser = argparse.ArgumentParser(
        description=(
            "Backfill historical vote data from board minutes pages and archived ZIP minutes PDFs."
        )
    )
    parser.add_argument(
        "--years",
        nargs="+",
        type=int,
        default=DEFAULT_YEARS,
        help="Years to sync, for example: --years 2020 2021 2022 2025",
    )
    parser.add_argument(
        "--skip-board",
        action="store_true",
        help="Skip current/live board meeting pages.",
    )
    parser.add_argument(
        "--skip-archive-pages",
        action="store_true",
        help="Skip archived HTML minutes pages.",
    )
    parser.add_argument(
        "--skip-archive-zips",
        action="store_true",
        help="Skip archived ZIP minutes PDFs.",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Print step-by-step CLI progress and configuration details.",
    )
    args = parser.parse_args()

    configure_cli_feedback(args.verbose)
    cli_banner("CSC vote history backfill", args)

    with cli_step("Initialize databases"):
        init_db()

    with cli_step("Sync historical vote data"):
        sync_vote_history(
            target_years=args.years,
            include_board=not args.skip_board,
            include_archive_pages=not args.skip_archive_pages,
            include_archive_zips=not args.skip_archive_zips,
        )

    with cli_step("Summarize vote database coverage"):
        print(json.dumps(summarize_vote_db(), indent=2))


if __name__ == "__main__":
    main()
