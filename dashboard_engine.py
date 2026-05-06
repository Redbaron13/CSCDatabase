import sqlite3
from collections import Counter

from clustering_engine import analyze_cluster, build_clusters
from commissioner_engine import build_commissioner_report
from db import DB_PATH
from parser import (
    extract_disposition_details,
    format_appellant_result_label,
    format_disposition_label,
    format_procedural_posture_label,
    infer_outcome_from_recommendation,
)
from recommendation_engine import recommend_arguments
from similarity_engine import find_similar_cases


def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def split_csv(value):
    if not value:
        return []
    return [item.strip() for item in value.split(",") if item and item.strip()]


def _build_filter_clause(
    appeal_type=None,
    decision_type=None,
    agency_level=None,
    year_min=None,
    year_max=None,
    min_confidence=None,
):
    clauses = ["1 = 1"]
    params = []

    if appeal_type:
        clauses.append("appeal_type = ?")
        params.append(appeal_type)

    if decision_type:
        clauses.append("decision_type = ?")
        params.append(decision_type)

    if agency_level:
        clauses.append("agency_level = ?")
        params.append(agency_level)

    if year_min is not None:
        clauses.append("year >= ?")
        params.append(int(year_min))

    if year_max is not None:
        clauses.append("year <= ?")
        params.append(int(year_max))

    if min_confidence is not None:
        clauses.append("coalesce(data_confidence, 0) >= ?")
        params.append(float(min_confidence))

    return " AND ".join(clauses), params


def _counter_from_rows(rows, key_name):
    return [
        {"label": row[key_name] or "unknown", "count": row["count"]}
        for row in rows
    ]


def _humanize_bucket(value, label_map=None):
    raw = value if value is not None else ""
    raw = str(raw).strip()

    if label_map and raw in label_map:
        return label_map[raw]

    if not raw:
        return "Unknown"

    if raw == "unknown":
        return "Unknown"

    return raw.replace("_", " ").capitalize()


def _top_split_counts(rows, field_name, limit=15):
    counts = Counter()

    for row in rows:
        for item in split_csv(row[field_name]):
            counts[item] += 1

    return [
        {"label": label, "count": count}
        for label, count in counts.most_common(limit)
    ]


def _count_human_labels(counter):
    return [
        {"label": label, "count": count}
        for label, count in counter.most_common()
    ]


def _alj_outcome_counts(rows):
    counts = Counter()

    for row in rows:
        recommendation = row["alj_recommendation"]

        if not recommendation:
            continue

        outcome = infer_outcome_from_recommendation(recommendation)
        details = extract_disposition_details(
            recommendation,
            appeal_type=row["appeal_type"],
            outcome=outcome,
        )
        label = format_disposition_label(
            disposition_kind=details.get("disposition_kind"),
            disposition_target=details.get("disposition_target"),
            disposition_reason=details.get("disposition_reason"),
            remand_target=details.get("remand_target"),
            outcome=outcome,
        )
        if label == "Needs manual disposition review":
            label = "Recommendation needs review"
        counts[label] += 1

    return _count_human_labels(counts)


def _build_appellant_result_counts(rows):
    counts = Counter()

    for row in rows:
        counts[format_appellant_result_label(row["appellant_result"])] += 1

    return _count_human_labels(counts)


def _build_disposition_detail_counts(rows):
    counts = Counter()

    for row in rows:
        label = format_disposition_label(
            disposition_kind=row["disposition_kind"],
            disposition_target=row["disposition_target"],
            disposition_reason=row["disposition_reason"],
            remand_target=row["remand_target"],
            outcome=row["outcome"],
        )
        counts[label] += 1

    return _count_human_labels(counts)


def _build_procedural_posture_counts(rows):
    counts = Counter()

    for row in rows:
        counts[format_procedural_posture_label(row["procedural_posture"])] += 1

    return _count_human_labels(counts)


