"""FASHION · un diseño en varios modelos (fase 5 de docs/fashion_arquitectura.md), sin ventanas.

Lleva las capas de arte de una prenda a otras del proyecto (de la camiseta a la sudadera, al polo…) recolocadas en la
pieza equivalente:

- delantero y espalda: misma distancia **al escote** (como `fashion_design.place`), mismo lado del cuerpo;
- mangas: misma distancia a la copa (arriba), centrada igual; manga corta → larga sigue cerca del hombro;
- el resto (capucha, bolsillo, puños, etiqueta…): misma posición relativa en su caja;
- tamaño: el de la impresión se conserva en mm (`scale="keep"`) salvo que no quepa (se reduce a lo que cabe), o
  proporcional al ancho de la pieza (`scale="fit"`);
- ribetes: el mismo borde si la pieza lo tiene.

Lo que no tiene sitio en la otra prenda (capucha en una camiseta, bolsillo que no hay, borde que no existe) se dice y
no se copia. Cada copia recuerda de dónde viene (`L["from"] = {garment, layer}`): aplicar otra vez **sustituye** la
copia (mismo id, sitio en la pila) en lugar de duplicarla, así que sirve para mantener la colección al día. Nunca
toca la prenda de origen.
"""
from __future__ import annotations

import copy
import uuid

import numpy as np

import fashion_design as DZ
import fashion_pattern as P

FIT_MARGIN = 0.9          # una capa no ocupa más de esto del ancho (y del alto) de su pieza
SCALES = ("keep", "fit")


def _box(piece: dict):
    o = np.asarray(P.outline(piece), float)
    return o.min(axis=0), o.max(axis=0)


def _edges(piece: dict) -> set:
    return {n for n, _ in piece.get("edges", [])}


def _target_piece(L: dict, dst: list) -> tuple[dict | None, str]:
    p = DZ._piece(dst, L["piece"])
    if p is None:
        return None, f"esta prenda no tiene «{L['piece']}»"
    if L["type"] == "trim" and L.get("edge") not in _edges(p):
        return None, "esa pieza no tiene ese borde"
    return p, ""


def relocate(L: dict, src: list, dst: list, scale: str = "keep") -> tuple[dict | None, str]:
    """Copia de la capa colocada en la prenda de destino, o (None, motivo)."""
    ps = DZ._piece(src, L["piece"])
    pd, why = _target_piece(L, dst)
    if pd is None or ps is None:
        return None, why or "falta la pieza de origen"
    n = copy.deepcopy(L)
    if L["type"] == "trim":
        return n, ""
    (slo, shi), (dlo, dhi) = _box(ps), _box(pd)
    sw, dw = float(shi[0] - slo[0]), float(dhi[0] - dlo[0])
    sh, dh = float(shi[1] - slo[1]), float(dhi[1] - dlo[1])
    k = dw / max(sw, 1e-6) if scale == "fit" else 1.0
    w = float(L["w"]) * k
    h = DZ.height_mm(L) * k
    fit = min(1.0, FIT_MARGIN * dw / max(w, 1e-6), FIT_MARGIN * dh / max(h, 1e-6))
    w, h = w * fit, h * fit
    scx, dcx = float(slo[0] + shi[0]) / 2, float(dlo[0] + dhi[0]) / 2
    x = dcx + (float(L["x"]) - scx) * (k if scale == "fit" else dw / max(sw, 1e-6))
    if L["piece"] in ("front", "back"):
        y = DZ._neck_y(pd) - (DZ._neck_y(ps) - float(L["y"])) * k
    elif ps.get("draft") == "sleeve":
        y = float(dhi[1]) - (float(shi[1]) - float(L["y"])) * k
    else:
        y = float(dlo[1]) + (float(L["y"]) - float(slo[1])) / max(sh, 1e-6) * dh
    # el centro dentro de la pieza, y lo que cabe sin salirse por arriba ni por abajo
    x = float(np.clip(x, dlo[0] + w / 2, dhi[0] - w / 2)) if w < dw else dcx
    y = float(np.clip(y, dlo[1] + h / 2, dhi[1] - h / 2)) if h < dh else float(dlo[1] + dhi[1]) / 2
    n.update(x=x, y=y, w=w)
    if L["type"] in DZ.VECTOR_KINDS:
        n["h"] = float(L["h"]) * k * fit
    return n, ""


