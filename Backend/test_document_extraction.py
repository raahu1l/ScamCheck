import io
import unittest
from unittest.mock import patch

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

    def test_scanned_pdf_ocr_is_mocked(self):
        with patch.object(extraction, "_run_ocr", return_value="OCR from scanned page") as ocr:
            result = extraction.extract_document("scan.pdf", "application/pdf", make_pdf(""))
        self.assertEqual(result["status"], "success")
        self.assertTrue(result["ocr_used"])
        ocr.assert_called_once()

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

    def test_existing_text_and_url_are_analyzed_together_once(self):
        pasted = "Pasted posting details describe the internship role and eligibility."
        scraped = "Retrieved posting details from the application page include the review and application process."
        contextual = {"contextual_flag": False, "available": True, "flags_triggered": []}
        with patch("scamcheck.scrape_generic_page", return_value=scraped), patch(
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
