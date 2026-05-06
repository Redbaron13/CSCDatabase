import json
import sqlite3
from collections import defaultdict
from datetime import datetime

from db import DB_PATH, VOTE_DB_PATH


REFERENCE_TITLE_MARKERS = {
    "csc meeting dates",
    "compendium signature page",
}

BAD_AGENCY_EXACT = {
    "",
    "county",
    "department",
    "new jersey department",
    "department of",
    "office",
    "or department",
}

BAD_AGENCY_FRAGMENTS = (
    "correctional police sergeant",
    "department of policy",
    "ins sate zip",
    "bemait address",
    "former employee",
    "for respondent",
)

PUBLIC_MARKERS = (
    "county",
    "city of",
    "township",
    "borough",
    "village",
    "town of",
    "department",
    "commission",
    "authority",
    "board of education",
    "school district",
    "sheriff",
    "prosecutor",
    "state police",
    "juvenile justice",
    "youth justice",
    "motor vehicle",
)


def _year_filter_clause(column_name, years):
    if not years:
        return "", []

    normalized_years = [str(int(year)) for year in years]
    placeholders = ",".join("?" for _ in normalized_years)
    clause = f"WHERE substr({column_name}, 1, 4) IN ({placeholders})"
    return clause, normalized_years


def _document_filter_clause(years):
    if not years:
        return "", []

    normalized_years = [int(year) for year in years]
    placeholders = ",".join("?" for _ in normalized_years)
    return f"WHERE year IN ({placeholders})", normalized_years


def _fetch_scalar(conn, sql, params=()):
    row = conn.execute(sql, params).fetchone()
    return row[0] if row else 0


def _load_facts(raw):
    if not raw:
        return {}

    try:
        return json.loads(raw)
    except Exception:
        return {}


def _looks_like_person_agency(value):
    if not value:
        return False

    lower = value.lower().strip()

    if any(marker in lower for marker in PUBLIC_MARKERS):
        return False

    parts = value.split()

    if len(parts) < 2 or len(parts) > 4:
        return False

    return all(part[:1].isupper() for part in parts)


def _is_reference_document(case_title):
    title = (case_title or "").lower()
    return any(marker in title for marker in REFERENCE_TITLE_MARKERS)


def _issue_rows(rows, sample_limit):
    issue_counts = defaultdict(int)
    issue_samples = defaultdict(list)

    for row in rows:
        case_title = row["case_title"] or ""
        agency_name = (row["agency_name"] or "").strip()
        outcome = (row["outcome"] or "").strip().lower()
        issues_for_row = []

        if not agency_name:
            issues_for_row.append("missing_agency")
        else:
            lower_agency = agency_name.lower()

            if lower_agency in BAD_AGENCY_EXACT:
                issues_for_row.append("bad_agency")
            elif any(fragment in lower_agency for fragment in BAD_AGENCY_FRAGMENTS):
                issues_for_row.append("bad_agency")
            elif _looks_like_person_agency(agency_name):
                issues_for_row.append("suspicious_agency")

        if "unknown case" in case_title.lower() or "unknown title" in case_title.lower():
            issues_for_row.append("unknown_title")

        if outcome == "unknown" and not _is_reference_document(case_title):
            issues_for_row.append("unknown_outcome")

        facts = _load_facts(row["facts"])
        timeline_features = facts.get("timeline_features", {}) or {}

        if row["appeal_type"] != "working_test_period":
            if "working_test_period" in (row["issues"] or ""):
                issues_for_row.append("wtp_issue_on_non_wtp_case")
            if timeline_features.get("has_extension_request"):
                issues_for_row.append("extension_timeline_on_non_wtp_case")

        if not issues_for_row:
            continue

        sample_row = {
            "id": row["id"],
            "meeting_date": row["meeting_date"],
            "file_code": row["file_code"],
            "case_title": case_title,
            "agency_name": agency_name,
            "appeal_type": row["appeal_type"],
            "outcome": row["outcome"],
            "url": row["url"],
        }

        for issue in issues_for_row:
            issue_counts[issue] += 1
            if len(issue_samples[issue]) < sample_limit:
                issue_samples[issue].append(sample_row)

    return dict(issue_counts), dict(issue_samples)


