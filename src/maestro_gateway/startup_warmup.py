"""Owner-authorized startup preparation, not background inference.

Run once from Gateway main after owner lease and before request serving.
No prompt, generated answer, mission, download, model replacement or daemon.
Keep the cold startup separate from a real user's inference receipt.
"""
from __future__ import annotations

import http.client
import json
import os
import re
import subprocess
import sys
import time

HOST = '127.0.0.1'
PORT = 11434
CONTEXT = 2048  # matches qualified ordinary conversational baseline
KEEP_ALIVE = '60m'  # existing foreground standard; no indefinite reservation
MAX_BYTES = 2 * 1024 * 1024


def _request(path, payload=None):
    if path not in ('/api/tags', '/api/ps', '/api/generate'):
        raise ValueError('unsupported local endpoint')
    conn = http.client.HTTPConnection(HOST, PORT, timeout=60 if payload is not None else 5)
    try:
        body = json.dumps(payload).encode('utf-8') if payload is not None else None
        conn.request('POST' if body is not None else 'GET', path, body=body,
                     headers={'Content-Type': 'application/json'} if body is not None else {})
        response = conn.getresponse()
        if response.status != 200:
            raise RuntimeError('provider response not accepted')
        raw = response.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise ValueError('provider response too large')
        data = json.loads(raw)
        if not isinstance(data, dict) or data.get('error'):
            raise ValueError('invalid provider response')
        return data
    finally:
        conn.close()


def _models(data):
    rows = data.get('models')
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise ValueError('invalid model inventory')
    return rows


def _is_model(row, name):
    return row.get('name') == name or row.get('model') == name


def _installed_local(row):
    # Refuse remote aliases and placeholder entries; never pull missing models.
    return (not row.get('remote_model') and not row.get('remote_host')
            and not row.get('cloud') and not row.get('remote')
            and isinstance(row.get('size'), int) and not isinstance(row['size'], bool)
            and row['size'] > 0
            and isinstance(row.get('digest'), str)
            and re.fullmatch(r'(?:sha256:)?[0-9a-f]{64}', row['digest']) is not None)


def _memory_ok():
    # Existing owner machine is macOS. Other OS: no unqualified cold preload.
    if sys.platform != 'darwin':
        return False
    try:
        check = subprocess.run(['/usr/bin/memory_pressure', '-Q'],
                               capture_output=True, text=True, timeout=5, check=True)
        match = re.search(r'System-wide memory free percentage:\s*(\d+)%', check.stdout)
        return match is not None and int(match.group(1)) >= 15
    except (OSError, subprocess.SubprocessError):
        return False


def _configured_name(resource):
    if not isinstance(resource, str) or not resource.startswith('ollama::'):
        return None
    name = resource.split('::', 1)[1]
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._/-]{0,99}(?::[A-Za-z0-9][A-Za-z0-9._-]{0,69})?', name, flags=re.ASCII):
        return None
    if any(part in ('', '.', '..') for part in name.split(':', 1)[0].split('/')):
        return None
    if name.lower().endswith((':cloud', '-cloud')):
        return None
    return name


def preload(resource, request=_request, memory_ok=_memory_ok):
    name = _configured_name(resource)
    if name is None:
        return 'SKIP_INVALID_CONFIGURATION'
    local = [r for r in _models(request('/api/tags')) if _is_model(r, name)]
    if len(local) != 1 or not _installed_local(local[0]):
        return 'SKIP_NOT_VERIFIED_LOCAL'
    resident = _models(request('/api/ps'))
    if any(not _is_model(r, name) for r in resident):
        return 'SKIP_OTHER_MODEL_RESIDENT'
    if resident:
        return 'ALREADY_RESIDENT'
    if not memory_ok():
        return 'SKIP_MEMORY_PRESSURE_OR_UNQUALIFIED_OS'
    # Recheck just before the load, no force-unload, no global Ollama settings.
    resident = _models(request('/api/ps'))
    if any(not _is_model(r, name) for r in resident):
        return 'SKIP_OTHER_MODEL_RESIDENT'
    if resident:
        return 'ALREADY_RESIDENT'
    result = request('/api/generate', {'model': name, 'prompt': '', 'stream': False,
                                     'keep_alive': KEEP_ALIVE, 'options': {'num_ctx': CONTEXT}})
    if (result.get('done') is not True or result.get('response', '') != ''
            or result.get('thinking', '') != '' or result.get('eval_count', 0) != 0
            or result.get('done_reason') not in ('load', None)):
        return 'UNEXPECTED_LOAD_RESPONSE'
    after = _models(request('/api/ps'))
    if any(_is_model(row, name) for row in after):
        return 'LOADED_VERIFIED'
    return 'LOAD_NOT_RESIDENT'


def prepare_startup(core):
    """Existing Core/discovery path plus only the authorized empty model load."""
    started = time.monotonic()
    status = 'SKIP_CORE_OR_PROVIDER_UNAVAILABLE'
    try:
        # Reuse the normal verified registry and selector. No fabricated resource.
        core.ensure_runtime_resources()
        from .mission import choose_direct_resource
        resource = choose_direct_resource(core.system.sovereign_intelligence.registry)
        if resource != os.environ.get('MAESTRO_SINGLE_MODEL_RESOURCE_ID', '').strip():
            status = 'SKIP_CONFIGURATION_MISMATCH'
        else:
            status = preload(resource)
    except Exception:
        # Existing zero-model boot contract remains available. No raw exception
        # or model name printed; the normal mission path still refuses absence.
        pass
    print('STARTUP_WARMUP=' + status, flush=True)
    print('STARTUP_PREPARATION_MS=' + str(round((time.monotonic()-started)*1000, 3)), flush=True)
    return status