def _build_service_level_counts(rows):
    labels = {
        "state": "State service",
        "county": "County service",
        "municipal": "Municipal service",
        "local": "Local service",
        "interstate": "Interstate service",
        "local_authority": "Local authority service",
        "statewide": "Statewide service",
        "multi_jurisdiction": "Multi-jurisdiction service",
        "unknown": "Unknown service level",
        "": "Unknown service level",
        None: "Unknown service level",
    }
    counts = Counter()

    for row in rows:
        counts[labels.get(row["agency_level"], f"{row['agency_level']} service")] += 1

    return _count_human_labels(counts)


def build_pattern_dashboard(
    appeal_type=None,
    decision_type=None,
    agency_level=None,
    year_min=None,
    year_max=None,
    min_confidence=None,
):
    where, params = _build_filter_clause(
        appeal_type=appeal_type,
        decision_type=decision_type,
        agency_level=agency_level,
        year_min=year_min,
        year_max=year_max,
        min_confidence=min_confidence,
    )
    where_no_confidence, params_no_confidence = _build_filter_clause(
        appeal_type=appeal_type,
        decision_type=decision_type,
        agency_level=agency_level,
        year_min=year_min,
        year_max=year_max,
        min_confidence=None,
    )

    conn = get_conn()

    try:
        summary = conn.execute(
            f"""
            SELECT
                COUNT(*) AS total_cases,
                ROUND(AVG(data_confidence), 3) AS average_confidence,
                MIN(meeting_date) AS earliest_meeting_date,
                MAX(meeting_date) AS latest_meeting_date
            FROM documents
            WHERE {where}
            """,
            params,
        ).fetchone()

        raw_case_count = conn.execute(
            f"""
            SELECT COUNT(*) AS total_cases_before_confidence
            FROM documents
            WHERE {where_no_confidence}
            """,
            params_no_confidence,
        ).fetchone()

        vote_rows = conn.execute(
            f"""
            SELECT vote, COUNT(*) AS count
            FROM documents
            WHERE {where}
            GROUP BY vote
            ORDER BY count DESC, vote
            """,
            params,
        ).fetchall()

        appeal_rows = conn.execute(
            f"""
            SELECT appeal_type, COUNT(*) AS count
            FROM documents
            WHERE {where}
            GROUP BY appeal_type
            ORDER BY count DESC, appeal_type
            """,
            params,
        ).fetchall()

        decision_rows = conn.execute(
            f"""
            SELECT decision_type, COUNT(*) AS count
            FROM documents
            WHERE {where}
            GROUP BY decision_type
            ORDER BY count DESC, decision_type
            """,
            params,
        ).fetchall()

        year_rows = conn.execute(
            f"""
            SELECT year, COUNT(*) AS count
            FROM documents
            WHERE {where}
            GROUP BY year
            ORDER BY year DESC
            """,
            params,
        ).fetchall()

        detail_rows = conn.execute(
            f"""
            SELECT
                appeal_type,
                agency_level,
                outcome,
                appellant_result,
                disposition_kind,
                disposition_target,
                disposition_reason,
                remand_target,
                procedural_posture,
                issues,
                arguments,
                topic_tags,
                alj_recommendation
            FROM documents
            WHERE {where}
            """,
            params,
        ).fetchall()
    finally:
        conn.close()

    commissioner_report = build_commissioner_report()
    commissioner_rows = [
        row
        for row in commissioner_report["commission_vote_stats"]
        if row.get("cases", 0) >= 10
    ][:15]
    chair_rows = commissioner_report["chair_decision_stats"]

    vote_labels = {
        "unknown": "No vote data captured",
        "unanimous": "Unanimous vote",
        "split": "Split vote",
    }

    issue_labels = {
        "procedural_issue": "Procedural issue",
        "administrative_appeal": "Administrative appeal",
        "medical_psychological_disqualification": "Medical / psychological disqualification",
        "working_test_period": "Working test period",
        "back_pay": "Back pay",
        "eligible_list": "Eligible list",
    }

    argument_labels = {
        "burden_issue": "Burden issue",
        "exam_argument": "Exam argument",
        "classification_argument": "Classification argument",
        "bad_faith": "Bad faith",
        "procedural_failure": "Procedural failure",
        "discrimination_argument": "Discrimination argument",
        "arbitrary_capricious": "Arbitrary / capricious",
        "eligible_list_argument": "Eligible list argument",
        "medical_psychological_argument": "Medical / psychological argument",
        "wtp_argument": "Working-test-period argument",
        "back_pay_argument": "Back-pay argument",
        "layoff_argument": "Layoff argument",
        "extension_issue": "Extension issue",
    }

    return {
        "summary": dict(summary) if summary else {},
        "total_cases_before_confidence": raw_case_count["total_cases_before_confidence"] if raw_case_count else 0,
        "appellant_results": _build_appellant_result_counts(detail_rows),
        "disposition_details": _build_disposition_detail_counts(detail_rows),
        "alj_outcomes": _alj_outcome_counts(detail_rows),
        "procedural_postures": _build_procedural_posture_counts(detail_rows),
        "service_levels": _build_service_level_counts(detail_rows),
        "votes": [
            {"label": _humanize_bucket(row["vote"], vote_labels), "count": row["count"]}
            for row in vote_rows
        ],
        "appeal_types": [
            {"label": _humanize_bucket(row["appeal_type"]), "count": row["count"]}
            for row in appeal_rows
        ],
        "decision_types": [
            {"label": _humanize_bucket(row["decision_type"]), "count": row["count"]}
            for row in decision_rows
        ],
        "years": [
            {"label": row["year"], "count": row["count"]}
            for row in year_rows
        ],
        "issue_categories": [
            {"label": _humanize_bucket(row["label"], issue_labels), "count": row["count"]}
            for row in _top_split_counts(detail_rows, "issues")
        ],
        "argument_patterns": [
            {"label": _humanize_bucket(row["label"], argument_labels), "count": row["count"]}
            for row in _top_split_counts(detail_rows, "arguments")
        ],
        "topic_themes": _top_split_counts(detail_rows, "topic_tags"),
        "top_issues": [
            {"label": _humanize_bucket(row["label"], issue_labels), "count": row["count"]}
            for row in _top_split_counts(detail_rows, "issues")
        ],
        "top_arguments": [
            {"label": _humanize_bucket(row["label"], argument_labels), "count": row["count"]}
            for row in _top_split_counts(detail_rows, "arguments")
        ],
        "top_topics": _top_split_counts(detail_rows, "topic_tags"),
        "outcomes": _build_disposition_detail_counts(detail_rows),
        "commissioners": commissioner_rows,
        "chair_decision_makers": chair_rows,
    }


def build_case_research(case_id, top_n=12, similarity_threshold=0.45, min_confidence=0.65):
    conn = get_conn()
    case_row = conn.execute(
        """
        SELECT
            id,
            case_title,
            csc_docket_number,
            file_code,
            agency_name,
            agency_level,
            appointing_authority,
            decision_type,
            appeal_type,
            outcome,
            appellant_result,
            vote,
            issues,
            arguments,
            topic_tags,
            headnote,
            alj_recommendation,
            meeting_date,
            year,
            url,
            data_confidence
        FROM documents
        WHERE id = ?
        """,
        (case_id,),
    ).fetchone()
    conn.close()

    if not case_row:
        return {"error": f"No case found with id {case_id}"}

    similar_cases = find_similar_cases(case_id, top_n=top_n, min_confidence=min_confidence)
    cluster = build_clusters(case_id, threshold=similarity_threshold, top_n=max(top_n * 3, 30))
    cluster_analysis = analyze_cluster(cluster)
    recommendations = recommend_arguments(case_id, threshold=similarity_threshold)

    return {
        "case": dict(case_row),
        "similar_cases": similar_cases,
        "cluster_size": len(cluster),
        "cluster_analysis": cluster_analysis,
        "recommendations": recommendations,
    }
