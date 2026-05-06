import argparse
import json
import re
import sqlite3
import zipfile
from io import BytesIO

from db import DB_PATH
from meeting_minutes_parser import parse_minutes_html
from parser import extract_file_code, normalize_meeting_item_key
from scraper import (
    discover_archive_resources,
    discover_pdf_links_from_meeting,
    download_file,
    get_html,
    should_skip_zip_member,
)


BAD_AGENCY_RE = re.compile(
    r'(^$|^county$|^department$|^new jersey department$|ins sate zip|bemait address|^or department$)',
    re.IGNORECASE
)


def db_rows_for_year(year, db_path=DB_PATH):
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        """
        SELECT
            id,
            year,
            meeting_date,
            meeting_item,
            file_code,
            case_title,
            agency_name,
            outcome,
            vote,
            url,
            source_url,
            zip_member
        FROM documents
        WHERE year = ?
        ORDER BY id
        """,
        (int(year),),
    ).fetchall()
    conn.close()
    return rows


def build_expected_archive_urls(year):
    pages, zips = discover_archive_resources(target_years={int(year)})
    expected_urls = set()
    per_source_counts = []

    for page_url in pages:
        pdf_urls = discover_pdf_links_from_meeting(page_url)
        expected_urls.update(pdf_urls)
        per_source_counts.append(
            {
                "kind": "page",
                "source_url": page_url,
                "expected_documents": len(pdf_urls),
            }
        )

    for zip_url in zips:
        zip_bytes = download_file(zip_url)
        with zipfile.ZipFile(BytesIO(zip_bytes), "r") as zf:
            members = [
                member
                for member in zf.namelist()
                if member.lower().endswith(".pdf")
                and not member.startswith("__MACOSX/")
                and not should_skip_zip_member(member)
            ]

        per_source_counts.append(
            {
                "kind": "zip",
                "source_url": zip_url,
                "expected_documents": len(members),
            }
        )

        for member in members:
            expected_urls.add(f"{zip_url}#member={member}")

    return {
        "pages": pages,
        "zips": zips,
        "expected_urls": expected_urls,
        "per_source_counts": per_source_counts,
    }


def suspicious_rows(rows, limit=12):
    issues = []

    for row in rows:
        flags = []
        agency_name = (row["agency_name"] or "").strip()
        case_title = row["case_title"] or ""
        outcome = (row["outcome"] or "").strip().lower()

        if not agency_name:
            flags.append("missing_agency")
        elif BAD_AGENCY_RE.search(agency_name):
            flags.append("bad_agency")

        if "unknown case" in case_title.lower() or "unknown title" in case_title.lower():
            flags.append("unknown_title")

        if not outcome or outcome == "unknown":
            flags.append("unknown_outcome")

        if flags:
            issues.append(
                {
                    "id": row["id"],
                    "meeting_date": row["meeting_date"],
                    "file_code": row["file_code"],
                    "case_title": case_title,
                    "agency_name": agency_name,
                    "outcome": row["outcome"],
                    "flags": flags,
                }
            )

    return issues[:limit], len(issues)


def build_minutes_validation(year, db_rows, sample_limit=6):
    docs_by_key = {}

    for row in db_rows:
        item_key = normalize_meeting_item_key(row["meeting_item"] or row["file_code"])
        if not row["meeting_date"] or not item_key:
            continue
        docs_by_key[(row["meeting_date"], item_key)] = row

    pages, _ = discover_archive_resources(target_years={int(year)})
    expected_item_keys = {}

    matched = 0
    missing = 0
    checked = 0
    matched_samples = []
    missing_samples = []

    for page_url in pages:
        pdf_urls = discover_pdf_links_from_meeting(page_url)
        html_text = get_html(page_url)
        payload = parse_minutes_html(html_text, page_url)
        meeting_date = payload.get("meeting_date")
        expected_item_keys[meeting_date] = {
            normalize_meeting_item_key(extract_file_code(pdf_url))
            for pdf_url in pdf_urls
            if extract_file_code(pdf_url)
        }

        for item in payload.get("items", []):
            item_code = item.get("item_code") or ""
            item_key = normalize_meeting_item_key(item.get("item_key") or item_code)

            if not re.match(r"^[AB]-\d+$", item_code):
                continue

            if item_key not in expected_item_keys.get(meeting_date, set()):
                continue

            checked += 1
            doc = docs_by_key.get((meeting_date, item_key))

            if doc:
                matched += 1
                if len(matched_samples) < sample_limit:
                    matched_samples.append(
                        {
                            "meeting_date": meeting_date,
                            "item_code": item_code,
                            "minutes_title": item.get("item_title"),
                            "db_case_title": doc["case_title"],
                            "vote_summary": item.get("vote_summary"),
                        }
                    )
            else:
                missing += 1
                if len(missing_samples) < sample_limit:
                    missing_samples.append(
                        {
                            "meeting_date": meeting_date,
                            "item_code": item_code,
                            "minutes_title": item.get("item_title"),
                        }
                    )

    return {
        "checked_items": checked,
        "matched_items": matched,
        "missing_items": missing,
        "matched_samples": matched_samples,
        "missing_samples": missing_samples,
    }


