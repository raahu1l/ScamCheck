import unittest
from unittest.mock import patch

import source_analysis
from app import app


LONG_TEXT = (
    "The internship has clearly defined responsibilities, mentorship, an interview, "
    "an eight week schedule, and a published application process. Candidates can "
    "review the duties and eligibility before applying through the organization."
)


def source(source_id, name, content, source_type="document"):
    return {
        "id": source_id,
        "name": name,
        "type": source_type,
        "content": content,
        "status": "success",
    }


class UnifiedAnalysisTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()
        self.groq = patch(
            "scamcheck.call_groq_contextual",
            return_value={"contextual_flag": False, "flags_triggered": [], "available": True},
        )
        self.groq.start()
        self.addCleanup(self.groq.stop)

    def analyze(self, sources):
        return self.client.post("/analyze", json={"sources": sources})

    def test_text_only(self):
        result = self.analyze([source("text-1", "Pasted opportunity", LONG_TEXT, "pasted_text")]).get_json()
        self.assertEqual(result["coverage"]["status"], "complete")
        self.assertEqual(result["sources"][0]["type"], "pasted_text")

    def test_one_document_only(self):
        result = self.analyze([source("doc-1", "posting.txt", LONG_TEXT)]).get_json()
        self.assertEqual(result["coverage"]["status"], "complete")
        self.assertEqual(result["sources"][0]["name"], "posting.txt")

    def test_multiple_documents_produce_one_verdict(self):
        result = self.analyze([
            source("doc-1", "role.txt", LONG_TEXT),
            source("doc-2", "process.txt", "The selection process includes an interview and a written application."),
        ]).get_json()
        self.assertEqual(len(result["sources"]), 2)
        self.assertIn(result["verdict"], {"Likely Safe", "Caution", "High Risk"})

    def test_website_only(self):
        with patch.object(source_analysis, "scrape_generic_page", return_value=LONG_TEXT):
            result = self.analyze([{
                "id": "site-1", "name": "Organization site", "type": "company_website",
                "url": "https://example.org/careers", "status": "ready",
            }]).get_json()
        self.assertEqual(result["sources"][0]["status"], "complete")
        self.assertEqual(result["coverage"]["status"], "complete")

    def test_application_form_only(self):
        form_result = {
            "all_questions": ["What is your education?", "What skills do you have?"],
            "matched_fields": [],
            "flag": False,
        }
        with patch.object(source_analysis, "scrape_google_form", return_value=form_result):
            result = self.analyze([{
                "id": "form-1", "name": "Application form", "type": "application_form",
                "url": "https://docs.google.com/forms/d/e/sample/viewform", "status": "ready",
            }]).get_json()
        self.assertEqual(result["sources"][0]["status"], "complete")
        self.assertEqual(result["sources"][0]["type"], "application_form")

    def test_document_plus_website(self):
        with patch.object(source_analysis, "scrape_generic_page", return_value=LONG_TEXT):
            result = self.analyze([
                source("doc-1", "posting.txt", LONG_TEXT),
                {"id": "site-1", "name": "Company site", "type": "company_website", "url": "https://example.org", "status": "ready"},
            ]).get_json()
        self.assertEqual(len(result["sources"]), 2)
        self.assertEqual(result["coverage"]["status"], "complete")

    def test_document_plus_application_form(self):
        with patch.object(source_analysis, "scrape_google_form", return_value={
            "all_questions": ["Describe your experience and education."], "matched_fields": [], "flag": False,
        }):
            result = self.analyze([
                source("doc-1", "posting.txt", LONG_TEXT),
                {"id": "form-1", "name": "Application form", "type": "application_form", "url": "https://docs.google.com/forms/d/e/sample/viewform", "status": "ready"},
            ]).get_json()
        self.assertEqual([item["status"] for item in result["sources"]], ["complete", "complete"])

    def test_text_document_and_multiple_links_are_analyzed_together(self):
        page = "The organization provides mentorship, a technical interview, a defined schedule, and an official application process."
        with patch.object(source_analysis, "scrape_generic_page", return_value=page), patch.object(
            source_analysis, "scrape_google_form", return_value={
                "all_questions": ["What is your experience and education?"], "matched_fields": [], "flag": False,
            }
        ):
            result = self.analyze([
                source("pasted", "Pasted text", LONG_TEXT, "pasted_text"),
                source("doc", "posting.docx", "Responsibilities include writing tests and maintaining services."),
                {"id": "company", "name": "Company", "type": "company_website", "url": "https://example.org", "status": "ready"},
                {"id": "job", "name": "Job posting", "type": "posting_url", "url": "https://jobs.example.org/role", "status": "ready"},
                {"id": "form", "name": "Apply", "type": "application_form", "url": "https://docs.google.com/forms/d/e/sample/viewform", "status": "ready"},
            ]).get_json()
        self.assertEqual(len(result["sources"]), 5)
        self.assertEqual(result["coverage"]["status"], "complete")

    def test_successful_and_failed_sources_continue_as_partial(self):
        result = self.analyze([
            source("doc-ok", "available.txt", LONG_TEXT),
            {"id": "doc-bad", "name": "broken.pdf", "type": "document", "status": "error", "error": "PDF unreadable."},
        ]).get_json()
        self.assertEqual(result["verdict"], "Caution")
        self.assertEqual(result["coverage"]["status"], "partial")
        self.assertEqual(result["coverage"]["unavailable_sources"][0]["filename"], "broken.pdf")
        self.assertEqual(result["sources"][1]["error"], "PDF unreadable.")

    def test_all_sources_failing_is_blocked(self):
        response = self.analyze([
            {"id": "bad-1", "name": "bad.pdf", "type": "document", "status": "error", "error": "Unreadable."},
            {"id": "bad-2", "name": "site", "type": "posting_url", "url": "https://example.org", "status": "error", "error": "Network error."},
        ])
        self.assertEqual(response.status_code, 400)
        self.assertIn("No usable evidence", response.get_json()["error"])

    def test_conflicting_stipends_are_reported(self):
        result = self.analyze([
            source("offer", "Offer document", "Role: Engineer. Stipend: INR 20,000 per month. " + LONG_TEXT),
            source("site", "Company website", "Role: Engineer. Stipend: INR 30,000 per month. " + LONG_TEXT),
        ]).get_json()
        self.assertIn("stipend_or_salary", [item["type"] for item in result["contradictions"]])

    def test_conflicting_roles_are_reported(self):
        result = self.analyze([
            source("offer", "Offer", "Role: Software Engineer. " + LONG_TEXT),
            source("site", "Posting page", "Role: Data Analyst. " + LONG_TEXT),
        ]).get_json()
        self.assertIn("role", [item["type"] for item in result["contradictions"]])

    def test_conflicting_organization_names_are_reported(self):
        result = self.analyze([
            source("offer", "Offer", "Company name: Northstar Labs. " + LONG_TEXT),
            source("site", "Posting page", "Company name: Bright Field Ltd. " + LONG_TEXT),
        ]).get_json()
        self.assertIn("organization", [item["type"] for item in result["contradictions"]])

    def test_conflicting_joining_dates_are_reported(self):
        result = self.analyze([
            source("offer", "Offer", "Joining date: 1 July 2026. " + LONG_TEXT),
            source("site", "Posting page", "Joining date: 15 August 2026. " + LONG_TEXT),
        ]).get_json()
        self.assertIn("joining_date", [item["type"] for item in result["contradictions"]])

    def test_missing_details_are_not_reported_as_contradictions(self):
        result = self.analyze([
            source("offer", "Offer", "Stipend: INR 20,000 per month. " + LONG_TEXT),
            source("site", "Company site", "The organization has a mentorship program. " + LONG_TEXT),
        ]).get_json()
        self.assertEqual(result["contradictions"], [])

    def test_payment_conflict_requires_explicit_denial(self):
        request_and_missing = self.analyze([
            source("offer", "Offer", "Applicants must pay a registration fee. " + LONG_TEXT),
            source("site", "Company page", "The opportunity has a mentorship program. " + LONG_TEXT),
        ]).get_json()
        self.assertNotIn("payment_policy", [item["type"] for item in request_and_missing["contradictions"]])

        explicit_conflict = self.analyze([
            source("offer", "Offer", "Applicants must pay a registration fee. " + LONG_TEXT),
            source("site", "Company page", "No application fee is charged. " + LONG_TEXT),
        ]).get_json()
        self.assertIn("payment_policy", [item["type"] for item in explicit_conflict["contradictions"]])

    def test_duplicate_text_is_only_analyzed_once_and_keeps_attribution(self):
        repeated = "Welcome letter. " + LONG_TEXT
        result = self.analyze([
            source("source-a", "Pasted text", repeated, "pasted_text"),
            source("source-b", "Duplicate document", repeated),
        ]).get_json()
        self.assertFalse(result["structural"]["flag"])
        self.assertEqual(result["sources"][1]["duplicate_of"], "source-a")
        self.assertTrue(all(finding["source_ids"] for item in result["sources"] for finding in item["findings"]))


if __name__ == "__main__":
    unittest.main()
