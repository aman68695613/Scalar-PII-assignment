# PII Redaction Tool — Architecture

## Overview

This monorepo contains two independently deployable applications:

```
apps/
  api/     → FastAPI backend (Python) — PII detection + redaction pipeline
  web/     → Next.js frontend (TypeScript) — Upload UI + results viewer
```

## How They Communicate

```
┌─────────────┐     POST /redact      ┌──────────────┐
│   Next.js   │ ──────────────────────▶│   FastAPI     │
│   Frontend  │     (multipart .docx)  │   Backend     │
│             │◀──────────────────────│               │
│  apps/web   │   JSON response with   │   apps/api    │
│             │   base64 .docx +       │               │
│             │   entity list          │  ┌──────────┐ │
│             │                        │  │ Presidio │ │
│             │     POST /evaluate     │  │ spaCy md │ │
│             │ ──────────────────────▶│  │ Regex    │ │
│             │◀──────────────────────│  └──────────┘ │
│             │   P/R/F1 metrics       │               │
└─────────────┘                        └──────────────┘
```

## Backend Pipeline

1. **Input**: Raw `.docx` bytes uploaded via multipart form
2. **Text Extraction**: `pii/text_extract.py` walks body paragraphs, tables, headers/footers in a fixed order
3. **PII Detection**: Presidio AnalyzerEngine runs:
   - Custom regex recognizers (email, phone, credit card, SSN, DOB, PAN, Aadhaar, DIN, address)
   - spaCy `en_core_web_md` NER for PERSON, ORG, GPE, LOC entities
4. **Span Merging**: Overlapping detections are deduplicated (higher confidence wins; regex preferred on tie)
5. **Fake Replacement**: `FakerCache` generates deterministic fake values — same PII → same fake everywhere
6. **docx Redaction**: Run-level text replacement preserves bold/italic/font formatting
7. **Output**: Redacted `.docx` (base64) + entity list returned in a single JSON response

## Deployment

Both apps deploy as separate Vercel projects:

| App | Vercel Root Directory | Runtime |
|-----|----------------------|---------|
| API | `apps/api` | Python (FastAPI) |
| Web | `apps/web` | Node.js (Next.js) |

The frontend uses `NEXT_PUBLIC_API_URL` environment variable to reach the API.
