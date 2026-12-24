import json
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import scamcheck


def groq_response(contextual_flag=False, flags=None):
    payload = {
        "contextual_flag": contextual_flag,
        "flags_triggered": flags or [],
        "follow_up_question": "Can you confirm this on the organization's official site?",
        "advice": "Verify details independently.",
    }
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(payload)))],
    )


class AnalysisReliabilityTests(unittest.TestCase):
    def setUp(self):
        self.groq_create = Mock(return_value=groq_response())
        self.client = SimpleNamespace(
            chat=SimpleNamespace(
                completions=SimpleNamespace(create=self.groq_create),
            ),
        )
        self.client_patch = patch.object(scamcheck, "client", self.client)
        self.client_patch.start()
        self.addCleanup(self.client_patch.stop)

    def test_complete_legitimate_looking_content(self):
        result = scamcheck.analyze_input(
            "text",
            "MediNex seeks an engineering intern. Responsibilities include coding, "
            "testing, reviews, and documentation. Applicants may have a technical "
            "interview. No application fee is required.",
        )

        self.assertEqual(result["verdict"], "Likely Safe")
        self.assertEqual(result["coverage"]["status"], "complete")
        self.assertEqual(result["verdict_reason"], "no_risk_signals")
        self.groq_create.assert_called_once()

    def test_suspicious_content_with_contextual_signal(self):
        self.groq_create.return_value = groq_response(
            True,
            ["payment request: pay a registration fee"],
        )
        result = scamcheck.analyze_input(
            "text",
            "Welcome letter. You have been selected for the internship program. "
            "Batch code ABC. To confirm your enrolment, pay a registration fee "
            "now. Flexible joining date. Refer a friend for a referral bonus.",
        )

        self.assertEqual(result["verdict"], "High Risk")
        self.assertEqual(result["coverage"]["status"], "complete")
        self.assertEqual(result["verdict_reason"], "risk_signals")

    def test_groq_failure_with_no_other_warning_is_incomplete_caution(self):
        self.groq_create.side_effect = RuntimeError("Groq unavailable")
        result = scamcheck.analyze_input(
            "text",
            "A detailed opportunity description with responsibilities, qualifications, "
            "duration, application steps, and a contact process. Applicants will be "
            "reviewed by the team.",
        )

        self.assertEqual(result["verdict"], "Caution")
        self.assertEqual(result["verdict_reason"], "incomplete_analysis")
        self.assertEqual(result["coverage"]["status"], "partial")
        self.assertIn("contextual", result["coverage"]["unavailable"])

    def test_groq_failure_preserves_high_risk_from_collected_signals(self):
        self.groq_create.side_effect = RuntimeError("Groq unavailable")
        result = scamcheck.analyze_input(
            "text",
            "Welcome letter. Selected for the internship program. Batch code ABC. "
            "Contact us at applicant@gmail.com for the opportunity details and "
            "application process.",
        )

        self.assertEqual(result["verdict"], "High Risk")
        self.assertEqual(result["coverage"]["status"], "partial")
        self.assertEqual(result["verdict_reason"], "risk_signals")

    def test_url_failure_with_no_warning_is_incomplete_caution(self):
        with patch.object(scamcheck, "scrape_generic_page_result", return_value={"text": None, "error": "The website denied access (HTTP 403)."}):
            result = scamcheck.analyze_input(
                "text",
                "A detailed opportunity with responsibilities, qualifications, "
                "interview process, duration, and official application instructions.",
                "https://example.org/apply",
            )

        self.assertEqual(result["verdict"], "Caution")
        self.assertEqual(result["verdict_reason"], "incomplete_analysis")
        self.assertEqual(result["coverage"]["status"], "partial")
        self.assertIn("url", result["coverage"]["unavailable"])
        self.assertEqual(self.groq_create.call_count, 1)

    def test_url_failure_preserves_high_risk_from_collected_signals(self):
        with patch.object(scamcheck, "scrape_generic_page_result", return_value={"text": None, "error": "The website denied access (HTTP 403)."}):
            result = scamcheck.analyze_input(
                "text",
                "Welcome letter. Selected for the internship program. Batch code ABC. "
                "Contact applicant@gmail.com for details and application process.",
                "https://example.org/apply",
            )

        self.assertEqual(result["verdict"], "High Risk")
        self.assertEqual(result["coverage"]["status"], "partial")
        self.assertEqual(result["verdict_reason"], "risk_signals")

    def test_insufficient_content_without_signals_is_caution(self):
        result = scamcheck.analyze_input("text", "Internship available soon.")

        self.assertEqual(result["verdict"], "Caution")
        self.assertEqual(result["verdict_reason"], "incomplete_analysis")
        self.assertEqual(result["coverage"]["status"], "insufficient")
        self.assertIn("content", result["coverage"]["unavailable"])
        self.groq_create.assert_not_called()

    def test_insufficient_content_keeps_detected_risk_signal(self):
        result = scamcheck.analyze_input(
            "text",
            "Welcome letter. Batch code ABC.",
        )

        self.assertEqual(result["verdict"], "Caution")
        self.assertEqual(result["verdict_reason"], "risk_signals")
        self.assertEqual(result["coverage"]["status"], "insufficient")

    def test_empty_input_returns_insufficient_coverage(self):
        result = scamcheck.analyze_input("text", "")

        self.assertIn("error", result)
        self.assertEqual(result["coverage"]["status"], "insufficient")
        self.groq_create.assert_not_called()

    def test_failed_url_with_empty_input_does_not_return_safe_verdict(self):
        with patch.object(scamcheck, "scrape_generic_page_result", return_value={"text": None, "error": "The website denied access (HTTP 403)."}):
            result = scamcheck.analyze_input(
                "text", "", "https://example.org/apply"
            )

        self.assertNotIn("Likely Safe", result.values())
        self.assertIn("HTTP 403", result["error"])
        self.assertEqual(result["coverage"]["status"], "insufficient")
        self.assertIn("url", result["coverage"]["unavailable"])
        self.assertNotIn("uploaded_files", result["coverage"]["unavailable"])


if __name__ == "__main__":
    unittest.main()
