"""Read-only, bounded host facts for relevant local technical questions.

No model calls, identifiers, private paths, GPU training claims or permissions.
Static hardware facts are prepared at Gateway startup; volatile facts are
sampled only for relevant requests with a short TTL. Unknown is not zero.
"""
from __future__ import annotations

import http.client
import math
import os
import platform
import re
import shutil
import subprocess
import threading
import time
from datetime import date
from pathlib import Path
from typing import Any

_LOCK = threading.RLock()
_STATIC: dict[str, Any] | None = None
_VOLATILE: dict[str, Any] | None = None
_SAMPLED = 0.0
TTL_SECONDS = 30.0

_LOCAL = re.compile(
    r"\b(?:macos|macbook|ordinateur|machine|computer|laptop|"
    r"rechner|mac|pc|h[oô]te|host|workstation|localement|locally|"
    r"lokal|local)\b|(?:محلي|حاسوب)", re.I)
_TECH = re.compile(
    r"\b(?:mod[eè]les?|model[sl]?|llm|ia|ai|ki|raisonn\w*|reason\w*|"
    r"reasonning|entra[iî]n\w*|train\w*|fine[- ]?tun\w*|inference|"
    r"inf[ée]rence|cpu|gpu|ram|vram|m[ée]moire|memory|processeur|"
    r"processor|hardware|mat[ée]riel|ressources?|resources?|"
    r"quantiz\w*|quantifi\w*|performance|tokens?|calcul|compute)\b|"
    r"(?:نموذج|تدريب|ذاكرة|معالج)", re.I)
_THIS_HOST = re.compile(
    r"\b(?:mon|ma|mes|notre|nos|ce|cet|cette|ici|my|our|this|"
    r"here|mein\w*|unser\w*|dies\w*|hier|meu|minha|nosso|"
    r"mi|nuestro|mio|nostro|moj|na[šs])\b|(?:محلي|جهازي|هذا)", re.I)


def relevant(prompt: str) -> bool:
    """Conservative topic gate, not authority to execute or inspect workspaces."""
    text = str(prompt or "")
    return bool(_LOCAL.search(text) and _TECH.search(text)
                and (_THIS_HOST.search(text)
                     or re.search(r"\b(?:localement|locally|lokal)\b", text, re.I)))


def _sysctl_int(key: str) -> int | None:
    # Only three fixed read-only keys; no user-controlled command arguments.
    if key not in {"hw.physicalcpu", "hw.logicalcpu", "hw.memsize"}:
        return None
    try:
        raw = subprocess.check_output(
            ["/usr/sbin/sysctl", "-n", key], text=True, timeout=1,
            stderr=subprocess.DEVNULL).strip()
        n = int(raw)
        return n if 0 < n <= 2**60 else None
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def collect_static() -> dict[str, Any]:
    system, arch = platform.system(), platform.machine().lower()
    facts: dict[str, Any] = {
        "os": system if system in {"Darwin", "Linux", "Windows"} else "unknown",
        "architecture": arch if arch in {"x86_64", "amd64", "arm64", "aarch64",
                                           "i386", "i686", "armv7l"} else "unknown",
        "physical_cores": None, "logical_cpus": None, "ram_bytes": None,
    }
    if system == "Darwin":
        facts["physical_cores"] = _sysctl_int("hw.physicalcpu")
        facts["logical_cpus"] = _sysctl_int("hw.logicalcpu")
        facts["ram_bytes"] = _sysctl_int("hw.memsize")
        version = platform.mac_ver()[0]
        if re.fullmatch(r"[0-9]+(?:\.[0-9]+){1,3}", version):
            facts["macos_version"] = version
    else:
        n = os.cpu_count()
        facts["logical_cpus"] = n if type(n) is int and n > 0 else None
        try:
            pages, size = os.sysconf("SC_PHYS_PAGES"), os.sysconf("SC_PAGE_SIZE")
            if pages > 0 and size > 0:
                facts["ram_bytes"] = pages * size
        except (AttributeError, OSError, ValueError):
            pass
    if (facts["physical_cores"] is not None and facts["logical_cpus"] is not None
            and facts["physical_cores"] > facts["logical_cpus"]):
        facts["physical_cores"] = None
    return facts


