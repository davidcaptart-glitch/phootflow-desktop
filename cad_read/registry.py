"""Qué sabe hacer PhootFlow con los archivos de cada programa de CAD (D-519): **leer** y **escribir**, por separado.

Es la única lista. Todo lo que lee o escribe pasa por `require(programa, qué)`, que lanza `CadError` si no se puede. `turn` enciende
y apaga; lo que no existe (`MISSING`) no se puede encender, tampoco cambiando a mano el archivo de ajustes. Hoy ninguno escribe: no
hay escritor, y uno nuevo necesita pruebas, revisión legal y el sí de David antes de cambiar su línea aquí.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass

from .errors import CadError

ON, OFF, MISSING = "encendido", "apagado", "no existe"
READ, WRITE = "read", "write"
FILE = "conversor_cad.json"


@dataclass(frozen=True)
class Ability:
    exists: bool = False
    tested: tuple[str, ...] = ()                # versiones con las que se ha comprobado
    limits: tuple[str, ...] = ()


@dataclass(frozen=True)
class Program:
    id: str
    name: str
    parts: tuple[str, ...]                      # extensiones de pieza
    assemblies: tuple[str, ...]
    read: Ability = Ability()
    write: Ability = Ability()


PROGRAMS = {p.id: p for p in (
    Program("solidworks", "SolidWorks", (".sldprt",), (".sldasm",), read=Ability(True, ("2018",), (
        "Solo piezas: los ensamblajes no se abren.",
        "Los archivos guardados con el formato antiguo no se abren.",
        "Hay redondeos de radio variable y cruces de superficies que aún no se saben leer: esas piezas se rechazan.",
        "Con otras versiones está sin probar."))),
    Program("catia", "CATIA", (".catpart",), (".catproduct",)),
    Program("nx", "NX", (".prt",), ()),
    Program("creo", "Creo", (".prt",), (".asm",)),
    Program("inventor", "Inventor", (".ipt",), (".iam",)),
    Program("solidedge", "Solid Edge", (".par", ".psm"), (".asm",)),
)}

_off: set[tuple[str, str]] = set()
_file = ""


def extension(path: str) -> str:
    """La extensión en minúsculas. Creo numera sus archivos («pieza.prt.3»): el número no cuenta."""
    return os.path.splitext(re.sub(r"(\.(?:prt|asm))\.\d+$", r"\1", str(path), flags=re.I))[1].lower()


def of(path: str) -> list[Program]:
    """Los programas que usan esa extensión: `.prt` es de NX y de Creo."""
    ext = extension(path)
    return [p for p in PROGRAMS.values() if ext in p.parts + p.assemblies]


def _ability(program: str, what: str) -> Ability:
    if program not in PROGRAMS or what not in (READ, WRITE):
        raise CadError("unknown_program", f"{program} · {what}")
    return getattr(PROGRAMS[program], what)


def state(program: str, what: str) -> str:
    if not _ability(program, what).exists:
        return MISSING
    return OFF if (program, what) in _off else ON


def require(program: str, what: str) -> Program:
    """La puerta: por aquí pasa todo antes de leer o escribir un archivo de otro programa."""
    now = state(program, what)
    if now != ON:
        name = PROGRAMS[program].name
        raise CadError({(READ, OFF): "read_off", (READ, MISSING): "no_reader", (WRITE, OFF): "write_off", (WRITE, MISSING): "no_writer"}[what, now], name)
    return PROGRAMS[program]


def turn(program: str, what: str, on: bool) -> None:
    if not _ability(program, what).exists:
        raise CadError("no_reader" if what == READ else "no_writer", PROGRAMS[program].name)
    (_off.discard if on else _off.add)((program, what))
    if _file:
        tmp = _file + ".part"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"off": sorted(map(list, _off))}, f)
        os.replace(tmp, _file)


def load(cfg_dir: str) -> None:
    """Los interruptores guardados en este equipo. Solo dicen qué está apagado: nada que venga de ahí enciende lo que no existe."""
    global _file
    _file = os.path.join(cfg_dir, FILE)
    _off.clear()
    try:
        with open(_file, encoding="utf-8") as f:
            rows = json.load(f)["off"]
        _off.update((p, w) for p, w in rows if p in PROGRAMS and w in (READ, WRITE))
    except (OSError, ValueError, KeyError, TypeError):
        _off.clear()


def table() -> list[dict]:
    """Para enseñarlo: un programa por fila, con sus dos estados."""
    return [{"id": p.id, "name": p.name, "parts": p.parts, "assemblies": p.assemblies,
             **{w: {"state": state(p.id, w), "tested": getattr(p, w).tested, "limits": getattr(p, w).limits} for w in (READ, WRITE)}}
            for p in PROGRAMS.values()]
