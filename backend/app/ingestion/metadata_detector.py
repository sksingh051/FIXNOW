"""Auto-detect brand, model, series, and device_type from the first 3 pages of a PDF."""

from __future__ import annotations

import re
from pathlib import Path

import fitz

from app.llm.base import LLMClient, LLMGenerationError
from app.llm.prompts import METADATA_DETECTION_SYSTEM
from app.schemas.common import DeviceType
from app.schemas.manuals import DetectedManualMetadata

KNOWN_BRANDS = (
    "LG",
    "Samsung",
    "Daikin",
    "Voltas",
    "Carrier",
    "Whirlpool",
    "Bosch",
    "IFB",
    "Godrej",
    "Blue Star",
    "Hitachi",
    "Panasonic",
    "Haier",
    "Lloyd",
    "O General",
    "Mitsubishi",
    "Siemens",
)

AC_HINTS = ("split air conditioner", "split ac", "air conditioner", "inverter ac", "indoor unit", "btu", "refrigerant")
WASHER_HINTS = ("washing machine", "washer", "front load", "top load", "spin speed", "drum clean", "detergent")


def _extract_first_pages_text(pdf_path: Path, max_pages: int = 3) -> str:
    pages_text: list[str] = []
    with fitz.open(pdf_path) as doc:
        for idx in range(min(max_pages, doc.page_count)):
            pages_text.append(doc.load_page(idx).get_text("text"))
    return "\n".join(pages_text).strip()


def _regex_detect(text: str) -> DetectedManualMetadata:
    lower = text.lower()
    brand = ""
    for candidate in KNOWN_BRANDS:
        if re.search(rf"\b{re.escape(candidate)}\b", text, re.IGNORECASE):
            brand = candidate
            break

    model = ""
    model_match = re.search(
        r"(?:model(?:\s*(?:no\.?|number|:))?\s*[:#-]?\s*)([A-Z0-9][A-Z0-9\-/]{3,20})",
        text,
        re.IGNORECASE,
    )
    if model_match:
        model = model_match.group(1).strip()
    else:
        code_match = re.search(r"\b([A-Z]{2,4}[-]?[A-Z0-9]{3,12})\b", text)
        if code_match and any(ch.isdigit() for ch in code_match.group(1)):
            model = code_match.group(1)

    series = ""
    series_match = re.search(
        r"(?:series\s*[:#-]?\s*|([A-Z][a-z]+(?:Cool|Inverter|Serie\s*\d+|EcoBubble|Wash)))\b",
        text,
    )
    if series_match:
        series = (series_match.group(1) or "").strip()

    ac_hits = sum(1 for kw in AC_HINTS if kw in lower)
    wm_hits = sum(1 for kw in WASHER_HINTS if kw in lower)
    device_type: DeviceType | None = None
    if ac_hits > wm_hits and ac_hits > 0:
        device_type = DeviceType.SPLIT_AC
    elif wm_hits > ac_hits and wm_hits > 0:
        device_type = DeviceType.WASHING_MACHINE

    return DetectedManualMetadata(
        brand=brand,
        model=model,
        series=series,
        device_type=device_type,
    )


def detect_manual_metadata(
    pdf_path: Path,
    llm_client: LLMClient | None = None,
) -> DetectedManualMetadata:
    """Detect manual metadata from first 3 pages using regex + optional LLM refinement."""
    sample_text = _extract_first_pages_text(pdf_path, max_pages=3)
    if not sample_text:
        return DetectedManualMetadata()

    regex_meta = _regex_detect(sample_text)

    if llm_client is not None:
        from app.llm.mock_client import MockLLMClient

        if not isinstance(llm_client, MockLLMClient):
            try:
                llm_meta = llm_client.generate_json(
                    system=METADATA_DETECTION_SYSTEM,
                    user=f"Manual first pages:\n{sample_text[:2500]}",
                    schema=DetectedManualMetadata,
                )
                return DetectedManualMetadata(
                    brand=llm_meta.brand or regex_meta.brand,
                    model=llm_meta.model or regex_meta.model,
                    series=llm_meta.series or regex_meta.series,
                    device_type=llm_meta.device_type or regex_meta.device_type,
                )
            except LLMGenerationError:
                pass

    return regex_meta
