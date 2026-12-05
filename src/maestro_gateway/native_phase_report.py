"""Bounded native reporting over existing phase summaries; no provider call."""
from __future__ import annotations

import math
import re
from typing import Any

# Full-turn grammar: an explicitly bounded report, not arbitrary analysis,
# compound requests, translations, external review, or instructions to act.
_FR_REPORT = re.compile(
    r"(?:rapport (?:de |sur la )latence d'inf[ée]rence locale|"
    r"(?:[àa] partir de tes mesures locales,? )?explique comment se r[ée]partit ta latence d'inf[ée]rence "
    r"entre le chargement du mod[èe]le, l'[ée]valuation du contexte, le d[ée]codage et le temps non attribu[ée])"
    r"[.?]?(?: identifie le poste majoritaire si les preuves suffisent,? puis propose "
    r"(?:deux|2) optimisations concr[èe]tes sans changer de mod[èe]le[.?]?)?", re.I)
_EN_REPORT = re.compile(
    r"(?:local inference latency report|(?:using your local measurements,? )?"
    r"explain how your inference latency is divided between model loading, "
    r"(?:prompt|context) evaluation, decoding and unattributed time)"
    r"[.?]?(?: identify the majority phase if (?:the )?evidence (?:is sufficient|supports it),? "
    r"(?:then )?suggest (?:two|2) concrete optimizations without changing (?:the |your )?model[.?]?)?", re.I)


def phase_report_requested(prompt: str, language: str, *, ordinary_scope: bool,
                           caller_limit: int) -> bool | None:
    """Return advice requested (True/False), or None to retain normal routing."""
    if not ordinary_scope or caller_limit < 512 or len(prompt) > 600:
        return None
    pattern = {"fr": _FR_REPORT, "en": _EN_REPORT}.get(language)
    value = " ".join(prompt.replace("’", "'").split())
    if pattern is None or pattern.fullmatch(value) is None:
        return None
    return bool(re.search(r"\b(?:propose|suggest)\b", value, re.I))


_LABELS = ("load", "prefill", "decode", "unattributed")
_NAMES = {"fr": ("Chargement du modèle", "Évaluation du contexte", "Décodage", "Temps non attribué"),
          "en": ("Model loading", "Prompt evaluation", "Decoding", "Unattributed time")}


def _checked_phases(summary: dict[str, Any]) -> tuple[int, list[float], str] | None:
    n, shares = summary.get("phase_samples"), summary.get("phase_shares_pct")
    if (type(n) is not int or not 1 <= n <= 8 or not isinstance(shares, dict)
            or set(shares) != set(_LABELS)
            or summary.get("scope") not in {"same_route_language", "mixed_conversation_routes"}):
        return None
    vals = [shares[k] for k in _LABELS]
    if any(type(v) not in (int, float) or not math.isfinite(v) or not 0 <= v <= 100 for v in vals):
        return None
    if abs(sum(vals) - 100) > .21:  # four independently rounded tenths
        return None
    index = max(range(4), key=lambda i: vals[i])
    majority = _LABELS[index] if n >= 2 and index != 3 and vals[index] > 50 else "unknown"
    if majority != summary.get("observed_majority_phase"):
        return None
    return n, vals, majority


def render_phase_report(summary: dict[str, Any], language: str, *, advice: bool) -> str:
    """Render actual aggregate evidence, with conditional engineering priorities."""
    if language not in _NAMES:
        raise ValueError("unsupported native report language")
    fr = language == "fr"
    checked = _checked_phases(summary)
    majority = "unknown"
    if checked is None:
        out = ("Mesures locales compatibles insuffisantes : répartition et poste majoritaire inconnus. "
               "Aucun pourcentage n'est établi." if fr else
               "Insufficient compatible local measurements: phase shares and majority are unknown. "
               "No percentage is established.")
    else:
        n, vals, majority = checked
        scope = ("même route et langue" if summary["scope"] == "same_route_language" else "routes mixtes, non appariées") if fr else (
            "same route and language" if summary["scope"] == "same_route_language" else "mixed, unmatched routes")
        out = (f"Répartition historique locale ({n} observations, {scope}) :" if fr else
               f"Historical local breakdown ({n} observations, {scope}):")
        for name, value in zip(_NAMES[language], vals):
            number = f"{value:.1f}".replace(".", ",") if fr else f"{value:.1f}"
            out += f"\n- {name} : {number} %" if fr else f"\n- {name}: {number}%"
        if majority != "unknown":
            name = _NAMES[language][_LABELS.index(majority)]
            out += (f"\n\nPoste majoritaire observé : {name.lower()}." if fr else
                    f"\n\nObserved majority phase: {name.lower()}.")
        else:
            out += "\n\nAucun poste majoritaire établi." if fr else "\n\nNo majority phase established."
        out += (" Le résidu ne mesure pas le réseau ni le stockage. Ces parts ne prouvent pas la cause matérielle." if fr else
                " The residual is not measured network or storage time. These shares do not prove a hardware cause.")
    if advice:
        # Priorities, not a claim that settings have been changed or gains measured.
        if fr:
            choices = {
                "load": ("Vérifier la pression mémoire avant d'ajuster la résidence du modèle.", "Comparer à froid et à chaud sur une tâche identique."),
                "prefill": ("Retirer le contexte redondant sans perdre les faits utiles.", "Comparer le nombre de tokens du prompt et le temps d'évaluation à qualité égale."),
                "decode": ("Éviter les appels neuronaux redondants pour les calculs natifs admissibles.", "Réduire les répétitions dans les réponses et mesurer la durée à qualité égale."),
                "unknown": ("Réutiliser les calculs natifs admissibles au lieu d'une génération neuronale.", "Comparer les phases sur des requêtes identiques avant de modifier le runtime."),
            }
        else:
            choices = {
                "load": ("Check memory pressure before adjusting model residency.", "Compare cold and warm runs on the same task."),
                "prefill": ("Remove redundant context without losing necessary facts.", "Compare prompt tokens and evaluation time at equal quality."),
                "decode": ("Avoid redundant model calls for eligible native calculations.", "Reduce repetitive output and measure duration at equal quality."),
                "unknown": ("Reuse eligible native calculations instead of model generation.", "Compare phases on matched requests before changing runtime settings."),
            }
        a, b = choices[majority]
        out += ("\n\nDeux priorités à vérifier :" if fr else "\n\nTwo priorities to validate:") + f"\n1. {a}\n2. {b}"
    return out
