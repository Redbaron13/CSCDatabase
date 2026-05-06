import re
from urllib.parse import unquote

from bs4 import BeautifulSoup

from parser import (
    format_minutes_item_code,
    normalize_meeting_item_key,
    normalize_person_name,
    normalize_person_name_key
)


FRONT_ITEM_HEADINGS = {
    "CIVIL SERVICE COMMISSION MINUTES": ("front_matter", "MINUTES", "Civil Service Commission Minutes"),
    "WITHDRAWAL OF APPEALS": ("front_matter", "WITHDRAWAL", "Withdrawal of Appeals"),
    "DISMISSAL FOR FAILURE TO APPEAR": ("front_matter", "FAILURE_TO_APPEAR", "Dismissal for Failure to Appear"),
}

VOTE_VALUES = {"YES", "NO", "ABSTAIN", "RECUSE"}


def log(msg):
    print(f"[MINUTES] {msg}")


def clean_line(line):
    if not line:
        return ""

    cleaned = line.replace("\xa0", " ")
    cleaned = cleaned.replace("’", "'")
    cleaned = cleaned.replace("‘", "'")
    cleaned = cleaned.replace("“", '"')
    cleaned = cleaned.replace("”", '"')
    cleaned = cleaned.replace("–", "-")
    cleaned = cleaned.replace("—", "-")
    cleaned = cleaned.replace("‑", "-")
    cleaned = re.sub(r'\s+', ' ', cleaned).strip()

    return cleaned


def is_item_code(line):
    return bool(re.match(r'^[AB]-\d+\b', line))


def is_section_heading(line):
    upper = (line or "").upper()
    return upper.startswith("SECTION A") or upper.startswith("SECTION B")


def split_member_names(text):
    cleaned = clean_line(text)
    cleaned = re.sub(r'^\s*members?\s+', '', cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r'\bwere present\b.*$', '', cleaned, flags=re.IGNORECASE)
    cleaned = cleaned.replace(", and ", ", ")
    cleaned = re.sub(r'\band\b', ',', cleaned, flags=re.IGNORECASE)

    names = []

    for part in cleaned.split(","):
        name = normalize_person_name(part)
        if name:
            names.append(name)

    return names


def parse_attendance_line(line, status="present"):
    body = line.split(":", 1)[1] if ":" in line else line
    parts = [clean_line(part) for part in body.split(";") if clean_line(part)]

    attendance = []

    if not parts:
        return attendance

    chair_name = normalize_person_name(parts[0].split(",", 1)[0])

    if chair_name:
        attendance.append({
            "commissioner_name": chair_name,
            "role": "chairperson",
            "status": status,
        })

    if parts:
        member_match = re.search(r'\bMembers?\s+(.+)$', parts[0], re.IGNORECASE)
        if member_match:
            for name in split_member_names(member_match.group(1)):
                attendance.append({
                    "commissioner_name": name,
                    "role": "member",
                    "status": status,
                })

    for part in parts[1:]:
        if not re.match(r'^members?\b', part, re.IGNORECASE):
            continue

        for name in split_member_names(part):
            attendance.append({
                "commissioner_name": name,
                "role": "member",
                "status": status,
            })

    return attendance


def _postprocess_minutes_lines(lines):
    raw_lines = [
        clean_line(line)
        for line in lines
    ]
    lines = [line for line in raw_lines if line]

    start_idx = 0

    for i, line in enumerate(lines):
        if line.upper().startswith("MINUTES OF"):
            start_idx = i
            break

    lines = lines[start_idx:]

    merged = []
    i = 0

    while i < len(lines):
        line = lines[i]

        if line in {"A", "B"} and i + 1 < len(lines) and re.match(r'^-\d+$', lines[i + 1]):
            merged.append(f"{line}{lines[i + 1]}")
            i += 2
            continue

        if re.match(r'^[AB]-$', line) and i + 1 < len(lines) and lines[i + 1].isdigit():
            merged.append(f"{line}{lines[i + 1]}")
            i += 2
            continue

        merged.append(line)
        i += 1

    for i, line in enumerate(merged):
        if line.upper() == "PUBLIC PORTION":
            return merged[:i]

    return merged


def extract_minutes_lines(html_text):
    soup = BeautifulSoup(html_text, "html.parser")
    return _postprocess_minutes_lines(soup.get_text("\n").splitlines())


def extract_minutes_lines_from_text(text):
    return _postprocess_minutes_lines((text or "").splitlines())