def build_health_report(years=None, sample_limit=8, db_path=DB_PATH, vote_db_path=VOTE_DB_PATH):
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row

    vote_conn = sqlite3.connect(vote_db_path)
    vote_conn.row_factory = sqlite3.Row

    doc_where, doc_params = _document_filter_clause(years)
    vote_where, vote_params = _year_filter_clause("meeting_date", years)

    summary = {
        "documents": _fetch_scalar(
            conn,
            f"SELECT COUNT(*) FROM documents {doc_where}",
            doc_params,
        ),
        "documents_with_agency": _fetch_scalar(
            conn,
            f"""
            SELECT COUNT(*)
            FROM documents
            {doc_where}
            {"AND" if doc_where else "WHERE"} agency_name IS NOT NULL AND trim(agency_name) != ''
            """,
            doc_params,
        ),
        "documents_with_known_outcome": _fetch_scalar(
            conn,
            f"""
            SELECT COUNT(*)
            FROM documents
            {doc_where}
            {"AND" if doc_where else "WHERE"} outcome IS NOT NULL AND trim(outcome) != '' AND lower(outcome) != 'unknown'
            """,
            doc_params,
        ),
        "documents_with_vote_breakdown": _fetch_scalar(
            conn,
            f"""
            SELECT COUNT(*)
            FROM documents
            {doc_where}
            {"AND" if doc_where else "WHERE"} vote_breakdown IS NOT NULL AND trim(vote_breakdown) != ''
            """,
            doc_params,
        ),
        "unknown_case_titles": _fetch_scalar(
            conn,
            f"""
            SELECT COUNT(*)
            FROM documents
            {doc_where}
            {"AND" if doc_where else "WHERE"} lower(case_title) LIKE '%unknown%'
            """,
            doc_params,
        ),
        "duplicate_meeting_filecode_groups": _fetch_scalar(
            conn,
            f"""
            SELECT COUNT(*)
            FROM (
                SELECT meeting_date, file_code
                FROM documents
                {doc_where}
                {"AND" if doc_where else "WHERE"} file_code IS NOT NULL AND trim(file_code) != ''
                GROUP BY meeting_date, file_code
                HAVING COUNT(*) > 1
            )
            """,
            doc_params,
        ),
        "meetings": _fetch_scalar(
            vote_conn,
            f"SELECT COUNT(*) FROM meetings {vote_where}",
            vote_params,
        ),
        "average_data_confidence": _fetch_scalar(
            conn,
            f"SELECT ROUND(AVG(data_confidence), 3) FROM documents {doc_where}",
            doc_params,
        ) or 0,
        "likely_clean_documents": _fetch_scalar(
            conn,
            f"""
            SELECT COUNT(*)
            FROM documents
            {doc_where}
            {"AND" if doc_where else "WHERE"} data_confidence >= 0.85
            """,
            doc_params,
        ),
        "review_documents": _fetch_scalar(
            conn,
            f"""
            SELECT COUNT(*)
            FROM documents
            {doc_where}
            {"AND" if doc_where else "WHERE"} data_confidence >= 0.65 AND data_confidence < 0.85
            """,
            doc_params,
        ),
        "needs_review_documents": _fetch_scalar(
            conn,
            f"""
            SELECT COUNT(*)
            FROM documents
            {doc_where}
            {"AND" if doc_where else "WHERE"} data_confidence < 0.65
            """,
            doc_params,
        ),
        "decision_like_vote_items": _fetch_scalar(
            vote_conn,
            f"""
            SELECT COUNT(*)
            FROM meeting_items
            {vote_where}
            {"AND" if vote_where else "WHERE"} item_code GLOB '[AB]-*'
            """,
            vote_params,
        ),
        "linked_decision_like_vote_items": _fetch_scalar(
            vote_conn,
            f"""
            SELECT COUNT(*)
            FROM meeting_items
            {vote_where}
            {"AND" if vote_where else "WHERE"} item_code GLOB '[AB]-*'
              AND related_document_id IS NOT NULL
            """,
            vote_params,
        ),
    }

    summary["missing_agency"] = summary["documents"] - summary["documents_with_agency"]
    summary["unknown_outcome"] = summary["documents"] - summary["documents_with_known_outcome"]

    rows = conn.execute(
        f"""
        SELECT
            id,
            meeting_date,
            file_code,
            case_title,
            agency_name,
            appeal_type,
            outcome,
            issues,
            facts,
            url
        FROM documents
        {doc_where}
        ORDER BY meeting_date DESC, id DESC
        """,
        doc_params,
    ).fetchall()

    issue_counts, issue_samples = _issue_rows(rows, sample_limit)

    duplicate_rows = conn.execute(
        f"""
        SELECT meeting_date, file_code, COUNT(*) AS count
        FROM documents
        {doc_where}
        {"AND" if doc_where else "WHERE"} file_code IS NOT NULL AND trim(file_code) != ''
        GROUP BY meeting_date, file_code
        HAVING COUNT(*) > 1
        ORDER BY count DESC, meeting_date DESC, file_code
        LIMIT ?
        """,
        [*doc_params, sample_limit],
    ).fetchall()

    missing_agency_by_appeal_type = conn.execute(
        f"""
        SELECT appeal_type, COUNT(*) AS count
        FROM documents
        {doc_where}
        {"AND" if doc_where else "WHERE"} (agency_name IS NULL OR trim(agency_name) = '')
        GROUP BY appeal_type
        ORDER BY count DESC, appeal_type
        LIMIT ?
        """,
        [*doc_params, sample_limit],
    ).fetchall()

    unknown_outcome_by_appeal_type = conn.execute(
        f"""
        SELECT appeal_type, COUNT(*) AS count
        FROM documents
        {doc_where}
        {"AND" if doc_where else "WHERE"} lower(coalesce(outcome, '')) = 'unknown'
        GROUP BY appeal_type
        ORDER BY count DESC, appeal_type
        LIMIT ?
        """,
        [*doc_params, sample_limit],
    ).fetchall()

    documents_by_year = conn.execute(
        f"""
        SELECT year, COUNT(*) AS count
        FROM documents
        {doc_where}
        GROUP BY year
        ORDER BY year DESC
        """,
        doc_params,
    ).fetchall()

    earliest_latest = conn.execute(
        f"""
        SELECT MIN(meeting_date), MAX(meeting_date)
        FROM documents
        {doc_where}
        {"AND" if doc_where else "WHERE"} meeting_date IS NOT NULL AND trim(meeting_date) != ''
        """,
        doc_params,
    ).fetchone()

    conn.close()
    vote_conn.close()

    return {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "years": [int(year) for year in years] if years else [],
        "summary": {
            **summary,
            "earliest_meeting_date": earliest_latest[0] if earliest_latest else None,
            "latest_meeting_date": earliest_latest[1] if earliest_latest else None,
        },
        "issue_counts": issue_counts,
        "issue_samples": issue_samples,
        "duplicate_samples": [dict(row) for row in duplicate_rows],
        "missing_agency_by_appeal_type": [dict(row) for row in missing_agency_by_appeal_type],
        "unknown_outcome_by_appeal_type": [dict(row) for row in unknown_outcome_by_appeal_type],
        "documents_by_year": [dict(row) for row in documents_by_year],
    }


