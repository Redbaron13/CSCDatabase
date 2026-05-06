import unittest
from pathlib import Path

from document_pipeline import extract_document_date_from_text
from legal_research import build_headnote, extract_topic_tags
from meeting_minutes_parser import extract_chair_decision_date
from parser import (
    extract_agency_name,
    extract_alj_recommendation,
    extract_case_title,
    extract_disposition_details,
    extract_outcome,
    format_disposition_label,
    infer_agency_from_case_title,
)
from scraper import extract_pdf_text_from_bytes


FIXTURE_DIR = Path(__file__).resolve().parent / "fixtures"
TEXT_FIXTURE_DIR = FIXTURE_DIR / "text"
PDF_FIXTURE_DIR = FIXTURE_DIR / "pdf"


def read_fixture(name):
    return (TEXT_FIXTURE_DIR / name).read_text(encoding="utf-8")


def ensure_pdf_fixtures():
    from tests.fixtures.build_fixture_pdfs import build_fixture_pdfs

    build_fixture_pdfs()


class ExtractionRegressionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        ensure_pdf_fixtures()

    def test_extract_case_title_major_discipline_fixture(self):
        text = read_fixture("major_discipline_case.txt")
        title = extract_case_title(text)
        self.assertEqual(
            title,
            "In the Matter of Karen Walsh, a Judiciary Clerk 3",
        )

    def test_extract_agency_name_from_text_fixture(self):
        text = read_fixture("classification_case.txt")
        agency = extract_agency_name(text)
        self.assertEqual(agency, "Motor Vehicle Commission")

    def test_infer_agency_from_case_title_fixture(self):
        title = "In the Matter of David Van Winkle, Police Officer (M0379F), Rutherford"
        agency = infer_agency_from_case_title(title)
        self.assertEqual(agency, "Rutherford")

    def test_extract_outcome_from_classification_fixture(self):
        text = read_fixture("classification_case.txt")
        outcome = extract_outcome(text)
        self.assertEqual(outcome, "granted")

    def test_extract_outcome_from_exam_score_change_text(self):
        text = (
            "STATE OF NEW JERSEY FINAL ADMINISTRATIVE ACTION OF THE CIVIL SERVICE COMMISSION "
            "Examination Appeal ISSUED: August 14, 2024 The Commission agrees with TDAA s assessment. "
            "ORDER Therefore, it is ordered that the appellant s score of 1 on the technical component "
            "of the Arriving Scenario be raised to 2 with retroactive effect. "
            "This is the final administrative determination in this matter."
        )
        outcome = extract_outcome(text)
        self.assertEqual(outcome, "granted")

    def test_extract_outcome_from_classification_review_order_text(self):
        text = (
            "STATE OF NEW JERSEY FINAL ADMINISTRATIVE ACTION OF THE CIVIL SERVICE COMMISSION "
            "Classification Appeal ISSUED: June 15, 2022 Agency Services should re-review the "
            "classification of the appellant s position. ORDER Therefore, it is ordered that "
            "Agency Services review the classification of the position consistent with this decision. "
            "This is the final administrative determination in this matter."
        )
        outcome = extract_outcome(text)
        self.assertEqual(outcome, "remanded")

    def test_extract_outcome_from_major_discipline_reversal_with_long_tail(self):
        text = (
            "STATE OF NEW JERSEY FINAL ADMINISTRATIVE ACTION OF THE CIVIL SERVICE COMMISSION "
            "The appeal of Adam Austino, Police Captain, Vineland Police Department, removal effective "
            "November 15, 2021, on charges. ORDER The Civil Service Commission finds that the action "
            "of the appointing authority in removing the appellant was not justified. The Commission "
            "therefore reverses that action and grants the appellant's appeal. "
            + (" R-101 exhibit list" * 200)
        )
        outcome = extract_outcome(text)
        self.assertEqual(outcome, "granted")

    def test_extract_outcome_from_major_discipline_uphold_text(self):
        text = (
            "STATE OF NEW JERSEY FINAL ADMINISTRATIVE ACTION OF THE CIVIL SERVICE COMMISSION "
            "The penalty of removal is appropriate and should be upheld. The Commission wholeheartedly agrees. "
            "Clearly, the appellant's egregious misconduct warrants removal from employment."
        )
        outcome = extract_outcome(text)
        self.assertEqual(outcome, "denied")

    def test_extract_outcome_from_major_discipline_uphold_removals_text(self):
        text = (
            "STATE OF NEW JERSEY FINAL ADMINISTRATIVE ACTION OF THE CIVIL SERVICE COMMISSION "
            "The appeals of A.E. and H.D., with Trenton Psychiatric Hospital, Department of Health, "
            "of their removals, effective January 14, 2022, on charges, were heard by an "
            "Administrative Law Judge. The Civil Service Commission rejected the findings of fact "
            "and conclusions as contained in the ALJ s initial decision to reverse the removals. "
            "Therefore, the Commission upholds the removals of A.E. and H.D. ORDER The Civil "
            "Service Commission finds that the action of the appointing authority in removing the "
            "appellants was justified."
        )
        outcome = extract_outcome(text)
        self.assertEqual(outcome, "denied")

    def test_extract_agency_name_from_exam_header_text(self):
        text = (
            "In the Matter of Teregjona Acosta, Director of Neighborhood Preservation Program "
            "(PM2419F), Hamilton Township CSC Docket No. 2025-414 FINAL ADMINISTRATIVE ACTION "
            "OF THE CIVIL SERVICE COMMISSION Examination Appeal ISSUED: February 25, 2026"
        )
        agency = extract_agency_name(text)
        self.assertEqual(agency, "Hamilton Township")

    def test_extract_chair_date_from_text_fixture(self):
        text = read_fixture("chair_decision_case.txt")
        meeting_date = extract_document_date_from_text(text)
        self.assertEqual(meeting_date, "2025-09-29")

    def test_build_headnote_and_topics_for_late_application_case(self):
        text = (
            "STATE OF NEW JERSEY FINAL ADMINISTRATIVE ACTION OF THE CIVIL SERVICE COMMISSION "
            "Examination Appeal ISSUED: September 21, 2022 The petitioner requests to file a late application. "
            "The Commission finds good cause to relax the rules and allow the petitioner to submit a late application."
        )
        topic_tags = extract_topic_tags(
            text,
            appeal_type="exam_scoring",
            decision_type="exam",
            issues="timeliness",
            arguments="procedural_failure",
            outcome="granted",
            agency_level="county",
        )
        headnote = build_headnote(text, {
            "case_title": "In the Matter of Beth Maldonado",
            "agency_name": "Union County",
            "appeal_type": "exam_scoring",
            "decision_type": "exam",
            "outcome": "granted",
            "disposition_kind": "appeal_granted",
            "disposition_target": "late_application",
            "topic_tags": topic_tags,
        })
        self.assertIn("late application", topic_tags)
        self.assertNotIn("granted outcome", topic_tags)
        self.assertNotIn("county service", topic_tags)
        self.assertIn("Result: Appeal granted; late application accepted.", headnote)

    def test_extract_alj_recommendation_from_minutes_style_text(self):
        text = (
            "CSC DOCKET NO. 2021-1854 John T. Arrington, a Senior Correctional Police Officer with "
            "the Edna Mahan Correctional Facility for Women, Department of Corrections, was removed "
            "on charges. Recommendation of the Administrative Law Judge - Modify the removal to a six-month suspension."
        )
        recommendation = extract_alj_recommendation(text)
        self.assertEqual(recommendation, "Modify the removal to a six-month suspension")

    def test_extract_outcome_from_adopted_alj_denial_text(self):
        text = (
            "STATE OF NEW JERSEY FINAL ADMINISTRATIVE ACTION OF THE CIVIL SERVICE COMMISSION "
            "Having considered the record, the Civil Service Commission accepted the Findings of Fact "
            "and Conclusions of the ALJ as well as his recommendation to uphold the return to the "
            "previously held permanent title at the end of the working test period. ORDER The Civil "
            "Service Commission finds that the action of the appointing authority was justified and "
            "dismisses the appeal."
        )
        outcome = extract_outcome(text)
        self.assertEqual(outcome, "denied")

    def test_extract_outcome_from_adopted_alj_modified_text(self):
        text = (
            "STATE OF NEW JERSEY FINAL ADMINISTRATIVE ACTION OF THE CIVIL SERVICE COMMISSION "
            "Having considered the record, the Civil Service Commission adopted the ALJ s Findings "
            "of Fact and Conclusions of Law and her recommendation to modify the removal to a six-month suspension."
        )
        outcome = extract_outcome(text)
        self.assertEqual(outcome, "modified")

    def test_extract_disposition_details_for_failure_to_appear_text(self):
        text = (
            "The Civil Service Commission noted the dismissal of the appeals without prejudice "
            "because the appellants failed to appear at the hearing."
        )
        details = extract_disposition_details(text, outcome="dismissed")
        label = format_disposition_label(
            disposition_kind=details["disposition_kind"],
            disposition_target=details["disposition_target"],
            disposition_reason=details["disposition_reason"],
            remand_target=details["remand_target"],
            outcome="dismissed",
        )
        self.assertEqual(details["appellant_result"], "procedural")
        self.assertEqual(details["disposition_reason"], "failure_to_appear")
        self.assertEqual(label, "Appeal dismissed for failure to appear")

    def test_extract_disposition_details_for_classification_remand_text(self):
        text = (
            "ORDER Therefore, it is ordered that Agency Services review the classification "
            "of the position consistent with this decision."
        )
        details = extract_disposition_details(text, appeal_type="classification", outcome="remanded")
        label = format_disposition_label(
            disposition_kind=details["disposition_kind"],
            disposition_target=details["disposition_target"],
            disposition_reason=details["disposition_reason"],
            remand_target=details["remand_target"],
            outcome="remanded",
        )
        self.assertEqual(details["procedural_posture"], "agency_services_review")
        self.assertEqual(details["remand_target"], "agency_services")
        self.assertEqual(label, "Matter remanded to Agency Services")

    def test_extract_chair_date_from_url(self):
        url = "https://www.nj.gov/csc/about/meetings/2023d/9-29-2025%20sample.pdf"
        meeting_date = extract_chair_decision_date(url)
        self.assertEqual(meeting_date, "2025-09-29")

    def test_generated_pdf_fixture_supports_case_title_extraction(self):
        pdf_bytes = (PDF_FIXTURE_DIR / "major_discipline_case.pdf").read_bytes()
        text = extract_pdf_text_from_bytes(pdf_bytes)
        title = extract_case_title(text)
        self.assertEqual(
            title,
            "In the Matter of Karen Walsh, a Judiciary Clerk 3",
        )

    def test_generated_pdf_fixture_supports_chair_date_extraction(self):
        pdf_bytes = (PDF_FIXTURE_DIR / "chair_decision_case.pdf").read_bytes()
        text = extract_pdf_text_from_bytes(pdf_bytes)
        meeting_date = extract_document_date_from_text(text)
        self.assertEqual(meeting_date, "2025-09-29")


if __name__ == "__main__":
    unittest.main()
