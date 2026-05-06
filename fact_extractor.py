import re
from datetime import datetime


def log(msg):
    print(f"[FACT] {msg}")


DATE_PATTERN = (
    r'\b(?:January|February|March|April|May|June|July|August|September|October|November|December)'
    r'\s+\d{1,2},\s+\d{4}\b'
    r'|\b\d{1,2}/\d{1,2}/\d{2,4}\b'
)


def parse_date_safe(date_text):
    if not date_text:
        return None

    date_text = date_text.strip()

    formats = [
        "%B %d, %Y",
        "%b %d, %Y",
        "%m/%d/%Y",
        "%m/%d/%y"
    ]

    for fmt in formats:
        try:
            return datetime.strptime(date_text.title(), fmt)
        except ValueError:
            continue

    return None


def normalize_date_display(date_text, parsed):
    if not parsed:
        return date_text.strip()

    if re.search(r"[A-Za-z]", date_text or ""):
        return parsed.strftime("%B %d, %Y").replace(" 0", " ")

    return parsed.strftime("%m/%d/%Y")


def parse_dates(text):
    log("Parsing full dates")

    matches = re.findall(DATE_PATTERN, text, flags=re.IGNORECASE)

    cleaned = {}
    for m in matches:
        parsed = parse_date_safe(m)
        if parsed:
            cleaned[parsed.date().isoformat()] = normalize_date_display(m, parsed)

    deduped = [
        cleaned[key]
        for key in sorted(cleaned)
    ]

    log(f"Dates found: {deduped}")
    return deduped


def context_window(text, start, end, chars=150):
    left = max(0, start - chars)
    right = min(len(text), end + chars)
    return text[left:right].strip()


def is_noise_context(context):
    c = context.lower()

    noise_markers = [
        "n.j. agen lexis",
        "initial decision",
        "adopted",
        "rutgers.edu",
        "exhibit",
        "r-",
        "p-",
        "appendix",
        "witnesses",
        "oal dkt",
        "oal docket",
        "citing",
        "n.j.a.r.",
        "issue date",
        "manual",
        "quality assurance",
        "laboratory division",
        "curriculum vitae",
        "supporting documentation",
        "case record",
        "appendix witnesses",
        "msb, decided",
        "csc, decided",
        "app. div.",
        "see, e.g.",
        "see e.g.",
        "supra"
    ]

    return any(marker in c for marker in noise_markers)


def infer_event_label(context):
    c = context.lower()

    if "working test period" in c and ("begin" in c or "commenc" in c or "start" in c):
        return "wtp_start"

    if "working test period" in c and ("end" in c or "expire" in c or "expiration" in c):
        return "wtp_end"

    if "extension request" in c or "requested an extension" in c or "request for an extension" in c:
        return "extension_requested"

    if "extension" in c and ("approved" in c or "granted" in c):
        return "extension_approved"

    if "extension" in c and ("denied" in c or "rejected" in c):
        return "extension_denied"

    if "final notice of disciplinary action" in c:
        return "final_notice"

    if "preliminary notice of disciplinary action" in c:
        return "preliminary_notice"

    if "record closed" in c:
        return "record_closed"

    if "issued" in c and "civil service commission" in c:
        return "commission_issued"

    if "meeting of" in c and "civil service commission" in c:
        return "commission_meeting"

    if "submitted" in c:
        return "submitted"

    if "filed" in c:
        return "filed"

    if "received" in c:
        return "received"

    if "approved" in c:
        return "approved"

    if "denied" in c:
        return "denied"

    if "deadline" in c or "due date" in c or "disposition due date" in c:
        return "deadline"

    if "certified" in c or "certification" in c:
        return "certification"

    if "appointed" in c or "appointment" in c or "permanent appointment" in c:
        return "appointment"

    if "removed" in c or "removal" in c or "terminated" in c or "termination" in c:
        return "removal_or_termination"

    if "hearing" in c:
        return "hearing"

    if "decision" in c or "decided" in c:
        return "decision"

    return "mentioned"


def extract_event_dates(text):
    log("Extracting event-based dates")

    events = []

    for match in re.finditer(DATE_PATTERN, text, flags=re.IGNORECASE):
        date_text = match.group(0)
        parsed = parse_date_safe(date_text)

        if not parsed:
            continue

        context = context_window(text, match.start(), match.end())

        if is_noise_context(context):
            continue

        event = infer_event_label(context)

        if event == "mentioned":
            continue

        events.append({
            "event": event,
            "date": normalize_date_display(date_text, parsed),
            "date_iso": parsed.date().isoformat(),
            "context": context[:400]
        })

    seen = set()
    cleaned = []

    for e in events:
        key = (e["event"], e["date_iso"], e["context"][:80])
        if key not in seen:
            seen.add(key)
            cleaned.append(e)

    cleaned = sorted(cleaned, key=lambda e: e["date_iso"])

    log(f"Event dates extracted: {len(cleaned)}")
    return cleaned


