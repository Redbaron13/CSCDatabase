import sqlite3

from db import DB_PATH


POSITIVE_OUTCOMES = {"granted", "reversed", "modified", "oal_referral", "remanded"}


def log(msg):
    print(f"[PREDICT] {msg}")


def split_csv(value):
    if not value:
        return []
    return [x.strip() for x in value.split(",") if x and x.strip()]


def load_cases():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()

    rows = c.execute("""
        SELECT issues, arguments, outcome
        FROM documents
        WHERE outcome IS NOT NULL
    """).fetchall()

    conn.close()

    return [
        {
            "issues": split_csv(issues),
            "arguments": split_csv(arguments),
            "outcome": outcome
        }
        for issues, arguments, outcome in rows
    ]


def predict_outcome(input_issues, input_arguments):
    cases = load_cases()

    score = 0
    total = 0

    for case in cases:
        issue_overlap = len(set(input_issues) & set(case["issues"]))
        arg_overlap = len(set(input_arguments) & set(case["arguments"]))

        similarity = issue_overlap + arg_overlap

        if similarity == 0:
            continue

        total += similarity

        if case["outcome"] in POSITIVE_OUTCOMES:
            score += similarity

    if total == 0:
        return {
            "prediction": "unknown",
            "confidence": 0,
            "probability_positive": 0
        }

    probability = score / total

    return {
        "prediction": "favorable_to_appellant" if probability >= 0.5 else "unfavorable_to_appellant",
        "confidence": round(abs(probability - 0.5) * 2, 3),
        "probability_positive": round(probability, 3)
    }
