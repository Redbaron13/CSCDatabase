import os
import re

from parser import format_disposition_label


BASE_DIR = os.path.dirname(os.path.abspath(__file__))


APPEAL_TYPE_LABELS = {
    "major_discipline": "major discipline",
    "minor_discipline": "minor discipline",
    "classification": "classification appeal",
    "title_reallocation": "title reallocation",
    "noncompetitive_allocation": "noncompetitive allocation",
    "exam_scoring": "examination appeal",
    "exam_administration": "examination administration",
    "exam_makeup": "make-up examination",
    "exam_eligibility": "examination eligibility",
    "list_removal": "eligible list removal",
    "medical_psychological_disqualification": "medical or psychological disqualification",
    "working_test_period": "working test period",
    "discrimination": "discrimination appeal",
    "layoff_rights": "layoff rights",
    "good_faith_layoff": "good faith layoff",
    "salary_disapproval": "salary disapproval",
    "request_for_reconsideration": "request for reconsideration",
    "administrative_appeal": "administrative appeal",
    "oal_referral": "OAL referral",
    "back_pay": "back pay request",
    "other": "civil service matter",
}


TOPIC_PATTERNS = [
    ("late application", [
        "late application",
        "submit a late application",
        "file a late application",
        "did not submit an application by the closing date",
    ]),
    ("application amendment", [
        "amend his application",
        "amend her application",
        "amend their application",
        "application after the closing date",
    ]),
    ("experience requirements", [
        "did not meet the experience requirements",
        "lacked the required experience",
        "experience requirements for the",
    ]),
    ("education requirements", [
        "did not meet the education requirements",
        "lacked the required education",
        "education requirement was",
        "bachelor s degree",
    ]),
    ("make-up examination", [
        "make-up examination",
        "make-up request",
        "request for a make-up",
    ]),
    ("exam score challenge", [
        "final average",
        "score appeal",
        "score of",
        "score should be raised",
        "score be raised",
        "score be increased",
        "answer to questions",
    ]),
    ("exam administration", [
        "video-based portion",
        "multiple-choice portion",
        "administration of the",
        "essay portion",
        "oral portion",
        "testing accommodation",
    ]),
    ("ada accommodation", [
        "americans with disabilities act",
        "ada",
        "accommodation",
        "reader, extra time and a separate room",
    ]),
    ("residency", [
        "residency code",
        "residency requirement",
        "resident of",
    ]),
    ("provisional service", [
        "provisionally serving",
        "provisional appointment",
        "currently serves in the title",
    ]),
    ("classification review", [
        "classification review",
        "position may be misclassified",
        "duties questionnaire",
        "properly classified as",
    ]),
    ("back pay", [
        "back pay",
        "mitigated back pay",
        "benefits and seniority",
    ]),
    ("reinstatement", [
        "be reinstated",
        "be immediately reinstated",
        "return to duty",
    ]),
    ("disciplinary removal", [
        "removal, effective",
        "removing the appellant",
        "penalty of removal",
    ]),
    ("disciplinary suspension", [
        "working day suspension",
        "suspension of",
    ]),
    ("disciplinary demotion", [
        "demotion to",
        "disciplinary demotion",
    ]),
    ("medical review panel", [
        "medical review panel",
        "psychological unfitness",
        "medical disqualification",
        "psychological disqualification",
    ]),
    ("list bypass", [
        "bypass of",
        "bypass on the eligible list",
    ]),
    ("confidentiality", [
        "initials are being used",
        "confidentiality",
        "not for public distribution",
    ]),
    ("settlement", [
        "settled case",
        "settlement agreement",
        "stipulation of settlement",
    ]),
]


def _split_csv(value):
    if not value:
        return []

    return [
        item.strip()
        for item in str(value).split(",")
        if item and item.strip()
    ]


def _normalize_spaces(value):
    return re.sub(r"\s+", " ", value or "").strip()


def _normalize_tag(value):
    cleaned = _normalize_spaces(value)
    cleaned = cleaned.replace("_", " ")
    cleaned = cleaned.replace("/", " / ")
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned.lower().strip(" ,;:-")


def _dedupe_keep_order(items):
    seen = set()
    ordered = []

    for item in items:
        normalized = _normalize_tag(item)

        if not normalized or normalized in seen:
            continue

        seen.add(normalized)
        ordered.append(normalized)

    return ordered


def decision_analysis_text(text, max_chars=24000):
    cleaned = _normalize_spaces(text)

    if not cleaned:
        return ""

    cut_markers = [
        "DPF-1a 25",
        "DPF-1b 25",
        "DPF-44 Page",
        "DID YOU INCLUDE ANY ATTACHMENTS TO THIS APPLICATION",
        "THIS MEMORANDUM IS NOT FOR PUBLIC DISTRIBUTION",
    ]

    for marker in cut_markers:
        idx = cleaned.lower().find(marker.lower())
        if idx != -1:
            cleaned = cleaned[:idx].strip()
            break

    return cleaned[:max_chars]


def extract_topic_tags(
    text,
    *,
    appeal_type="",
    decision_type="",
    issues="",
    arguments="",
    outcome="",
    agency_level="",
):
    window = decision_analysis_text(text).lower()
    tags = []

    appeal_label = APPEAL_TYPE_LABELS.get((appeal_type or "").lower())
    if appeal_label:
        tags.append(appeal_label)

    for item in _split_csv(issues):
        tags.append(item)

    for item in _split_csv(arguments):
        tags.append(item)

    for tag, markers in TOPIC_PATTERNS:
        if any(marker in window for marker in markers):
            tags.append(tag)

    return _dedupe_keep_order(tags)


def subject_from_title(case_title):
    if not case_title:
        return "the matter"

    subject = re.sub(
        r"^\s*In the Matter(?:s)? of\s+",
        "",
        case_title,
        flags=re.IGNORECASE,
    )
    subject = _normalize_spaces(subject)
    return subject.strip(" ,;:-") or "the matter"


def build_headnote(text, data):
    subject = subject_from_title(data.get("case_title"))
    appeal_label = APPEAL_TYPE_LABELS.get(
        (data.get("appeal_type") or "").lower(),
        "civil service matter",
    )
    outcome = (data.get("outcome") or "").strip().lower()
    agency_name = _normalize_spaces(data.get("agency_name") or "")
    alj_recommendation = _normalize_spaces(data.get("alj_recommendation") or "")
    disposition_label = format_disposition_label(
        disposition_kind=data.get("disposition_kind"),
        disposition_target=data.get("disposition_target"),
        disposition_reason=data.get("disposition_reason"),
        remand_target=data.get("remand_target"),
        outcome=data.get("outcome"),
    )
    topic_tags = data.get("topic_tags") or []

    if isinstance(topic_tags, str):
        topic_tags = _split_csv(topic_tags)

    lead = f"{appeal_label.capitalize()} involving {subject}"

    if agency_name and agency_name.lower() not in subject.lower():
        lead += f" and {agency_name}"

    lead += "."

    if disposition_label and disposition_label != "Needs manual disposition review":
        lead += f" Result: {disposition_label}."
    elif outcome and outcome != "unknown":
        lead += f" Result: {outcome.replace('_', ' ')}."

    if alj_recommendation:
        lead += f" ALJ recommendation: {alj_recommendation}."

    preview_tags = ", ".join(topic_tags[:4]) if topic_tags else ""

    if preview_tags:
        lead += f" Topics: {preview_tags}."

    return lead[:420].strip()
