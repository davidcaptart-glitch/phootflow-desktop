"""Qué sabe hacer PhootFlow con los archivos de cada programa de CAD (D-519) y con los formatos neutros (D-521): **leer** y
**escribir**, por separado.

Es la única lista. Todo lo que lee o escribe pasa por `require(programa, qué)`, que lanza `CadError` si no se puede. `turn` enciende
y apaga; lo que no existe (`MISSING`) o no se ha probado en otro programa (`proven`) no se puede encender, tampoco a mano. No se escribe el
formato de ningún programa: no hay escritor, y uno nuevo necesita pruebas, revisión legal y el sí de David antes de cambiar su línea aquí.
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
    proven: bool = True                         # False = hecho, pero apagado hasta probarlo de verdad: no se puede encender


@dataclass(frozen=True)
class Program:
    id: str
    name: str
    parts: tuple[str, ...]                      # extensiones de pieza
    assemblies: tuple[str, ...]
    read: Ability = Ability()
    write: Ability = Ability()


PROGRAMS = {p.id: p for p in (
    Program("solidworks", "SolidWorks", (".sldprt",), (".sldasm",), read=Ability(True, ("2018", "archivos con Parasolid 28, 29, 30, 32 y 35"), (
        "Solo piezas: los ensamblajes no se abren.",
        "Hay redondeos de radio variable y algún cruce de superficies que aún no se saben leer: esas piezas se rechazan.",
        "Si hay varias configuraciones, salen todas numeradas: no se sabe su nombre ni cuál es la activa.",
        "Con otras versiones está sin probar."))),
    Program("catia", "CATIA", (".catpart",), (".catproduct",)),
    Program("nx", "NX", (".prt",), (), read=Ability(True, ("1980",), (
        "Solo piezas: los conjuntos no se abren.",
        "Hay redondeos de radio variable y algún cruce de superficies que aún no se saben leer: esas piezas se rechazan.",
        "De la 2406 solo se han abierto dos piezas sencillas, sin medirlas con otro archivo. Con otras versiones está sin probar."))),
    Program("creo", "Creo", (".prt",), (".asm",)),
    Program("inventor", "Inventor", (".ipt",), (".iam",), read=Ability(True, ("2021",), (
        "Solo piezas: los ensamblajes no se abren.",
        "Hay formas que aún no se saben leer: esas piezas se rechazan.",
        "De la 2024 solo se han abierto cuatro piezas, sin medirlas con otro archivo. Con otras versiones está sin probar."))),
    Program("solidedge", "Solid Edge", (".par", ".psm"), (".asm",), read=Ability(True, ("2026",), (
        "Solo piezas: los ensamblajes no se abren.",
        "Las de chapa (.psm) están sin probar.",
        "Hay formas que aún no se saben leer: esas piezas se rechazan.",
        "Las de versiones antiguas no se abren; las demás están sin probar."))),
)}

NEUTRAL = {p.id: p for p in (                   # los de intercambio: no son de un programa
    Program("step", "STEP", (".step", ".stp"), (), read=Ability(True), write=Ability(True)),
    Program("iges", "IGES", (".igs", ".iges"), (), read=Ability(True), write=Ability(True)),
    Program("stl", "STL", (".stl",), (), write=Ability(True, limits=(
        "Son triángulos: las curvas quedan aproximadas, con la precisión que se elija, y el archivo no dice que está en milímetros.",))),
    Program("parasolid", "Parasolid", (".x_t", ".x_b"), (), read=Ability(True, limits=(
        "Solo piezas sueltas: los conjuntos no se abren.",
        "Los de versiones muy antiguas y los escritos para una sola clase de ordenador no se abren.")),
            write=Ability(True, proven=False, limits=(
        "Solo .x_t, con la forma y sin colores ni nombres.",
        "Lo escrito vuelve a leerse igual en PhootFlow; en otro programa está sin probar."))),
)}
KNOWN = PROGRAMS | NEUTRAL

_off: set[tuple[str, str]] = set()
_file = ""


def extension(path: str) -> str:
    """La extensión en minúsculas. Creo numera sus archivos («pieza.prt.3»): el número no cuenta."""
    return os.path.splitext(re.sub(r"(\.(?:prt|asm))\.\d+$", r"\1", str(path), flags=re.I))[1].lower()


def of(path: str) -> list[Program]:
    """De quién es esa extensión: `.prt` es de NX y de Creo."""
    ext = extension(path)
    return [p for p in KNOWN.values() if ext in p.parts + p.assemblies]


def _ability(program: str, what: str) -> Ability:
    if program not in KNOWN or what not in (READ, WRITE):
        raise CadError("unknown_program", f"{program} · {what}")
    return getattr(KNOWN[program], what)


def state(program: str, what: str) -> str:
    if not _ability(program, what).exists:
        return MISSING
    return OFF if (program, what) in _off or not _ability(program, what).proven else ON


def require(program: str, what: str) -> Program:
    """La puerta: por aquí pasa todo antes de leer o escribir un archivo de otro programa."""
    now = state(program, what)
    if now != ON:
        name = KNOWN[program].name
        raise CadError({(READ, OFF): "read_off", (READ, MISSING): "no_reader", (WRITE, OFF): "write_off", (WRITE, MISSING): "no_writer"}[what, now], name)
    return KNOWN[program]


def turn(program: str, what: str, on: bool) -> None:
    if not _ability(program, what).exists:
        raise CadError("no_reader" if what == READ else "no_writer", KNOWN[program].name)
    if on and not _ability(program, what).proven:
        raise CadError("not_proven", KNOWN[program].name)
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
        _off.update((p, w) for p, w in rows if p in KNOWN and w in (READ, WRITE))
    except (OSError, ValueError, KeyError, TypeError):
        _off.clear()


def table(which: dict = PROGRAMS) -> list[dict]:
    """Para enseñarlo: un programa (o un formato, con `NEUTRAL`) por fila, con sus dos estados."""
    return [{"id": p.id, "name": p.name, "parts": p.parts, "assemblies": p.assemblies,
             **{w: {"state": state(p.id, w), "tested": getattr(p, w).tested, "limits": getattr(p, w).limits} for w in (READ, WRITE)}}
            for p in which.values()]
