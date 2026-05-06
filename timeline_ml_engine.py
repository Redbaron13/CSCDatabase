import ast
import json
import sqlite3
from functools import lru_cache

import numpy as np

from db import DB_PATH

try:
    from sklearn.ensemble import RandomForestClassifier
    from sklearn.feature_extraction import DictVectorizer
    from sklearn.pipeline import Pipeline
except Exception:
    RandomForestClassifier = None
    DictVectorizer = None
    Pipeline = None


POSITIVE_OUTCOMES = {"granted", "reversed", "modified", "oal_referral", "remanded"}
NEGATIVE_OUTCOMES = {"denied", "affirmed", "dismissed"}


def log(msg):
    print(f"[TIMELINE-ML] {msg}")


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


def split_csv(value):
    if not value:
        return []
    return [x.strip() for x in value.split(",") if x and x.strip()]


def row_to_label(outcome):
    if outcome in POSITIVE_OUTCOMES:
        return 1
    if outcome in NEGATIVE_OUTCOMES:
        return 0
    return None


def load_rows():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    c = conn.cursor()

    rows = c.execute("""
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
            agency_level,
            url
        FROM documents
        WHERE outcome IS NOT NULL
    """).fetchall()

    conn.close()

    return rows


def facts_to_features(facts):
    timeline_features = facts.get("timeline_features", {}) or {}
    event_dates = facts.get("event_dates", []) or []

    event_counts = {}

    for event in event_dates:
        label = event.get("event", "unknown")
        event_counts[label] = event_counts.get(label, 0) + 1

    features = {
        "fact_wtp": int(bool(facts.get("wtp"))),
        "fact_extension": int(bool(facts.get("extension"))),
        "fact_extension_requested": int(bool(facts.get("extension_requested"))),
        "fact_timeliness_issue": int(bool(facts.get("timeliness_issue"))),
        "fact_extension_outcome_granted": int(facts.get("extension_outcome") == "granted"),
        "fact_extension_outcome_denied": int(facts.get("extension_outcome") == "denied"),
        "date_count": len(facts.get("dates", []) or []),
        "event_count": len(event_dates),
        "has_submission": int(bool(timeline_features.get("has_submission"))),
        "has_deadline": int(bool(timeline_features.get("has_deadline"))),
        "has_approval": int(bool(timeline_features.get("has_approval"))),
        "has_denial": int(bool(timeline_features.get("has_denial"))),
        "has_extension_request": int(bool(timeline_features.get("has_extension_request"))),
        "has_wtp_start": int(bool(timeline_features.get("has_wtp_start"))),
        "has_wtp_end": int(bool(timeline_features.get("has_wtp_end")))
    }

    delta = timeline_features.get("days_submission_after_deadline")

    if isinstance(delta, (int, float)):
        features["has_days_after_deadline"] = 1
        features["days_submission_after_deadline"] = max(min(delta, 365), -365)
        features["submission_after_deadline"] = int(delta > 0)
    else:
        features["has_days_after_deadline"] = 0
        features["days_submission_after_deadline"] = 0
        features["submission_after_deadline"] = 0

    for event, count in event_counts.items():
        features[f"event_{event}"] = count

    for keyword in facts.get("keywords", []) or []:
        features[f"keyword_{keyword}"] = 1

    return features


def build_feature_dict(
    issues,
    arguments,
    facts,
    vote=None,
    decision_type=None,
    appeal_type=None,
    agency_level=None,
):
    features = {}

    for issue in issues:
        features[f"issue_{issue}"] = 1

    for arg in arguments:
        features[f"argument_{arg}"] = 1

    if vote:
        features[f"vote_{vote}"] = 1

    if decision_type:
        features[f"decision_type_{decision_type}"] = 1

    if appeal_type:
        features[f"appeal_type_{appeal_type}"] = 1

    if agency_level:
        features[f"agency_level_{agency_level}"] = 1

    features.update(facts_to_features(facts or {}))

    return features


@lru_cache(maxsize=1)
def train_timeline_model():
    if RandomForestClassifier is None:
        return {
            "trained": False,
            "reason": "scikit-learn is not installed."
        }

    rows = load_rows()

    X = []
    y = []

    for row in rows:
        label = row_to_label(row["outcome"])

        if label is None:
            continue

        facts = parse_facts(row["facts"])

        X.append(build_feature_dict(
            split_csv(row["issues"]),
            split_csv(row["arguments"]),
            facts,
            vote=row["vote"],
            decision_type=row["decision_type"],
            appeal_type=row["appeal_type"],
            agency_level=row["agency_level"],
        ))

        y.append(label)

    if len(X) < 10:
        return {
            "trained": False,
            "reason": f"Not enough labeled cases. Found {len(X)}."
        }

    if len(set(y)) < 2:
        return {
            "trained": False,
            "reason": "Training data only has one outcome class."
        }

    model = Pipeline([
        ("vectorizer", DictVectorizer(sparse=False)),
        ("classifier", RandomForestClassifier(
            n_estimators=250,
            random_state=42,
            class_weight="balanced",
            min_samples_leaf=2
        ))
    ])

    model.fit(X, y)

    return {
        "trained": True,
        "model": model,
        "training_count": len(X),
        "positive_count": int(np.sum(y)),
        "negative_count": int(len(y) - np.sum(y))
    }


