import io
import unittest
from unittest.mock import patch

import scamcheck
from app import app


LEGIT_TEXT = (
    "The internship includes a defined engineering role, supervised project work, "
    "weekly mentoring, an eight week schedule, an interview, and an official "
    "application process with no application fee."
)


class PartialUploadAnalysisTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

    def extract(self, files):
        return self.client.post(
            "/extract",
            data={"files": files},
            content_type="multipart/form-data",
        )

    def analyze(self, content="", url=None, unavailable_sources=None):
        with patch.object(
            scamcheck,
            "call_groq_contextual",
            return_value={"contextual_flag": False, "available": True, "flags_triggered": []},
        ):
            return self.client.post(
                "/analyze",
                json={
                    "type": "text",
                    "content": content,
                    "url": url,
                    "unavailable_sources": unavailable_sources or [],
                },
            )

    @staticmethod
    def success_file(filename, text=LEGIT_TEXT):
        return (io.BytesIO(text.encode("utf-8")), filename, "text/plain")

    @staticmethod
    def failed_file(filename):
        return (io.BytesIO(b"not a supported document"), filename, "application/octet-stream")

    def test_all_uploaded_files_successful_can_complete_analysis(self):
        response = self.extract([
            self.success_file("first.txt", LEGIT_TEXT),
            self.success_file("second.txt", "The position has a clear selection process and documented responsibilities."),
        ])
        files = response.get_json()["files"]
        self.assertEqual([file["status"] for file in files], ["success", "success"])

        analysis = self.analyze("\n\n".join(file["text"] for file in files)).get_json()
        self.assertEqual(analysis["coverage"]["status"], "complete")
        self.assertEqual(analysis["verdict"], "Likely Safe")

    def test_one_success_and_one_failed_file_can_continue_with_partial_coverage(self):
        files = self.extract([
            self.success_file("usable.txt"),
            self.failed_file("broken.exe"),
        ]).get_json()["files"]
        source_errors = [{"filename": file["filename"], "error": file["error"]}
                         for file in files if file["status"] == "error"]

        result = self.analyze(files[0]["text"], unavailable_sources=source_errors).get_json()
        self.assertEqual(result["verdict"], "Caution")
        self.assertEqual(result["verdict_reason"], "incomplete_analysis")
        self.assertEqual(result["coverage"]["status"], "partial")
        self.assertEqual(result["coverage"]["unavailable_sources"][0]["filename"], "broken.exe")

    def test_multiple_successful_and_failed_files_preserve_each_failure(self):
        files = self.extract([
            self.success_file("one.txt"),
            self.failed_file("two.exe"),
            self.success_file("three.txt", "This document describes the role's supervised weekly training and review process."),
            self.failed_file("four.pdf"),
        ]).get_json()["files"]
        source_errors = [{"filename": file["filename"], "error": file["error"]}
                         for file in files if file["status"] == "error"]
        usable_text = "\n\n".join(file["text"] for file in files if file["status"] == "success")

        result = self.analyze(usable_text, unavailable_sources=source_errors).get_json()
        self.assertEqual(result["coverage"]["status"], "partial")
        self.assertEqual([source["filename"] for source in result["coverage"]["unavailable_sources"]], ["two.exe", "four.pdf"])
        self.assertEqual(result["verdict"], "Caution")

    def test_all_files_failed_and_no_other_content_is_blocked(self):
        files = self.extract([self.failed_file("bad.exe"), self.failed_file("bad2.exe")]).get_json()["files"]
        self.assertTrue(all(file["status"] == "error" for file in files))

        response = self.client.post("/analyze", json={
            "type": "text",
            "content": "",
            "url": None,
            "unavailable_sources": [
                {"filename": file["filename"], "error": file["error"]}
                for file in files
            ],
        })
        self.assertEqual(response.status_code, 400)
        self.assertIn("No usable content remains", response.get_json()["error"])

    def test_failed_file_with_pasted_text_can_continue_as_partial(self):
        source_errors = [{"filename": "broken.pdf", "error": "PDF could not be read."}]
        result = self.analyze(LEGIT_TEXT, unavailable_sources=source_errors).get_json()
        self.assertEqual(result["coverage"]["status"], "partial")
        self.assertEqual(result["verdict"], "Caution")
        self.assertEqual(result["verdict_reason"], "incomplete_analysis")

    def test_failed_file_with_usable_url_can_continue_as_partial(self):
        source_errors = [{"filename": "broken.pdf", "error": "PDF could not be read."}]
        page_text = "A detailed opportunity page describes the role, eligibility, interview, schedule, mentoring, and application process."
        with patch.object(scamcheck, "scrape_generic_page_result", return_value={"text": page_text, "error": None, "http_status": 200}):
            response = self.analyze(url="https://example.org/opportunity", unavailable_sources=source_errors)
        result = response.get_json()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(result["coverage"]["status"], "partial")
        self.assertEqual(result["coverage"]["unavailable_sources"][0]["filename"], "broken.pdf")

    def test_high_risk_from_successfully_extracted_evidence_is_preserved(self):
        evidence = (
            "Welcome letter. Selected for the internship program. Batch code ABC. "
            "Contact applicant@gmail.com for details about the application process."
        )
        result = self.analyze(
            evidence,
            unavailable_sources=[{"filename": "missing.docx", "error": "Unreadable file."}],
        ).get_json()
        self.assertEqual(result["coverage"]["status"], "partial")
        self.assertEqual(result["verdict"], "High Risk")
        self.assertEqual(result["verdict_reason"], "risk_signals")

    def test_incomplete_analysis_without_warning_signals_is_caution(self):
        result = self.analyze(
            LEGIT_TEXT,
            unavailable_sources=[{"filename": "unreadable.png", "error": "OCR failed."}],
        ).get_json()
        self.assertEqual(result["verdict"], "Caution")
        self.assertEqual(result["verdict_reason"], "incomplete_analysis")
        self.assertIn("uploaded_files", result["coverage"]["unavailable"])


if __name__ == "__main__":
    unittest.main()
