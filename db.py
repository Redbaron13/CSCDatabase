import json
import os
import sqlite3
from datetime import datetime, timezone

from parser import normalize_meeting_item_key


BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "csc.db")
VOTE_DB_PATH = os.path.join(BASE_DIR, "vote.db")


def log(msg):
    print(f"[DB] {msg}")


DOCUMENT_COLUMNS = {
    "id": "INTEGER PRIMARY KEY AUTOINCREMENT",
    "year": "INTEGER",
    "meeting_date": "TEXT",
    "meeting_item": "TEXT",
    "source_kind": "TEXT",
    "decision_type": "TEXT",
    "appeal_type": "TEXT",
    "file_code": "TEXT",
    "csc_docket_number": "TEXT",
    "case_title": "TEXT",
    "agency_name": "TEXT",
    "agency_level": "TEXT",
    "appointing_authority": "TEXT",
    "alj_recommendation": "TEXT",
    "outcome": "TEXT",
    "appellant_result": "TEXT",
    "disposition_kind": "TEXT",
    "disposition_target": "TEXT",
    "disposition_reason": "TEXT",
    "remand_target": "TEXT",
    "procedural_posture": "TEXT",
    "vote": "TEXT",
    "vote_breakdown": "TEXT",
    "yes_votes": "INTEGER",
    "no_votes": "INTEGER",
    "abstain_votes": "INTEGER",
    "recuse_votes": "INTEGER",
    "issues": "TEXT",
    "arguments": "TEXT",
    "text": "TEXT",
    "url": "TEXT",
    "source_url": "TEXT",
    "zip_member": "TEXT",
    "facts": "TEXT",
    "data_confidence": "REAL",
    "topic_tags": "TEXT",
    "headnote": "TEXT",
    "embedding": "BLOB",
}


def get_conn():
    return sqlite3.connect(DB_PATH)


def get_vote_conn():
    return sqlite3.connect(VOTE_DB_PATH)


def init_vote_db():
    log(f"Initializing vote database at: {VOTE_DB_PATH}")

    conn = get_vote_conn()
    c = conn.cursor()

    c.execute("""
    CREATE TABLE IF NOT EXISTS meetings (
        meeting_date TEXT PRIMARY KEY,
        meeting_url TEXT,
        chair_name TEXT,
        chair_title TEXT,
        unanimous_default INTEGER DEFAULT 0
    )
    """)

    c.execute("""
    CREATE TABLE IF NOT EXISTS meeting_attendance (
        meeting_date TEXT NOT NULL,
        commissioner_name TEXT NOT NULL,
        role TEXT,
        status TEXT,
        source_url TEXT,
        PRIMARY KEY (meeting_date, commissioner_name)
    )
    """)

    c.execute("""
    CREATE TABLE IF NOT EXISTS meeting_items (
        meeting_date TEXT NOT NULL,
        item_key TEXT NOT NULL,
        item_code TEXT,
        section TEXT,
        item_title TEXT,
        description TEXT,
        action_text TEXT,
        vote_summary TEXT,
        vote_breakdown TEXT,
        yes_votes INTEGER,
        no_votes INTEGER,
        abstain_votes INTEGER,
        recuse_votes INTEGER,
        related_document_id INTEGER,
        related_document_url TEXT,
        related_case_title TEXT,
        related_issues TEXT,
        related_outcome TEXT,
        source_url TEXT,
        PRIMARY KEY (meeting_date, item_key)
    )
    """)

    c.execute("""
    CREATE TABLE IF NOT EXISTS commissioner_votes (
        meeting_date TEXT NOT NULL,
        item_key TEXT NOT NULL,
        item_code TEXT,
        commissioner_name TEXT NOT NULL,
        vote_value TEXT,
        inferred INTEGER DEFAULT 0,
        source_url TEXT,
        PRIMARY KEY (meeting_date, item_key, commissioner_name)
    )
    """)

    c.execute("""
    CREATE TABLE IF NOT EXISTS source_metadata (
        meta_key TEXT PRIMARY KEY,
        meta_value TEXT,
        source_url TEXT,
        updated_at TEXT
    )
    """)

    indexes = [
        ("idx_vote_attendance_meeting", "meeting_attendance", "meeting_date"),
        ("idx_vote_attendance_commissioner", "meeting_attendance", "commissioner_name"),
        ("idx_vote_items_meeting", "meeting_items", "meeting_date"),
        ("idx_vote_items_summary", "meeting_items", "vote_summary"),
        ("idx_vote_items_document", "meeting_items", "related_document_id"),
        ("idx_vote_commissioner_name", "commissioner_votes", "commissioner_name"),
        ("idx_vote_commissioner_value", "commissioner_votes", "vote_value"),
    ]

    for index_name, table_name, col_name in indexes:
        c.execute(
            f"CREATE INDEX IF NOT EXISTS {index_name} "
            f"ON {table_name}({col_name})"
        )

    conn.commit()
    conn.close()
    log("Vote database initialized successfully")