def collect_volatile() -> dict[str, Any]:
    facts: dict[str, Any] = {"disk_free_bytes": None, "memory_pressure_free_pct": None,
                             "resident_vram_bytes": None, "resident_size_bytes": None,
                             "resident_context": None}
    try:
        facts["disk_free_bytes"] = shutil.disk_usage(Path.home()).free
    except OSError:
        pass
    if platform.system() == "Darwin":
        try:
            result = subprocess.check_output(
                ["/usr/bin/memory_pressure", "-Q"], text=True, timeout=1,
                stderr=subprocess.DEVNULL)
            match = re.search(r"System-wide memory free percentage:\s*(\d+)%", result)
            if match and 0 <= int(match.group(1)) <= 100:
                facts["memory_pressure_free_pct"] = int(match.group(1))
        except (OSError, subprocess.SubprocessError):
            pass
    # Observe the existing local provider only. No generate, pull or new model.
    # Do not transfer the private configured identifier into the context.
    try:
        from .startup_warmup import _configured_name, _models, _is_model, _request
        name = _configured_name(os.environ.get("MAESTRO_SINGLE_MODEL_RESOURCE_ID", ""))
        if name is not None:
            rows = [r for r in _models(_request("/api/ps")) if _is_model(r, name)]
            if len(rows) == 1 and not any(rows[0].get(k) for k in
                    ("remote_model", "remote_host", "remote", "cloud")):
                for dest, key in (("resident_vram_bytes", "size_vram"),
                                  ("resident_size_bytes", "size"),
                                  ("resident_context", "context_length")):
                    n = rows[0].get(key)
                    if type(n) is int and 0 <= n <= 2**60:
                        facts[dest] = n
    except (OSError, RuntimeError, ValueError, TypeError, ImportError, http.client.HTTPException):
        pass
    return facts


def prepare_hardware_context() -> None:
    global _STATIC, _VOLATILE, _SAMPLED
    with _LOCK:
        _STATIC = collect_static()
        _VOLATILE = collect_volatile()
        _SAMPLED = time.monotonic()


def snapshot() -> dict[str, Any]:
    global _STATIC, _VOLATILE, _SAMPLED
    with _LOCK:
        if _STATIC is None:
            _STATIC = collect_static()
        if _VOLATILE is None or time.monotonic() - _SAMPLED >= TTL_SECONDS:
            _VOLATILE = collect_volatile()
            _SAMPLED = time.monotonic()
        return {**_STATIC, **_VOLATILE}


def _number(value: Any) -> str:
    return str(value) if type(value) is int and value >= 0 else "unknown"


def _gib(value: Any) -> str:
    return f"{value / 2**30:.2f} GiB" if type(value) is int and value >= 0 else "unknown"


