"""
Custom Presidio PatternRecognizers for structured PII detection.

Each recognizer follows Presidio's RecognizerResult contract.
To add a new PII type: subclass PatternRecognizer (or EntityRecognizer),
implement the patterns/analyze method, and register it in ner.py.
That's ~20 lines of code — see any recognizer below as a template.
"""

import re
from typing import List, Optional

import phonenumbers
import dateparser
from presidio_analyzer import PatternRecognizer, Pattern, RecognizerResult, EntityRecognizer, AnalysisExplanation


# ---------------------------------------------------------------------------
# Email Recognizer
# ---------------------------------------------------------------------------
class PIIToolEmailRecognizer(PatternRecognizer):
    """Detects email addresses using RFC 5322 simplified regex."""

    PATTERNS = [
        Pattern(
            "email_pattern",
            r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b",
            0.9,
        ),
    ]

    def __init__(self):
        super().__init__(
            supported_entity="EMAIL_ADDRESS",
            patterns=self.PATTERNS,
            supported_language="en",
            name="CustomEmailRecognizer",
        )


# ---------------------------------------------------------------------------
# IP Address Recognizer
# ---------------------------------------------------------------------------
class PIIToolIPAddressRecognizer(PatternRecognizer):
    """Detects IPv4 and IPv6 addresses."""

    PATTERNS = [
        Pattern(
            "ipv4_pattern",
            r"\b(?:(?:25[0-5]|2[0-4]\d|[01]?\d\d?)\.){3}(?:25[0-5]|2[0-4]\d|[01]?\d\d?)\b",
            0.85,
        ),
        Pattern(
            "ipv6_pattern",
            r"\b(?:[0-9a-fA-F]{1,4}:){7}[0-9a-fA-F]{1,4}\b",
            0.85,
        ),
    ]

    def __init__(self):
        super().__init__(
            supported_entity="IP_ADDRESS",
            patterns=self.PATTERNS,
            supported_language="en",
            name="CustomIPAddressRecognizer",
        )


# ---------------------------------------------------------------------------
# Credit Card Recognizer (regex + Luhn checksum)
# ---------------------------------------------------------------------------
class PIIToolCreditCardRecognizer(PatternRecognizer):
    """Detects credit card numbers with Luhn checksum validation."""

    PATTERNS = [
        Pattern(
            "credit_card_pattern",
            r"\b(?:\d[ \-]*?){13,19}\b",
            0.4,  # Low base confidence — Luhn validation boosts it
        ),
    ]

    def __init__(self):
        super().__init__(
            supported_entity="CREDIT_CARD",
            patterns=self.PATTERNS,
            supported_language="en",
            name="CustomCreditCardRecognizer",
        )

    def validate_result(self, pattern_text: str) -> Optional[bool]:
        """Validate using Luhn algorithm."""
        digits = re.sub(r"[\s\-]", "", pattern_text)
        if not digits.isdigit() or len(digits) < 13 or len(digits) > 19:
            return False
        return self._luhn_check(digits)

    @staticmethod
    def _luhn_check(number: str) -> bool:
        total = 0
        reverse_digits = number[::-1]
        for i, d in enumerate(reverse_digits):
            n = int(d)
            if i % 2 == 1:
                n *= 2
                if n > 9:
                    n -= 9
            total += n
        return total % 10 == 0


# ---------------------------------------------------------------------------
# SSN Recognizer
# ---------------------------------------------------------------------------
class PIIToolSSNRecognizer(PatternRecognizer):
    """Detects US Social Security Numbers."""

    PATTERNS = [
        Pattern(
            "ssn_dashed",
            r"\b\d{3}-\d{2}-\d{4}\b",
            0.85,
        ),
        Pattern(
            "ssn_nodash",
            r"\b\d{9}\b",
            0.3,  # Low confidence without dashes — too many false positives
        ),
    ]

    def __init__(self):
        super().__init__(
            supported_entity="US_SSN",
            patterns=self.PATTERNS,
            supported_language="en",
            name="CustomSSNRecognizer",
        )

    def validate_result(self, pattern_text: str) -> Optional[bool]:
        digits = re.sub(r"-", "", pattern_text)
        # SSN cannot start with 000, 666, or 9xx
        area = int(digits[:3])
        if area == 0 or area == 666 or area >= 900:
            return False
        # Group and serial cannot be all zeros
        if digits[3:5] == "00" or digits[5:] == "0000":
            return False
        return True


