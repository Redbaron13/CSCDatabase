import csv
import json
import os
import re
from datetime import datetime


BASE_DIR = os.path.dirname(os.path.abspath(__file__))
REPORTS_DIR = os.path.join(BASE_DIR, "reports")


def _ensure_reports_dir():
    os.makedirs(REPORTS_DIR, exist_ok=True)


def _slugify(value):
    cleaned = re.sub(r"[^A-Za-z0-9]+", "-", value or "report").strip("-").lower()
    return cleaned or "report"


def _stringify(value):
    if value is None:
        return ""
    if isinstance(value, (list, tuple)):
        return ", ".join(str(item) for item in value if item is not None)
    if isinstance(value, dict):
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    return str(value)


def _build_base_path(report_type, title):
    _ensure_reports_dir()
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    slug = _slugify(title)
    return os.path.join(REPORTS_DIR, f"{timestamp}-{report_type}-{slug}")


def _write_json(path, payload):
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2, ensure_ascii=False)


def _write_markdown(path, lines):
    with open(path, "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines).strip() + "\n")


def _write_csv(path, rows):
    rows = rows or []

    if not rows:
        with open(path, "w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(["message"])
            writer.writerow(["No rows"])
        return

    fieldnames = list(rows[0].keys())

    with open(path, "w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({
                key: _stringify(value)
                for key, value in row.items()
            })


def _bundle_paths(base_path, include_csv=False):
    paths = {
        "json": f"{base_path}.json",
        "markdown": f"{base_path}.md",
    }

    if include_csv:
        paths["csv"] = f"{base_path}.csv"

    return paths


def list_saved_reports(limit=25):
    _ensure_reports_dir()
    entries = []

    for filename in sorted(os.listdir(REPORTS_DIR), reverse=True):
        if not filename.endswith(".json"):
            continue

        json_path = os.path.join(REPORTS_DIR, filename)

        try:
            with open(json_path, "r", encoding="utf-8") as handle:
                payload = json.load(handle)
        except Exception:
            continue

        base_path = os.path.splitext(json_path)[0]
        md_path = f"{base_path}.md"
        csv_path = f"{base_path}.csv"

        entries.append({
            "title": payload.get("title", filename),
            "report_type": payload.get("report_type", "report"),
            "created_at": payload.get("created_at", ""),
            "result_count": payload.get("result_count", ""),
            "json_path": json_path,
            "markdown_path": md_path if os.path.exists(md_path) else "",
            "csv_path": csv_path if os.path.exists(csv_path) else "",
        })

        if len(entries) >= limit:
            break

    return entries


def save_search_report(title, filters, rows):
    compact_rows = []

    for row in rows:
        compact_rows.append({
            "id": row.get("id"),
            "meeting_date": row.get("meeting_date"),
            "case_title": row.get("case_title"),
            "agency_name": row.get("agency_name"),
            "appeal_type": row.get("appeal_type"),
            "outcome": row.get("outcome"),
            "data_confidence": row.get("data_confidence"),
            "topic_tags": row.get("topic_tags"),
            "headnote": row.get("headnote"),
            "url": row.get("url"),
        })

    payload = {
        "report_type": "search",
        "title": title,
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "filters": filters,
        "result_count": len(compact_rows),
        "rows": compact_rows,
    }

    lines = [
        f"# {title}",
        "",
        "## Filters",
        "",
        "```json",
        json.dumps(filters, indent=2, ensure_ascii=False),
        "```",
        "",
        f"## Results ({len(compact_rows)})",
        "",
    ]

    for row in compact_rows[:75]:
        lines.extend([
            f"### #{row['id']} - {row['case_title']}",
            "",
            f"- Meeting Date: {row['meeting_date']}",
            f"- Agency: {row['agency_name']}",
            f"- Appeal Type: {row['appeal_type']}",
            f"- Outcome: {row['outcome']}",
            f"- Confidence: {row['data_confidence']}",
            f"- Topics: {row['topic_tags']}",
            f"- Headnote: {row['headnote']}",
            f"- URL: {row['url']}",
            "",
        ])

    base_path = _build_base_path("search", title)
    paths = _bundle_paths(base_path, include_csv=True)
    _write_json(paths["json"], payload)
    _write_markdown(paths["markdown"], lines)
    _write_csv(paths["csv"], compact_rows)
    return paths


def save_case_research_report(title, research, filters):
    similar_rows = []

    for item in research.get("similar_cases", []):
        case = item.get("case", {})
        similar_rows.append({
            "id": case.get("id"),
            "meeting_date": case.get("meeting_date"),
            "case_title": case.get("title"),
            "agency_name": case.get("agency_name"),
            "appeal_type": case.get("appeal_type"),
            "outcome": case.get("outcome"),
            "data_confidence": case.get("data_confidence"),
            "score": item.get("score"),
            "url": case.get("url"),
        })

    payload = {
        "report_type": "case_research",
        "title": title,
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "filters": filters,
        "result_count": len(similar_rows),
        "research": research,
    }

    case = research.get("case", {})
    lines = [
        f"# {title}",
        "",
        f"Source case: #{case.get('id')} - {case.get('case_title')}",
        "",
        "## Filters",
        "",
        "```json",
        json.dumps(filters, indent=2, ensure_ascii=False),
        "```",
        "",
        "## Source Summary",
        "",
        f"- Agency: {case.get('agency_name')}",
        f"- Appeal Type: {case.get('appeal_type')}",
        f"- Outcome: {case.get('outcome')}",
        f"- Confidence: {case.get('data_confidence')}",
        f"- Topics: {case.get('topic_tags')}",
        f"- Headnote: {case.get('headnote')}",
        "",
        "## Similar Cases",
        "",
    ]

    for row in similar_rows[:50]:
        lines.extend([
            f"### #{row['id']} - {row['case_title']}",
            "",
            f"- Score: {row['score']}",
            f"- Meeting Date: {row['meeting_date']}",
            f"- Agency: {row['agency_name']}",
            f"- Appeal Type: {row['appeal_type']}",
            f"- Outcome: {row['outcome']}",
            f"- Confidence: {row['data_confidence']}",
            f"- URL: {row['url']}",
            "",
        ])

    base_path = _build_base_path("case-research", title)
    paths = _bundle_paths(base_path, include_csv=True)
    _write_json(paths["json"], payload)
    _write_markdown(paths["markdown"], lines)
    _write_csv(paths["csv"], similar_rows)
    return paths


def save_pattern_dashboard_report(title, dashboard, filters):
    payload = {
        "report_type": "pattern_dashboard",
        "title": title,
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "filters": filters,
        "result_count": dashboard.get("summary", {}).get("total_cases", 0),
        "dashboard": dashboard,
    }

    lines = [
        f"# {title}",
        "",
        "## Filters",
        "",
        "```json",
        json.dumps(filters, indent=2, ensure_ascii=False),
        "```",
        "",
        "## Summary",
        "",
        "```json",
        json.dumps(dashboard.get("summary", {}), indent=2, ensure_ascii=False),
        "```",
        "",
        "## Appellant Result Categories",
        "",
    ]

    for row in dashboard.get("appellant_results", []):
        lines.append(f"- {row['label']}: {row['count']}")

    lines.extend([
        "",
        "## Disposition Details",
        "",
    ])

    for row in dashboard.get("disposition_details", []):
        lines.append(f"- {row['label']}: {row['count']}")

    lines.extend([
        "",
        "## Topic Themes",
        "",
    ])

    for row in dashboard.get("topic_themes", []):
        lines.append(f"- {row['label']}: {row['count']}")

    base_path = _build_base_path("pattern-dashboard", title)
    paths = _bundle_paths(base_path, include_csv=False)
    _write_json(paths["json"], payload)
    _write_markdown(paths["markdown"], lines)
    return paths
