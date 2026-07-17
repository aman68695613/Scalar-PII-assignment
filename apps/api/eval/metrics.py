"""
Span-level evaluation metrics: precision, recall, F1 per entity type.

Uses IoU (Intersection over Union) based span matching between
pipeline output and ground truth to compute TP, FP, FN per PII type.
"""

import json
from dataclasses import dataclass, field, asdict
from typing import List, Dict, Tuple, Optional
from pathlib import Path


@dataclass
class Span:
    """A text span with type annotation."""
    text: str
    start: int
    end: int
    entity_type: str
    score: float = 1.0

    def length(self) -> int:
        return self.end - self.start


@dataclass
class TypeMetrics:
    """Precision/Recall/F1 for a single entity type."""
    entity_type: str
    tp: int = 0
    fp: int = 0
    fn: int = 0
    precision: float = 0.0
    recall: float = 0.0
    f1: float = 0.0
    accuracy: float = 0.0  # Defined as TP / (TP + FP + FN)

    def compute(self):
        if self.tp + self.fp > 0:
            self.precision = self.tp / (self.tp + self.fp)
        if self.tp + self.fn > 0:
            self.recall = self.tp / (self.tp + self.fn)
        if self.precision + self.recall > 0:
            self.f1 = 2 * (self.precision * self.recall) / (self.precision + self.recall)
        total = self.tp + self.fp + self.fn
        if total > 0:
            self.accuracy = self.tp / total


@dataclass
class MetricsReport:
    """Full evaluation report with per-type and overall metrics."""
    per_type: Dict[str, TypeMetrics] = field(default_factory=dict)
    micro_avg: TypeMetrics = field(default_factory=lambda: TypeMetrics(entity_type="MICRO_AVG"))
    top_false_positives: List[Dict] = field(default_factory=list)
    top_false_negatives: List[Dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "per_type": {k: asdict(v) for k, v in self.per_type.items()},
            "micro_avg": asdict(self.micro_avg),
            "top_false_positives": self.top_false_positives,
            "top_false_negatives": self.top_false_negatives,
        }


def compute_iou(span_a: Span, span_b: Span) -> float:
    """
    Compute Intersection over Union between two spans.

    IoU = |intersection| / |union|
    where intersection and union are computed on character ranges.
    """
    intersection_start = max(span_a.start, span_b.start)
    intersection_end = min(span_a.end, span_b.end)
    intersection = max(0, intersection_end - intersection_start)

    union = (span_a.length() + span_b.length()) - intersection

    if union == 0:
        return 0.0

    return intersection / union


def match_spans(
    detected: List[Span],
    ground_truth: List[Span],
    iou_threshold: float = 0.5,
) -> Tuple[List[Tuple[Span, Span]], List[Span], List[Span]]:
    """
    Match detected spans to ground truth spans using IoU threshold.

    A detected span matches a ground truth span if:
    1. They have the same entity_type
    2. Their IoU >= iou_threshold OR they are an exact match

    Uses greedy matching: process detected spans in order, match each to
    the best available (highest IoU) ground truth span.

    Returns:
        Tuple of (matched_pairs, unmatched_detected (FP), unmatched_gt (FN))
    """
    # Track which ground truth spans have been matched
    gt_matched = set()
    matched_pairs: List[Tuple[Span, Span]] = []
    false_positives: List[Span] = []

    for det in detected:
        best_iou = 0.0
        best_gt_idx = -1

        for gt_idx, gt in enumerate(ground_truth):
            if gt_idx in gt_matched:
                continue
            if det.entity_type != gt.entity_type:
                continue

            iou = compute_iou(det, gt)

            # Exact match always qualifies
            if det.start == gt.start and det.end == gt.end:
                iou = 1.0

            if iou >= iou_threshold and iou > best_iou:
                best_iou = iou
                best_gt_idx = gt_idx

        if best_gt_idx >= 0:
            gt_matched.add(best_gt_idx)
            matched_pairs.append((det, ground_truth[best_gt_idx]))
        else:
            false_positives.append(det)

    # Unmatched ground truth spans are false negatives
    false_negatives = [
        gt for i, gt in enumerate(ground_truth) if i not in gt_matched
    ]

    return matched_pairs, false_positives, false_negatives


def compute_metrics(
    detected: List[Dict],
    ground_truth: List[Dict],
    iou_threshold: float = 0.5,
    top_n: int = 3,
) -> MetricsReport:
    """
    Compute precision, recall, F1 per entity type + micro-average.

    Args:
        detected: List of dicts with keys: text, start, end, entity_type, score
        ground_truth: List of dicts with keys: text, start, end, entity_type
        iou_threshold: IoU threshold for span matching (default 0.5)
        top_n: Number of top false positives/negatives to include

    Returns:
        MetricsReport with per-type and overall metrics.
    """
    # Convert to Span objects
    det_spans = [
        Span(
            text=d.get("text", d.get("original", "")),
            start=d["start"],
            end=d["end"],
            entity_type=d["entity_type"],
            score=d.get("score", 1.0),
        )
        for d in detected
    ]

    gt_spans = [
        Span(
            text=g["text"],
            start=g["start"],
            end=g["end"],
            entity_type=g["entity_type"],
        )
        for g in ground_truth
    ]

    # Match spans
    matched, fps, fns = match_spans(det_spans, gt_spans, iou_threshold)

    # Collect all entity types
    all_types = set()
    for s in det_spans:
        all_types.add(s.entity_type)
    for s in gt_spans:
        all_types.add(s.entity_type)

    # Compute per-type metrics
    report = MetricsReport()

    for entity_type in sorted(all_types):
        tm = TypeMetrics(entity_type=entity_type)

        # TPs: matched pairs where both have this type
        tm.tp = sum(1 for d, g in matched if d.entity_type == entity_type)

        # FPs: unmatched detected with this type
        tm.fp = sum(1 for d in fps if d.entity_type == entity_type)

        # FNs: unmatched ground truth with this type
        tm.fn = sum(1 for g in fns if g.entity_type == entity_type)

        tm.compute()
        report.per_type[entity_type] = tm

    # Micro-average
    total_tp = sum(tm.tp for tm in report.per_type.values())
    total_fp = sum(tm.fp for tm in report.per_type.values())
    total_fn = sum(tm.fn for tm in report.per_type.values())

    report.micro_avg = TypeMetrics(
        entity_type="MICRO_AVG",
        tp=total_tp,
        fp=total_fp,
        fn=total_fn,
    )
    report.micro_avg.compute()

    # Top false positives (by score descending — most confident mistakes)
    fps_sorted = sorted(fps, key=lambda s: s.score, reverse=True)
    report.top_false_positives = [
        {
            "entity_type": s.entity_type,
            "text": s.text[:100],
            "start": s.start,
            "end": s.end,
            "score": round(s.score, 3),
        }
        for s in fps_sorted[:top_n]
    ]

    # Top false negatives (by text length descending — most important misses)
    fns_sorted = sorted(fns, key=lambda s: s.length(), reverse=True)
    report.top_false_negatives = [
        {
            "entity_type": s.entity_type,
            "text": s.text[:100],
            "start": s.start,
            "end": s.end,
        }
        for s in fns_sorted[:top_n]
    ]

    return report


def load_ground_truth(path: str = None) -> List[Dict]:
    """Load ground truth annotations from JSON file."""
    if path is None:
        path = str(Path(__file__).parent / "ground_truth.json")
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)
