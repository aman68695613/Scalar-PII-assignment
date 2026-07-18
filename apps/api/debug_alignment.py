"""
Debug script: verify that ground-truth offsets and live-detection offsets
refer to the same underlying text. Run this BEFORE trusting any
precision/recall numbers.
"""
import json
import sys
import os

# Ensure apps/api is on sys.path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from pii.text_extract import extract_full_text
from pii.pipeline import analyze_text

DOCX_PATH = os.path.join(os.path.dirname(__file__), "..", "..", "Red Herring Prospectus.docx")
GROUND_TRUTH_PATH = os.path.join(os.path.dirname(__file__), "eval", "ground_truth.json")


def debug_ground_truth_offsets():
    full_text = extract_full_text(DOCX_PATH)
    with open(GROUND_TRUTH_PATH, encoding="utf-8") as f:
        ground_truth = json.load(f)

    print(f"Canonical text length: {len(full_text)} chars")
    print(f"Ground truth entries: {len(ground_truth)}\n")

    mismatches = 0
    for i, entry in enumerate(ground_truth):
        start, end = entry["start"], entry["end"]
        expected_text = entry["text"]

        if end > len(full_text):
            mismatches += 1
            print(f"--- OUT OF BOUNDS #{i} ({entry['entity_type']}) ---")
            print(f"  offset [{start}:{end}] exceeds text length {len(full_text)}")
            print(f"  ground_truth.text: {expected_text!r}")
            continue

        actual_text_at_offset = full_text[start:end]

        match = (expected_text == actual_text_at_offset)
        if not match:
            mismatches += 1
            if mismatches <= 30:  # only show first 30
                print(f"--- MISMATCH #{i} ({entry['entity_type']}) ---")
                print(f"  ground_truth.text:        {expected_text!r}")
                print(f"  full_text[{start}:{end}]:  {actual_text_at_offset!r}")
                window_start = max(0, start - 20)
                window_end = min(len(full_text), end + 20)
                print(f"  context window:            ...{full_text[window_start:window_end]!r}...")
                print()

    print(f"\n{mismatches}/{len(ground_truth)} ground truth entries do NOT match "
          f"the canonical text at their stated offsets.")
    if mismatches > 0:
        print("-> Ground truth was likely annotated against a DIFFERENT text "
              "extraction than what extract_full_text() currently produces. "
              "Re-annotate against current output, or fix extract_full_text() "
              "if it changed after annotation.")
    return full_text


def debug_detection_vs_ground_truth(full_text):
    print("\nLoading pipeline (this takes a few seconds)...")
    detected = analyze_text(full_text)

    with open(GROUND_TRUTH_PATH, encoding="utf-8") as f:
        ground_truth = json.load(f)

    print(f"\nLive detection found {len(detected)} spans.")
    print(f"Ground truth has {len(ground_truth)} spans.\n")

    # For each ground truth entry, check for ANY overlapping detected span
    overlap_found = 0
    no_overlap = 0
    sample = ground_truth[:20]
    for entry in sample:
        gt_start, gt_end = entry["start"], entry["end"]
        overlaps = [
            d for d in detected
            if d.start < gt_end and d.end > gt_start  # any character overlap
        ]
        if overlaps:
            overlap_found += 1
            status = "OVERLAP FOUND"
        else:
            no_overlap += 1
            status = "NO OVERLAP"
        print(f"[{status}] GT: {entry['entity_type']} {entry['text']!r} "
              f"@ [{gt_start}:{gt_end}]")
        for o in overlaps:
            print(f"    -> detected: {o.entity_type} "
                  f"{full_text[o.start:o.end]!r} @ [{o.start}:{o.end}]")

    print(f"\nSample of {len(sample)}: {overlap_found} overlaps found, "
          f"{no_overlap} with NO overlap at all.")


def audit_ground_truth_quality():
    """Print all entries grouped by type for manual review."""
    with open(GROUND_TRUTH_PATH, encoding="utf-8") as f:
        ground_truth = json.load(f)

    from collections import Counter
    type_counts = Counter(e["entity_type"] for e in ground_truth)
    print("\n=== GROUND TRUTH TYPE DISTRIBUTION ===")
    for t, c in type_counts.most_common():
        print(f"  {t}: {c}")

    # Show suspicious entries (very long text, or text with common words)
    print("\n=== SUSPICIOUS ENTRIES (text > 50 chars) ===")
    for i, entry in enumerate(ground_truth):
        if len(entry["text"]) > 50:
            print(f"  [{i}] {entry['entity_type']}: {entry['text']!r}")


if __name__ == "__main__":
    print("=" * 60)
    print("STEP 0: Ground truth quality audit")
    print("=" * 60)
    audit_ground_truth_quality()

    print("\n" + "=" * 60)
    print("STEP A: Ground truth offset validity check")
    print("=" * 60)
    full_text = debug_ground_truth_offsets()

    print("\n" + "=" * 60)
    print("STEP B: Detection vs ground truth overlap check (sample)")
    print("=" * 60)
    debug_detection_vs_ground_truth(full_text)
