"""
PII detection pipeline: analyze → merge/dedupe → replace with fakes.

Merges overlapping spans from regex + NER layers:
- On overlap, prefer higher confidence score
- On tie, prefer regex (more precise for structured PII) over NER
"""

from dataclasses import dataclass, asdict
from typing import List, Tuple

from presidio_analyzer import RecognizerResult

from pii.ner import get_analyzer
from pii.faker_map import FakerCache


@dataclass
class EntityResult:
    """A detected PII entity with its replacement."""
    entity_type: str
    original: str
    replacement: str
    start: int
    end: int
    score: float
    recognizer: str

    def to_dict(self) -> dict:
        return asdict(self)


# Recognizer names that are regex/rule-based (preferred on tie)
REGEX_RECOGNIZERS = {
    "PIIToolEmailRecognizer",
    "PIIToolIPAddressRecognizer",
    "PIIToolCreditCardRecognizer",
    "PIIToolSSNRecognizer",
    "PIIToolPhoneRecognizer",
    "PIIToolDOBRecognizer",
    "PIIToolAddressRecognizer",
    "PIIToolPANRecognizer",
    "PIIToolAadhaarRecognizer",
    "PIIToolDINRecognizer",
}


def analyze_text(text: str, score_threshold: float = 0.35) -> List[RecognizerResult]:
    """
    Run the Presidio analyzer with all registered recognizers.

    Args:
        text: Full document text (from text_extract.extract_full_text).
        score_threshold: Minimum confidence score to include a result.

    Returns:
        List of RecognizerResult from Presidio.
    """
    analyzer = get_analyzer()
    results = analyzer.analyze(
        text=text,
        language="en",
        score_threshold=score_threshold,
    )

    # Remap NRP → LOCATION for prospectus context.
    # In financial documents, state/country names like "Maharashtra"
    # are geographic locations, not nationality/religious/political indicators.
    for r in results:
        if r.entity_type == "NRP":
            r.entity_type = "LOCATION"

    return results


def merge_spans(spans: List[RecognizerResult]) -> List[RecognizerResult]:
    """
    Deduplicate and merge overlapping spans.

    Rules:
    1. Sort by start position, then by span length (longer first)
    2. For overlapping spans:
       - Keep the one with higher confidence
       - On tie, prefer regex recognizer over NER (regex is more precise
         for structured PII like emails, phones, etc.)
    3. Non-overlapping spans are kept as-is

    Args:
        spans: List of RecognizerResult to merge.

    Returns:
        Deduplicated list of RecognizerResult, sorted by start position.
    """
    if not spans:
        return []

    # Sort by start position, then by length descending (prefer longer spans),
    # then by score descending
    sorted_spans = sorted(
        spans,
        key=lambda s: (s.start, -(s.end - s.start), -s.score),
    )

    merged: List[RecognizerResult] = []

    for span in sorted_spans:
        if not merged:
            merged.append(span)
            continue

        last = merged[-1]

        # Check for overlap
        if span.start < last.end:
            # Overlapping — decide which to keep
            keep_new = False

            if span.score > last.score:
                keep_new = True
            elif span.score == last.score:
                # Tie-break: prefer regex over NER
                new_is_regex = _is_regex_recognizer(span)
                last_is_regex = _is_regex_recognizer(last)
                if new_is_regex and not last_is_regex:
                    keep_new = True
                elif not new_is_regex and last_is_regex:
                    keep_new = False
                else:
                    # Both same type — prefer longer span
                    keep_new = (span.end - span.start) > (last.end - last.start)

            if keep_new:
                merged[-1] = span
        else:
            # No overlap — add the span
            merged.append(span)

    return merged


def _is_regex_recognizer(span: RecognizerResult) -> bool:
    """Check if a span came from a regex/rule-based recognizer."""
    recognizer_name = getattr(span, "recognition_metadata", {}).get(
        "recognizer_name", ""
    )
    if not recognizer_name and hasattr(span, "analysis_explanation"):
        if span.analysis_explanation:
            recognizer_name = getattr(span.analysis_explanation, "recognizer", "")
    return recognizer_name in REGEX_RECOGNIZERS


def redact_text(
    text: str,
    faker_cache: FakerCache | None = None,
    score_threshold: float = 0.35,
) -> Tuple[str, List[EntityResult]]:
    """
    Full pipeline: analyze → merge → replace with fakes.

    Args:
        text: Full document text.
        faker_cache: Optional FakerCache instance (created if not provided).
        score_threshold: Minimum confidence score.

    Returns:
        Tuple of (redacted_text, list of EntityResult).
    """
    if faker_cache is None:
        faker_cache = FakerCache()

    # Step 1: Analyze
    raw_results = analyze_text(text, score_threshold)

    # Step 2: Merge/dedupe
    merged = merge_spans(raw_results)

    # Step 3: Replace with fakes (process in reverse order to preserve offsets)
    entities: List[EntityResult] = []
    redacted = text

    # Sort by start descending so we can replace from end to start
    for span in sorted(merged, key=lambda s: s.start, reverse=True):
        original = text[span.start:span.end]
        if not original.strip():
            continue

        fake_value = faker_cache.get_fake(span.entity_type, original)

        # Get recognizer name
        recognizer_name = ""
        if hasattr(span, "recognition_metadata") and span.recognition_metadata:
            recognizer_name = span.recognition_metadata.get("recognizer_name", "")
        if not recognizer_name and span.analysis_explanation:
            recognizer_name = getattr(span.analysis_explanation, "recognizer", "")

        entities.append(
            EntityResult(
                entity_type=span.entity_type,
                original=original,
                replacement=fake_value,
                start=span.start,
                end=span.end,
                score=round(span.score, 3),
                recognizer=recognizer_name,
            )
        )

        # Replace in the text
        redacted = redacted[:span.start] + fake_value + redacted[span.end:]

    # Reverse entities so they're in document order (start ascending)
    entities.reverse()

    return redacted, entities
