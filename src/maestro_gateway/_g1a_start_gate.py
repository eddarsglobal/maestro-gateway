#!/usr/bin/env python3
"""G1-A R11 gate: arm an independent in-group anchor before project exec."""
from __future__ import annotations
import os
from pathlib import Path
import subprocess
import sys


def main() -> int:
    if len(sys.argv) < 5:
        return 91
    try:
        gate_fd = int(sys.argv[1])
        heartbeat_fd = int(sys.argv[2])
        anchor_ack_fd = int(sys.argv[3])
    except ValueError:
        return 92
    argv = sys.argv[4:]
    if (min(gate_fd, heartbeat_fd, anchor_ack_fd) < 3 or
        len({gate_fd, heartbeat_fd, anchor_ack_fd}) != 3 or
        not argv or not argv[0] or
        os.getpid() != os.getpgrp() or os.getsid(0) != os.getpgrp()):
        return 93
    anchor = Path(__file__).resolve().parent / '_g1a_group_anchor.py'
    if not anchor.is_file() or anchor.is_symlink():
        return 94
    try:
        subprocess.Popen(
            [sys.executable, '-I', '-B', str(anchor),
             str(heartbeat_fd), str(anchor_ack_fd), str(os.getpgrp())],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, close_fds=True,
            pass_fds=(heartbeat_fd, anchor_ack_fd),
            start_new_session=False,  # CRITICAL: same group as gated job
        )
    except OSError:
        return 95
    os.close(heartbeat_fd)
    os.close(anchor_ack_fd)
    try:
        permit = os.read(gate_fd, 1)
    except OSError:
        return 96
    finally:
        os.close(gate_fd)
    if permit != b'G':
        return 97
    os.execvpe(argv[0], argv, os.environ)
    return 98


if __name__ == '__main__':
    sys.exit(main())