def render(facts: dict[str, Any]) -> str:
    os_name = facts.get("os")
    os_label = {"Darwin": "macOS", "Windows": "Windows", "Linux": "Linux"}.get(os_name, "unknown")
    arch = facts.get("architecture")
    arch = arch if arch in {"x86_64", "amd64", "arm64", "aarch64", "i386", "i686", "armv7l"} else "unknown"
    version = facts.get("macos_version")
    if os_label == "macOS" and isinstance(version, str) and re.fullmatch(r"[0-9]+(?:\.[0-9]+){1,3}", version):
        os_label += " " + version
    return (
        "VERIFIED LOCAL HOST FACTS (observations, not permissions): "
        f"OS={os_label}; architecture={arch} (runtime architecture); "
        f"physical CPU cores={_number(facts.get('physical_cores'))}; "
        f"logical CPUs={_number(facts.get('logical_cpus'))}; "
        f"installed RAM={_gib(facts.get('ram_bytes'))}; "
        f"disk free={_gib(facts.get('disk_free_bytes'))}; "
        f"macOS memory-pressure free percentage={_number(facts.get('memory_pressure_free_pct'))}; "
        f"configured resident model allocation={_gib(facts.get('resident_size_bytes'))}; "
        f"provider-reported VRAM allocation={_gib(facts.get('resident_vram_bytes'))}; "
        f"resident context={_number(facts.get('resident_context'))}. "
        "Volatile values are recent observations, not guaranteed availability. "
        "Memory-pressure percentage is not available RAM bytes. "
        "Provider VRAM allocation is not proof of GPU training support. "
        "Do not infer physical Apple Silicon/Intel hardware solely from process architecture (translation is possible). "
        "Distinguish inference, fine-tuning and pretraining; give conditional estimates "
        "when workload or training measurements are missing. Respect exclusive-local "
        "requirements; do not propose cloud as the local solution. "
        "Answer the user directly in the requested language.\n\n"
    )


_MODEL_TOPIC = re.compile(r"\b(?:mod[eè]les?|models?|llm|ia|ai|ki)\b|نموذج", re.I)
_TRAINING_TOPIC = re.compile(
    r"\b(?:d[eé]velopp\w*|develop\w*|entra[iî]n\w*|train\w*|"
    r"fine[- ]?tun\w*|pr[eé][- ]?entra[iî]n\w*|pretrain\w*|"
    r"distill\w*|anpass\w*|entwickel\w*)\b|تدريب|تطوير", re.I)


def training_planning_requested(prompt: str) -> bool:
    return bool(relevant(prompt) and _MODEL_TOPIC.search(prompt)
                and _TRAINING_TOPIC.search(prompt))


def render_training_plan(facts: dict[str, Any], *, today: date | None = None) -> str:
    # Separate inventory from provider observations. Do not equate an
    # inference allocation with installed VRAM or training capability.
    arch = facts.get("architecture")
    arch = arch if arch in {"x86_64", "amd64", "arm64", "aarch64", "i386",
                             "i686", "armv7l"} else "unknown"
    os_label = {"Darwin": "macOS", "Windows": "Windows", "Linux": "Linux"}.get(
        facts.get("os"), "unknown")
    return (
        f"LOCAL EVIDENCE as of {(today or date.today()).isoformat()}: "
        f"{os_label}; process architecture={arch}; "
        f"CPU cores physical/logical={_number(facts.get('physical_cores'))}/"
        f"{_number(facts.get('logical_cpus'))}; installed RAM={_gib(facts.get('ram_bytes'))}; "
        f"disk free={_gib(facts.get('disk_free_bytes'))}; "
        f"current provider inference VRAM allocation={_gib(facts.get('resident_vram_bytes'))}. "
        "UNKNOWN: physical GPU inventory, installed VRAM, memory architecture, "
        "training backend compatibility, measured training throughput. "
        "Zero inference VRAM does not imply no GPU. Process architecture does not prove physical hardware. "
        "Answer in the user's language. Distinguish (1) improving reasoning of an existing local model "
        "with orchestration/evaluation without training, (2) fine-tuning if a measured backend supports it, "
        "(3) training from scratch. No unconditional duration, maximum parameter count, "
        "GPU requirement or technology forecast from these observations. "
        "For timing, state missing workload and measured speed; training time = training tokens / measured training tokens per second. "
        "Respect local-only scope. For an ordinary question give the conclusion first, "
        "then three short options and the missing measurement; omit introductions, "
        "repetitions and speculative forecasts. Honor explicit requests for detail.\n\n"
    )


_ESTIMATE_QUESTION = re.compile(
    r"^\s*(?:combien de temps\b|how long\b|wie lange\b)", re.I)
