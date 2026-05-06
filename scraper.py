import html
import json
import os
import re
import subprocess
import tempfile
import time
import zipfile
from urllib.parse import unquote, urljoin

import fitz
import requests
from bs4 import BeautifulSoup

from data_quality import compute_data_confidence
from db import get_conn, save_minutes_payload, save_source_metadata
from document_pipeline import build_document_fields, extract_document_date_from_text
from meeting_minutes_parser import (
    extract_chair_decision_date,
    parse_chair_page_html,
    parse_minutes_html,
    parse_minutes_text,
)
from parser import (
    extract_file_code,
    normalize_text
)

try:
    import pytesseract
    from PIL import Image
    OCR_ENABLED = True
except Exception:
    OCR_ENABLED = False


BASE = "https://www.nj.gov"
BOARD_URL = "https://www.nj.gov/csc/about/meetings/"
ARCHIVE_URL = "https://www.nj.gov/csc/about/meetings/schedule/archive.shtml"
CHAIR_URL = "https://www.nj.gov/csc/about/meetings/2023d/"
CHAIR_OFFICE_URL = "https://www.nj.gov/csc/about/chair/"

HEADERS = {
    "User-Agent": "Mozilla/5.0 CSC Research Scraper"
}

MEETING_PAGE_URL_RE = re.compile(
    r"/csc/about/meetings/(?:\d{4}m/)?(\d{8})(?:m\d*)?\.shtml$",
    re.IGNORECASE
)
GENERIC_DATE_RE = re.compile(
    r"(?<!\d)(\d{1,2})[-/](\d{1,2})[-/](\d{2,4})(?!\d)"
)
ZIP_MINUTES_PDF_RE = re.compile(
    r"(^|/)(?:meeting\s+minutes\s+)?\d{6}m(?:\s*\(\d+\))?\.pdf$",
    re.IGNORECASE
)


def log(msg):
    print(f"[SCRAPER] {msg}")


def is_non_decision_placeholder(text):
    normalized = re.sub(r"\s+", " ", (text or "").lower())
    return "no decisions were issued in the month of" in normalized


def normalize_text_preserve_lines(text):
    if not text:
        return ""

    text = html.unescape(text)
    lines = []

    for raw_line in text.splitlines():
        line = raw_line.replace("\xa0", " ")
        line = line.replace("’", "'").replace("‘", "'")
        line = line.replace("–", "-").replace("—", "-").replace("‑", "-")
        line = re.sub(r"\s+", " ", line).strip()
        if line:
            lines.append(line)

    return "\n".join(lines)


def get_soup(url):
    log(f"Fetching: {url}")

    r = requests.get(url, headers=HEADERS, timeout=30)
    log(f"Status: {r.status_code}")

    r.raise_for_status()

    return BeautifulSoup(r.text, "html.parser")


def get_html(url):
    log(f"Fetching HTML: {url}")

    r = requests.get(url, headers=HEADERS, timeout=30)
    log(f"Status: {r.status_code}")

    r.raise_for_status()

    return r.text


def safe_url(href, base_url=BASE):
    if not href:
        return None

    href = html.unescape(href)
    return urljoin(base_url, href)


def normalize_years(target_years):
    if not target_years:
        return None

    years = set()

    for year in target_years:
        try:
            years.add(int(year))
        except (TypeError, ValueError):
            continue

    return years or None


def format_date_parts(month, day, year):
    month = int(month)
    day = int(day)
    year = int(year)

    if year < 100:
        year += 2000

    return f"{year:04d}-{month:02d}-{day:02d}"


def is_meeting_page_url(url):
    decoded = unquote(url or "")
    return bool(MEETING_PAGE_URL_RE.search(decoded))


def filter_urls_by_year(urls, target_years):
    years = normalize_years(target_years)

    if not years:
        return urls

    filtered = []

    for url in urls:
        year = extract_year_from_url(url)

        if year in years:
            filtered.append(url)

    return filtered


