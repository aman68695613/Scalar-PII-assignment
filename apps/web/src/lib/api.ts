/**
 * API client for the PII Redaction backend.
 *
 * Uses NEXT_PUBLIC_API_URL env var for the backend URL.
 * Falls back to http://localhost:8000 for local development.
 */

const API_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

export interface Entity {
  entity_type: string;
  original: string;
  replacement: string;
  start: number;
  end: number;
  score: number;
  recognizer: string;
}

export interface RedactResponse {
  filename: string;
  entities: Entity[];
  entity_count: number;
  redacted_file: string; // base64-encoded .docx
}

export interface TypeMetrics {
  entity_type: string;
  tp: number;
  fp: number;
  fn: number;
  precision: number;
  recall: number;
  f1: number;
  accuracy: number;
}

export interface MetricsReport {
  per_type: Record<string, TypeMetrics>;
  micro_avg: TypeMetrics;
  top_false_positives: Array<{
    entity_type: string;
    text: string;
    start: number;
    end: number;
    score: number;
  }>;
  top_false_negatives: Array<{
    entity_type: string;
    text: string;
    start: number;
    end: number;
  }>;
}

export interface GroundTruthSpan {
  text: string;
  start: number;
  end: number;
  entity_type: string;
  score?: number;
}

/**
 * Upload a .docx file for PII redaction.
 * Returns redacted file (base64) + detected entities in one response.
 */
export async function redactDocument(file: File): Promise<RedactResponse> {
  const formData = new FormData();
  formData.append("file", file);

  const res = await fetch(`${API_URL}/redact`, {
    method: "POST",
    body: formData,
  });

  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail || "Redaction failed");
  }

  return res.json();
}

/**
 * Evaluate detected entities against ground truth.
 * Returns precision/recall/F1 per entity type + micro-average.
 */
export async function evaluateMetrics(
  detected: GroundTruthSpan[],
  groundTruth: GroundTruthSpan[],
  iouThreshold = 0.5
): Promise<MetricsReport> {
  const res = await fetch(`${API_URL}/evaluate`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      detected,
      ground_truth: groundTruth,
      iou_threshold: iouThreshold,
    }),
  });

  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail || "Evaluation failed");
  }

  return res.json();
}

/**
 * Fetch ground truth annotations from the API.
 */
export async function fetchGroundTruth(): Promise<GroundTruthSpan[]> {
  const res = await fetch(`${API_URL}/ground-truth`);
  if (!res.ok) return [];
  return res.json();
}

/**
 * Decode a base64 string to a downloadable Blob.
 */
export function base64ToBlob(base64: string, mimeType: string): Blob {
  const byteChars = atob(base64);
  const byteArrays = [];
  for (let offset = 0; offset < byteChars.length; offset += 512) {
    const slice = byteChars.slice(offset, offset + 512);
    const byteNumbers = new Array(slice.length);
    for (let i = 0; i < slice.length; i++) {
      byteNumbers[i] = slice.charCodeAt(i);
    }
    byteArrays.push(new Uint8Array(byteNumbers));
  }
  return new Blob(byteArrays, { type: mimeType });
}

/**
 * Trigger a browser download for a Blob.
 */
export function downloadBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
}
