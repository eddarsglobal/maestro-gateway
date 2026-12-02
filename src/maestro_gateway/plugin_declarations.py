"""MAESTRO's private MCP declaration manager; never connects or executes plugins.

File ownership / 0700 directory / 0600 regular manifests, bounded UTF-8 JSON,
fcntl lock for multiple Gateway processes, atomic replacement, no symlinks.
Only declaration metadata. No commands, endpoints, credentials or execution grants.
"""
from __future__ import annotations

import fcntl
import json
import os
import stat
import uuid
from pathlib import Path
from typing import Any

from .plugin_catalog import _required_string, _optional_string, _ID

_MAX_BYTES = 262144
_MAX_ENTRIES = 128
_FIELDS = frozenset({"id", "name", "description", "kind", "origin", "transport", "capabilities"})
_ORIGIN = frozenset({"private", "local", "community"})
_TRANSPORT = frozenset({"stdio", "streamable_http"})
_FLAGS = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0)


def _safe_directory(path: Path) -> None:
    st = path.lstat()
    if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.getuid() or (stat.S_IMODE(st.st_mode) & 0o077):
        raise PermissionError("Plugin directory requires owner and mode 0700")


def _open_root(runtime_dir: Path) -> tuple[int, Path]:
    root = Path(runtime_dir).expanduser()
    if root.is_symlink() or not root.is_dir() or root.stat().st_uid != os.getuid():
        raise PermissionError("Runtime directory must be owned by this user and non-symlink")
    folder = root / "plugins"
    try:
        folder.mkdir(mode=0o700)
    except FileExistsError:
        pass
    _safe_directory(folder)
    fd = os.open(folder, _FLAGS)
    info = os.fstat(fd)
    if info.st_uid != os.getuid() or not stat.S_ISDIR(info.st_mode) or stat.S_IMODE(info.st_mode) & 0o077:
        os.close(fd)
        raise PermissionError("Unsafe plugin folder")
    return fd, folder


def _open_owned_file(dfd: int, name: str, *, create: bool = False) -> int:
    flags = os.O_RDWR if create else os.O_RDONLY
    flags |= getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0)
    if create:
        flags |= os.O_CREAT
    fd = os.open(name, flags, 0o600, dir_fd=dfd)
    st = os.fstat(fd)
    if not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid() or stat.S_IMODE(st.st_mode) & 0o077 or st.st_nlink != 1:
        os.close(fd)
        raise PermissionError("Plugin files must be owner-only regular files")
    return fd


