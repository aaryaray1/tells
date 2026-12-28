import subprocess
import sys
import threading

from tells.lock import alone

HOLD = """
import sys
from pathlib import Path
from tells.lock import alone
with alone(Path(sys.argv[1])):
    print("held", flush=True)
    sys.stdin.readline()
"""


def test_a_second_process_stays_out_until_the_first_is_done(tmp_path):
    other = subprocess.Popen([sys.executable, "-c", HOLD, str(tmp_path)], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    entered = threading.Event()

    def enter():
        with alone(tmp_path):
            entered.set()

    try:
        assert other.stdout.readline().strip() == b"held"
        waiting = threading.Thread(target=enter, daemon=True)
        waiting.start()
        assert not entered.wait(1.5)
        other.stdin.write(b"\n")
        other.stdin.flush()
        assert entered.wait(10)
        waiting.join(5)
    finally:
        other.kill()


def test_steps_started_by_the_holder_pass_and_the_lock_can_be_taken_again(tmp_path):
    with alone(tmp_path):
        done = subprocess.run([sys.executable, "-c", HOLD, str(tmp_path)], input=b"\n", capture_output=True, timeout=20, check=True)
        assert done.stdout.strip() == b"held"
    with alone(tmp_path):
        pass


def test_a_damaged_lock_file_does_not_block(tmp_path):
    (tmp_path / "setup.lock").write_bytes(b"not a lock")
    with alone(tmp_path):
        pass
