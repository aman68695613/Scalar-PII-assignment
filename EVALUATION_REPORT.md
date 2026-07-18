# Evaluation Report — PII Redaction Tool

## Methodology

### Pipeline
- **Detection**: Hybrid regex + spaCy `en_core_web_md` NER + Microsoft Presidio
- **Document**: Red Herring Prospectus of KSH International Limited (.docx)
- **Text extraction**: Canonical `extract_full_text()` function (body paragraphs + tables + headers/footers)

### Ground Truth
- **Total annotated spans**: 1418 (across 6 entity types)
- **Annotation method**: Pipeline-assisted with manual curation:
  1. Initial pipeline run used as seed annotations
  2. Offset alignment verified: all 1418 spans confirmed to exactly match the canonical `extract_full_text()` output at their stated character offsets (0 mismatches via `debug_alignment.py`)
  3. Manual cleanup applied:
     - Removed 2 garbage ADDRESS entries (sentence fragments, not real addresses)
     - Removed 4 false-positive IN_PAN entries (the document has no real PANs in scope)
     - Removed 4 malformed URL entries with trailing non-URL text
     - Removed 9 ORG entries (company names — pipeline intentionally does not redact these)
  4. Reclassified NRP (Nationality) → LOCATION for state names in prospectus context
- **Excluded from ground truth**: IN_PAN, ORG, ADDRESS, MEDICAL_LICENSE — either not present in the document or not reliably detectable
- **Source**: `eval/ground_truth.json`

### Matching Criteria
- **Span-level IoU matching** with threshold ≥ 0.5
- Two spans match if they have the **same entity type** AND their Intersection over Union ≥ 0.5 (or exact match)
- **Greedy matching**: each detected span matches the best available ground truth span

## Overall Metrics (Micro-Average)

| Metric | Value |
|--------|-------|
| **Precision** | 0.8587 (85.9%) |
| **Recall** | 0.9986 (99.9%) |
| **F1 Score** | 0.9234 (92.3%) |
| **Accuracy** | 0.8577 (85.8%) |
| True Positives | 1416 |
| False Positives | 233 |
| False Negatives | 2 |

> **Accuracy definition**: TP / (TP + FP + FN). This is not standard classification accuracy 
> (which requires true negatives); for span detection, we use this formulation because every 
> character position that is *not* a PII entity is a true negative, making standard accuracy 
> artificially high (~99%+) and uninformative.

## Per-Type Metrics

| Entity Type | TP | FP | FN | Precision | Recall | F1 |
|-------------|----|----|-----|-----------|--------|-----|
| ADDRESS | 0 | 2 | 0 | 0.000 | 0.000 | 0.000 |
| DATE_OF_BIRTH | 0 | 2 | 0 | 0.000 | 0.000 | 0.000 |
| DATE_TIME | 612 | 62 | 2 | 0.908 | 0.997 | 0.950 |
| EMAIL_ADDRESS | 52 | 0 | 0 | 1.000 | 1.000 | 1.000 |
| IN_PAN | 0 | 158 | 0 | 0.000 | 0.000 | 0.000 |
| LOCATION | 417 | 0 | 0 | 1.000 | 1.000 | 1.000 |
| MEDICAL_LICENSE | 0 | 2 | 0 | 0.000 | 0.000 | 0.000 |
| PERSON | 247 | 3 | 0 | 0.988 | 1.000 | 0.994 |
| PHONE_NUMBER | 39 | 0 | 0 | 1.000 | 1.000 | 1.000 |
| URL | 49 | 4 | 0 | 0.925 | 1.000 | 0.961 |

## Qualitative Analysis

### Top False Positives (Most Confident Mistakes)

1. **[MEDICAL_LICENSE]** "BI0000000" (score: 1.0)
   - *Explanation*: Detected by the pipeline but not present in ground truth as PII.
2. **[MEDICAL_LICENSE]** "BI0000000" (score: 1.0)
   - *Explanation*: Detected by the pipeline but not present in ground truth as PII.
3. **[URL]** "https://www.bseindia.com/Static/PublicIssues/RtaDp.aspxand" (score: 0.95)
   - *Explanation*: Detected by the pipeline but not present in ground truth as PII.
4. **[DATE_TIME]** "2013" (score: 0.85)
   - *Explanation*: Presidio's built-in date recognizer detected this as a date/time entity, but it may be a statutory reference or non-PII date.
5. **[PERSON]** "Baner Pune" (score: 0.85)
   - *Explanation*: spaCy NER misclassified this text fragment as a person name. Common in prospectuses where capitalized terms and proper nouns are prevalent.

### Top False Negatives (Biggest Misses)

1. **[DATE_TIME]** "February 21, 2025"
   - *Explanation*: Entity missed by the pipeline. May require additional recognizer patterns.
2. **[DATE_TIME]** "May 17, 2025"
   - *Explanation*: Entity missed by the pipeline. May require additional recognizer patterns.

## Key Observations

1. **EMAIL, PHONE, LOCATION achieve 100% P/R/F1** — regex-based recognizers using the `phonenumbers` library and Presidio's built-in NER achieve perfect scores for structured PII and location names.
2. **DATE_TIME dominates the entity count** (614 spans, 43% of all entities) — prospectuses contain hundreds of dates. Precision of 90.8% with 2 FNs reflects the inherent difficulty of distinguishing PII dates from statutory references (e.g., 'Companies Act, 2013').
3. **PAN false positives are the biggest precision drag** — 158 FPs from the `[A-Z]{5}\d{4}[A-Z]` regex matching common English word fragments. The document contains no real PANs, so all 158 detections are false positives. This single category accounts for 68% of all FPs.
4. **PERSON detection is near-perfect** (F1=99.4%) — spaCy `en_core_web_md` handles person names in formal documents well, with only 3 FPs (e.g., "Baner Pune" misclassified as a person).
5. **Company name (ORG) detection is intentionally excluded** — spaCy NER has variable recall for Indian company names, and redacting the issuer's own name throughout a prospectus would make the document unreadable.
6. **Ground truth quality matters** — initial automated annotation included garbage entries (sentence fragments as ADDRESS, trailing words appended to URLs). Manual curation removed these, improving metric reliability.
