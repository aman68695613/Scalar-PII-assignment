"""
Run-level .docx redaction via python-docx.

Walks paragraphs AND tables (prospectuses have cap tables, director lists).
Does run-level text replacement, not whole-paragraph string replacement,
so bold/italic/styling spanning the redacted text is preserved.

Header/footer handling: checks is_linked_to_previous per section to
avoid redundantly processing linked headers/footers.
"""

import io
import copy
from typing import List, Tuple, Dict

from docx import Document
from docx.text.paragraph import Paragraph

from pii.pipeline import EntityResult, redact_text, analyze_text, merge_spans
from pii.faker_map import FakerCache
from pii.ner import get_analyzer


def redact_docx(input_bytes: bytes) -> Tuple[bytes, List[EntityResult]]:
    """
    Redact PII in a .docx file, preserving formatting.

    Accepts and returns bytes (not file paths) — critical for stateless
    Vercel functions where no persistent filesystem is available.

    Args:
        input_bytes: Raw bytes of the input .docx file.

    Returns:
        Tuple of (redacted .docx bytes, list of all detected EntityResults).
    """
    doc = Document(io.BytesIO(input_bytes))
    faker_cache = FakerCache()
    all_entities: List[EntityResult] = []

    # --- Process body paragraphs ---
    for paragraph in doc.paragraphs:
        entities = _redact_paragraph(paragraph, faker_cache)
        all_entities.extend(entities)

    # --- Process tables (cell by cell) ---
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                for paragraph in cell.paragraphs:
                    entities = _redact_paragraph(paragraph, faker_cache)
                    all_entities.extend(entities)

    # --- Process headers and footers (deduplicated) ---
    processed_headers = set()
    processed_footers = set()

    for section in doc.sections:
        # Headers
        if not section.header.is_linked_to_previous:
            header_id = id(section.header._element)
            if header_id not in processed_headers:
                processed_headers.add(header_id)
                for paragraph in section.header.paragraphs:
                    entities = _redact_paragraph(paragraph, faker_cache)
                    all_entities.extend(entities)

        # Footers
        if not section.footer.is_linked_to_previous:
            footer_id = id(section.footer._element)
            if footer_id not in processed_footers:
                processed_footers.add(footer_id)
                for paragraph in section.footer.paragraphs:
                    entities = _redact_paragraph(paragraph, faker_cache)
                    all_entities.extend(entities)

    # Save to bytes
    output_buffer = io.BytesIO()
    doc.save(output_buffer)
    output_buffer.seek(0)

    return output_buffer.read(), all_entities


def _redact_paragraph(
    paragraph: Paragraph,
    faker_cache: FakerCache,
) -> List[EntityResult]:
    """
    Detect and redact PII in a single paragraph, preserving run-level formatting.

    Strategy:
    1. Reconstruct full paragraph text from runs
    2. Run PII detection on the full text
    3. Map detected spans back to individual runs
    4. Replace text within the appropriate runs

    This preserves bold, italic, font size, color, and other run-level formatting.
    """
    runs = paragraph.runs
    if not runs:
        return []

    # Build the full paragraph text and a mapping of character positions to runs
    full_text = ""
    run_boundaries: List[Tuple[int, int, int]] = []  # (start, end, run_index)

    for i, run in enumerate(runs):
        run_text = run.text or ""
        start = len(full_text)
        full_text += run_text
        end = len(full_text)
        run_boundaries.append((start, end, i))

    if not full_text.strip():
        return []

    # Detect PII in the full paragraph text
    _, entities = redact_text(full_text, faker_cache)

    if not entities:
        return []

    # Apply replacements in reverse order (to preserve character offsets)
    for entity in sorted(entities, key=lambda e: e.start, reverse=True):
        _apply_run_level_replacement(
            runs, run_boundaries, entity.start, entity.end, entity.replacement
        )

    return entities


def _apply_run_level_replacement(
    runs,
    run_boundaries: List[Tuple[int, int, int]],
    span_start: int,
    span_end: int,
    replacement: str,
):
    """
    Replace text spanning potentially multiple runs, preserving formatting.

    The replacement text is placed in the first affected run,
    and overlapping portions in subsequent runs are cleared.
    """
    first_affected = None
    last_affected = None

    for rb_start, rb_end, run_idx in run_boundaries:
        # Check if this run overlaps with the span
        if rb_end <= span_start:
            continue
        if rb_start >= span_end:
            break

        if first_affected is None:
            first_affected = (rb_start, rb_end, run_idx)
        last_affected = (rb_start, rb_end, run_idx)

    if first_affected is None:
        return

    if first_affected == last_affected:
        # Span is within a single run
        rb_start, rb_end, run_idx = first_affected
        run = runs[run_idx]
        run_text = run.text or ""
        local_start = span_start - rb_start
        local_end = span_end - rb_start
        run.text = run_text[:local_start] + replacement + run_text[local_end:]
    else:
        # Span crosses multiple runs
        affected_runs = []
        for rb_start, rb_end, run_idx in run_boundaries:
            if rb_end <= span_start:
                continue
            if rb_start >= span_end:
                break
            affected_runs.append((rb_start, rb_end, run_idx))

        for i, (rb_start, rb_end, run_idx) in enumerate(affected_runs):
            run = runs[run_idx]
            run_text = run.text or ""

            if i == 0:
                # First affected run: keep text before span, add replacement
                local_start = span_start - rb_start
                run.text = run_text[:local_start] + replacement
            elif i == len(affected_runs) - 1:
                # Last affected run: keep text after span
                local_end = span_end - rb_start
                run.text = run_text[local_end:]
            else:
                # Middle runs: clear entirely
                run.text = ""
