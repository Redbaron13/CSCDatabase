import sqlite3
from collections import defaultdict

from db import DB_PATH

POSITIVE_OUTCOMES = {"granted", "reversed", "modified", "oal_referral", "remanded"}


def log(msg):
    print(f"[ANALYSIS] {msg}")


def get_conn():
    return sqlite3.connect(DB_PATH)


def argument_success():
    conn = get_conn()

    try:
        rows = conn.execute(
            """
            SELECT arguments, outcome
            FROM documents
            WHERE arguments IS NOT NULL AND arguments != ''
            """
        ).fetchall()
    finally:
        conn.close()

    stats = defaultdict(lambda: {"total": 0, "wins": 0})

    for args, outcome in rows:
        for argument in (args or "").split(","):
            argument = argument.strip()
            if not argument:
                continue

            stats[argument]["total"] += 1

            if outcome in POSITIVE_OUTCOMES:
                stats[argument]["wins"] += 1

    results = []

    for argument, values in stats.items():
        total = values["total"]
        wins = values["wins"]
        win_rate = wins / total if total else 0

        results.append({
            "argument": argument,
            "total": total,
            "wins": wins,
            "win_rate": round(win_rate, 3)
        })

    results.sort(key=lambda item: (-item["win_rate"], -item["total"], item["argument"]))
    log(f"Computed argument success for {len(results)} arguments")
    return results


def argument_by_issue():
    conn = get_conn()

    try:
        rows = conn.execute(
            """
            SELECT arguments, issues, outcome
            FROM documents
            WHERE arguments IS NOT NULL
              AND arguments != ''
              AND issues IS NOT NULL
              AND issues != ''
            """
        ).fetchall()
    finally:
        conn.close()

    stats = defaultdict(lambda: defaultdict(lambda: {"total": 0, "wins": 0}))

    for args, issues, outcome in rows:
        argument_list = [value.strip() for value in (args or "").split(",") if value.strip()]
        issue_list = [value.strip() for value in (issues or "").split(",") if value.strip()]

        for issue in issue_list:
            for argument in argument_list:
                stats[issue][argument]["total"] += 1

                if outcome in POSITIVE_OUTCOMES:
                    stats[issue][argument]["wins"] += 1

    results = []

    for issue, argument_data in stats.items():
        for argument, values in argument_data.items():
            total = values["total"]
            wins = values["wins"]
            win_rate = wins / total if total else 0

            results.append({
                "issue": issue,
                "argument": argument,
                "total": total,
                "wins": wins,
                "win_rate": round(win_rate, 3)
            })

    results.sort(
        key=lambda item: (-item["win_rate"], -item["total"], item["issue"], item["argument"])
    )
    log(f"Computed issue/argument pairs: {len(results)}")
    return results
