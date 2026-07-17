"""Extract text and save to file — no printing to avoid Windows encoding issues."""
import sys
import json
sys.path.insert(0, ".")
from pii.text_extract import extract_full_text

text = extract_full_text("..\\..\\Red Herring Prospectus.docx")

with open("full_text_extract.txt", "w", encoding="utf-8") as f:
    f.write(text)

# Also run the pipeline to get detected entities for ground truth seeding
from pii.pipeline import analyze_text, merge_spans
from pii.ner import get_analyzer

results = analyze_text(text)
merged = merge_spans(results)

# Save detected spans as JSON for ground truth seeding
gt_seed = []
for span in merged:
    gt_seed.append({
        "text": text[span.start:span.end],
        "start": span.start,
        "end": span.end,
        "entity_type": span.entity_type,
        "score": round(span.score, 3),
    })

with open("detected_spans.json", "w", encoding="utf-8") as f:
    json.dump(gt_seed, f, indent=2, ensure_ascii=False)

with open("summary.txt", "w", encoding="utf-8") as f:
    f.write(f"Total text length: {len(text)} characters\n")
    f.write(f"Total spans detected: {len(merged)}\n\n")
    type_counts = {}
    for s in gt_seed:
        type_counts[s["entity_type"]] = type_counts.get(s["entity_type"], 0) + 1
    for t, c in sorted(type_counts.items()):
        f.write(f"  {t:20s}: {c:4d}\n")
