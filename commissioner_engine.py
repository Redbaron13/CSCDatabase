import os
import re
import sqlite3
from collections import defaultdict
from datetime import date

from db import DB_PATH, VOTE_DB_PATH


def log(msg):
    print(f"[COMMISSIONER] {msg}")


CANONICAL_NAME_ALIASES = {
    "Daniel O'Mullan": "Daniel W. O'Mullan",
    "Daniel W. O'Mullan (via telephone)": "Daniel W. O'Mullan",
    "Delores Gorczyca": "Dolores Gorczyca",
}

FAVORABLE_OUTCOMES = {"granted", "reversed"}
UNFAVORABLE_OUTCOMES = {"denied", "affirmed"}
MIXED_OUTCOMES = {"modified"}
PROCEDURAL_OUTCOMES = {"dismissed", "remanded", "oal_referral"}


def _normalize_spaces(value):
    return re.sub(r"\s+", " ", value or "").strip()


def _clean_commissioner_name(raw_name):
    cleaned = _normalize_spaces(raw_name)
    cleaned = re.sub(r"\s*\(via telephone\)\s*$", "", cleaned, flags=re.IGNORECASE)
    return CANONICAL_NAME_ALIASES.get(cleaned, cleaned)


def _load_known_commissioner_names():
    names = set(CANONICAL_NAME_ALIASES.values())

    if not os.path.exists(VOTE_DB_PATH):
        return sorted(names)

    conn = sqlite3.connect(VOTE_DB_PATH)
    conn.row_factory = sqlite3.Row

    try:
        attendance_rows = conn.execute(
            """
            SELECT commissioner_name
            FROM meeting_attendance
            WHERE commissioner_name IS NOT NULL AND trim(commissioner_name) != ''
            """
        ).fetchall()
        chair_rows = conn.execute(
            """
            SELECT chair_name
            FROM meetings
            WHERE chair_name IS NOT NULL AND trim(chair_name) != ''
            """
        ).fetchall()
    finally:
        conn.close()

    for row in attendance_rows:
        names.add(_clean_commissioner_name(row["commissioner_name"]))

    for row in chair_rows:
        names.add(_clean_commissioner_name(row["chair_name"]))

    return sorted(name for name in names if name)


KNOWN_COMMISSIONER_NAMES = _load_known_commissioner_names()


def expand_commissioner_names(raw_name, known_names=None):
    cleaned = _clean_commissioner_name(raw_name)

    if not cleaned:
        return []

    names_to_match = known_names or KNOWN_COMMISSIONER_NAMES

    matches = sorted(
        [
            canonical
            for canonical in names_to_match
            if canonical
            and canonical != cleaned
            and canonical.lower() in cleaned.lower()
        ],
        key=lambda canonical: cleaned.lower().index(canonical.lower()),
    )

    ordered = []
    seen = set()

    for match in matches:
        if match not in seen:
            ordered.append(match)
            seen.add(match)

    if ordered:
        return ordered

    if cleaned in names_to_match:
        return [cleaned]

    return [cleaned]


def normalize_appellant_result(appellant_result, outcome=""):
    normalized = (appellant_result or "").strip().lower()

    if normalized in {"favorable", "unfavorable", "mixed", "procedural", "unknown"}:
        return normalized

    outcome = (outcome or "").strip().lower()

    if outcome in FAVORABLE_OUTCOMES:
        return "favorable"
    if outcome in UNFAVORABLE_OUTCOMES:
        return "unfavorable"
    if outcome in MIXED_OUTCOMES:
        return "mixed"
    if outcome in PROCEDURAL_OUTCOMES:
        return "procedural"

    return "unknown"


