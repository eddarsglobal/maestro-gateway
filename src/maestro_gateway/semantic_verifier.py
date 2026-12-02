"""Deterministic semantic verification for MAESTRO's tiny DIRECT fast lane.

This module intentionally covers only prompts whose requested answer can be
proved locally without an LLM. Unsupported natural-language requests return
``None`` and continue through the normal governed response-quality path.
"""
from __future__ import annotations

import ast
from dataclasses import dataclass
from fractions import Fraction
import math
import operator
import re
import unicodedata
from typing import Any

from .symbolic_task_prover import prove_symbolic_task


@dataclass(frozen=True, slots=True)
class DeterministicExpectation:
    subtask: str
    expected: str


@dataclass(frozen=True, slots=True)
class SemanticVerification:
    accepted: bool
    subtask: str
    expected: str
    observed: str
    # Narrow diagnostic taxonomy only; does not prove general semantic truth.
    # Existing four-argument constructions remain compatible.
    failure_kind: str | None = None


_CONDITIONAL_EN = re.compile(
    r"(?:return|reply|respond|answer)\s+(?:exactly\s+|only\s+)?(?P<yes>[\w-]+)\s+"
    r"if\s+(?P<n>-?\d+)\s+is\s+(?:an?\s+)?(?P<prop>even|odd|prime)\b.*?"
    r"otherwise\s+(?:return|reply|respond|answer)\s+(?:exactly\s+|only\s+)?(?P<no>[\w-]+)",
    re.I | re.S,
)
_CONDITIONAL_FR = re.compile(
    r"(?:r[eé]ponds?|retourne|donne)\s+(?:exactement\s+|uniquement\s+|seulement\s+)?(?P<yes>[\w-]+)\s+"
    r"si\s+(?P<n>-?\d+)\s+est\s+(?:un\s+nombre\s+)?(?P<prop>pair|impair|premier)\b.*?"
    r"sinon\s+(?:r[eé]ponds?|retourne|donne)?\s*(?:exactement\s+|uniquement\s+|seulement\s+)?(?P<no>[\w-]+)",
    re.I | re.S,
)
_ARITH = re.compile(
    r"(?:compute|calculate|calcule|calculer|berechne|calcola|calcula|izračunaj|izracunaj|احسب)\s+"
    r"(?P<expr>[-+*/%()\d\s.]{3,80})",
    re.I,
)
# SIQ-P0.2: conservative, language-aware *intent* detection surrounding a
# language-independent arithmetic AST. A locally proved expression must not be
# left to a weak language model merely because the imperative is non-English.
# Supported surface forms are auditable and extensible; unknown forms ABSTAIN.
# This is not a multilingual grammar or natural-language semantics evaluator.
_SIQ_MATH_PREFIX = re.compile(
    r"^\s*(?:calculate|compute|calcule|calculer|berechne|"
    r"calcola|calcula|izračunaj|izracunaj|احسب|计算|"
    r"hesabu|вычисли|вычислите)\s+", re.I
)
_SIQ_MATH_EXPR_FIRST = re.compile(
    r"^\s*(?P<expr>[-+*/%()\d\s.]{3,80})\s*", re.U
)
_SIQ_MATH_EXPRESSION = re.compile(r"^(?P<expr>[-+*/%()\d\s.]{3,80})", re.U)
_SIQ_ONLY_NUMBER_TAILS = (
    # Restrict output to a single integer; do not bypass the model for
    # explanation, translation, quoted expressions or multi-task requests.
    re.compile(r"^return only the integer,? with no other text\.?$", re.I),
    re.compile(r"^réponds uniquement par le nombre entier,? sans texte\.?$", re.I),
    re.compile(r"^antworte nur mit der ganzen zahl,? ohne zusätzlichen text\.?$", re.I),
    re.compile(r"^أجب بالعدد الصحيح فقط دون أي كلمات[.؟]?$"),
    re.compile(r"^responde apenas com o número inteiro,? sem outras palavras\.?$", re.I),
    re.compile(r"^responde únicamente con el número entero,? sin palabras\.?$", re.I),
    re.compile(r"^odgovori samo cijelim brojem,? bez dodatnog teksta\.?$", re.I),
    re.compile(r"^rispondi soltanto con il numero intero,? senza testo aggiuntivo\.?$", re.I),
    re.compile(r"^只输出整数[。.]?$"),
    re.compile(r"^を計算し、整数だけを答えてください[。.]?$"),
    re.compile(r"^की गणना करें[।.]?\s*केवल पूर्णांक लिखें[।.]?$"),
    re.compile(r"^işlemini hesaplayın\.?\s*yalnızca tam sayıyı yazın\.?$", re.I),
    re.compile(r"^jibu kwa nambari kamili pekee\.?$", re.I),
    re.compile(r"^выведи только целое число\.?$", re.I),
)


