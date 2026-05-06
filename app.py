import ast
import json
import re
import sqlite3

import streamlit as st

from data_quality import confidence_bucket
from db import DB_PATH, VOTE_DB_PATH, init_db
from db_health import build_health_report
from dashboard_engine import build_case_research, build_pattern_dashboard
from duplicate_resolution import build_duplicate_report
from parser import extract_alj_recommendation
from reporting_engine import (
    list_saved_reports,
    save_case_research_report,
    save_pattern_dashboard_report,
    save_search_report,
)
from timeline_ml_engine import (
    optimize_arguments,
    predict_existing_case,
    predict_timeline_outcome,
    train_timeline_model
)

init_db()

conn = sqlite3.connect(DB_PATH)
conn.row_factory = sqlite3.Row

vote_conn = sqlite3.connect(VOTE_DB_PATH)
vote_conn.row_factory = sqlite3.Row

DASHBOARD_CACHE_VERSION = "2026-05-06-commissioner-v3"

try:
    escaped_db_path = DB_PATH.replace("'", "''")
    vote_conn.execute(f"ATTACH DATABASE '{escaped_db_path}' AS csc")
except sqlite3.OperationalError as exc:
    if "already in use" not in str(exc).lower():
        raise

st.set_page_config(layout="wide")
st.title("CSC Precedent Finder and Timeline ML Analyzer")


def split_csv(value):
    if not value:
        return []

    return [
        x.strip()
        for x in value.split(",")
        if x and x.strip()
    ]


def safe_json_loads(value):
    if not value:
        return {}

    try:
        return json.loads(value)
    except Exception:
        pass

    try:
        return ast.literal_eval(value)
    except Exception:
        return {}


def format_vote_breakdown(value):
    breakdown = safe_json_loads(value)

    if isinstance(breakdown, dict) and breakdown:
        return ", ".join(
            f"{name}: {vote}"
            for name, vote in breakdown.items()
        )

    return value or ""


def clean_display_text(value):
    if not value:
        return ""

    cleaned = re.sub(r"\s+", " ", str(value))
    cleaned = cleaned.replace(" ,", ",")
    cleaned = cleaned.replace(" .", ".")
    cleaned = cleaned.replace(" :", ":")
    return cleaned.strip(" ,:;-")


def clean_agency_name(value):
    cleaned = clean_display_text(value)

    if not cleaned:
        return ""

    cleaned = re.sub(r"^(?:with|for|on behalf of)\s+", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"^(?:he|she)\s+has\s+worked\s+for\s+", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"^of the\s+", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"^the\s+", "", cleaned, flags=re.IGNORECASE)
    return cleaned.strip(" ,.;:-")


def short_case_caption(case_title):
    title = clean_display_text(case_title)

    if not title:
        return ""

    m = re.match(
        r"(?i)(In the Matter(?:s)? of)\s+(.+)$",
        title,
    )

    if not m:
        return title

    rest = m.group(2).strip()
    parts = [part.strip() for part in rest.split(",")]

    if len(parts) >= 2 and re.match(r"^(?:a|an|the)\b", parts[1], re.IGNORECASE):
        return f"{m.group(1)} {parts[0]}"

    return f"{m.group(1)} {rest}"


def role_from_case_title(case_title):
    title = clean_display_text(case_title)
    m = re.match(
        r"(?i)In the Matter(?:s)? of\s+[^,]+,\s*((?:a|an|the)\s+.+)$",
        title,
    )

    if not m:
        return ""

    role = re.sub(r"^(?:a|an)\s+", "", m.group(1), flags=re.IGNORECASE)
    return clean_display_text(role)


def docket_from_description(description):
    normalized = clean_display_text(description)
    m = re.search(
        r"CSC\s+DOCKET\s+NOS?\.?\s*([0-9]{4}\s*-\s*\d+(?:\s*(?:,|AND)\s*[0-9]{4}\s*-\s*\d+)*)",
        normalized,
        re.IGNORECASE,
    )

    if not m:
        return ""

    return re.sub(r"\s*-\s*", "-", m.group(1)).strip()


def grouped_cases_from_description(description):
    normalized = clean_display_text(description)

    if ":" not in normalized:
        return []

    tail = normalized.split(":", 1)[1].strip()
    rows = []

    for segment in re.split(r"\.\s+", tail):
        segment = segment.strip(" .")

        if not segment:
            continue

        parts = [part.strip() for part in segment.split(",") if part.strip()]

        if len(parts) >= 3:
            rows.append({
                "name": parts[0],
                "agency": ", ".join(parts[1:-1]),
                "matter": parts[-1],
            })
        elif len(parts) == 2:
            rows.append({
                "name": parts[0],
                "agency": "",
                "matter": parts[1],
            })

    return rows


def case_details_from_minutes_description(description):
    normalized = clean_display_text(description)

    details = {
        "docket": docket_from_description(description),
        "role": "",
        "agency": "",
        "alj_recommendation": extract_alj_recommendation(description),
    }

    patterns = [
        r"([A-Z][A-Za-z0-9\.'\- ]+?),\s+(?:a|an)\s+(.+?)\s+with\s+(.+?),\s+(?:was|were)\s",
        r"([A-Z][A-Za-z0-9\.'\- ]+?),\s+a\s+former\s+(.+?)\s+with\s+(.+?),\s+appeals",
        r"([A-Z][A-Za-z0-9\.'\- ]+?)\s+appeals\s+.*?\s+for\s+(.+?),\s+([A-Z][A-Za-z0-9&,\.'\- ]+)\.?",
    ]

    for pattern in patterns:
        m = re.search(pattern, normalized, re.IGNORECASE)

        if not m:
            continue

        details["role"] = clean_display_text(m.group(2))
        details["role"] = re.sub(r"^(?:a|an)\s+", "", details["role"], flags=re.IGNORECASE)
        details["agency"] = clean_agency_name(m.group(3))
        return details

    return details


def is_grouped_vote_item(row):
    code = (row["item_code"] or row["item_key"] or "").upper()
    return code in {"FAILURE_TO_APPEAR", "WITHDRAWAL", "SETTLEMENTS", "MINUTES"}


