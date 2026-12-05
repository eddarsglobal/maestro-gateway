"""Bounded, version-bound local inference observations. No additional storage or I/O."""
from __future__ import annotations

from datetime import datetime
import re
import statistics
import threading
import time
from typing import Any

from .latency_attribution import phase_sample, summarize_phases, phase_guidance

_LOCK = threading.Lock()
_ROWS: dict[tuple[str, str, str, str, str], tuple[float, float, float, float, tuple[float, ...] | None]] = {}
_MAX_ROWS = 128
_MAX_AGE = 7 * 86400
_DIGEST = re.compile(r"(?:sha256:)?([a-f0-9]{64})\Z")
_TASKS = {"quick", "normal", "complex", "code"}
_LANGUAGES = {"en", "fr", "de", "ar", "pt", "es", "hr", "it"}
_EFFICIENT_PROFILE = "gateway-v8.4-efficient-first"

_SELF_TOPIC = re.compile(
    r"\b(?:tes|ta|ton|vos|votre|your|deine?|deinen|tus|tu|su|"
    r"suas?|seus?|tue|tuo|tua|tvo\w*)\s+(?:capacit\w*|raisonn\w*|"
    r"rapidit\w*|vitess\w*|latenc\w*|architecture|performan\w*|"
    r"reasoning|speed|throughput|inference|inf[ée]rence|runtime|"
    r"efficien\w*|geschwindigkeit|leistung|raciocin\w*|velocit\w*)\b|"
    r"\bmaestro\b|\bcomment fonctionnes-tu\b|\bhow do you work\b", re.I)
_OPERATION = re.compile(
    r"\b(?:raisonn\w*|reason\w*|rapidit\w*|vitess\w*|speed|"
    r"latenc\w*|performan\w*|inf[ée]rence|throughput|architecture|"
    r"optimis\w*|optimiz\w*|runtime|d[ée]cod\w*|decod\w*|"
    r"geschwindigkeit|leistung|raciocin\w*|velocit\w*|"
    r"fonctionnes|work)\b", re.I)
_EXPLICIT_TRAINING = re.compile(
    r"\b(?:entra[iî]n\w*|train\w*|fine[- ]?tun\w*|pretrain\w*|"
    r"pr[eé][- ]?entra[iî]n\w*|distill\w*)\b", re.I)


def operational_self_requested(prompt: str) -> bool:
    """Operational self-knowledge, not a generic model-training question."""
    value = str(prompt or "")
    return bool(_SELF_TOPIC.search(value) and _OPERATION.search(value)
                and not _EXPLICIT_TRAINING.search(value))


def _digest(value: Any) -> str | None:
    match = _DIGEST.fullmatch(value) if isinstance(value, str) else None
    return match.group(1) if match else None


def _number(value: Any, minimum: float, maximum: float) -> float | None:
    if type(value) not in (int, float) or not minimum <= value <= maximum:
        return None
    return float(value)


def record(mission: Any, *, observed_at: Any, now: float | None = None,
           current_digest: str | None = None, historical: bool = False) -> bool:
    """Admit only completed, committed, non-workspace efficient-first model attempts.

    Historical observations are keyed by recorded digest until a live catalogue
    confirms the same digest. Acceptance is operational, not semantic proof.
    """
    if not isinstance(mission, dict) or mission.get("ok") is not True or mission.get("tx_committed") is not True:
        return False
    if mission.get("mode") != "M0_DIRECT" or mission.get("workspace_id") is not None:
        return False
    metrics = mission.get("metrics")
    if not isinstance(metrics, dict) or metrics.get("response_origin") != "local_model" or metrics.get("tool_calls") != 0:
        return False
    attempts = metrics.get("model_attempt_metrics")
    if not isinstance(attempts, list) or not attempts or not isinstance(attempts[-1], dict):
        return False
    attempt = attempts[-1]
    rid, digest = attempt.get("resource_id"), _digest(attempt.get("model_fingerprint"))
    task, language, task_id = metrics.get("qualification_task"), metrics.get("routing_language"), mission.get("task_id")
    if (not isinstance(rid, str) or not rid.startswith("ollama::") or len(rid) > 256
            or rid != mission.get("resource_id") or digest is None
            or (not historical and digest != _digest(current_digest))
            or not isinstance(task, str) or task not in _TASKS
            or not isinstance(language, str) or language not in _LANGUAGES
            or not isinstance(task_id, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,159}", task_id)
            or attempt.get("outcome") != "quality_accepted"
            or attempt.get("execution_profile_ref") != _EFFICIENT_PROFILE
            or attempt.get("early_completion") is not False):
        return False
    if isinstance(observed_at, str):
        try:
            stamp = datetime.fromisoformat(observed_at)
            observed_at = stamp.timestamp() if stamp.tzinfo is not None else None
        except (ValueError, OverflowError, OSError):
            return False
    clock = time.time() if now is None else now
    stamp = _number(observed_at, clock - _MAX_AGE, clock + 60)
    speed = _number(attempt.get("tokens_per_second"), 0.01, 100000)
    ttft = _number(attempt.get("first_token_ms"), 0, 300000)
    wall = _number(attempt.get("transport_wall_ms"), 1, 300000)
    generated = _number(attempt.get("generated_tokens"), 1, 1000000)
    if any(v is None for v in (stamp, speed, ttft, wall, generated)) or ttft > wall:
        return False
    key = (rid, digest, task, language, task_id)
    with _LOCK:
        # Startup warming can race a live turn. Deduplicate by actual mission ID.
        if key in _ROWS:
            return False
        _ROWS[key] = (stamp, speed, ttft, wall, phase_sample(attempt))
        if len(_ROWS) > _MAX_ROWS:
            del _ROWS[min(_ROWS, key=lambda k: _ROWS[k][0])]
    return True


