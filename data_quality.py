from parser import is_bad_agency_capture


def _has_text(value):
    return bool(value and str(value).strip())


def assess_document_confidence(data):
    score = 1.0
    flags = []

    case_title = (data.get("case_title") or "").strip()
    agency_name = (data.get("agency_name") or "").strip()
    outcome = (data.get("outcome") or "").strip().lower()
    appeal_type = (data.get("appeal_type") or "").strip().lower()
    decision_type = (data.get("decision_type") or "").strip().lower()
    meeting_date = (data.get("meeting_date") or "").strip()
    source_kind = (data.get("source_kind") or "").strip().lower()
    text = data.get("text") or ""
    file_code = (data.get("file_code") or "").strip()
    issues = (data.get("issues") or "").strip()
    arguments = (data.get("arguments") or "").strip()
    vote = (data.get("vote") or "").strip().lower()
    facts = data.get("facts") or {}

    if not meeting_date:
        score -= 0.18
        flags.append("missing_meeting_date")

    if not data.get("year"):
        score -= 0.12
        flags.append("missing_year")

    if not case_title or "unknown case" in case_title.lower() or "unknown title" in case_title.lower():
        score -= 0.22
        flags.append("weak_case_title")

    if not agency_name:
        score -= 0.18
        flags.append("missing_agency")
    elif is_bad_agency_capture(agency_name):
        score -= 0.12
        flags.append("suspicious_agency")

    if not appeal_type:
        score -= 0.08
        flags.append("missing_appeal_type")
    elif appeal_type == "other":
        score -= 0.04
        flags.append("generic_appeal_type")

    if not decision_type:
        score -= 0.05
        flags.append("missing_decision_type")
    elif decision_type == "other":
        score -= 0.03
        flags.append("generic_decision_type")

    if not outcome or outcome == "unknown":
        score -= 0.18
        flags.append("unknown_outcome")

    if source_kind == "commission" and not file_code:
        score -= 0.08
        flags.append("missing_file_code")

    if not _has_text(text):
        score -= 0.25
        flags.append("missing_text")
    elif len(text) < 500:
        score -= 0.08
        flags.append("short_text")

    if not issues:
        score -= 0.04
        flags.append("missing_issues")

    if not arguments:
        score -= 0.03
        flags.append("missing_arguments")

    if vote == "unknown" and source_kind == "commission":
        score -= 0.02
        flags.append("unknown_vote")

    if not facts:
        score -= 0.03
        flags.append("missing_facts")

    score = round(max(0.05, min(1.0, score)), 3)

    if score >= 0.85:
        bucket = "likely_clean"
    elif score >= 0.65:
        bucket = "review"
    else:
        bucket = "needs_review"

    return {
        "score": score,
        "bucket": bucket,
        "flags": flags,
    }


def compute_data_confidence(data):
    return assess_document_confidence(data)["score"]


def confidence_bucket(score):
    if score is None:
        return "unknown"

    if score >= 0.85:
        return "likely_clean"

    if score >= 0.65:
        return "review"

    return "needs_review"
