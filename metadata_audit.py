import argparse
import json

from db_health import build_health_report, print_health_report


def main():
    parser = argparse.ArgumentParser(
        description=(
            "Summarize CSC database health, validation gaps, and sample problem rows."
        )
    )
    parser.add_argument(
        "--years",
        nargs="+",
        type=int,
        help="Only audit the listed years, for example: --years 2026 2024 2023",
    )
    parser.add_argument(
        "--sample-limit",
        default=8,
        type=int,
        help="Max sample rows to print per issue bucket.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print the report as JSON instead of a text summary.",
    )
    parser.add_argument(
        "--hide-samples",
        action="store_true",
        help="Print counts and breakdowns only.",
    )
    args = parser.parse_args()

    report = build_health_report(
        years=args.years,
        sample_limit=args.sample_limit,
    )

    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return

    print_health_report(report, show_samples=not args.hide_samples)


if __name__ == "__main__":
    main()
