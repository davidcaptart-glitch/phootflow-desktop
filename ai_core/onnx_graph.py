"""Escribir una red ONNX pequeña a mano, sin el paquete `onnx` (sin Qt).

    g = Graph(["x", "w"], ["y"])
    g("Gemm", ["x", "w"], "y", transB=1)
    ort.InferenceSession(g.model())

Solo el grafo: los pesos entran como datos en cada llamada. Un archivo ONNX es un protobuf; aquí van los campos que hacen falta.
"""
from __future__ import annotations

import struct

import numpy as np

FLOAT, INT64 = 1, 7


def _var(n: int) -> bytes:
    n &= (1 << 64) - 1
    out = bytearray()
    while True:
        b, n = n & 127, n >> 7
        out.append(b | 128 if n else b)
        if not n:
            return bytes(out)


def _int(field: int, v: int) -> bytes:
    return _var(field << 3) + _var(v)


def _data(field: int, v: bytes | str) -> bytes:
    v = v.encode() if isinstance(v, str) else v
    return _var(field << 3 | 2) + _var(len(v)) + v


def _attr(name: str, v) -> bytes:
    if isinstance(v, float):
        return _data(1, name) + _var(2 << 3 | 5) + struct.pack("<f", v) + _int(20, 1)
    if isinstance(v, int):
        return _data(1, name) + _int(3, v) + _int(20, 2)
    if isinstance(v, str):
        return _data(1, name) + _data(4, v) + _int(20, 3)
    return _data(1, name) + b"".join(_int(8, i) for i in v) + _int(20, 7)


class Graph:
    def __init__(self, inputs: list[str], outputs: list[str], opset: int = 17):
        self.inputs, self.outputs, self.opset = inputs, outputs, opset
        self._nodes, self._consts, self._n = [], [], 0

    def __call__(self, op: str, inputs: list[str], out: str | list[str] = "", domain: str = "", **attrs):
        """Un nodo; devuelve el nombre de lo que saca."""
        if not out:
            self._n += 1
            out = f"_{self._n}"
        outs = [out] if isinstance(out, str) else out
        b = b"".join(_data(1, i) for i in inputs) + b"".join(_data(2, o) for o in outs) + _data(4, op)
        b += b"".join(_data(5, _attr(k, v)) for k, v in attrs.items())
        self._nodes.append(b + (_data(7, domain) if domain else b""))
        return out

    def const(self, value, dtype=np.float32) -> str:
        a = np.asarray(value, dtype)
        self._n += 1
        name = f"c{self._n}"
        self._consts.append(b"".join(_int(1, d) for d in a.shape) + _int(2, INT64 if a.dtype == np.int64 else FLOAT) + _data(8, name) + _data(9, a.tobytes()))
        return name

    def shape(self, x: str, *dims: int) -> str:
        return self("Reshape", [x, self.const(dims, np.int64)])

    def model(self) -> bytes:
        def value(name):                                      # sin medidas: las pone lo que entra
            return _data(1, name) + _data(2, _data(1, _int(1, FLOAT)))
        g = b"".join(_data(1, n) for n in self._nodes) + _data(2, "g") + b"".join(_data(5, c) for c in self._consts)
        g += b"".join(_data(11, value(i)) for i in self.inputs) + b"".join(_data(12, value(o)) for o in self.outputs)
        return _int(1, 8) + _data(7, g) + _data(8, _data(1, "") + _int(2, self.opset)) + _data(8, _data(1, "com.microsoft") + _int(2, 1))