def vote_card_context(row):
    description_details = case_details_from_minutes_description(row["description"])
    title = row["related_case_title"] or row["item_title"] or row["item_code"] or row["item_key"]
    grouped = is_grouped_vote_item(row)

    if grouped:
        grouped_label_map = {
            "FAILURE_TO_APPEAR": "Failure To Appear",
            "WITHDRAWAL": "Withdrawal Of Appeals",
            "SETTLEMENTS": "Settlements",
            "MINUTES": "Minutes",
        }
        group_code = (row["item_code"] or row["item_key"] or "").upper()
        return {
            "grouped": True,
            "header_line": f"{row['meeting_date']} | {grouped_label_map.get(group_code, 'Grouped Item')}",
            "title": clean_display_text(row["item_title"] or grouped_label_map.get(group_code, "Grouped Item")),
            "role": "",
            "agency": "",
            "docket": "",
            "alj_recommendation": "",
            "grouped_cases": grouped_cases_from_description(row["description"]),
        }

    return {
        "grouped": False,
        "header_line": f"{row['meeting_date']} | {row['item_code'] or row['item_key']}",
        "title": short_case_caption(title),
        "role": description_details["role"] or role_from_case_title(title),
        "agency": (
            description_details["agency"]
            or clean_agency_name(row["document_appointing_authority"])
            or clean_agency_name(row["document_agency_name"])
        ),
        "docket": description_details["docket"],
        "alj_recommendation": (
            clean_display_text(row["document_alj_recommendation"])
            or clean_display_text(description_details["alj_recommendation"])
        ),
        "grouped_cases": [],
    }


def load_distinct_values(column_name):
    rows = conn.execute(
        f"""
        SELECT DISTINCT {column_name}
        FROM documents
        WHERE {column_name} IS NOT NULL AND trim({column_name}) != ''
        ORDER BY {column_name}
        """
    ).fetchall()

    return [row[0] for row in rows if row[0]]


def load_distinct_topic_tags():
    rows = conn.execute(
        """
        SELECT topic_tags
        FROM documents
        WHERE topic_tags IS NOT NULL AND trim(topic_tags) != ''
        """
    ).fetchall()

    values = set()

    for row in rows:
        for item in split_csv(row[0]):
            values.add(item)

    return sorted(values)


@st.cache_data(show_spinner=False)
def load_health_report():
    return build_health_report(sample_limit=8)


@st.cache_data(show_spinner=False)
def load_duplicate_review():
    return build_duplicate_report()


@st.cache_data(show_spinner=False)
def load_saved_reports_view():
    return list_saved_reports()


@st.cache_data(show_spinner=False)
def load_document_count_summary():
    row = conn.execute(
        """
        SELECT COUNT(*) AS total_cases, MAX(id) AS max_id
        FROM documents
        """
    ).fetchone()

    return {
        "total_cases": row["total_cases"] if row else 0,
        "max_id": row["max_id"] if row else 0,
    }


