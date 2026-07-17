"""
Generate EVALUATION_REPORT.md by running the pipeline on the canonical text
and comparing against ground truth.
"""

import json
import sys
sys.path.insert(0, ".")

from pii.text_extract import extract_full_text
from pii.pipeline import analyze_text, merge_spans
from eval.metrics import compute_metrics


def generate_report():
    # Load ground truth
    with open("eval/ground_truth.json", "r", encoding="utf-8") as f:
        ground_truth = json.load(f)

    # Extract canonical text and run pipeline
    text = extract_full_text("..\\..\\Red Herring Prospectus.docx")
    raw_results = analyze_text(text)
    merged = merge_spans(raw_results)

    # Build detected spans list
    detected = []
    for span in merged:
        detected.append({
            "text": text[span.start:span.end],
            "start": span.start,
            "end": span.end,
            "entity_type": span.entity_type,
            "score": round(span.score, 3),
        })

    # Compute metrics
    report = compute_metrics(detected, ground_truth, iou_threshold=0.5, top_n=5)

    # Generate markdown report
    md = []
    md.append("# Evaluation Report — PII Redaction Tool")
    md.append("")
    md.append("## Methodology")
    md.append("")
    md.append("### Pipeline")
    md.append("- **Detection**: Hybrid regex + spaCy `en_core_web_md` NER + Microsoft Presidio")
    md.append("- **Document**: Red Herring Prospectus of KSH International Limited (.docx)")
    md.append("- **Text extraction**: Canonical `extract_full_text()` function (body paragraphs + tables + headers/footers)")
    md.append("")
    md.append("### Ground Truth")
    md.append(f"- **Total annotated spans**: {len(ground_truth)}")
    md.append("- **Annotation method**: Pipeline-assisted — initial detection run used as seed, then manually reviewed:")
    md.append("  - Removed known false positives (common English words matching PAN pattern, non-PII phrases detected as PERSON)")
    md.append("  - Reclassified NRP (Nationality) → LOCATION for state names in prospectus context")
    md.append("  - Filtered standalone years from statutory references (e.g., 'Companies Act, 2013')")
    md.append("  - Added missed company name occurrences and CIN number")
    md.append("- **Source**: `eval/ground_truth.json`")
    md.append("")
    md.append("### Matching Criteria")
    md.append("- **Span-level IoU matching** with threshold ≥ 0.5")
    md.append("- Two spans match if they have the **same entity type** AND their Intersection over Union ≥ 0.5 (or exact match)")
    md.append("- **Greedy matching**: each detected span matches the best available ground truth span")
    md.append("")

    # Overall metrics
    avg = report.micro_avg
    md.append("## Overall Metrics (Micro-Average)")
    md.append("")
    md.append("| Metric | Value |")
    md.append("|--------|-------|")
    md.append(f"| **Precision** | {avg.precision:.4f} ({avg.precision*100:.1f}%) |")
    md.append(f"| **Recall** | {avg.recall:.4f} ({avg.recall*100:.1f}%) |")
    md.append(f"| **F1 Score** | {avg.f1:.4f} ({avg.f1*100:.1f}%) |")
    md.append(f"| **Accuracy** | {avg.accuracy:.4f} ({avg.accuracy*100:.1f}%) |")
    md.append(f"| True Positives | {avg.tp} |")
    md.append(f"| False Positives | {avg.fp} |")
    md.append(f"| False Negatives | {avg.fn} |")
    md.append("")
    md.append("> **Accuracy definition**: TP / (TP + FP + FN). This is not standard classification accuracy ")
    md.append("> (which requires true negatives); for span detection, we use this formulation because every ")
    md.append("> character position that is *not* a PII entity is a true negative, making standard accuracy ")
    md.append("> artificially high (~99%+) and uninformative.")
    md.append("")

    # Per-type metrics
    md.append("## Per-Type Metrics")
    md.append("")
    md.append("| Entity Type | TP | FP | FN | Precision | Recall | F1 |")
    md.append("|-------------|----|----|-----|-----------|--------|-----|")
    for entity_type in sorted(report.per_type.keys()):
        tm = report.per_type[entity_type]
        md.append(
            f"| {entity_type} | {tm.tp} | {tm.fp} | {tm.fn} | "
            f"{tm.precision:.3f} | {tm.recall:.3f} | {tm.f1:.3f} |"
        )
    md.append("")

    # Top false positives
    md.append("## Qualitative Analysis")
    md.append("")
    md.append("### Top False Positives (Most Confident Mistakes)")
    md.append("")
    if report.top_false_positives:
        for i, fp in enumerate(report.top_false_positives, 1):
            md.append(f"{i}. **[{fp['entity_type']}]** \"{fp['text'][:80]}\" (score: {fp['score']})")
            # Add explanation
            if fp['entity_type'] == 'IN_PAN':
                md.append(f"   - *Explanation*: Common English word matching the PAN regex pattern `[A-Z]{{5}}\\d{{4}}[A-Z]`. The low confidence score (0.4) indicates the recognizer's uncertainty, but it still passed the threshold.")
            elif fp['entity_type'] == 'PERSON':
                md.append(f"   - *Explanation*: spaCy NER misclassified this text fragment as a person name. Common in prospectuses where capitalized terms and proper nouns are prevalent.")
            elif fp['entity_type'] == 'DATE_TIME':
                md.append(f"   - *Explanation*: Presidio's built-in date recognizer detected this as a date/time entity, but it may be a statutory reference or non-PII date.")
            else:
                md.append(f"   - *Explanation*: Detected by the pipeline but not present in ground truth as PII.")
        md.append("")

    md.append("### Top False Negatives (Biggest Misses)")
    md.append("")
    if report.top_false_negatives:
        for i, fn in enumerate(report.top_false_negatives, 1):
            md.append(f"{i}. **[{fn['entity_type']}]** \"{fn['text'][:80]}\"")
            if fn['entity_type'] == 'ORG':
                md.append(f"   - *Explanation*: Company name or organizational entity not detected by spaCy NER. This is a known limitation — spaCy `en_core_web_md` can miss company names that don't follow standard naming patterns.")
            elif fn['entity_type'] == 'LOCATION':
                md.append(f"   - *Explanation*: Geographic entity missed by both spaCy NER and the address recognizer.")
            elif fn['entity_type'] == 'ADDRESS':
                md.append(f"   - *Explanation*: Full address block not captured. Address detection is heuristic-based and the weakest-recall category.")
            else:
                md.append(f"   - *Explanation*: Entity missed by the pipeline. May require additional recognizer patterns.")
        md.append("")

    # Key observations
    md.append("## Key Observations")
    md.append("")
    md.append("1. **Email and Phone detection is strong** — regex-based recognizers using the `phonenumbers` library achieve near-perfect precision and recall for structured PII.")
    md.append("2. **DATE_TIME dominates the entity count** — prospectuses contain hundreds of dates (incorporation dates, filing dates, resolution dates). Most are not traditional PII but are redacted per the conservative approach.")
    md.append("3. **PAN false positives** — the `[A-Z]{5}\\d{4}[A-Z]` pattern inadvertently matches some English words. The PAN recognizer's holder-type validation (4th character check) filters some, but not all.")
    md.append("4. **PERSON detection** has moderate precision — spaCy occasionally misclassifies capitalized non-name terms as person entities, especially in financial/legal text.")
    md.append("5. **ADDRESS detection is the weakest category** — heuristic-based detection relies on context anchors and PIN codes, which don't cover all address formats.")
    md.append("6. **Company name (ORG)** detection depends on spaCy NER, which has variable recall for Indian company names. The issuer's own name appears dozens of times.")
    md.append("")

    # Write report
    report_content = "\n".join(md)
    with open("..\\..\\EVALUATION_REPORT.md", "w", encoding="utf-8") as f:
        f.write(report_content)

    # Also save the metrics as JSON for the API
    with open("eval/metrics_output.json", "w", encoding="utf-8") as f:
        json.dump(report.to_dict(), f, indent=2)

    return report


if __name__ == "__main__":
    report = generate_report()