_ESTIMATE_DETAIL = re.compile(
    r"\b(?:d[eé]tail\w*|exhausti\w*|approfond\w*|detailed|comprehensive|"
    r"exactement|exactly|uniquement|only|format|tableau|table|phrases?|"
    r"sentences?|paragraph\w*|mots|words|pr[eé]c[eé]dent\w*|previous|"
    r"comme avant|as before|ci-dessus|above|selon|based on|d['’]apr[eè]s)\b", re.I)


def compact_estimate_requested(prompt: str) -> bool:
    """Only short standalone estimate questions, not explicit output contracts."""
    value = str(prompt or "").strip()
    return bool(training_planning_requested(value) and len(value) <= 240
                and value.endswith("?") and value.count("?") == 1
                and "\n" not in value and _ESTIMATE_QUESTION.search(value)
                and not _ESTIMATE_DETAIL.search(value))


def compact_estimate_instruction(*, prompt: str, language: str, retry: bool = False) -> str:
    # The answer remains model-generated. This is a soft effort target, not a
    # reduced output ceiling or a predetermined answer.
    return (
        f"Answer in {language}. Give a direct, complete answer in about "
        + ("45-65" if retry else "60-85")
        + " words, without a preamble or a second conclusion. "
        "Distinguish improvement without training, fine-tuning, and training "
        "from scratch; identify the measurement needed for a reliable estimate. "
        "Do not invent hardware or dates. Stop when the answer is complete.\n"
        "CURRENT USER REQUEST:\n" + prompt
    )


# Admission of numerical durations is separate from prose generation.
# The current collector observes inference resources, not training throughput
# or the workload required to meet a target reasoning quality.
_DURATION_QUANTITY = re.compile(
    r"\b(?:\d+(?:[.,]\d+)?|un(?:e)?|deux|trois|quatre|cinq|six|sept|huit|neuf|dix|"
    r"vingt|trente|quarante|cinquante|cent|mille|quelques|plusieurs|"
    r"one|two|three|four|five|six|seven|eight|nine|ten|twenty|thirty|"
    r"forty|fifty|hundred|thousand|few|several|multiple|"
    r"ein(?:e|en)?|zwei|drei|vier|fünf|sechs|sieben|acht|neun|zehn|"
    r"zwanzig|hundert|tausend|einige|mehrere)"
    r"[\s\u00a0]*(?:secondes?|seconds?|sekunden?|minutes?|minuten?|"
    r"heures?|hours?|stunden?|jours?|days?|tage[n]?|semaines?|weeks?|"
    r"wochen?|mois|months?|monate[n]?|ans?|années?|years?|jahre[n]?|"
    r"siècles?|centuries|jahrhunderte[n]?|h|hrs?|d)\b", re.I)


def unmeasured_estimate_scope(prompt: str, user_context: str = "") -> bool:
    """Abstain on explicit numerical scenarios or dependent requests.

    No training throughput/workload is collected by this Gateway. User-supplied
    numeric scenarios remain outside this conservative output contract; they
    are not silently promoted to verified measurements.
    """
    return bool(compact_estimate_requested(prompt)
                and not re.search(r"\d", prompt + "\n" + user_context)
                and not re.search(r"\b(?:si|if|assuming|supposons|angenommen|wenn)\b",
                                  prompt, re.I))


def unmeasured_duration_defect(candidate: str) -> str | None:
    """A narrow quantitative-claim check, not a general factual verifier.

    In a standalone unknown-duration answer, even illustrative numerical time
    ranges are excluded: the user did not supply a quantitative scenario.
    """
    text = re.sub(r"[*_\x60]", "", str(candidate or ""))
    return ("hardware_duration_evidence_missing"
            if _DURATION_QUANTITY.search(text) else None)