@st.cache_data(show_spinner=False)
def load_case_research_candidates(query_text, limit=20):
    normalized = clean_display_text(query_text).lower()

    base_sql = """
        SELECT
            id,
            meeting_date,
            csc_docket_number,
            file_code,
            case_title,
            agency_name,
            appeal_type,
            outcome,
            data_confidence
        FROM documents
        WHERE case_title IS NOT NULL
          AND trim(case_title) != ''
    """

    if not normalized:
        rows = conn.execute(
            base_sql + """
            ORDER BY meeting_date DESC, id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [dict(row) for row in rows]

    wildcard = f"%{normalized}%"
    rows = conn.execute(
        base_sql + """
        AND (
            CAST(id AS TEXT) = ?
            OR lower(coalesce(csc_docket_number, '')) LIKE ?
            OR lower(coalesce(file_code, '')) LIKE ?
            OR lower(coalesce(case_title, '')) LIKE ?
            OR lower(coalesce(agency_name, '')) LIKE ?
        )
        ORDER BY
            CASE
                WHEN CAST(id AS TEXT) = ? THEN 0
                WHEN lower(coalesce(csc_docket_number, '')) = ? THEN 1
                WHEN lower(coalesce(file_code, '')) = ? THEN 2
                WHEN lower(coalesce(case_title, '')) = ? THEN 3
                WHEN lower(coalesce(case_title, '')) LIKE ? THEN 4
                ELSE 5
            END,
            meeting_date DESC,
            id DESC
        LIMIT ?
        """,
        (
            normalized,
            wildcard,
            wildcard,
            wildcard,
            wildcard,
            normalized,
            normalized,
            normalized,
            normalized,
            wildcard,
            limit,
        ),
    ).fetchall()
    return [dict(row) for row in rows]


def format_case_research_candidate(row):
    parts = [f"Record #{row['id']}"]

    if row.get("meeting_date"):
        parts.append(row["meeting_date"])

    if row.get("csc_docket_number"):
        parts.append(f"Docket {row['csc_docket_number']}")
    elif row.get("file_code"):
        parts.append(f"File {row['file_code']}")

    title = clean_display_text(row.get("case_title")) or "Untitled case"
    parts.append(title)
    return " | ".join(parts)


def set_case_research_focus(case_id, lookup_query="", notice=""):
    st.session_state["research_selected_case_id"] = int(case_id)
    st.session_state["research_active_case_id"] = int(case_id)

    if lookup_query:
        st.session_state["research_lookup_query"] = lookup_query

    if notice:
        st.session_state["research_case_notice"] = notice


def show_saved_report_paths(paths):
    load_saved_reports_view.clear()
    st.success("Report saved")
    for label, path in paths.items():
        st.code(f"{label}: {path}")


@st.cache_data(show_spinner=False)
def load_case_research_result(case_id, top_n, similarity_threshold, min_confidence):
    return build_case_research(
        case_id,
        top_n=top_n,
        similarity_threshold=similarity_threshold,
        min_confidence=min_confidence,
    )


@st.cache_data(show_spinner=False)
def load_pattern_dashboard_result(
    appeal_type,
    decision_type,
    agency_level,
    year_min,
    year_max,
    min_confidence,
    cache_version,
):
    return build_pattern_dashboard(
        appeal_type=appeal_type or None,
        decision_type=decision_type or None,
        agency_level=agency_level or None,
        year_min=year_min,
        year_max=year_max,
        min_confidence=min_confidence,
    )


@st.cache_data(show_spinner=False)
def load_timeline_model_bundle():
    return train_timeline_model()


@st.cache_data(show_spinner=False)
def load_timeline_prediction_result(
    issues_csv,
    arguments_csv,
    facts_json,
    vote,
    decision_type,
    appeal_type,
    agency_level,
):
    return predict_timeline_outcome(
        split_csv(issues_csv),
        split_csv(arguments_csv),
        facts=json.loads(facts_json),
        vote=vote,
        decision_type=decision_type,
        appeal_type=appeal_type,
        agency_level=agency_level,
    )


@st.cache_data(show_spinner=False)
def load_existing_case_prediction_result(case_id):
    return predict_existing_case(case_id)


@st.cache_data(show_spinner=False)
def load_argument_optimization_result(
    issues_csv,
    current_arguments_csv,
    facts_json,
    decision_type,
    appeal_type,
    agency_level,
):
    return optimize_arguments(
        split_csv(issues_csv),
        current_arguments=split_csv(current_arguments_csv),
        facts=json.loads(facts_json),
        decision_type=decision_type,
        appeal_type=appeal_type,
        agency_level=agency_level,
    )


def commissioner_table_row(row):
    return {
        "commissioner": row.get("commissioner", "Unknown"),
        "vote_matters": row.get("cases", 0),
        "appellant_favorable_vote_rate": row.get(
            "appellant_favorable_vote_rate",
            row.get("grant_or_reversal_rate", 0.0),
        ),
        "appellant_favorable_votes": row.get("appellant_favorable_votes", 0),
        "appellant_unfavorable_votes": row.get("appellant_unfavorable_votes", 0),
        "supports_final_csc_result": row.get(
            "supports_final_result_votes",
            row.get("cases", 0) - row.get("no_votes", 0),
        ),
        "dissenting_votes": row.get("dissenting_votes", row.get("no_votes", 0)),
        "split_vote_matters": row.get("split_vote_matters", row.get("split_votes", 0)),
        "abstentions": row.get("abstentions", 0),
        "recusals": row.get("recusals", 0),
    }


def chair_table_row(row):
    return {
        "chair": row.get("chair", "Unknown"),
        "chair_decisions": row.get("chair_decisions", 0),
        "appellant_favorable_rate": row.get("appellant_favorable_rate", 0.0),
        "favorable_decisions": row.get("favorable_decisions", 0),
        "unfavorable_decisions": row.get("unfavorable_decisions", 0),
        "mixed_decisions": row.get("mixed_decisions", 0),
        "procedural_decisions": row.get("procedural_decisions", 0),
        "top_appeal_type": row.get("top_appeal_type", ""),
    }


def render_case_research(research, filters):
    if research.get("error"):
        st.error(research["error"])
        return

    case = research["case"]
    st.subheader(case["case_title"])
    caption_parts = [f"Case #{case['id']}"]

    if case.get("meeting_date"):
        caption_parts.append(case["meeting_date"])

    if case.get("csc_docket_number"):
        caption_parts.append(f"Docket {case['csc_docket_number']}")
    elif case.get("file_code"):
        caption_parts.append(f"File {case['file_code']}")

    caption_parts.append(f"confidence={case['data_confidence'] or 0:.3f}")
    st.caption(" | ".join(caption_parts))

    if case.get("headnote"):
        st.write(case["headnote"])

    if case.get("topic_tags"):
        st.caption(f"Topics: {case['topic_tags']}")

    if st.button("Save Case Research Report", key="save_case_research_report"):
        paths = save_case_research_report(
            title=f"case-research-{case['id']}",
            research=research,
            filters=filters,
        )
        show_saved_report_paths(paths)

    case_col1, case_col2, case_col3 = st.columns(3)

    with case_col1:
        st.write(f"Agency: {case['agency_name']}")
        if case.get("appointing_authority"):
            st.write(f"Appointing Authority: {case['appointing_authority']}")
        st.write(f"Agency Level: {case['agency_level']}")
        st.write(f"Appeal Type: {case['appeal_type']}")

    with case_col2:
        st.write(f"Decision Type: {case['decision_type']}")
        if case.get("appellant_result"):
            st.write(f"Appellant Result: {case['appellant_result']}")
        st.write(f"Outcome: {case['outcome']}")
        st.write(f"Vote: {case['vote']}")
        if case.get("alj_recommendation"):
            st.write(f"ALJ Recommendation: {case['alj_recommendation']}")

    with case_col3:
        if case.get("csc_docket_number"):
            st.write(f"CSC Docket: {case['csc_docket_number']}")
        if case.get("file_code"):
            st.write(f"File Code: {case['file_code']}")
        st.write(f"Issues: {case['issues']}")
        st.write(f"Arguments: {case['arguments']}")
        if case["url"]:
            st.markdown(f"[Open Decision]({case['url']})")

    st.subheader("Similar Cases")
    st.write(f"Cluster size above threshold: {research['cluster_size']}")

    for item in research["similar_cases"]:
        similar_case = item["case"]
        st.markdown(
            f"### #{similar_case['id']} - {similar_case['title']} "
            f"(score={item['score']})"
        )
        st.write(
            f"Agency: {similar_case['agency_name']} | "
            f"Appeal Type: {similar_case['appeal_type']} | "
            f"Outcome: {similar_case['outcome']} | "
            f"Confidence: {similar_case['data_confidence']:.3f}"
        )
        if similar_case.get("topic_tags"):
            st.caption(f"Topics: {', '.join(similar_case['topic_tags'])}")
        if similar_case.get("headnote"):
            st.write(similar_case["headnote"])
        if st.button("Research This Similar Case", key=f"research_similar_{similar_case['id']}"):
            set_case_research_focus(
                similar_case["id"],
                lookup_query=similar_case.get("title", ""),
                notice=(
                    f"Loaded record #{similar_case['id']} into Case Research. "
                    "The similar-case analysis has been refreshed around that record."
                ),
            )
            load_case_research_result.clear()
            st.rerun()
        st.json(item["breakdown"])
        if similar_case["url"]:
            st.markdown(f"[Open Similar Decision]({similar_case['url']})")

    st.subheader("Cluster Pattern Summary")
    cluster_analysis = research["cluster_analysis"]
    cluster_col1, cluster_col2 = st.columns(2)

    with cluster_col1:
        st.write("Outcomes")
        st.table([
            {"label": key, "count": value}
            for key, value in sorted(
                cluster_analysis.get("outcomes", {}).items(),
                key=lambda item: (-item[1], item[0])
            )
        ])
        st.write("Appeal Types")
        st.table([
            {"label": key, "count": value}
            for key, value in sorted(
                cluster_analysis.get("appeal_types", {}).items(),
                key=lambda item: (-item[1], item[0])
            )
        ])

    with cluster_col2:
        st.write("Issues")
        st.table([
            {"label": key, "count": value}
            for key, value in sorted(
                cluster_analysis.get("issues", {}).items(),
                key=lambda item: (-item[1], item[0])
            )[:12]
        ])
        st.write("Agency Levels")
        st.table([
            {"label": key, "count": value}
            for key, value in sorted(
                cluster_analysis.get("agency_levels", {}).items(),
                key=lambda item: (-item[1], item[0])
            )
        ])

    st.write("Topic Tags")
    st.table([
        {"label": key, "count": value}
        for key, value in sorted(
            cluster_analysis.get("topics", {}).items(),
            key=lambda item: (-item[1], item[0])
        )[:12]
    ])

    st.write("Argument Trends")
    st.table(research["recommendations"].get("recommendations", []))


decision_type_options = [""] + load_distinct_values("decision_type")
appeal_type_options = [""] + load_distinct_values("appeal_type")
outcome_options = [""] + load_distinct_values("outcome")
agency_level_options = [""] + load_distinct_values("agency_level")
vote_options = [""] + load_distinct_values("vote")

decision_type_model_options = decision_type_options[1:] or ["other"]
appeal_type_model_options = appeal_type_options[1:] or ["other"]
agency_level_model_options = agency_level_options[1:] or ["unknown"]
vote_model_options = vote_options[1:] or ["unknown"]
confidence_filter_options = ["", "likely_clean", "review", "needs_review"]
topic_tag_options = [""] + load_distinct_topic_tags()


tab_search, tab_votes, tab_health, tab_research, tab_dashboard, tab_reports, tab_ml, tab_existing, tab_optimizer = st.tabs([
    "Search",
    "Vote Review",
    "Database Health",
    "Case Research",
    "Pattern Dashboard",
    "Saved Reports",
    "Timeline ML Predictor",
    "Predict Existing Case",
    "Argument Optimizer"
])


with tab_search:
    st.header("Search Decisions")

    query = st.text_input(
        "Full-text search",
        placeholder="working test period extension deadline"
    )

    col1, col2, col3, col4 = st.columns(4)

    with col1:
        decision_type_filter = st.selectbox(
            "Decision Type",
            decision_type_options
        )

        appeal_type_filter = st.selectbox(
            "Appeal Type",
            appeal_type_options
        )

    with col2:
        outcome_filter = st.selectbox(
            "Outcome",
            outcome_options
        )

        agency_level_filter = st.selectbox(
            "Agency Level",
            agency_level_options
        )

    with col3:
        vote_filter = st.selectbox(
            "Vote",
            vote_options
        )
        issue_filter = st.text_input("Issue contains", placeholder="working_test_period")
        agency_name_filter = st.text_input("Agency contains", placeholder="Mercer County")

    with col4:
        confidence_filter = st.selectbox(
            "Confidence",
            confidence_filter_options
        )
        topic_filter = st.selectbox(
            "Topic Tag",
            topic_tag_options
        )

    has_filters = any([
        decision_type_filter,
        appeal_type_filter,
        outcome_filter,
        agency_level_filter,
        agency_name_filter,
        issue_filter,
        vote_filter,
        confidence_filter,
        topic_filter,
    ])

    if query or has_filters:
        params = []

        if query:
            sql = """
            SELECT
                d.id,
                d.case_title,
                d.csc_docket_number,
                d.agency_name,
                d.agency_level,
                d.appointing_authority,
                d.appeal_type,
                d.outcome,
                d.vote,
                d.vote_breakdown,
                d.yes_votes,
                d.no_votes,
                d.abstain_votes,
                d.recuse_votes,
                d.source_kind,
                d.file_code,
                d.year,
                d.data_confidence,
                d.issues,
                d.arguments,
                d.decision_type,
                d.meeting_date,
                d.url,
                d.text,
                d.facts,
                d.topic_tags,
                d.headnote,
                bm25(documents_fts) AS score
            FROM documents_fts
            JOIN documents d ON documents_fts.rowid = d.id
            WHERE documents_fts MATCH ?
            """
            params.append(query)
        else:
            sql = """
            SELECT
                d.id,
                d.case_title,
                d.csc_docket_number,
                d.agency_name,
                d.agency_level,
                d.appointing_authority,
                d.appeal_type,
                d.outcome,
                d.vote,
                d.vote_breakdown,
                d.yes_votes,
                d.no_votes,
                d.abstain_votes,
                d.recuse_votes,
                d.source_kind,
                d.file_code,
                d.year,
                d.data_confidence,
                d.issues,
                d.arguments,
                d.decision_type,
                d.meeting_date,
                d.url,
                d.text,
                d.facts,
                d.topic_tags,
                d.headnote,
                0 AS score
            FROM documents d
            WHERE 1 = 1
            """

        if decision_type_filter:
            sql += " AND d.decision_type = ?"
            params.append(decision_type_filter)

        if appeal_type_filter:
            sql += " AND d.appeal_type = ?"
            params.append(appeal_type_filter)

        if outcome_filter:
            sql += " AND d.outcome = ?"
            params.append(outcome_filter)

        if agency_level_filter:
            sql += " AND d.agency_level = ?"
            params.append(agency_level_filter)

        if vote_filter:
            sql += " AND d.vote = ?"
            params.append(vote_filter)

        if confidence_filter == "likely_clean":
            sql += " AND d.data_confidence >= 0.85"
        elif confidence_filter == "review":
            sql += " AND d.data_confidence >= 0.65 AND d.data_confidence < 0.85"
        elif confidence_filter == "needs_review":
            sql += " AND (d.data_confidence < 0.65 OR d.data_confidence IS NULL)"

        if agency_name_filter:
            sql += " AND d.agency_name LIKE ?"
            params.append(f"%{agency_name_filter}%")

        if issue_filter:
            sql += " AND d.issues LIKE ?"
            params.append(f"%{issue_filter}%")

        if topic_filter:
            sql += " AND d.topic_tags LIKE ?"
            params.append(f"%{topic_filter}%")

        if query:
            sql += " ORDER BY score"
        else:
            sql += " ORDER BY d.meeting_date DESC, d.id DESC"

        sql += " LIMIT 75"

        rows = conn.execute(sql, params).fetchall()

        st.write(f"Results: {len(rows)}")

        if rows and st.button("Save Search Report", key="save_search_report"):
            paths = save_search_report(
                title=f"search-report-{query or appeal_type_filter or decision_type_filter or 'filtered-results'}",
                filters={
                    "query": query,
                    "decision_type": decision_type_filter,
                    "appeal_type": appeal_type_filter,
                    "outcome": outcome_filter,
                    "agency_level": agency_level_filter,
                    "agency_name": agency_name_filter,
                    "issue": issue_filter,
                    "vote": vote_filter,
                    "confidence": confidence_filter,
                    "topic_tag": topic_filter,
                },
                rows=[dict(row) for row in rows],
            )
            show_saved_report_paths(paths)

        for r in rows:
            st.markdown(f"### #{r['id']} - {r['case_title']}")
            quality_label = confidence_bucket(r["data_confidence"])
            confidence_value = r["data_confidence"] if r["data_confidence"] is not None else 0
            st.caption(f"Data Confidence: {confidence_value:.3f} ({quality_label})")

            if r["headnote"]:
                st.write(r["headnote"])

            if r["topic_tags"]:
                st.caption(f"Topics: {r['topic_tags']}")

            c1, c2, c3 = st.columns(3)

            with c1:
                st.write(f"Agency: {r['agency_name']}")
                st.write(f"Agency Level: {r['agency_level']}")
                st.write(f"Appointing Authority: {r['appointing_authority']}")

            with c2:
                st.write(f"Appeal Type: {r['appeal_type']}")
                if r["csc_docket_number"]:
                    st.write(f"CSC Docket: {r['csc_docket_number']}")
                st.write(f"Outcome: {r['outcome']}")
                st.write(f"Vote: {r['vote']}")
                if r["vote_breakdown"]:
                    st.write(f"Vote Details: {format_vote_breakdown(r['vote_breakdown'])}")

            with c3:
                st.write(f"Issues: {r['issues']}")
                st.write(f"Arguments: {r['arguments']}")
                st.write(f"Meeting Date: {r['meeting_date']}")
                st.write(f"Source Kind: {r['source_kind']}")
                if r["yes_votes"] is not None:
                    st.write(
                        f"Counts: yes={r['yes_votes']} "
                        f"no={r['no_votes'] or 0} "
                        f"abstain={r['abstain_votes'] or 0} "
                        f"recuse={r['recuse_votes'] or 0}"
                    )

            if r["url"]:
                st.markdown(f"[Open Decision]({r['url']})")

            if st.button("Find Similar Cases", key=f"research_from_search_{r['id']}"):
                set_case_research_focus(
                    r["id"],
                    lookup_query=r["case_title"] or r["csc_docket_number"] or str(r["id"]),
                    notice=(
                        f"Loaded record #{r['id']} into Case Research. "
                        "Open the Case Research tab to review similar cases and cluster patterns."
                    ),
                )
                st.success(
                    "This case is now loaded into Case Research. "
                    "Open the Case Research tab to see the similar-case analysis."
                )

            facts = safe_json_loads(r["facts"])

            with st.expander("Extracted Facts / Timeline"):
                st.json(facts)

            with st.expander("Full Text"):
                st.write((r["text"] or "")[:12000])

        st.divider()


with tab_votes:
    st.header("Commission Vote Review")

    vote_dates = [
        row[0]
        for row in vote_conn.execute(
            "SELECT DISTINCT meeting_date FROM meetings ORDER BY meeting_date DESC"
        ).fetchall()
        if row[0]
    ]

    vote_names = [
        row[0]
        for row in vote_conn.execute(
            "SELECT DISTINCT commissioner_name FROM commissioner_votes ORDER BY commissioner_name"
        ).fetchall()
        if row[0]
    ]

    only_non_unanimous = st.checkbox("Only show non-unanimous items", value=True)

    vote_col1, vote_col2 = st.columns(2)

    with vote_col1:
        vote_meeting_filter = st.selectbox(
            "Meeting Date",
            [""] + vote_dates,
            key="vote_meeting_filter"
        )

    with vote_col2:
        vote_commissioner_filter = st.selectbox(
            "Commissioner",
            [""] + vote_names,
            key="vote_commissioner_filter"
        )

    vote_sql = """
    SELECT
        mi.item_key,
        mi.meeting_date,
        mi.item_code,
        mi.item_title,
        mi.description,
        mi.action_text,
        mi.vote_summary,
        mi.vote_breakdown,
        mi.related_case_title,
        mi.related_issues,
        mi.related_outcome,
        mi.related_document_url,
        d.agency_name AS document_agency_name,
        d.appointing_authority AS document_appointing_authority,
        d.alj_recommendation AS document_alj_recommendation
    FROM meeting_items mi
    LEFT JOIN csc.documents d
      ON d.id = mi.related_document_id
    WHERE 1 = 1
    """
    vote_params = []

    if only_non_unanimous:
        vote_sql += " AND vote_summary = 'split'"

    if vote_meeting_filter:
        vote_sql += " AND meeting_date = ?"
        vote_params.append(vote_meeting_filter)

    if vote_commissioner_filter:
        vote_sql += """
        AND EXISTS (
            SELECT 1
            FROM commissioner_votes cv
            WHERE cv.meeting_date = mi.meeting_date
              AND cv.item_key = mi.item_key
              AND cv.commissioner_name = ?
        )
        """
        vote_params.append(vote_commissioner_filter)

    vote_sql += " ORDER BY mi.meeting_date DESC, mi.item_code"

    vote_rows = vote_conn.execute(vote_sql, vote_params).fetchall()
    st.write(f"Vote items: {len(vote_rows)}")

    for row in vote_rows:
        card = vote_card_context(row)
        st.markdown(f"### {card['header_line']}")
        st.markdown(f"#### {card['title']}")

        if card["grouped"]:
            st.caption("Grouped minutes item, not a single individual decision record.")
        else:
            detail_col1, detail_col2 = st.columns(2)

            with detail_col1:
                if card["role"]:
                    st.write(f"Position / Title: {card['role']}")
                if card["agency"]:
                    st.write(f"Appointing Agency: {card['agency']}")

            with detail_col2:
                if card["docket"]:
                    st.write(f"CSC Docket: {card['docket']}")
                if card["alj_recommendation"]:
                    st.write(f"ALJ Recommendation: {card['alj_recommendation']}")

        st.write(f"Vote Summary: {row['vote_summary']}")

        if row["related_issues"]:
            st.write(f"Issues: {row['related_issues']}")

        if row["related_outcome"]:
            st.write(f"Appellant Result: {row['related_outcome']}")

        if row["action_text"]:
            st.write(f"CSC Action: {row['action_text']}")

        if card["grouped_cases"]:
            st.write("Named Matters")
            st.table(card["grouped_cases"])
        elif row["description"]:
            st.write(f"Minutes Detail: {clean_display_text(row['description'])}")

        votes = vote_conn.execute("""
            SELECT commissioner_name, vote_value, inferred
            FROM commissioner_votes
            WHERE meeting_date = ? AND item_key = ?
            ORDER BY commissioner_name
        """, (
            row["meeting_date"],
            row["item_key"],
        )).fetchall()

        vote_lines = []

        for vote_row in votes:
            suffix = " (inferred)" if vote_row["inferred"] else ""
            vote_lines.append(
                f"{vote_row['commissioner_name']}: {vote_row['vote_value']}{suffix}"
            )

        if vote_lines:
            st.write("Votes: " + ", ".join(vote_lines))

        if row["related_document_url"]:
            st.markdown(f"[Open Decision]({row['related_document_url']})")

        st.divider()


with tab_health:
    st.header("Database Health")

    health = load_health_report()
    duplicate_review = load_duplicate_review()
    summary = health["summary"]

    metric_col1, metric_col2, metric_col3, metric_col4 = st.columns(4)

    with metric_col1:
        st.metric("Documents", summary["documents"])
        st.metric("Meetings", summary["meetings"])

    with metric_col2:
        st.metric("Missing Agency", summary["missing_agency"])
        st.metric("Unknown Outcome", summary["unknown_outcome"])

    with metric_col3:
        st.metric("Unknown Title", summary["unknown_case_titles"])
        st.metric("Duplicate Groups", summary["duplicate_meeting_filecode_groups"])

    with metric_col4:
        st.metric(
            "Vote Link Coverage",
            f"{summary['linked_decision_like_vote_items']}/{summary['decision_like_vote_items']}"
        )
        st.metric("Avg Confidence", summary["average_data_confidence"])

    confidence_col1, confidence_col2, confidence_col3 = st.columns(3)

    with confidence_col1:
        st.metric("Likely Clean", summary["likely_clean_documents"])

    with confidence_col2:
        st.metric("Review", summary["review_documents"])

    with confidence_col3:
        st.metric("Needs Review", summary["needs_review_documents"])

    st.write(
        f"Meetings covered: {summary['earliest_meeting_date']} to "
        f"{summary['latest_meeting_date']}"
    )

    if health["issue_counts"]:
        st.subheader("Issue Counts")
        st.table([
            {"issue": issue, "count": count}
            for issue, count in sorted(
                health["issue_counts"].items(),
                key=lambda item: (-item[1], item[0]),
            )
        ])

    if health["missing_agency_by_appeal_type"]:
        st.subheader("Missing Agency By Appeal Type")
        st.table(health["missing_agency_by_appeal_type"])

    if health["unknown_outcome_by_appeal_type"]:
        st.subheader("Unknown Outcome By Appeal Type")
        st.table(health["unknown_outcome_by_appeal_type"])

    if health["duplicate_samples"]:
        st.subheader("Duplicate Meeting/File Code Groups")
        st.table(health["duplicate_samples"])

    if duplicate_review:
        safe_groups = sum(1 for group in duplicate_review if group["status"] == "safe_delete")
        manual_groups = sum(1 for group in duplicate_review if group["status"] == "manual_review")
        st.subheader("Duplicate Resolution Review")
        st.caption(
            "Safe groups can be collapsed automatically. Manual groups need review because the files conflict on title, type, outcome, or content."
        )
        st.write(
            f"Review summary: safe_delete={safe_groups} | manual_review={manual_groups}"
        )
        st.table([
            {
                "group_key": group["group_key"],
                "status": group["status"],
                "keep_id": group["keep_id"],
                "delete_ids": ",".join(str(value) for value in group["delete_ids"]) if group["delete_ids"] else "",
                "reason": group["reason"],
            }
            for group in duplicate_review
        ])

    if health["issue_samples"]:
        st.subheader("Sample Rows To Review")

        for issue, rows in sorted(health["issue_samples"].items()):
            st.markdown(f"### {issue}")
            st.table(rows)


with tab_research:
    st.header("Case Research Lab")
    st.caption(
        "Find a case by name, docket number, file code, agency, or record ID, then pull similar cases, cluster patterns, and argument trends."
    )
    st.caption(
        "You can also start this workflow from the Search tab by clicking "
        "\"Find Similar Cases\" on a case result."
    )
    counts = load_document_count_summary()
    st.caption(
        f"Researchable records: {counts['total_cases']}. "
        f"Internal record IDs still exist, but you should not need to memorize them. "
        f"IDs can have gaps up to {counts['max_id']}."
    )

    if "research_active_case_id" not in st.session_state:
        st.session_state["research_active_case_id"] = 1

    if "research_selected_case_id" not in st.session_state:
        st.session_state["research_selected_case_id"] = st.session_state["research_active_case_id"]

    notice = st.session_state.pop("research_case_notice", "")
    if notice:
        st.info(notice)

    research_lookup_query = st.text_input(
        "Find case for research",
        key="research_lookup_query",
        placeholder="John Arrington, 2026-1234, A-3, Mercer County, or 398",
        help="Search by case title, CSC docket number, file code, agency name, or internal record ID.",
    )
    research_candidates = load_case_research_candidates(research_lookup_query, limit=18)

    if research_candidates:
        st.caption(
            "Matching case records. Start typing to narrow the list, or leave it blank to browse recent records."
        )
        st.dataframe(
            [
                {
                    "record_id": row["id"],
                    "meeting_date": row["meeting_date"],
                    "csc_docket": row["csc_docket_number"] or "",
                    "file_code": row["file_code"] or "",
                    "case_title": row["case_title"],
                    "appeal_type": row["appeal_type"] or "",
                    "outcome": row["outcome"] or "",
                    "confidence": f"{(row['data_confidence'] or 0):.3f}",
                }
                for row in research_candidates
            ],
            use_container_width=True,
            hide_index=True,
        )

        candidate_ids = [row["id"] for row in research_candidates]
        candidate_map = {row["id"]: row for row in research_candidates}
        selected_case_id = st.session_state.get("research_selected_case_id")

        if selected_case_id not in candidate_ids:
            selected_case_id = candidate_ids[0]
            st.session_state["research_selected_case_id"] = selected_case_id

        selected_case_id = st.selectbox(
            "Choose case for similar-case research",
            options=candidate_ids,
            index=candidate_ids.index(selected_case_id),
            format_func=lambda case_id: format_case_research_candidate(candidate_map[case_id]),
            key="research_case_picker",
        )
        st.session_state["research_selected_case_id"] = selected_case_id
    else:
        st.warning("No matching case records were found. Try a broader name, docket, agency, or file code search.")
        selected_case_id = st.session_state.get("research_selected_case_id", 1)

    with st.expander("Advanced: use an internal record ID directly"):
        manual_case_id = st.number_input(
            "Case Record ID for research",
            min_value=1,
            step=1,
            value=int(st.session_state.get("research_selected_case_id", 1)),
            key="research_case_id_manual",
            help="This is the internal database record ID. Most users should use the search box above instead.",
        )
        if st.button("Use This Record ID", key="use_manual_research_case_id"):
            set_case_research_focus(
                int(manual_case_id),
                lookup_query=str(int(manual_case_id)),
                notice=f"Loaded record #{int(manual_case_id)} into Case Research.",
            )
            load_case_research_result.clear()

    research_col1, research_col2 = st.columns(2)

    with research_col1:
        research_top_n = st.slider("Similar cases to show", min_value=5, max_value=20, value=10)

    with research_col2:
        research_threshold = st.slider(
            "Cluster similarity threshold",
            min_value=0.30,
            max_value=0.80,
            value=0.45,
            step=0.05
        )

    research_min_confidence = st.slider(
        "Minimum data confidence for similar cases",
        min_value=0.0,
        max_value=1.0,
        value=0.65,
        step=0.05
    )

    if st.button("Analyze Selected Case", key="analyze_case_research"):
        set_case_research_focus(
            int(selected_case_id),
            lookup_query=research_lookup_query,
            notice=f"Analyzing record #{int(selected_case_id)} in Case Research.",
        )
        load_case_research_result.clear()

    research_case_id = int(st.session_state.get("research_active_case_id", selected_case_id))
    research_filters = {
        "case_id": int(research_case_id),
        "top_n": research_top_n,
        "similarity_threshold": research_threshold,
        "min_confidence": research_min_confidence,
    }
    research = load_case_research_result(
        int(research_case_id),
        research_top_n,
        research_threshold,
        research_min_confidence,
    )
    render_case_research(research, research_filters)


with tab_dashboard:
    st.header("Pattern Dashboard")
    st.caption(
        "Use filtered summaries to see outcome patterns, common arguments, and commissioner voting tendencies."
    )

    dash_col1, dash_col2, dash_col3 = st.columns(3)

    with dash_col1:
        dash_appeal_type = st.selectbox(
            "Appeal Type Filter",
            appeal_type_options,
            key="dash_appeal_type"
        )

    with dash_col2:
        dash_decision_type = st.selectbox(
            "Decision Type Filter",
            decision_type_options,
            key="dash_decision_type"
        )

    with dash_col3:
        dash_agency_level = st.selectbox(
            "Agency Level Filter",
            agency_level_options,
            key="dash_agency_level"
        )

    dash_col4, dash_col5, dash_col6 = st.columns(3)

    with dash_col4:
        dash_year_min = st.number_input("Year From", min_value=1900, max_value=2100, value=2020, step=1)

    with dash_col5:
        dash_year_max = st.number_input("Year To", min_value=1900, max_value=2100, value=2026, step=1)

    with dash_col6:
        dash_min_confidence = st.slider(
            "Minimum Data Confidence",
            min_value=0.0,
            max_value=1.0,
            value=0.65,
            step=0.05
        )

    dashboard = load_pattern_dashboard_result(
        dash_appeal_type,
        dash_decision_type,
        dash_agency_level,
        dash_year_min,
        dash_year_max,
        dash_min_confidence,
        DASHBOARD_CACHE_VERSION,
    )

    if st.button("Save Pattern Dashboard Report", key="save_pattern_dashboard_report"):
        paths = save_pattern_dashboard_report(
            title="pattern-dashboard",
            dashboard=dashboard,
            filters={
                "appeal_type": dash_appeal_type,
                "decision_type": dash_decision_type,
                "agency_level": dash_agency_level,
                "year_min": dash_year_min,
                "year_max": dash_year_max,
                "min_confidence": dash_min_confidence,
            },
        )
        show_saved_report_paths(paths)

    dash_summary = dashboard["summary"]
    dash_metric1, dash_metric2, dash_metric3, dash_metric4 = st.columns(4)

    with dash_metric1:
        st.metric("Filtered Cases", dash_summary.get("total_cases", 0))

    with dash_metric2:
        st.metric("Avg Confidence", dash_summary.get("average_confidence", 0))

    with dash_metric3:
        st.metric("Earliest", dash_summary.get("earliest_meeting_date") or "-")

    with dash_metric4:
        st.metric("Latest", dash_summary.get("latest_meeting_date") or "-")

    st.caption(
        "Current filters: "
        f"appeal_type={dash_appeal_type or 'all'}, "
        f"decision_type={dash_decision_type or 'all'}, "
        f"agency_level={dash_agency_level or 'all'}, "
        f"years={dash_year_min}-{dash_year_max}, "
        f"min_confidence>={dash_min_confidence}. "
        f"Records before confidence filter: {dashboard['total_cases_before_confidence']}."
    )

    if dash_appeal_type == "working_test_period":
        st.caption(
            "Working test period counts here only include direct working-test-period appeals. "
            "Cases that merely mention a working test period inside a different type of case are excluded."
        )

    dash_table_col1, dash_table_col2 = st.columns(2)

    with dash_table_col1:
        st.subheader("Appellant Result Categories")
        st.caption("High-level buckets showing whether the appellant practically won, lost, received mixed relief, or only received a procedural ruling.")
        st.table(dashboard["appellant_results"])
        st.subheader("Disposition Detail Breakdown")
        st.caption("Specific result labels that answer questions like denied what, modified what, dismissed why, or remanded to whom.")
        st.table(dashboard["disposition_details"])
        if dashboard["alj_outcomes"]:
            st.subheader("ALJ Recommendation Types")
            st.caption("For OAL matters, this shows what the Administrative Law Judge recommended before the CSC acted.")
            st.table(dashboard["alj_outcomes"])
        st.subheader("Procedural Posture")
        st.caption("This separates direct commission decisions, OAL contested cases, Agency Services review matters, and chair-only decisions.")
        st.table(dashboard["procedural_postures"])
        st.subheader("Issue Categories")
        st.caption("Cases can appear in more than one issue category when multiple issues are raised in the same matter.")
        st.table(dashboard["issue_categories"])
        st.subheader("Years")
        st.table(dashboard["years"])

    with dash_table_col2:
        st.subheader("Vote Breakdown")
        st.table(dashboard["votes"])
        st.subheader("Argument Patterns")
        st.caption("Cases can appear in more than one argument pattern when the record reflects multiple arguments.")
        st.table(dashboard["argument_patterns"])
        st.subheader("Topic Themes")
        st.caption("These are reusable subject-matter themes, not outcomes, service levels, or procedural labels.")
        st.table(dashboard["topic_themes"])
        st.subheader("Service Level Comparison")
        st.caption("This separates state, county, municipal, and other service levels for comparison.")
        st.table(dashboard["service_levels"])
        st.subheader("Appeal Types")
        st.table(dashboard["appeal_types"])

    st.subheader("Commission Vote Snapshot")
    st.caption(
        "These rows only cover commission matters with a recorded vote. "
        "\"Supports final CSC result\" means the member voted for the outcome the Commission actually issued. "
        "\"Dissenting vote\" means the member voted against the final result on a split matter."
    )
    st.table([commissioner_table_row(row) for row in dashboard["commissioners"]])

    if dashboard["chair_decision_makers"]:
        st.subheader("Chair-Only Decision Snapshot")
        st.caption(
            "These rows cover written chair or chief executive officer decisions that were not decided by a commission vote."
        )
        st.table([chair_table_row(row) for row in dashboard["chair_decision_makers"]])


with tab_reports:
    st.header("Saved Reports")
    st.caption("Saved exports are written to the local reports folder so they can be reused outside the app.")

    reports = load_saved_reports_view()

    if not reports:
        st.info("No saved reports yet.")
    else:
        st.table([
            {
                "title": row["title"],
                "type": row["report_type"],
                "created_at": row["created_at"],
                "result_count": row["result_count"],
            }
            for row in reports
        ])

        for row in reports:
            st.markdown(f"### {row['title']}")
            st.code(
                "\n".join([
                    f"json: {row['json_path']}",
                    f"markdown: {row['markdown_path']}",
                    f"csv: {row['csv_path']}",
                ])
            )


with tab_ml:
    st.header("Timeline-Aware ML Predictor")

    bundle = load_timeline_model_bundle()

    if not bundle.get("trained"):
        st.warning(bundle.get("reason", "Model not trained"))
    else:
        st.success(
            f"Model trained on {bundle['training_count']} labeled cases "
            f"({bundle['positive_count']} positive, {bundle['negative_count']} negative)."
        )
        st.caption("Predictions update automatically from the current inputs.")

    st.subheader("Input Case Features")

    issues_input = st.text_input(
        "Issues, comma-separated",
        value="working_test_period,extension,timeliness"
    )

    arguments_input = st.text_input(
        "Arguments, comma-separated",
        value="procedural_failure,wtp_argument"
    )

    col_a, col_b, col_c = st.columns(3)

    with col_a:
        decision_type = st.selectbox(
            "Decision Type",
            decision_type_model_options,
            key="ml_decision_type"
        )

    with col_b:
        appeal_type = st.selectbox(
            "Appeal Type",
            appeal_type_model_options,
            key="ml_appeal_type"
        )

    with col_c:
        agency_level = st.selectbox(
            "Agency Level",
            agency_level_model_options,
            key="ml_agency_level"
        )

    vote = st.selectbox(
        "Vote",
        vote_model_options
    )

    st.subheader("Timeline / Fact Inputs")

    col_d, col_e, col_f = st.columns(3)

    with col_d:
        fact_wtp = st.checkbox("Working Test Period", value=True)
        fact_extension = st.checkbox("Extension Issue", value=True)

    with col_e:
        fact_timeliness = st.checkbox("Timeliness Issue", value=True)
        fact_deadline = st.checkbox("Has Deadline Event", value=True)

    with col_f:
        fact_submission = st.checkbox("Has Submission Event", value=True)
        fact_after_deadline = st.checkbox("Submission After Deadline", value=True)

    days_after = st.number_input(
        "Days submission after deadline",
        value=0,
        step=1
    )

    manual_facts = {
        "wtp": fact_wtp,
        "extension": fact_extension,
        "extension_requested": fact_extension,
        "timeliness_issue": fact_timeliness,
        "extension_outcome": "unknown",
        "dates": [],
        "event_dates": [],
        "timeline_features": {
            "has_submission": fact_submission,
            "has_deadline": fact_deadline,
            "has_approval": False,
            "has_denial": False,
            "has_extension_request": fact_extension,
            "has_wtp_start": False,
            "has_wtp_end": False,
            "has_preliminary_notice": False,
            "has_final_notice": False,
            "has_record_closed": False,
            "has_commission_meeting": False,
            "days_submission_after_deadline": days_after if fact_after_deadline else None
        },
        "keywords": []
    }

    if st.button("Predict Timeline Outcome"):
        load_timeline_prediction_result.clear()

    timeline_result = load_timeline_prediction_result(
        issues_input,
        arguments_input,
        json.dumps(manual_facts, sort_keys=True),
        vote,
        decision_type,
        appeal_type,
        agency_level,
    )

    st.subheader("Prediction")
    st.json(timeline_result)


with tab_existing:
    st.header("Predict Existing Case")
    st.caption("Predictions update automatically from the current case ID.")

    case_id = st.number_input("Case ID", min_value=1, step=1)

    if st.button("Predict Existing Case"):
        load_existing_case_prediction_result.clear()

    st.json(load_existing_case_prediction_result(int(case_id)))


with tab_optimizer:
    st.header("Argument Optimization Engine")
    st.caption("Recommendations update automatically from the current facts and argument set.")

    opt_issues = st.text_input(
        "Issues for optimization",
        value="working_test_period,extension,timeliness",
        key="opt_issues"
    )

    opt_args = st.text_input(
        "Current arguments",
        value="wtp_argument",
        key="opt_args"
    )

    col_g, col_h, col_i = st.columns(3)

    with col_g:
        opt_decision_type = st.selectbox(
            "Decision Type",
            decision_type_model_options,
            key="opt_decision_type"
        )

    with col_h:
        opt_appeal_type = st.selectbox(
            "Appeal Type",
            appeal_type_model_options,
            key="opt_appeal_type"
        )

    with col_i:
        opt_agency_level = st.selectbox(
            "Agency Level",
            agency_level_model_options,
            key="opt_agency_level"
        )

    opt_submission_after_deadline = st.checkbox(
        "Submission after deadline",
        value=True,
        key="opt_submission_after_deadline"
    )

    opt_days_after = st.number_input(
        "Days after deadline",
        value=5,
        step=1,
        key="opt_days_after"
    )

    opt_facts = {
        "wtp": "working_test_period" in opt_issues,
        "extension": "extension" in opt_issues,
        "extension_requested": "extension" in opt_issues,
        "timeliness_issue": "timeliness" in opt_issues,
        "extension_outcome": "unknown",
        "dates": [],
        "event_dates": [],
        "timeline_features": {
            "has_submission": True,
            "has_deadline": True,
            "has_approval": False,
            "has_denial": False,
            "has_extension_request": "extension" in opt_issues,
            "has_wtp_start": False,
            "has_wtp_end": False,
            "has_preliminary_notice": False,
            "has_final_notice": False,
            "has_record_closed": False,
            "has_commission_meeting": False,
            "days_submission_after_deadline": opt_days_after if opt_submission_after_deadline else None
        },
        "keywords": []
    }

    if st.button("Optimize Arguments"):
        load_argument_optimization_result.clear()

    optimization_result = load_argument_optimization_result(
        opt_issues,
        opt_args,
        json.dumps(opt_facts, sort_keys=True),
        opt_decision_type,
        opt_appeal_type,
        opt_agency_level,
    )

    st.subheader("Base Prediction")
    st.json(optimization_result["base"])

    st.subheader("Recommended Argument Additions")
    for rec in optimization_result["recommendations"]:
        st.write(
            f"{rec['add_argument']} -> "
            f"new probability: {rec['new_probability_positive']} "
            f"(delta: {rec['delta']})"
        )