def classify_vote_alignment(vote_value, appellant_result):
    vote_value = (vote_value or "").strip().lower()
    appellant_result = normalize_appellant_result(appellant_result)

    stats = {
        "supports_final_result": 0,
        "dissenting_vote": 0,
        "appellant_favorable_vote": 0,
        "appellant_unfavorable_vote": 0,
        "mixed_result_vote": 0,
        "procedural_result_vote": 0,
        "unclear_result_vote": 0,
        "abstention": 0,
        "recusal": 0,
        "raw_yes_vote": 0,
        "raw_no_vote": 0,
    }

    if vote_value == "abstain":
        stats["abstention"] = 1
        return stats

    if vote_value == "recuse":
        stats["recusal"] = 1
        return stats

    if vote_value == "yes":
        stats["supports_final_result"] = 1
        stats["raw_yes_vote"] = 1

        if appellant_result == "favorable":
            stats["appellant_favorable_vote"] = 1
        elif appellant_result == "unfavorable":
            stats["appellant_unfavorable_vote"] = 1
        elif appellant_result == "mixed":
            stats["mixed_result_vote"] = 1
        elif appellant_result == "procedural":
            stats["procedural_result_vote"] = 1
        else:
            stats["unclear_result_vote"] = 1

        return stats

    if vote_value == "no":
        stats["dissenting_vote"] = 1
        stats["raw_no_vote"] = 1

        if appellant_result == "favorable":
            stats["appellant_unfavorable_vote"] = 1
        elif appellant_result == "unfavorable":
            stats["appellant_favorable_vote"] = 1
        elif appellant_result == "mixed":
            stats["mixed_result_vote"] = 1
        elif appellant_result == "procedural":
            stats["procedural_result_vote"] = 1
        else:
            stats["unclear_result_vote"] = 1

        return stats

    stats["unclear_result_vote"] = 1
    return stats


def extract_commissioners(text):
    if not text:
        return []

    names = set()

    patterns = [
        r"Commissioner\s+([A-Z][A-Za-z'\-]+)",
        r"Chair(?:/CEO)?\s+([A-Z][A-Za-z'\-]+)",
        r"Chairperson\s+([A-Z][A-Za-z'\-]+)",
    ]

    for pattern in patterns:
        for match in re.findall(pattern, text):
            if match.lower() not in {"the", "a", "and"}:
                names.add(match)

    return sorted(names)


def _empty_vote_stats():
    return {
        "cases": 0,
        "supports_final_result_votes": 0,
        "dissenting_votes": 0,
        "appellant_favorable_votes": 0,
        "appellant_unfavorable_votes": 0,
        "mixed_result_votes": 0,
        "procedural_result_votes": 0,
        "unclear_result_votes": 0,
        "split_vote_matters": 0,
        "abstentions": 0,
        "recusals": 0,
        "raw_yes_votes": 0,
        "raw_no_votes": 0,
        "issues": defaultdict(int),
    }


def _append_issue_counts(issue_counter, issues):
    if not issues:
        return

    for issue in issues.split(","):
        issue = issue.strip()
        if issue:
            issue_counter[issue] += 1


def _finalize_vote_stats(stats):
    results = []

    for commissioner, data in stats.items():
        decisive_votes = (
            data["appellant_favorable_votes"]
            + data["appellant_unfavorable_votes"]
            + data["mixed_result_votes"]
        )
        favorable_rate = (
            (data["appellant_favorable_votes"] + (data["mixed_result_votes"] * 0.5)) / decisive_votes
            if decisive_votes
            else 0
        )
        results.append({
            "commissioner": commissioner,
            "cases": data["cases"],
            "appellant_favorable_vote_rate": round(favorable_rate, 3),
            "grant_or_reversal_rate": round(favorable_rate, 3),
            "supports_final_result_votes": data["supports_final_result_votes"],
            "dissenting_votes": data["dissenting_votes"],
            "appellant_favorable_votes": data["appellant_favorable_votes"],
            "appellant_unfavorable_votes": data["appellant_unfavorable_votes"],
            "mixed_result_votes": data["mixed_result_votes"],
            "procedural_result_votes": data["procedural_result_votes"],
            "unclear_result_votes": data["unclear_result_votes"],
            "split_votes": data["split_vote_matters"],
            "split_vote_matters": data["split_vote_matters"],
            "no_votes": data["raw_no_votes"],
            "raw_yes_votes": data["raw_yes_votes"],
            "raw_no_votes": data["raw_no_votes"],
            "abstentions": data["abstentions"],
            "recusals": data["recusals"],
            "issues": dict(data["issues"]),
        })

    return sorted(results, key=lambda row: row["cases"], reverse=True)


