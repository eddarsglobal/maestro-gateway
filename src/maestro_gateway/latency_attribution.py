"""Pure attribution of observed local inference phases; never causal certification."""
from __future__ import annotations

import math
import statistics
from typing import Any


def phase_sample(attempt: dict[str, Any]) -> tuple[float, ...] | None:
    """Use only paired provider phase durations from a single completed request."""
    keys = ("transport_wall_ms", "load_ms", "provider_prompt_eval_ms",
            "provider_decode_eval_ms")
    values = tuple(attempt.get(k) for k in keys)
    if any(type(v) not in (int, float) or not 0 <= v <= 300000
           or not math.isfinite(v) for v in values):
        return None
    wall, load, prefill, decode = map(float, values)
    if wall <= 0 or decode <= 0 or load + prefill + decode > wall:
        return None
    return wall, load, prefill, decode, wall - load - prefill - decode


def summarize_phases(samples: list[tuple[float, ...]]) -> dict[str, Any]:
    if not samples:
        return {"phase_samples": 0}
    labels = ("load", "prefill", "decode", "unattributed")
    totals = [sum(row[i] for row in samples) for i in range(5)]
    shares = {key: round(100 * totals[i + 1] / totals[0], 1)
              for i, key in enumerate(labels)}
    dominant = max(labels, key=lambda k: shares[k])
    # A descriptive majority on paired samples, not a causal diagnosis.
    if len(samples) < 2 or shares[dominant] <= 50 or dominant == "unattributed":
        dominant = "unknown"
    return {"phase_samples": len(samples),
            "phase_wall_median_ms": round(statistics.median(r[0] for r in samples), 3),
            "phase_shares_pct": shares, "observed_majority_phase": dominant}


def phase_guidance(summary: dict[str, Any]) -> str:
    """Compact factual evidence and bounded, non-certifying recommendations."""
    text = ("Request wall time includes inference; first visible token latency overlaps it. "
            "Neither identifies network or disk latency. Reduced-thinking is already requested on the first pass. ")
    if not summary.get("phase_samples"):
        return text + "Paired provider phase durations unavailable; bottleneck unknown. "
    shares = summary["phase_shares_pct"]
    text += (f"Paired historical phase shares (n={summary['phase_samples']}, pooled wall time): "
             f"load {shares['load']:.1f}%, prompt evaluation {shares['prefill']:.1f}%, "
             f"decode {shares['decode']:.1f}%, unattributed {shares['unattributed']:.1f}%. "
             "Unattributed time is not measured network/storage time. ")
    advice = {
        "load": "Prioritize model residency and verify memory pressure before changing settings. ",
        "prefill": "Prioritize removing redundant input context while preserving required evidence. ",
        "decode": "Prioritize concise complete output and avoiding redundant model passes. ",
        "unknown": "No established majority phase; do not assert a dominant bottleneck. ",
    }
    return text + advice[summary["observed_majority_phase"]] + "Phase shares are descriptive, not proof of cause or speedup. "


def native_advisory_allowed(*, performance_domain: bool, self_knowledge: bool,
                            summary: dict[str, Any]) -> bool:
    """Replace only an optional automatic same-model performance advisory."""
    return (performance_domain and self_knowledge
            and summary.get("scope") == "same_route_language"
            and summary.get("phase_samples", 0) >= 2)