def compute_timeline_features(event_dates):
    labels = [e["event"] for e in event_dates]
             
    features = {
        "event_count": len(event_dates),
        "has_submission": any(x in labels for x in ["submitted", "filed", "received"]),
        "has_deadline": "deadline" in labels,
        "has_approval": any(x in labels for x in ["approved", "extension_approved"]),
        "has_denial": any(x in labels for x in ["denied", "extension_denied"]),
        "has_extension_request": "extension_requested" in labels,
        "has_wtp_start": "wtp_start" in labels,
        "has_wtp_end": "wtp_end" in labels,
        "has_preliminary_notice": "preliminary_notice" in labels,
        "has_final_notice": "final_notice" in labels,
        "has_record_closed": "record_closed" in labels,
        "has_commission_meeting": "commission_meeting" in labels,
        "has_certification": "certification" in labels,
        "has_appointment": "appointment" in labels,
        "has_time_extension_request": "time_extension_requested" in labels,
        "days_submission_after_deadline": None
    }

    deadline_dates = [
        parse_date_safe(e["date"])
        for e in event_dates
        if e["event"] == "deadline"
    ]

    submission_dates = [
        parse_date_safe(e["date"])
        for e in event_dates
        if e["event"] in ["submitted", "filed", "received", "extension_requested"]
    ]

    deadline_dates = [d for d in deadline_dates if d]
    submission_dates = [d for d in submission_dates if d]

    if deadline_dates and submission_dates:
        best_delta = None

        for s in submission_dates:
            for d in deadline_dates:
                delta = (s - d).days
                if best_delta is None or abs(delta) < abs(best_delta):
                    best_delta = delta

        features["days_submission_after_deadline"] = best_delta

    return features

def detect_extension_outcome(text):
    t = text.lower()

    granted_markers = [
        "extension was granted",
        "extension is granted",
        "extension request is granted",
        "request for an extension is granted",
        "granted the extension"
    ]

    denied_markers = [
        "extension was denied",
        "extension is denied",
        "extension request is denied",
        "request for an extension is denied",
        "denied the extension"
    ]

    if any(m in t for m in granted_markers):
        return "granted"

    if any(m in t for m in denied_markers):
        return "denied"

    return "unknown"


def is_wtp_case(text, appeal_type=None):
    t = (text or "").lower()
    head = t[:4500]

    if appeal_type == "working_test_period":
        return True

    if "working test period appeal" in head:
        return True

    return False


def extract_timeline_facts(text, appeal_type=None):
    log("Extracting timeline facts")

    t = (text or "").lower()

    dates = parse_dates(text)
    event_dates = extract_event_dates(text)
    timeline_features = compute_timeline_features(event_dates)

    wtp_case = is_wtp_case(text, appeal_type=appeal_type)

    if wtp_case:
        extension = (
            "extension request" in t
            or "requested an extension" in t
            or "extension of the working test period" in t
            or "extend the working test period" in t
        )

        extension_requested = (
            "extension request" in t
            or "requested an extension" in t
            or "request for an extension" in t
        )

        extension_outcome = detect_extension_outcome(text)
    else:
        # Avoid polluting list-removal, psych disqualification, back pay,
        # certification, and OAL timing cases with WTP extension logic.
        extension = False
        extension_requested = False
        extension_outcome = "unknown"

    facts = {
        "appeal_type": appeal_type,
        "wtp": wtp_case,
        "extension": extension,
        "extension_requested": extension_requested,
        "timeliness_issue": (
            "untimely" in t
            or "not timely" in t
            or "filed late" in t
            or "submitted after the deadline" in t
            or "submitted after deadline" in t
            or "failed to timely" in t
            or "time barred" in t
        ),
        "extension_outcome": extension_outcome,
        "dates": dates,
        "event_dates": event_dates,
        "timeline_features": timeline_features,
        "keywords": []
    }

    keyword_map = {
        "deadline": ["deadline", "due date", "disposition due date"],
        "submitted": ["submitted"],
        "approved": ["approved", "approval"],
        "denied": ["denied", "denial"],
        "bad_faith": ["bad faith", "pretext", "retaliation"],
        "procedural": ["procedural", "due process", "failed to follow"],
        "major_discipline": [
            "major discipline",
            "final notice of disciplinary action",
            "preliminary notice of disciplinary action"
        ],
        "classification": [
            "classification",
            "reallocation",
            "job title",
            "title series",
            "noncompetitive division"
        ],
        "eligible_list": ["eligible list", "list removal", "certification"],
        "exam": ["examination appeal", "examination appeals", "promotional examination"],
        "discrimination": ["discrimination appeal", "discrimination"],
        "layoff": ["layoff", "good faith layoff", "layoff rights"]
    }
    if appeal_type == "back_pay":
        keyword_map["back_pay"] = ["request for back pay", "back pay"]

    if wtp_case:
        keyword_map["wtp"] = ["working test period"]
        keyword_map["extension_request"] = [
            "extension request",
            "requested an extension",
            "extension of the working test period"
        ]

    for label, markers in keyword_map.items():
        if any(marker in t for marker in markers):
            facts["keywords"].append(label)

    facts["keywords"] = sorted(set(facts["keywords"]))

    log(f"Facts extracted: {facts}")
    return facts


def extract_wtp_facts(text, appeal_type=None):
    """
    Backward-compatible wrapper.

    Older code imports extract_wtp_facts(). Newer code should call
    extract_timeline_facts(text, appeal_type=appeal_type).
    """
    return extract_timeline_facts(text, appeal_type=appeal_type)
