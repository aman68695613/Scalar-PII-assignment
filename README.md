# PII Redaction Tool

A production-quality PII (Personally Identifiable Information) redaction tool that reads a `.docx` Red Herring Prospectus, detects PII using a hybrid detection pipeline, replaces PII with consistent fake alternatives, and outputs a redacted `.docx` with formatting preserved.

---

### 🚀 Live Demo

**[Open the App →](https://pii-redaction-i606f4iod-aman-srivastavas-projects-1853fe21.vercel.app/)**

**How to use:**
1. Click the upload zone and select your `.docx` file
2. Click **"Detect & Redact PII"** and wait ~1 minute for the pipeline to process
3. View all detected PII entities with their types, originals, and fake replacements
4. Click **"Download Redacted .docx"** to get the output document with all PII replaced
5. Click **"Evaluate Metrics"** to see precision/recall/F1 scores per entity type

### 📊 Evaluation Report

**[View Evaluation Report (P/R/F1 per PII type) →](./EVALUATION_REPORT.md)**

---

## Approach

### Hybrid Detection Pipeline: Regex + spaCy NER + Microsoft Presidio

The detection pipeline uses a three-layer approach wrapped in Microsoft Presidio:

1. **Regex/rule-based layer** for structured PII:
   - **Email addresses**: RFC 5322 regex pattern
   - **Phone numbers**: Uses the `phonenumbers` library (not raw regex) — validates country codes, number length, formatting rules
   - **Credit card numbers**: Regex + Luhn checksum validation
   - **SSN**: Pattern matching with structural validation (no 000/666/9xx prefixes)
   - **Dates of birth**: Regex + context heuristics ("born on", "DOB:", "date of birth" within ±80 chars) + `dateparser` validation
   - **Indian PAN**: `AAAAA9999A` format with holder-type validation
   - **Indian Aadhaar**: 12-digit format (spaced or dashed), first digit ≥ 2
   - **DIN (Director Identification Number)**: 8-digit with contextual labeling
   - **Addresses**: Heuristic-based — Indian PIN codes, context anchors ("Registered Office:", etc.), street-suffix keywords
   - **IP addresses**: IPv4 (octet-range validated 0–255) + IPv6 regex. No instances in the Red Herring Prospectus, but the recognizer is implemented and tested.

2. **NER layer** using spaCy with `en_core_web_md` for:
   - `PERSON` — individual names
   - `ORG` — company names, organizations
   - `GPE`/`LOC` — geographic entities, locations

3. **Microsoft Presidio** orchestration:
   - Both layers are registered as Presidio recognizers
   - Presidio's built-in recognizers also run (URL, medical license, etc.)
   - Overlapping spans are merged: higher confidence wins, regex preferred on tie

**Why `en_core_web_md` (not `lg`)?** Vercel's serverless function size limit means `lg` (~550 MB) won't fit. `md` (~45 MB) shares the same NER architecture — accuracy loss on entity extraction is minimal for this formal, clean document type (prospectuses use standard naming conventions and consistent formatting).

### Canonical Text Extraction

A single `extract_full_text()` function produces the document text in a fixed, documented order:
1. Body paragraphs (joined with `\n`)
2. Tables interleaved in document order (cells joined with `\t`, rows with `\n`)
3. Headers/footers (deduplicated — respects `is_linked_to_previous`)

Both the detection pipeline and ground-truth annotations operate on this exact string, ensuring character offsets are always comparable.

### Deterministic Fake Replacement

Fake values are generated via `Faker` wrapped in a `{(entity_type, original_text): fake_value}` cache:
- **Same PII → same fake everywhere** in the document (e.g., "Rashi Patil" always maps to the same fake name)
- **Derived fakes**: fake emails are derived from the corresponding fake name (`john.doe@example.com`), not fully random
- **Format preservation**: fake phone numbers preserve country code format; fake dates preserve the original date format

### docx Redaction

Uses `python-docx` with **run-level text replacement** (not whole-paragraph replacement):
- Walks paragraphs AND tables (cap tables, director lists are handled)
- Maps character offsets from the detected spans back to individual runs
- Replaces text within runs to preserve **bold, italic, font size, color, and other formatting**
- Headers/footers are processed with deduplication (linked headers aren't processed twice)

## Assumptions

### Phone Number Typo

The assignment's example table shows `+91 9876543210 → +91 9876543210` (input and output are identical). We treat this as a **likely typo** — our pipeline generates a *different* fake phone number for each detected phone, maintaining consistency (same phone → same fake phone everywhere). This is the expected behavior for a redaction tool.

### Company Name Redaction

The issuer's company name is treated as PII and redacted on every occurrence. This is intentional per the assignment's "company names" requirement. This inflates the ORG entity count relative to other categories — noted here for evaluator clarity.

## Known Tradeoffs / Limitations

| Category | Detail |
|----------|--------|
| **Address detection** | Heuristic-based (Indian PIN codes, street suffixes, context anchors). Likely the weakest-recall category — full multi-line addresses without structural markers may be missed. |
| **Date vs DOB** | Dates without birth-context keywords ("born on", "DOB:") are not classified as DOB. This reduces false positives but may miss some birth dates in unusual formats. |
| **Table cell boundaries** | PII that spans across multiple table cells won't be detected as a single entity. Each cell is analyzed independently. |
| **DIN false positives** | 8-digit standalone numbers can match DIN patterns. We use very low confidence (0.2) for standalone matches and require "DIN" context for high confidence (0.9). |
| **spaCy NER** | `en_core_web_md` occasionally misclassifies organization names as person names (and vice versa), particularly for single-word names. |
| **No-instance recognizers** | SSN, credit card, IP address, and Aadhaar recognizers are fully implemented and tested but find 0 instances in this specific Red Herring Prospectus — expected, as the document contains none of these. |

## Extensibility: Adding a New PII Type

Adding a new PII type requires registering **one new recognizer** — about 20 lines of code:

```python
# In pii/recognizers.py — add a new class:

class PIIToolMyNewRecognizer(PatternRecognizer):
    """Detects MY_NEW_TYPE using regex."""

    PATTERNS = [
        Pattern("my_pattern", r"\b...\b", 0.85),
    ]

    def __init__(self):
        super().__init__(
            supported_entity="MY_NEW_TYPE",
            patterns=self.PATTERNS,
            supported_language="en",
            name="PIIToolMyNewRecognizer",
        )

# Then add it to ALL_CUSTOM_RECOGNIZERS at the bottom of the file.
# It will be auto-registered by ner.py — no other changes needed.
```

For NER-based types, subclass `EntityRecognizer` instead and implement `analyze()`.

## Local Run Instructions

### Prerequisites

- Python 3.11+
- Node.js 18+
- npm

### Standalone CLI (no web server)

```bash
cd apps/api
python -m venv .venv
source .venv/bin/activate    # On Windows: .venv\Scripts\activate
pip install -r requirements.txt

# Run redaction
python run_cli.py "Red Herring Prospectus.docx" redacted_output.docx
```

This prints a summary of detected entities and saves:
- `redacted_output.docx` — the redacted document
- `redacted_output_entities.json` — full entity list as JSON

### API Server (local)

```bash
cd apps/api
source .venv/bin/activate
uvicorn main:app --reload --port 8000
```

Endpoints:
- `POST /redact` — upload `.docx`, get redacted file + entities
- `POST /evaluate` — submit detected + ground truth, get P/R/F1

### Frontend (local)

```bash
cd apps/web
npm install
npm run dev
```

Set `NEXT_PUBLIC_API_URL=http://localhost:8000` in `.env.local` for the frontend to talk to the local API.

### Vercel Deployment

Deploy as **two separate Vercel projects**:

| App | Root Directory | Framework |
|-----|---------------|-----------|
| API | `apps/api` | Python (auto-detected) |
| Web | `apps/web` | Next.js (auto-detected) |

Set `NEXT_PUBLIC_API_URL` in the web project's environment variables to point to the deployed API URL.

## Project Structure

```
├── README.md                          # This file (deliverable)
├── EVALUATION_REPORT.md               # Metrics + methodology (deliverable)
├── Red Herring Prospectus.docx        # Input document
├── redacted_output.docx               # Redacted output (deliverable)
├── apps/
│   ├── README.md                      # Architecture overview
│   ├── api/                           # FastAPI backend
│   │   ├── main.py                    # FastAPI app + endpoints
│   │   ├── run_cli.py                 # Standalone CLI entrypoint
│   │   ├── docx_handler.py            # Run-level docx redaction
│   │   ├── requirements.txt           # Python dependencies
│   │   ├── pyproject.toml             # Vercel entrypoint config
│   │   ├── pii/
│   │   │   ├── recognizers.py         # Custom Presidio recognizers
│   │   │   ├── ner.py                 # spaCy + Presidio engine config
│   │   │   ├── faker_map.py           # Deterministic fake value cache
│   │   │   ├── text_extract.py        # Canonical text extraction
│   │   │   └── pipeline.py            # Analyze → merge → redact
│   │   └── eval/
│   │       ├── metrics.py             # P/R/F1 per entity type
│   │       └── ground_truth.json      # Manually annotated spans
│   └── web/                           # Next.js frontend
│       ├── src/app/page.tsx           # Main UI
│       ├── src/lib/api.ts             # API client
│       └── vercel.json                # Vercel config
└── package.json                       # Root workspace config
```
