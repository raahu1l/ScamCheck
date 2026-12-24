import unittest
import gzip
from io import BytesIO
from unittest.mock import Mock, patch

import requests
from urllib3.response import HTTPResponse

import scamcheck
from app import app


def response(status=200, html="", content_type="text/html; charset=utf-8"):
    body = html.encode("utf-8") if isinstance(html, str) else html
    value = Mock(status_code=status, text=body.decode("utf-8", errors="replace"), headers={"Content-Type": content_type})
    value.iter_content = Mock(return_value=iter([body]))
    value.close = Mock()
    return value


def streamed_response(status=200, html=b"", content_type="text/html; charset=utf-8", content_length=None, compressed=False):
    value = requests.Response()
    value.status_code = status
    value.headers = {"Content-Type": content_type}
    wire_body = gzip.compress(html) if compressed else html
    if compressed:
        value.headers["Content-Encoding"] = "gzip"
    value.headers["Content-Length"] = str(content_length if content_length is not None else len(wire_body))
    value.raw = HTTPResponse(
        body=BytesIO(wire_body),
        headers=value.headers,
        preload_content=False,
    )
    return value


class UrlExtractionTests(unittest.TestCase):
    def test_example_com_style_streamed_html_is_read_and_extracted(self):
        html = (
            b"<html><head><title>Example Domain</title></head><body>"
            b"<h1>Example Domain</h1><p>This domain is for use in documentation examples "
            b"without needing permission. Avoid use in operations.</p></body></html>"
        )
        with patch.object(scamcheck, "validate_url", return_value=(True, "")), patch.object(
            scamcheck.requests, "get", return_value=streamed_response(html=html)
        ):
            result = scamcheck.scrape_generic_page_result("https://example.com/")
        self.assertIsNone(result["error"])
        self.assertEqual(result["http_status"], 200)
        self.assertIn("Example Domain", result["text"])
        self.assertIn("documentation examples", result["text"])

    def test_infosys_style_gzip_page_completes_flask_analysis(self):
        main_copy = (
            "Infosys provides consulting, digital services, and company information. "
            "Explore services, careers, announcements, and business insights. "
        ) * 110
        html = (
            "<html><head><title>Infosys - Consulting</title></head>"
            "<body><script>window.siteConfig = 'boilerplate';</script>"
            "<nav>Skip to main content Skip to footer Chat New Chat</nav>"
            f"<main><h1>Navigate your next</h1><p>{main_copy}</p></main>"
            "<footer>Privacy and legal links</footer></body></html>"
        ).encode("utf-8")
        response = streamed_response(
            html=html,
            content_type="text/html;charset=utf-8",
            compressed=True,
        )
        with patch.object(scamcheck, "validate_url", return_value=(True, "")), patch.object(
            scamcheck.requests, "get", return_value=response
        ), patch.object(scamcheck, "call_groq_contextual", return_value={
            "contextual_flag": False,
            "flags_triggered": [],
            "finding_sources": [],
            "available": True,
            "advice": "Verify details independently.",
            "follow_up_question": "",
        }):
            result = app.test_client().post("/analyze", json={"sources": [{
                "id": "infosys-site",
                "name": "Infosys website",
                "type": "company_website",
                "url": "https://www.infosys.com/",
                "status": "ready",
            }]})

        self.assertEqual(result.status_code, 200)
        payload = result.get_json()
        self.assertEqual(payload["sources"][0]["status"], "complete")
        self.assertEqual(payload["sources"][0]["content_length"], 5000)
        self.assertIn("Navigate your next", payload["sources"][0]["content"])
        self.assertNotIn("window.siteConfig", payload["sources"][0]["content"])
        self.assertEqual(payload["coverage"]["status"], "complete")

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

    def test_http_403_is_reported_before_reading_an_oversized_body(self):
        blocked = streamed_response(
            status=403,
            html=b"Forbidden",
            content_length=scamcheck.MAX_URL_RESPONSE_BYTES + 1,
        )
        with patch.object(scamcheck, "validate_url", return_value=(True, "")), patch.object(
            scamcheck.requests, "get", return_value=blocked
        ):
            result = scamcheck.scrape_generic_page_result("https://example.com/")
        self.assertIsNone(result["text"])
        self.assertIn("HTTP 403", result["error"])

    def test_empty_streamed_html_is_not_successful_extraction(self):
        with patch.object(scamcheck, "validate_url", return_value=(True, "")), patch.object(
            scamcheck.requests, "get", return_value=streamed_response()
        ):
            result = scamcheck.scrape_generic_page_result("https://example.com/")
        self.assertIsNone(result["text"])
        self.assertIn("not contain enough readable text", result["error"])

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

    def test_reports_connection_failure_actionably(self):
        with patch.object(scamcheck, "safe_get", side_effect=requests.ConnectionError):
            result = scamcheck.scrape_generic_page_result("https://example.com/")
        self.assertIsNone(result["text"])
        self.assertIn("connection", result["error"].lower())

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

    def test_real_streamed_response_over_limit_is_rejected(self):
        huge = streamed_response(
            html=b"x" * (scamcheck.MAX_URL_RESPONSE_BYTES + 1),
            content_length=scamcheck.MAX_URL_RESPONSE_BYTES + 1,
        )
        with patch.object(scamcheck, "validate_url", return_value=(True, "")), patch.object(
            scamcheck.requests, "get", return_value=huge
        ):
            result = scamcheck.scrape_generic_page_result("https://example.com/")
        self.assertIsNone(result["text"])
        self.assertIn("2 MB retrieval limit", result["error"])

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

    def test_multiple_urls_are_processed_independently_with_partial_coverage(self):
        readable = (
            b"<html><main><h1>Opportunity</h1><p>Internship responsibilities, eligibility, "
            b"mentorship, interview process, and application instructions are explained here.</p></main></html>"
        )
        responses = [
            streamed_response(html=readable),
            streamed_response(status=403, html=b"Denied"),
        ]
        client = app.test_client()
        with patch.object(scamcheck, "validate_url", return_value=(True, "")), patch.object(
            scamcheck.requests, "get", side_effect=responses
        ), patch.object(scamcheck, "call_groq_contextual", return_value={
            "contextual_flag": False,
            "flags_triggered": [],
            "finding_sources": [],
            "available": True,
        }):
            response_result = client.post("/analyze", json={"sources": [
                {"id": "site-ok", "name": "Opportunity page", "type": "posting_url", "url": "https://example.com/", "status": "ready"},
                {"id": "site-denied", "name": "Company site", "type": "company_website", "url": "https://example.org/", "status": "ready"},
            ]})

        self.assertEqual(response_result.status_code, 200)
        result = response_result.get_json()
        self.assertEqual(result["coverage"]["status"], "partial")
        self.assertEqual([source["status"] for source in result["sources"]], ["complete", "unavailable"])
        self.assertEqual(result["coverage"]["unavailable_sources"][0]["id"], "site-denied")
        self.assertIn("HTTP 403", result["sources"][1]["error"])


if __name__ == "__main__":
    unittest.main()
