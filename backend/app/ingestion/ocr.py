"""Optional OCR fallback for image-only PDF pages."""

from __future__ import annotations

import logging
import shutil
from pathlib import Path

import fitz

logger = logging.getLogger(__name__)


def is_tesseract_available() -> bool:
    """Return True if both `pytesseract` and the `tesseract` binary are available."""
    if shutil.which("tesseract") is None:
        return False
    try:
        import pytesseract  # noqa: F401
    except ImportError:
        return False
    return True


def ocr_pdf_page(pdf_path: Path, page_index: int, dpi: int = 200) -> str:
    """Run Tesseract OCR on a single 0-based PDF page if Tesseract is installed."""
    if not is_tesseract_available():
        logger.debug(
            "Skipping OCR for %s page %d because Tesseract is not installed.",
            pdf_path.name,
            page_index + 1,
        )
        return ""

    import io

    import pytesseract
    from PIL import Image

    with fitz.open(pdf_path) as doc:
        page = doc.load_page(page_index)
        pixmap = page.get_pixmap(dpi=dpi)
        image = Image.open(io.BytesIO(pixmap.tobytes("png")))
        return str(pytesseract.image_to_string(image, lang="eng")).strip()
