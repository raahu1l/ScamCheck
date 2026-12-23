"""Temporary, in-memory extraction for supported opportunity documents."""

from io import BytesIO
from pathlib import PurePath
import zipfile

import pymupdf as fitz
from docx import Document
from PIL import Image, UnidentifiedImageError


MAX_FILE_BYTES = 8 * 1024 * 1024
MAX_EXTRACTED_CHARS = 20_000
MAX_PDF_PAGES = 25
MAX_IMAGE_PIXELS = 40_000_000

SUPPORTED_TYPES = {
    ".pdf": {"application/pdf"},
    ".docx": {"application/vnd.openxmlformats-officedocument.wordprocessingml.document"},
    ".txt": {"text/plain"},
    ".png": {"image/png"},
    ".jpg": {"image/jpeg"},
    ".jpeg": {"image/jpeg"},
}


class ExtractionError(Exception):
    """A safe, user-facing extraction failure."""


def _validate_mime(extension, mimetype):
    normalized = (mimetype or "").split(";", 1)[0].strip().lower()
    if normalized and normalized != "application/octet-stream" and normalized not in SUPPORTED_TYPES[extension]:
        raise ExtractionError("The file type does not match its contents or extension.")


def _read_text(data):
    if b"\x00" in data:
        raise ExtractionError("This text file contains binary data and cannot be read as text.")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ExtractionError("The text file is not valid UTF-8 text.") from exc
    if not text.strip():
        raise ExtractionError("The file is empty or contains no readable text.")
    return text


def _read_docx(data):
    if not data.startswith(b"PK"):
        raise ExtractionError("The DOCX file is corrupted or is not a valid Word document.")
    try:
        with zipfile.ZipFile(BytesIO(data)) as archive:
            names = set(archive.namelist())
            if "[Content_Types].xml" not in names or "word/document.xml" not in names:
                raise ExtractionError("The DOCX file is missing its document content.")
            entries = archive.infolist()
            if len(entries) > 2000 or sum(entry.file_size for entry in entries) > 32 * 1024 * 1024:
                raise ExtractionError("The DOCX contents are too large to process safely.")
            if any(entry.file_size > 16 * 1024 * 1024 for entry in entries):
                raise ExtractionError("The DOCX contains an oversized internal file.")
        document = Document(BytesIO(data))
        paragraphs = [paragraph.text for paragraph in document.paragraphs if paragraph.text.strip()]
        for table in document.tables:
            paragraphs.extend(
                " | ".join(cell.text.strip() for cell in row.cells if cell.text.strip())
                for row in table.rows
            )
        text = "\n".join(part for part in paragraphs if part.strip())
    except ExtractionError:
        raise
    except Exception as exc:
        raise ExtractionError("The DOCX file is corrupted or could not be read.") from exc
    if not text.strip():
        raise ExtractionError("The Word document contains no readable text.")
    return text


def _image_from_bytes(data, expected_format=None):
    try:
        image = Image.open(BytesIO(data))
        if expected_format and image.format != expected_format:
            raise ExtractionError("The image contents do not match the file extension.")
        if image.width * image.height > MAX_IMAGE_PIXELS:
            raise ExtractionError("The image dimensions are too large to process safely.")
        image.load()
        return image.convert("RGB")
    except ExtractionError:
        raise
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise ExtractionError("The image is corrupted or unreadable.") from exc


def _run_ocr(image):
    try:
        import pytesseract
        return pytesseract.image_to_string(image)
    except ImportError as exc:
        raise ExtractionError("OCR is unavailable because its Python package is not installed.") from exc
    except Exception as exc:
        raise ExtractionError("OCR could not read this file. Check that Tesseract OCR is installed.") from exc


def _read_pdf(data):
    if not data.startswith(b"%PDF-"):
        raise ExtractionError("The PDF file is corrupted or is not a valid PDF.")
    try:
        document = fitz.open(stream=data, filetype="pdf")
        if document.needs_pass:
            raise ExtractionError("Password-protected PDFs are not supported.")
        if document.page_count == 0:
            raise ExtractionError("The PDF contains no pages.")
        if document.page_count > MAX_PDF_PAGES:
            raise ExtractionError(f"PDFs are limited to {MAX_PDF_PAGES} pages.")

        page_text = [page.get_text("text") for page in document]
        text = "\n".join(page_text).strip()
        if len(text) >= 40:
            return text, False

        ocr_pages = []
        for page in document:
            pixmap = page.get_pixmap(matrix=fitz.Matrix(2, 2), alpha=False)
            image = Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples)
            ocr_pages.append(_run_ocr(image))
        ocr_text = "\n".join(ocr_pages).strip()
        if not ocr_text:
            raise ExtractionError("No readable text was found in the PDF, including OCR results.")
        return ocr_text, True
    except ExtractionError:
        raise
    except Exception as exc:
        raise ExtractionError("The PDF is corrupted or could not be read.") from exc
    finally:
        if "document" in locals():
            document.close()


def extract_document(filename, mimetype, data):
    """Extract a single uploaded file without writing it to persistent storage."""
    safe_name = PurePath(filename or "").name
    extension = PurePath(safe_name).suffix.lower()
    result = {"filename": safe_name or "Unnamed file", "status": "error"}

    try:
        if extension not in SUPPORTED_TYPES:
            raise ExtractionError("Unsupported format. Use PDF, DOCX, TXT, PNG, JPG, or JPEG.")
        _validate_mime(extension, mimetype)
        if not data:
            raise ExtractionError("The file is empty.")
        if len(data) > MAX_FILE_BYTES:
            raise ExtractionError("File is too large. Maximum size is 8 MB.")

        used_ocr = False
        if extension == ".txt":
            text = _read_text(data)
        elif extension == ".docx":
            text = _read_docx(data)
        elif extension == ".pdf":
            text, used_ocr = _read_pdf(data)
        else:
            expected_format = "PNG" if extension == ".png" else "JPEG"
            image = _image_from_bytes(data, expected_format)
            text = _run_ocr(image)
            used_ocr = True
            if not text.strip():
                raise ExtractionError("OCR did not find readable text in the image.")

        text = text.strip()
        if not text:
            raise ExtractionError("The file contains no readable text.")
        truncated = len(text) > MAX_EXTRACTED_CHARS
        text = text[:MAX_EXTRACTED_CHARS]
        result.update({
            "status": "success",
            "mime_type": mimetype or "application/octet-stream",
            "text": text,
            "char_count": len(text),
            "truncated": truncated,
            "ocr_used": used_ocr,
        })
    except ExtractionError as exc:
        result["error"] = str(exc)
    except Exception:
        result["error"] = "The file could not be processed safely."

    return result
