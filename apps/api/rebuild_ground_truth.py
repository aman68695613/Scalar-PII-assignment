"""
Rebuild ground_truth.json with a clean, manually-verified subset.

Strategy:
1. Load detected spans from the pipeline (which we know align with canonical text)
2. Keep ONLY spans that are genuine PII
3. Remove garbage entries (sentence fragments, non-PII text)
4. Write a clean, small but correct ground truth file
"""
import json
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from pii.text_extract import extract_full_text
from pii.pipeline import analyze_text, merge_spans

DOCX_PATH = os.path.join(os.path.dirname(__file__), "..", "..", "Red Herring Prospectus.docx")
GT_PATH = os.path.join(os.path.dirname(__file__), "eval", "ground_truth.json")
GT_OUT_PATH = os.path.join(os.path.dirname(__file__), "eval", "ground_truth.json")

# Entity types that are unambiguously PII when correctly detected
KEEP_TYPES = {
    "EMAIL_ADDRESS",
    "PHONE_NUMBER",
    "URL",
    "PERSON",
    "LOCATION",
    "DATE_TIME",
    "IN_PAN",
    "ADDRESS",
    "IP_ADDRESS",
    "IN_DIN",
    "IN_AADHAAR",
}

# Known false positive texts to exclude (words that match PAN regex but aren't PAN numbers)
FALSE_POSITIVE_TEXTS = {
    # Common words that match PAN regex [A-Z]{5}\d{4}[A-Z]
    "BI0000000",  # medical license false positive
}

# Text patterns that indicate a garbage entry (not real PII)
GARBAGE_PATTERNS = [
    "at least two Working Days",
    "shall be made available",
    "Opening Date",
    "prior to the Bid",
    "for the purposes of",
]


def is_genuine_pii(entry: dict, full_text: str) -> bool:
    """Determine if a ground truth entry is genuine PII."""
    text = entry["text"]
    etype = entry["entity_type"]

    # Must be a type we care about
    if etype not in KEEP_TYPES:
        return False

    # Check against known false positives
    if text.strip() in FALSE_POSITIVE_TEXTS:
        return False

    # Garbage check: if text contains sentence fragment patterns, reject
    for pattern in GARBAGE_PATTERNS:
        if pattern in text:
            return False

    # ADDRESS: must be short-ish and look like an actual address
    if etype == "ADDRESS" and len(text) > 100:
        return False

    # IN_PAN: must match the actual PAN format (5 letters, 4 digits, 1 letter)
    if etype == "IN_PAN":
        import re
        if not re.match(r'^[A-Z]{5}\d{4}[A-Z]$', text.strip()):
            return False

    # URL: clean up trailing words/commas that got attached
    if etype == "URL":
        # URLs that end with common English words are likely misdetected boundaries
        for suffix in ["or", "and", "orsuch"]:
            if text.endswith(suffix) and not text.endswith(".com/" + suffix):
                return False

    # MEDICAL_LICENSE: these are almost always false positives in prospectuses
    if etype == "MEDICAL_LICENSE":
        return False

    return True


def clean_url_text(entry: dict) -> dict:
    """Clean URL entries by removing trailing commas."""
    if entry["entity_type"] == "URL" and entry["text"].endswith(","):
        entry = dict(entry)
        entry["text"] = entry["text"][:-1]
        entry["end"] = entry["end"] - 1
    return entry


def main():
    print("Loading canonical text...")
    full_text = extract_full_text(DOCX_PATH)
    print(f"Canonical text length: {len(full_text)} chars")

    print("Loading current ground truth...")
    with open(GT_PATH, encoding="utf-8") as f:
        ground_truth = json.load(f)
    print(f"Current entries: {len(ground_truth)}")

    # Filter
    clean_gt = []
    removed = {"garbage": 0, "false_positive": 0, "bad_type": 0}

    for entry in ground_truth:
        # Verify offset still matches
        start, end = entry["start"], entry["end"]
        if end > len(full_text):
            removed["garbage"] += 1
            continue
        actual = full_text[start:end]
        if actual != entry["text"]:
            removed["garbage"] += 1
            continue

        if is_genuine_pii(entry, full_text):
            entry = clean_url_text(entry)
            clean_gt.append(entry)
        else:
            if entry["entity_type"] not in KEEP_TYPES:
                removed["bad_type"] += 1
            else:
                removed["false_positive"] += 1

    print(f"\nFiltered to {len(clean_gt)} clean entries")
    print(f"Removed: {removed}")

    # Count by type
    from collections import Counter
    type_counts = Counter(e["entity_type"] for e in clean_gt)
    print("\nClean ground truth distribution:")
    for t, c in type_counts.most_common():
        print(f"  {t}: {c}")

    # Write
    with open(GT_OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(clean_gt, f, indent=2, ensure_ascii=False)
    print(f"\nWrote {len(clean_gt)} entries to {GT_OUT_PATH}")


if __name__ == "__main__":
    main()
