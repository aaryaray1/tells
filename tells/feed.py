import io
from datetime import datetime

import orjson
import zstandard


def read_lines(path):
    with zstandard.open(path, "rb") as raw:
        for line in io.BufferedReader(raw, 1 << 20):
            if line.strip():
                yield orjson.loads(line)


def seconds(stamp):
    return datetime.fromisoformat(stamp).timestamp()


def starts_session(envelope):
    return any(e["type"] == "grid-started-feed" for e in envelope["events"])
