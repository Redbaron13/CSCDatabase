import argparse
import json
import sqlite3

from cli_feedback import cli_banner, cli_step, configure_cli_feedback
from data_quality import compute_data_confidence
from db import get_conn, get_vote_conn, init_db, rebuild_fts
from document_pipeline import build_document_fields
from parser import extract_alj_recommendation, normalize_meeting_item_key
from scraper import classify_source_kind, extract_document_meeting_date, extract_document_year


def log(msg):
    print(f"[BACKFILL] {msg}")


TRACKED_COLUMNS = [
    "year",
    "meeting_date",
    "decision_type",
    "appeal_type",
    "file_code",
    "meeting_item",
    "source_kind",
    "case_title",
    "csc_docket_number",
    "issues",
    "arguments",
    "outcome",
    "appellant_result",
    "disposition_kind",
    "disposition_target",
    "disposition_reason",
    "remand_target",
    "procedural_posture",
    "vote",
    "vote_breakdown",
    "yes_votes",
    "no_votes",
    "abstain_votes",
    "recuse_votes",
    "agency_name",
    "agency_level",
    "appointing_authority",
    "alj_recommendation",
    "facts",
    "data_confidence",
    "topic_tags",
    "headnote",
]


def _needs_attention(row):
    return any([
        not (row["agency_name"] or "").strip(),
        not (row["meeting_date"] or "").strip(),
        (row["outcome"] or "").strip().lower() == "unknown",
        "unknown case" in (row["case_title"] or "").lower(),
        "unknown title" in (row["case_title"] or "").lower(),
    ])


def _row_state(row):
    return {
        "year": row["year"],
        "meeting_date": row["meeting_date"],
        "decision_type": row["decision_type"],
        "appeal_type": row["appeal_type"],
        "file_code": row["file_code"],
        "meeting_item": row["meeting_item"],
        "source_kind": row["source_kind"],
        "case_title": row["case_title"],
        "csc_docket_number": row["csc_docket_number"],
        "issues": row["issues"],
        "arguments": row["arguments"],
        "outcome": row["outcome"],
        "appellant_result": row["appellant_result"],
        "disposition_kind": row["disposition_kind"],
        "disposition_target": row["disposition_target"],
        "disposition_reason": row["disposition_reason"],
        "remand_target": row["remand_target"],
        "procedural_posture": row["procedural_posture"],
        "vote": row["vote"],
        "vote_breakdown": row["vote_breakdown"],
        "yes_votes": row["yes_votes"],
        "no_votes": row["no_votes"],
        "abstain_votes": row["abstain_votes"],
        "recuse_votes": row["recuse_votes"],
        "agency_name": row["agency_name"],
        "agency_level": row["agency_level"],
        "appointing_authority": row["appointing_authority"],
        "alj_recommendation": row["alj_recommendation"],
        "facts": row["facts"],
        "data_confidence": row["data_confidence"],
        "topic_tags": row["topic_tags"],
        "headnote": row["headnote"],
    }


