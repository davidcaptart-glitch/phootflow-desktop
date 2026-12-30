"""De un `.sldprt` a un sólido comprobado: leer aquí y construir con OCCT en su proceso, con tope de tiempo y de memoria.

`open_part(ruta, carpeta)` → {solids: [...], ms…}. Cada sólido trae `ok`: válido, cerrado, con volumen y con las mismas caras
que el archivo; el `.brep` (`path`) solo existe si lo es.
"""
from __future__ import annotations

import contextlib
import json
import os
import shutil
import subprocess
import time

import temporales
from forms import engine as FE

from . import asm, brep, nx, registry, seam, sldprt, solidedge, xt
from .errors import CadError, check

SECONDS, MB = 120.0, 4000
READERS = {"solidworks": sldprt.xt_streams, "nx": nx.xt_streams, "solidedge": solidedge.xt_streams}        # los que llevan Parasolid dentro


def read_configs(path: str) -> list[list[dict]]:
    """Los sólidos de la pieza, en neutro, por configuración; las configuraciones idénticas, una vez. Pasa por el registro."""
    program = next((p for p in (*READERS, "inventor") if any(q.id == p for q in registry.of(path))), "solidworks")
    registry.require(program, registry.READ)
    if program == "inventor":                                       # la suya no es Parasolid
        return [[seam.sew(s) for s in asm.solids(_bytes(path))]]
    streams = READERS[program](_bytes(path))
    files = [xt.read(z) for z in streams if xt.what(z) != "deltas"]
    if not files:
        raise CadError("no_shape")
    # la forma de trabajo es la «partición»; lo suelto son copias o piezas auxiliares, y solo vale si no hay otra cosa
    got = [brep.solids(f) for f in files if f.what == "partition"]
    if not any(got):
        got = [brep.solids(f) for f in files]
    once = {json.dumps(s, sort_keys=True): s for s in got if s}
    if not once:
        raise CadError("no_solid")
    return [[seam.sew(s) for s in q] for q in once.values()]


def _bytes(path: str) -> bytes:
    if os.path.getsize(path) > sldprt.MAX_FILE:
        raise CadError("too_big")
    with open(path, "rb") as f:
        return f.read()


def read_parasolid(path: str) -> list[dict]:
    """Los sólidos de un `.x_t` o un `.x_b`, en neutro."""
    registry.require("parasolid", registry.READ)
    f = xt.read(_bytes(path))
    if any(n.kind in ("ASSEMBLY", "INSTANCE") for n in f.nodes.values()):
        raise CadError("assembly", os.path.basename(path))
    got = brep.solids(f)
    if not got:
        raise CadError("no_solid")
    return [seam.sew(s) for s in got]


def read_part(path: str) -> list[dict]:
    """Todos los sólidos seguidos, de todas las configuraciones."""
    return [s for q in read_configs(path) for s in q]


def run(data: dict, folder: str, seconds: float = SECONDS, mb: int = MB) -> dict:
    """Lanza el proceso con `data` y devuelve lo que conteste."""
    packages = FE.find()
    python = packages and FE.python_of(packages)
    if not python:
        raise CadError("engine", "no está instalado")
    with contextlib.suppress(FileNotFoundError):            # si el proceso se cae, que no se tome por suya la respuesta de otra vez
        os.remove(os.path.join(folder, "out.json"))
    with open(os.path.join(folder, "in.json"), "w", encoding="utf-8") as f:
        json.dump(data, f)
    script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "occt_solid.py")
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("PYTHON", "_PYI", "_MEI"))}
    with FE.clean_dlls():
        p = subprocess.Popen([python, "-I", "-X", "utf8", script, packages, folder], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, cwd=folder, env=env, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    job = FE.job_object(int(p._handle), mb) if os.name == "nt" else None
    try:
        end = time.monotonic() + seconds
        while p.poll() is None:
            check()
            if time.monotonic() > end:
                raise CadError("engine", "ha tardado demasiado")
            with contextlib.suppress(subprocess.TimeoutExpired):
                p.wait(0.1)
    finally:
        if p.poll() is None:
            p.kill()
            p.wait(5)
        if job:
            job[0].CloseHandle(job[1])
    try:
        with open(os.path.join(folder, "out.json"), encoding="utf-8") as f:
            out = json.load(f)
    except (OSError, ValueError):
        raise CadError("engine", "se ha cerrado a mitad") from None
    if out.get("error"):
        raise CadError("engine", out["error"])
    return out


def build(got: list[dict], folder: str, seconds: float = SECONDS) -> dict:
    """Construye y comprueba piezas neutras. Deja en `folder` un `.brep` por sólido bueno."""
    work = temporales.carpeta("pf_cad_")
    try:
        out = run({"solids": got}, work, seconds)
        for i, (s, neutral) in enumerate(zip(out["solids"], got)):
            s["approx"], s["approx_count"] = neutral["approx"], neutral["approx_count"]
            if s["ok"]:
                s["path"] = os.path.join(folder, f"{i}.brep")
                shutil.copyfile(os.path.join(work, f"{i}.brep"), s["path"])
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return out


def open_part(path: str, folder: str, seconds: float = SECONDS) -> dict:
    """Lee, construye y comprueba."""
    t = time.perf_counter()
    got = read_part(path)
    read_ms = round((time.perf_counter() - t) * 1000)
    return {**build(got, folder, seconds), "read_ms": read_ms, "total_ms": round((time.perf_counter() - t) * 1000)}