def init_db():
    log(f"Initializing database at: {DB_PATH}")

    conn = get_conn()
    c = conn.cursor()

    c.execute("""
    CREATE TABLE IF NOT EXISTS documents (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        year INTEGER,
        meeting_date TEXT,
        meeting_item TEXT,
        source_kind TEXT,
        decision_type TEXT,
        appeal_type TEXT,
        file_code TEXT,
        csc_docket_number TEXT,
        case_title TEXT,
        agency_name TEXT,
        agency_level TEXT,
        appointing_authority TEXT,
        alj_recommendation TEXT,
        outcome TEXT,
        appellant_result TEXT,
        disposition_kind TEXT,
        disposition_target TEXT,
        disposition_reason TEXT,
        remand_target TEXT,
        procedural_posture TEXT,
        vote TEXT,
        vote_breakdown TEXT,
        yes_votes INTEGER,
        no_votes INTEGER,
        abstain_votes INTEGER,
        recuse_votes INTEGER,
        issues TEXT,
        arguments TEXT,
        text TEXT,
        url TEXT,
        source_url TEXT,
        zip_member TEXT,
        facts TEXT,
        data_confidence REAL,
        topic_tags TEXT,
        headnote TEXT,
        embedding BLOB
    )
    """)

    existing = {
        row[1]
        for row in c.execute("PRAGMA table_info(documents)").fetchall()
    }

    for col, col_type in DOCUMENT_COLUMNS.items():
        if col not in existing:
            log(f"Adding missing column: {col}")
            c.execute(f"ALTER TABLE documents ADD COLUMN {col} {col_type}")

    c.execute("""
    CREATE VIRTUAL TABLE IF NOT EXISTS documents_fts
    USING fts5(text, content='documents', content_rowid='id')
    """)

    indexes = [
        ("idx_documents_url", "url"),
        ("idx_documents_source_url", "source_url"),
        ("idx_documents_title", "case_title"),
        ("idx_documents_outcome", "outcome"),
        ("idx_documents_appellant_result", "appellant_result"),
        ("idx_documents_disposition_kind", "disposition_kind"),
        ("idx_documents_procedural_posture", "procedural_posture"),
        ("idx_documents_type", "decision_type"),
        ("idx_documents_appeal_type", "appeal_type"),
        ("idx_documents_source_kind", "source_kind"),
        ("idx_documents_year", "year"),
        ("idx_documents_meeting_date", "meeting_date"),
        ("idx_documents_meeting_item", "meeting_item"),
        ("idx_documents_agency_name", "agency_name"),
        ("idx_documents_agency_level", "agency_level"),
        ("idx_documents_docket", "csc_docket_number"),
        ("idx_documents_vote", "vote"),
        ("idx_documents_data_confidence", "data_confidence"),
        ("idx_documents_topic_tags", "topic_tags"),
    ]

    for index_name, col_name in indexes:
        c.execute(
            f"CREATE INDEX IF NOT EXISTS {index_name} "
            f"ON documents({col_name})"
        )

    try:
        c.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS ux_documents_url "
            "ON documents(url)"
        )
    except sqlite3.IntegrityError:
        log("Unique URL index skipped because duplicate URLs already exist")

    conn.commit()

    try:
        c.execute("INSERT INTO documents_fts(documents_fts) VALUES ('rebuild')")
        conn.commit()
        log("FTS index rebuilt")
    except Exception as e:
        log(f"FTS rebuild skipped/error: {e}")

    conn.close()
    init_vote_db()
    log("Database initialized successfully")


