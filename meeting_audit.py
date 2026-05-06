import argparse
import html
import re
import sqlite3
import urllib.parse
import urllib.request
from collections import defaultdict
from datetime import date, datetime


BOARD_URL = "https://www.nj.gov/csc/about/meetings/"
USER_AGENT = "Mozilla/5.0 CSC Meeting Audit"


def fetch_text(url):
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.read().decode("utf-8", "ignore")


def parse_meeting_date(raw):
    return datetime.strptime(raw, "%Y-%m-%d").date()


def extract_meeting_date_from_agenda_url(url):
    decoded = urllib.parse.unquote(url)
    match = re.search(r'/(\d{1,2})-(\d{1,2})-(\d{2,4})\s+agenda\.pdf', decoded, re.IGNORECASE)
    if not match:
        return None

    month, day, year = match.groups()
    if len(year) == 2:
        year = f"20{year}"

    return date(int(year), int(month), int(day))


def extract_meeting_date_from_minutes_url(url):
    match = re.search(r'/(\d{4})(\d{2})(\d{2})m\.shtml', url, re.IGNORECASE)
    if not match:
        return None

    year, month, day = match.groups()
    return date(int(year), int(month), int(day))


def discover_meetings():
    html_text = fetch_text(BOARD_URL)
    hrefs = re.findall(r'href="([^"]+)"', html_text, flags=re.IGNORECASE)

    meetings = defaultdict(lambda: {"agenda_url": None, "minutes_url": None})

    for href in hrefs:
        href = html.unescape(html.unescape(href))
        full_url = urllib.parse.urljoin(BOARD_URL, href)
        lower_url = full_url.lower()

        agenda_date = extract_meeting_date_from_agenda_url(lower_url)
        if agenda_date:
            meetings[agenda_date]["agenda_url"] = full_url
            continue

        minutes_date = extract_meeting_date_from_minutes_url(lower_url)
        if minutes_date:
            meetings[minutes_date]["minutes_url"] = full_url

    return meetings


def decision_pdf_urls(minutes_url):
    html_text = fetch_text(minutes_url)
    hrefs = re.findall(r'href="([^"]+\.pdf)"', html_text, flags=re.IGNORECASE)
    urls = []

    for href in hrefs:
        href = html.unescape(html.unescape(href))

        if not re.search(r'(?:^|/)(?:a\d+|a-\d+|b-\d+)', href.lower()):
            continue

        urls.append(urllib.parse.urljoin(minutes_url, href))

    return sorted(set(urls))


def main():
    parser = argparse.ArgumentParser(
        description="Compare CSC board meeting decision PDFs against the local database."
    )
    parser.add_argument("--start", default="2026-01-01", help="Start date in YYYY-MM-DD format.")
    parser.add_argument("--end", default="2026-12-31", help="End date in YYYY-MM-DD format.")
    parser.add_argument("--db", default="csc.db", help="Path to the SQLite database.")
    args = parser.parse_args()

    start_date = parse_meeting_date(args.start)
    end_date = parse_meeting_date(args.end)

    meetings = discover_meetings()

    conn = sqlite3.connect(args.db)
    db_urls = {row[0] for row in conn.execute("SELECT url FROM documents")}
    conn.close()

    print("CSC Meeting Audit")
    print(f"Range: {start_date} to {end_date}")
    print("")

    for meeting_date in sorted(meetings):
        if not (start_date <= meeting_date <= end_date):
            continue

        row = meetings[meeting_date]
        agenda_status = "yes" if row["agenda_url"] else "no"
        minutes_status = "yes" if row["minutes_url"] else "no"

        print(f"{meeting_date} | agenda: {agenda_status} | minutes: {minutes_status}")

        if not row["minutes_url"]:
            print("  Minutes page not posted yet, so no decision-PDF audit was run.")
            continue

        expected_urls = decision_pdf_urls(row["minutes_url"])
        missing_urls = [url for url in expected_urls if url not in db_urls]

        print(f"  Decision PDFs on source page: {len(expected_urls)}")
        print(f"  Present in database: {len(expected_urls) - len(missing_urls)}")

        if missing_urls:
            print(f"  Missing from database: {len(missing_urls)}")
            for url in missing_urls:
                print(f"    - {urllib.parse.unquote(url.split('/')[-1])}")
        else:
            print("  Missing from database: 0")


if __name__ == "__main__":
    main()