def _normalize_updated_state(row, parsed_fields, vote_fields, fallback_alj_recommendation=""):
    meeting_date = extract_document_meeting_date(
        url=row["url"],
        source_url=row["source_url"],
        zip_member=row["zip_member"],
        text=row["text"],
    ) or row["meeting_date"]

    year = extract_document_year(
        url=row["url"],
        source_url=row["source_url"],
        zip_member=row["zip_member"],
        meeting_date=meeting_date,
        text=row["text"],
    )

    updated = {
        "year": year if year is not None else row["year"],
        "meeting_date": meeting_date,
        "decision_type": parsed_fields.get("decision_type"),
        "appeal_type": parsed_fields.get("appeal_type"),
        "file_code": parsed_fields.get("file_code"),
        "meeting_item": parsed_fields.get("file_code"),
        "source_kind": classify_source_kind(row["source_url"] or row["url"], default=row["source_kind"] or "commission"),
        "case_title": parsed_fields.get("case_title"),
        "csc_docket_number": parsed_fields.get("csc_docket_number"),
        "issues": parsed_fields.get("issues"),
        "arguments": parsed_fields.get("arguments"),
        "outcome": parsed_fields.get("outcome"),
        "appellant_result": parsed_fields.get("appellant_result"),
        "disposition_kind": parsed_fields.get("disposition_kind"),
        "disposition_target": parsed_fields.get("disposition_target"),
        "disposition_reason": parsed_fields.get("disposition_reason"),
        "remand_target": parsed_fields.get("remand_target"),
        "procedural_posture": parsed_fields.get("procedural_posture"),
        "vote": vote_fields["vote"],
        "vote_breakdown": vote_fields["vote_breakdown"],
        "yes_votes": vote_fields["yes_votes"],
        "no_votes": vote_fields["no_votes"],
        "abstain_votes": vote_fields["abstain_votes"],
        "recuse_votes": vote_fields["recuse_votes"],
        "agency_name": parsed_fields.get("agency_name"),
        "agency_level": parsed_fields.get("agency_level"),
        "appointing_authority": parsed_fields.get("appointing_authority"),
        "alj_recommendation": (
            parsed_fields.get("alj_recommendation")
            or fallback_alj_recommendation
        ),
        "facts": json.dumps(parsed_fields.get("facts", {}), ensure_ascii=False),
        "topic_tags": parsed_fields.get("topic_tags"),
        "headnote": parsed_fields.get("headnote"),
    }

    updated["data_confidence"] = compute_data_confidence({
        **updated,
        "text": row["text"],
        "url": row["url"],
        "source_url": row["source_url"],
        "zip_member": row["zip_member"],
        "facts": parsed_fields.get("facts", {}),
    })

    return updated


def _build_vote_link_state(doc_id, row, updated_state):
    return {
        "related_document_id": doc_id,
        "related_document_url": row["url"],
        "related_case_title": updated_state["case_title"],
        "related_issues": updated_state["issues"],
        "related_outcome": updated_state["outcome"],
    }


