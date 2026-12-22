"""Avance y cancelar de lo que tarda, sin que el motor sepa quién mira (sin Qt).

    with watching(lambda v, name: …):     # v = 0..1 de la parte `name`; para cancelar, que lance `Cancelled`
        model.mesh(pid)
"""
from __future__ import annotations

import threading
from contextlib import contextmanager

_here = threading.local()


class Cancelled(Exception):
    pass


@contextmanager
def watching(fn):
    old, _here.fn, _here.name = getattr(_here, "fn", None), fn, ""
    try:
        yield
    finally:
        _here.fn = old


def tick(v: float, name: str | None = None) -> None:
    fn = getattr(_here, "fn", None)
    if fn is not None:
        if name is not None:
            _here.name = name
        fn(float(v), _here.name)
