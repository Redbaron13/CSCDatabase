import ast
import json
import re
import sqlite3

from db import DB_PATH


STOPWORDS = {
    "the",
    "and",
    "for",
    "with",
    "from",
    "that",
    "this",
    "matter",
    "appeal",
    "appeals",
    "request",
    "requests",
    "department",
    "state",
    "civil",
    "service",
    "commission",
    "final",
    "administrative",
    "action",
}


def log(msg):
    print(f"[SIMILARITY] {msg}")


def split_csv(value):
    if not value:
        return []
    return [x.strip() for x in value.split(",") if x and x.strip()]


def parse_facts(raw):
    if not raw:
        return {}

    try:
        return json.loads(raw)
    except Exception:
        pass

    try:
        return ast.literal_eval(raw)
    except Exception:
        return {}


def tokenize_title(title):
    tokens = re.findall(r"[a-z0-9]+", (title or "").lower())
    return [
        token
        for token in tokens
        if len(token) > 2
        and token not in STOPWORDS
        and not token.isdigit()
        and not re.fullmatch(r"[ab]?\d{1,4}[a-z]?", token)
    ]


def tokenize_headnote(headnote):
    tokens = re.findall(r"[a-z0-9]+", (headnote or "").lower())
    return [
        token
        for token in tokens
        if len(token) > 2
        and token not in STOPWORDS
        and not token.isdigit()
    ]


def load_cases():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    c = conn.cursor()

    rows = c.execute(
        """
        SELECT
            id,
            case_title,
            outcome,
            issues,
            arguments,
            facts,
            vote,
            decision_type,
            appeal_type,
            agency_name,
            agency_level,
            meeting_date,
            year,
            url,
            data_confidence,
            topic_tags,
            headnote
        FROM documents
        """
    ).fetchall()

    conn.close()

    cases = []

    for row in rows:
        title = row["case_title"] or ""
        cases.append({
            "id": row["id"],
            "title": title,
            "title_tokens": tokenize_title(title),
            "headnote": row["headnote"],
            "headnote_tokens": tokenize_headnote(row["headnote"]),
            "outcome": row["outcome"],
            "issues": split_csv(row["issues"]),
            "arguments": split_csv(row["arguments"]),
            "topic_tags": split_csv(row["topic_tags"]),
            "facts": parse_facts(row["facts"]),
            "vote": row["vote"],
            "decision_type": row["decision_type"],
            "appeal_type": row["appeal_type"],
            "agency_name": row["agency_name"],
            "agency_level": row["agency_level"],
            "meeting_date": row["meeting_date"],
            "year": row["year"],
            "url": row["url"],
            "data_confidence": row["data_confidence"] if row["data_confidence"] is not None else 0.0,
        })

    log(f"Loaded {len(cases)} cases")
    return cases


def jaccard(a, b):
    a = set(a or [])
    b = set(b or [])

    if not a or not b:
        return 0.0

    return len(a & b) / len(a | b)


def score_outcome(o1, o2):
    if not o1 or not o2:
        return 0.0
    return 1.0 if o1 == o2 else 0.0


def score_title(target, candidate):
    return jaccard(target.get("title_tokens"), candidate.get("title_tokens"))


def score_headnote(target, candidate):
    return jaccard(target.get("headnote_tokens"), candidate.get("headnote_tokens"))


def score_topics(target, candidate):
    return jaccard(target.get("topic_tags"), candidate.get("topic_tags"))


def score_agency_name(left, right):
    if not left or not right:
        return 0.0

    left_norm = left.lower().strip()
    right_norm = right.lower().strip()

    if left_norm == right_norm:
        return 1.0

    if left_norm in right_norm or right_norm in left_norm:
        return 0.75

    left_base = left_norm.split(" - ", 1)[0]
    right_base = right_norm.split(" - ", 1)[0]

    if left_base == right_base:
        return 0.6

    return 0.0


