"""
FastAPI application for PII redaction.

Endpoints:
    POST /redact    — accepts .docx upload, returns redacted .docx (base64) + entities
    POST /evaluate  — accepts detected entities + ground truth, returns P/R/F1 per type
    GET  /          — health check
"""

import base64
import json
from typing import List, Optional

from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel


app = FastAPI(
    title="PII Redaction API",
    description="Hybrid regex + NER pipeline for PII detection and redaction in .docx files",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---------------------------------------------------------------------------
# Request/Response models
# ---------------------------------------------------------------------------

class SpanInput(BaseModel):
    text: str
    start: int
    end: int
    entity_type: str
    score: Optional[float] = 1.0


class EvaluateRequest(BaseModel):
    detected: List[SpanInput]
    ground_truth: List[SpanInput]
    iou_threshold: Optional[float] = 0.5


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@app.get("/")
def health():
    return {"status": "ok", "service": "pii-redaction-api"}


@app.post("/redact")
async def redact_document(file: UploadFile = File(...)):
    """
    Accept a .docx upload, return redacted .docx (base64) + detected entities.

    Single-response pattern — no stateful /download/{id} follow-up.
    The response contains everything in one JSON payload:
    - entities: array of detected PII with type, original, replacement, confidence
    - redacted_file: base64-encoded redacted .docx bytes
    """
    if not file.filename or not file.filename.lower().endswith(".docx"):
        raise HTTPException(
            status_code=400,
            detail="Only .docx files are accepted.",
        )

    # Read the uploaded file
    input_bytes = await file.read()
    if not input_bytes:
        raise HTTPException(status_code=400, detail="Empty file.")

    try:
        from docx_handler import redact_docx

        # Run the pipeline
        output_bytes, entities = redact_docx(input_bytes)

        # Base64-encode the redacted file for JSON transport
        redacted_b64 = base64.b64encode(output_bytes).decode("ascii")

        return JSONResponse({
            "filename": file.filename.replace(".docx", "_redacted.docx"),
            "entities": [e.to_dict() for e in entities],
            "entity_count": len(entities),
            "redacted_file": redacted_b64,
        })

    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Redaction failed: {str(e)}",
        )


@app.post("/evaluate")
async def evaluate_metrics(payload: EvaluateRequest):
    """
    Accept detected entities + ground truth, return precision/recall/F1
    per PII type + micro-average + top false positives/negatives.
    """
    try:
        from eval.metrics import compute_metrics

        detected_dicts = [s.model_dump() for s in payload.detected]
        gt_dicts = [s.model_dump() for s in payload.ground_truth]

        report = compute_metrics(
            detected=detected_dicts,
            ground_truth=gt_dicts,
            iou_threshold=payload.iou_threshold or 0.5,
        )

        return JSONResponse(report.to_dict())

    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Evaluation failed: {str(e)}",
        )


@app.get("/ground-truth")
async def get_ground_truth():
    """Serve the ground truth annotations for the frontend metrics panel."""
    try:
        from eval.metrics import load_ground_truth
        gt = load_ground_truth()
        return JSONResponse(gt)
    except FileNotFoundError:
        return JSONResponse([])