def extract_year_from_url(url):
    decoded = unquote(url or "")

    m = re.search(r'/(\d{4})%20pdf%20decisions/', url or "", re.IGNORECASE)
    if m:
        return int(m.group(1))

    m = re.search(r'/(\d{4})\s*pdf\s*decisions/', decoded, re.IGNORECASE)
    if m:
        return int(m.group(1))

    m = re.search(r'/archive/(\d{4})/', decoded, re.IGNORECASE)
    if m:
        return int(m.group(1))

    meeting_date = extract_meeting_date_from_url(decoded)
    if meeting_date:
        return int(meeting_date[:4])

    m = re.search(r'\b(20\d{2})\b', decoded)
    if m:
        return int(m.group(1))

    return None


def extract_meeting_date_from_url(url):
    decoded = unquote(url or "")

    chair_date = extract_chair_decision_date(decoded)

    if chair_date:
        return chair_date

    meeting_page_match = MEETING_PAGE_URL_RE.search(decoded)
    if meeting_page_match:
        digits = meeting_page_match.group(1)
        return f"{digits[:4]}-{digits[4:6]}-{digits[6:8]}"

    meeting_dir_match = re.search(
        r'/(\d{1,2})-(\d{1,2})-(\d{2,4})\s+meeting/',
        decoded,
        re.IGNORECASE
    )
    if meeting_dir_match:
        return format_date_parts(*meeting_dir_match.groups())

    generic_date_match = GENERIC_DATE_RE.search(decoded)
    if generic_date_match:
        return format_date_parts(*generic_date_match.groups())

    return ""


def document_exists(url):
    conn = get_conn()
    c = conn.cursor()

    row = c.execute(
        "SELECT id FROM documents WHERE url = ? LIMIT 1",
        (url,)
    ).fetchone()

    conn.close()

    return row is not None


def is_minutes_pdf_member(member):
    decoded = unquote(member or "")
    return bool(ZIP_MINUTES_PDF_RE.search(decoded))


def discover_board_meeting_pages():
    soup = get_soup(BOARD_URL)

    pages = []

    for a in soup.find_all("a", href=True):
        href = a["href"]

        if is_meeting_page_url(href):
            full = safe_url(href, BOARD_URL)
            if full:
                pages.append(full)

    pages = sorted(set(pages), reverse=True)

    log(f"Board meeting pages found: {len(pages)}")
    return pages


def discover_archive_resources(target_years=None):
    soup = get_soup(ARCHIVE_URL)

    pages = []
    zips = []

    for a in soup.find_all("a", href=True):
        href = a["href"]
        full = safe_url(href, ARCHIVE_URL)

        if not full:
            continue

        lower = full.lower()

        if is_meeting_page_url(full):
            pages.append(full)

        if lower.endswith(".zip"):
            zips.append(full)

    pages = sorted(set(filter_urls_by_year(pages, target_years)), reverse=True)
    zips = sorted(set(filter_urls_by_year(zips, target_years)), reverse=True)

    log(f"Archive meeting pages found: {len(pages)}")
    log(f"Archive zip files found: {len(zips)}")

    return pages, zips


def discover_chair_resources():
    visited = set()
    pages_to_visit = [CHAIR_URL]
    pdfs = []
    zips = []

    while pages_to_visit:
        page = pages_to_visit.pop(0)

        if page in visited:
            continue

        visited.add(page)

        try:
            soup = get_soup(page)
        except Exception as e:
            log(f"Chair page fetch failed: {page} - {e}")
            continue

        for a in soup.find_all("a", href=True):
            full = safe_url(a["href"], page)

            if not full:
                continue

            lower = full.lower()

            if "/csc/about/meetings/2023d/" not in lower:
                continue

            if lower.endswith(".pdf"):
                pdfs.append(full)
            elif lower.endswith(".zip"):
                zips.append(full)
            elif lower.endswith(".shtml") or lower.endswith("/"):
                if full not in visited and full not in pages_to_visit:
                    pages_to_visit.append(full)

    pdfs = sorted(set(pdfs), reverse=True)
    zips = sorted(set(zips), reverse=True)

    log(f"Chair PDFs found: {len(pdfs)}")
    log(f"Chair ZIPs found: {len(zips)}")

    return pdfs, zips


