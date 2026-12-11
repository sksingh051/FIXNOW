"""Validation helpers for uploaded PDF manuals."""

from __future__ import annotations

from pathlib import Path

import fitz

from app.config import Settings

PDF_MAGIC_PREFIX = b"%PDF-"


class ManualValidationError(ValueError):
    """Raised when an uploaded file fails PDF, size, page, or encryption checks."""


def validate_pdf_bytes(raw_bytes: bytes, settings: Settings) -> None:
    """Validate file size and PDF magic header bytes."""
    if not raw_bytes:
        raise ManualValidationError("Uploaded file is empty.")
    if len(raw_bytes) > settings.max_upload_size_bytes:
        raise ManualValidationError(
            f"File exceeds maximum allowed size of {settings.max_upload_size_mb} MB."
        )
    if not raw_bytes.lstrip()[:5].startswith(PDF_MAGIC_PREFIX):
        raise ManualValidationError("Invalid file type: uploaded file is not a valid PDF.")


def validate_pdf_file(pdf_path: Path, settings: Settings) -> int:
    """Verify PDF readability, non-encryption, and page count; return page_count."""
    try:
        with fitz.open(pdf_path) as doc:
            if doc.is_encrypted:
                raise ManualValidationError(
                    "Encrypted PDFs are not supported. Remove the password and try again."
                )
            page_count = doc.page_count
            if page_count <= 0:
                raise ManualValidationError("PDF contains zero pages.")
            if page_count > settings.max_upload_pages:
                raise ManualValidationError(
                    f"PDF has {page_count} pages, exceeding the limit of {settings.max_upload_pages}."
                )
            return page_count
    except ManualValidationError:
        raise
    except Exception as exc:
        raise ManualValidationError(f"Corrupt or unreadable PDF file: {exc}") from exc
