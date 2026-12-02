#!/usr/bin/env python3
"""Disposable owner-pipe guardian; test candidate, not production certified.

Only watches exact process group created by owner. No independent operations.
"""
import os,select,signal,sys,time

def guarded_kill(group_pid):
    try:
        # The group must still be the one created for the pinned job.
        # A surviving group with leader already gone is an open limitation.
        if os.getpgid(group_pid)!=group_pid:
            return 'GROUP_IDENTITY_MISMATCH'
    except ProcessLookupError:
        return 'LEADER_GONE_GROUP_UNVERIFIED'
    except PermissionError:
        return 'NO_PERMISSION'
    try:os.killpg(group_pid,signal.SIGTERM)
    except ProcessLookupError:return 'ALREADY_EXITED'
    time.sleep(0.12)
    try:os.killpg(group_pid,signal.SIGKILL)
    except ProcessLookupError:pass
    return 'SIGNALLED_GROUP'

def main():
    if len(sys.argv)!=4:return 72
    try:
        owner_fd=int(sys.argv[1]);group_pid=int(sys.argv[2]);expected_owner=int(sys.argv[3])
    except ValueError:return 72
    if owner_fd<3 or group_pid<2 or expected_owner<2 or group_pid in (os.getpid(),expected_owner):return 73
    # Refuse if parent already died before arming.
    if os.getppid()!=expected_owner:return 74
    try:
        if os.getpgid(group_pid)!=group_pid:return 75
    except OSError:return 76
    sys.stdout.write('ARMED\n');sys.stdout.flush();sys.stdout.close()
    # Pipe's ONLY writer belongs to owner. Child does not inherit owner writer.
    while True:
        try:
            readable,_,_=select.select([owner_fd],[],[],0.10)
        except (OSError,ValueError):break
        if readable:
            try:part=os.read(owner_fd,1)
            except OSError:break
            if not part:break
        if os.getppid()!=expected_owner:break
    guarded_kill(group_pid)
    try:os.close(owner_fd)
    except OSError:pass
    return 0

if __name__=='__main__':sys.exit(main())