def extract_document_meeting_date(url=None, source_url=None, zip_member=None, text=""):
    for candidate in (url, zip_member, source_url):
        meeting_date = extract_meeting_date_from_url(candidate)
        if meeting_date:
            return meeting_date

    meeting_date = extract_document_date_from_text(text)
    if meeting_date:
        return meeting_date

    return ""


def extract_document_year(url=None, source_url=None, zip_member=None, meeting_date="", text=""):
    for candidate in (url, zip_member, source_url):
        year = extract_year_from_url(candidate)
        if year:
            return year

    if meeting_date:
        return int(meeting_date[:4])

    issued_date = extract_document_date_from_text(text)
    if issued_date:
        return int(issued_date[:4])

    return None


def should_skip_zip_member(member, source_kind="commission"):
    decoded = unquote(member or "")

    if source_kind != "commission":
        return False

    if is_minutes_pdf_member(decoded):
        return True

    return not extract_file_code(decoded)


def discover_pdf_links_from_meeting(page_url):
    soup = get_soup(page_url)

    links = []

    for a in soup.find_all("a", href=True):
        href = html.unescape(a["href"])

        if not href.lower().endswith(".pdf"):
            continue

        if not re.search(r'(?:^|/)(?:a\d+|a-\d+|b\d+|b-\d+)', href.lower()):
            continue

        full = safe_url(href, page_url)

        if full:
            links.append(full)

    links = sorted(set(links))

    log(f"Decision PDFs on page {page_url}: {len(links)}")
    return links


def ingest_meeting_minutes_page(page_url):
    try:
        html_text = get_html(page_url)
    except Exception as e:
        log(f"Meeting minutes fetch failed: {page_url} - {e}")
        return

    try:
        payload = parse_minutes_html(html_text, page_url)
        save_minutes_payload(payload)
    except Exception as e:
        log(f"Meeting minutes parse failed: {page_url} - {e}")


def ingest_meeting_minutes_pdf_bytes(pdf_bytes, source_url, zip_member=None):
    try:
        text = extract_pdf_text_from_bytes(pdf_bytes, preserve_lines=True)
    except Exception as e:
        log(f"Meeting minutes PDF extraction failed: {source_url} {zip_member or ''} - {e}")
        return

    if len(text.strip()) < 100:
        log(f"Meeting minutes PDF skipped due to insufficient text: {zip_member or source_url}")
        return

    synthetic_source = source_url

    if zip_member:
        synthetic_source = f"{source_url}#member={zip_member}"

    try:
        payload = parse_minutes_text(text, synthetic_source)
        save_minutes_payload(payload)
        log(f"Meeting minutes PDF ingested: {zip_member or source_url}")
    except Exception as e:
        log(f"Meeting minutes PDF parse failed: {source_url} {zip_member or ''} - {e}")


def refresh_chair_office_metadata():
    try:
        html_text = get_html(CHAIR_OFFICE_URL)
    except Exception as e:
        log(f"Chair office page fetch failed: {CHAIR_OFFICE_URL} - {e}")
        return

    try:
        payload = parse_chair_page_html(html_text, CHAIR_OFFICE_URL)
        save_source_metadata(payload)
        log(
            f"Chair office metadata saved: "
            f"{payload.get('chair_name') or 'unknown chair'}"
        )
    except Exception as e:
        log(f"Chair office page parse failed: {CHAIR_OFFICE_URL} - {e}")


def download_file(url):
    log(f"Downloading: {url}")

    r = requests.get(url, headers=HEADERS, timeout=90)
    log(f"Download status: {r.status_code}, bytes: {len(r.content)}")

    r.raise_for_status()

    return r.content


def ocr_page(page, page_number):
    if not OCR_ENABLED:
        log(f"[OCR SKIPPED] Page {page_number}: OCR unavailable")
        return ""

    try:
        log(f"[OCR] Page {page_number} triggered")

        matrix = fitz.Matrix(2, 2)
        pix = page.get_pixmap(matrix=matrix, alpha=False)
        img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)

        text = pytesseract.image_to_string(img, config="--psm 6")

        log(f"[OCR] Page {page_number}: {len(text)} chars")

        return text

    except Exception as e:
        log(f"[OCR ERROR] Page {page_number}: {e}")
        return ""


