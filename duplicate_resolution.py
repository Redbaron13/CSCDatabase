import argparse
import hashlib
import json
import os
import re
import shutil
import sqlite3
from dataclasses import dataclass
from datetime import datetime
from difflib import SequenceMatcher

from cli_feedback import cli_banner, cli_step, configure_cli_feedback
from db import DB_PATH, VOTE_DB_PATH
SAFE_DELETE = "safe_delete"
MANUAL_REVIEW = "manual_review"

PREFERRED_MARKERS = {
    "corrected": 30,
    "rewrite": 20,
    "revised": 15,
}

DEMERIT_MARKERS = {
    "memo": -25,
    "draft": -20,
    "redacted": -5,
}


def log(msg):
    print(f"[DUPLICATES] {msg}")


def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def get_vote_conn():
    conn = sqlite3.connect(VOTE_DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def _normalize_compare_text(text):
    normalized = (text or "").lower()
    normalized = re.sub(r"\s+", " ", normalized)
    return normalized.strip()


def _hash_text(text):
    return hashlib.sha1(text.encode("utf-8")).hexdigest() if text else ""


def _marker_flags(url):
    lowered = (url or "").lower()
    return {
        marker
        for marker in [*PREFERRED_MARKERS.keys(), *DEMERIT_MARKERS.keys()]
        if marker in lowered
    }


def _text_similarity(left, right):
    if not left or not right:
        return 0.0
    return SequenceMatcher(None, left, right).ratio()


def _candidate_score(row, normalized_text):
    score = 0
    flags = _marker_flags(row["url"])

    for marker, value in PREFERRED_MARKERS.items():
        if marker in flags:
            score += value

    for marker, value in DEMERIT_MARKERS.items():
        if marker in flags:
            score += value

    if (row["outcome"] or "").strip().lower() not in {"", "unknown"}:
        score += 10

    score += min(len(normalized_text) // 1000, 20)
    score += min((row["text_len"] or 0) // 1000, 20)
    score += row["id"] / 1000000.0
    return round(score, 3)


@dataclass
class DuplicateDecision:
    status: str
    reason: str
    keep_id: int | None
    delete_ids: list[int]


REVIEWED_GROUP_OVERRIDES = {
    "2020-03-12:A-002": DuplicateDecision(
        status=SAFE_DELETE,
        reason=(
            "Reviewed manually: the March archive carries forward the February 26 Darius Collins "
            "rewrite PDF, while the true March A-002 item is Kevin Gonzalez."
        ),
        keep_id=2424,
        delete_ids=[2423],
    ),
    "2020-04-15:B-039": DuplicateDecision(
        status=SAFE_DELETE,
        reason=(
            "Reviewed manually: the clean April 15 Karen Muzzarelli decision supersedes the oversized "
            "OCR attachment dump from 04-14-20A."
        ),
        keep_id=2918,
        delete_ids=[2917],
    ),
    "2020-04-29:B-003": DuplicateDecision(
        status=SAFE_DELETE,
        reason=(
            "Reviewed manually: the April 29 archive includes a January F.S. carryover under B-003; "
            "the true April B-003 item is James King and F.S. appears separately as B-037."
        ),
        keep_id=2933,
        delete_ids=[2932],
    ),
    "2020-10-21:B-008": DuplicateDecision(
        status=SAFE_DELETE,
        reason=(
            "Reviewed manually: the MEMO file explicitly states it is not part of the decision and not "
            "for public distribution."
        ),
        keep_id=2320,
        delete_ids=[2321],
    ),
}


def _evaluate_group(rows):
    enriched = []

    for row in rows:
        normalized_text = _normalize_compare_text(row["text"])
        enriched.append({
            **dict(row),
            "normalized_text": normalized_text,
            "text_hash": _hash_text(normalized_text),
            "markers": sorted(_marker_flags(row["url"])),
            "candidate_score": _candidate_score(row, normalized_text),
        })

    enriched.sort(key=lambda row: row["candidate_score"], reverse=True)
    keep = enriched[0]
    others = enriched[1:]

    same_title = len({(row["case_title"] or "").strip().lower() for row in enriched}) == 1
    same_appeal_type = len({(row["appeal_type"] or "").strip().lower() for row in enriched}) == 1
    same_outcome = len({(row["outcome"] or "").strip().lower() for row in enriched}) == 1
    same_hash = len({row["text_hash"] for row in enriched if row["text_hash"]}) == 1
    memo_present = any("memo" in row["markers"] for row in enriched)

    min_similarity = 1.0
    for row in others:
        min_similarity = min(
            min_similarity,
            _text_similarity(keep["normalized_text"], row["normalized_text"]),
        )

    has_quality_marker = any(
        any(marker in row["markers"] for marker in {"corrected", "rewrite", "revised"})
        for row in enriched
    )

    if same_hash:
        return enriched, DuplicateDecision(
            status=SAFE_DELETE,
            reason="Duplicate rows have identical normalized text.",
            keep_id=keep["id"],
            delete_ids=[row["id"] for row in others],
        )

    if same_title and same_appeal_type and same_outcome and min_similarity >= 0.995 and not memo_present:
        return enriched, DuplicateDecision(
            status=SAFE_DELETE,
            reason="Duplicate rows have matching metadata and near-identical text.",
            keep_id=keep["id"],
            delete_ids=[row["id"] for row in others],
        )

    if same_title and same_appeal_type and same_outcome and min_similarity >= 0.985 and has_quality_marker and not memo_present:
        return enriched, DuplicateDecision(
            status=SAFE_DELETE,
            reason="A corrected/rewrite copy appears to supersede a near-identical duplicate.",
            keep_id=keep["id"],
            delete_ids=[row["id"] for row in others],
        )

    return enriched, DuplicateDecision(
        status=MANUAL_REVIEW,
        reason="Rows conflict on metadata or differ too much to delete safely.",
        keep_id=keep["id"],
        delete_ids=[],
    )


def build_duplicate_report(group_key=None):
    conn = get_conn()
    params = []
    where = """
    WHERE meeting_date IS NOT NULL
      AND trim(meeting_date) != ''
      AND file_code IS NOT NULL
      AND trim(file_code) != ''
    """

    if group_key:
        meeting_date, file_code = group_key.split(":", 1)
        where += " AND meeting_date = ? AND file_code = ?"
        params.extend([meeting_date, file_code])

    groups = conn.execute(
        f"""
        SELECT meeting_date, file_code, COUNT(*) AS row_count
        FROM documents
        {where}
        GROUP BY meeting_date, file_code
        HAVING COUNT(*) > 1
        ORDER BY meeting_date, file_code
        """,
        params,
    ).fetchall()

    report = []

    for group in groups:
        rows = conn.execute(
            """
            SELECT
                id,
                meeting_date,
                file_code,
                decision_type,
                appeal_type,
                case_title,
                agency_name,
                outcome,
                issues,
                url,
                text,
                LENGTH(text) AS text_len
            FROM documents
            WHERE meeting_date = ? AND file_code = ?
            ORDER BY id
            """,
            (group["meeting_date"], group["file_code"]),
        ).fetchall()

        enriched, decision = _evaluate_group(rows)
        override = REVIEWED_GROUP_OVERRIDES.get(f"{group['meeting_date']}:{group['file_code']}")

        if override:
            decision = override

        report.append({
            "group_key": f"{group['meeting_date']}:{group['file_code']}",
            "meeting_date": group["meeting_date"],
            "file_code": group["file_code"],
            "row_count": group["row_count"],
            "status": decision.status,
            "reason": decision.reason,
            "keep_id": decision.keep_id,
            "delete_ids": decision.delete_ids,
            "rows": [
                {
                    "id": row["id"],
                    "decision_type": row["decision_type"],
                    "appeal_type": row["appeal_type"],
                    "case_title": row["case_title"],
                    "agency_name": row["agency_name"],
                    "outcome": row["outcome"],
                    "issues": row["issues"],
                    "text_len": row["text_len"],
                    "markers": row["markers"],
                    "candidate_score": row["candidate_score"],
                    "url": row["url"],
                }
                for row in enriched
            ],
        })

    conn.close()
    return report


def _backup_database(path):
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup_path = f"{path}.backup-before-duplicate-resolution-{timestamp}"
    shutil.copy2(path, backup_path)
    return backup_path


def apply_safe_duplicate_deletions(group_key=None, dry_run=False):
    report = build_duplicate_report(group_key=group_key)
    safe_groups = [group for group in report if group["status"] == SAFE_DELETE and group["delete_ids"]]

    if not safe_groups:
        return {
            "safe_groups": 0,
            "deleted_documents": 0,
            "dry_run": dry_run,
            "db_backup": None,
            "vote_backup": None,
        }

    if dry_run:
        return {
            "safe_groups": len(safe_groups),
            "deleted_documents": sum(len(group["delete_ids"]) for group in safe_groups),
            "dry_run": True,
            "db_backup": None,
            "vote_backup": None,
        }

    db_backup = _backup_database(DB_PATH)
    vote_backup = _backup_database(VOTE_DB_PATH) if os.path.exists(VOTE_DB_PATH) else None

    conn = get_conn()
    vote_conn = get_vote_conn() if os.path.exists(VOTE_DB_PATH) else None

    try:
        cur = conn.cursor()
        vote_cur = vote_conn.cursor() if vote_conn else None

        for group in safe_groups:
            keep_row = next(row for row in group["rows"] if row["id"] == group["keep_id"])

            if vote_cur:
                for delete_id in group["delete_ids"]:
                    vote_cur.execute(
                        """
                        UPDATE meeting_items
                        SET
                            related_document_id = ?,
                            related_document_url = ?,
                            related_case_title = ?,
                            related_issues = ?,
                            related_outcome = ?
                        WHERE related_document_id = ?
                        """,
                        (
                            keep_row["id"],
                            keep_row["url"],
                            keep_row["case_title"],
                            keep_row["issues"],
                            keep_row["outcome"],
                            delete_id,
                        ),
                    )

            for delete_id in group["delete_ids"]:
                cur.execute("DELETE FROM documents_fts WHERE rowid = ?", (delete_id,))
                cur.execute("DELETE FROM documents WHERE id = ?", (delete_id,))

        conn.commit()
        if vote_conn:
            vote_conn.commit()
    finally:
        conn.close()
        if vote_conn:
            vote_conn.close()

    return {
        "safe_groups": len(safe_groups),
        "deleted_documents": sum(len(group["delete_ids"]) for group in safe_groups),
        "dry_run": False,
        "db_backup": db_backup,
        "vote_backup": vote_backup,
    }


def print_duplicate_report(report):
    print("\n=== DUPLICATE REVIEW ===\n")

    if not report:
        print("No duplicate groups found.")
        return

    safe_groups = sum(1 for group in report if group["status"] == SAFE_DELETE)
    manual_groups = sum(1 for group in report if group["status"] == MANUAL_REVIEW)
    print(f"Groups: {len(report)} | safe_delete: {safe_groups} | manual_review: {manual_groups}\n")

    for group in report:
        print(
            f"{group['group_key']} | {group['status']} | keep={group['keep_id']} | "
            f"delete={group['delete_ids']} | {group['reason']}"
        )
        for row in group["rows"]:
            marker_text = ",".join(row["markers"]) if row["markers"] else "-"
            print(
                f"  - id={row['id']} score={row['candidate_score']} "
                f"type={row['appeal_type']} outcome={row['outcome']} "
                f"text_len={row['text_len']} markers={marker_text}"
            )
            print(f"    {row['case_title']}")
            print(f"    {row['url']}")
        print("")


def main():
    parser = argparse.ArgumentParser(
        description="Review and safely resolve duplicate meeting/file-code document groups."
    )
    parser.add_argument(
        "mode",
        nargs="?",
        default="review",
        choices=["review", "delete"],
        help="Use 'review' to inspect duplicate groups or 'delete' to apply only safe deletions.",
    )
    parser.add_argument(
        "--group",
        help="Optional group key in meeting_date:file_code format, for example 2021-09-01:B-055",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print the duplicate report as JSON.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="When mode=delete, report what would be deleted without changing the database.",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Print step-by-step CLI progress and configuration details.",
    )
    args = parser.parse_args()

    configure_cli_feedback(args.verbose)
    cli_banner("CSC duplicate resolution", args)

    with cli_step("Build duplicate report"):
        report = build_duplicate_report(group_key=args.group)

    if args.mode == "review":
        if args.json:
            print(json.dumps(report, indent=2))
        else:
            print_duplicate_report(report)
        return

    with cli_step("Apply safe duplicate deletions"):
        result = apply_safe_duplicate_deletions(group_key=args.group, dry_run=args.dry_run)
        print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