def _build_stats_from_vote_db():
    if not os.path.exists(VOTE_DB_PATH):
        return []

    conn = sqlite3.connect(VOTE_DB_PATH)
    conn.row_factory = sqlite3.Row
    escaped_db_path = DB_PATH.replace("'", "''")
    conn.execute(f"ATTACH DATABASE '{escaped_db_path}' AS csc")

    try:
        rows = conn.execute(
            """
            SELECT
                cv.commissioner_name,
                cv.vote_value,
                mi.vote_summary,
                COALESCE(mi.related_issues, '') AS issues,
                COALESCE(mi.related_outcome, '') AS outcome,
                COALESCE(d.appellant_result, '') AS appellant_result
            FROM commissioner_votes cv
            JOIN meeting_items mi
              ON mi.meeting_date = cv.meeting_date
             AND mi.item_key = cv.item_key
            LEFT JOIN csc.documents d
              ON d.id = mi.related_document_id
            WHERE mi.related_document_id IS NOT NULL
            """
        ).fetchall()
    finally:
        conn.close()

    if not rows:
        return []

    stats = defaultdict(_empty_vote_stats)

    for row in rows:
        normalized_appellant_result = normalize_appellant_result(
            row["appellant_result"],
            row["outcome"],
        )
        alignment = classify_vote_alignment(
            row["vote_value"],
            normalized_appellant_result,
        )

        for commissioner_name in expand_commissioner_names(row["commissioner_name"]):
            data = stats[commissioner_name]
            data["cases"] += 1

            if row["vote_summary"] == "split":
                data["split_vote_matters"] += 1

            data["supports_final_result_votes"] += alignment["supports_final_result"]
            data["dissenting_votes"] += alignment["dissenting_vote"]
            data["appellant_favorable_votes"] += alignment["appellant_favorable_vote"]
            data["appellant_unfavorable_votes"] += alignment["appellant_unfavorable_vote"]
            data["mixed_result_votes"] += alignment["mixed_result_vote"]
            data["procedural_result_votes"] += alignment["procedural_result_vote"]
            data["unclear_result_votes"] += alignment["unclear_result_vote"]
            data["abstentions"] += alignment["abstention"]
            data["recusals"] += alignment["recusal"]
            data["raw_yes_votes"] += alignment["raw_yes_vote"]
            data["raw_no_votes"] += alignment["raw_no_vote"]
            _append_issue_counts(data["issues"], row["issues"])

    return _finalize_vote_stats(stats)


def _build_stats_from_documents():
    conn = sqlite3.connect(DB_PATH)
    rows = conn.execute(
        """
        SELECT text, outcome, appellant_result, issues, vote
        FROM documents
        WHERE text IS NOT NULL
        """
    ).fetchall()
    conn.close()

    stats = defaultdict(_empty_vote_stats)

    for text, outcome, appellant_result, issues, vote in rows:
        commissioners = extract_commissioners(text)
        normalized_appellant_result = normalize_appellant_result(appellant_result, outcome)
        alignment = classify_vote_alignment(vote, normalized_appellant_result)

        for commissioner in commissioners:
            commissioner = _clean_commissioner_name(commissioner)
            data = stats[commissioner]
            data["cases"] += 1

            if (vote or "").strip().lower() == "split":
                data["split_vote_matters"] += 1

            data["supports_final_result_votes"] += alignment["supports_final_result"]
            data["dissenting_votes"] += alignment["dissenting_vote"]
            data["appellant_favorable_votes"] += alignment["appellant_favorable_vote"]
            data["appellant_unfavorable_votes"] += alignment["appellant_unfavorable_vote"]
            data["mixed_result_votes"] += alignment["mixed_result_vote"]
            data["procedural_result_votes"] += alignment["procedural_result_vote"]
            data["unclear_result_votes"] += alignment["unclear_result_vote"]
            data["abstentions"] += alignment["abstention"]
            data["recusals"] += alignment["recusal"]
            data["raw_yes_votes"] += alignment["raw_yes_vote"]
            data["raw_no_votes"] += alignment["raw_no_vote"]
            _append_issue_counts(data["issues"], issues)

    return _finalize_vote_stats(stats)


def _load_meeting_chair_rows():
    if not os.path.exists(VOTE_DB_PATH):
        return []

    conn = sqlite3.connect(VOTE_DB_PATH)
    conn.row_factory = sqlite3.Row

    try:
        rows = conn.execute(
            """
            SELECT meeting_date, chair_name
            FROM meetings
            WHERE meeting_date IS NOT NULL
              AND chair_name IS NOT NULL
              AND trim(chair_name) != ''
            ORDER BY meeting_date
            """
        ).fetchall()
    finally:
        conn.close()

    normalized_rows = []

    for row in rows:
        try:
            meeting_day = date.fromisoformat(row["meeting_date"])
        except ValueError:
            continue

        normalized_rows.append((
            meeting_day,
            _clean_commissioner_name(row["chair_name"]),
        ))

    return normalized_rows


