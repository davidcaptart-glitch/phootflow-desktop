"""Tallas de anillo (sin Qt). Lo que se guarda y lo que manda es el **perímetro interior en mm** (lo que mide la norma ISO 8653); cada sistema
es solo una manera de leerlo, con las fórmulas de https://en.wikipedia.org/wiki/Ring_size. Las tablas de las tiendas se separan hasta media talla de
ellas: por eso al enseñar una talla se enseñan también sus milímetros.
"""
from __future__ import annotations

import math
import re

from textos import coma

LOW, HIGH = 36.0, 80.0                       # mm de perímetro: más allá, casi seguro es una medida mal escrita
SYSTEMS = {"mm": "Perímetro (mm)", "es": "España, Italia y Suiza", "us": "Estados Unidos y Canadá", "uk": "Reino Unido e Irlanda",
           "d": "Diámetro (mm)"}
_US0, _US = 11.63, 0.8128                    # diámetro = 11,63 + 0,8128 · talla
_UK0, _UK = 40.0, 1.25                       # la C mide 40 mm y cada letra suma 1,25
_FRAC = {"¼": 0.25, "½": 0.5, "¾": 0.75}


def check(mm: float) -> float:
    if type(mm) not in (int, float) or not math.isfinite(mm):
        raise ValueError("La talla tiene que ser un número")
    if not LOW <= mm <= HIGH:
        raise ValueError(f"Un perímetro de {coma(mm):.1f} mm no parece el de un anillo: va de {LOW:.0f} a {HIGH:.0f} mm")
    return float(mm)


def diameter(mm: float) -> float:
    return mm / math.pi


def exact(mm: float, system: str) -> float:
    """La talla sin redondear. En el Reino Unido, medida en letras desde la A (A = 0)."""
    if system == "mm":
        return mm
    if system == "es":
        return mm - 40
    if system == "us":
        return (mm / math.pi - _US0) / _US
    if system == "uk":
        return (mm - _UK0) / _UK + 2
    if system == "d":
        return mm / math.pi
    raise ValueError(f"No conozco el sistema «{system}»")


def _quarters(v: float, step: float) -> tuple[int, str]:
    n = math.floor(v / step + 0.5) * step
    whole = math.floor(n + 1e-9)
    return whole, {0: "", 1: "¼", 2: "½", 3: "¾"}[round((n - whole) * 4)]


def label(mm: float, system: str) -> str:
    """Como se dice: «14», «6¾», «N». Redondea a cuartos (EE. UU.) o a medias letras (Reino Unido); en los demás, a la décima si hace falta."""
    v = exact(check(mm), system)
    if system == "us":
        whole, part = _quarters(v, 0.25)
        return part if whole == 0 and part else f"{whole}{part}"
    if system == "uk":
        whole, part = _quarters(v, 0.5)
        return (chr(65 + whole) if whole <= 25 else f"Z+{whole - 25}") + part
    if system == "d":
        return f"{coma(v):.2f}"
    return f"{coma(v):.1f}".removesuffix(",0")


def parse(text: str, system: str) -> float:
    """Lo que se escribe → perímetro en mm. `ValueError` si no se entiende o no parece un anillo."""
    t = str(text).strip().upper().replace(",", ".")
    bad = ValueError(f"No entiendo la talla «{str(text).strip()}» en {SYSTEMS.get(system, system)}")
    if system not in SYSTEMS:
        raise ValueError(f"No conozco el sistema «{system}»")
    t = re.sub(r"\s*1/2$", "½", re.sub(r"\s*1/4$", "¼", re.sub(r"\s*3/4$", "¾", t)))
    if system == "uk":
        m = re.fullmatch(r"(?:([A-Z])|Z\s*\+\s*(\d))\s*(½)?", t)
        if not m:
            raise bad
        n = (ord(m[1]) - 65 if m[1] else 25 + int(m[2])) + (0.5 if m[3] else 0)
        return check((n - 2) * _UK + _UK0)
    m = re.fullmatch(r"(\d*(?:\.\d+)?)\s*([¼½¾])?", t)
    if not m or not (m[1] or m[2]) or m[1] == ".":
        raise bad
    v = float(m[1] or 0) + _FRAC.get(m[2] or "", 0)
    return check({"mm": lambda: v, "es": lambda: v + 40, "us": lambda: (_US0 + _US * v) * math.pi, "d": lambda: v * math.pi}[system]())


def table(mm: float) -> dict[str, str]:
    """La misma talla en todos los sistemas, para la ficha."""
    return {k: label(mm, k) for k in SYSTEMS}
