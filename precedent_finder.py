import sqlite3

from db import DB_PATH


def log(msg):
    print(f"[PRECEDENT] {msg}")


def search_precedents(
    query,
    limit=50,
    decision_type=None,
    appeal_type=None,
    outcome=None,
    source_kind=None,
    agency_level=None,
    agency_name=None,
    issue=None,
    argument=None,
    vote=None,
    year_min=None,
    year_max=None,
    exclude_terms=None
):
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    c = conn.cursor()

    sql = """
    SELECT
        d.id,
        d.case_title,
        d.agency_name,
        d.agency_level,
        d.appointing_authority,
        d.decision_type,
        d.appeal_type,
        d.source_kind,
        d.outcome,
        d.vote,
        d.issues,
        d.arguments,
        d.year,
        d.meeting_date,
        d.url,
        bm25(documents_fts) AS score
    FROM documents_fts
    JOIN documents d ON documents_fts.rowid = d.id
    WHERE documents_fts MATCH ?
    """

    params = [query]

    if decision_type:
        sql += " AND d.decision_type = ?"
        params.append(decision_type)

    if appeal_type:
        sql += " AND d.appeal_type = ?"
        params.append(appeal_type)

    if outcome:
        sql += " AND d.outcome = ?"
        params.append(outcome)

    if source_kind:
        sql += " AND d.source_kind = ?"
        params.append(source_kind)

    if agency_level:
        sql += " AND d.agency_level = ?"
        params.append(agency_level)

    if agency_name:
        sql += " AND d.agency_name LIKE ?"
        params.append(f"%{agency_name}%")

    if issue:
        sql += " AND d.issues LIKE ?"
        params.append(f"%{issue}%")

    if argument:
        sql += " AND d.arguments LIKE ?"
        params.append(f"%{argument}%")

    if vote:
        sql += " AND d.vote = ?"
        params.append(vote)

    if year_min is not None:
        sql += " AND d.year >= ?"
        params.append(year_min)

    if year_max is not None:
        sql += " AND d.year <= ?"
        params.append(year_max)

    if exclude_terms:
        for term in exclude_terms:
            term = term.strip()
            if term:
                sql += " AND d.text NOT LIKE ?"
                params.append(f"%{term}%")

    sql += " ORDER BY score LIMIT ?"
    params.append(limit)

    rows = c.execute(sql, params).fetchall()
    conn.close()

    return [dict(r) for r in rows]


def print_precedents(query, limit=20):
    rows = search_precedents(query, limit=limit)

    print("\n=== PRECEDENT RESULTS ===\n")

    for r in rows:
        print(f"#{r['id']} {r['case_title']}")
        print(f"Agency: {r['agency_name']} ({r['agency_level']})")
        print(f"Appeal Type: {r['appeal_type']}")
        print(f"Outcome: {r['outcome']} | Vote: {r['vote']} | Type: {r['decision_type']}")
        print(f"Issues: {r['issues']}")
        print(f"Arguments: {r['arguments']}")
        print(f"URL: {r['url']}")
        print("-" * 80)