def score_metadata(target, candidate):
    parts = []

    if target.get("appeal_type") and candidate.get("appeal_type"):
        parts.append((0.4, 1.0 if target["appeal_type"] == candidate["appeal_type"] else 0.0))

    if target.get("decision_type") and candidate.get("decision_type"):
        parts.append((0.2, 1.0 if target["decision_type"] == candidate["decision_type"] else 0.0))

    if target.get("agency_level") and candidate.get("agency_level"):
        parts.append((0.15, 1.0 if target["agency_level"] == candidate["agency_level"] else 0.0))

    if target.get("vote") and candidate.get("vote"):
        parts.append((0.05, 1.0 if target["vote"] == candidate["vote"] else 0.0))

    if target.get("agency_name") and candidate.get("agency_name"):
        parts.append((0.2, score_agency_name(target["agency_name"], candidate["agency_name"])))

    if not parts:
        return 0.0

    weighted_total = sum(weight * score for weight, score in parts)
    total_weight = sum(weight for weight, _ in parts)
    return weighted_total / total_weight


def score_timeline(f1, f2):
    tf1 = f1.get("timeline_features", {}) or {}
    tf2 = f2.get("timeline_features", {}) or {}

    keys = [
        "has_submission",
        "has_deadline",
        "has_approval",
        "has_denial",
        "has_extension_request",
        "has_wtp_start",
        "has_wtp_end",
        "has_preliminary_notice",
        "has_final_notice",
        "has_record_closed",
        "has_certification",
        "has_appointment",
    ]

    matches = 0.0
    considered = 0

    for key in keys:
        v1 = bool(tf1.get(key))
        v2 = bool(tf2.get(key))

        if v1 or v2:
            considered += 1
            if v1 == v2:
                matches += 1.0

    d1 = tf1.get("days_submission_after_deadline")
    d2 = tf2.get("days_submission_after_deadline")

    if isinstance(d1, (int, float)) and isinstance(d2, (int, float)):
        diff = abs(d1 - d2)
        considered += 1
        matches += max(0.0, 1.0 - min(diff, 60) / 60.0)

    if considered == 0:
        return 0.0

    return matches / considered


def legal_similarity(target, candidate):
    timeline_score = score_timeline(target["facts"], candidate["facts"])
    argument_score = jaccard(target["arguments"], candidate["arguments"])
    issue_score = jaccard(target["issues"], candidate["issues"])
    title_score = score_title(target, candidate)
    headnote_score = score_headnote(target, candidate)
    topic_score = score_topics(target, candidate)
    metadata_score = score_metadata(target, candidate)
    outcome_score = score_outcome(target["outcome"], candidate["outcome"])

    raw_total = (
        timeline_score * 0.2
        + argument_score * 0.15
        + issue_score * 0.15
        + title_score * 0.1
        + headnote_score * 0.08
        + topic_score * 0.12
        + metadata_score * 0.14
        + outcome_score * 0.06
    )

    average_confidence = (
        float(target.get("data_confidence") or 0.0)
        + float(candidate.get("data_confidence") or 0.0)
    ) / 2.0
    confidence_factor = 0.75 + (min(max(average_confidence, 0.0), 1.0) * 0.25)
    total = raw_total * confidence_factor

    return {
        "score": round(total, 4),
        "breakdown": {
            "timeline": round(timeline_score, 4),
            "arguments": round(argument_score, 4),
            "issues": round(issue_score, 4),
            "title": round(title_score, 4),
            "headnote": round(headnote_score, 4),
            "topics": round(topic_score, 4),
            "metadata": round(metadata_score, 4),
            "outcome": round(outcome_score, 4),
            "confidence_factor": round(confidence_factor, 4),
        }
    }


def find_similar_cases(target_case_id, top_n=20, min_confidence=0.5):
    cases = load_cases()

    target = next((c for c in cases if c["id"] == int(target_case_id)), None)

    if not target:
        return []

    results = []

    for case in cases:
        if case["id"] == target["id"]:
            continue

        if float(case.get("data_confidence") or 0.0) < float(min_confidence):
            continue

        sim = legal_similarity(target, case)

        results.append({
            "case": case,
            "score": sim["score"],
            "breakdown": sim["breakdown"]
        })

    return sorted(
        results,
        key=lambda item: (
            item["score"],
            item["case"].get("data_confidence", 0.0),
            item["case"].get("meeting_date") or "",
        ),
        reverse=True,
    )[:top_n]