def strict_multilingual_arithmetic(prompt: str) -> DeterministicExpectation | None:
    """Prove ONE arithmetic result after bounding instruction and output scope.

    This is intentionally opt-in for explicit output-only arithmetic utterances.
    A single model is never loaded; unknown/compound requests return None.
    """
    if len(prompt) > 480 or "\n" in prompt or '"' in prompt or "'" in prompt:
        return None
    m = _SIQ_MATH_PREFIX.match(prompt)
    start = m.end() if m else 0
    expression = _SIQ_MATH_EXPRESSION.match(prompt[start:])
    if expression is None:
        return None
    raw = expression.group("expr").strip().rstrip(". ")
    if len(re.findall(r"\d+", raw)) < 2 or not re.search(r"[+*/%\-]", raw):
        return None
    tail = prompt[start + expression.end():].strip()
    # The command-first grammars use a clause separator; the expression-first
    # grammars (JA/HI/TR) put the mathematical verb in the suffix.
    if not m and not any(tail.startswith(marker) for marker in ("を計算", "की गणना", "işlemini ")):
        return None
    tail = tail.lstrip(".】【。। ").strip()
    if not any(pattern.fullmatch(tail) for pattern in _SIQ_ONLY_NUMBER_TAILS):
        return None
    try:
        result = _safe_number(ast.parse(raw, mode="eval"))
        if isinstance(result, float) and not result.is_integer():
            return None
        return DeterministicExpectation("arithmetic", _format_number(result))
    except (SyntaxError, ValueError, OverflowError, ZeroDivisionError, TypeError):
        return None


def _siq_safe_bare_literal(value: str) -> bool:
    """Never turn bare lower-case inflected nouns into a proven echo value.

    E.g. Croatian 'Odgovori samo slovom' (answer using a letter) is not
    an instruction to print 'slovom'. Explicit uppercase codes remain legal.
    """
    # Restrict only ambiguous lowercase *Latin-script* unquoted words.
    # Non-Latin scripts (e.g. Arabic affirmative نعم) retain prior behavior;
    # explicit quoted/colon forms are governed separately.
    return not (value.isalpha() and value.islower()
                and all('LATIN' in unicodedata.name(c, '') for c in value))


_SORT = re.compile(
    r"(?:sort|trie|trier|ordonne|ordena|sortiraj).{0,50}?(?P<nums>-?\d+(?:\s*[,;]\s*-?\d+){1,20})",
    re.I | re.S,
)
_PIPE_SEQUENCE = re.compile(
    r"(?<![\w.|-])(?P<seq>[\w.-]+(?:\|[\w.-]+){1,20})(?![\w.|-])",
    re.UNICODE,
)
_EXTRACTION_ORDINALS: tuple[tuple[int, re.Pattern[str]], ...] = (
    (0, re.compile(
        r"(?:first\s+(?:item|element)|premi(?:er|ère)\s+(?:[eé]l[eé]ment|item)|"
        r"erst(?:e|es|en)\s+(?:element|eintrag)|primo\s+(?:elemento|item)|"
        r"(?:primer|primero)\s+(?:elemento|item)|primeiro\s+(?:elemento|item)|"
        r"prvi\s+(?:element|unos)|العنصر\s+الأول)",
        re.I | re.UNICODE,
    )),
    (1, re.compile(
        r"(?:second\s+(?:item|element)|deuxi[eè]me\s+(?:[eé]l[eé]ment|item)|"
        r"zweit(?:e|es|en)\s+(?:element|eintrag)|secondo\s+(?:elemento|item)|"
        r"segundo\s+(?:elemento|item)|drugi\s+(?:element|unos)|العنصر\s+الثاني)",
        re.I | re.UNICODE,
    )),
    (2, re.compile(
        r"(?:third\s+(?:item|element)|troisi[eè]me\s+(?:[eé]l[eé]ment|item)|"
        r"dritt(?:e|es|en)\s+(?:element|eintrag)|terzo\s+(?:elemento|item)|"
        r"tercer(?:o)?\s+(?:elemento|item)|terceiro\s+(?:elemento|item)|"
        r"tre[cć]i\s+(?:element|unos)|العنصر\s+الثالث)",
        re.I | re.UNICODE,
    )),
)
# FIXED2: Only certify extraction when its directive and source are unambiguous.
# "Find the first ordinal anywhere" is not a proof of user intent.
_EXTRACTION_COMMAND = re.compile(
    r"\b(?:return|reply|respond|answer|extract|give|pick|select|"
    r"retourne|retourner|r[eé]ponds?|donne|extrais|extrait|renvoie|choisis|"
    r"gib|extrahiere|nimm|"
    r"estrai|restituisci|scegli|"
    r"devuelve|extrae|elige|retorna|devolve|"
    r"vrati|izdvoji|odaberi|antworte|nenne|responde|rispondi|odgovori)\b|"
    r"(?:استخرج|أرجع|ارجع|أعط|اعط|أعد|اعد|اختر)",
    re.I | re.UNICODE,
)
_EXTRACTION_NEGATION = re.compile(
    r"(?:\b(?:not|no|pas|nicht|ne|non|nemoj|nije|ni|sin|sem)\s+"
    r"(?:(?:the|le|la|les|l['’]|de|el|lo|il|das|den|die|der|o|a|samo|only|uniquement)\s+){0,3}"
    r"|\b(?:instead\s+of|rather\s+than|au\s+lieu\s+de|plut[oô]t\s+que)\s+"
    r"(?:(?:the|le|la|l['’])\s+)?"
    r"|(?:ليس|وليس|لا|غير)\s*)$",
    re.I | re.UNICODE,
)
_EXTRACTION_SOURCE_CUE = re.compile(
    r"(?:\b(?:dans|from|in|aus|da|de|do|iz|od)\b\s+"
    r"(?:(?:la|le|the|die|der|das|lista|liste|list|sequence|s[eé]quence)\s+){0,3}"
    r"|(?:في|من)\s*)$",
    re.I | re.UNICODE,
)
_EXTRACTION_COORDINATED = re.compile(
    r"\b(?:first|second|third|premi\w*|deuxi\w*|troisi\w*|1st|2nd|3rd)\b"
    r"\s+(?:(?:item|element|[eé]l[eé]ment)\s+)?(?:or|ou|oder|ili|o|أو)\s+"
    r"(?:(?:the|le|la|das|der)\s+)?(?:first|second|third|premi\w*|deuxi\w*|troisi\w*|1st|2nd|3rd)\b",
    re.I | re.UNICODE,
)
_EXTRACTION_MULTITASK = re.compile(
    r"\b(?:and\s+(?:then\s+)?(?:explain|summarize|translate|compare)|"
    r"et\s+(?:puis\s+)?(?:explique|r[eé]sume|traduis|compare)|"
    r"und\s+(?:dann\s+)?(?:erkl[aä]re|[uü]bersetze))\b",
    re.I | re.UNICODE,
)
_EXTRACTION_DIGITAL_ORDINALS: tuple[tuple[int, re.Pattern[str]], ...] = (
    (0, re.compile(r"(?<!\w)1\s*(?:st|er|re|e|[eè]me|eme|\u1d49)?\s+(?:[eé]l[eé]ment|element|item|eintrag|elemento|unos)(?!\w)", re.I)),
    (1, re.compile(r"(?<!\w)2\s*(?:nd|e|[eè]me|eme|\u1d49)?\s+(?:[eé]l[eé]ment|element|item|eintrag|elemento|unos)(?!\w)", re.I)),
    (2, re.compile(r"(?<!\w)3\s*(?:rd|e|[eè]me|eme|\u1d49)?\s+(?:[eé]l[eé]ment|element|item|eintrag|elemento|unos)(?!\w)", re.I)),
)


