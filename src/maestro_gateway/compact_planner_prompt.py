"""Compact, lossless input capsule for the existing arithmetic planner."""
from __future__ import annotations

import json

PROMPT_REVISION = "compact-source-expression-v1"


def compact_instruction(language: str, quantities: tuple[tuple[str, int], ...], prompt: str) -> str:
    # The unmodified problem contains the original lexical occurrences. Do not
    # repeat those tokens in the label table; keep the numeric binding (including
    # word multipliers and distinct occurrences of equal values).
    facts = " ".join(f"{chr(65+i)}={value}" for i, (_, value) in enumerate(quantities))
    if language == "fr":
        rule = ("UNE expression arithmétique seule, non calculée. Chaque quantité une fois "
                "(lettre ou valeur). + - * / et parenthèses. Sinon NULL. Exemple: (A+B)*C.")
    else:
        rule = ("ONE arithmetic expression only, unevaluated. Each source quantity once "
                "(label or value). + - * / and parentheses. Otherwise NULL. Example: (A+B)*C.")
    return rule + "\nINPUTS: " + facts + "\nPROBLEM DATA: " + json.dumps(prompt, ensure_ascii=False)
