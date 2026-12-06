"""Bounded recovery for malformed arithmetic plans; no model or I/O."""
from __future__ import annotations

import math

PROMPT_REVISION = "qualified-source-expression-recovery-v1"
_REPAIRABLE = frozenset({"expression_size", "expression_syntax", "expression_depth",
                        "expression_literal", "expression_operation", "source_coverage",
                        "unknown_source", "unknown_or_repeated_value", "ambiguous_value"})


def retry_allowed(reason: str, *, resource_calls: int, quality_retries: int,
                  retry_limit: int, previous_wall_ms: float, remaining_seconds: float) -> bool:
    """One repair only; preserve deadlines and allow a full prior-duration estimate."""
    if (reason not in _REPAIRABLE or resource_calls != 1 or quality_retries != 0
            or retry_limit < 1):
        return False
    if (type(previous_wall_ms) not in (int, float) or type(remaining_seconds) not in (int, float)
            or not math.isfinite(previous_wall_ms) or not math.isfinite(remaining_seconds)
            or not 0 < previous_wall_ms <= 300000 or not 0 < remaining_seconds <= 300):
        return False
    return remaining_seconds >= max(15.0, previous_wall_ms / 1000.0 + 10.0)


def retry_instruction(original: str, language: str) -> str:
    """Do not copy the invalid draft or add quantities to the problem."""
    note = ("\n\nCORRECTION : retourne uniquement la formule avec les lettres sources, sans signe égal, "
            "résultat numérique ni balises. Si impossible, NULL." if language == "fr" else
            "\n\nCORRECTION: return only the formula using source letters, no equals sign, "
            "numeric result or markup. If impossible, NULL.")
    return original + note