def print_health_report(report, show_samples=True):
    summary = report["summary"]
    years = report.get("years") or []
    year_label = ", ".join(str(year) for year in years) if years else "all years"

    print("\n=== CSC DATABASE HEALTH ===")
    print(f"Scope: {year_label}")
    print(f"Generated: {report['generated_at']}")
    print("")
    print(f"Documents: {summary['documents']}")
    print(
        f"Meeting range: {summary['earliest_meeting_date']} to "
        f"{summary['latest_meeting_date']}"
    )
    print(f"Meetings with vote data: {summary['meetings']}")
    print(
        f"Decision-like vote items linked: "
        f"{summary['linked_decision_like_vote_items']}/"
        f"{summary['decision_like_vote_items']}"
    )
    print(f"Missing agency rows: {summary['missing_agency']}")
    print(f"Unknown outcome rows: {summary['unknown_outcome']}")
    print(f"Unknown title rows: {summary['unknown_case_titles']}")
    print(f"Duplicate meeting/file-code groups: {summary['duplicate_meeting_filecode_groups']}")
    print(f"Average data confidence: {summary['average_data_confidence']}")
    print(
        f"Confidence buckets: likely_clean={summary['likely_clean_documents']} "
        f"review={summary['review_documents']} "
        f"needs_review={summary['needs_review_documents']}"
    )

    if report["issue_counts"]:
        print("")
        print("Issue Counts:")
        for issue, count in sorted(
            report["issue_counts"].items(),
            key=lambda item: (-item[1], item[0]),
        ):
            print(f"  - {issue}: {count}")

    if report["missing_agency_by_appeal_type"]:
        print("")
        print("Missing Agency By Appeal Type:")
        for row in report["missing_agency_by_appeal_type"]:
            print(f"  - {row['appeal_type']}: {row['count']}")

    if report["unknown_outcome_by_appeal_type"]:
        print("")
        print("Unknown Outcome By Appeal Type:")
        for row in report["unknown_outcome_by_appeal_type"]:
            print(f"  - {row['appeal_type']}: {row['count']}")

    if report["duplicate_samples"]:
        print("")
        print("Duplicate Samples:")
        for row in report["duplicate_samples"]:
            print(f"  - {row['meeting_date']} {row['file_code']} ({row['count']})")

    if show_samples and report["issue_samples"]:
        print("")
        print("Issue Samples:")
        for issue, rows in sorted(report["issue_samples"].items()):
            print(f"  {issue}:")
            for row in rows:
                print(
                    f"    - #{row['id']} {row['meeting_date']} {row['file_code']} | "
                    f"{row['case_title']} | {row['agency_name']} | {row['outcome']}"
                )
