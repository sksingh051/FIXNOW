"""PDF text, heading, and table extraction using PyMuPDF."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from pathlib import Path

import pymupdf

from app.ingestion.ocr import ocr_pdf_page
from app.schemas.ingestion import ParsedBlock, ParsedDocument, ParsedPage

_STRONG_TABLE_KEYWORDS = ("troubleshoot", "error code", "specifications", "table of")
_ISSUE_WORDS = ("problem", "symptom", "fault")
_ACTION_WORDS = ("cause", "solution", "remedy")


def _is_table_candidate(text: str) -> bool:
    lower = text.lower()
    if any(kw in lower for kw in _STRONG_TABLE_KEYWORDS):
        return True
    return any(w in lower for w in _ISSUE_WORDS) and any(w in lower for w in _ACTION_WORDS)


def _clean_cell(cell: str | None) -> str:
    if not cell:
        return ""
    return " ".join(cell.split())


def _is_english_dominant(text: str) -> bool:
    """Return True if text is predominantly ASCII/English."""
    letters = [ch for ch in text if ch.isalpha()]
    if len(letters) < 20:
        return True
    ascii_letters = sum(1 for ch in letters if ch.isascii())
    return (ascii_letters / len(letters)) >= 0.45


def _extract_tables_with_pymupdf(
    doc: pymupdf.Document,
    candidate_indices: list[int],
) -> dict[int, list[list[list[str]]]]:
    """Extract tables only on candidate pages using PyMuPDF's fast C `lines_strict` finder."""
    tables_by_idx: dict[int, list[list[list[str]]]] = {}
    for idx in candidate_indices:
        page = doc.load_page(idx)
        finder = page.find_tables(strategy="lines_strict")
        cleaned_tables: list[list[list[str]]] = []
        for table in finder.tables:
            raw_rows = table.extract() or []
            cleaned_rows = [
                [_clean_cell(cell) for cell in row]
                for row in raw_rows
                if row and any(_clean_cell(cell) for cell in row)
            ]
            if len(cleaned_rows) >= 2:
                cleaned_tables.append(cleaned_rows)
        if cleaned_tables:
            tables_by_idx[idx] = cleaned_tables
    return tables_by_idx


def _estimate_body_font_size(page_dicts: list[dict]) -> float:
    """Estimate the most common body font size from already-extracted page text dicts."""
    size_counts: Counter[float] = Counter()
    for text_dict in page_dicts:
        for block in text_dict.get("blocks", []):
            if block.get("type") != 0:
                continue
            for line in block.get("lines", []):
                for span in line.get("spans", []):
                    text = span.get("text", "").strip()
                    if len(text) >= 4:
                        size_counts[round(float(span.get("size", 10.0)), 1)] += len(text)
    if not size_counts:
        return 10.0
    return size_counts.most_common(1)[0][0]


def _is_heading_line(line_text: str, max_size: float, is_bold: bool, body_size: float) -> bool:
    """Heuristic heading detector that avoids splitting on bold inline words or tiny fragments."""
    cleaned = line_text.strip()
    if len(cleaned) < 4 or len(cleaned) > 95:
        return False
    if cleaned[0].islower():
        return False
    if cleaned.endswith(".") and len(cleaned.split()) > 6:
        return False
    if cleaned.endswith((",", ";")):
        return False
    if max_size >= body_size * 1.18:
        return True
    words = cleaned.split()
    if (
        is_bold
        and 1 <= len(words) <= 8
        and max_size >= body_size * 0.98
        and (cleaned.isupper() or cleaned.istitle() or len(words) >= 2)
        and not cleaned.lower().startswith(("note", "example", "•", "-"))
    ):
        return True
    return False


