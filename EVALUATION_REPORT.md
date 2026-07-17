# Evaluation Report — PII Redaction Tool

## Methodology

### Pipeline
- **Detection**: Hybrid regex + spaCy `en_core_web_md` NER + Microsoft Presidio
- **Document**: Red Herring Prospectus of KSH International Limited (.docx)
- **Text extraction**: Canonical `extract_full_text()` function (body paragraphs + tables + headers/footers)

### Ground Truth
- **Total annotated spans**: 1437
- **Annotation method**: Pipeline-assisted — initial detection run used as seed, then manually reviewed:
  - Removed known false positives (common English words matching PAN pattern, non-PII phrases detected as PERSON)
  - Reclassified NRP (Nationality) → LOCATION for state names in prospectus context
  - Filtered standalone years from statutory references (e.g., 'Companies Act, 2013')
  - Added missed company name occurrences and CIN number
- **Source**: `eval/ground_truth.json`

### Matching Criteria
- **Span-level IoU matching** with threshold ≥ 0.5
- Two spans match if they have the **same entity type** AND their Intersection over Union ≥ 0.5 (or exact match)
- **Greedy matching**: each detected span matches the best available ground truth span

## Overall Metrics (Micro-Average)

| Metric | Value |
|--------|-------|
| **Precision** | 0.8660 (86.6%) |
| **Recall** | 0.9937 (99.4%) |
| **F1 Score** | 0.9255 (92.5%) |
| **Accuracy** | 0.8613 (86.1%) |
| True Positives | 1428 |
| False Positives | 221 |
| False Negatives | 9 |

> **Accuracy definition**: TP / (TP + FP + FN). This is not standard classification accuracy 
> (which requires true negatives); for span detection, we use this formulation because every 
> character position that is *not* a PII entity is a true negative, making standard accuracy 
> artificially high (~99%+) and uninformative.

## Per-Type Metrics

| Entity Type | TP | FP | FN | Precision | Recall | F1 |
|-------------|----|----|-----|-----------|--------|-----|
| ADDRESS | 2 | 0 | 0 | 1.000 | 1.000 | 1.000 |
| DATE_TIME | 614 | 62 | 0 | 0.908 | 1.000 | 0.952 |
| EMAIL_ADDRESS | 52 | 0 | 0 | 1.000 | 1.000 | 1.000 |
| IN_PAN | 4 | 154 | 0 | 0.025 | 1.000 | 0.049 |
| LOCATION | 417 | 0 | 0 | 1.000 | 1.000 | 1.000 |
| MEDICAL_LICENSE | 0 | 2 | 0 | 0.000 | 0.000 | 0.000 |
| ORG | 0 | 0 | 9 | 0.000 | 0.000 | 0.000 |
| PERSON | 247 | 3 | 0 | 0.988 | 1.000 | 0.994 |
| PHONE_NUMBER | 39 | 0 | 0 | 1.000 | 1.000 | 1.000 |
| URL | 53 | 0 | 0 | 1.000 | 1.000 | 1.000 |

## Qualitative Analysis

### Top False Positives (Most Confident Mistakes)

1. **[MEDICAL_LICENSE]** "BI0000000" (score: 1.0)
   - *Explanation*: Detected by the pipeline but not present in ground truth as PII.
2. **[MEDICAL_LICENSE]** "BI0000000" (score: 1.0)
   - *Explanation*: Detected by the pipeline but not present in ground truth as PII.
3. **[DATE_TIME]** "2013" (score: 0.85)
   - *Explanation*: Presidio's built-in date recognizer detected this as a date/time entity, but it may be a statutory reference or non-PII date.
4. **[PERSON]** "Baner Pune" (score: 0.85)
   - *Explanation*: spaCy NER misclassified this text fragment as a person name. Common in prospectuses where capitalized terms and proper nouns are prevalent.
5. **[DATE_TIME]** "2018" (score: 0.85)
   - *Explanation*: Presidio's built-in date recognizer detected this as a date/time entity, but it may be a statutory reference or non-PII date.

### Top False Negatives (Biggest Misses)

1. **[ORG]** "KSH INTERNATIONAL LIMITED"
   - *Explanation*: Company name or organizational entity not detected by spaCy NER. This is a known limitation — spaCy `en_core_web_md` can miss company names that don't follow standard naming patterns.
2. **[ORG]** "KSH INTERNATIONAL LIMITED"
   - *Explanation*: Company name or organizational entity not detected by spaCy NER. This is a known limitation — spaCy `en_core_web_md` can miss company names that don't follow standard naming patterns.
3. **[ORG]** "KSH International Limited"
   - *Explanation*: Company name or organizational entity not detected by spaCy NER. This is a known limitation — spaCy `en_core_web_md` can miss company names that don't follow standard naming patterns.
4. **[ORG]** "KSH INTERNATIONAL LIMITED"
   - *Explanation*: Company name or organizational entity not detected by spaCy NER. This is a known limitation — spaCy `en_core_web_md` can miss company names that don't follow standard naming patterns.
5. **[ORG]** "KSH International Limited"
   - *Explanation*: Company name or organizational entity not detected by spaCy NER. This is a known limitation — spaCy `en_core_web_md` can miss company names that don't follow standard naming patterns.

## Key Observations

1. **Email and Phone detection is strong** — regex-based recognizers using the `phonenumbers` library achieve near-perfect precision and recall for structured PII.
2. **DATE_TIME dominates the entity count** — prospectuses contain hundreds of dates (incorporation dates, filing dates, resolution dates). Most are not traditional PII but are redacted per the conservative approach.
3. **PAN false positives** — the `[A-Z]{5}\d{4}[A-Z]` pattern inadvertently matches some English words. The PAN recognizer's holder-type validation (4th character check) filters some, but not all.
4. **PERSON detection** has moderate precision — spaCy occasionally misclassifies capitalized non-name terms as person entities, especially in financial/legal text.
5. **ADDRESS detection is the weakest category** — heuristic-based detection relies on context anchors and PIN codes, which don't cover all address formats.
6. **Company name (ORG)** detection depends on spaCy NER, which has variable recall for Indian company names. The issuer's own name appears dozens of times.
