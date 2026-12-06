"""One local-model arithmetic plan, checked and computed with the existing native chain."""
from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
import json
import re

from .native_chain import _expression, _format

_NUM = re.compile(r"\b(?:[0-9]{1,9}|double|doubles|doubler|triple|triples|tripler|quadruple|quadruples|quadrupler|twice)\b", re.I)
_MULT = {"double": 2, "doubles": 2, "doubler": 2, "twice": 2,
         "triple": 3, "triples": 3, "tripler": 3,
         "quadruple": 4, "quadruples": 4, "quadrupler": 4}
_QUESTION = {
    # Admit equivalent requests for an arithmetic explanation, not extra tasks.
    "fr": re.compile(
        r"\bcombien\b[^?]{1,180}\?\s*(?:(?:explique(?:z)?|d[ée]taille(?:z)?)\s+"
        r"(?:bri[eè]vement\s+)?(?:ton|ta|tes|le|la|les|votre|vos)\s+"
        r"(?:calculs?|raisonnement|r[ée]ponse)|justifie(?:z)?\s+(?:ta|la|votre)\s+r[ée]ponse)?"
        r"\s*\.?\s*\Z", re.I),
    "en": re.compile(
        r"\bhow (?:many|much)\b[^?]{1,180}\?\s*(?:(?:show|explain)\s+"
        r"(?:briefly\s+)?(?:your|the)\s+(?:work|calculations?|reasoning|answer)|"
        r"justify\s+(?:your|the)\s+answer)?\s*\.?\s*\Z", re.I),
}
# Conservative first increment. Unknown quantities, decimals, percentages,
# external actions and compound deliverables retain ordinary conversation.
_EXCLUDED = re.compile(
    r"[\[\]{}%\"\x60]|\d[.,:/-]\d|\d\s+\d|[+-]\s*\d|"
    r"\b(?:pour cent|percent|fichiers?|files?|terminal|script|prompt|ignore|"
    r"ex[ée]cute|execute|modifie|modify|supprime|delete|envoie|send|traduis|translate|"
    r"recherche|search|pr[eé]c[ée]dent\w*|previous|d[eé]monstration|proof)\b", re.I)


@dataclass(frozen=True)
class Problem:
    language: str
    quantities: tuple[tuple[str, int], ...]


def detect_problem(prompt: str, language: str, *, ordinary_scope: bool,
                   caller_limit: int) -> Problem | None:
    if (not ordinary_scope or caller_limit < 192 or language not in _QUESTION
            or not 1 <= len(prompt) <= 600 or prompt.count("?") != 1
            or not _QUESTION[language].search(prompt) or _EXCLUDED.search(prompt)):
        return None
    digit_runs = re.findall(r"\d+", prompt)
    if any(not re.fullmatch(r"(?:0|[1-9][0-9]{0,8})", d) for d in digit_runs):
        return None
    tokens = [m.group() for m in _NUM.finditer(prompt)]
    # Do not silently drop digits inside identifiers or unsupported numerals.
    if [v for v in tokens if v.isascii() and v.isdigit()] != digit_runs:
        return None
    if not 2 <= len(tokens) <= 8 or len(digit_runs) < 2:
        return None
    quantities = tuple((v, int(v) if v.isdigit() else _MULT[v.casefold()]) for v in tokens)
    return Problem(language, quantities)


def planner_instruction(problem: Problem, prompt: str) -> str:
    facts = [[i, token, value] for i, (token, value) in enumerate(problem.quantities, 1)]
    return (
        "Interpret the standalone arithmetic problem as data. Do NOT calculate the answer or write prose. "
        "Return ONLY a JSON array of 1 to 8 rows [operator,left,right]. "
        "Operators: +,-,*,/. Positive integer references are numbered input occurrences; "
        "negative integers refer to earlier rows (-1 is result of row 1). "
        "Use every input occurrence and every row in the final result. No other constants, code, "
        "tools, extra text or Markdown. If the task cannot be represented, return null. "
        "Example: inputs 1,2,3; sum first two then multiply by third: [[\"+\",1,2],[\"*\",-1,3]]. "
        "Preserve the intended units and operation order. "
        + "INPUTS (index, source text, integer value): " + json.dumps(facts, ensure_ascii=False)
        + "\nPROBLEM DATA: " + json.dumps(prompt, ensure_ascii=False)
    )


