"""Structure-aware chunking and section classification for parsed manuals."""

from __future__ import annotations

import uuid

from app.llm.base import LLMClient, LLMGenerationError
from app.llm.prompts import SECTION_CLASSIFICATION_SYSTEM
from app.pipeline.safety import classify_safety_level
from app.schemas.common import SectionType
from app.schemas.ingestion import (
    ManualChunk,
    ManualMetadata,
    ParsedDocument,
    SectionClassificationOutput,
)

TROUBLESHOOT_ISSUE_HEADERS = {"problem", "symptom", "symptoms", "fault", "error", "code", "issue"}
TROUBLESHOOT_ACTION_HEADERS = {"cause", "reason", "solution", "remedy", "action", "check", "fix"}

SECTION_RULES: list[tuple[SectionType, tuple[str, ...]]] = [
    (
        SectionType.TROUBLESHOOTING,
        (
            "troubleshoot",
            "problem",
            "symptom",
            "error code",
            "fault",
            "remedy",
            "cause",
            "solution",
            "not cooling",
            "not draining",
            "not spinning",
        ),
    ),
    (
        SectionType.SAFETY,
        (
            "safety",
            "warning",
            "caution",
            "danger",
            "precaution",
            "electric shock",
            "fire hazard",
        ),
    ),
    (
        SectionType.MAINTENANCE,
        (
            "maintenance",
            "cleaning",
            "clean the filter",
            "air filter",
            "drum clean",
            "care and cleaning",
            "periodic",
        ),
    ),
    (
        SectionType.SETUP,
        (
            "installation",
            "install",
            "setup",
            "unpacking",
            "mounting",
            "leveling",
            "water supply",
            "drain hose connection",
        ),
    ),
    (
        SectionType.SPECS,
        (
            "specification",
            "technical data",
            "dimensions",
            "rated power",
            "voltage",
            "refrigerant type",
            "weight",
            "capacity",
        ),
    ),
    (
        SectionType.OPERATION,
        (
            "operation",
            "operating",
            "remote control",
            "control panel",
            "wash program",
            "cycle",
            "mode",
            "timer",
            "sleep mode",
            "temperature",
            "fan",
            "button",
            "display",
            "indicator",
            "lamp",
        ),
    ),
]


def classify_section_type(
    text: str,
    heading: str = "",
    llm_client: LLMClient | None = None,
) -> SectionType:
    """Classify a chunk's section_type via keyword rules, with optional LLM fallback."""
    heading_lower = heading.lower()
    combined_lower = f"{heading}\n{text}".lower()

    for section_type, keywords in SECTION_RULES:
        if any(kw in heading_lower for kw in keywords):
            return section_type

    best_section: SectionType | None = None
    best_hits = 0
    for section_type, keywords in SECTION_RULES:
        hits = sum(1 for kw in keywords if kw in combined_lower)
        if hits > best_hits:
            best_hits = hits
            best_section = section_type

    if best_section is not None and best_hits > 0:
        return best_section

    if llm_client is not None and len(text.split()) >= 25:
        try:
            result = llm_client.generate_json(
                system=SECTION_CLASSIFICATION_SYSTEM,
                user=f"Heading: {heading or 'None'}\n\nExcerpt:\n{text[:800]}",
                schema=SectionClassificationOutput,
            )
            return result.section_type
        except LLMGenerationError:
            pass

    return SectionType.OPERATION


def is_troubleshooting_table(table: list[list[str]]) -> bool:
    """Return True if a table has Problem/Symptom + Cause/Solution style headers."""
    if len(table) < 2:
        return False
    header_tokens = " ".join(cell.lower() for cell in table[0])
    has_issue = any(tok in header_tokens for tok in TROUBLESHOOT_ISSUE_HEADERS)
    has_action = any(tok in header_tokens for tok in TROUBLESHOOT_ACTION_HEADERS)
    return has_issue and has_action


def _format_table_row_chunk(headers: list[str], row: list[str], heading: str) -> str:
    pairs: list[str] = []
    for idx, val in enumerate(row):
        clean_val = val.strip()
        if not clean_val:
            continue
        col_name = (
            headers[idx].strip() if idx < len(headers) and headers[idx].strip() else f"Col{idx + 1}"
        )
        pairs.append(f"{col_name}: {clean_val}")
    body = " | ".join(pairs)
    return f"{heading}\n{body}".strip() if heading else body


def _format_full_table(table: list[list[str]], heading: str) -> str:
    lines = [" | ".join(cell for cell in row if cell) for row in table]
    body = "\n".join(line for line in lines if line)
    return f"{heading}\n{body}".strip() if heading else body