def extract_meeting_date(source_url, lines):
    m = re.search(r'/(\d{4})(\d{2})(\d{2})m\.shtml', source_url or "", re.IGNORECASE)

    if m:
        return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"

    for line in lines[:12]:
        m = re.search(
            r'([A-Za-z]+)\s+(\d{1,2}),\s+(20\d{2})',
            line
        )

        if not m:
            continue

        month_name, day, year = m.groups()
        month_lookup = {
            "january": "01",
            "february": "02",
            "march": "03",
            "april": "04",
            "may": "05",
            "june": "06",
            "july": "07",
            "august": "08",
            "september": "09",
            "october": "10",
            "november": "11",
            "december": "12",
        }
        month = month_lookup.get(month_name.lower())

        if month:
            return f"{year}-{month}-{int(day):02d}"

    return ""


def collect_attendance_block(lines, start_idx):
    block = [lines[start_idx]]
    i = start_idx + 1

    stop_markers = (
        "PRESENT:",
        "ABSENT:",
        "ALL ACTIONS WERE BY UNANIMOUS VOTE UNLESS OTHERWISE SPECIFIED.",
        "IN ACCORDANCE WITH",
        "NOTICE OF THIS MEETING",
        "CIVIL SERVICE COMMISSION MINUTES",
        "WITHDRAWAL OF APPEALS",
        "DISMISSAL FOR FAILURE TO APPEAR",
        "SECTION A",
        "SECTION B",
    )

    while i < len(lines):
        candidate = lines[i]
        upper = candidate.upper()

        if any(upper.startswith(marker) for marker in stop_markers):
            break

        if is_item_code(candidate):
            break

        block.append(candidate)
        i += 1

    return " ".join(block), i


def collect_vote_block(lines, start_idx, attendance):
    expected_names = [
        row["commissioner_name"]
        for row in attendance
        if row.get("status") == "present"
    ]
    name_lookup = {
        normalize_person_name_key(name): name
        for name in expected_names
    }

    votes = []
    i = start_idx

    while i < len(lines) and len(votes) < len(expected_names):
        line = lines[i]
        vote_value = ""
        display_name = ""

        inline = re.match(r'^(.*?)\s+\((Yes|No|Abstain|Recuse)\)$', line, re.IGNORECASE)

        if inline:
            display_name = normalize_person_name(inline.group(1))
            vote_value = inline.group(2).lower()
            i += 1
        elif i + 1 < len(lines):
            next_line = lines[i + 1]
            wrapped = re.match(r'^\((Yes|No|Abstain|Recuse)\)$', next_line, re.IGNORECASE)

            if not wrapped:
                break

            display_name = normalize_person_name(line)
            vote_value = wrapped.group(1).lower()
            i += 2
        else:
            break

        key = normalize_person_name_key(display_name)
        canonical_name = name_lookup.get(key, display_name)

        votes.append({
            "commissioner_name": canonical_name,
            "vote_value": vote_value,
            "inferred": False,
        })

    return votes, i


def finalize_item(item, default_unanimous, attendance):
    if not item:
        return None

    description = " ".join(item.pop("description_lines", [])).strip()
    item["description"] = description

    if not item.get("item_title"):
        item["item_title"] = item.get("item_code", "")

    votes = item.get("commissioner_votes") or []

    if not votes and default_unanimous:
        votes = [
            {
                "commissioner_name": row["commissioner_name"],
                "vote_value": "yes",
                "inferred": True,
            }
            for row in attendance
            if row.get("status") == "present"
        ]
        item["commissioner_votes"] = votes

    breakdown = {}

    for vote in votes:
        breakdown[vote["commissioner_name"]] = vote["vote_value"]

    item["vote_breakdown"] = breakdown
    item["yes_votes"] = sum(1 for vote in votes if vote["vote_value"] == "yes")
    item["no_votes"] = sum(1 for vote in votes if vote["vote_value"] == "no")
    item["abstain_votes"] = sum(1 for vote in votes if vote["vote_value"] == "abstain")
    item["recuse_votes"] = sum(1 for vote in votes if vote["vote_value"] == "recuse")

    if votes and item["no_votes"] == 0 and item["abstain_votes"] == 0 and item["recuse_votes"] == 0:
        item["vote_summary"] = "unanimous"
    elif votes:
        item["vote_summary"] = "split"
    else:
        item["vote_summary"] = "unknown"

    return item


def parse_minutes_html(html_text, source_url):
    lines = extract_minutes_lines(html_text)
    return parse_minutes_lines(lines, source_url)


def parse_minutes_text(text, source_url):
    lines = extract_minutes_lines_from_text(text)
    return parse_minutes_lines(lines, source_url)


