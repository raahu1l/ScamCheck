import unittest
from unittest.mock import Mock, patch

import requests

import scamcheck


def response(status=200, html="", content_type="text/html; charset=utf-8"):
    body = html.encode("utf-8") if isinstance(html, str) else html
    value = Mock(status_code=status, text=body.decode("utf-8", errors="replace"), headers={"Content-Type": content_type})
    value.iter_content = Mock(return_value=iter([body]))
    value.close = Mock()
    return value


class UrlExtractionTests(unittest.TestCase):
    def test_extracts_readable_company_page(self):
        html = "<html><title>Careers</title><nav>Menu</nav><main>" + ("Internship responsibilities and application details. " * 4) + "</main></html>"
        with patch.object(scamcheck, "safe_get", return_value=response(html=html)):
            result = scamcheck.scrape_generic_page_result("https://example.org/careers")
        self.assertIsNone(result["error"])
        self.assertIn("Internship responsibilities", result["text"])
        self.assertNotIn("Menu", result["text"])
        self.assertEqual(result["http_status"], 200)

    def test_distinguishes_http_403_from_empty_content(self):
        with patch.object(scamcheck, "safe_get", return_value=response(403, "Denied")):
            result = scamcheck.scrape_generic_page_result("https://example.org")
        self.assertIsNone(result["text"])
        self.assertIn("HTTP 403", result["error"])
        self.assertIn("denied automated access", result["error"])

    def test_redirect_is_reported_without_following(self):
        with patch.object(scamcheck, "safe_get", return_value=response(302, "", "text/html")) as get:
            result = scamcheck.scrape_generic_page_result("https://example.org")
        self.assertIn("redirect", result["error"])
        get.assert_called_once()

    def test_distinguishes_javascript_heavy_and_short_pages(self):
        html = "<html><script>window.app = true</script><main>Loading application...</main></html>"
        with patch.object(scamcheck, "safe_get", return_value=response(html=html)):
            result = scamcheck.scrape_generic_page_result("https://example.org")
        self.assertIn("may require JavaScript", result["error"])

    def test_reports_unsupported_response_content_type(self):
        with patch.object(scamcheck, "safe_get", return_value=response(content_type="application/pdf")):
            result = scamcheck.scrape_generic_page_result("https://example.org")
        self.assertIn("unsupported content", result["error"])

    def test_reports_timeout_actionably(self):
        with patch.object(scamcheck, "safe_get", side_effect=requests.Timeout):
            result = scamcheck.scrape_generic_page_result("https://example.org")
        self.assertIn("timed out", result["error"])
        self.assertIsNone(result["text"])

    def test_safe_get_keeps_validation_and_disables_redirect_following(self):
        with patch.object(scamcheck, "validate_url", return_value=(True, "")), patch.object(
            scamcheck.requests, "get", return_value=response()
        ) as get:
            scamcheck.safe_get("https://example.org")
        self.assertFalse(get.call_args.kwargs["allow_redirects"])
        self.assertEqual(get.call_args.kwargs["timeout"], 8)
        self.assertTrue(get.call_args.kwargs["stream"])
        self.assertIn("User-Agent", get.call_args.kwargs["headers"])
        get.return_value.close.assert_called_once()

    def test_safe_get_rejects_large_content_length_without_buffering(self):
        large = response()
        large.headers["Content-Length"] = str(scamcheck.MAX_URL_RESPONSE_BYTES + 1)
        with patch.object(scamcheck, "validate_url", return_value=(True, "")), patch.object(
            scamcheck.requests, "get", return_value=large
        ):
            with self.assertRaises(scamcheck.URLResponseTooLarge):
                scamcheck.safe_get("https://example.org")
        large.iter_content.assert_not_called()
        large.close.assert_called_once()

    def test_safe_get_rejects_chunked_body_over_limit(self):
        oversized = b"x" * (scamcheck.MAX_URL_RESPONSE_BYTES + 1)
        large = response(html=oversized)
        with patch.object(scamcheck, "validate_url", return_value=(True, "")), patch.object(
            scamcheck.requests, "get", return_value=large
        ):
            with self.assertRaises(scamcheck.URLResponseTooLarge):
                scamcheck.safe_get("https://example.org")
        large.close.assert_called_once()

    def test_oversized_page_returns_actionable_retrieval_error(self):
        with patch.object(scamcheck, "safe_get", side_effect=scamcheck.URLResponseTooLarge):
            result = scamcheck.scrape_generic_page_result("https://example.org")
        self.assertIsNone(result["text"])
        self.assertIn("2 MB retrieval limit", result["error"])

    def test_safe_get_rejects_private_destination_before_request(self):
        with patch.object(scamcheck, "validate_url", return_value=(False, "Private or internal network URLs are not allowed.")), patch.object(
            scamcheck.requests, "get"
        ) as get:
            with self.assertRaisesRegex(ValueError, "Private or internal"):
                scamcheck.safe_get("https://internal.example")
        get.assert_not_called()

    def test_google_form_http_failure_has_form_specific_error(self):
        with patch.object(scamcheck, "safe_get", return_value=response(403, "Denied")):
            result = scamcheck.scrape_google_form("https://docs.google.com/forms/d/e/example/viewform")
        self.assertFalse(result["flag"])
        self.assertEqual(result["all_questions"], [])
        self.assertIn("Google Form denied automated access", result["error"])


if __name__ == "__main__":
    unittest.main()
