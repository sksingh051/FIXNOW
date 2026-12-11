"""Pydantic schemas for manual ingestion and chunk metadata."""

from __future__ import annotations

from pydantic import BaseModel, Field

from app.schemas.common import DeviceType, SafetyLevel, SectionType


class ManualMetadata(BaseModel):
    """Metadata describing an appliance manual."""

    brand: str = ""
    model: str = ""
    series: str = ""
    device_type: DeviceType = DeviceType.SPLIT_AC
    source_url: str | None = None
    owner_id: str = "demo-user"


class ParsedBlock(BaseModel):
    """A single text or heading block extracted from a PDF page."""

    text: str
    page_no: int
    is_heading: bool = False
    heading: str = ""


class ParsedPage(BaseModel):
    """Extracted text, blocks, and tables for a single PDF page."""

    page_no: int
    text: str = ""
    blocks: list[ParsedBlock] = Field(default_factory=list)
    tables: list[list[list[str]]] = Field(default_factory=list)
    ocr_used: bool = False


class ParsedDocument(BaseModel):
    """Complete parsed representation of a PDF manual."""

    page_count: int
    pages: list[ParsedPage] = Field(default_factory=list)
    ocr_used: bool = False
    word_count: int = 0


class ManualChunk(BaseModel):
    """Chunk ready for embedding and BM25 indexing."""

    chunk_id: str
    manual_id: str
    brand: str
    model: str
    series: str
    device_type: str
    section_type: SectionType
    page_no: int
    safety_level: SafetyLevel
    source_file: str
    heading: str = ""
    text: str
    doc2query: list[str] = Field(default_factory=list)

    @property
    def indexed_text(self) -> str:
        """Return chunk text combined with doc2query questions for indexing."""
        if not self.doc2query:
            return self.text
        questions_block = "\n".join(self.doc2query)
        return f"{self.text}\n\nRelated questions:\n{questions_block}"


class Doc2QueryOutput(BaseModel):
    """Structured LLM output for doc2query question generation."""

    questions: list[str] = Field(default_factory=list)


class SectionClassificationOutput(BaseModel):
    """Structured LLM output for chunk section classification."""

    section_type: SectionType


class IngestionReport(BaseModel):
    """Summary metrics produced after manual ingestion."""

    manual_id: str
    original_filename: str
    status: str
    skipped_duplicate: bool = False
    ocr_used: bool = False
    page_count: int = 0
    chunk_count: int = 0
    chunks_by_section: dict[str, int] = Field(default_factory=dict)