def summary_for(resource_id: str, digest: str | None, task: str, language: str,
                *, now: float | None = None, allow_mixed: bool = False) -> dict[str, Any]:
    """Only digest-matched recent numeric observations; never emit private IDs."""
    digest = _digest(digest)
    if digest is None:
        return {"samples": 0}
    clock = time.time() if now is None else now
    with _LOCK:
        rows = [(k, row) for k, row in _ROWS.items()
                if k[:2] == (resource_id, digest) and clock - _MAX_AGE <= row[0] <= clock + 60]
    matched = [row for key, row in rows if key[2:4] == (task, language)]
    scope = "same_route_language"
    if not matched and allow_mixed:
        matched = [row for key, row in rows if key[2] in {"normal", "complex"}]
        scope = "mixed_conversation_routes"
    recent = sorted(matched, key=lambda row: row[0], reverse=True)[:8]
    if not recent:
        return {"samples": 0}
    speeds = [r[1] for r in recent]
    firsts = [r[2] for r in recent]
    return {"samples": len(recent), "scope": scope,
            "median_tokens_per_second": round(statistics.median(speeds), 3),
            "median_first_token_ms": round(statistics.median(firsts), 3),
            "median_transport_ms": round(statistics.median(r[3] for r in recent), 3),
            "observed_min_tokens_per_second": min(speeds),
            "observed_max_first_token_ms": max(firsts),
            **summarize_phases([r[4] for r in recent if r[4] is not None])}


def soft_token_target(summary: dict[str, Any], *, remaining_seconds: float,
                      caller_limit: int) -> int | None:
    """Conservative prompt hint only. No deadline, cap, or reasoning switch."""
    if summary.get("scope") != "same_route_language" or summary.get("samples", 0) < 2:
        return None
    remaining = _number(remaining_seconds, 0, 300)
    speed = _number(summary.get("observed_min_tokens_per_second"), .01, 100000)
    ttft = _number(summary.get("observed_max_first_token_ms"), 0, 300000)
    if remaining is None or speed is None or ttft is None or type(caller_limit) is not int or caller_limit < 192:
        return None
    target = int(max(0, remaining - ttft / 1000) * speed * .8)
    # Never promote a tiny, clearly insufficient target or constrain an answer
    # already within its caller ceiling. The provider limit is unchanged.
    return target if 96 <= target < caller_limit else None


def render_self_knowledge(summary: dict[str, Any]) -> str:
    text = (
        "MAESTRO IMPLEMENTED RUNTIME FACTS: Core governs permissions and delivery; "
        "Gateway uses one configured local Ollama model. The adapter maps output "
        "budget to num_predict (not max_new_tokens). The existing efficient first "
        "profile requests reduced thinking where supported; verified deterministic "
        "contracts can avoid model calls. Context compaction and bounded streaming "
        "already exist. Extra model passes cost time; speculative decoding and "
        "training compatibility are not established. Distinguish implemented "
        "capabilities, measured history and proposed changes. "
    )
    if summary.get("samples", 0):
        scope = ("same route/language" if summary.get("scope") == "same_route_language"
                 else "mixed conversational routes, not matched")
        text += (f"Recent same-digest accepted local attempts ({scope}, n={summary['samples']}): "
                 f"median decode={summary['median_tokens_per_second']:.2f} tokens/s; "
                 f"median first visible token={summary['median_first_token_ms']/1000:.2f}s; "
                 f"median full inference-request wall time={summary['median_transport_ms']/1000:.2f}s. "
                 "These are historical inference observations, not a current guarantee, "
                 "training throughput, or semantic certification. Reuse them before proposing new tests. ")
    else:
        text += "Recent matching inference measurements unavailable; do not invent them. "
    return (text + phase_guidance(summary)
            + "Prioritize feasible local improvements and identify only genuinely missing evidence.\n\n")