def _update_vote_link_row(vote_cur, doc_id, meeting_date, item_key, desired_state):
    if meeting_date and item_key:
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
               OR (meeting_date = ? AND item_key = ?)
            """,
            (
                desired_state["related_document_id"],
                desired_state["related_document_url"],
                desired_state["related_case_title"],
                desired_state["related_issues"],
                desired_state["related_outcome"],
                doc_id,
                meeting_date,
                item_key,
            ),
        )
        return

    vote_cur.execute(
        """
        UPDATE meeting_items
        SET
            related_document_url = ?,
            related_case_title = ?,
            related_issues = ?,
            related_outcome = ?
        WHERE related_document_id = ?
        """,
        (
            desired_state["related_document_url"],
            desired_state["related_case_title"],
            desired_state["related_issues"],
            desired_state["related_outcome"],
            doc_id,
        ),
    )


def backfill_documents(years=None, missing_only=False, dry_run=False, limit=None, rebuild_search_index=True):
    init_db()

    conn = get_conn()
    conn.row_factory = sqlite3.Row
    c = conn.cursor()
    vote_conn = get_vote_conn()
    vote_cur = vote_conn.cursor()

    where = "WHERE text IS NOT NULL"
    params = []

    if years:
        placeholders = ",".join("?" for _ in years)
        where += f" AND year IN ({placeholders})"
        params.extend(int(year) for year in years)

    if limit:
        limit_clause = f" LIMIT {int(limit)}"
    else:
        limit_clause = ""

    rows = c.execute(f"""
        SELECT
            id,
            text,
            url,
            source_url,
            zip_member,
            year,
            meeting_date,
            meeting_item,
            source_kind,
            file_code,
            case_title,
            decision_type,
            appeal_type,
            csc_docket_number,
            issues,
            arguments,
            outcome,
            appellant_result,
            disposition_kind,
            disposition_target,
            disposition_reason,
            remand_target,
            procedural_posture,
            vote,
            vote_breakdown,
            yes_votes,
            no_votes,
            abstain_votes,
            recuse_votes,
            agency_name,
            agency_level,
            appointing_authority,
            alj_recommendation,
            facts,
            data_confidence,
            topic_tags,
            headnote
        FROM documents
        {where}
        ORDER BY meeting_date DESC, id DESC
        {limit_clause}
    """, params).fetchall()

    log(f"Rows to backfill: {len(rows)}")

    updated = 0
    vote_link_updates = 0
    unchanged = 0
    skipped = 0
    failed = 0
    changed_samples = []

    for row in rows:
        if missing_only and not _needs_attention(row):
            skipped += 1
            continue

        doc_id = row["id"]
        text = row["text"]
        url = row["url"]
        meeting_date = row["meeting_date"]

        try:
            parsed_fields = build_document_fields(
                text,
                url,
                source_kind=row["source_kind"] or classify_source_kind(row["source_url"] or row["url"]),
            )
            item_key = normalize_meeting_item_key(parsed_fields.get("file_code") or row["file_code"])

            vote_fields = {
                "vote": parsed_fields.get("vote"),
                "vote_breakdown": row["vote_breakdown"],
                "yes_votes": row["yes_votes"],
                "no_votes": row["no_votes"],
                "abstain_votes": row["abstain_votes"],
                "recuse_votes": row["recuse_votes"],
            }

            vote_row = None
            current_vote_link_state = None

            if meeting_date and item_key:
                vote_row = vote_cur.execute("""
                    SELECT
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
                        description
                    FROM meeting_items
                    WHERE meeting_date = ? AND item_key = ?
                    LIMIT 1
                """, (
                    meeting_date,
                    item_key,
                )).fetchone()

            if vote_row:
                vote_fields = {
                    "vote": vote_row[0],
                    "vote_breakdown": vote_row[1],
                    "yes_votes": vote_row[2],
                    "no_votes": vote_row[3],
                    "abstain_votes": vote_row[4],
                    "recuse_votes": vote_row[5],
                }
                current_vote_link_state = {
                    "related_document_id": vote_row[6],
                    "related_document_url": vote_row[7],
                    "related_case_title": vote_row[8],
                    "related_issues": vote_row[9],
                    "related_outcome": vote_row[10],
                }

            fallback_alj_recommendation = ""

            if vote_row:
                fallback_alj_recommendation = extract_alj_recommendation(vote_row[11] or "")

            current_state = _row_state(row)
            updated_state = _normalize_updated_state(
                row,
                parsed_fields,
                vote_fields,
                fallback_alj_recommendation=fallback_alj_recommendation,
            )
            desired_vote_link_state = _build_vote_link_state(doc_id, row, updated_state)
            changed_fields = [
                column
                for column in TRACKED_COLUMNS
                if current_state.get(column) != updated_state.get(column)
            ]
            vote_link_changed = (
                current_vote_link_state is not None
                and current_vote_link_state != desired_vote_link_state
            )

            if not changed_fields and not vote_link_changed:
                unchanged += 1
                continue

            if len(changed_samples) < 10:
                changed_samples.append({
                    "id": doc_id,
                    "meeting_date": meeting_date,
                    "file_code": updated_state["file_code"],
                    "case_title": updated_state["case_title"],
                    "changed_fields": changed_fields + (
                        ["vote_link_sync"] if vote_link_changed else []
                    ),
                })

            if dry_run:
                updated += 1
                pending_fields = changed_fields + (["vote_link_sync"] if vote_link_changed else [])
                log(f"[DRY RUN] Would update doc {doc_id}: {', '.join(pending_fields)}")
                continue

            if changed_fields:
                c.execute("""
                    UPDATE documents
                    SET
                        year = ?,
                        meeting_date = ?,
                        decision_type = ?,
                        appeal_type = ?,
                        file_code = ?,
                        meeting_item = ?,
                        source_kind = ?,
                        case_title = ?,
                        csc_docket_number = ?,
                        issues = ?,
                        arguments = ?,
                        outcome = ?,
                        appellant_result = ?,
                        disposition_kind = ?,
                        disposition_target = ?,
                        disposition_reason = ?,
                        remand_target = ?,
                        procedural_posture = ?,
                        vote = ?,
                        vote_breakdown = ?,
                        yes_votes = ?,
                        no_votes = ?,
                        abstain_votes = ?,
                        recuse_votes = ?,
                        agency_name = ?,
                        agency_level = ?,
                        appointing_authority = ?,
                        alj_recommendation = ?,
                        facts = ?,
                        data_confidence = ?,
                        topic_tags = ?,
                        headnote = ?
                    WHERE id = ?
                """, (
                    updated_state["year"],
                    updated_state["meeting_date"],
                    updated_state["decision_type"],
                    updated_state["appeal_type"],
                    updated_state["file_code"],
                    updated_state["meeting_item"],
                    updated_state["source_kind"],
                    updated_state["case_title"],
                    updated_state["csc_docket_number"],
                    updated_state["issues"],
                    updated_state["arguments"],
                    updated_state["outcome"],
                    updated_state["appellant_result"],
                    updated_state["disposition_kind"],
                    updated_state["disposition_target"],
                    updated_state["disposition_reason"],
                    updated_state["remand_target"],
                    updated_state["procedural_posture"],
                    updated_state["vote"],
                    updated_state["vote_breakdown"],
                    updated_state["yes_votes"],
                    updated_state["no_votes"],
                    updated_state["abstain_votes"],
                    updated_state["recuse_votes"],
                    updated_state["agency_name"],
                    updated_state["agency_level"],
                    updated_state["appointing_authority"],
                    updated_state["alj_recommendation"],
                    updated_state["facts"],
                    updated_state["data_confidence"],
                    updated_state["topic_tags"],
                    updated_state["headnote"],
                    doc_id
                ))

            if vote_link_changed:
                _update_vote_link_row(
                    vote_cur,
                    doc_id,
                    updated_state["meeting_date"],
                    item_key,
                    desired_vote_link_state,
                )
                vote_link_updates += 1

            updated += 1
            pending_fields = changed_fields + (["vote_link_sync"] if vote_link_changed else [])
            log(f"Backfilled doc {doc_id}: {', '.join(pending_fields)}")

        except Exception as e:
            failed += 1
            log(f"Backfill failed for doc {doc_id}: {e}")

    if not dry_run:
        conn.commit()
        vote_conn.commit()

    conn.close()
    vote_conn.close()

    if rebuild_search_index and not dry_run:
        rebuild_fts()

    summary = {
        "rows_scanned": len(rows),
        "updated": updated,
        "vote_link_updates": vote_link_updates,
        "unchanged": unchanged,
        "skipped": skipped,
        "failed": failed,
        "dry_run": dry_run,
        "missing_only": missing_only,
        "changed_samples": changed_samples,
    }

    log(
        "Backfill complete | "
        f"updated={updated} unchanged={unchanged} "
        f"skipped={skipped} failed={failed}"
    )

    return summary


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--years",
        nargs="+",
        type=int,
        help="Only backfill the listed years, for example: --years 2024 2023"
    )
    parser.add_argument(
        "--missing-only",
        action="store_true",
        help="Only reprocess rows that still have a missing agency, unknown outcome, or unknown title.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show what would change without writing updates to csc.db.",
    )
    parser.add_argument(
        "--limit",
        type=int,
        help="Only inspect the first N matching rows.",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Print step-by-step CLI progress and configuration details.",
    )
    args = parser.parse_args()

    configure_cli_feedback(args.verbose)
    cli_banner("CSC metadata backfill", args)

    with cli_step("Backfill document metadata"):
        summary = backfill_documents(
            years=args.years,
            missing_only=args.missing_only,
            dry_run=args.dry_run,
            limit=args.limit,
        )

    with cli_step("Print backfill summary"):
        print(json.dumps(summary, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