def predict_timeline_outcome(
    issues,
    arguments,
    facts=None,
    vote=None,
    decision_type=None,
    appeal_type=None,
    agency_level=None,
):
    bundle = train_timeline_model()

    if not bundle.get("trained"):
        return {
            "prediction": "unknown",
            "probability_positive": 0,
            "confidence": 0,
            "reason": bundle.get("reason")
        }

    features = build_feature_dict(
        issues,
        arguments,
        facts or {},
        vote=vote,
        decision_type=decision_type,
        appeal_type=appeal_type,
        agency_level=agency_level,
    )

    prob = float(bundle["model"].predict_proba([features])[0][1])

    return {
        "prediction": "favorable_to_appellant" if prob >= 0.5 else "unfavorable_to_appellant",
        "probability_positive": round(prob, 3),
        "confidence": round(abs(prob - 0.5) * 2, 3),
        "training_count": bundle["training_count"],
        "positive_count": bundle["positive_count"],
        "negative_count": bundle["negative_count"]
    }


def optimize_arguments(
    issues,
    current_arguments=None,
    facts=None,
    vote=None,
    decision_type=None,
    appeal_type=None,
    agency_level=None,
):
    current_arguments = current_arguments or []
    facts = facts or {}

    candidate_arguments = [
        "arbitrary_capricious",
        "procedural_failure",
        "burden_issue",
        "wtp_argument",
        "extension_issue",
        "bad_faith"
    ]

    base = predict_timeline_outcome(
        issues,
        current_arguments,
        facts=facts,
        vote=vote,
        decision_type=decision_type,
        appeal_type=appeal_type,
        agency_level=agency_level,
    )

    if base["prediction"] == "unknown":
        return {
            "base": base,
            "recommendations": []
        }

    base_prob = base["probability_positive"]
    recommendations = []

    for arg in candidate_arguments:
        if arg in current_arguments:
            continue

        test_args = sorted(set(current_arguments + [arg]))

        result = predict_timeline_outcome(
            issues,
            test_args,
            facts=facts,
            vote=vote,
            decision_type=decision_type,
            appeal_type=appeal_type,
            agency_level=agency_level,
        )

        recommendations.append({
            "add_argument": arg,
            "new_probability_positive": result["probability_positive"],
            "delta": round(result["probability_positive"] - base_prob, 3),
            "prediction": result["prediction"]
        })

    for i, arg1 in enumerate(candidate_arguments):
        for arg2 in candidate_arguments[i + 1:]:
            if arg1 in current_arguments or arg2 in current_arguments:
                continue

            test_args = sorted(set(current_arguments + [arg1, arg2]))

            result = predict_timeline_outcome(
                issues,
                test_args,
                facts=facts,
                vote=vote,
                decision_type=decision_type,
                appeal_type=appeal_type,
                agency_level=agency_level,
            )

            recommendations.append({
                "add_argument": f"{arg1} + {arg2}",
                "new_probability_positive": result["probability_positive"],
                "delta": round(result["probability_positive"] - base_prob, 3),
                "prediction": result["prediction"]
            })

    recommendations = sorted(recommendations, key=lambda x: x["delta"], reverse=True)

    return {
        "base": base,
        "recommendations": recommendations[:10]
    }


def predict_existing_case(case_id):
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    c = conn.cursor()

    row = c.execute("""
        SELECT
            id,
            case_title,
            issues,
            arguments,
            facts,
            vote,
            decision_type,
            appeal_type,
            agency_level,
            outcome,
            url
        FROM documents
        WHERE id = ?
    """, (case_id,)).fetchone()

    conn.close()

    if not row:
        return {
            "error": f"No case found with id {case_id}"
        }

    facts = parse_facts(row["facts"])

    prediction = predict_timeline_outcome(
        split_csv(row["issues"]),
        split_csv(row["arguments"]),
        facts=facts,
        vote=row["vote"],
        decision_type=row["decision_type"],
        appeal_type=row["appeal_type"],
        agency_level=row["agency_level"],
    )

    return {
        "case_id": row["id"],
        "title": row["case_title"],
        "actual_outcome": row["outcome"],
        "url": row["url"],
        "prediction": prediction
    }
