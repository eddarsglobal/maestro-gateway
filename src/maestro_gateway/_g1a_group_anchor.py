#!/usr/bin/env python3
"""G1-A R11 disposable in-group anchor. NOT a production-certified sandbox.

This process is started BY the start gate, inside the *same isolated POSIX
session and process group* as the governed task. Its presence makes the
original PGID remain allocated even after the task's group leader exits.
On owner-pipe EOF, it signals only its own current process group.

It does not catch children that change process groups or call setsid().
"""
from __future__ import annotations
import os
import select
import signal
import sys
import time


def main() -> int:
    if len(sys.argv) != 4:
        return 91
    try:
        owner_fd = int(sys.argv[1])
        ack_fd = int(sys.argv[2])
        expected_pgid = int(sys.argv[3])
    except ValueError:
        return 92
    # Requires a dedicated session whose group leader is the gated task.
    # Never join or signal the owner process group.
    if (owner_fd < 3 or ack_fd < 3 or owner_fd == ack_fd or
        expected_pgid < 2 or expected_pgid == os.getpid() or
        os.getpgrp() != expected_pgid or os.getsid(0) != expected_pgid):
        return 93
    try:
        written = os.write(ack_fd, f'ARMED {os.getpid()} {expected_pgid}\n'.encode('ascii'))
        if written < 12:
            return 94
    finally:
        os.close(ack_fd)
    # No polling of the recycled group-leader PID; the anchor is a live group
    # member and therefore pins its group identity until cleanup completes.
    while True:
        try:
            read, _, _ = select.select([owner_fd], [], [], 0.1)
            if read and not os.read(owner_fd, 1):
                break
        except (OSError, ValueError):
            break
    os.close(owner_fd)
    if os.getpgrp() != expected_pgid or os.getsid(0) != expected_pgid:
        return 95
    # SIGTERM may also reach the anchor. Ignore only locally so that the
    # second phase SIGKILL can be issued to lingering group members.
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    try:
        os.killpg(os.getpgrp(), signal.SIGTERM)
    except ProcessLookupError:
        return 96
    time.sleep(0.15)
    # Kills the anchor itself. No future PID/PGID lookup after anchor exit.
    os.killpg(os.getpgrp(), signal.SIGKILL)
    return 0


if __name__ == '__main__':
    sys.exit(main())