def _deterministic_pipe_extraction(value: str) -> DeterministicExpectation | None:
    """Conservatively bind exactly one requested ordinal to one pipe sequence.

    A negative example must not become an instruction; competing targets or
    ordinals are intentionally returned to the normal governed path (None).
    """
    sequences = list(_PIPE_SEQUENCE.finditer(value))
    if not sequences:
        return None
    if _EXTRACTION_COORDINATED.search(value) or _EXTRACTION_MULTITASK.search(value):
        return None

    ordinal_hits: list[tuple[int, int, int]] = []
    for index, pattern in (*_EXTRACTION_ORDINALS, *_EXTRACTION_DIGITAL_ORDINALS):
        ordinal_hits.extend((m.start(), m.end(), index) for m in pattern.finditer(value))
    if not ordinal_hits:
        return None
    ordinal_hits.sort()

    active_indices: set[int] = set()
    forbidden_indices: set[int] = set()
    for start, _, index in ordinal_hits:
        # A directive may live in a separate clause; punctuation prevents an
        # earlier instruction from legitimizing an unrelated mention.
        boundary = max(value.rfind(c, 0, start) for c in ".!?;:\n")
        preceding = value[boundary + 1:start]
        commands = list(_EXTRACTION_COMMAND.finditer(preceding))
        if not commands:
            continue
        command = commands[-1]
        # A bound applies only to a nearby instruction, not to arbitrary prose.
        if len(preceding) - command.end() > 90:
            continue
        if _EXTRACTION_NEGATION.search(preceding):
            forbidden_indices.add(index)
            continue
        # Reject "do not return the first" even when the negation appears
        # before the imperative; accepting the forbidden target is unsafe.
        immediate_prefix = preceding[max(0, command.start() - 12):command.start()]
        if re.search(r"(?:\b(?:ne|do\s+not|don't|nicht|no)\s*)$", immediate_prefix, re.I):
            forbidden_indices.add(index)
            continue
        active_indices.add(index)

    if len(active_indices) != 1 or active_indices & forbidden_indices:
        return None
    index = next(iter(active_indices))

    if len(sequences) == 1:
        source = sequences[0]
    else:
        # With multiple literals, only a unique, *explicitly* introduced
        # source is safe. Do not assume the first/last literal is intended.
        cued = [m for m in sequences if _EXTRACTION_SOURCE_CUE.search(value[max(0, m.start() - 65):m.start()])]
        if len(cued) != 1:
            return None
        source = cued[0]

    items = source.group("seq").split("|")
    if index >= len(items):
        return None
    return DeterministicExpectation("extraction", items[index])


