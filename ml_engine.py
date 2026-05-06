import sqlite3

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
    print(f"[ML] {msg}")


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
    c = conn.cursor()

    rows = c.execute("""
        SELECT issues, arguments, outcome, vote, decision_type
        FROM documents
        WHERE outcome IS NOT NULL
    """).fetchall()

    conn.close()

    return rows


def build_feature_dict(issues, arguments, vote=None, decision_type=None):
    features = {}

    for issue in issues:
        features[f"issue_{issue}"] = 1

    for arg in arguments:
        features[f"argument_{arg}"] = 1

    if vote:
        features[f"vote_{vote}"] = 1

    if decision_type:
        features[f"decision_type_{decision_type}"] = 1

    return features


def train_model():
    if RandomForestClassifier is None:
        return {
            "trained": False,
            "reason": "scikit-learn is not installed."
        }

    rows = load_rows()

    X = []
    y = []

    for issues, arguments, outcome, vote, decision_type in rows:
        label = row_to_label(outcome)

        if label is None:
            continue

        X.append(build_feature_dict(
            split_csv(issues),
            split_csv(arguments),
            vote=vote,
            decision_type=decision_type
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
            "reason": "Only one outcome class exists in training data."
        }

    model = Pipeline([
        ("vectorizer", DictVectorizer(sparse=False)),
        ("classifier", RandomForestClassifier(
            n_estimators=200,
            random_state=42,
            class_weight="balanced",
            min_samples_leaf=2
        ))
    ])

    model.fit(X, y)

    log(f"Model trained on {len(X)} cases")

    return {
        "trained": True,
        "model": model,
        "training_count": len(X),
        "positive_count": int(np.sum(y)),
        "negative_count": int(len(y) - np.sum(y))
    }


def predict_case(model_bundle, issues, arguments, vote=None, decision_type=None):
    if not model_bundle.get("trained"):
        return {
            "prediction": "unknown",
            "probability_positive": 0,
            "confidence": 0,
            "reason": model_bundle.get("reason")
        }

    model = model_bundle["model"]

    features = build_feature_dict(
        issues,
        arguments,
        vote=vote,
        decision_type=decision_type
    )

    prob = float(model.predict_proba([features])[0][1])

    return {
        "prediction": "favorable_to_appellant" if prob >= 0.5 else "unfavorable_to_appellant",
        "probability_positive": round(prob, 3),
        "confidence": round(abs(prob - 0.5) * 2, 3)
    }