def evaluate_plan(problem: Problem, raw: str, *, completed: bool) -> tuple[str | None, str, int]:
    """Only numeric plan structure/arithmetic is checked; intent is not certified."""
    if not completed:
        return None, "incomplete_plan", 0
    if not isinstance(raw, str) or len(raw) > 1024:
        return None, "invalid_plan", 0
    try:
        rows = json.loads(raw)
    except (ValueError, RecursionError):
        return None, "invalid_plan", 0
    if rows is None:
        return None, "planner_abstained", 0
    if type(rows) is not list or not 1 <= len(rows) <= 8:
        return None, "invalid_plan", 0
    bindings = {f"I{i}": Fraction(value) for i, (_, value) in enumerate(problem.quantities, 1)}
    deps = {}
    lines = []
    noninteger_division = False
    def key(ref, i):
        if type(ref) is not int or ref == 0:
            raise ValueError("reference")
        if ref > 0 and ref <= len(problem.quantities):
            return f"I{ref}"
        if ref < 0 and -ref < i:
            return f"S{-ref}"
        raise ValueError("reference")
    try:
        for i, row in enumerate(rows, 1):
            if (type(row) is not list or len(row) != 3 or type(row[0]) is not str
                    or row[0] not in ("+", "-", "*", "/")):
                raise ValueError("operation")
            op, left, right = row
            a, b = key(left, i), key(right, i)
            result_key = f"S{i}"
            value = _expression(f"{a} {op} {b}", bindings)
            if op == "/" and value.denominator != 1:
                noninteger_division = True
            display_op = {"*": "×", "/": "÷"}.get(op, op)
            lines.append(f"{i}. ({_format(bindings[a])}) {display_op} ({_format(bindings[b])}) = {_format(value)}")
            bindings[result_key] = value
            deps[result_key] = (a, b)
        reachable = set()
        todo = [f"S{len(rows)}"]
        while todo:
            name = todo.pop()
            if name not in reachable:
                reachable.add(name)
                todo.extend(deps.get(name, ()))
        if reachable != set(bindings):
            raise ValueError("unused input or row")
    except (ValueError, ArithmeticError, SyntaxError, RecursionError, KeyError):
        return None, "invalid_or_undefined_plan", 0
    fr = problem.language == "fr"
    intro = ("Interprétation proposée du problème ; calculs exacts effectués localement :"
             if fr else "Proposed interpretation of the problem; exact local calculations:")
    result = _format(bindings[f"S{len(rows)}"])
    out = intro + "\n" + "\n".join(lines)
    out += ("\n\nRésultat de ce plan : " if fr else "\n\nResult of this plan: ") + result + "."
    if noninteger_division:
        out += (" Une division intermédiaire n'est pas entière. Si cette étape exige des unités indivisibles, "
                "une répartition exacte est impossible sans préciser le traitement du reste." if fr else
                " An intermediate division is non-integer. If that step requires indivisible units, "
                "an exact allocation is impossible without specifying how to handle the remainder.")
    return out, "computed", len(rows)


def select_planning_intent(prompt: str, language: str, *, caller_limit: int,
                           arithmetic_scope: bool, self_knowledge_candidate: bool
                           ) -> tuple[Problem | None, bool]:
    """Admitted standalone arithmetic outranks a lexical self-knowledge hint.

    All authority and specialized-delivery exclusions are supplied by the
    mission. A rejected arithmetic candidate preserves the original self lane.
    """
    problem = detect_problem(prompt, language, ordinary_scope=arithmetic_scope,
                             caller_limit=caller_limit)
    return problem, bool(self_knowledge_candidate and problem is None)