_EXACT_EN = re.compile(
    r"(?:return|reply|respond|answer)\s+exactly\s+(?P<value>.+?)\s+(?:and\s+)?(?:nothing\s+else|only)\b",
    re.I | re.S,
)
_EXACT_FR = re.compile(
    r"(?:r[eé]ponds?|retourne|donne)\s+exactement\s+(?P<value>.+?)\s+(?:et\s+)?(?:rien\s+d['’]autre|uniquement|seulement)\b",
    re.I | re.S,
)

# FIX7: natural single-token exact-output directives such as
# ``Réponds uniquement OK.`` are locally provable too.  Keep this deliberately
# narrow: exactly one non-whitespace token, anchored at the end, so requests
# such as ``Réponds uniquement par le code`` are NOT mistaken for literal echo.
_EXACT_BARE_TOKEN = re.compile(
    r"(?:\b(?:reply|respond|answer|return)\s+(?:only|exactly)|"
    r"\b(?:r[eé]ponds?|r[eé]pondez|retourne|retournez|donne|donnez)\s+(?:uniquement|seulement|exactement)|"
    r"\b(?:antworte|gib)\s+(?:nur|genau)|"
    r"\b(?:odgovori|vrati)\s+(?:samo|to[cč]no)|"
    r"\b(?:rispondi|restituisci)\s+(?:solo|esattamente)|"
    r"\b(?:responde|devuelve)\s+(?:solo|exactamente)|"
    r"\b(?:responde|responda|devolve|devolva)\s+(?:apenas|exatamente)|"
    r"(?:أجب|اجب|اكتب)\s+(?:فقط|حصراً|حصرا))"
    r"\s+(?P<value>[^\s.!?。！？،]{1,96})[.!?。！？،]?\s*$",
    re.I,
)

_ALLOWED_BINOPS: dict[type[ast.operator], Any] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}
_ALLOWED_UNARY: dict[type[ast.unaryop], Any] = {ast.UAdd: operator.pos, ast.USub: operator.neg}


def _safe_number(node: ast.AST, depth: int = 0) -> float | int:
    if depth > 12:
        raise ValueError("expression too deep")
    if isinstance(node, ast.Expression):
        return _safe_number(node.body, depth + 1)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        if not math.isfinite(float(node.value)) or abs(float(node.value)) > 1e9:
            raise ValueError("number out of bounds")
        return node.value
    if isinstance(node, ast.UnaryOp) and type(node.op) in _ALLOWED_UNARY:
        return _ALLOWED_UNARY[type(node.op)](_safe_number(node.operand, depth + 1))
    if isinstance(node, ast.BinOp) and type(node.op) in _ALLOWED_BINOPS:
        left = _safe_number(node.left, depth + 1)
        right = _safe_number(node.right, depth + 1)
        if isinstance(node.op, ast.Pow) and abs(float(right)) > 8:
            raise ValueError("power out of bounds")
        result = _ALLOWED_BINOPS[type(node.op)](left, right)
        if not math.isfinite(float(result)) or abs(float(result)) > 1e12:
            raise ValueError("result out of bounds")
        return result
    raise ValueError("unsupported expression")


def _format_number(value: float | int) -> str:
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def _is_prime(n: int) -> bool:
    if n < 2:
        return False
    if n % 2 == 0:
        return n == 2
    limit = int(math.isqrt(n))
    for d in range(3, limit + 1, 2):
        if n % d == 0:
            return False
    return True


def _classification(match: re.Match[str]) -> DeterministicExpectation:
    n = int(match.group("n"))
    prop = match.group("prop").casefold()
    if prop in {"even", "pair"}:
        truth = n % 2 == 0
    elif prop in {"odd", "impair"}:
        truth = n % 2 != 0
    else:
        truth = _is_prime(n)
    return DeterministicExpectation("classification", match.group("yes") if truth else match.group("no"))



# C18-P5: narrow, fully anchored French two-person age-ratio proof.
# It is not a general language/math parser. Unknown phrasing abstains.
_AGE_RATIO_FR = re.compile(
    r"\A\s*(?P<older>[A-ZÀ-ÖØ-Þ][a-zà-öø-ÿ-]{1,24})\s+a\s+"
    r"(?P<factor>deux|trois|quatre|cinq|[2-5])\s+fois\s+l['’]âge\s+de\s+"
    r"(?P<younger>[A-ZÀ-ÖØ-Þ][a-zà-öø-ÿ-]{1,24})\s*\.\s*"
    r"Ils\s+ont\s+ensemble\s+(?P<total>[1-9][0-9]{0,2})\s+ans\s*\.\s*"
    r"Quel\s+âge\s+a\s+(?P<asked>[A-ZÀ-ÖØ-Þ][a-zà-öø-ÿ-]{1,24})\s*\?\s*"
    r"Explique\s+brièvement\s*\.?\s*\Z",
    re.I | re.UNICODE,
)


