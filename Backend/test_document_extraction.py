import io
import json
import os
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pymupdf as fitz
from docx import Document
from PIL import Image

import document_extraction as extraction
import scamcheck
from app import app


def make_pdf(text="A complete opportunity posting with responsibilities, eligibility, process, and contact information."):
    document = fitz.open()
    page = document.new_page()
    if text:
        page.insert_text((72, 72), text)
    data = document.tobytes()
    document.close()
    return data


def make_scanned_pdf(page_count=2):
    document = fitz.open()
    for _ in range(page_count):
        document.new_page()
    data = document.tobytes()
    document.close()
    return data


def make_docx(text="Internship details and application steps."):
    document = Document()
    if text:
        document.add_paragraph(text)
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def make_image(format_name="PNG"):
    image = Image.new("RGB", (30, 30), "white")
    buffer = io.BytesIO()
    image.save(buffer, format=format_name)
    return buffer.getvalue()


class DocumentExtractionTests(unittest.TestCase):
    def test_extracts_normal_pdf_text(self):
        result = extraction.extract_document("posting.pdf", "application/pdf", make_pdf())
        self.assertEqual(result["status"], "success")
        self.assertIn("opportunity posting", result["text"])
        self.assertFalse(result["ocr_used"])

    def test_extracts_docx_text(self):
        result = extraction.extract_document(
            "posting.docx",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            make_docx(),
        )
        self.assertEqual(result["status"], "success")
        self.assertIn("Internship details", result["text"])

    def test_extracts_txt_text(self):
        result = extraction.extract_document("posting.txt", "text/plain", b"Opportunity details in UTF-8.")
        self.assertEqual(result["status"], "success")
        self.assertEqual(result["text"], "Opportunity details in UTF-8.")

    def test_png_ocr_is_mocked(self):
        with patch.object(extraction, "_run_ocr", return_value="Recognized posting text") as ocr:
            result = extraction.extract_document("scan.png", "image/png", make_image("PNG"))
        self.assertEqual(result["status"], "success")
        self.assertTrue(result["ocr_used"])
        ocr.assert_called_once()

    def test_jpg_ocr_is_mocked(self):
        with patch.object(extraction, "_run_ocr", return_value="Recognized JPG text"):
            result = extraction.extract_document("scan.jpg", "image/jpeg", make_image("JPEG"))
        self.assertEqual(result["status"], "success")
        self.assertIn("Recognized JPG", result["text"])

    def test_missing_tesseract_has_actionable_error(self):
        with patch.dict("os.environ", {}, clear=True), patch("document_extraction.sys.platform", "linux"), patch(
            "document_extraction.shutil.which", return_value=None
        ), patch("document_extraction.os.path.isfile", return_value=False):
            result = extraction.extract_document("scan.png", "image/png", make_image("PNG"))
        self.assertEqual(result["status"], "error")
        self.assertIn("Tesseract OCR executable was not found", result["error"])
        self.assertIn("TESSERACT_CMD", result["error"])

    def test_explicit_tesseract_command_takes_precedence(self):
        import pytesseract

        configured = r"C:\tools\tesseract.exe"
        with patch.dict(os.environ, {"TESSERACT_CMD": configured}, clear=True), patch(
            "document_extraction.shutil.which", return_value="from-path.exe"
        ) as which, patch.object(pytesseract.pytesseract, "tesseract_cmd", "initial.exe"), patch.object(
            pytesseract, "image_to_string", return_value="Recognized text"
        ):
            result = extraction.extract_document("scan.png", "image/png", make_image("PNG"))
            self.assertEqual(pytesseract.pytesseract.tesseract_cmd, configured)
        self.assertEqual(result["status"], "success")
        which.assert_not_called()

    def test_tesseract_is_found_on_path(self):
        import pytesseract

        path_command = r"C:\OCR\tesseract.exe"
        with patch.dict(os.environ, {}, clear=True), patch("document_extraction.sys.platform", "linux"), patch(
            "document_extraction.shutil.which", return_value=path_command
        ), patch.object(pytesseract.pytesseract, "tesseract_cmd", "initial.exe"), patch.object(
            pytesseract, "image_to_string", return_value="Recognized text"
        ):
            result = extraction.extract_document("scan.png", "image/png", make_image("PNG"))
            self.assertEqual(pytesseract.pytesseract.tesseract_cmd, path_command)
        self.assertEqual(result["status"], "success")

    def test_windows_common_installation_path_is_supported(self):
        import pytesseract

        install_dir = r"C:\Program Files\Tesseract-OCR"
        expected = os.path.join(install_dir, "tesseract.exe")
        with patch.dict(os.environ, {"ProgramFiles": install_dir}, clear=True), patch(
            "document_extraction.sys.platform", "win32"
        ), patch("document_extraction.shutil.which", return_value=None), patch(
            "document_extraction.os.path.isfile", side_effect=lambda candidate: candidate == expected
        ), patch.object(pytesseract.pytesseract, "tesseract_cmd", "initial.exe"), patch.object(
            pytesseract, "image_to_string", return_value="Recognized text"
        ):
            result = extraction.extract_document("scan.png", "image/png", make_image("PNG"))
            self.assertEqual(pytesseract.pytesseract.tesseract_cmd, expected)
        self.assertEqual(result["status"], "success")

    def test_windows_install_directory_can_be_configured(self):
        import pytesseract

        install_dir = r"D:\OCR Runtime"
        expected = os.path.join(install_dir, "tesseract.exe")
        with patch.dict(os.environ, {"TESSERACT_INSTALL_DIR": install_dir}, clear=True), patch(
            "document_extraction.sys.platform", "win32"
        ), patch("document_extraction.shutil.which", return_value=None), patch(
            "document_extraction.os.path.isfile", return_value=True
        ), patch.object(pytesseract.pytesseract, "tesseract_cmd", "initial.exe"), patch.object(
            pytesseract, "image_to_string", return_value="Recognized text"
        ):
            result = extraction.extract_document("scan.png", "image/png", make_image("PNG"))
            self.assertEqual(pytesseract.pytesseract.tesseract_cmd, expected)
        self.assertEqual(result["status"], "success")

    def test_invalid_explicit_tesseract_command_fails_without_crashing(self):
        import pytesseract

        with patch.dict(os.environ, {"TESSERACT_CMD": r"C:\missing\tesseract.exe"}), patch.object(
            pytesseract, "image_to_string", side_effect=pytesseract.TesseractNotFoundError()
        ):
            result = extraction.extract_document("scan.png", "image/png", make_image("PNG"))
        self.assertEqual(result["status"], "error")
        self.assertIn("Tesseract OCR executable was not found", result["error"])

    def test_ocr_timeout_has_actionable_error(self):
        import pytesseract

        with patch.dict(os.environ, {"TESSERACT_CMD": r"C:\tools\tesseract.exe"}), patch.object(
            extraction, "OCR_TIMEOUT_SECONDS", 23
        ), patch.object(
            pytesseract, "image_to_string", side_effect=RuntimeError("Tesseract process timeout")
        ):
            result = extraction.extract_document("scan.png", "image/png", make_image("PNG"))
        self.assertEqual(result["status"], "error")
        self.assertIn("OCR took longer than 23 seconds while processing image", result["error"])

    def test_pdf_ocr_timeout_names_the_page_and_uses_configured_limit(self):
        import pytesseract

        with patch.dict(os.environ, {"TESSERACT_CMD": r"C:\tools\tesseract.exe"}), patch.object(
            extraction, "OCR_TIMEOUT_SECONDS", 37
        ), patch.object(
            pytesseract, "image_to_string", side_effect=RuntimeError("Tesseract process timeout")
        ) as ocr:
            result = extraction.extract_document("scan.pdf", "application/pdf", make_scanned_pdf(2))
        self.assertEqual(result["status"], "error")
        self.assertIn("37 seconds", result["error"])
        self.assertIn("scanned PDF page 1 of 2", result["error"])
        self.assertEqual(ocr.call_args.kwargs["timeout"], 37)

    def test_scanned_pdf_ocr_is_mocked(self):
        with patch.object(extraction, "_run_ocr", return_value="OCR from scanned page") as ocr:
            result = extraction.extract_document("scan.pdf", "application/pdf", make_pdf(""))
        self.assertEqual(result["status"], "success")
        self.assertTrue(result["ocr_used"])
        ocr.assert_called_once()

    def test_multi_page_scanned_pdf_ocr_runs_once_per_page_and_combines_text(self):
        with patch.object(extraction, "_run_ocr", side_effect=["First scanned page", "Second scanned page"]) as ocr:
            result = extraction.extract_document("scan.pdf", "application/pdf", make_scanned_pdf(2))

        self.assertEqual(result["status"], "success")
        self.assertTrue(result["ocr_used"])
        self.assertEqual(result["text"], "First scanned page\nSecond scanned page")
        self.assertEqual(ocr.call_count, 2)
        self.assertEqual([call.kwargs["context"] for call in ocr.call_args_list], [
            "scanned PDF page 1 of 2", "scanned PDF page 2 of 2",
        ])
        self.assertTrue(all(call.args[0].mode == "L" for call in ocr.call_args_list))

    def test_multi_page_scanned_pdf_obeys_total_document_timeout(self):
        elapsed = [0.0]

        def slow_page_ocr(*_args, **_kwargs):
            elapsed[0] += 31.0
            return "OCR page"

        with patch.object(extraction, "OCR_DOCUMENT_TIMEOUT_SECONDS", 30), patch.object(
            extraction.time, "monotonic", side_effect=lambda: elapsed[0]
        ), patch.object(extraction, "_run_ocr", side_effect=slow_page_ocr) as ocr:
            result = extraction.extract_document("scan.pdf", "application/pdf", make_scanned_pdf(2))

        self.assertEqual(result["status"], "error")
        self.assertIn("30-second document limit", result["error"])
        self.assertIn("before page 2 of 2", result["error"])
        self.assertEqual(ocr.call_count, 1)

    def test_pdf_ocr_rejects_excessive_render_dimensions_before_allocation(self):
        with patch.object(extraction, "MAX_OCR_PDF_PAGE_PIXELS", 1000), patch.object(
            extraction, "_run_ocr"
        ) as ocr:
            result = extraction.extract_document("large-page.pdf", "application/pdf", make_scanned_pdf(1))

        self.assertEqual(result["status"], "error")
        self.assertIn("too large to OCR safely", result["error"])
        ocr.assert_not_called()

    def test_ocr_timeout_configuration_is_bounded(self):
        with patch.dict(os.environ, {"SCAMCHECK_OCR_TIMEOUT_SECONDS": "900"}):
            self.assertEqual(extraction._bounded_timeout("SCAMCHECK_OCR_TIMEOUT_SECONDS", 45, 5, 120), 120)
        with patch.dict(os.environ, {"SCAMCHECK_OCR_DOCUMENT_TIMEOUT_SECONDS": "invalid"}):
            self.assertEqual(extraction._bounded_timeout("SCAMCHECK_OCR_DOCUMENT_TIMEOUT_SECONDS", 120, 30, 300), 120)

    def test_empty_and_corrupted_files_fail_clearly(self):
        empty = extraction.extract_document("empty.txt", "text/plain", b"")
        corrupt = extraction.extract_document("broken.pdf", "application/pdf", b"%PDF-not a valid pdf")
        self.assertEqual(empty["status"], "error")
        self.assertIn("empty", empty["error"].lower())
        self.assertEqual(corrupt["status"], "error")
        self.assertTrue(corrupt["error"])

    def test_empty_docx_is_not_reported_as_success(self):
        result = extraction.extract_document(
            "empty.docx",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            make_docx(""),
        )
        self.assertEqual(result["status"], "error")
        self.assertIn("no readable text", result["error"])

    def test_unsupported_extension_and_mismatched_mime_fail(self):
        unsupported = extraction.extract_document("posting.exe", "application/octet-stream", b"MZ")
        mismatch = extraction.extract_document("posting.txt", "image/png", b"plain text")
        self.assertEqual(unsupported["status"], "error")
        self.assertIn("Unsupported", unsupported["error"])
        self.assertEqual(mismatch["status"], "error")
        self.assertIn("does not match", mismatch["error"])

    def test_oversized_file_fails(self):
        result = extraction.extract_document("large.txt", "text/plain", b"x" * (extraction.MAX_FILE_BYTES + 1))
        self.assertEqual(result["status"], "error")
        self.assertIn("8 MB", result["error"])

    def test_multiple_files_keep_success_and_failure_statuses(self):
        response = app.test_client().post(
            "/extract",
            data={
                "files": [
                    (io.BytesIO(b"Valid posting text"), "good.txt", "text/plain"),
                    (io.BytesIO(b"bad"), "unsupported.exe", "application/octet-stream"),
                ]
            },
            content_type="multipart/form-data",
        )
        payload = response.get_json()
        self.assertEqual(response.status_code, 200)
        self.assertEqual([item["status"] for item in payload["files"]], ["success", "error"])

    def test_bright_layer_two_screenshot_ocr_fee_warning_reaches_verdict(self):
        screenshot_text = [
            (
                "Bright Layer Internship. A one-time administrative fee is required. "
                "Fee options are INR 199 and INR 299. Offer letter and internship access "
                "are provided after registration."
            ),
            (
                "The supplied email does not document a stipend. Documentation support "
                "and certification benefits are described."
            ),
        ]
        contextual_response = {
            "contextual_flag": True,
            "flags_triggered": [
                "payment request: applicants must provide INR 199 or INR 299 before access"
            ],
            "finding_sources": [],
            "advice": "The posting requests a fee and recommends verification before paying.",
            "follow_up_question": "Can the organization confirm the required fee through its official channel?",
        }
        groq_response = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(
            content=json.dumps(contextual_response)
        ))])
        groq_client = SimpleNamespace(chat=SimpleNamespace(
            completions=SimpleNamespace(create=Mock(return_value=groq_response))
        ))
        client = app.test_client()
        with patch.object(extraction, "_run_ocr", side_effect=screenshot_text), patch(
            "scamcheck.client", groq_client
        ):
            extracted_response = client.post(
                "/extract",
                data={"files": [
                    (io.BytesIO(make_image("PNG")), "bright-layer-1.png", "image/png"),
                    (io.BytesIO(make_image("PNG")), "bright-layer-2.png", "image/png"),
                ]},
                content_type="multipart/form-data",
            )
            extracted_files = extracted_response.get_json()["files"]
            self.assertEqual([item["status"] for item in extracted_files], ["success", "success"])
            analysis_response = client.post("/analyze", json={"sources": [
                {
                    "id": f"bright-shot-{index}",
                    "name": item["filename"],
                    "type": "document",
                    "status": "success",
                    "content": item["text"],
                }
                for index, item in enumerate(extracted_files, start=1)
            ]})

        result = analysis_response.get_json()
        self.assertEqual(analysis_response.status_code, 200)
        self.assertEqual(result["verdict"], "Caution")
        self.assertEqual(result["verdict_reason"], "risk_signals")
        self.assertFalse(result["structural"]["flag"])
        self.assertFalse(result["technical"]["flag"])
        self.assertTrue(result["contextual"]["contextual_flag"])
        self.assertNotIn(contextual_response["flags_triggered"][0], result["contextual"]["flags_triggered"])
        payment_finding = next(
            item for item in result["contextual"]["finding_attributions"]
            if item["finding"].startswith("required payment:")
        )
        self.assertEqual(payment_finding["source_ids"], ["bright-shot-1"])
        self.assertEqual(payment_finding["attribution_status"], "verified")
        self.assertIn("requests a fee", result["contextual"]["advice"])

    def test_existing_analyze_api_still_accepts_text_and_url(self):
        content = "A detailed internship opportunity with responsibilities, eligibility, and application steps."
        with patch("app.analyze_input", return_value={"verdict": "Caution", "coverage": {"status": "complete"}}) as analyze:
            response = app.test_client().post(
                "/analyze",
                json={"type": "text", "content": content, "url": "https://example.org/apply"},
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["verdict"], "Caution")
        analyze.assert_called_once_with("text", content, "https://example.org/apply")

    def test_unknown_api_route_returns_json_instead_of_html(self):
        response = app.test_client().get("/extract/unknown")
        self.assertEqual(response.status_code, 404)
        self.assertTrue(response.is_json)
        self.assertIn("URL was not found", response.get_json()["error"])

    def test_existing_text_and_url_are_analyzed_together_once(self):
        pasted = "Pasted posting details describe the internship role and eligibility."
        scraped = "Retrieved posting details from the application page include the review and application process."
        contextual = {"contextual_flag": False, "available": True, "flags_triggered": []}
        with patch("scamcheck.scrape_generic_page_result", return_value={"text": scraped, "error": None, "http_status": 200}), patch(
            "scamcheck.call_groq_contextual", return_value=contextual
        ) as groq_call:
            result = scamcheck.analyze_input(
                "text", pasted, "https://example.org/apply"
            )

        self.assertEqual(result["coverage"]["status"], "complete")
        self.assertEqual(groq_call.call_count, 1)
        self.assertIn(pasted, groq_call.call_args.args[0])
        self.assertIn(scraped, groq_call.call_args.args[0])


if __name__ == "__main__":
    unittest.main()