def parse_minutes_lines(lines, source_url):
    meeting_date = extract_meeting_date(source_url, lines)

    attendance = []
    default_unanimous = False
    current_section = "front_matter"
    current_item = None
    items = []

    i = 0

    while i < len(lines):
        line = lines[i]
        upper = line.upper()

        if upper.startswith("PRESENT:"):
            attendance_line, next_idx = collect_attendance_block(lines, i)
            attendance.extend(parse_attendance_line(attendance_line, status="present"))
            i = next_idx
            continue

        if upper.startswith("ABSENT:"):
            attendance_line, next_idx = collect_attendance_block(lines, i)
            attendance.extend(parse_attendance_line(attendance_line, status="absent"))
            i = next_idx
            continue

        if upper == "ALL ACTIONS WERE BY UNANIMOUS VOTE UNLESS OTHERWISE SPECIFIED.":
            default_unanimous = True
            i += 1
            continue

        if upper in FRONT_ITEM_HEADINGS:
            finalized = finalize_item(current_item, default_unanimous, attendance)
            if finalized:
                items.append(finalized)

            section, item_code, title = FRONT_ITEM_HEADINGS[upper]
            current_item = {
                "meeting_date": meeting_date,
                "item_code": item_code,
                "item_key": normalize_meeting_item_key(item_code),
                "section": section,
                "item_title": title,
                "description_lines": [],
                "action_text": "",
                "commissioner_votes": [],
            }
            i += 1
            continue

        if is_section_heading(line):
            finalized = finalize_item(current_item, default_unanimous, attendance)
            if finalized:
                items.append(finalized)
                current_item = None

            if upper.startswith("SECTION A"):
                current_section = "hearing_matters"
            elif upper.startswith("SECTION B"):
                current_section = "miscellaneous_matters"

            i += 1
            continue

        if is_item_code(line):
            finalized = finalize_item(current_item, default_unanimous, attendance)
            if finalized:
                items.append(finalized)

            item_code = format_minutes_item_code(line)
            current_item = {
                "meeting_date": meeting_date,
                "item_code": item_code,
                "item_key": normalize_meeting_item_key(item_code),
                "section": current_section,
                "item_title": "",
                "description_lines": [],
                "action_text": "",
                "commissioner_votes": [],
            }
            i += 1
            continue

        if line == "ACTION:" and current_item:
            action_lines = []
            j = i + 1

            while j < len(lines):
                candidate = lines[j]

                if candidate == "VOTE:" or is_item_code(candidate) or is_section_heading(candidate):
                    break

                if candidate.upper() in FRONT_ITEM_HEADINGS:
                    break

                action_lines.append(candidate)
                j += 1

            current_item["action_text"] = " ".join(action_lines).strip()
            i = j
            continue

        if line == "VOTE:" and current_item:
            votes, next_idx = collect_vote_block(lines, i + 1, attendance)
            current_item["commissioner_votes"] = votes
            i = next_idx
            continue

        if current_item:
            if not current_item.get("item_title"):
                if not upper.startswith("CSC DOCKET") and not upper.startswith("- CSC DOCKET"):
                    current_item["item_title"] = line.strip("- ").strip()
                else:
                    current_item["description_lines"].append(line)
            else:
                current_item["description_lines"].append(line)

        i += 1

    finalized = finalize_item(current_item, default_unanimous, attendance)

    if finalized:
        items.append(finalized)

    log(
        f"Parsed minutes {meeting_date or source_url}: "
        f"{len(attendance)} attendance rows, {len(items)} items"
    )

    return {
        "meeting_date": meeting_date,
        "meeting_url": source_url,
        "unanimous_default": default_unanimous,
        "attendance": attendance,
        "items": items,
    }


def parse_chair_page_html(html_text, source_url):
    soup = BeautifulSoup(html_text, "html.parser")
    lines = [
        clean_line(line)
        for line in soup.get_text("\n").splitlines()
        if clean_line(line)
    ]

    chair_name = ""
    chair_title = ""
    commissioners = []

    for i, line in enumerate(lines):
        if line == "Office of the Chair":
            for candidate in lines[i + 1:]:
                if candidate in {"Close", "CSC Commission Members"}:
                    break

                if not chair_name:
                    chair_name = normalize_person_name(candidate)
                    continue

                if "Chair" in candidate:
                    chair_title = candidate
                    break

        if line == "CSC Commission Members":
            for candidate in lines[i + 1:]:
                if candidate == "Civil Service Commission":
                    break

                commissioner = normalize_person_name(candidate.lstrip("* ").strip())

                if commissioner:
                    commissioners.append(commissioner)

            break

    return {
        "chair_name": chair_name,
        "chair_title": chair_title,
        "commissioners": commissioners,
        "source_url": source_url,
    }


def extract_chair_decision_date(url):
    decoded = clean_line(unquote(url or ""))
    m = re.search(r'(\d{1,2})-(\d{1,2})-(20\d{2})', decoded)

    if not m:
        return ""

    month, day, year = m.groups()
    return f"{int(year):04d}-{int(month):02d}-{int(day):02d}"