def bounded_age_ratio_proof(prompt: str) -> DeterministicExpectation | None:
    """Prove one strictly scoped proportional-age word problem; otherwise abstain.

    No provider, new authority, network, or text generation is involved.
    Integer ages and the complete single-purpose user instruction are required.
    """
    if not isinstance(prompt, str) or len(prompt) > 240 or "\n" in prompt:
        return None
    match = _AGE_RATIO_FR.fullmatch(prompt)
    if match is None:
        return None
    older, younger, asked = (match.group(k) for k in ("older", "younger", "asked"))
    if older.casefold() == younger.casefold() or asked.casefold() not in {older.casefold(), younger.casefold()}:
        return None
    factor_raw = match.group("factor").casefold()
    factor = {"deux": 2, "trois": 3, "quatre": 4, "cinq": 5}.get(factor_raw)
    factor = factor if factor is not None else int(factor_raw)
    total = int(match.group("total"))
    parts = factor + 1
    # C18-P7: an age may be fractional in years.  Rejecting every
    # non-integer answer silently left exact, solvable tasks to the LLM.
    # Fractions preserve exact arithmetic; no floating-point truth claims.
    small = Fraction(total, parts)
    large = factor * small
    if not 1 <= small <= 120 or not 1 <= large <= 120:
        return None

    if small.denominator == 1:
        # Preserve the pre-existing C18-P5 output byte-for-byte for
        # already-certified integer-year problems.
        small_integer, large_integer = int(small), int(large)
        if asked.casefold() == younger.casefold():
            answer = (
                f"{younger} a {small_integer} ans : les âges représentent 1 + {factor} = {parts} parts, "
                f"donc {total} ÷ {parts} = {small_integer}."
            )
        else:
            answer = (
                f"{older} a {large_integer} ans : {younger} a {small_integer} ans "
                f"({total} ÷ {parts} = {small_integer}) et {factor} × {small_integer} = {large_integer}."
            )
        return DeterministicExpectation("age_ratio", answer)

    def exact_age(value: Fraction) -> str:
        exact_months = value * 12
        if exact_months.denominator == 1:
            years, months = divmod(exact_months.numerator, 12)
            if months == 0:
                return f"{years} ans"
            if years == 0:
                return f"{months} mois"
            return f"{years} ans et {months} mois"
        # A fraction of a year can be expressed exactly without assuming
        # that it is an integer number of months or rounding it.
        return f"{value.numerator}/{value.denominator} ans"

    small_display, large_display = exact_age(small), exact_age(large)
    if asked.casefold() == younger.casefold():
        answer = (
            f"{younger} a {small_display} : les âges représentent 1 + {factor} = {parts} parts, "
            f"donc {total} ÷ {parts} = {small_display}."
        )
    else:
        answer = (
            f"{older} a {large_display} : {younger} a {small_display} "
            f"({total} ÷ {parts} = {small_display}) et {factor} × {small_display} = {large_display}."
        )
    return DeterministicExpectation("age_ratio", answer)

def deterministic_expectation(prompt: str) -> DeterministicExpectation | None:
    """Return a locally provable expectation, otherwise ``None``.

    Ordering matters: conditional classification is checked before exact-output
    syntax so ``return exactly OUI if ... otherwise ...`` is not misread as an
    echo request.
    """
    value = str(prompt or "").strip()
    if not value or len(value) > 480:
        return None

    for pattern in (_CONDITIONAL_EN, _CONDITIONAL_FR):
        m = pattern.search(value)
        if m:
            try:
                return _classification(m)
            except (ValueError, OverflowError):
                return None

    age_ratio = bounded_age_ratio_proof(value)
    if age_ratio is not None:
        return age_ratio

    symbolic = prove_symbolic_task(value)
    if symbolic is not None:
        return DeterministicExpectation(symbolic.subtask, symbolic.result)

    siq_math = strict_multilingual_arithmetic(value)
    if siq_math is not None:
        return siq_math

    m = _ARITH.search(value)
    if m:
        expr = m.group("expr").strip().rstrip(". ,;")
        try:
            tree = ast.parse(expr, mode="eval")
            return DeterministicExpectation("arithmetic", _format_number(_safe_number(tree)))
        except (SyntaxError, ValueError, ZeroDivisionError, OverflowError):
            return None

    m = _SORT.search(value)
    if m:
        try:
            nums = [int(x.strip()) for x in re.split(r"[,;]", m.group("nums"))]
        except ValueError:
            return None
        return DeterministicExpectation("sorting", ",".join(str(x) for x in sorted(nums)))

    extraction = _deterministic_pipe_extraction(value)
    if extraction is not None:
        return extraction

    for pattern in (_EXACT_EN, _EXACT_FR, _EXACT_BARE_TOKEN):
        m = pattern.search(value)
        if m:
            expected = m.group("value").strip().strip('"\'` ')
            if (expected and len(expected) <= 96 and "\n" not in expected
                    and (pattern is not _EXACT_BARE_TOKEN or _siq_safe_bare_literal(expected))):
                return DeterministicExpectation("exact_echo", expected.rstrip(". "))
    return None



