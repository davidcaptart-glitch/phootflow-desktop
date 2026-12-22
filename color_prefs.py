"""Preferencias de color de Studio (S7) en QSettings, compartidas por Studio y Ajustes › Color.

- `studio/work_space`: espacio de trabajo que reciben las fotos que se empiezan a editar (las que ya tienen ajustes
  conservan el suyo, `s["ws"]`, para que su aspecto no cambie solo).
- `studio/out_space`: espacio de color de los archivos que exporta Studio (con su ICC incrustado).
- `studio/proof_*`: la prueba de color en pantalla (perfil, intención, punto negro, papel, fuera de gama).
"""
from __future__ import annotations

import color_spaces as CS

PROOF_KEYS = ("icc", "intent", "bpc", "paper", "gamut")
INTENTS = (("relative", "Colorimétrica relativa"), ("perceptual", "Perceptiva"), ("saturation", "Saturación"),
           ("absolute", "Colorimétrica absoluta"))


def _q():
    from PySide6.QtCore import QSettings
    return QSettings("PhootFlow", "PhootFlow")


def work_space() -> str:
    return CS.valid(_q().value("studio/work_space", CS.DEFAULT, str))


def set_work_space(e: str) -> None:
    _q().setValue("studio/work_space", CS.valid(e))


def out_space() -> str:
    return CS.valid(_q().value("studio/out_space", CS.DEFAULT, str), output=True)


def set_out_space(e: str) -> None:
    _q().setValue("studio/out_space", CS.valid(e, output=True))


def proof() -> dict:
    q = _q()
    return {"icc": q.value("studio/proof_icc", "", str), "intent": q.value("studio/proof_intent", "relative", str),
            "bpc": q.value("studio/proof_bpc", True, bool), "paper": q.value("studio/proof_paper", False, bool),
            "gamut": q.value("studio/proof_gamut", False, bool)}


def set_proof(p: dict) -> None:
    q = _q()
    for k in PROOF_KEYS:
        if k in p:
            q.setValue("studio/proof_" + k, p[k])


def working_choices() -> list[tuple[str, str]]:
    return [(e, CS.name(e) + (" (como hasta ahora)" if e == CS.DEFAULT else "")) for e in CS.WORKING]


def output_choices() -> list[tuple[str, str]]:
    return [(e, CS.name(e)) for e in CS.OUTPUT]