def _split_words_with_overlap(
    words: list[str],
    max_words: int = 300,
    overlap_words: int = 38,
) -> list[str]:
    """Split a word list into chunks capped around ~400 tokens with ~50-token overlap."""
    if not words:
        return []
    if len(words) <= max_words:
        return [" ".join(words)]

    chunks: list[str] = []
    step = max(1, max_words - overlap_words)
    start = 0
    while start < len(words):
        end = min(len(words), start + max_words)
        chunks.append(" ".join(words[start:end]))
        if end >= len(words):
            break
        start += step
    return chunks


def chunk_document(
    parsed_doc: ParsedDocument,
    manual_id: str,
    metadata: ManualMetadata,
    source_file: str,
    llm_client: LLMClient | None = None,
    max_tokens: int = 400,
    overlap_tokens: int = 50,
) -> list[ManualChunk]:
    """Convert a ParsedDocument into structure-aware ManualChunk objects."""
    max_words = max(50, int(max_tokens * 0.75))
    overlap_words = max(10, int(overlap_tokens * 0.75))

    chunks: list[ManualChunk] = []
    current_heading = ""
    current_page = 1
    buffer_lines: list[str] = []

    def _flush_buffer(force: bool = False) -> None:
        nonlocal buffer_lines
        raw_text = "\n".join(buffer_lines).strip()
        if not raw_text:
            buffer_lines = []
            return
        # Keep short sub-sections (< 80 words) grouped with adjacent steps on the same page
        # so multi-step procedures (e.g. "1 ... 2 ...") stay intact within the 400-token cap.
        if not force and len(raw_text.split()) < 80:
            return
        buffer_lines = []

        prefix = f"{current_heading}\n" if current_heading else ""
        words = raw_text.split()
        for piece in _split_words_with_overlap(
            words, max_words=max_words, overlap_words=overlap_words
        ):
            full_text = f"{prefix}{piece}".strip()
            sec_type = classify_section_type(
                full_text, heading=current_heading, llm_client=llm_client
            )
            chunks.append(
                ManualChunk(
                    chunk_id=str(uuid.uuid4()),
                    manual_id=manual_id,
                    brand=metadata.brand,
                    model=metadata.model,
                    series=metadata.series,
                    device_type=metadata.device_type.value,
                    section_type=sec_type,
                    page_no=current_page,
                    safety_level=classify_safety_level(full_text),
                    source_file=source_file,
                    heading=current_heading,
                    text=full_text,
                )
            )

    for page in parsed_doc.pages:
        table_cells = {
            " ".join(cell.split()).lower()
            for table in page.tables
            for row in table
            for cell in row
            if cell.strip()
        }

        page_heading = current_heading
        for block in page.blocks:
            normalized_block = " ".join(block.text.split()).lower()
            if block.is_heading:
                _flush_buffer(force=False)
                current_heading = block.text.strip()
                page_heading = current_heading
                if not buffer_lines:
                    current_page = page.page_no
                else:
                    buffer_lines.append(current_heading)
                continue

            # Skip lines that duplicate cells from tables extracted on this page.
            if table_cells and (
                normalized_block in table_cells
                or any(normalized_block == cell for cell in table_cells)
            ):
                continue

            if not buffer_lines:
                current_page = page.page_no
            buffer_lines.append(block.text)

        # Flush prose at end of page so page citations stay exact.
        _flush_buffer(force=True)

        for table in page.tables:
            if is_troubleshooting_table(table):
                headers = table[0]
                for row in table[1:]:
                    row_text = _format_table_row_chunk(headers, row, page_heading)
                    if not row_text:
                        continue
                    chunks.append(
                        ManualChunk(
                            chunk_id=str(uuid.uuid4()),
                            manual_id=manual_id,
                            brand=metadata.brand,
                            model=metadata.model,
                            series=metadata.series,
                            device_type=metadata.device_type.value,
                            section_type=SectionType.TROUBLESHOOTING,
                            page_no=page.page_no,
                            safety_level=classify_safety_level(row_text),
                            source_file=source_file,
                            heading=page_heading,
                            text=row_text,
                        )
                    )
            else:
                table_text = _format_full_table(table, page_heading)
                if not table_text:
                    continue
                sec_type = classify_section_type(
                    table_text, heading=page_heading, llm_client=llm_client
                )
                chunks.append(
                    ManualChunk(
                        chunk_id=str(uuid.uuid4()),
                        manual_id=manual_id,
                        brand=metadata.brand,
                        model=metadata.model,
                        series=metadata.series,
                        device_type=metadata.device_type.value,
                        section_type=sec_type,
                        page_no=page.page_no,
                        safety_level=classify_safety_level(table_text),
                        source_file=source_file,
                        heading=page_heading,
                        text=table_text,
                    )
                )

    _flush_buffer(force=True)
    return chunks