def extract_pdf_text_from_bytes(pdf_bytes, preserve_lines=False):
    with tempfile.NamedTemporaryFile(delete=False, suffix=".pdf") as tmp:
        tmp.write(pdf_bytes)
        tmp_path = tmp.name

    try:
        return extract_pdf_text(tmp_path, preserve_lines=preserve_lines)
    finally:
        try:
            os.remove(tmp_path)
        except OSError:
            pass


def extract_pdf_text_with_pdftotext(path, preserve_lines=False):
    try:
        result = subprocess.run(
            ["pdftotext", "-nopgbrk", path, "-"],
            capture_output=True,
            check=True
        )
    except FileNotFoundError:
        log("[PDFTOTEXT SKIPPED] pdftotext not available")
        return ""
    except subprocess.CalledProcessError as e:
        stderr = (e.stderr or b"").decode("utf-8", errors="ignore").strip()
        log(f"[PDFTOTEXT ERROR] {stderr or e}")
        return ""

    raw_text = result.stdout.decode("utf-8", errors="ignore")
    text = (
        normalize_text_preserve_lines(raw_text)
        if preserve_lines
        else normalize_text(raw_text)
    )
    log(f"[PDFTOTEXT] Extracted {len(text)} chars")
    return text


def extract_pdf_text(path, preserve_lines=False):
    log(f"Opening PDF: {path}")

    doc = fitz.open(path)

    try:
        full_text_parts = []

        for i, page in enumerate(doc, start=1):
            native_text = page.get_text() or ""

            if len(native_text.strip()) < 50 and OCR_ENABLED:
                text = ocr_page(page, i)
            else:
                text = native_text
                log(f"[TEXT] Page {i}: {len(text)} chars")

            full_text_parts.append(text)
    finally:
        doc.close()

    joined_text = "\n".join(full_text_parts)
    fitz_text = (
        normalize_text_preserve_lines(joined_text)
        if preserve_lines
        else normalize_text(joined_text)
    )
    pdftotext_text = extract_pdf_text_with_pdftotext(path, preserve_lines=preserve_lines)

    text = fitz_text

    if len(pdftotext_text) > len(text):
        log(
            f"[PDFTEXT SELECTED] pdftotext text longer than fitz text "
            f"({len(pdftotext_text)} vs {len(text)})"
        )
        text = pdftotext_text

    log(f"TOTAL TEXT LENGTH: {len(text)}")

    return text


