"""MAE-002 R4: bounded same-model native CPU calibration, not a product profile.

Explicit owner invocation only. No global setting, model pull, process stop,
new workspace, or persistent profile. A shared Ollama server cannot be locked
against other clients by this tool. Runner options can reload the same model.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import http.client
import json
import math
import os
from pathlib import Path
import re
import statistics
import subprocess
import sys
import time

HOST, PORT = "127.0.0.1", 11434
CTX, COUNT = 2048, 64
MIN_GAIN = 1.15
PROMPT = (
    "Continue this sequence as plain text, increasing by one, "
    "with one number followed by a comma and space each time. "
    "Continue until the generation budget ends; no explanation. "
    "1, 2, 3, 4, 5, 6, 7, 8, 9, 10,"
)
ROOT = Path.home() / "Documents/App_py/MAESTRO_AGENT"


class Block(Exception):
    pass


def require(condition, reason):
    if not condition:
        raise Block(reason)


def request(path, payload=None):
    require(path in ("/api/version", "/api/tags", "/api/ps", "/api/generate"),
            "ENDPOINT")
    conn = http.client.HTTPConnection(HOST, PORT, timeout=120 if payload else 5)
    try:
        body = json.dumps(payload).encode() if payload is not None else None
        conn.request("POST" if body is not None else "GET", path, body=body,
                     headers={"Content-Type": "application/json"} if body else {})
        resp = conn.getresponse()
        require(resp.status == 200, "PROVIDER_HTTP_" + str(resp.status))
        raw = resp.read(2_097_153)
        require(len(raw) <= 2_097_152, "PROVIDER_SIZE")
        data = json.loads(raw)
        require(isinstance(data, dict) and not data.get("error"), "PROVIDER_RESPONSE")
        return data
    finally:
        conn.close()


def rows(data):
    value = data.get("models")
    require(isinstance(value, list) and all(isinstance(r, dict) for r in value),
            "INVENTORY")
    return value


def local_name(row, name):
    return row.get("name") == name or row.get("model") == name


def identity(name):
    matches = [r for r in rows(request("/api/tags")) if local_name(r, name)]
    require(len(matches) == 1, "LOCAL_MODEL_MISSING")
    row = matches[0]
    require(not any(row.get(k) for k in ("remote_model", "remote_host", "remote", "cloud"))
            and type(row.get("size")) is int and row["size"] > 0
            and isinstance(row.get("digest"), str)
            and re.fullmatch(r"(?:sha256:)?[0-9a-f]{64}", row["digest"]),
            "MODEL_IDENTITY")
    return row["digest"]


def resident(name, digest):
    current = rows(request("/api/ps"))
    require(len(current) == 1 and local_name(current[0], name),
            "SOLE_CONFIGURED_RESIDENT_REQUIRED")
    row = current[0]
    require(row.get("digest") == digest and row.get("context_length") == CTX,
            "RESIDENT_IDENTITY_OR_CONTEXT")
    require(not any(row.get(k) for k in ("remote_model", "remote_host", "remote", "cloud")),
            "RESIDENT_REMOTE")
    try:
        expiry = datetime.fromisoformat(row["expires_at"].replace("Z", "+00:00"))
        remaining = (expiry - datetime.now(timezone.utc)).total_seconds()
    except (ValueError, KeyError, TypeError, AttributeError, OverflowError):
        raise Block("RESIDENCY_EXPIRY")
    require(math.isfinite(remaining) and 0 < remaining <= 86400, "RESIDENCY_EXPIRY")
    return str(max(3600, math.ceil(remaining))) + "s"


def host_value(key):
    return int(subprocess.check_output(
        ["/usr/sbin/sysctl", "-n", key], text=True, timeout=5).strip())


def resource_gate():
    disk = os.statvfs(ROOT)
    require(disk.f_bavail * disk.f_frsize >= 200_000_000_000, "DISK_RESERVE")
    pressure = subprocess.check_output(
        ["/usr/bin/memory_pressure", "-Q"], text=True, timeout=5)
    m = re.search(r"System-wide memory free percentage:\s*(\d+)%", pressure)
    require(m is not None and int(m.group(1)) >= 15, "MEMORY_PRESSURE")
    # Conservative snapshot, not an exclusive lock. Idle keep-alive sockets
    # may also block; never kill or disconnect a client.
    active = subprocess.run(
        ["/usr/sbin/lsof", "-nP", "-iTCP:11434", "-sTCP:ESTABLISHED"],
        capture_output=True, text=True, timeout=5)
    require(active.returncode == 1 and not active.stdout.strip()
            and not active.stderr.strip(), "PROVIDER_CONNECTIONS_OR_OBSERVATION")


def configured():
    f = ROOT / "LocalConfiguration/primary_model.txt"
    require(f.is_file() and not f.is_symlink() and f.stat().st_uid == os.getuid()
            and f.stat().st_mode & 0o777 == 0o600, "PRIVATE_CONFIGURATION")
    value = f.read_text().strip()
    require(value.startswith("ollama::"), "CONFIGURED_MODEL")
    name = value.split("::", 1)[1]
    require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,99}(?::[A-Za-z0-9][A-Za-z0-9._-]{0,69})?", name)
            and not name.lower().endswith((":cloud", "-cloud"))
            and not any(p in ("", ".", "..") for p in name.split(":")[0].split("/")),
            "CONFIGURED_MODEL")
    return name


def measure(name, digest, threads):
    resource_gate()
    lease = resident(name, digest)
    options = {"num_ctx": CTX, "num_predict": COUNT, "temperature": 0.0, "seed": 4871}
    if threads is not None:
        options["num_thread"] = threads
    start = time.monotonic()
    out = request("/api/generate", {
        "model": name, "prompt": PROMPT, "stream": False,
        "think": False, "keep_alive": lease, "options": options,
    })
    wall = (time.monotonic() - start) * 1000
    require(out.get("done") is True and out.get("done_reason") == "length"
            and out.get("eval_count") == COUNT
            and isinstance(out.get("response"), str) and out["response"].strip()
            and not out.get("thinking"), "FIXED_WORKLOAD_NOT_COMPLETED")
    for key in ("eval_duration", "prompt_eval_duration", "load_duration"):
        require(type(out.get(key)) is int and out[key] >= 0, "NATIVE_TIMING")
    require(out["eval_duration"] > 0, "NATIVE_DECODE_DURATION")
    require(identity(name) == digest, "MODEL_CHANGED")
    resident(name, digest)
    return {
        "threads": threads, "tokens": COUNT,
        "tps": COUNT * 1e9 / out["eval_duration"],
        "load_ms": out["load_duration"] / 1e6,
        "prefill_ms": out["prompt_eval_duration"] / 1e6,
        "decode_ms": out["eval_duration"] / 1e6,
        "wall_ms": wall,
        # Exact response equivalence is a conservative synthetic-workload gate,
        # not proof of quality on arbitrary real user tasks. Never print text.
        "fingerprint": hashlib.sha256(out["response"].encode()).hexdigest(),
    }


def select(results):
    baseline = [r for r in results if r["threads"] is None]
    if len(baseline) != 2 or len({r["fingerprint"] for r in baseline}) != 1:
        return None, "BASELINE_UNSTABLE"
    rates = [r["tps"] for r in baseline]
    if min(rates) <= 0 or max(rates) / min(rates) > 1.15:
        return None, "BASELINE_THROUGHPUT_UNSTABLE"
    candidates = []
    for threads in sorted({r["threads"] for r in results if r["threads"] is not None}):
        rr = [r for r in results if r["threads"] == threads]
        if len(rr) != 2 or any(r["fingerprint"] != baseline[0]["fingerprint"] for r in rr):
            continue
        if min(r["tps"] for r in rr) >= MIN_GAIN * max(rates):
            candidates.append((statistics.median(r["tps"] for r in rr), threads))
    if not candidates:
        return None, "NO_REPRODUCIBLE_GAIN"
    speed, winner = max(candidates)
    return winner, "CANDIDATE_GAIN_" + format(100 * (speed / statistics.median(rates) - 1), ".2f") + "_PERCENT"


def self_test():
    def row(threads, tps, fingerprint="same"):
        return dict(threads=threads, tps=tps, fingerprint=fingerprint)
    b = [row(None, 4), row(None, 4.1)]
    assert select(b + [row(4, 5), row(4, 5.2)])[0] == 4
    assert select(b + [row(4, 4.2), row(4, 5.2)])[0] is None
    assert select(b + [row(4, 5), row(4, 5.2, "different")])[0] is None
    assert select([row(None, 3), row(None, 4)] + [row(4, 8), row(4, 8)])[0] is None
    assert select([row(None, 4), row(None, 4, "different")])[0] is None
    print("R4_SELECTION_TESTS=PASS_5", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-idle", action="store_true",
                        help="Confirm all Ollama clients are idle throughout calibration.")
    args = parser.parse_args()
    self_test()
    if not args.run_idle:
        print("NATIVE_MODEL_CALLS=0")
        return
    require(sys.platform == "darwin" and os.uname().machine == "x86_64", "HOST_NOT_QUALIFIED")
    require(Path(__file__).resolve().parent.parent == ROOT / "Github/maestro-gateway",
            "CANONICAL_SOURCE")
    physical, logical = host_value("hw.physicalcpu"), host_value("hw.logicalcpu")
    require(1 <= physical <= logical <= 32, "CPU_TOPOLOGY")
    version = request("/api/version").get("version")
    require(isinstance(version, str) and re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:[-+][A-Za-z0-9.-]+)?", version),
            "PROVIDER_VERSION")
    name = configured()
    digest = identity(name)
    resource_gate()
    resident(name, digest)
    print("OLLAMA_VERSION=" + version, flush=True)
    print("CPU_PHYSICAL=" + str(physical), flush=True)
    print("CPU_LOGICAL=" + str(logical), flush=True)
    print("MODEL_IDENTITY=PASS", flush=True)
    candidates = sorted({physical, logical})
    # Interleave candidates in reverse order, bracket with default baseline.
    schedule = [None] + candidates + list(reversed(candidates)) + [None]
    results = []
    for i, threads in enumerate(schedule, 1):
        print("TRIAL_" + str(i) + "=" + ("AUTO" if threads is None else str(threads)), flush=True)
        result = measure(name, digest, threads)
        results.append(result)
        print(json.dumps({k: v for k, v in result.items() if k != "fingerprint"},
                         sort_keys=True), flush=True)
    winner, status = select(results)
    print("R4_SELECTION=" + status)
    print("CANDIDATE_NUM_THREAD=" + (str(winner) if winner is not None else "NONE"))
    print("NATIVE_MODEL_CALLS=" + str(len(results)))
    print("LAST_REQUEST_DEFAULT_OPTIONS=YES")
    print("PROFILE_ACTIVATION=NONE")
    print("GLOBAL_PROVIDER_CHANGE=NONE")
    print("NEW_DIRECTORY=NONE")


if __name__ == "__main__":
    try:
        main()
    except Block as exc:
        print("BLOCK:" + str(exc))
        print("PROFILE_ACTIVATION=NONE")
        print("LAST_RUNNER_OPTIONS=UNVERIFIED")
        sys.exit(2)
    except (OSError, ValueError, subprocess.SubprocessError, http.client.HTTPException):
        # Never disclose provider payloads, private model identity or local logs.
        print("BLOCK:NATIVE_OBSERVATION_OR_TRANSPORT")
        print("PROFILE_ACTIVATION=NONE")
        print("LAST_RUNNER_OPTIONS=UNVERIFIED")
        sys.exit(2)
