"""MAESTRO local plugin catalogue, read-only V1.

No executable tools, connection establishment, process spawn, network traffic,
installation, credentials, or grants. Registry entries are only declarations.
"""
from __future__ import annotations

import json
import os
import re
import stat
from pathlib import Path
from typing import Any

PROTOCOL = "MAESTRO-PLUGINS-CATALOG-READONLY-V1"
_MAX_BYTES = 262_144
_MAX_PLUGINS = 128
_ID = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._-]{0,95}$")
_ORIGIN = {"private", "local", "community"}
_TRANSPORT = {"stdio", "streamable_http"}


def _required_string(item: dict[str, Any], name: str, limit: int) -> str:
    value = item.get(name)
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ValueError(f"Invalid plugin field: {name}")
    if any(ord(ch) < 32 for ch in value):
        raise ValueError(f"Control character in plugin field: {name}")
    return value.strip()


def _optional_string(item: dict[str, Any], name: str, limit: int) -> str:
    value = item.get(name, "")
    if not isinstance(value, str) or len(value) > limit or any(ord(c) < 32 for c in value):
        raise ValueError(f"Invalid optional plugin field: {name}")
    return value.strip()


def _read_file(path: Path) -> bytes:
    # Reject catalog symlinks, TOCTOU-resilient file open and private ownership.
    flags = os.O_RDONLY | getattr(os, "O_CLOEXEC", 0)
    if not hasattr(os, "O_NOFOLLOW"):
        if path.is_symlink():
            raise PermissionError("Plugin catalogue may not be a symlink")
    else:
        flags |= os.O_NOFOLLOW
    fd = os.open(path, flags)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise PermissionError("Plugin catalogue must be a regular file")
        if info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) & 0o077:
            raise PermissionError("Plugin catalogue must be owner-only (0600)")
        if info.st_size > _MAX_BYTES:
            raise ValueError("Plugin catalogue exceeds size limit")
        data = os.read(fd, _MAX_BYTES + 1)
        if len(data) > _MAX_BYTES:
            raise ValueError("Plugin catalogue exceeds size limit")
        return data
    finally:
        os.close(fd)


def read_plugin_catalog(runtime_dir: Path) -> dict[str, Any]:
    """List declarations only. Does not discover or contact MCP servers."""
    folder = Path(runtime_dir).expanduser() / "plugins"
    path = folder / "catalog.json"
    empty = {"protocol": PROTOCOL, "status": "not_configured", "plugins": []}

    try:
        dinfo = folder.lstat()
    except FileNotFoundError:
        return empty
    if not stat.S_ISDIR(dinfo.st_mode) or dinfo.st_uid != os.getuid() or stat.S_IMODE(dinfo.st_mode) & 0o077:
        raise PermissionError("Plugin directory must be owner-only (0700)")
    try:
        data = _read_file(path)
    except FileNotFoundError:
        return empty
    try:
        payload = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("Invalid plugin catalogue JSON") from exc
    if not isinstance(payload, dict) or payload.get("version") != 1:
        raise ValueError("Unsupported plugin catalogue version")
    records = payload.get("plugins")
    if not isinstance(records, list) or len(records) > _MAX_PLUGINS:
        raise ValueError("Invalid plugin count")
    result: list[dict[str, Any]] = []
    ids: set[str] = set()
    for record in records:
        if not isinstance(record, dict):
            raise ValueError("Plugin must be an object")
        identifier = _required_string(record, "id", 96)
        if not _ID.fullmatch(identifier) or identifier in ids:
            raise ValueError("Invalid or duplicate plugin identifier")
        ids.add(identifier)
        kind = record.get("kind")
        origin = record.get("origin")
        transport = record.get("transport")
        if kind != "mcp" or origin not in _ORIGIN or transport not in _TRANSPORT:
            raise ValueError("Unsupported plugin declaration")
        declared_caps = record.get("capabilities", [])
        if not isinstance(declared_caps, list) or len(declared_caps) > 24:
            raise ValueError("Invalid plugin capabilities")
        caps: list[str] = []
        for cap in declared_caps:
            if not isinstance(cap, str) or not _ID.fullmatch(cap):
                raise ValueError("Invalid plugin capability")
            if cap not in caps:
                caps.append(cap)
        result.append({
            "id": identifier,
            "name": _required_string(record, "name", 100),
            "description": _optional_string(record, "description", 500),
            "kind": "mcp",
            "origin": origin,
            "transport": transport,
            "capabilities": caps,
            # Declared only. Not a verified active connection or trust grant.
            "connection_state": "not_verified",
            "execution_enabled": False,
        })
    order = {"private": 0, "local": 1, "community": 2}
    result.sort(key=lambda r: (order[r["origin"]], r["name"].casefold(), r["id"]))
    return {"protocol": PROTOCOL, "status": "configured", "plugins": result}