def _read_manifest(dfd: int) -> list[dict[str, Any]]:
    try:
        fd = _open_owned_file(dfd, "catalog.json")
    except FileNotFoundError:
        return []
    try:
        parts = []
        remaining = _MAX_BYTES + 1
        while remaining:
            part = os.read(fd, min(remaining, 65536))
            if not part:
                break
            parts.append(part)
            remaining -= len(part)
        data = b"".join(parts)
        if len(data) > _MAX_BYTES:
            raise ValueError("Plugin catalogue size exceeded")
    finally:
        os.close(fd)
    try:
        payload = json.loads(data.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise ValueError("Invalid private MCP declaration JSON") from exc
    if not isinstance(payload, dict) or set(payload) != {"version", "plugins"} or payload.get("version") != 1:
        raise ValueError("Unsupported declaration manifest")
    records = payload.get("plugins")
    if not isinstance(records, list) or len(records) > _MAX_ENTRIES:
        raise ValueError("Invalid number of declarations")
    ids: set[str] = set()
    for record in records:
        if not isinstance(record, dict) or not set(record).issubset(_FIELDS):
            raise ValueError("Unsupported or sensitive declaration fields")
        validated = _validate(record)
        if validated["id"] in ids:
            raise ValueError("Duplicate declaration ID")
        ids.add(validated["id"])
    return records


def _validate(record: Any) -> dict[str, Any]:
    if not isinstance(record, dict) or not set(record).issubset(_FIELDS):
        raise ValueError("Declaration must contain metadata only")
    identifier = _required_string(record, "id", 96)
    if not _ID.fullmatch(identifier):
        raise ValueError("Invalid declaration ID")
    kind = record.get("kind")
    if kind != "mcp":
        raise ValueError("Only MCP declarations are supported")
    if record.get("origin") not in _ORIGIN or record.get("transport") not in _TRANSPORT:
        raise ValueError("Invalid origin or transport")
    capabilities = record.get("capabilities", [])
    if not isinstance(capabilities, list) or len(capabilities) > 24:
        raise ValueError("Invalid declared capabilities")
    clean: list[str] = []
    for cap in capabilities:
        if not isinstance(cap, str) or not _ID.fullmatch(cap) or cap in clean:
            raise ValueError("Invalid or duplicate capability")
        clean.append(cap)
    return {
        "id": identifier,
        "name": _required_string(record, "name", 100),
        "description": _optional_string(record, "description", 500),
        "kind": "mcp",
        "origin": record["origin"],
        "transport": record["transport"],
        "capabilities": clean,
    }


def _replace_manifest(dfd: int, records: list[dict[str, Any]]) -> None:
    data = (json.dumps({"version": 1, "plugins": records}, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")
    if len(data) > _MAX_BYTES or len(records) > _MAX_ENTRIES:
        raise ValueError("Plugin catalogue bound exceeded")
    name = ".catalog." + uuid.uuid4().hex + ".tmp"
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0)
    fd = os.open(name, flags, 0o600, dir_fd=dfd)
    try:
        written = 0
        while written < len(data):
            count = os.write(fd, data[written:])
            if count <= 0:
                raise OSError("Incomplete manifest write")
            written += count
        os.fsync(fd)
    finally:
        os.close(fd)
    try:
        os.replace(name, "catalog.json", src_dir_fd=dfd, dst_dir_fd=dfd)
    finally:
        try:
            os.unlink(name, dir_fd=dfd)
        except FileNotFoundError:
            pass


def _mutate(runtime_dir: Path, operation: str, data: Any) -> dict[str, Any]:
    if operation == "register":
        item = _validate(data)
    elif operation == "remove":
        if not isinstance(data, str) or not _ID.fullmatch(data):
            raise ValueError("Invalid declaration ID")
    else:
        raise ValueError("Invalid operation")
    dfd, folder = _open_root(runtime_dir)
    try:
        lockfd = _open_owned_file(dfd, ".catalog.lock", create=True)
        try:
            fcntl.flock(lockfd, fcntl.LOCK_EX)
            entries = _read_manifest(dfd)
            if operation == "register":
                if any(x["id"] == item["id"] for x in entries):
                    raise FileExistsError("MCP declaration already exists")
                entries.append(item)
                result = {**item, "connection_state": "not_verified", "execution_enabled": False}
            else:
                matches = [x for x in entries if x["id"] == data]
                if len(matches) != 1:
                    raise KeyError("MCP declaration not found")
                entries = [x for x in entries if x["id"] != data]
                result = {"removed": True, "id": data, "server_stopped": False, "execution_was_enabled": False}
            _replace_manifest(dfd, entries)
            # Verify the exact content via the directory handle rather than a caller-supplied path.
            persisted = _read_manifest(dfd)
            if persisted != entries:
                raise RuntimeError("Plugin manifest readback mismatch")
            return result
        finally:
            fcntl.flock(lockfd, fcntl.LOCK_UN)
            os.close(lockfd)
    finally:
        os.close(dfd)


def register_declaration(runtime_dir: Path, data: Any) -> dict[str, Any]:
    """Add a local-only declaration. Does not connect, start or authorize an MCP."""
    return _mutate(runtime_dir, "register", data)


def remove_declaration(runtime_dir: Path, identifier: str) -> dict[str, Any]:
    """Remove metadata only. Does not stop a running server or revoke OS access."""
    return _mutate(runtime_dir, "remove", identifier)