# LIVE-P0-02: independent, strictly scoped queue-counter proofs. This is NOT a
# general natural-language verifier. Ambiguous questions must abstain, and no
# answer is generated or altered by this verifier.
_QUEUE_COUNT_WORDS = {
    "zero": 0, "zéro": 0, "aucun": 0, "aucune": 0,
    "un": 1, "une": 1, "one": 1,
    "deux": 2, "two": 2, "trois": 3, "three": 3,
    "quatre": 4, "four": 4, "cinq": 5, "five": 5,
    "six": 6, "sept": 7, "huit": 8, "neuf": 9,
    "dix": 10, "eleven": 11, "douze": 12,
}
_QUEUE_NUM = r"(?:\d{1,3}|zéro|zero|aucun|aucune|un|une|one|deux|two|trois|three|quatre|four|cinq|five|six|sept|huit|neuf|dix|douze|eleven)"
_QUEUE_TOKEN = re.compile(r"\b" + _QUEUE_NUM + r"\b", re.I)
_QUEUE_STATE = re.compile(r"\b(?:DONE|FAILED|LEASED|QUEUED)\b", re.I)
_QUEUE_TOTAL = re.compile(r"\b(" + _QUEUE_NUM + r")\s+(?:tâches?|tasks?)\b", re.I)
_QUEUE_MOVE = re.compile(r"\bLEASED\b.{0,65}\b(?:passe|passent|devient|deviennent|moves?|becomes?)\b.{0,35}\bDONE\b", re.I | re.S)
_QUEUE_REFERENCE = re.compile(r"\b[A-Z][A-Z0-9]{2,20}-[0-9]{2,8}\b")


def _queue_number(token: str) -> int | None:
    token = token.casefold()
    if token.isascii() and token.isdigit():
        number = int(token)
        return number if number <= 999 else None
    return _QUEUE_COUNT_WORDS.get(token)


def _queue_initial_state(prompt: str) -> dict[str, int] | None:
    """Read four explicit counts from one bounded unambiguous question."""
    if not isinstance(prompt, str) or not 45 <= len(prompt) <= 950:
        return None
    if not re.search(r"\bQUEUED\b", prompt, re.I):
        return None
    labels = list(_QUEUE_STATE.finditer(prompt))
    # Exactly one of each provided state, plus one requested QUEUED label.
    if [x.group().upper() for x in labels].count("QUEUED") != 1:
        return None
    if any(sum(x.group().upper() == k for x in labels) != 1
           for k in ("DONE", "FAILED", "LEASED")):
        return None
    total_hit = _QUEUE_TOTAL.search(prompt)
    if not total_hit:
        return None
    total = _queue_number(total_hit.group(1))
    if total is None:
        return None
    counts = {}
    prev_end = total_hit.end()
    for match in labels:
        key = match.group().upper()
        if key == "QUEUED":
            continue
        # First support a precise LABEL: number / LABEL=number syntax.
        after = re.match(r"\s*[=:—-]\s*(" + _QUEUE_NUM + r")\b",
                         prompt[match.end():], re.I)
        if after:
            value = _queue_number(after.group(1))
        else:
            # For 'cinq sont terminées (DONE)' use ONLY the closest count
            # within this clause. Never infer a value from a distant sentence.
            start = max(prev_end, match.start()-58)
            terms = list(_QUEUE_TOKEN.finditer(prompt[start:match.start()]))
            if not terms:
                return None
            value = _queue_number(terms[-1].group())
        if value is None:
            return None
        counts[key] = value
        prev_end = match.end()
    if set(counts) != {"DONE", "FAILED", "LEASED"}:
        return None
    remainder = total - sum(counts.values())
    if not 0 <= remainder <= 999:
        return None
    return {**counts, "QUEUED": remainder}


