"""R12 candidate: tiny deterministic native read-only goal runner for MAESTRO.

This candidate deliberately does NOT claim LLM planning, generalized replanning,
or model autonomy. It reuses existing MAESTRO DagEngine and WorkspaceRegistry.
Never execute shell, spawn MCP, change files, or approve changes here.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import PurePosixPath
import re

from maestro.enums import CouncilId
from maestro.orchestration.dag import DagEngine, DagNode


PROTOCOL = "R12_NATIVE_READONLY_CANDIDATE"
_MAX_GOAL = 512
R16_COMPOUND_PROTOCOL = "R16_NATIVE_COMPOUND_READONLY_SHADOW"
R16_MAX_MATCHES = 3
R16_MAX_CONTENT_BYTES = 8192


def parse_goal(prompt: object) -> tuple[str, str]:
    if not isinstance(prompt, str) or not (0 < len(prompt) <= _MAX_GOAL):
        raise ValueError("native goal must be nonempty text of at most 512 characters")
    value = prompt.strip()
    if re.fullmatch(r"(?:list files|liste les fichiers)", value, re.IGNORECASE):
        return "tree", ""
    m = re.fullmatch(r"(?:read file|lis le fichier)\s*:\s*(.+)", value, re.IGNORECASE)
    if m:
        target = m.group(1).strip()
        p = PurePosixPath(target)
        if (not target or target in {".", "/"} or "\\" in target
                or p.is_absolute() or ".." in p.parts or any(s in {"", "."} for s in target.split("/"))):
            raise ValueError("native goal path is not a safe explicit relative file path")
        return "read", target
    m = re.fullmatch(r"(?:search|recherche)\s*:\s*(.+)", value, re.IGNORECASE)
    if m:
        query = m.group(1).strip()
        if not query or len(query) > 128 or any(c in query for c in "\x00\r\n"):
            raise ValueError("native search query is invalid or too long")
        return "search", query
    m = re.fullmatch(r"(?:find and read|trouve et lis)\s*:\s*(.+)", value, re.IGNORECASE)
    if m:
        query = m.group(1).strip()
        if not query or len(query) > 128 or any(c in query for c in "\x00\r\n"):
            raise ValueError("native compound query invalid or too long")
        return "find_read", query
    raise ValueError("NATIVE_GOAL_UNSUPPORTED_INTENT")


def run_native_goal(*, prompt: object, workspace_id: object, workspaces: object) -> dict:
    operation, value = parse_goal(prompt)
    if not isinstance(workspace_id, str) or re.fullmatch(r"WS-[A-F0-9]{12}", workspace_id) is None:
        raise ValueError("native goal requires an existing authorized workspace ID")

    if operation == "find_read":
        return _run_compound_find_read(prompt=str(prompt), workspace_id=workspace_id,
                                       workspaces=workspaces, query=value)
    dag = DagEngine()
    for name in ("resolve", "execute", "verify"):
        dag.add_node(DagNode(node_id=name, council=CouncilId.EX, action=f"native-readonly-{name}"))
    dag.add_dependency("execute", "resolve")
    dag.add_dependency("verify", "execute")
    dag.start("resolve", CouncilId.EX)
    row = workspaces.get(workspace_id)
    if not row.get("exists"):
        raise ValueError("authorized workspace does not exist")
    dag.succeed("resolve", {"workspace_id":workspace_id})

    def invoke() -> dict:
        if operation == "tree":
            return workspaces.tree(workspace_id, relative="", max_depth=2)
        if operation == "read":
            return workspaces.read(workspace_id, relative=value)
        return workspaces.search(workspace_id, query=value)

    dag.start("execute", CouncilId.EX)
    first = invoke()
    if not isinstance(first, dict):
        raise ValueError("native goal result is not an object")
    dag.succeed("execute", {"operation":operation})

    dag.start("verify", CouncilId.EX)
    second = invoke()
    if first != second:
        raise ValueError("native goal verification differed from execution")
    if operation == "read":
        if first.get("truncated"):
            raise ValueError("read was truncated; full verification unavailable")
        if not isinstance(first.get("content"),str):
            raise ValueError("native read content missing")
    elif operation == "tree":
        if not isinstance(first.get("entries"),list) or first.get("truncated"):
            raise ValueError("native tree could not be fully verified")
    elif operation == "search":
        if not isinstance(first.get("results"),list) or first.get("truncated"):
            raise ValueError("native search could not be fully verified")
    canonical = json.dumps(first, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    sha = hashlib.sha256(canonical).hexdigest()
    dag.succeed("verify", {"sha256":sha, "double_observation":True})
    if not dag.complete():
        raise RuntimeError("native goal DAG incomplete")
    return {
        "ok": True,
        "mode": "M1_NATIVE_READONLY",
        "protocol": PROTOCOL,
        "objective": str(prompt),
        "plan": [{"step":"resolve", "kind":"authorization"},
                 {"step":"execute", "kind":operation},
                 {"step":"verify", "kind":"double_observation"}],
        "result": first,
        "evidence": {"result_sha256":sha,"verification":"two_equal_native_observations",
                     "model_calls":0,"mcp_calls":0,"workspace_effects":0},
        "dag_complete":True,
        "dag":dag.snapshot(),
        "tx_committed":False,
    }


def _r16_canonical_sha(value: dict) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                    separators=(",", ":")).encode("utf-8")).hexdigest()


def _r16_safe_path(relative: object) -> str:
    if not isinstance(relative, str) or not relative or len(relative) > 1024:
        raise ValueError("R16_UNSAFE_RESULT_PATH")
    p = PurePosixPath(relative)
    if (p.is_absolute() or "\\" in relative or "\x00" in relative or
            any(part in ("", ".", "..") for part in relative.split("/"))):
        raise ValueError("R16_UNSAFE_RESULT_PATH")
    return relative


def _run_compound_find_read(*, prompt: str, workspace_id: str,
                            workspaces: object, query: str) -> dict:
    """Bounded deterministic search -> observed-result-driven DAG reads -> verification.

    Fail closed on partial searches, oversized output and observation changes.
    This is NOT a free-form planner, not MCP and not a source mutation path.
    """
    dag = DagEngine()
    for step in ("resolve", "search", "verify"):
        dag.add_node(DagNode(node_id=step, council=CouncilId.EX,
                             action="r16-native-compound-" + step))
    dag.add_dependency("search", "resolve")
    dag.add_dependency("verify", "search")
    dag.start("resolve", CouncilId.EX)
    row = workspaces.get(workspace_id)
    if not isinstance(row, dict) or row.get("exists") is not True:
        raise ValueError("R16_WORKSPACE_NOT_AVAILABLE")
    dag.succeed("resolve", {"workspace_id": workspace_id})

    dag.start("search", CouncilId.EX)
    search_first = workspaces.search(workspace_id, query=query)
    if (not isinstance(search_first, dict) or search_first.get("truncated") is not False
            or not isinstance(search_first.get("results"), list)):
        raise ValueError("R16_SEARCH_INCOMPLETE")
    matches = []
    seen = set()
    for row in search_first["results"]:
        if not isinstance(row, dict) or not isinstance(row.get("matches"), list):
            raise ValueError("R16_MALFORMED_SEARCH_RESULT")
        if not row["matches"]:
            continue  # Filename-only results do not establish matching content.
        path = _r16_safe_path(row.get("path"))
        if path in seen:
            raise ValueError("R16_DUPLICATE_SEARCH_PATH")
        seen.add(path)
        matches.append(path)
        if len(matches) > R16_MAX_MATCHES:
            raise ValueError("R16_MATCH_LIMIT_EXCEEDED_NO_PARTIAL_SUCCESS")
    matches.sort()  # Stable DAG identity independent of filesystem enumeration order.
    dag.succeed("search", {"match_count": len(matches)})

    # The number of executable nodes is decided by real, bounded search evidence.
    for index, path in enumerate(matches):
        node_id = f"read_{index}"
        dag.add_node(DagNode(node_id=node_id, council=CouncilId.EX,
                             action="r16-native-read"))
        dag.add_dependency(node_id, "search")
        dag.add_dependency("verify", node_id)

    files = []
    for index, path in enumerate(matches):
        dag.start(f"read_{index}", CouncilId.EX)
        observation = workspaces.read(workspace_id, relative=path)
        if not isinstance(observation, dict) or observation.get("truncated") is not False:
            raise ValueError("R16_READ_INCOMPLETE")
        content = observation.get("content")
        if not isinstance(content, str) or query.casefold() not in content.casefold():
            raise ValueError("R16_SEARCH_READ_CONTRADICTION")
        if len(content.encode("utf-8")) > R16_MAX_CONTENT_BYTES:
            raise ValueError("R16_READ_TOO_LARGE")
        if observation.get("path") != path:
            raise ValueError("R16_READ_PATH_CONTRADICTION")
        files.append({"path": path, "content": content,
                      "observed_content_sha256": hashlib.sha256(content.encode("utf-8")).hexdigest()})
        dag.succeed(f"read_{index}", {"path": path,
                    "observed_content_sha256": files[-1]["observed_content_sha256"]})

    dag.start("verify", CouncilId.EX)
    search_second = workspaces.search(workspace_id, query=query)
    if search_second != search_first:
        raise ValueError("R16_SEARCH_CHANGED_DURING_VERIFY")
    for record in files:
        second = workspaces.read(workspace_id, relative=record["path"])
        if (not isinstance(second, dict) or second.get("truncated") is not False or
                second.get("path") != record["path"] or second.get("content") != record["content"]):
            raise ValueError("R16_READ_CHANGED_DURING_VERIFY")
    result = {"query": query, "matched_file_count": len(files), "files": files}
    result_sha = _r16_canonical_sha(result)
    dag.succeed("verify", {"result_sha256": result_sha,
                           "double_observation": True})
    if not dag.complete():
        raise RuntimeError("R16_DAG_INCOMPLETE")
    plan = ([{"step": "resolve", "kind": "workspace_authorization"},
             {"step": "search", "kind": "workspace_search"}] +
            [{"step": f"read_{i}", "kind": "workspace_read", "path": p}
             for i, p in enumerate(matches)] +
            [{"step": "verify", "kind": "double_observation"}])
    return {
        "ok": True, "mode": "M1_NATIVE_READONLY", "protocol": R16_COMPOUND_PROTOCOL,
        "objective": prompt, "plan": plan, "result": result,
        "evidence": {"result_sha256": result_sha,
                     "verification": "repeat_search_and_each_read",
                     "planner": "bounded_result_dependent",
                     "model_calls": 0, "mcp_calls": 0, "workspace_effects": 0},
        "dag_complete": True, "dag": dag.snapshot(), "tx_committed": False,
    }
