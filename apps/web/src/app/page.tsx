"use client";

import { useState, useCallback, useRef, useMemo } from "react";
import {
  redactDocument,
  evaluateMetrics,
  fetchGroundTruth,
  base64ToBlob,
  downloadBlob,
  type Entity,
  type RedactResponse,
  type MetricsReport,
  type GroundTruthSpan,
} from "@/lib/api";

type SortKey = "entity_type" | "original" | "replacement" | "score";
type SortDir = "asc" | "desc";
type Tab = "entities" | "metrics";

export default function Home() {
  // Upload state
  const [file, setFile] = useState<File | null>(null);
  const [dragOver, setDragOver] = useState(false);
  const fileInputRef = useRef<HTMLInputElement>(null);

  // Processing state
  const [processing, setProcessing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Results state
  const [result, setResult] = useState<RedactResponse | null>(null);
  const [metrics, setMetrics] = useState<MetricsReport | null>(null);
  const [metricsLoading, setMetricsLoading] = useState(false);

  // UI state
  const [activeTab, setActiveTab] = useState<Tab>("entities");
  const [sortKey, setSortKey] = useState<SortKey>("entity_type");
  const [sortDir, setSortDir] = useState<SortDir>("asc");
  const [page, setPage] = useState(0);
  const pageSize = 25;

  // ── File handling ──────────────────────────────────────────

  const handleFile = useCallback((f: File) => {
    if (!f.name.toLowerCase().endsWith(".docx")) {
      setError("Please upload a .docx file.");
      return;
    }
    setFile(f);
    setError(null);
    setResult(null);
    setMetrics(null);
  }, []);

  const onDrop = useCallback(
    (e: React.DragEvent) => {
      e.preventDefault();
      setDragOver(false);
      if (e.dataTransfer.files.length) handleFile(e.dataTransfer.files[0]);
    },
    [handleFile]
  );

  // ── Redaction ──────────────────────────────────────────────

  const handleRedact = useCallback(async () => {
    if (!file) return;
    setProcessing(true);
    setError(null);

    try {
      const res = await redactDocument(file);
      setResult(res);
      setActiveTab("entities");
      setPage(0);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Redaction failed");
    } finally {
      setProcessing(false);
    }
  }, [file]);

  // ── Download ───────────────────────────────────────────────

  const handleDownload = useCallback(() => {
    if (!result) return;
    const blob = base64ToBlob(
      result.redacted_file,
      "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    );
    downloadBlob(blob, result.filename);
  }, [result]);

  // ── Metrics ────────────────────────────────────────────────

  const handleEvaluate = useCallback(async () => {
    if (!result) return;
    setMetricsLoading(true);

    try {
      const gt = await fetchGroundTruth();
      if (!gt.length) {
        setError("No ground truth annotations available yet.");
        setMetricsLoading(false);
        return;
      }

      const detected: GroundTruthSpan[] = result.entities.map((e) => ({
        text: e.original,
        start: e.start,
        end: e.end,
        entity_type: e.entity_type,
        score: e.score,
      }));

      const report = await evaluateMetrics(detected, gt);
      setMetrics(report);
      setActiveTab("metrics");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Evaluation failed");
    } finally {
      setMetricsLoading(false);
    }
  }, [result]);

  // ── Sorted & paginated entities ────────────────────────────

  const sortedEntities = useMemo(() => {
    if (!result) return [];
    const sorted = [...result.entities].sort((a, b) => {
      const aVal = a[sortKey];
      const bVal = b[sortKey];
      if (typeof aVal === "string" && typeof bVal === "string") {
        return sortDir === "asc"
          ? aVal.localeCompare(bVal)
          : bVal.localeCompare(aVal);
      }
      return sortDir === "asc"
        ? (aVal as number) - (bVal as number)
        : (bVal as number) - (aVal as number);
    });
    return sorted;
  }, [result, sortKey, sortDir]);

  const pagedEntities = useMemo(
    () => sortedEntities.slice(page * pageSize, (page + 1) * pageSize),
    [sortedEntities, page]
  );

  const totalPages = Math.ceil(sortedEntities.length / pageSize);

  const handleSort = (key: SortKey) => {
    if (sortKey === key) {
      setSortDir(sortDir === "asc" ? "desc" : "asc");
    } else {
      setSortKey(key);
      setSortDir("asc");
    }
    setPage(0);
  };

  // ── Entity type summary ────────────────────────────────────

  const typeSummary = useMemo(() => {
    if (!result) return {};
    const counts: Record<string, number> = {};
    result.entities.forEach((e) => {
      counts[e.entity_type] = (counts[e.entity_type] || 0) + 1;
    });
    return counts;
  }, [result]);

  // ── Metric color ───────────────────────────────────────────

  const metricColor = (v: number) =>
    v >= 0.8 ? "good" : v >= 0.5 ? "medium" : "low";

  const pct = (v: number) => `${(v * 100).toFixed(1)}%`;

  // ── Render ─────────────────────────────────────────────────

  return (
    <div className="app-container">
      {/* Header */}
      <header className="app-header">
        <h1>🔒 PII Redaction Tool</h1>
        <p>
          Detect and redact Personally Identifiable Information from .docx files
          <br />
          <span className="badge badge-accent">
            spaCy + Presidio + Regex Hybrid Pipeline
          </span>
        </p>
      </header>

      {/* Upload Zone */}
      <div className="card">
        <div className="card-title">
          <span className="icon">📄</span> Upload Document
        </div>

        <div
          id="upload-zone"
          className={`upload-zone ${dragOver ? "drag-over" : ""}`}
          onClick={() => fileInputRef.current?.click()}
          onDragOver={(e) => {
            e.preventDefault();
            setDragOver(true);
          }}
          onDragLeave={() => setDragOver(false)}
          onDrop={onDrop}
        >
          <div className="upload-icon">📁</div>
          <h3>{file ? file.name : "Drop your .docx file here"}</h3>
          <p>
            {file
              ? `${(file.size / 1024).toFixed(1)} KB — ready to process`
              : "or click to browse"}
          </p>
          <input
            ref={fileInputRef}
            type="file"
            accept=".docx"
            style={{ display: "none" }}
            onChange={(e) => {
              if (e.target.files?.length) handleFile(e.target.files[0]);
            }}
          />
        </div>

        {file && (
          <div className="btn-group">
            <button
              id="btn-redact"
              className="btn btn-primary"
              onClick={handleRedact}
              disabled={processing}
            >
              {processing ? (
                <>
                  <span className="spinner" /> Processing…
                </>
              ) : (
                <>🔍 Detect &amp; Redact PII</>
              )}
            </button>
            {result && (
              <>
                <button
                  id="btn-download"
                  className="btn btn-success"
                  onClick={handleDownload}
                >
                  ⬇ Download Redacted .docx
                </button>
                <button
                  id="btn-evaluate"
                  className="btn btn-secondary"
                  onClick={handleEvaluate}
                  disabled={metricsLoading}
                >
                  {metricsLoading ? (
                    <>
                      <span className="spinner" /> Evaluating…
                    </>
                  ) : (
                    <>📊 Evaluate Metrics</>
                  )}
                </button>
              </>
            )}
          </div>
        )}
      </div>

      {/* Status messages */}
      {error && (
        <div className="status status-error">
          <span>⚠</span> {error}
        </div>
      )}

      {processing && (
        <div className="status status-processing">
          <span className="spinner" />
          Running PII detection pipeline… This may take 30–60 seconds for large
          documents.
        </div>
      )}

      {result && !processing && (
        <div className="status status-success">
          <span>✓</span> Found {result.entity_count} PII entities across{" "}
          {Object.keys(typeSummary).length} types
        </div>
      )}

      {/* Results */}
      {result && (
        <div className="card">
          {/* Tabs */}
          <div className="tabs">
            <button
              className={`tab ${activeTab === "entities" ? "active" : ""}`}
              onClick={() => setActiveTab("entities")}
            >
              Detected Entities ({result.entity_count})
            </button>
            <button
              className={`tab ${activeTab === "metrics" ? "active" : ""}`}
              onClick={() => setActiveTab("metrics")}
              disabled={!metrics}
            >
              Evaluation Metrics {metrics ? "✓" : ""}
            </button>
          </div>

          {/* Entities Tab */}
          {activeTab === "entities" && (
            <>
              <div className="summary-bar">
                {Object.entries(typeSummary)
                  .sort((a, b) => b[1] - a[1])
                  .map(([type, count]) => (
                    <span key={type} className="summary-chip">
                      <span className={`type-badge type-${type}`}>{type}</span>
                      <span className="count">{count}</span>
                    </span>
                  ))}
              </div>

              <div className="table-container">
                <table className="entity-table">
                  <thead>
                    <tr>
                      <th onClick={() => handleSort("entity_type")}>
                        Type{" "}
                        {sortKey === "entity_type"
                          ? sortDir === "asc"
                            ? "↑"
                            : "↓"
                          : ""}
                      </th>
                      <th onClick={() => handleSort("original")}>
                        Original{" "}
                        {sortKey === "original"
                          ? sortDir === "asc"
                            ? "↑"
                            : "↓"
                          : ""}
                      </th>
                      <th onClick={() => handleSort("replacement")}>
                        Replacement{" "}
                        {sortKey === "replacement"
                          ? sortDir === "asc"
                            ? "↑"
                            : "↓"
                          : ""}
                      </th>
                      <th onClick={() => handleSort("score")}>
                        Confidence{" "}
                        {sortKey === "score"
                          ? sortDir === "asc"
                            ? "↑"
                            : "↓"
                          : ""}
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {pagedEntities.map((e, i) => (
                      <tr key={`${e.start}-${e.end}-${i}`}>
                        <td>
                          <span
                            className={`type-badge type-${e.entity_type}`}
                          >
                            {e.entity_type}
                          </span>
                        </td>
                        <td className="original-text">
                          {e.original.length > 60
                            ? e.original.slice(0, 60) + "…"
                            : e.original}
                        </td>
                        <td className="replacement-text">
                          {e.replacement.length > 60
                            ? e.replacement.slice(0, 60) + "…"
                            : e.replacement}
                        </td>
                        <td>
                          <div className="score-bar">
                            <div
                              className="score-fill"
                              style={{ width: `${e.score * 60}px` }}
                            />
                            <span className="score-label">
                              {(e.score * 100).toFixed(0)}%
                            </span>
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              {totalPages > 1 && (
                <div className="pagination">
                  <button
                    onClick={() => setPage(Math.max(0, page - 1))}
                    disabled={page === 0}
                  >
                    ← Prev
                  </button>
                  <span className="page-info">
                    {page + 1} / {totalPages}
                  </span>
                  <button
                    onClick={() =>
                      setPage(Math.min(totalPages - 1, page + 1))
                    }
                    disabled={page >= totalPages - 1}
                  >
                    Next →
                  </button>
                </div>
              )}
            </>
          )}

          {/* Metrics Tab */}
          {activeTab === "metrics" && metrics && (
            <>
              {/* Micro-average summary cards */}
              <div className="metrics-grid">
                <div className="metric-card">
                  <div
                    className={`metric-value ${metricColor(
                      metrics.micro_avg.precision
                    )}`}
                  >
                    {pct(metrics.micro_avg.precision)}
                  </div>
                  <div className="metric-label">Precision</div>
                </div>
                <div className="metric-card">
                  <div
                    className={`metric-value ${metricColor(
                      metrics.micro_avg.recall
                    )}`}
                  >
                    {pct(metrics.micro_avg.recall)}
                  </div>
                  <div className="metric-label">Recall</div>
                </div>
                <div className="metric-card">
                  <div
                    className={`metric-value ${metricColor(
                      metrics.micro_avg.f1
                    )}`}
                  >
                    {pct(metrics.micro_avg.f1)}
                  </div>
                  <div className="metric-label">F1 Score</div>
                </div>
                <div className="metric-card">
                  <div
                    className={`metric-value ${metricColor(
                      metrics.micro_avg.accuracy
                    )}`}
                  >
                    {pct(metrics.micro_avg.accuracy)}
                  </div>
                  <div className="metric-label">
                    Accuracy (TP/TP+FP+FN)
                  </div>
                </div>
              </div>

              {/* Per-type table */}
              <div className="table-container mb-2">
                <table className="metrics-table">
                  <thead>
                    <tr>
                      <th>Entity Type</th>
                      <th>TP</th>
                      <th>FP</th>
                      <th>FN</th>
                      <th>Precision</th>
                      <th>Recall</th>
                      <th>F1</th>
                    </tr>
                  </thead>
                  <tbody>
                    {Object.values(metrics.per_type).map((tm) => (
                      <tr key={tm.entity_type}>
                        <td>
                          <span
                            className={`type-badge type-${tm.entity_type}`}
                          >
                            {tm.entity_type}
                          </span>
                        </td>
                        <td>{tm.tp}</td>
                        <td>{tm.fp}</td>
                        <td>{tm.fn}</td>
                        <td className={metricColor(tm.precision)}>
                          {pct(tm.precision)}
                        </td>
                        <td className={metricColor(tm.recall)}>
                          {pct(tm.recall)}
                        </td>
                        <td className={metricColor(tm.f1)}>
                          {pct(tm.f1)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              {/* Top FPs / FNs */}
              {metrics.top_false_positives.length > 0 && (
                <div className="mt-2">
                  <div className="card-title">
                    <span className="icon">🔴</span> Top False Positives
                  </div>
                  {metrics.top_false_positives.map((fp, i) => (
                    <div
                      key={i}
                      className="status status-error"
                      style={{ marginBottom: "0.5rem" }}
                    >
                      <span className={`type-badge type-${fp.entity_type}`}>
                        {fp.entity_type}
                      </span>{" "}
                      &ldquo;{fp.text}&rdquo;{" "}
                      <span className="score-label">
                        (score: {fp.score})
                      </span>
                    </div>
                  ))}
                </div>
              )}

              {metrics.top_false_negatives.length > 0 && (
                <div className="mt-2">
                  <div className="card-title">
                    <span className="icon">🟡</span> Top False Negatives
                    (Missed)
                  </div>
                  {metrics.top_false_negatives.map((fn, i) => (
                    <div
                      key={i}
                      className="status status-error"
                      style={{
                        marginBottom: "0.5rem",
                        background: "var(--warning-bg)",
                        borderColor: "rgba(245, 158, 11, 0.3)",
                        color: "var(--warning)",
                      }}
                    >
                      <span className={`type-badge type-${fn.entity_type}`}>
                        {fn.entity_type}
                      </span>{" "}
                      &ldquo;{fn.text}&rdquo;
                    </div>
                  ))}
                </div>
              )}
            </>
          )}
        </div>
      )}
    </div>
  );
}
