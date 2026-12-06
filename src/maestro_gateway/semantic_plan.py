"""Compile a bounded model-proposed expression into the existing checked arithmetic plan."""
from __future__ import annotations

import ast
import json
import re
from typing import Any

from .hybrid_calculation import Problem, evaluate_plan

_OPS = {ast.Add: "+", ast.Sub: "-", ast.Mult: "*", ast.Div: "/"}
_LABELS = "ABCDEFGH"
COMPILER_VERSION = "source-expression-v1"


def semantic_instruction(problem: Problem, prompt: str) -> str:
    """The model interprets the problem, not arithmetic or final prose."""
    facts = ", ".join(f"{_LABELS[i]}={value} ({token})" for i, (token, value) in enumerate(problem.quantities))
    if problem.language == "fr":
        rule = ("Traduis le problème en UNE expression arithmétique, sans la calculer. "
                "Utilise chaque quantité source exactement une fois, par sa lettre ou sa valeur. "
                "Opérations + - * / et parenthèses. Aucun résultat, aucune prose. "
                "Si impossible, réponds NULL. Exemple: (A+B)*C.")
    else:
        rule = ("Translate the problem into ONE arithmetic expression, without evaluating it. "
                "Use each source quantity exactly once, by its letter or value. "
                "Operations + - * / and parentheses. No result or prose. "
                "If impossible, output NULL. Example: (A+B)*C.")
    return rule + "\nINPUTS: " + facts + "\nPROBLEM DATA: " + json.dumps(prompt, ensure_ascii=False)


def completion_status(*, done: Any, reason: Any, early: Any) -> str:
    if early is True:
        return "early_completion"
    if reason in ("length", "max_tokens", "max_output_tokens", "token_limit"):
        return "token_limit"
    if done is not True or early is not False or reason != "stop":
        return "completion_unconfirmed"
    return "complete"


class PlanRejected(ValueError):
    pass


def compile_expression(problem: Problem, raw: str) -> tuple[list[list], str]:
    """Only a complete expression with source-bound leaves; no code execution."""
    if not isinstance(raw, str) or not 1 <= len(raw) <= 512:
        raise PlanRejected("expression_size")
    text = raw.strip()
    if text.casefold() == "null":
        raise PlanRejected("planner_abstained")
    # Only complete, narrowly defined wrappers; never extract a substring from prose.
    wrapped = re.fullmatch(r"```(?:text|math)?[ \t]*\n([^\n]+)\n```", text, re.I)
    if wrapped:
        text = wrapped.group(1).strip()
    text = re.sub(r"^(?:expression|formule)\s*:\s*", "", text, count=1, flags=re.I)
    text = text.replace("×", "*").replace("÷", "/").replace("−", "-")
    if not 1 <= len(text) <= 192 or not re.fullmatch(r"[A-Ha-h0-9+*/(). \t-]+", text):
        raise PlanRejected("expression_syntax")
    try:
        root = ast.parse(text, mode="eval").body
    except (SyntaxError, ValueError, RecursionError):
        raise PlanRejected("expression_syntax") from None
    if not 2 <= len(problem.quantities) <= 8:
        raise PlanRejected("input_count")
    leaves = []
    def inspect(node, depth=0):
        if depth > 8:
            raise PlanRejected("expression_depth")
        if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
            inspect(node.left, depth + 1)
            inspect(node.right, depth + 1)
        elif isinstance(node, ast.Name) and len(node.id) == 1 and node.id.upper() in _LABELS:
            leaves.append((node, "label", _LABELS.index(node.id.upper()) + 1))
        elif isinstance(node, ast.Constant) and type(node.value) is int:
            source = ast.get_source_segment(text, node)
            if not source or not re.fullmatch(r"(?:0|[1-9][0-9]{0,8})", source):
                raise PlanRejected("expression_literal")
            leaves.append((node, "value", node.value))
        else:
            raise PlanRejected("expression_operation")
        if len(leaves) > len(problem.quantities):
            raise PlanRejected("source_coverage")
    inspect(root)
    if len(leaves) != len(problem.quantities) or not isinstance(root, ast.BinOp):
        raise PlanRejected("source_coverage")
    used = set()
    refs = {}
    for node, kind, value in leaves:
        if kind == "label":
            if value > len(problem.quantities):
                raise PlanRejected("unknown_source")
            if value in used:
                raise PlanRejected("source_coverage")
            refs[id(node)] = value
            used.add(value)
    # Repeated equal values are intentionally unambiguous only by label.
    # Named occurrences are reserved before binding literal operands.
    for node, kind, value in leaves:
        if kind == "value":
            matches = [i for i, (_, v) in enumerate(problem.quantities, 1) if v == value and i not in used]
            if not matches:
                raise PlanRejected("unknown_or_repeated_value")
            if len(matches) != 1:
                raise PlanRejected("ambiguous_value")
            refs[id(node)] = matches[0]
            used.add(matches[0])
    if used != set(range(1, len(problem.quantities) + 1)):
        raise PlanRejected("source_coverage")
    rows = []
    def lower(node):
        if id(node) in refs:
            return refs[id(node)]
        left, right = lower(node.left), lower(node.right)
        rows.append([_OPS[type(node.op)], left, right])
        return -len(rows)
    lower(root)
    return rows, "compiled"


def evaluate_semantic_plan(problem: Problem, raw: str, *, done: Any,
                           reason: Any, early: Any) -> tuple[str | None, str, int]:
    state = completion_status(done=done, reason=reason, early=early)
    if state != "complete":
        return None, state, 0
    try:
        rows, _ = compile_expression(problem, raw)
    except PlanRejected as exc:
        return None, str(exc), 0
    out, status, count = evaluate_plan(problem, json.dumps(rows, separators=(",", ":")), completed=True)
    if status != "computed":
        return None, "arithmetic_undefined_or_bound", 0
    return out, status, count
