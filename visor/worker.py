"""El proceso que lee: un trabajo tras otro por la entrada y la salida estándar. No sabe nada de ventanas."""
from __future__ import annotations

import os
import pickle
import struct
import sys


def _take(f, n: int) -> bytes:
    out = bytearray()
    while len(out) < n:
        b = f.read(n - len(out))
        if not b:
            raise EOFError
        out += b
    return bytes(out)


def receive(f):
    return pickle.loads(_take(f, struct.unpack("<Q", _take(f, 8))[0]))


def send(f, value) -> None:
    b = pickle.dumps(value, protocol=5)
    f.write(struct.pack("<Q", len(b)))
    f.write(b)
    f.flush()


def main() -> int:
    """Lo que escriban las librerías no puede colarse en la conversación: la salida de verdad se aparta antes."""
    inp, out = os.fdopen(os.dup(0), "rb"), os.fdopen(os.dup(1), "wb")
    null = os.open(os.devnull, os.O_RDWR)
    for fd in (0, 1, 2):
        os.dup2(null, fd)
    sys.stdout = sys.stderr = open(os.devnull, "w", encoding="utf-8")
    from visor import files as F
    from visor import read as R
    while True:
        try:
            job, args = receive(inp)
        except (EOFError, OSError):
            break
        try:
            if job == "warm":
                __import__(args["module"])
                ans = ("ok", None)
            else:
                ans = ("ok", R.JOBS[job](**args))
        except F.Unreadable as e:
            ans = ("no", (e.code, e.detail))
        except MemoryError:
            ans = ("no", ("big", ""))
        except Exception:                      # noqa: BLE001 — un archivo raro no para el proceso
            ans = ("no", ("damaged", ""))
        try:
            send(out, ans)
        except OSError:
            break
    R.close()
    return 0
