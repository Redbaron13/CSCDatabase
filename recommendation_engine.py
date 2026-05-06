from clustering_engine import analyze_cluster, build_clusters


def log(msg):
    print(f"[RECOMMENDER] {msg}")


def recommend_arguments(case_id, threshold=0.55):
    cluster = build_clusters(case_id, threshold=threshold)

    if not cluster:
        return {
            "cluster_size": 0,
            "recommendations": [],
            "analysis": {},
            "reason": "No similar cluster found."
        }

    analysis = analyze_cluster(cluster)

    recommendations = []

    for arg in analysis.get("arguments", []):
        if arg["count"] >= 2 and arg["win_rate"] >= 0.4:
            recommendations.append(arg)

    log(f"Recommendations for case {case_id}: {recommendations}")

    return {
        "cluster_size": len(cluster),
        "recommendations": recommendations,
        "analysis": analysis
    }