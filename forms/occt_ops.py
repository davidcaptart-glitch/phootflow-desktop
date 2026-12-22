"""Lo que sabe hacer el proceso del motor de sólidos (OCCT por `OCP`). Solo se importa dentro de `occt_worker`."""
from __future__ import annotations

import math
import time

from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRepGProp import BRepGProp
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
from OCP.GProp import GProp_GProps


def version() -> str:
    import importlib.metadata as md
    for name in ("cadquery-ocp-novtk", "cadquery-ocp"):
        try:
            return ".".join(md.version(name).split(".")[:3])
        except md.PackageNotFoundError:
            continue
    return "?"


def volume(shape) -> float:
    g = GProp_GProps()
    BRepGProp.VolumeProperties_s(shape, g, 1e-9)
    return g.Mass()


def valid(shape) -> bool:
    return not shape.IsNull() and BRepCheck_Analyzer(shape).IsValid()


def _check(data, d, progress) -> dict:
    """Una pieza conocida (placa con agujero): dice si el motor calcula bien en este equipo."""
    s = BRepAlgoAPI_Cut(BRepPrimAPI_MakeBox(40.0, 30.0, 10.0).Shape(),
                        BRepPrimAPI_MakeCylinder(5.0, 10.0).Shape()).Shape()
    want = 12000 - math.pi * 250 / 4
    return {"valid": valid(s), "volume": volume(s), "expected": want}


def _hang(data, d, progress) -> dict:
    progress(0.5, "a mitad")
    time.sleep(float(data.get("seconds", 60)))
    return {}


def _crash(data, d, progress) -> dict:
    """Un acceso ilegal de verdad, como el que daría un fallo del motor."""
    import ctypes
    progress(0.5, "a mitad")
    ctypes.string_at(0)
    return {}


def _hog(data, d, progress) -> dict:
    keep = []
    while True:
        keep.append(bytearray(50 * 1024 * 1024))


OPS = {"check": _check}
TEST_OPS = {"_hang": _hang, "_crash": _crash, "_hog": _hog}