def parse_pdf(
    pdf_path: Path,
    ocr_fn: Callable[[Path, int], str] | None = None,
    min_page_chars_for_ocr: int = 20,
) -> ParsedDocument:
    """Parse a PDF manual page-by-page, preserving page numbers, headings, and tables."""
    if not pdf_path.exists():
        raise FileNotFoundError(f"PDF file not found: {pdf_path}")

    active_ocr = ocr_fn or ocr_pdf_page
    page_dicts: list[dict] = []
    plain_texts: list[str] = []

    with pymupdf.open(pdf_path) as doc:
        if doc.is_encrypted:
            raise ValueError("Encrypted PDFs are not supported.")

        page_count = doc.page_count
        for page_idx in range(page_count):
            page = doc.load_page(page_idx)
            # TEXTFLAGS_TEXT skips decoding embedded images, making parsing ~10x faster.
            text_dict = page.get_text("dict", flags=pymupdf.TEXTFLAGS_TEXT)
            page_dicts.append(text_dict)
            lines = []
            for block in text_dict.get("blocks", []):
                if block.get("type") != 0:
                    continue
                for line in block.get("lines", []):
                    txt = " ".join(
                        span.get("text", "").strip()
                        for span in line.get("spans", [])
                        if span.get("text", "").strip()
                    ).strip()
                    if txt:
                        lines.append(txt)
            plain_texts.append("\n".join(lines))

        english_page_flags = [_is_english_dominant(t) for t in plain_texts]
        has_english_pages = any(english_page_flags)

        candidate_table_pages = [
            idx
            for idx, text in enumerate(plain_texts)
            if (not has_english_pages or english_page_flags[idx]) and _is_table_candidate(text)
        ]
        tables_by_idx = _extract_tables_with_pymupdf(doc, candidate_table_pages)

    body_size = _estimate_body_font_size(page_dicts)
    parsed_pages: list[ParsedPage] = []
    doc_ocr_used = False
    total_words = 0

    for page_idx in range(page_count):
        page_no = page_idx + 1
        if has_english_pages and not english_page_flags[page_idx] and len(plain_texts[page_idx]) > 40:
            parsed_pages.append(ParsedPage(page_no=page_no, text="", blocks=[], tables=[]))
            continue

        text_dict = page_dicts[page_idx]
        page_tables = tables_by_idx.get(page_idx, [])
        blocks: list[ParsedBlock] = []
        current_heading = ""
        page_lines: list[str] = []

        for block in text_dict.get("blocks", []):
            if block.get("type") != 0:
                continue
            for line in block.get("lines", []):
                spans = line.get("spans", [])
                line_text = " ".join(
                    span.get("text", "").strip() for span in spans if span.get("text", "").strip()
                ).strip()
                if not line_text:
                    continue

                max_size = max((float(span.get("size", body_size)) for span in spans), default=body_size)
                is_bold = any(
                    bool(int(span.get("flags", 0)) & 16) or "bold" in str(span.get("font", "")).lower()
                    for span in spans
                )
                is_heading = _is_heading_line(line_text, max_size, is_bold, body_size)
                if is_heading:
                    current_heading = line_text

                blocks.append(
                    ParsedBlock(
                        text=line_text,
                        page_no=page_no,
                        is_heading=is_heading,
                        heading=current_heading,
                    )
                )
                page_lines.append(line_text)

        joined_text = "\n".join(page_lines).strip()
        page_ocr_used = False

        if len(joined_text) < min_page_chars_for_ocr and not page_tables:
            ocr_text = active_ocr(pdf_path, page_idx).strip()
            if ocr_text:
                joined_text = ocr_text
                page_ocr_used = True
                doc_ocr_used = True
                blocks = [
                    ParsedBlock(text=ln.strip(), page_no=page_no, is_heading=False)
                    for ln in ocr_text.splitlines()
                    if ln.strip()
                ]

        table_words = sum(len(cell.split()) for tbl in page_tables for row in tbl for cell in row)
        total_words += len(joined_text.split()) + table_words

        parsed_pages.append(
            ParsedPage(
                page_no=page_no,
                text=joined_text,
                blocks=blocks,
                tables=page_tables,
                ocr_used=page_ocr_used,
            )
        )

    return ParsedDocument(
        page_count=page_count,
        pages=parsed_pages,
        ocr_used=doc_ocr_used,
        word_count=total_words,
    )
