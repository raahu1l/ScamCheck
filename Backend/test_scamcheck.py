import json
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import scamcheck


def groq_response(contextual_flag=False, flags=None, advice="Verify details independently."):
    payload = {
        "contextual_flag": contextual_flag,
        "flags_triggered": flags or [],
        "follow_up_question": "Can you confirm this on the organization's official site?",
        "advice": advice,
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

    def test_contextual_flag_without_matching_submitted_evidence_is_ignored(self):
        self.groq_create.return_value = groq_response(
            True,
            ["payment request: applicants must pay a 9,999 rupee security deposit"],
        )
        text = (
            "A detailed opportunity description with responsibilities, qualifications, "
            "duration, application steps, and a contact process. Applicants will be reviewed by the team."
        )
        result = scamcheck.analyze_input("text", text)

        self.assertEqual(result["verdict"], "Likely Safe")
        self.assertFalse(result["contextual"]["contextual_flag"])
        self.assertEqual(result["contextual"]["flags_triggered"], [])
        self.assertEqual(result["coverage"]["status"], "complete")

    def test_contextual_flag_with_exact_submitted_evidence_is_preserved(self):
        self.groq_create.return_value = groq_response(
            True,
            ["urgency: register within 24 hours"],
        )
        text = (
            "Please register within 24 hours. A detailed opportunity description with "
            "responsibilities, qualifications, duration, application steps, and a contact process."
        )
        result = scamcheck.analyze_input("text", text)

        self.assertTrue(result["contextual"]["contextual_flag"])
        self.assertEqual(result["contextual"]["flags_triggered"], ["urgency: register within 24 hours"])
        self.assertEqual(result["verdict"], "Caution")

    def test_required_administrative_fee_is_caution_even_if_groq_misses_the_flag(self):
        self.groq_create.return_value = groq_response(
            False,
            [],
        )
        text = (
            "A one-time administrative fee is required. Fee options are INR 199 and INR 299. "
            "The offer letter and internship access are provided after registration. "
            "The email describes documentation and certification benefits."
        )
        result = scamcheck.analyze_input("text", text)

        self.assertEqual(result["verdict"], "Caution")
        self.assertEqual(result["verdict_reason"], "risk_signals")
        self.assertFalse(result["structural"]["flag"])
        self.assertFalse(result["technical"]["flag"])
        self.assertTrue(result["contextual"]["deterministic_flag"])
        self.assertIn("administrative fee is required", result["contextual"]["flags_triggered"][0])
        self.assertIn("fee is required", result["contextual"]["advice"])

    def test_optional_certificate_fee_and_unconfirmed_fee_list_are_not_required_payment(self):
        self.groq_create.return_value = groq_response(False, [])
        text = (
            "The opportunity describes documentation support. Optional certification services "
            "are available for INR 199 or INR 299. Applicants can choose whether to purchase them."
        )
        result = scamcheck.analyze_input("text", text)

        self.assertEqual(result["verdict"], "Likely Safe")
        self.assertFalse(result["contextual"]["deterministic_flag"])
        self.assertEqual(result["contextual"]["flags_triggered"], [])

        disclosed_only = scamcheck.analyze_input(
            "text",
            "The email lists administrative fee options of INR 199 and INR 299. "
            "It provides role responsibilities, eligibility, an interview stage, and application details.",
        )
        self.assertEqual(disclosed_only["verdict"], "Likely Safe")
        self.assertFalse(disclosed_only["contextual"]["deterministic_flag"])
        self.assertEqual(
            scamcheck.detect_required_payment_evidence("Applicants must pay attention to the fee schedule."),
            [],
        )

    def test_unfounded_fee_claim_in_advice_is_not_displayed_as_evidence(self):
        self.groq_create.return_value = groq_response(
            False,
            [],
            advice="The posting requests an upfront fee; verify before paying.",
        )
        result = scamcheck.analyze_input(
            "text",
            "A detailed internship description lists engineering duties, eligibility, an interview, "
            "and a published application process. Applicants are reviewed by the team.",
        )

        self.assertEqual(result["verdict"], "Likely Safe")
        self.assertFalse(result["contextual"]["contextual_flag"])
        self.assertIn("does not contain a confirmed required-fee statement", result["contextual"]["advice"])

    def test_required_fee_signal_survives_groq_failure_as_partial_caution(self):
        self.groq_create.side_effect = RuntimeError("Groq unavailable")
        result = scamcheck.analyze_input(
            "text",
            "A one-time administrative fee is required before registration. "
            "The internship has documented responsibilities, eligibility, and an application process.",
        )

        self.assertEqual(result["verdict"], "Caution")
        self.assertEqual(result["verdict_reason"], "risk_signals")
        self.assertEqual(result["coverage"]["status"], "partial")
        self.assertTrue(result["contextual"]["deterministic_flag"])

    def test_scholarship_fee_evidence_is_a_warning(self):
        self.groq_create.return_value = groq_response(
            True,
            ["payment request: applicants must pay a registration fee of INR 750"],
        )
        result = scamcheck.analyze_input(
            "text",
            "Scholarship applicants must pay a registration fee of INR 750 to reserve a place. "
            "The program offers mentoring and a published selection schedule.",
        )

        self.assertEqual(result["verdict"], "Caution")
        self.assertEqual(result["contextual"]["flags_triggered"], [
            "payment request: applicants must pay a registration fee of INR 750"
        ])

    def test_referral_and_instant_selection_are_grounded_warnings(self):
        scenarios = [
            (
                "Referral incentive",
                "Refer two friends to receive a bonus after each registration.",
                "referral incentive: refer two friends to receive a bonus",
            ),
            (
                "Instant selection",
                "You are selected immediately without an interview or assessment.",
                "recruitment process: selected immediately without an interview or assessment",
            ),
        ]
        for label, evidence, finding in scenarios:
            with self.subTest(label=label):
                self.groq_create.return_value = groq_response(True, [finding])
                result = scamcheck.analyze_input(
                    "text",
                    evidence + " The opportunity includes a detailed role description and a contact process.",
                )
                self.assertEqual(result["verdict"], "Caution")
                self.assertEqual(result["contextual"]["flags_triggered"], [finding])

    def test_legitimate_gmail_contact_is_not_high_risk_by_itself(self):
        result = scamcheck.analyze_input(
            "text",
            "A detailed internship with coding and testing duties and an interview process. "
            "Questions may be sent to coordinator@gmail.com.",
        )

        self.assertEqual(result["verdict"], "Caution")
        self.assertTrue(result["technical"]["flag"])
        self.assertFalse(result["structural"]["flag"])
        self.assertFalse(result["contextual"]["contextual_flag"])

    def test_high_salary_without_other_warning_is_not_a_scam_signal(self):
        result = scamcheck.analyze_input(
            "text",
            "The role pays a salary of INR 180,000 per month. Responsibilities include "
            "leading a team, reviewing work, and reporting results. Applicants complete an interview.",
        )

        self.assertEqual(result["verdict"], "Likely Safe")
        self.assertFalse(result["structural"]["flag"])
        self.assertFalse(result["technical"]["flag"])

    def test_urgent_but_legitimate_deadline_is_not_automatically_flagged(self):
        result = scamcheck.analyze_input(
            "text",
            "Applications close on 30 June 2026. The posting lists role duties, eligibility, "
            "an interview stage, and a contact process for questions.",
        )

        self.assertEqual(result["verdict"], "Likely Safe")
        self.assertFalse(result["contextual"]["contextual_flag"])
        self.assertEqual(result["contextual"]["flags_triggered"], [])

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
