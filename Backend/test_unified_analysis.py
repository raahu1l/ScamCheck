import unittest
from types import SimpleNamespace
from unittest.mock import Mock
from unittest.mock import patch

import scamcheck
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
        self.groq_mock = self.groq.start()
        self.addCleanup(self.groq.stop)

    def analyze(self, sources):
        return self.client.post("/analyze", json={"sources": sources})

    def test_text_only(self):
        result = self.analyze([source("text-1", "Pasted opportunity", LONG_TEXT, "pasted_text")]).get_json()
        self.assertEqual(result["coverage"]["status"], "complete")
        self.assertEqual(result["sources"][0]["type"], "pasted_text")
        self.assertIn("text-1", self.groq_mock.call_args.kwargs["source_context"])
        self.assertEqual(result["sources"][0]["extraction_status"], "complete")
        self.assertEqual(result["sources"][0]["analysis_status"], "complete")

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
        with patch.object(source_analysis, "scrape_generic_page_result", return_value={"text": LONG_TEXT, "error": None, "http_status": 200}):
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
        with patch.object(source_analysis, "scrape_generic_page_result", return_value={"text": LONG_TEXT, "error": None, "http_status": 200}):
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
        with patch.object(source_analysis, "scrape_generic_page_result", return_value={"text": page, "error": None, "http_status": 200}), patch.object(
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
        self.assertEqual(result["coverage"]["unavailable"], ["uploaded_files"])

    def test_required_payment_remains_a_warning_with_partial_sources_and_groq_failure(self):
        self.groq.stop()
        groq_client = SimpleNamespace(chat=SimpleNamespace(
            completions=SimpleNamespace(create=Mock(side_effect=RuntimeError("Groq unavailable")))
        ))
        with patch.object(scamcheck, "client", groq_client):
            result = self.analyze([
                source(
                    "offer-text",
                    "offer.txt",
                    "A one-time administrative fee is required before registration. " + LONG_TEXT,
                ),
                {"id": "failed-doc", "name": "terms.pdf", "type": "document", "status": "error", "error": "Unreadable scan."},
            ]).get_json()

        self.assertEqual(result["verdict"], "Caution")
        self.assertEqual(result["verdict_reason"], "risk_signals")
        self.assertEqual(result["coverage"]["status"], "partial")
        self.assertTrue(result["contextual"]["deterministic_flag"])
        payment_finding = next(
            item for item in result["contextual"]["finding_attributions"]
            if item["finding"].startswith("required payment:")
        )
        self.assertEqual(payment_finding["source_ids"], ["offer-text"])
        self.assertEqual(result["coverage"]["unavailable"], ["uploaded_files", "contextual"])

    def test_all_sources_failing_is_blocked(self):
        response = self.analyze([
            {"id": "bad-1", "name": "bad.pdf", "type": "document", "status": "error", "error": "Unreadable."},
            {"id": "bad-2", "name": "site", "type": "posting_url", "url": "https://example.org", "status": "error", "error": "Network error."},
        ])
        self.assertEqual(response.status_code, 400)
        self.assertIn("No usable evidence", response.get_json()["error"])
        self.assertEqual(response.get_json()["coverage"]["unavailable"], ["uploaded_files", "url"])

    def test_all_failed_urls_are_not_reported_as_uploaded_files(self):
        response = self.analyze([{
            "id": "site", "name": "Company website", "type": "company_website",
            "url": "https://example.org", "status": "error", "error": "HTTP 403",
        }])
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.get_json()["coverage"]["unavailable"], ["url"])
        self.assertEqual(response.get_json()["coverage"]["unavailable_sources"][0]["type"], "company_website")

    def test_failed_website_has_specific_reason_and_url_coverage_only(self):
        with patch.object(source_analysis, "scrape_generic_page_result", return_value={
            "text": None,
            "error": "The website denied automated access (HTTP 403). Paste text or try another URL.",
            "http_status": 403,
        }):
            result = self.analyze([
                source("text", "Pasted text", LONG_TEXT, "pasted_text"),
                {"id": "website", "name": "Company website", "type": "company_website", "url": "https://example.org", "status": "ready"},
            ]).get_json()
        self.assertEqual(result["coverage"]["status"], "partial")
        self.assertIn("url", result["coverage"]["unavailable"])
        self.assertNotIn("uploaded_files", result["coverage"]["unavailable"])
        self.assertEqual(result["coverage"]["unavailable_sources"][0]["type"], "company_website")
        self.assertIn("HTTP 403", result["sources"][1]["error"])
        self.assertFalse(result["sources"][1]["content_available"])

    def test_contextual_finding_is_not_attributed_to_unmatched_sources(self):
        self.groq.stop()
        groq = patch("scamcheck.call_groq_contextual", return_value={
            "contextual_flag": True,
            "flags_triggered": ["payment request: applicants must pay a fee"],
            "finding_sources": [{"finding": "payment request: applicants must pay a fee", "source_ids": ["doc"]}],
            "available": True,
        })
        groq.start()
        self.addCleanup(groq.stop)
        result = self.analyze([source("doc", "Offer", LONG_TEXT)]).get_json()
        attribution = result["contextual"]["finding_attributions"][0]
        self.assertEqual(attribution["attribution_status"], "unverified")
        self.assertEqual(attribution["source_ids"], [])
        self.assertEqual(attribution["candidate_source_ids"], ["doc"])

    def test_contextual_finding_is_verified_to_the_exact_source(self):
        self.groq.stop()
        groq = patch("scamcheck.call_groq_contextual", return_value={
            "contextual_flag": True,
            "flags_triggered": ["urgency: register within 24 hours"],
            "finding_sources": [{"finding": "urgency: register within 24 hours", "source_ids": ["offer-id"]}],
            "available": True,
        })
        groq.start()
        self.addCleanup(groq.stop)
        result = self.analyze([source("offer-id", "01_suspicious_offer.txt", "Please register within 24 hours. " + LONG_TEXT)]).get_json()
        attribution = result["contextual"]["finding_attributions"][0]
        self.assertEqual(attribution["attribution_status"], "verified")
        self.assertEqual(attribution["source_ids"], ["offer-id"])
        self.assertEqual(result["sources"][0]["name"], "01_suspicious_offer.txt")

    def test_txt_docx_stipend_duration_and_payment_conflicts_keep_source_evidence(self):
        offer = (
            "Stipend: ₹18,000/month. Duration: 3 months. "
            "A registration fee of ₹1,599 is required. " + LONG_TEXT
        )
        supporting_doc = (
            "Stipend: ₹25,000/month. Duration: 6 months. "
            "No registration fee is required. " + LONG_TEXT
        )
        result = self.analyze([
            source("offer-txt-id", "01_suspicious_offer.txt", offer),
            source("details-docx-id", "03_conflicting_details.docx", supporting_doc),
        ]).get_json()
        contradictions = {item["type"]: item for item in result["contradictions"]}
        self.assertEqual(set(contradictions), {"stipend_or_salary", "duration", "payment_policy"})

        stipend_values = {item["value"]: item["source_ids"] for item in contradictions["stipend_or_salary"]["values"]}
        self.assertIn("₹18,000/month", stipend_values)
        self.assertIn("₹25,000/month", stipend_values)
        self.assertEqual(stipend_values["₹18,000/month"], ["offer-txt-id"])
        self.assertEqual(stipend_values["₹25,000/month"], ["details-docx-id"])

        duration_values = {item["value"]: item["source_ids"] for item in contradictions["duration"]["values"]}
        self.assertEqual(duration_values["3 months"], ["offer-txt-id"])
        self.assertEqual(duration_values["6 months"], ["details-docx-id"])

        payment_values = {item["source_ids"][0]: item["value"] for item in contradictions["payment_policy"]["values"]}
        self.assertIn("₹1,599", payment_values["offer-txt-id"])
        self.assertIn("No registration fee", payment_values["details-docx-id"])
        self.assertTrue(all(item["source_ids"] for item in contradictions["payment_policy"]["values"]))

    def test_finding_value_can_have_multiple_supporting_source_ids(self):
        result = self.analyze([
            source("offer", "Offer.txt", "Stipend: ₹18,000/month. " + LONG_TEXT),
            source("copy", "Copy.docx", "Stipend: ₹18,000/month. " + LONG_TEXT),
            source("terms", "Terms.docx", "Stipend: ₹25,000/month. " + LONG_TEXT),
        ]).get_json()
        stipend = next(item for item in result["contradictions"] if item["type"] == "stipend_or_salary")
        shared_value = next(item for item in stipend["values"] if item["value"] == "₹18,000/month")
        self.assertEqual(shared_value["source_ids"], ["offer", "copy"])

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