def _infer_chair_author(meeting_date, text, meeting_chairs):
    lowered_text = (text or "").lower()

    for canonical in KNOWN_COMMISSIONER_NAMES:
        if canonical.lower() in lowered_text:
            return canonical

    if meeting_date:
        try:
            decision_day = date.fromisoformat(meeting_date)
        except ValueError:
            decision_day = None

        if decision_day:
            prior = [row for row in meeting_chairs if row[0] <= decision_day]

            if prior:
                return prior[-1][1]

            later = [row for row in meeting_chairs if row[0] > decision_day]

            if later:
                return later[0][1]

    return "Chair / CEO (name unresolved)"


def build_chair_decision_stats():
    if not os.path.exists(DB_PATH):
        return []

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row

    try:
        rows = conn.execute(
            """
            SELECT
                id,
                meeting_date,
                case_title,
                appeal_type,
                appellant_result,
                outcome,
                text
            FROM documents
            WHERE source_kind = 'chair'
            """
        ).fetchall()
    finally:
        conn.close()

    if not rows:
        return []

    meeting_chairs = _load_meeting_chair_rows()
    stats = defaultdict(lambda: {
        "chair_decisions": 0,
        "favorable_decisions": 0,
        "unfavorable_decisions": 0,
        "mixed_decisions": 0,
        "procedural_decisions": 0,
        "unknown_decisions": 0,
        "appeal_types": defaultdict(int),
    })

    for row in rows:
        chair_name = _infer_chair_author(
            row["meeting_date"],
            row["text"],
            meeting_chairs,
        )
        result_bucket = normalize_appellant_result(
            row["appellant_result"],
            row["outcome"],
        )
        data = stats[chair_name]
        data["chair_decisions"] += 1

        if result_bucket == "favorable":
            data["favorable_decisions"] += 1
        elif result_bucket == "unfavorable":
            data["unfavorable_decisions"] += 1
        elif result_bucket == "mixed":
            data["mixed_decisions"] += 1
        elif result_bucket == "procedural":
            data["procedural_decisions"] += 1
        else:
            data["unknown_decisions"] += 1

        appeal_type = (row["appeal_type"] or "").strip()
        if appeal_type:
            data["appeal_types"][appeal_type] += 1

    results = []

    for chair_name, data in stats.items():
        decisive = (
            data["favorable_decisions"]
            + data["unfavorable_decisions"]
            + data["mixed_decisions"]
        )
        favorable_rate = (
            (data["favorable_decisions"] + (data["mixed_decisions"] * 0.5)) / decisive
            if decisive
            else 0
        )
        top_appeal_type = ""

        if data["appeal_types"]:
            top_appeal_type = sorted(
                data["appeal_types"].items(),
                key=lambda item: (-item[1], item[0]),
            )[0][0]

        results.append({
            "chair": chair_name,
            "chair_decisions": data["chair_decisions"],
            "appellant_favorable_rate": round(favorable_rate, 3),
            "favorable_decisions": data["favorable_decisions"],
            "unfavorable_decisions": data["unfavorable_decisions"],
            "mixed_decisions": data["mixed_decisions"],
            "procedural_decisions": data["procedural_decisions"],
            "unknown_decisions": data["unknown_decisions"],
            "top_appeal_type": top_appeal_type,
        })

    return sorted(results, key=lambda row: row["chair_decisions"], reverse=True)


def build_commissioner_report():
    commission_vote_stats = _build_stats_from_vote_db()

    if commission_vote_stats:
        log("Using vote.db commissioner statistics")
    else:
        log("Falling back to document-text commissioner extraction")
        commission_vote_stats = _build_stats_from_documents()

    chair_decision_stats = build_chair_decision_stats()

    return {
        "commission_vote_stats": commission_vote_stats,
        "chair_decision_stats": chair_decision_stats,
    }


def build_commissioner_stats():
    return build_commissioner_report()["commission_vote_stats"]


def get_commissioner_bias():
    stats = build_commissioner_stats()
    return {
        row["commissioner"]: row["appellant_favorable_vote_rate"]
        for row in stats
    }
