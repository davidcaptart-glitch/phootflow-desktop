"""Colocar partes: mover, girar, escalar, duplicar y copiar al otro lado (sin Qt).

    move(model, "p_brazo", m44)           # lo que ha hecho el asa común (`render3d.gizmo.Drag.delta`)
    ids = twin(model, "p_ojo")            # una copia; con `axis`, su reflejo

Una parte que sale de un dibujo y solo se **desplaza** sigue saliendo de él: se corren su contorno y su adelanto, y si iba posada en otra se
vuelve a posar donde cae. Al girarla o cambiarla de tamaño ya no es la de su dibujo: se queda con su propia malla. Lo esculpido, la máscara
y lo pintado van siempre con ella. Lo que lleva encima (`riders`) la sigue.
"""
from __future__ import annotations

import copy

import numpy as np

from . import doc as D
from . import mesh as M


def riders(doc: dict, pid: str) -> list[str]:
    """Las partes que van apoyadas en esta, y las que van en ellas."""
    out = [pid]
    for p in doc["parts"]:                                # el orden ya va de atrás adelante: la de debajo sale antes
        if p["on"] in out and p["seat"] != "plane" and p["id"] not in out:
            out.append(p["id"])
    return out[1:]


def _shift(p: dict, m: dict, by: np.ndarray) -> dict:
    """Corre todo lo que dice dónde está la parte. Devuelve su malla, corrida igual."""
    x, y = float(by[0]), float(by[1])
    p["rings"] = [[[a + x, b + y] for a, b in r] for r in p["rings"]]
    if p["box"]:
        p["box"] = [p["box"][0] + x, p["box"][1] + y, p["box"][2] + x, p["box"][3] + y]
    if p["mirror"] is not None:
        p["mirror"] += x
    if p.get("link"):
        was = p.get("moved") or [0.0, 0.0]
        p["moved"] = [was[0] + x, was[1] + y]
    return {**m, "pos": m["pos"] + by, "rest": m["rest"] + by, "xy": m["xy"] + by[:2]}


def _with_uv(model, p: dict, m: dict) -> dict:
    """La malla con su dibujo pegado triángulo a triángulo: al girar ya no vale mirarlo de frente."""
    if m.get("uvc") is not None or not p["tex"]:
        return m
    was, p["paint"] = p["paint"], "drawing"
    try:
        return {**m, "uvc": model.uv(p["id"])[m["tri"]]}
    finally:
        p["paint"] = was


def _bake(model, p: dict, m: dict, a: np.ndarray, flip: bool = False) -> None:
    """La malla, con la matriz ya aplicada, como malla propia de la parte."""
    m = _with_uv(model, p, m)
    n = {**m, **{k: m[k] @ a[:3, :3].T + a[:3, 3] for k in ("pos", "rest")}}
    if flip:
        n["tri"] = m["tri"][:, ::-1].copy()
        if m.get("uvc") is not None:
            n["uvc"] = m["uvc"][:, ::-1].copy()
        if m.get("skin") is not None:
            n["skin"] = m["skin"].copy()
            n["skin"].uvc = m["skin"].uvc[:, ::-1].copy()
    own = p["own"] or {"kind": "mesh"}
    if own["kind"] != "mesh":                             # su contorno solo dice dónde está
        p["rings"] = D._frame(np.vstack([n["pos"], n["pos"].min(axis=0) + 0.01]))
    if own["kind"] == "lathe":                            # el perfil ya no manda en ella
        own = {**own, "worked": True}
    model.set_mesh(p["id"], n, D.carried(own, a))


def move(model, pid: str, a, follow: bool = True) -> bool:
    """Aplica la matriz del mundo `a` (4×4) a la parte y a lo que lleva encima. ¿Alguna ha dejado de salir de su dibujo?"""
    a = np.asarray(a, float)
    if np.allclose(a, np.eye(4), atol=1e-9):
        return False
    ids = [pid, *(riders(model.doc, pid) if follow else [])]
    mesh = {i: model.mesh(i) for i in ids}                # todas, antes de tocar ninguna
    only = np.allclose(a[:3, :3], np.eye(3), atol=1e-9)
    baked = False
    for i in ids:
        p, m, by = D.get(model.doc, i), mesh[i], a[:3, 3]
        if only and not p["own"]:
            if i == pid or not model.support(i):          # a lo posado ya lo adelanta la de debajo
                p["depth"] = float(p["depth"] + by[2])
            model._mesh[i] = _shift(p, m, by)             # corrida: al rehacerla, lo esculpido cae en el mismo sitio
        elif only:
            m = _shift(p, m, by)
            p["depth"] = float(p["depth"] + by[2])
            model.set_mesh(i, m, D.carried({**p["own"], **({"worked": True} if p["own"]["kind"] == "lathe" else {})}, a))
        else:
            baked |= not p["own"]
            _bake(model, p, m, a)
    return baked


def twin(model, pid: str, axis: float | None = None, by=None, follow: bool = True) -> list[str]:
    """Una copia de la parte y de lo que lleva encima, corrida `by` mm; con `axis`, su reflejo al otro lado. Devuelve sus ids."""
    ids = [pid, *(riders(model.doc, pid) if follow else [])]
    mesh, new = {i: model.mesh(i) for i in ids}, {i: D.new_id() for i in ids}
    names = {p["name"] for p in model.doc["parts"]}
    a = np.eye(4)
    if axis is not None:
        a[0, 0], a[0, 3] = -1.0, 2 * axis
    for i in ids:
        p = copy.deepcopy(D.get(model.doc, i))
        m = {k: (v.copy() if hasattr(v, "copy") else v) for k, v in mesh[i].items() if k not in ("shape", "saved")}
        n, k = p["name"].rsplit(" · ", 1)[0] if " · copia" in p["name"] else p["name"], 1
        while (name := f"{n} · copia" + (f" {k}" if k > 1 else "")) in names:
            k += 1
        names.add(name)
        p.update(id=new[i], name=name[:200], on=new.get(p["on"], p["on"]))
        if axis is not None and p["mirror"] is None:
            p["link"] = None
        at = model.doc["parts"].index(D.get(model.doc, ids[-1]))
        model.doc["parts"].insert(at + 1 + list(new).index(i), p)
        model._mesh[p["id"]] = m
        if axis is not None:
            _bake(model, p, m, a, True)
            if p["own"]["kind"] == "mesh":                # y si se le quita lo esculpido, vuelve a su lado
                p["rings"] = [[[2 * axis - x, y] for x, y in r[::-1]] for r in p["rings"]]
                if p["box"]:
                    p["box"] = [2 * axis - p["box"][0], p["box"][1], 2 * axis - p["box"][2], p["box"][3]]
    if by is not None and np.any(by):
        a = np.eye(4)
        a[:3, 3] = by
        move(model, new[pid], a, follow)
    return list(new.values())
