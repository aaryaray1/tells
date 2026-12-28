import subprocess
import sys
import threading

from tells.lock import alone

HOLD = """
import sys, time
from pathlib import Path
from tells.lock import alone
folder = Path(sys.argv[1])
with alone(sys.argv[2], folder):
    print("held", flush=True)
    while not (folder / "release").exists():
        time.sleep(0.05)
"""
LAUNCH = """
import subprocess, sys
from pathlib import Path
from tells.lock import alone
with alone("setup", Path(sys.argv[1])):
    subprocess.run([sys.executable, "-c", sys.argv[2], sys.argv[1], "writer"])
"""


def entering(job, folder):
    entered = threading.Event()

    def enter():
        with alone(job, folder):
            entered.set()

    threading.Thread(target=enter, daemon=True).start()
    return entered


def test_a_second_process_stays_out_until_the_first_is_done(tmp_path):
    other = subprocess.Popen([sys.executable, "-c", HOLD, str(tmp_path), "setup"], stdout=subprocess.PIPE)
    try:
        assert other.stdout.readline().strip() == b"held"
        entered = entering("setup", tmp_path)
        assert not entered.wait(1.5)
        (tmp_path / "release").touch()
        assert entered.wait(10)
    finally:
        (tmp_path / "release").touch()
        other.wait(10)


def test_a_step_keeps_writers_out_after_its_launcher_is_killed(tmp_path):
    launcher = subprocess.Popen([sys.executable, "-c", LAUNCH, str(tmp_path), HOLD], stdout=subprocess.PIPE)
    try:
        assert launcher.stdout.readline().strip() == b"held"
        launcher.kill()
        launcher.wait(10)
        assert entering("setup", tmp_path).wait(10)
        entered = entering("writer", tmp_path)
        assert not entered.wait(1.5)
        (tmp_path / "release").touch()
        assert entered.wait(10)
    finally:
        (tmp_path / "release").touch()


def test_a_lock_can_be_taken_again_and_a_damaged_file_does_not_block(tmp_path):
    (tmp_path / "setup.lock").write_bytes(b"not a lock")
    for _ in range(2):
        with alone("setup", tmp_path):
            pass