# ---------------------------------------------------------------------------
# Phone Number Recognizer (using phonenumbers library, NOT raw regex)
# ---------------------------------------------------------------------------
class PIIToolPhoneRecognizer(EntityRecognizer):
    """
    Detects phone numbers using the `phonenumbers` library.
    This is more accurate than raw regex — it validates country codes,
    number length, and formatting rules.
    """

    def __init__(self):
        super().__init__(
            supported_entities=["PHONE_NUMBER"],
            supported_language="en",
            name="CustomPhoneRecognizer",
        )

    def load(self):
        pass

    def analyze(
        self, text: str, entities: List[str], nlp_artifacts=None
    ) -> List[RecognizerResult]:
        results = []
        # Try parsing with common default regions
        for region in ["IN", "US", "GB", None]:
            try:
                for match in phonenumbers.PhoneNumberMatcher(text, region):
                    # Validate the matched number
                    if phonenumbers.is_valid_number(match.number):
                        results.append(
                            RecognizerResult(
                                entity_type="PHONE_NUMBER",
                                start=match.start,
                                end=match.end,
                                score=0.9,
                                analysis_explanation=AnalysisExplanation(
                                    recognizer=self.__class__.__name__,
                                    original_score=0.9,
                                    pattern_name="phonenumbers_lib",
                                    pattern="phonenumbers.PhoneNumberMatcher",
                                ),
                            )
                        )
            except Exception:
                continue

        # Deduplicate overlapping phone matches (different regions may find the same number)
        return self._dedupe_phone_results(results)

    @staticmethod
    def _dedupe_phone_results(results: List[RecognizerResult]) -> List[RecognizerResult]:
        if not results:
            return results
        # Sort by start position, then by span length (longer first)
        results.sort(key=lambda r: (r.start, -(r.end - r.start)))
        deduped = [results[0]]
        for r in results[1:]:
            last = deduped[-1]
            # Skip if this result overlaps with the previous one
            if r.start < last.end:
                continue
            deduped.append(r)
        return deduped


# ---------------------------------------------------------------------------
# Date of Birth Recognizer (regex + context heuristics + dateparser)
# ---------------------------------------------------------------------------
class PIIToolDOBRecognizer(EntityRecognizer):
    """
    Detects dates of birth using regex patterns combined with
    context heuristics (looks for "born on", "DOB:", "date of birth"
    within ±50 characters) and validates with dateparser.
    """

    # Common date patterns
    DATE_PATTERNS = [
        # DD/MM/YYYY, DD-MM-YYYY, DD.MM.YYYY
        r"\b(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{2,4})\b",
        # Month DD, YYYY
        r"\b(January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2},?\s+\d{4}\b",
        # DD Month YYYY
        r"\b\d{1,2}\s+(January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{4}\b",
        # Abbreviated months
        r"\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[.]?\s+\d{1,2},?\s+\d{4}\b",
        r"\b\d{1,2}\s+(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[.]?,?\s+\d{4}\b",
    ]

    # Context keywords that indicate a date is a DOB
    DOB_CONTEXT_KEYWORDS = [
        r"born\s+on",
        r"date\s+of\s+birth",
        r"d\.?o\.?b\.?",
        r"birthday",
        r"birth\s+date",
        r"age\s*:",
        r"aged?\s+\d",
    ]

    CONTEXT_WINDOW = 80  # characters before/after the date to search for context

    def __init__(self):
        super().__init__(
            supported_entities=["DATE_OF_BIRTH"],
            supported_language="en",
            name="CustomDOBRecognizer",
        )
        self._date_regexes = [re.compile(p, re.IGNORECASE) for p in self.DATE_PATTERNS]
        self._context_regex = re.compile(
            "|".join(self.DOB_CONTEXT_KEYWORDS), re.IGNORECASE
        )

    def load(self):
        pass

    def analyze(
        self, text: str, entities: List[str], nlp_artifacts=None
    ) -> List[RecognizerResult]:
        results = []

        for pattern in self._date_regexes:
            for match in pattern.finditer(text):
                date_text = match.group()

                # Validate it's a real date using dateparser
                parsed = dateparser.parse(date_text)
                if parsed is None:
                    continue

                # Check for DOB context within ±CONTEXT_WINDOW characters
                context_start = max(0, match.start() - self.CONTEXT_WINDOW)
                context_end = min(len(text), match.end() + self.CONTEXT_WINDOW)
                context = text[context_start:context_end]

                has_dob_context = bool(self._context_regex.search(context))

                score = 0.85 if has_dob_context else 0.4

                # Only report high-confidence DOB matches (with context)
                if has_dob_context:
                    results.append(
                        RecognizerResult(
                            entity_type="DATE_OF_BIRTH",
                            start=match.start(),
                            end=match.end(),
                            score=score,
                            analysis_explanation=AnalysisExplanation(
                                recognizer=self.__class__.__name__,
                                original_score=score,
                                pattern_name="dob_context",
                                pattern=pattern.pattern,
                            ),
                        )
                    )

        return results