def insert_doc(data):
    conn = get_conn()
    c = conn.cursor()

    log("Inserting document")
    log(f"Title: {data.get('case_title')}")
    log(f"Agency: {data.get('agency_name')}")
    log(f"Agency Level: {data.get('agency_level')}")
    log(f"Appeal Type: {data.get('appeal_type')}")
    log(f"ALJ Recommendation: {data.get('alj_recommendation')}")
    log(f"Outcome: {data.get('outcome')}")
    log(f"Appellant Result: {data.get('appellant_result')}")
    log(f"Disposition Kind: {data.get('disposition_kind')}")
    log(f"Disposition Target: {data.get('disposition_target')}")
    log(f"Disposition Reason: {data.get('disposition_reason')}")
    log(f"Remand Target: {data.get('remand_target')}")
    log(f"Procedural Posture: {data.get('procedural_posture')}")
    log(f"Vote: {data.get('vote')}")
    log(f"Issues: {data.get('issues')}")
    log(f"Arguments: {data.get('arguments')}")
    log(f"Topic Tags: {data.get('topic_tags')}")
    log(f"Headnote: {data.get('headnote')}")
    log(f"Data Confidence: {data.get('data_confidence')}")
    log(f"URL: {data.get('url')}")

    c.execute("""
    INSERT INTO documents (
        year,
        meeting_date,
        meeting_item,
        source_kind,
        decision_type,
        appeal_type,
        file_code,
        csc_docket_number,
        case_title,
        agency_name,
        agency_level,
        appointing_authority,
        alj_recommendation,
        outcome,
        appellant_result,
        disposition_kind,
        disposition_target,
        disposition_reason,
        remand_target,
        procedural_posture,
        vote,
        vote_breakdown,
        yes_votes,
        no_votes,
        abstain_votes,
        recuse_votes,
        issues,
        arguments,
        text,
        url,
        source_url,
        zip_member,
        facts,
        data_confidence,
        topic_tags,
        headnote
    )
    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        data.get("year"),
        data.get("meeting_date"),
        data.get("meeting_item"),
        data.get("source_kind"),
        data.get("decision_type"),
        data.get("appeal_type"),
        data.get("file_code"),
        data.get("csc_docket_number"),
        data.get("case_title"),
        data.get("agency_name"),
        data.get("agency_level"),
        data.get("appointing_authority"),
        data.get("alj_recommendation"),
        data.get("outcome"),
        data.get("appellant_result"),
        data.get("disposition_kind"),
        data.get("disposition_target"),
        data.get("disposition_reason"),
        data.get("remand_target"),
        data.get("procedural_posture"),
        data.get("vote"),
        data.get("vote_breakdown"),
        data.get("yes_votes"),
        data.get("no_votes"),
        data.get("abstain_votes"),
        data.get("recuse_votes"),
        data.get("issues"),
        data.get("arguments"),
        data.get("text"),
        data.get("url"),
        data.get("source_url"),
        data.get("zip_member"),
        json.dumps(data.get("facts", {}), ensure_ascii=False),
        data.get("data_confidence"),
        data.get("topic_tags"),
        data.get("headnote"),
    ))

    doc_id = c.lastrowid

    c.execute(
        "INSERT INTO documents_fts(rowid, text) VALUES (?, ?)",
        (doc_id, data.get("text", ""))
    )

    conn.commit()
    conn.close()

    log(f"Inserted document ID: {doc_id}")


def classify_source_kind(url, default="commission"):
    lower = (url or "").lower()

    if "/2023d/" in lower or "chair" in lower:
        return "chair"

    return default


def process_pdf_bytes(pdf_bytes, url, source_url=None, zip_member=None, source_kind=None):
    if document_exists(url):
        log(f"Skipping existing document: {url}")
        return

    text = extract_pdf_text_from_bytes(pdf_bytes)

    if len(text.strip()) < 50:
        log("Skipping: insufficient text")
        return

    if is_non_decision_placeholder(text):
        log(f"Skipping non-decision placeholder PDF: {url}")
        return

    resolved_source_kind = source_kind or classify_source_kind(source_url or url)
    parsed_fields = build_document_fields(text, url, source_kind=resolved_source_kind)
    file_code = parsed_fields["file_code"]

    meeting_date = extract_document_meeting_date(
        url=url,
        source_url=source_url,
        zip_member=zip_member,
        text=text,
    )
    year = extract_document_year(
        url=url,
        source_url=source_url,
        zip_member=zip_member,
        meeting_date=meeting_date,
        text=text,
    )

    data = {
        "year": year,
        "meeting_date": meeting_date,
        "meeting_item": file_code,
        "source_kind": resolved_source_kind,
        "decision_type": parsed_fields.get("decision_type"),
        "appeal_type": parsed_fields.get("appeal_type"),
        "file_code": file_code,
        "csc_docket_number": parsed_fields.get("csc_docket_number"),
        "case_title": parsed_fields.get("case_title"),
        "agency_name": parsed_fields.get("agency_name"),
        "agency_level": parsed_fields.get("agency_level"),
        "appointing_authority": parsed_fields.get("appointing_authority"),
        "alj_recommendation": parsed_fields.get("alj_recommendation"),
        "outcome": parsed_fields.get("outcome"),
        "appellant_result": parsed_fields.get("appellant_result"),
        "disposition_kind": parsed_fields.get("disposition_kind"),
        "disposition_target": parsed_fields.get("disposition_target"),
        "disposition_reason": parsed_fields.get("disposition_reason"),
        "remand_target": parsed_fields.get("remand_target"),
        "procedural_posture": parsed_fields.get("procedural_posture"),
        "vote": parsed_fields.get("vote"),
        "vote_breakdown": parsed_fields.get("vote_breakdown"),
        "yes_votes": parsed_fields.get("yes_votes"),
        "no_votes": parsed_fields.get("no_votes"),
        "abstain_votes": parsed_fields.get("abstain_votes"),
        "recuse_votes": parsed_fields.get("recuse_votes"),
        "issues": parsed_fields.get("issues"),
        "arguments": parsed_fields.get("arguments"),
        "text": text,
        "url": url,
        "source_url": source_url or url,
        "zip_member": zip_member,
        "facts": parsed_fields.get("facts", {})
    }
    data["data_confidence"] = compute_data_confidence(data)
    data["topic_tags"] = parsed_fields.get("topic_tags")
    data["headnote"] = parsed_fields.get("headnote")

    insert_doc(data)


def process_pdf_url(url, source_kind=None):
    if document_exists(url):
        log(f"Skipping existing document: {url}")
        return

    try:
        pdf_bytes = download_file(url)
    except Exception as e:
        log(f"Download failed: {url} - {e}")
        return

    process_pdf_bytes(
        pdf_bytes,
        url=url,
        source_url=url,
        zip_member=None,
        source_kind=source_kind or classify_source_kind(url)
    )


def process_zip_url(zip_url, source_kind="commission"):
    try:
        zip_bytes = download_file(zip_url)
    except Exception as e:
        log(f"ZIP download failed: {zip_url} - {e}")
        return

    with tempfile.NamedTemporaryFile(delete=False, suffix=".zip") as tmp:
        tmp.write(zip_bytes)
        tmp_path = tmp.name

    try:
        with zipfile.ZipFile(tmp_path, "r") as zf:
            members = [
                m for m in zf.namelist()
                if m.lower().endswith(".pdf") and not m.startswith("__MACOSX/")
            ]

            log(f"ZIP members found in {zip_url}: {len(members)}")

            for member in members:
                synthetic_url = f"{zip_url}#member={member}"

                if source_kind == "commission" and is_minutes_pdf_member(member):
                    try:
                        minutes_pdf_bytes = zf.read(member)
                    except Exception as e:
                        log(f"Could not read minutes ZIP member {member}: {e}")
                        continue

                    ingest_meeting_minutes_pdf_bytes(
                        minutes_pdf_bytes,
                        source_url=zip_url,
                        zip_member=member,
                    )
                    continue

                if should_skip_zip_member(member, source_kind=source_kind):
                    log(f"Skipping non-decision ZIP member: {member}")
                    continue

                if document_exists(synthetic_url):
                    log(f"Skipping existing ZIP document: {synthetic_url}")
                    continue

                try:
                    pdf_bytes = zf.read(member)
                except Exception as e:
                    log(f"Could not read ZIP member {member}: {e}")
                    continue

                process_pdf_bytes(
                    pdf_bytes,
                    url=synthetic_url,
                    source_url=zip_url,
                    zip_member=member,
                    source_kind=source_kind
                )

    except zipfile.BadZipFile:
        log(f"Bad ZIP file: {zip_url}")

    finally:
        try:
            os.remove(tmp_path)
        except OSError:
            pass


def apply_limit(items, env_name):
    raw = os.getenv(env_name, "").strip()

    if not raw:
        return items

    try:
        limit = int(raw)
        log(f"Applying {env_name}={limit}")
        return items[:limit]
    except ValueError:
        log(f"Ignoring invalid {env_name}")
        return items


def sync_vote_history(target_years=None, include_board=True, include_archive_pages=True, include_archive_zips=True):
    log("Starting vote history sync")

    target_years = normalize_years(target_years)

    if include_board:
        board_pages = apply_limit(
            filter_urls_by_year(discover_board_meeting_pages(), target_years),
            "SCRAPER_MAX_BOARD_PAGES",
        )

        for page_url in board_pages:
            log(f"SYNC BOARD MINUTES: {page_url}")
            ingest_meeting_minutes_page(page_url)

    if include_archive_pages or include_archive_zips:
        archive_pages, archive_zips = discover_archive_resources(target_years=target_years)

        if include_archive_pages:
            archive_pages = apply_limit(archive_pages, "SCRAPER_MAX_ARCHIVE_PAGES")
            for page_url in archive_pages:
                log(f"SYNC ARCHIVE MINUTES PAGE: {page_url}")
                ingest_meeting_minutes_page(page_url)

        if include_archive_zips:
            archive_zips = apply_limit(archive_zips, "SCRAPER_MAX_ARCHIVE_ZIPS")
            for zip_url in archive_zips:
                log(f"SYNC ARCHIVE MINUTES ZIP: {zip_url}")
                process_zip_url(zip_url, source_kind="commission")

    log("Vote history sync complete")


def scrape(
    include_board=True,
    include_archive=True,
    include_zips=True,
    include_chair=True,
    target_years=None,
    refresh_chair_office=True
):
    log("Starting scrape")

    target_years = normalize_years(target_years)

    if target_years:
        log(f"Restricting scrape to years: {sorted(target_years)}")

    seen_pdf_pages = set()

    if refresh_chair_office:
        refresh_chair_office_metadata()

    if include_board:
        board_pages = discover_board_meeting_pages()
        board_pages = filter_urls_by_year(board_pages, target_years)
        board_pages = apply_limit(board_pages, "SCRAPER_MAX_BOARD_PAGES")

        for page_url in board_pages:
            log(f"Processing board meeting page: {page_url}")

            try:
                pdf_links = discover_pdf_links_from_meeting(page_url)
            except Exception as e:
                log(f"Failed board page {page_url}: {e}")
                continue

            for pdf_url in pdf_links:
                if pdf_url in seen_pdf_pages:
                    continue

                seen_pdf_pages.add(pdf_url)
                log(f"FOUND BOARD DECISION: {pdf_url}")
                process_pdf_url(pdf_url, source_kind="commission")

            ingest_meeting_minutes_page(page_url)

    if include_archive:
        archive_pages, archive_zips = discover_archive_resources(target_years=target_years)

        archive_pages = apply_limit(archive_pages, "SCRAPER_MAX_ARCHIVE_PAGES")
        archive_zips = apply_limit(archive_zips, "SCRAPER_MAX_ARCHIVE_ZIPS")

        for page_url in archive_pages:
            log(f"Processing archive meeting page: {page_url}")

            try:
                pdf_links = discover_pdf_links_from_meeting(page_url)
            except Exception as e:
                log(f"Failed archive page {page_url}: {e}")
                continue

            for pdf_url in pdf_links:
                if pdf_url in seen_pdf_pages:
                    continue

                seen_pdf_pages.add(pdf_url)
                log(f"FOUND ARCHIVE DECISION: {pdf_url}")
                process_pdf_url(pdf_url, source_kind="commission")

            ingest_meeting_minutes_page(page_url)

        if include_zips:
            for zip_url in archive_zips:
                log(f"FOUND ARCHIVE ZIP: {zip_url}")
                process_zip_url(zip_url, source_kind="commission")

    if include_chair:
        chair_pdfs, chair_zips = discover_chair_resources()

        chair_pdfs = filter_urls_by_year(chair_pdfs, target_years)
        chair_zips = filter_urls_by_year(chair_zips, target_years)

        chair_pdfs = apply_limit(chair_pdfs, "SCRAPER_MAX_CHAIR_PDFS")
        chair_zips = apply_limit(chair_zips, "SCRAPER_MAX_CHAIR_ZIPS")

        for pdf_url in chair_pdfs:
            log(f"FOUND CHAIR DECISION: {pdf_url}")
            process_pdf_url(pdf_url, source_kind="chair")

        if include_zips:
            for zip_url in chair_zips:
                log(f"FOUND CHAIR ZIP: {zip_url}")
                process_zip_url(zip_url, source_kind="chair")

    delay = os.getenv("SCRAPER_DELAY_SECONDS", "").strip()

    if delay:
        try:
            time.sleep(float(delay))
        except ValueError:
            pass

    log("Scraping complete")
