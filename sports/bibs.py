"""Dorsales de SPORTS STUDIO (sin Qt): lee el número de cada persona con el proveedor de `ai_core.ocr` y lo cruza
con la plantilla del evento. Nunca confirma: dos equipos pueden tener el mismo dorsal y el número puede estar tapado
o mal leído, así que solo **sugiere** (`sports.assign`, origen «bib»).
"""
from __future__ import annotations

import cv2
import numpy as np

import ai_core.ocr as OCR

MIN_CONF = 0.5
MAX_LEN = 5             # 1–3 en equipos; hasta 5 en carreras populares


def bib_box(box) -> tuple[float, float, float, float]:
    """Zona del dorsal: pecho o espalda y algo de la cintura (en carreras va más abajo)."""
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    return x0 + 0.12 * w, y0 + 0.14 * h, x1 - 0.12 * w, y0 + 0.62 * h


def crop(rgb01: np.ndarray, box, min_h: int = 160) -> np.ndarray | None:
    hgt, wid = rgb01.shape[:2]
    x0, y0, x1, y1 = bib_box(box)
    c = rgb01[max(0, int(y0 * hgt)):min(hgt, int(y1 * hgt)), max(0, int(x0 * wid)):min(wid, int(x1 * wid))]
    if c.shape[0] < 16 or c.shape[1] < 12:
        return None
    if c.shape[0] < min_h:
        s = min_h / c.shape[0]
        c = cv2.resize(c, (int(c.shape[1] * s), min_h), interpolation=cv2.INTER_CUBIC)
    return np.ascontiguousarray(c, np.float32)


def read_person(rgb01: np.ndarray, box, reader) -> list[tuple[str, float]]:
    """[(número, confianza)] leídos en el torso de una persona, el más fiable primero."""
    c = crop(rgb01, box)
    if c is None or reader is None:
        return []
    out = {}
    try:
        found = reader.read(c)
    except Exception:
        return []
    for text, conf, _ in found:
        n = OCR.digits(text).lstrip("0") or ("0" if OCR.digits(text) else "")
        if n and len(n) <= MAX_LEN and float(conf) >= MIN_CONF:
            out[n] = max(out.get(n, 0.0), float(conf))
    return sorted(out.items(), key=lambda kv: -kv[1])


def candidates(athletes: list[dict], number: str, team: str = "") -> list[dict]:
    """Deportistas activos con ese dorsal (de `team` si se sabe por la equipación)."""
    rows = [a for a in athletes if a["active"] and (a["number"].lstrip("0") or a["number"]) == number]
    if team:
        own = [a for a in rows if team in a["teams"]]
        if own:
            return own
    return rows
