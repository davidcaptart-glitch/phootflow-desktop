"""Los tres documentos de FORMS y su extensión (D-287; sin Qt ni OCCT).

`kind` va dentro del documento: «part» (también la chapa), «weld» o «assembly». La extensión lo repite para el usuario; si no
coinciden, manda lo de dentro (`mismatch` lo dice). Un `.pfform` de antes se abre siempre.
"""
from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Kind:
    id: str
    ext: str
    name: str                     # «Pieza»
    the: str                      # «una pieza»
    icon: str                     # de `render_icons`


KINDS = {k.id: k for k in (Kind("part", ".pfpart", "Pieza", "una pieza", "component"),
                           Kind("weld", ".pfweld", "Pieza soldada", "una pieza soldada", "weld"),
                           Kind("assembly", ".pfasm", "Ensamblaje", "un ensamblaje", "asm_add"))}
OLD = ".pfform"                   # hasta el 23/12/2026, los tres juntos
EXTS = tuple(k.ext for k in KINDS.values())
ALL = (*EXTS, OLD)
FILTER = "FORMS (" + " ".join("*" + e for e in ALL) + ")"


def of(doc: dict) -> str:
    return doc.get("kind") or "part"


def by_ext(path: str) -> str:
    e = os.path.splitext(path)[1].lower()
    return next((k.id for k in KINDS.values() if k.ext == e), "")


def is_forms(path: str) -> bool:
    return os.path.splitext(path)[1].lower() in ALL


def mismatch(path: str, kind: str) -> str:
    """Lo que hay que decir si el nombre dice una cosa y el contenido otra; «» si cuadra."""
    said = by_ext(path)
    if not said or said == kind:
        return ""
    return f"«{os.path.basename(path)}» se llama como {KINDS[said].the}, pero dentro hay {KINDS[kind].the}: se abre como lo que es."