UNKNOWN_ESTIMATE_INSTRUCTION = (
    "DURATION EVIDENCE: UNKNOWN. No training workload or measured training "
    "throughput is available. The answer must explicitly state that a reliable "
    "duration cannot yet be calculated. Give no numerical time range or illustrative "
    "duration. Explain the three approaches and the measurements required. "
    "Do not infer the physical GPU from provider allocation. Finish concisely.\n\n"
)


def compact_retry_fits(*, remaining: float, tokens_per_second: Any,
                       first_token_ms: Any, requested_tokens: int) -> bool:
    """Admission estimate, never a promise of completion or extra authority."""
    if type(tokens_per_second) not in (int, float) or not math.isfinite(tokens_per_second) or tokens_per_second <= 0:
        return False
    if type(first_token_ms) not in (int, float) or not math.isfinite(first_token_ms) or first_token_ms < 0:
        return False
    if not math.isfinite(remaining) or requested_tokens < 192:
        return False
    # Conservative reserve for first-token latency, 192 generated tokens
    # (including possible reasoning), variance, and final acceptance.
    return remaining >= first_token_ms / 1000 + 1.25 * 192 / tokens_per_second + 5


# A deliberately narrow known-defect screen, not semantic certification.
# Only affirmative unverified claims; unknown/conditional explanations pass.
_UNSUPPORTED_GPU = re.compile(
    r"\b(?:n['’]a\s+(?:pas|aucune?)\s+(?:de\s+)?(?:gpu|carte graphique|m[eé]moire vid[eé]o)\b|"
    r"(?:has|have)\s+no\s+(?:dedicated\s+)?(?:gpu|graphics card|video memory)\b|"
    r"(?:does not|doesn['’]t)\s+have\s+(?:a\s+)?(?:dedicated\s+)?gpu\b)", re.I)
_UNSUPPORTED_UNIFIED = re.compile(
    r"\b(?:votre|notre|your|our|this|ce)\s+(?:mac|ordinateur|computer)\b"
    r".{0,80}\b(?:utilise|poss[eè]de|dispose|uses|has)\b"
    r".{0,45}\b(?:m[eé]moire unifi[eé]e|unified memory)\b|"
    r"\b(?:le|son|the|its)\s+contr[oô]leur de m[eé]moire unifi[eé]\b", re.I)
_UNCERTAIN = re.compile(
    r"\b(?:si|if|supposons|assuming|hypoth[eè]se|hypothetical|"
    r"impossible de (?:dire|conclure|affirmer|savoir)|"
    r"ne (?:prouve|signifie|d[eé]montre) pas|"
    r"(?:does not|doesn['’]t) (?:prove|mean|establish)|"
    r"on ne (?:peut|sait)|cannot (?:infer|conclude|tell|determine))\b", re.I)


def training_known_defect(candidate: str) -> str | None:
    for sentence in re.split(r"(?<=[.!?。！？])\s+|\n+", str(candidate or "")):
        sentence = sentence.replace("**", "").replace("__", "")
        for pattern, reason in ((_UNSUPPORTED_GPU, "hardware_gpu_inventory_unverified"),
                                (_UNSUPPORTED_UNIFIED, "hardware_memory_architecture_unverified")):
            match = pattern.search(sentence)
            if match:
                # A condition in a preceding clause does not license a
                # factual assertion in the following clause ("even if ..., it has no GPU").
                prefix = re.split(r"[,;]", sentence[:match.start()])[-1]
                if not _UNCERTAIN.search(prefix):
                    return reason
    return None


def instruction_for(prompt: str, *, operational_self_knowledge: bool = False) -> str:
    if not relevant(prompt):
        return ""
    try:
        facts = snapshot()
        if not operational_self_knowledge and training_planning_requested(prompt):
            return render_training_plan(facts)
        return render(facts)
    except Exception:
        # A failed observation is not permission or a reason to block chat.
        return ("Local host facts unavailable. Do not invent hardware, training "
                "support or durations; state uncertainty and respect local-only scope.\n\n")