def _queue_expected_state(prompt: str, prior_messages: list[dict] | None) -> tuple[dict[str, int], bool, str | None] | None:
    """Proof requires a complete original user fact set, not prior model text."""
    initial = _queue_initial_state(prompt)
    if initial is not None and re.search(r"\b(?:combien|how many|restent|remaining)\b", prompt, re.I):
        return initial, False, None
    if not prior_messages or not _QUEUE_MOVE.search(str(prompt)):
        return None
    if not re.search(r"\b(?:compteurs|counts|counter|nouveaux|new)\b", prompt, re.I):
        return None
    if not re.search(r"\b(?:rien d.autre ne change|sans autre changement|nothing else changes|nothing else changed)\b", prompt, re.I):
        return None
    before = prompt.split("LEASED", 1)[0]
    moves = list(_QUEUE_TOKEN.finditer(before))
    if len(moves) != 1:
        return None
    n = _queue_number(moves[0].group())
    if n is None or n <= 0:
        return None
    initial_prompts = [str(m.get("content") or "") for m in prior_messages
                       if isinstance(m, dict) and m.get("role") == "user"
                       and _queue_initial_state(str(m.get("content") or "")) is not None]
    if len(initial_prompts) != 1:
        return None
    counts = _queue_initial_state(initial_prompts[0])
    if counts is None or counts["LEASED"] < n:
        return None
    updated = dict(counts)
    updated["LEASED"] -= n
    updated["DONE"] += n
    ref_codes = _QUEUE_REFERENCE.findall(initial_prompts[0])
    needs_reference = bool(re.search(r"\b(?:référence|reference|rappelle|remind|code)\b", prompt, re.I))
    if needs_reference and len(set(ref_codes)) != 1:
        return None
    return updated, True, (ref_codes[0] if needs_reference else None)


def _queue_observed_numbers(output: str, label: str) -> list[int]:
    """Only explicit status/value relations count as observed proof."""
    # Normalise accents for the displayed QUEUED variants, not user facts.
    normalized = unicodedata.normalize("NFKD", output)
    normalized = "".join(ch for ch in normalized if not unicodedata.combining(ch))
    names = r"(?:QUEUED|QUEUES|QUEUE)" if label == "QUEUED" else label
    pairs = []
    # Both "DONE 5 FAILED 3" and "5 DONE 3 FAILED" are valid bare lists.
    # The middle number must not be attributed to two adjacent statuses.
    all_names = r"(?:DONE|FAILED|LEASED|QUEUED|QUEUES|QUEUE)"
    first_status = re.search(r"\b" + all_names + r"\b", normalized, re.I)
    number_first = bool(first_status and re.search(
        r"\b" + _QUEUE_NUM + r"\s*$", normalized[:first_status.start()], re.I
    ))
    for match in re.finditer(r"\b" + names + r"\b\s*[:=—-]?\s*(" + _QUEUE_NUM + r")\b", normalized, re.I):
        # In "5 DONE 3 FAILED", 3 belongs to FAILED, not DONE.
        if number_first and re.match(
            r"\s+" + all_names + r"\b", normalized[match.end():], re.I
        ):
            continue
        value = _queue_number(match.group(1))
        if value is not None: pairs.append(value)
    for match in re.finditer(r"\b(" + _QUEUE_NUM + r")\s+(?:taches?\s+)?" + names + r"\b", normalized, re.I):
        # In "DONE 5 FAILED 3", 5 belongs to DONE, not FAILED.
        if not number_first and re.search(
            r"\b" + all_names + r"\s*[:=—-]?\s*$", normalized[:match.start()], re.I
        ):
            continue
        value = _queue_number(match.group(1))
        if value is not None: pairs.append(value)
    # A task counter can be rendered in plain French rather than English
    # status codes. These unambiguous adjacent phrases are checked by the same
    # arithmetic proof; all unknown formulations remain unrecognized.
    french_aliases = {
        "DONE": r"(?:terminees?|achevees?|finies?)",
        "FAILED": r"(?:echouees?|en\s+echec)",
        "LEASED": r"(?:louees?|en\s+cours)",
    }.get(label)
    if french_aliases:
        for match in re.finditer(
            r"\b(" + _QUEUE_NUM + r")\s+(?:taches?\s+)?" + french_aliases + r"\b",
            normalized, re.I,
        ):
            value = _queue_number(match.group(1))
            if value is not None:
                pairs.append(value)
    if label == "QUEUED":
        for match in re.finditer(r"\b(" + _QUEUE_NUM + r")\s+(?:taches?\s+(?:sont\s+)?)?(?:en\s+(?:file\s+d.attente|attente|queue)|queued\s+tasks?)\b", normalized, re.I):
            value = _queue_number(match.group(1))
            if value is not None: pairs.append(value)
    return pairs


