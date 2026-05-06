import re
from datetime import datetime

from fact_extractor import extract_timeline_facts
from legal_research import build_headnote, extract_topic_tags
from parser import (
    classify_agency_level,
    classify_decision_type,
    extract_case_title,
    extract_file_code,
    extract_metadata,
    infer_agency_from_case_title,
    is_bad_agency_capture,
)


ISSUED_DATE_PATTERNS = [
    r'ISSUED:\s*([A-Za-z]+\s+\d{1,2},\s+\d{4})',
    r'DECISION\s+RENDERED.*?\bON\s+THE\s+(\d{1,2})(?:ST|ND|RD|TH)?\s+DAY\s+OF\s+([A-Za-z]+),?\s+(\d{4})',
]


def enrich_agency_metadata(meta, case_title, text):
    enriched = dict(meta or {})
    agency_name = enriched.get("agency_name")

    if agency_name and not is_bad_agency_capture(agency_name):
        return enriched

    inferred_agency = infer_agency_from_case_title(case_title)

    if not inferred_agency:
        return enriched

    enriched["agency_name"] = inferred_agency
    enriched["appointing_authority"] = inferred_agency
    enriched["agency_level"] = classify_agency_level(inferred_agency, text)
    return enriched


def extract_document_date_from_text(text):
    if not text:
        return ""

    head = re.sub(r"\s+", " ", text[:6000])

    issued_match = re.search(ISSUED_DATE_PATTERNS[0], head, re.IGNORECASE)

    if issued_match:
        try:
            parsed = datetime.strptime(issued_match.group(1), "%B %d, %Y")
            return parsed.date().isoformat()
        except ValueError:
            pass

    rendered_match = re.search(ISSUED_DATE_PATTERNS[1], head, re.IGNORECASE)

    if rendered_match:
        day, month_name, year = rendered_match.groups()

        try:
            parsed = datetime.strptime(
                f"{month_name} {int(day)}, {year}",
                "%B %d, %Y",
            )
            return parsed.date().isoformat()
        except ValueError:
            pass

    return ""


def build_document_fields(text, url, source_kind=""):
    meta = extract_metadata(text, source_kind=source_kind)
    appeal_type = meta.get("appeal_type")
    facts = extract_timeline_facts(text, appeal_type=appeal_type)
    file_code = extract_file_code(url)
    case_title = extract_case_title(text, url)
    meta = enrich_agency_metadata(meta, case_title, text)
    decision_type = classify_decision_type(text)

    topic_tags = extract_topic_tags(
        text,
        appeal_type=appeal_type,
        decision_type=decision_type,
        issues=meta.get("issues"),
        arguments=meta.get("arguments"),
        outcome=meta.get("outcome"),
        agency_level=meta.get("agency_level"),
    )

    headnote = build_headnote(text, {
        "case_title": case_title,
        "agency_name": meta.get("agency_name"),
        "appeal_type": appeal_type,
        "decision_type": decision_type,
        "alj_recommendation": meta.get("alj_recommendation"),
        "outcome": meta.get("outcome"),
        "disposition_kind": meta.get("disposition_kind"),
        "disposition_target": meta.get("disposition_target"),
        "disposition_reason": meta.get("disposition_reason"),
        "remand_target": meta.get("remand_target"),
        "topic_tags": topic_tags,
    })

    return {
        "decision_type": decision_type,
        "appeal_type": appeal_type,
        "file_code": file_code,
        "csc_docket_number": meta.get("csc_docket_number"),
        "case_title": case_title,
        "agency_name": meta.get("agency_name"),
        "agency_level": meta.get("agency_level"),
        "appointing_authority": meta.get("appointing_authority"),
        "alj_recommendation": meta.get("alj_recommendation"),
        "outcome": meta.get("outcome"),
        "appellant_result": meta.get("appellant_result"),
        "disposition_kind": meta.get("disposition_kind"),
        "disposition_target": meta.get("disposition_target"),
        "disposition_reason": meta.get("disposition_reason"),
        "remand_target": meta.get("remand_target"),
        "procedural_posture": meta.get("procedural_posture"),
        "vote": meta.get("vote"),
        "vote_breakdown": meta.get("vote_breakdown"),
        "yes_votes": meta.get("yes_votes"),
        "no_votes": meta.get("no_votes"),
        "abstain_votes": meta.get("abstain_votes"),
        "recuse_votes": meta.get("recuse_votes"),
        "issues": meta.get("issues"),
        "arguments": meta.get("arguments"),
        "facts": facts,
        "topic_tags": ", ".join(topic_tags),
        "headnote": headnote,
    }
