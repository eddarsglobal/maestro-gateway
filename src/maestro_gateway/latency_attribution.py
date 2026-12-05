"""Pure attribution of observed local inference phases; never causal certification."""
from __future__ import annotations

import math
import re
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


# Explicit local measurement diagnostics, not general optimization or external
# research. Missing observations cannot be supplied by another model pass.
_MEASUREMENT = re.compile(r"\b(?:mesur\w*|observations?|m[ée]triques?|measure\w*|metrics?|telemetr\w*|mess\w*)\b", re.I)
_PHASES = (
    re.compile(r"\b(?:chargement|load(?:ing)?|modellladen)\b", re.I),
    re.compile(r"\b(?:contexte|context|kontext|prefill|prompt evaluation|[ée]valuation du prompt)\b", re.I),
    re.compile(r"\b(?:d[ée]cod\w*|decod\w*|dekod\w*)\b", re.I),
    re.compile(r"\b(?:non attribu[ée]\w*|unattributed|unaccounted|nicht zugeordnet)\b", re.I),
)
_EXTERNAL_REVIEW = re.compile(r"\b(?:ind[ée]pendant\w*|independent|expert externe|external expert|web|internet|documentation officielle|official documentation|benchmark externe|external benchmark)\b", re.I)


def phase_diagnostic_requested(prompt: str) -> bool:
    value = str(prompt or "")
    return bool(_MEASUREMENT.search(value) and not _EXTERNAL_REVIEW.search(value)
                and sum(bool(p.search(value)) for p in _PHASES) >= 2)


def native_diagnostic_mode(*, self_knowledge: bool, ordinary_scope: bool,
                           performance_or_no_domain: bool, prompt: str) -> bool:
    return bool(self_knowledge and ordinary_scope and performance_or_no_domain
                and phase_diagnostic_requested(prompt))


def native_answer_budget(*, task: str, self_knowledge: bool,
                         ordinary_scope: bool, stream_mode: str) -> bool:
    """Align the main normal/complex self-knowledge answer, never the advisory."""
    return bool(task in {"normal", "complex"} and self_knowledge
                and ordinary_scope and stream_mode == "disabled")


def diagnostic_advisory_status(*, performance_domain: bool, diagnostic: bool,
                               previously_allowed: bool, prompt: str = "") -> str | None:
    if not performance_domain or _EXTERNAL_REVIEW.search(prompt):
        return None
    if previously_allowed:
        return "native_phase_evidence_used"
    if diagnostic:
        return "native_phase_diagnostic_limited_evidence"
    return None


def render_phase_diagnostic(summary: dict[str, Any]) -> str:
    scope = ("same route and language" if summary.get("scope") == "same_route_language"
             else "mixed routes, not matched" if summary.get("samples", 0)
             else "no eligible history")
    return (
        "LOCAL INFERENCE DIAGNOSTIC (historical observations; scope: " + scope + "). "
        + phase_guidance(summary)
        + "Report measured shares or explicitly say unavailable. Give only the requested "
          "actionable priorities, with conditions if evidence is missing. Do not invent "
          "percentages, a bottleneck, or completed optimizations. No repeated conclusion. "
          "Honor explicit detail and language requirements.\n\n"
    )
