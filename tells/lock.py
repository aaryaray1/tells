import errno
import os
import sys
import time
from contextlib import contextmanager

from tells.config import CACHE_DIR


def claim(file):
    """Takes the lock without waiting. The system frees it when this process ends, however it ends."""
    try:
        if os.name == "nt":
            import msvcrt
            file.seek(0)
            msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as problem:
        if problem.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
            raise
        return False
    return True


@contextmanager
def alone(job, folder=CACHE_DIR):
    """Lets one process at a time do a job. A setup and the steps that write files hold separate locks."""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{job}.lock"
    try:
        path.touch()
    except OSError as problem:
        raise SystemExit(f"Can't write to {path} ({problem}). Check that you can write to that folder.") from problem
    with open(path, "r+b") as file:
        told = False
        while not claim(file):
            if not told:
                print("Another window is preparing the matches. Waiting for it", file=sys.stderr, flush=True)
            told = True
            time.sleep(0.5)
        yield
