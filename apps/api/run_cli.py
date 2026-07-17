"""
Standalone CLI entrypoint for the PII redaction pipeline.

Usage:
    python run_cli.py input.docx output.docx

This is the "independently runnable script" deliverable — no web server needed.
Reads input.docx, detects PII, replaces with consistent fakes, writes output.docx,
and prints detected entities to stdout as JSON.
"""

import sys
import json
import os


def main():
    if len(sys.argv) < 3:
        print("Usage: python run_cli.py <input.docx> <output.docx>")
        print()
        print("Reads a .docx file, detects PII using a hybrid regex + spaCy + Presidio")
        print("pipeline, replaces PII with consistent fake values, and writes the")
        print("redacted document to output.docx.")
        sys.exit(1)

    input_path = sys.argv[1]
    output_path = sys.argv[2]

    if not os.path.exists(input_path):
        print(f"Error: Input file '{input_path}' not found.")
        sys.exit(1)

    if not input_path.lower().endswith(".docx"):
        print("Error: Input file must be a .docx file.")
        sys.exit(1)

    print(f"Reading: {input_path}")
    print("Loading PII detection pipeline (spaCy + Presidio)...")

    from docx_handler import redact_docx

    # Read input file
    with open(input_path, "rb") as f:
        input_bytes = f.read()

    print(f"Input file size: {len(input_bytes):,} bytes")
    print("Running PII detection and redaction...")

    # Run the pipeline
    output_bytes, entities = redact_docx(input_bytes)

    # Write output
    with open(output_path, "wb") as f:
        f.write(output_bytes)

    print(f"\nRedacted document saved to: {output_path}")
    print(f"Output file size: {len(output_bytes):,} bytes")
    print(f"\n{'='*60}")
    print(f"Detected {len(entities)} PII entities:")
    print(f"{'='*60}\n")

    # Summary by type
    type_counts = {}
    for e in entities:
        type_counts[e.entity_type] = type_counts.get(e.entity_type, 0) + 1

    print("Summary by entity type:")
    for entity_type, count in sorted(type_counts.items()):
        print(f"  {entity_type:20s}: {count:4d}")

    print(f"\n{'='*60}")
    print("First 20 entities (details):")
    print(f"{'='*60}\n")

    for e in entities[:20]:
        print(f"  [{e.entity_type:15s}] "
              f"'{e.original[:40]:40s}' -> '{e.replacement[:40]:40s}' "
              f"(score={e.score:.2f})")

    if len(entities) > 20:
        print(f"\n  ... and {len(entities) - 20} more entities")

    # Write full entity list to JSON
    entities_path = output_path.replace(".docx", "_entities.json")
    with open(entities_path, "w", encoding="utf-8") as f:
        json.dump(
            [e.to_dict() for e in entities],
            f,
            indent=2,
            ensure_ascii=False,
        )
    print(f"\nFull entity list saved to: {entities_path}")


if __name__ == "__main__":
    main()
