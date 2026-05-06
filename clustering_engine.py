from collections import defaultdict

from similarity_engine import find_similar_cases


POSITIVE_OUTCOMES = {"granted", "reversed", "modified", "oal_referral"}


def log(msg):
    print(f"[CLUSTER] {msg}")


def build_clusters(seed_case_id, threshold=0.55, top_n=75):
    similar = find_similar_cases(seed_case_id, top_n=top_n)

    cluster = [
        item for item in similar
        if item["score"] >= threshold
    ]

    log(f"Cluster size for case {seed_case_id}: {len(cluster)}")
    return cluster


def analyze_cluster(cluster):
    argument_stats = defaultdict(lambda: {"count": 0, "wins": 0})
    issue_stats = defaultdict(int)
    outcome_stats = defaultdict(int)
    vote_stats = defaultdict(int)
    appeal_type_stats = defaultdict(int)
    agency_level_stats = defaultdict(int)
    topic_stats = defaultdict(int)

    for item in cluster:
        case = item["case"]
        outcome = case.get("outcome")
        outcome_stats[outcome or "unknown"] += 1
        vote_stats[case.get("vote") or "unknown"] += 1
        appeal_type_stats[case.get("appeal_type") or "unknown"] += 1
        agency_level_stats[case.get("agency_level") or "unknown"] += 1

        for arg in case.get("arguments", []):
            argument_stats[arg]["count"] += 1
            if outcome in POSITIVE_OUTCOMES:
                argument_stats[arg]["wins"] += 1

        for issue in case.get("issues", []):
            issue_stats[issue] += 1

        for topic in case.get("topic_tags", []):
            topic_stats[topic] += 1

    argument_results = []

    for arg, values in argument_stats.items():
        total = values["count"]
        wins = values["wins"]
        win_rate = wins / total if total else 0

        argument_results.append({
            "argument": arg,
            "count": total,
            "wins": wins,
            "win_rate": round(win_rate, 3)
        })

    argument_results = sorted(
        argument_results,
        key=lambda x: (x["win_rate"], x["count"]),
        reverse=True
    )

    return {
        "arguments": argument_results,
        "issues": dict(issue_stats),
        "outcomes": dict(outcome_stats),
        "votes": dict(vote_stats),
        "appeal_types": dict(appeal_type_stats),
        "agency_levels": dict(agency_level_stats),
        "topics": dict(topic_stats),
    }