def verify_queue_state_response(prompt: str, output: str, prior_messages: list[dict] | None = None) -> SemanticVerification | None:
    """Verify a narrow multi-turn state-count contract; otherwise abstain.

    This never changes the generated answer and never certifies general truth.
    An incomplete or contradictory numeric answer is rejected only when the
    user's stated original facts and explicit transition uniquely prove counts.
    """
    contract = _queue_expected_state(prompt, prior_messages)
    if contract is None:
        return None
    expected, followup, reference = contract
    keys = ("DONE", "FAILED", "LEASED", "QUEUED")
    observed = {key: _queue_observed_numbers(output, key) for key in keys}
    # The initial question sometimes explicitly asks for all four counters.
    # P002 previously accepted QUEUED alone even in that case. Preserve the
    # QUEUED-only contract for questions asking solely for the remainder.
    asks_four = bool(re.search(
        r"\b(?:quatre|4|four|all\s+four|tous\s+les|all)\s+"
        r"(?:nouveaux?\s+|new\s+)?(?:compteurs?|counters?|counts?)\b",
        prompt, re.I,
    ))
    required = keys if followup or asks_four else ("QUEUED",)
    # A parser cannot always distinguish an omitted counter from an unknown
    # natural-language rendering. Report observable reasons, not model intent.
    conflicting = any(any(n != expected[key] for n in observed[key]) for key in keys)
    incomplete = any(not observed[key] for key in required)
    bad_reference = bool(reference and reference not in output)
    failure_kind = (
        "counter_value_conflict_or_parse_ambiguity" if conflicting else
        "required_counter_missing_or_unrecognized" if incomplete else
        "reference_missing_or_inexact" if bad_reference else None
    )
    correct = failure_kind is None
    result = ", ".join(f"{key}={expected[key]}" for key in required)
    if reference: result += "; reference=" + reference
    return SemanticVerification(
        correct, "queue_state", result, str(output or "").strip(), failure_kind
    )

def grounded_queue_retry_note(verification: SemanticVerification | None) -> str | None:
    """Guide one EXISTING retry only after a verified queue-state contradiction.

    This never changes a candidate, increases retry limits or certifies
    open-ended facts. The evidence was independently derived from the user's
    original counts and explicit state transition by verify_queue_state_response.
    """
    if (verification is None or verification.accepted
            or verification.subtask != "queue_state"):
        return None
    facts = str(verification.expected or "").strip()
    if not facts or len(facts) > 180:
        return None
    return (
        "\n\nVERIFIED QUEUE FACTS FROM THE USER (not from any assistant draft): "
        + facts
        + "\nThe previous answer failed the queue-state proof. "
        "Answer the CURRENT user question in the requested language, directly and concisely. "
        "Use the verified numeric values without altering them. "
        "If four counters are requested, state all four with their labels. "
        "If an exact reference is requested and verified, reproduce it exactly. "
        "Do not repeat the rejected draft or invent missing facts."
    )


def semantic_subtask(prompt: str) -> str | None:
    expected = deterministic_expectation(prompt)
    return expected.subtask if expected else None


def _normalized_answer(value: str) -> str:
    # Semantic verification ignores harmless terminal punctuation/quotes but
    # not lexical content. Format-specific requirements remain the response
    # guard's responsibility.
    return str(value or "").strip().strip('"\'` ').rstrip(".!?。، ").casefold()


def verify_deterministic_response(prompt: str, output: str) -> SemanticVerification | None:
    expectation = deterministic_expectation(prompt)
    if expectation is None:
        return None
    observed = _normalized_answer(output)
    expected = _normalized_answer(expectation.expected)
    return SemanticVerification(
        accepted=observed == expected,
        subtask=expectation.subtask,
        expected=expectation.expected,
        observed=str(output or "").strip(),
    )


def deterministic_truth_projection(verification: SemanticVerification | None) -> str | None:
    """Return only a locally proven replacement for a proven-wrong tiny DIRECT answer.

    This is not an LLM correction and does not infer open-ended truth. It can
    project only the exact expectation already proven by deterministic_expectation().
    Unsupported prompts and already-correct responses return ``None``.
    """
    if verification is None or verification.accepted:
        return None
    value = str(verification.expected or "").strip()
    return value or None


def deterministic_note_ack(prompt: str) -> DeterministicExpectation | None:
    """Pure local receipt of informational note without asserting comprehension.

    No workspace, tool, mutation or model usage is granted here. The caller
    separately enforces the no-workspace/no-explicit-model boundary.
    """
    if not isinstance(prompt, str) or not (480 < len(prompt) <= 32768):
        return None
    tail = prompt[-240:].strip()
    if not re.search(r"\bAucun outil\.\s*$", tail, re.I):
        return None
    if re.search(r"\b(?:ne\s+confirme\s+pas|ne\s+r[eé]ponds\s+pas|"
                 r"r[eé]sume|analyse|traduis|calcule|fournis|JSON|code)\b", tail, re.I):
        return None
    explicit_ack = (
        re.search(r"\bconfirme(?:z)?\s+(?:simplement\s+)?(?:la|sa)\s+lecture\b",tail,re.I)
        or re.search(r"\br[eé]ponds?\s+simplement\s+que\s+tu\s+en\s+as\s+pris\s+connaissance\b",tail,re.I)
    )
    passive_no_action = re.search(
        r"\bnote\s+(?:neutre|documentaire|ind[eé]pendante)\.\s*"
        r"ne\s+modifie\s+pas\s+le\s+sc[eé]nario\.\s*Aucun outil\.\s*$",
        tail, re.I
    )
    if not explicit_ack and not passive_no_action:
        return None
    return DeterministicExpectation("document_ack_noop", "Note reçue.")
