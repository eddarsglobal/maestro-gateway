"""Bounded composition of exact rational arithmetic; never execute user code."""
from __future__ import annotations

import ast
from dataclasses import dataclass
from fractions import Fraction
import operator
import re

_PREFIX = re.compile(r"(?:(?P<local>à partir de tes mesures locales, |using your local measurements, ))?(?:calcule successivement|calculate sequentially)\s*:\s*", re.I)
_ASSIGN = re.compile(r"([A-Z][A-Z0-9_]{0,11})\s*=\s*(.{1,80})")
_LITERAL = re.compile(r"(?:[0-9]{1,9}(?:\.[0-9]{1,6})?|\.[0-9]{1,6})")
_INPUTS = ("load_pct", "prefill_pct", "decode_pct", "unattributed_pct")
_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}


@dataclass(frozen=True)
class Plan:
    local: bool
    steps: tuple[tuple[str, str], ...]


def _expression(source, bindings, *, validate=False):
    if not re.fullmatch(r"[A-Za-z0-9_+*/(). -]+", source):
        raise ValueError("characters")
    tree = ast.parse(source, mode="eval")
    def visit(node, depth=0):
        if depth > 8:
            raise ValueError("depth")
        if isinstance(node, ast.Constant):
            raw = ast.get_source_segment(source, node)
            if not raw or not _LITERAL.fullmatch(raw):
                raise ValueError("literal")
            value = Fraction(raw)
        elif isinstance(node, ast.Name) and node.id in bindings:
            value = bindings[node.id]
        elif isinstance(node, ast.UnaryOp) and type(node.op) in (ast.UAdd, ast.USub):
            value = visit(node.operand, depth + 1)
            if isinstance(node.op, ast.USub):
                value = -value
        elif isinstance(node, ast.BinOp) and type(node.op) in _OPS:
            a, b = visit(node.left, depth + 1), visit(node.right, depth + 1)
            value = Fraction(1) if validate else _OPS[type(node.op)](a, b)
        else:
            raise ValueError("operation")
        if abs(value.numerator) > 10**12 or value.denominator > 10**9:
            raise ValueError("bound")
        return value
    return visit(tree.body)


def parse_chain(prompt: str, language: str, *, ordinary_scope: bool, caller_limit: int) -> Plan | None:
    if not ordinary_scope or language not in ("fr", "en") or caller_limit < 512 or len(prompt) > 600:
        return None
    value = " ".join(prompt.strip().split())
    match = _PREFIX.match(value)
    if not match:
        return None
    parts = value[match.end():].split(";")
    if not 2 <= len(parts) <= 8:
        return None
    local = bool(match.group("local"))
    available = {name: Fraction(1) for name in _INPUTS} if local else {}
    steps = []
    try:
        for part in parts:
            m = _ASSIGN.fullmatch(part.strip())
            if not m or m[1] in available:
                return None
            name, expr = m[1], m[2].strip()
            _expression(expr, available, validate=True)
            steps.append((name, expr))
            available[name] = Fraction(1)
    except (SyntaxError, ValueError, ArithmeticError, RecursionError):
        return None
    return Plan(local, tuple(steps))


def _format(value: Fraction) -> str:
    if value.denominator == 1:
        return str(value.numerator)
    for scale in range(1, 7):
        scaled = value * 10**scale
        if scaled.denominator == 1:
            n = abs(scaled.numerator)
            whole, tail = divmod(n, 10**scale)
            return ("-" if scaled < 0 else "") + f"{whole}.{tail:0{scale}d}"
    return f"{value.numerator}/{value.denominator}"


def execute_chain(plan: Plan, language: str, summary: dict) -> tuple[str, str]:
    """Return text and explicit status; missing inputs never become guesses."""
    fr = language == "fr"
    bindings = {}
    lines = []
    if plan.local:
        from .native_phase_report import _checked_phases
        checked = _checked_phases(summary)
        if checked is None:
            return ("Mesures locales compatibles indisponibles : calcul non effectué." if fr else
                    "Compatible local measurements unavailable: calculation not performed."), "missing_inputs"
        n, vals, _ = checked
        bindings = {name: Fraction(str(v)) for name, v in zip(_INPUTS, vals)}
        scope = summary["scope"]
        lines.append((f"Entrées historiques arrondies ({n} observations, " +
                      ("même route et langue" if scope == "same_route_language" else "routes mixtes") + ") :") if fr else
                     (f"Rounded historical inputs ({n} observations, " +
                      ("same route and language" if scope == "same_route_language" else "mixed routes") + "):"))
        lines.extend(f"{name} = {_format(v)} %" for name, v in bindings.items())
    lines.append("Calculs successifs :" if fr else "Sequential calculations:")
    try:
        for name, expr in plan.steps:
            value = _expression(expr, bindings)
            bindings[name] = value
            lines.append(f"{name} = {_format(value)}")
    except (SyntaxError, ValueError, ArithmeticError, RecursionError):
        return ("Calcul non effectué : opération indéfinie ou limite numérique dépassée." if fr else
                "Calculation not performed: undefined operation or numeric bound exceeded."), "undefined"
    return "\n".join(lines), "computed"