def validate_archive_year(year, db_path=DB_PATH, sample_limit=6):
    year = int(year)
    rows = db_rows_for_year(year, db_path=db_path)
    source = build_expected_archive_urls(year)
    db_urls = {row["url"] for row in rows}

    suspicious_sample, suspicious_count = suspicious_rows(rows, limit=sample_limit)
    minutes_summary = build_minutes_validation(year, rows, sample_limit=sample_limit)

    missing_urls = sorted(source["expected_urls"] - db_urls)
    extra_urls = sorted(db_urls - source["expected_urls"])

    return {
        "year": year,
        "db_documents": len(rows),
        "expected_documents": len(source["expected_urls"]),
        "missing_url_count": len(missing_urls),
        "extra_url_count": len(extra_urls),
        "missing_urls": missing_urls[:sample_limit],
        "extra_urls": extra_urls[:sample_limit],
        "source_counts": source["per_source_counts"],
        "suspicious_row_count": suspicious_count,
        "suspicious_rows": suspicious_sample,
        "minutes_validation": minutes_summary,
    }


def print_validation_summary(summary):
    print(f"Archive Validation | Year {summary['year']}")
    print(f"  Expected documents: {summary['expected_documents']}")
    print(f"  Database documents: {summary['db_documents']}")
    print(f"  Missing URLs: {summary['missing_url_count']}")
    print(f"  Extra URLs: {summary['extra_url_count']}")
    print(f"  Suspicious rows: {summary['suspicious_row_count']}")

    minutes = summary["minutes_validation"]
    if minutes["checked_items"]:
        print(
            f"  Minutes item matches: {minutes['matched_items']}/{minutes['checked_items']}"
        )
    else:
        print("  Minutes item matches: n/a")

    if summary["missing_urls"]:
        print("  Missing URL samples:")
        for url in summary["missing_urls"]:
            print(f"    - {url}")

    if summary["extra_urls"]:
        print("  Extra URL samples:")
        for url in summary["extra_urls"]:
            print(f"    - {url}")

    if summary["suspicious_rows"]:
        print("  Suspicious row samples:")
        for row in summary["suspicious_rows"]:
            flags = ", ".join(row["flags"])
            print(
                f"    - {row['meeting_date']} {row['file_code']} | "
                f"{row['case_title']} | {row['agency_name']} | {row['outcome']} | {flags}"
            )

    matched_samples = minutes["matched_samples"]
    if matched_samples:
        print("  Minutes validation samples:")
        for sample in matched_samples:
            print(
                f"    - {sample['meeting_date']} {sample['item_code']} | "
                f"minutes: {sample['minutes_title']} | db: {sample['db_case_title']} | "
                f"vote: {sample['vote_summary']}"
            )

    if minutes["missing_samples"]:
        print("  Minutes items missing from csc.db:")
        for sample in minutes["missing_samples"]:
            print(
                f"    - {sample['meeting_date']} {sample['item_code']} | "
                f"{sample['minutes_title']}"
            )


def main():
    parser = argparse.ArgumentParser(
        description="Validate one CSC archive year against the live archive source and minutes pages."
    )
    parser.add_argument("--year", required=True, type=int, help="Archive year to validate.")
    parser.add_argument("--db", default=DB_PATH, help="Path to csc.db.")
    parser.add_argument("--sample-limit", default=6, type=int, help="Max samples per section.")
    parser.add_argument("--json", action="store_true", help="Print JSON instead of text.")
    args = parser.parse_args()

    summary = validate_archive_year(
        args.year,
        db_path=args.db,
        sample_limit=args.sample_limit,
    )

    if args.json:
        print(json.dumps(summary, indent=2, ensure_ascii=False))
    else:
        print_validation_summary(summary)


if __name__ == "__main__":
    main()