# ---------------------------------------------------------------------------
# Address Recognizer (heuristic-based for Indian addresses)
# ---------------------------------------------------------------------------
class PIIToolAddressRecognizer(EntityRecognizer):
    """
    Heuristic-based address detection for Indian addresses found in
    prospectuses. Looks for:
    - Indian PIN codes (6-digit postal codes)
    - Context anchors ("Registered Office:", "Corporate Office:", etc.)
    - Street-suffix keywords (Road, Marg, Nagar, Floor, Building, etc.)

    This is intentionally the weakest-recall recognizer — address detection
    is inherently hard without a structured address database.
    Merges with spaCy GPE/LOC spans rather than replacing them.
    """

    # Indian PIN code pattern
    PIN_CODE_PATTERN = re.compile(r"\b[1-9]\d{5}\b")

    # Context anchors that signal an address block
    ADDRESS_CONTEXT = re.compile(
        r"(?:registered\s+office|corporate\s+office|address|"
        r"principal\s+place\s+of\s+business|"
        r"correspondence\s+address|office\s+address)\s*[:\-]?\s*",
        re.IGNORECASE,
    )

    # Street/location suffixes common in Indian addresses
    STREET_SUFFIXES = re.compile(
        r"\b(?:road|marg|street|lane|nagar|vihar|colony|"
        r"enclave|apartment|apartments|tower|towers|"
        r"floor|building|complex|plaza|park|sector|"
        r"block|plot|phase|wing|house|bhavan|bhawan|"
        r"chowk|circle|square|market|cross|layout|"
        r"extension|extn|puram|pur|puri|ganj|gunj|"
        r"bagh|garden|gardens|society|scheme|area|"
        r"industrial|estate|dist|district|taluk|tehsil)\b",
        re.IGNORECASE,
    )

    def __init__(self):
        super().__init__(
            supported_entities=["ADDRESS"],
            supported_language="en",
            name="CustomAddressRecognizer",
        )

    def load(self):
        pass

    def analyze(
        self, text: str, entities: List[str], nlp_artifacts=None
    ) -> List[RecognizerResult]:
        results = []

        # Strategy 1: Find address blocks after context anchors
        for match in self.ADDRESS_CONTEXT.finditer(text):
            # Grab the next ~200 chars after the anchor as potential address
            addr_start = match.end()
            addr_end = min(len(text), addr_start + 300)
            addr_block = text[addr_start:addr_end]

            # Look for a PIN code to terminate the address block
            pin_match = self.PIN_CODE_PATTERN.search(addr_block)
            if pin_match:
                actual_end = addr_start + pin_match.end()
                results.append(
                    RecognizerResult(
                        entity_type="ADDRESS",
                        start=addr_start,
                        end=actual_end,
                        score=0.8,
                        analysis_explanation=AnalysisExplanation(
                            recognizer=self.__class__.__name__,
                            original_score=0.8,
                            pattern_name="context_anchor_to_pin",
                            pattern="ADDRESS_CONTEXT → PIN_CODE",
                        ),
                    )
                )
            elif self.STREET_SUFFIXES.search(addr_block):
                # No PIN code but has street suffixes — shorter, lower confidence
                # Find the last street suffix to set the end boundary
                last_suffix = None
                for suffix_match in self.STREET_SUFFIXES.finditer(addr_block):
                    last_suffix = suffix_match
                if last_suffix:
                    actual_end = addr_start + last_suffix.end()
                    # Extend to end of line
                    newline_pos = text.find("\n", actual_end)
                    if newline_pos != -1 and newline_pos - actual_end < 50:
                        actual_end = newline_pos
                    results.append(
                        RecognizerResult(
                            entity_type="ADDRESS",
                            start=addr_start,
                            end=actual_end,
                            score=0.6,
                            analysis_explanation=AnalysisExplanation(
                                recognizer=self.__class__.__name__,
                                original_score=0.6,
                                pattern_name="context_anchor_to_suffix",
                                pattern="ADDRESS_CONTEXT → STREET_SUFFIX",
                            ),
                        )
                    )

        # Strategy 2: Standalone PIN codes (lower confidence, but catch addresses
        # not preceded by an anchor)
        for pin_match in self.PIN_CODE_PATTERN.finditer(text):
            # Check if this PIN is already covered by a context-anchor result
            pin_start, pin_end = pin_match.start(), pin_match.end()
            already_covered = any(
                r.start <= pin_start and r.end >= pin_end for r in results
            )
            if already_covered:
                continue

            # Look backwards for street suffixes to find address start
            lookback_start = max(0, pin_start - 200)
            lookback_text = text[lookback_start:pin_start]
            if self.STREET_SUFFIXES.search(lookback_text):
                # Find the start of this line or a reasonable boundary
                # Look for start of address (after a newline or sentence boundary)
                lines = lookback_text.split("\n")
                if lines:
                    # Use the last 1-3 lines as the address
                    addr_lines = lines[-3:] if len(lines) >= 3 else lines
                    addr_text = "\n".join(addr_lines)
                    addr_start = pin_start - len(addr_text)
                    results.append(
                        RecognizerResult(
                            entity_type="ADDRESS",
                            start=max(lookback_start, addr_start),
                            end=pin_end,
                            score=0.55,
                            analysis_explanation=AnalysisExplanation(
                                recognizer=self.__class__.__name__,
                                original_score=0.55,
                                pattern_name="pin_with_suffix_lookback",
                                pattern="STREET_SUFFIX ← PIN_CODE",
                            ),
                        )
                    )

        return results