def rebuild_fts():
    log("Rebuilding FTS table")

    conn = get_conn()
    c = conn.cursor()

    c.execute("DELETE FROM documents_fts")

    rows = c.execute("""
        SELECT id, text
        FROM documents
        WHERE text IS NOT NULL
    """).fetchall()

    for doc_id, text in rows:
        c.execute(
            "INSERT INTO documents_fts(rowid, text) VALUES (?, ?)",
            (doc_id, text or "")
        )

    conn.commit()
    conn.close()

    log(f"FTS rebuilt for {len(rows)} documents")


def _normalize_metadata_value(value):
    if value is None:
        return ""

    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False)

    return str(value)


def save_source_metadata(data):
    if not data:
        return

    init_vote_db()

    conn = get_vote_conn()
    c = conn.cursor()
    updated_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    source_url = data.get("source_url", "")

    for key, value in data.items():
        if key == "source_url":
            continue

        c.execute("""
        INSERT INTO source_metadata (meta_key, meta_value, source_url, updated_at)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(meta_key) DO UPDATE SET
            meta_value = excluded.meta_value,
            source_url = excluded.source_url,
            updated_at = excluded.updated_at
        """, (
            key,
            _normalize_metadata_value(value),
            source_url,
            updated_at,
        ))

    conn.commit()
    conn.close()


def _document_rows_for_meeting(meeting_date):
    conn = get_conn()
    conn.row_factory = sqlite3.Row

    rows = conn.execute("""
        SELECT
            id,
            meeting_item,
            file_code,
            url,
            case_title,
            issues,
            outcome
        FROM documents
        WHERE meeting_date = ?
        ORDER BY id DESC
    """, (meeting_date,)).fetchall()

    conn.close()

    doc_map = {}

    for row in rows:
        candidate_keys = [
            normalize_meeting_item_key(row["meeting_item"]),
            normalize_meeting_item_key(row["file_code"]),
        ]

        for item_key in candidate_keys:
            if not item_key or item_key in doc_map:
                continue

            doc_map[item_key] = row

    return doc_map


