import errno
import os
import time
from contextlib import contextmanager

from tells.config import CACHE_DIR

HELD = "TELLS_SETUP_HELD"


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
def alone(folder=CACHE_DIR):
    """Lets one process at a time write to the cache. Steps started by the holder go straight through."""
    if os.environ.get(HELD):
        yield
        return
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "setup.lock"
    try:
        path.touch()
    except OSError as problem:
        raise SystemExit(f"Can't write to {path} ({problem}). Check that you can write to that folder.") from problem
    with open(path, "r+b") as file:
        told = False
        while not claim(file):
            if not told:
                print("Another window is preparing the matches. Waiting for it", flush=True)
            told = True
            time.sleep(0.5)
        os.environ[HELD] = "1"
        try:
            yield
        finally:
            del os.environ[HELD]