# ---------------------------------------------------------------------------
# PAN (Permanent Account Number) Recognizer — Indian tax ID
# ---------------------------------------------------------------------------
class PIIToolPANRecognizer(PatternRecognizer):
    """
    Detects Indian PAN (Permanent Account Number).
    Format: AAAAA9999A (5 letters, 4 digits, 1 letter).
    Common in Indian prospectuses for directors and companies.
    """

    PATTERNS = [
        Pattern(
            "pan_pattern",
            r"\b[A-Z]{5}\d{4}[A-Z]\b",
            0.75,
        ),
    ]

    def __init__(self):
        super().__init__(
            supported_entity="IN_PAN",
            patterns=self.PATTERNS,
            supported_language="en",
            name="CustomPANRecognizer",
        )

    def validate_result(self, pattern_text: str) -> Optional[bool]:
        """
        Fourth character of PAN indicates holder type:
        C=Company, P=Person, H=HUF, F=Firm, A=AoP, T=Trust, etc.
        Must be one of the valid type characters.
        """
        if len(pattern_text) != 10:
            return False
        valid_types = set("ABCFGHLJPT")
        return pattern_text[3] in valid_types


# ---------------------------------------------------------------------------
# Aadhaar Number Recognizer — Indian unique ID
# ---------------------------------------------------------------------------
class PIIToolAadhaarRecognizer(PatternRecognizer):
    """
    Detects Indian Aadhaar numbers.
    Format: 12 digits, often written as XXXX XXXX XXXX or XXXX-XXXX-XXXX.
    First digit cannot be 0 or 1.
    """

    PATTERNS = [
        Pattern(
            "aadhaar_spaced",
            r"\b[2-9]\d{3}\s\d{4}\s\d{4}\b",
            0.8,
        ),
        Pattern(
            "aadhaar_dashed",
            r"\b[2-9]\d{3}-\d{4}-\d{4}\b",
            0.8,
        ),
    ]

    def __init__(self):
        super().__init__(
            supported_entity="IN_AADHAAR",
            patterns=self.PATTERNS,
            supported_language="en",
            name="CustomAadhaarRecognizer",
        )


# ---------------------------------------------------------------------------
# DIN (Director Identification Number) Recognizer
# ---------------------------------------------------------------------------
class PIIToolDINRecognizer(PatternRecognizer):
    """
    Detects Director Identification Numbers (DIN).
    Format: 8-digit number, often preceded by "DIN" or "Director Identification Number".
    Common in Indian prospectuses.
    """

    PATTERNS = [
        Pattern(
            "din_with_label",
            r"(?:DIN|Director\s+Identification\s+Number)\s*[:\-]?\s*(\d{8})\b",
            0.9,
        ),
        Pattern(
            "din_standalone",
            r"\b\d{8}\b",
            0.2,  # Very low confidence without context — 8 digits alone is too ambiguous
        ),
    ]

    def __init__(self):
        super().__init__(
            supported_entity="IN_DIN",
            patterns=self.PATTERNS,
            supported_language="en",
            name="CustomDINRecognizer",
        )


# ---------------------------------------------------------------------------
# All recognizers for easy import
# ---------------------------------------------------------------------------
ALL_CUSTOM_RECOGNIZERS = [
    PIIToolEmailRecognizer,
    PIIToolIPAddressRecognizer,
    PIIToolCreditCardRecognizer,
    PIIToolSSNRecognizer,
    PIIToolPhoneRecognizer,
    PIIToolDOBRecognizer,
    PIIToolAddressRecognizer,
    PIIToolPANRecognizer,
    PIIToolAadhaarRecognizer,
    PIIToolDINRecognizer,
]
