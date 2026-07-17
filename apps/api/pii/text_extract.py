"""
Canonical text extraction from .docx files.

CRITICAL: This is the single source of truth for document text.
Both ground-truth annotation and the detection pipeline MUST operate
on the exact string produced by extract_full_text(), so that character
offsets are always comparable between detection output and ground truth.

Extraction order (documented for reproducibility):
1. Body paragraphs — joined with "\\n"
2. Tables — row-by-row, cells joined with "\\t", rows joined with "\\n"
   Tables are interleaved with body paragraphs in document order.
3. Headers/footers — deduplicated (respects is_linked_to_previous),
   appended after body content, separated by "\\n---HEADER---\\n" /
   "\\n---FOOTER---\\n" markers.
"""

from typing import List
from docx import Document
from docx.oxml.ns import qn


def extract_full_text(docx_path: str) -> str:
    """
    Extract all text from a .docx file in a fixed, documented order.

    This function is the canonical text source — both the PII detection
    pipeline and ground-truth annotation use its output so character
    offsets are always aligned.

    Args:
        docx_path: Path to the .docx file.

    Returns:
        A single string with all document text, with consistent separators.
    """
    doc = Document(docx_path)
    parts: List[str] = []

    # Walk body elements in document order (paragraphs and tables interleaved)
    for element in doc.element.body:
        if element.tag == qn("w:p"):
            # It's a paragraph
            text = _extract_paragraph_text(element)
            if text.strip():
                parts.append(text)
        elif element.tag == qn("w:tbl"):
            # It's a table
            table_text = _extract_table_text(element)
            if table_text.strip():
                parts.append(table_text)

    body_text = "\n".join(parts)

    # Headers and footers — deduplicated
    header_footer_parts: List[str] = []
    seen_headers = set()
    seen_footers = set()

    for section in doc.sections:
        # Headers
        if not section.header.is_linked_to_previous:
            header_text = "\n".join(
                p.text for p in section.header.paragraphs if p.text.strip()
            )
            if header_text.strip() and header_text not in seen_headers:
                seen_headers.add(header_text)
                header_footer_parts.append(f"\n---HEADER---\n{header_text}")

        # Footers
        if not section.footer.is_linked_to_previous:
            footer_text = "\n".join(
                p.text for p in section.footer.paragraphs if p.text.strip()
            )
            if footer_text.strip() and footer_text not in seen_footers:
                seen_footers.add(footer_text)
                header_footer_parts.append(f"\n---FOOTER---\n{footer_text}")

    full_text = body_text
    if header_footer_parts:
        full_text += "\n" + "\n".join(header_footer_parts)

    return full_text


def _extract_paragraph_text(p_element) -> str:
    """Extract text from a w:p XML element."""
    texts = []
    for r in p_element.findall(qn("w:r")):
        for t in r.findall(qn("w:t")):
            if t.text:
                texts.append(t.text)
    return "".join(texts)


def _extract_table_text(tbl_element) -> str:
    """Extract text from a w:tbl XML element, row by row."""
    rows = []
    for tr in tbl_element.findall(qn("w:tr")):
        cells = []
        for tc in tr.findall(qn("w:tc")):
            cell_paragraphs = []
            for p in tc.findall(qn("w:p")):
                text = _extract_paragraph_text(p)
                if text:
                    cell_paragraphs.append(text)
            cells.append(" ".join(cell_paragraphs))
        rows.append("\t".join(cells))
    return "\n".join(rows)


def extract_full_text_from_bytes(docx_bytes: bytes) -> str:
    """
    Same as extract_full_text but accepts bytes instead of a file path.
    Used by the API endpoint which receives file uploads as bytes.
    """
    import io
    from docx import Document

    doc = Document(io.BytesIO(docx_bytes))
    parts: List[str] = []

    for element in doc.element.body:
        if element.tag == qn("w:p"):
            text = _extract_paragraph_text(element)
            if text.strip():
                parts.append(text)
        elif element.tag == qn("w:tbl"):
            table_text = _extract_table_text(element)
            if table_text.strip():
                parts.append(table_text)

    body_text = "\n".join(parts)

    header_footer_parts: List[str] = []
    seen_headers = set()
    seen_footers = set()

    for section in doc.sections:
        if not section.header.is_linked_to_previous:
            header_text = "\n".join(
                p.text for p in section.header.paragraphs if p.text.strip()
            )
            if header_text.strip() and header_text not in seen_headers:
                seen_headers.add(header_text)
                header_footer_parts.append(f"\n---HEADER---\n{header_text}")

        if not section.footer.is_linked_to_previous:
            footer_text = "\n".join(
                p.text for p in section.footer.paragraphs if p.text.strip()
            )
            if footer_text.strip() and footer_text not in seen_footers:
                seen_footers.add(footer_text)
                header_footer_parts.append(f"\n---FOOTER---\n{footer_text}")

    full_text = body_text
    if header_footer_parts:
        full_text += "\n" + "\n".join(header_footer_parts)

    return full_text