def follow_size(g: dict, old: list, new: list) -> int:
    """Al cambiar de talla (D-353): cada capa conserva su distancia **al cuello** en delantero y espalda (como se mide
    en taller) y a la copa en las mangas, y su distancia en mm al centro de la pieza; el resto, su sitio relativo en la
    pieza. El tamaño de la impresión no cambia y los ribetes siguen su borde. Devuelve cuántas se han movido."""
    moved = 0
    for L in DZ.layers(g):
        if L.get("type") == "trim" or "piece" not in L:
            continue
        ps, pd = DZ._piece(old, L["piece"]), DZ._piece(new, L["piece"])
        if ps is None or pd is None:
            continue
        (slo, shi), (dlo, dhi) = _box(ps), _box(pd)
        x = float(dlo[0] + dhi[0]) / 2 + float(L["x"]) - float(slo[0] + shi[0]) / 2
        if L["piece"] in ("front", "back"):
            y = DZ._neck_y(pd) - (DZ._neck_y(ps) - float(L["y"]))
        elif ps.get("draft") == "sleeve":
            y = float(dhi[1]) - (float(shi[1]) - float(L["y"]))
        else:
            y = float(dlo[1]) + (float(L["y"]) - float(slo[1])) / max(float(shi[1] - slo[1]), 1e-6) * float(dhi[1] - dlo[1])
        x = float(np.clip(x, dlo[0], dhi[0]))                    # el centro, siempre dentro de la pieza
        y = float(np.clip(y, dlo[1], dhi[1]))
        if abs(x - float(L["x"])) > 1e-9 or abs(y - float(L["y"])) > 1e-9:
            L["x"], L["y"] = x, y
            moved += 1
    return moved


def plan(g_src: dict, src: list, g_dst: dict, dst: list, lids=None, scale: str = "keep") -> list[dict]:
    """[{layer: id de origen, name, new: capa colocada o None, why, replaces: id de la copia anterior o None}]."""
    if scale not in SCALES:
        raise ValueError(f"escala desconocida: {scale}")
    want = set(lids) if lids else None
    prev = {(L.get("from") or {}).get("layer"): L["id"] for L in DZ.layers(g_dst)
            if (L.get("from") or {}).get("garment") == g_src["id"]}
    out = []
    for L in DZ.layers(g_src):
        if want is not None and L["id"] not in want:
            continue
        new, why = relocate(L, src, dst, scale)
        out.append({"layer": L["id"], "name": L["name"], "new": new, "why": why, "replaces": prev.get(L["id"])})
    return out


def apply(g_src: dict, src: list, g_dst: dict, dst: list, lids=None, scale: str = "keep") -> dict:
    """Pone las capas en la prenda de destino. {added, updated, skipped: [(nombre, motivo)]}."""
    if g_src is g_dst or g_src["id"] == g_dst["id"]:
        raise ValueError("Elige otra prenda: es la misma.")
    res = {"added": 0, "updated": 0, "skipped": []}
    ls = DZ.layers(g_dst)
    for row in plan(g_src, src, g_dst, dst, lids, scale):
        n = row["new"]
        if n is None:
            res["skipped"].append((row["name"], row["why"]))
            continue
        n["from"] = {"garment": g_src["id"], "layer": row["layer"]}
        old = DZ.find(g_dst, row["replaces"]) if row["replaces"] else None
        if old is not None:
            n["id"] = old["id"]
            n["visible"] = old.get("visible", True)
            n["locked"] = old.get("locked", False)
            ls[ls.index(old)] = n
            res["updated"] += 1
        else:
            n["id"] = uuid.uuid4().hex[:10]
            ls.append(n)
            res["added"] += 1
    return res


def apply_to_many(doc: dict, gid: str, pieces_of, targets=None, lids=None, scale: str = "keep") -> dict:
    """La prenda `gid` a varias (`targets` = ids; None = todas las demás). `pieces_of(prenda)` da sus piezas.
    {id de destino: resultado de `apply`}."""
    gs = {g["id"]: g for g in doc.get("garments", [])}
    src = gs.get(gid)
    if src is None:
        return {}
    ids = [t for t in (targets or gs) if t != gid and t in gs]
    sp = pieces_of(src)
    return {t: apply(src, sp, gs[t], pieces_of(gs[t]), lids, scale) for t in ids}


def copies_of(doc: dict, gid: str, lid: str) -> list[tuple[str, str]]:
    """[(prenda, capa)] de las copias de esa capa en otras prendas."""
    return [(g["id"], L["id"]) for g in doc.get("garments", []) for L in DZ.layers(g)
            if (L.get("from") or {}) == {"garment": gid, "layer": lid}]


def summary(res: dict) -> str:
    """Una línea para la barra de estado con lo que hizo `apply_to_many`."""
    a = sum(r["added"] for r in res.values())
    u = sum(r["updated"] for r in res.values())
    s = sum(len(r["skipped"]) for r in res.values())
    parts = [f"{a} capas nuevas" if a else "", f"{u} al día" if u else "", f"{s} sin sitio" if s else ""]
    return ", ".join(p for p in parts if p) or "Nada que llevar"