def save_minutes_payload(payload):
    if not payload:
        return

    meeting_date = payload.get("meeting_date", "").strip()

    if not meeting_date:
        log("Minutes payload skipped because meeting date is missing")
        return

    init_vote_db()

    meeting_url = payload.get("meeting_url", "")
    attendance = payload.get("attendance", [])
    items = payload.get("items", [])

    chair_row = next(
        (
            row for row in attendance
            if row.get("role") == "chairperson" and row.get("status") == "present"
        ),
        None
    )

    chair_name = chair_row.get("commissioner_name", "") if chair_row else ""
    chair_title = chair_row.get("role", "") if chair_row else ""
    doc_map = _document_rows_for_meeting(meeting_date)

    vote_conn = get_vote_conn()
    vote_cur = vote_conn.cursor()

    vote_cur.execute("""
    INSERT INTO meetings (
        meeting_date,
        meeting_url,
        chair_name,
        chair_title,
        unanimous_default
    )
    VALUES (?, ?, ?, ?, ?)
    ON CONFLICT(meeting_date) DO UPDATE SET
        meeting_url = excluded.meeting_url,
        chair_name = excluded.chair_name,
        chair_title = excluded.chair_title,
        unanimous_default = excluded.unanimous_default
    """, (
        meeting_date,
        meeting_url,
        chair_name,
        chair_title,
        1 if payload.get("unanimous_default") else 0,
    ))

    vote_cur.execute("DELETE FROM meeting_attendance WHERE meeting_date = ?", (meeting_date,))
    vote_cur.execute("DELETE FROM commissioner_votes WHERE meeting_date = ?", (meeting_date,))
    vote_cur.execute("DELETE FROM meeting_items WHERE meeting_date = ?", (meeting_date,))

    for row in attendance:
        vote_cur.execute("""
        INSERT OR REPLACE INTO meeting_attendance (
            meeting_date,
            commissioner_name,
            role,
            status,
            source_url
        )
        VALUES (?, ?, ?, ?, ?)
        """, (
            meeting_date,
            row.get("commissioner_name"),
            row.get("role"),
            row.get("status"),
            meeting_url,
        ))

    csc_conn = get_conn()
    csc_cur = csc_conn.cursor()

    for item in items:
        item_key = normalize_meeting_item_key(item.get("item_key") or item.get("item_code"))
        linked_doc = doc_map.get(item_key)
        vote_breakdown = item.get("vote_breakdown") or {}
        vote_breakdown_json = json.dumps(vote_breakdown, ensure_ascii=False)

        vote_cur.execute("""
        INSERT OR REPLACE INTO meeting_items (
            meeting_date,
            item_key,
            item_code,
            section,
            item_title,
            description,
            action_text,
            vote_summary,
            vote_breakdown,
            yes_votes,
            no_votes,
            abstain_votes,
            recuse_votes,
            related_document_id,
            related_document_url,
            related_case_title,
            related_issues,
            related_outcome,
            source_url
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            meeting_date,
            item_key,
            item.get("item_code"),
            item.get("section"),
            item.get("item_title"),
            item.get("description"),
            item.get("action_text"),
            item.get("vote_summary"),
            vote_breakdown_json,
            item.get("yes_votes"),
            item.get("no_votes"),
            item.get("abstain_votes"),
            item.get("recuse_votes"),
            linked_doc["id"] if linked_doc else None,
            linked_doc["url"] if linked_doc else None,
            linked_doc["case_title"] if linked_doc else None,
            linked_doc["issues"] if linked_doc else None,
            linked_doc["outcome"] if linked_doc else None,
            meeting_url,
        ))

        for vote in item.get("commissioner_votes", []):
            vote_cur.execute("""
            INSERT OR REPLACE INTO commissioner_votes (
                meeting_date,
                item_key,
                item_code,
                commissioner_name,
                vote_value,
                inferred,
                source_url
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (
                meeting_date,
                item_key,
                item.get("item_code"),
                vote.get("commissioner_name"),
                vote.get("vote_value"),
                1 if vote.get("inferred") else 0,
                meeting_url,
            ))

        if linked_doc:
            csc_cur.execute("""
            UPDATE documents
            SET
                vote = ?,
                vote_breakdown = ?,
                yes_votes = ?,
                no_votes = ?,
                abstain_votes = ?,
                recuse_votes = ?
            WHERE id = ?
            """, (
                item.get("vote_summary"),
                vote_breakdown_json,
                item.get("yes_votes"),
                item.get("no_votes"),
                item.get("abstain_votes"),
                item.get("recuse_votes"),
                linked_doc["id"],
            ))

    vote_conn.commit()
    csc_conn.commit()
    vote_conn.close()
    csc_conn.close()

    log(f"Saved vote data for meeting {meeting_date}: {len(items)} items")


def purge_year(year, purge_votes=True):
    init_db()

    year = int(year)
    start_date = f"{year:04d}-01-01"
    end_date = f"{year:04d}-12-31"

    conn = get_conn()
    cur = conn.cursor()
    cur.execute("DELETE FROM documents WHERE year = ?", (year,))
    conn.commit()
    conn.close()

    if purge_votes:
        vote_conn = get_vote_conn()
        vote_cur = vote_conn.cursor()
        vote_cur.execute(
            "DELETE FROM commissioner_votes WHERE meeting_date BETWEEN ? AND ?",
            (start_date, end_date)
        )
        vote_cur.execute(
            "DELETE FROM meeting_items WHERE meeting_date BETWEEN ? AND ?",
            (start_date, end_date)
        )
        vote_cur.execute(
            "DELETE FROM meeting_attendance WHERE meeting_date BETWEEN ? AND ?",
            (start_date, end_date)
        )
        vote_cur.execute(
            "DELETE FROM meetings WHERE meeting_date BETWEEN ? AND ?",
            (start_date, end_date)
        )
        vote_conn.commit()
        vote_conn.close()

    log(f"Purged year {year} from csc.db{' and vote.db' if purge_votes else ''}")


if __name__ == "__main__":
    init_db()
