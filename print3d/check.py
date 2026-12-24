"""Avisos antes de imprimir, y arreglar la malla (sin Qt).

    issues = look(pos, tri, printer, material)
    # [{"key", "level": stop | risk | info, "text", "why", "fix", "at": [[x, y, z]…]}], lo más grave primero
    pos, tri, notes = repair(pos, tri)              # cerrarla y volver sus caras hacia fuera; con `one_skin`, además una sola piel

`stop`: así no se puede preparar. `risk`: puede fallar. `info`: para que lo sepas. Los límites son los de las fichas del usuario
(`cards`): sin su dato, ese aviso no se da y se dice qué falta (`skipped`), en lugar de suponer un número.
"""
from __future__ import annotations

import numpy as np

from forms import export as FE
from sculpt import bring as B
from sculpt import mesh as M
from sculpt import remesh as RM
from sculpt.progress import tick

from . import layers as L
from . import orient as O

LEVELS = ("stop", "risk", "info")
SPOTS = 40                                  # sitios que se enseñan de cada aviso
SAMPLES = 25_000


def _mm(v: float) -> str:
    return f"{v:.2f}".rstrip("0").rstrip(".").replace(".", ",")


def _issue(key, level, text, why, fix, at=()) -> dict:
    return {"key": key, "level": level, "text": text, "why": why, "fix": fix, "at": [np.asarray(a, float).tolist() for a in list(at)[:SPOTS]]}


def open_edges(p: np.ndarray, t: np.ndarray) -> np.ndarray:
    """El punto medio de cada lado que no casa con otro."""
    if not len(t):
        return np.zeros((0, 3))
    n = int(t.max()) + 1
    a, b = t.reshape(-1).astype(np.int64), np.roll(t, -1, axis=1).reshape(-1).astype(np.int64)
    k, back = a * n + b, b * n + a
    u, c = np.unique(k, return_counts=True)
    bad = ~np.isin(k, back) | (c[np.searchsorted(u, k)] > 1)
    return (p[a[bad]] + p[b[bad]]) / 2


def cuts(p: np.ndarray, t: np.ndarray) -> np.ndarray:
    """Parejas de caras que se atraviesan. Dos del mismo plano no cuentan: ahí el redondeo ve cruces que no hay."""
    c = M.self_cuts(p, t)
    if not len(c):
        return c
    n = M.face_normals(p, t[c[:, 0]])
    n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-300)
    off = np.abs(np.einsum("ijk,ik->ij", p[t[c[:, 1]]] - p[t[c[:, 0], 0]][:, None], n)).max(axis=1)
    return c[off > 1e-7]


def thin(p: np.ndarray, t: np.ndarray, least: float) -> dict | None:
    """Dónde hay menos de `least` mm de una cara a la de enfrente: {"min", "at", "share"}. Un canto cuenta si tiene menos de 60°."""
    area = RM.surface_area(p, t)
    sf = L.Exact(p, t, max(least / 2, (area / SAMPLES) ** 0.5))
    tri, own = sf.tri, sf.own
    if len(tri) > SAMPLES:
        k = np.random.default_rng(1).choice(len(tri), SAMPLES, replace=False)
        tri, own = tri[k], own[k]
    c, n = tri.mean(axis=1), sf.n[own]
    f, b, _d = sf.at(c - n * least / 2, k=10)
    q = sf.take(sf.p, f, b)
    t_ = np.sum((c - q) * n, axis=1)
    bad = (np.sum(sf.n[f] * n, axis=1) < -0.5) & (t_ > 1e-6) & (t_ < least * 0.995)
    if not bad.any():
        return None
    size = np.linalg.norm(np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]), axis=1)
    order = np.argsort(np.where(bad, t_, np.inf))[:int(bad.sum())]
    return {"min": float(t_[bad].min()), "at": c[order[:SPOTS]], "share": float(size[bad].sum() / size.sum())}


def overhang(p: np.ndarray, t: np.ndarray, degrees: float, floor: float = 0.05) -> tuple[float, np.ndarray]:
    """(mm² que miran hacia abajo más de `degrees` desde la vertical, sus centros). Lo que apoya en la cama no cuenta."""
    n = M.face_normals(p, t)
    size = np.linalg.norm(n, axis=1)
    z = p[t][:, :, 2]
    bad = (-n[:, 2] > np.sin(np.radians(degrees)) * size * (1 + 1e-9)) & (z.max(axis=1) > p[:, 2].min() + floor)
    k = np.nonzero(bad)[0]
    return float(size[k].sum() / 2), p[t[k[np.argsort(-size[k])]]].mean(axis=1)


def base_area(p: np.ndarray, t: np.ndarray, floor: float = 0.05) -> float:
    """mm² que apoyan en la cama."""
    n = M.face_normals(p, t)
    on = (p[t][:, :, 2].max(axis=1) <= p[:, 2].min() + floor) & (n[:, 2] < 0)
    return float(-n[on, 2].sum() / 2)


def look(p: np.ndarray, t: np.ndarray, printer: dict | None = None, material: dict | None = None, detail: float | None = None) -> dict:
    """{"issues", "skipped": [lo que no se ha mirado y por qué], "facts": {size, volume, closed, base, v}}."""
    pr, mt = printer or {}, material or {}
    p = np.asarray(p, float)
    out, skip = [], []
    if not len(t):
        return {"issues": [_issue("empty", "stop", "No tiene nada que imprimir", "La pieza está vacía", "Elige otra pieza")], "skipped": [], "facts": {}}
    size, closed = np.ptp(p, axis=0), M.closed(t)
    resin = pr.get("kind") == "resin"
    tick(0.05)
    if not closed:
        at = open_edges(p, t)
        out.append(_issue("open", "stop", f"La malla está abierta en {len(at)} lados", "No se sabe qué es dentro y qué es fuera", "Pulsa «Arreglar»", at))
    vol = M.volume(p, t) if closed else 0.0
    if closed and vol <= 0:
        out.append(_issue("inside_out", "stop", "La pieza está del revés", "Sus caras miran hacia dentro", "Pulsa «Arreglar»"))
    if size.max() < 1 or size.max() > 2000:
        out.append(_issue("units", "risk", f"Mide {' × '.join(_mm(x) for x in size)} mm", "Puede que las unidades del archivo no fueran esas",
                          "Comprueba las unidades al traerla"))
    if all(pr.get(k) for k in ("x_mm", "y_mm", "z_mm")):
        if not O.fits(size, pr):
            out.append(_issue("fits", "stop", f"No cabe: mide {' × '.join(_mm(x) for x in size)} mm y hay {_mm(pr['x_mm'])} × {_mm(pr['y_mm'])} × {_mm(pr['z_mm'])}",
                              "Se sale de la zona de impresión", "Gírala, pártela o hazla más pequeña"))
    else:
        skip.append("Si cabe: faltan las medidas de la impresora")
    tick(0.15)
    try:
        cross = cuts(p, t)
    except ValueError:
        cross = []
        skip.append("Si se atraviesa a sí misma: tiene demasiados triángulos juntos")
    if len(cross):
        out.append(_issue("cuts", "risk", f"La superficie se atraviesa a sí misma en {len(cross)} sitios", "Cada programa lo resuelve a su manera: puede salir un hueco",
                          "Pulsa «Arreglar» y elige «Una sola piel»", p[t[cross[:SPOTS, 0]]].mean(axis=1)))
    tick(0.35)
    n, lab = M.components(t, len(p))
    if closed and n > 1:
        of = lab[t[:, 0]]
        a, b, c = (p[t[:, k]] - p.mean(axis=0) for k in range(3))
        vols = np.bincount(of, np.einsum("ij,ij->i", a, np.cross(b, c)), n) / 6
        many = int((vols > 0).sum())
        if many > 1:
            out.append(_issue("loose", "info", f"Son {many} cuerpos sueltos", "Si no se tocan, saldrán separados", "Únelos si tenían que ser una sola pieza"))
    least = mt.get("min_wall_mm") or pr.get("min_wall_mm")
    if least and closed:
        if got := thin(p, t, least):
            out.append(_issue("thin", "risk", f"Hay paredes de {_mm(got['min'])} mm; pediste {_mm(least)} como mínimo", "Pueden romperse o no llegar a salir",
                              "Engórdalas en la pieza original", got["at"]))
    elif not least:
        skip.append("Paredes finas: falta la pared mínima en la ficha")
    tick(0.6)
    base = base_area(p, t)
    if closed:
        v = L.pitch(p, detail or max(float(size.max()) / 250, 0.05))
        g = L.look(L.grid(p, t, v))
        if g["islands"]:
            k = sorted(g["islands"], key=lambda i: -i["mm2"])
            out.append(_issue("islands", "risk", f"{len(k)} zonas empiezan en el aire" if len(k) > 1 else "Una zona empieza en el aire",
                              "Sin apoyo se quedan pegadas al fondo de la cuba" if resin else "Sin apoyo, el plástico cae", "Gírala o ponle soportes ahí", [i["at"] for i in k]))
        if g["trapped"]:
            ml = sum(x["mm3"] for x in g["trapped"]) / 1000
            out.append(_issue("trapped", "stop" if resin else "info", f"Tiene un hueco cerrado de {_mm(ml)} cm³" if len(g["trapped"]) == 1 else
                              f"Tiene {len(g['trapped'])} huecos cerrados: {_mm(ml)} cm³", "La resina líquida se queda dentro" if resin else "No se verá, y puede necesitar soportes que no se quitan",
                              "Hazle agujeros de salida" if resin else "Si es a propósito, déjalo", [x["at"] for x in g["trapped"]]))
        if resin and g["cups"]:
            out.append(_issue("cups", "risk", f"Hace ventosa: {_mm(g['cups'][0]['mm2'])} mm² cerrados contra el fondo", "Al subir, tira de la pieza y puede soltarla o romperla",
                              "Gírala o hazle un agujero cerca de la plataforma", [c["at"] for c in g["cups"]]))
        facts = {"v": v}
    else:
        facts = {}
        skip.append("Islas y huecos: hay que cerrar antes la malla")
    limit = pr.get("overhang_deg")
    if not resin:
        if limit is None:
            skip.append("Voladizos: falta el ángulo que aguanta tu impresora")
        else:
            mm2, at = overhang(p, t, limit)
            if mm2 > 1:
                out.append(_issue("overhang", "info", f"{mm2 / 100:.1f} cm² pedirán soportes".replace(".", ","), f"Se inclinan más de {_mm(limit)}° desde la vertical",
                                  "Prueba otra postura", at))
        if base < 0.02 * size[0] * size[1] or size[2] > 8 * max(base, 1e-9) ** 0.5:
            out.append(_issue("base", "risk", f"Apoya poco: {_mm(base)} mm² para {_mm(size[2])} mm de alto", "Puede soltarse o volcar a media impresión",
                              "Túmbala o pide un borde de apoyo en tu programa"))
    tick(1.0)
    out.sort(key=lambda i: LEVELS.index(i["level"]))
    return {"issues": out, "skipped": skip, "facts": {"size": size.tolist(), "volume": vol, "closed": closed, "base": base, "tris": len(t), **facts}}


def repair(p: np.ndarray, t: np.ndarray, one_skin: bool = False, detail: int = B.SHUT) -> tuple[np.ndarray, np.ndarray, list[str]]:
    """La malla cerrada y con las caras hacia fuera. Lo que ya estaba bien no se mueve; lo abierto se rehace, y se dice.

    `one_skin`: además, una sola piel de todo lo que se mete uno en otro. Cambia todos los triángulos: `notes` dice cuánto se ha
    separado de la de antes. `ValueError` si no tiene grosor.
    """
    p, t, _keep = B._sealed(np.asarray(p, float), t)
    notes: list[str] = []
    if not len(t):
        raise ValueError("No tiene ninguna superficie que arreglar")
    m = {"pos": p, "rest": p, "tri": t, "side": np.zeros(len(t), np.uint8), "mask": np.zeros(len(p))}
    if M.closed(t):
        was = m["tri"]
        m = B._outwards(m)
        if m["tri"] is not was:
            notes.append("Había caras del revés: ya miran hacia fuera")
    else:
        m = B._shut(m, "La pieza", notes, detail)
        if m is None:
            raise ValueError("Es una lámina abierta, sin grosor: no se puede imprimir")
    if one_skin and (M.components(m["tri"], len(m["pos"]))[0] > 1 or len(cuts(m["pos"], m["tri"]))):
        m, lost = RM.remesh(m, int(np.clip(len(m["tri"]), 20_000, max(detail, 20_000))))
        notes.append(f"Ahora es una sola piel. Lo que más se ha movido: {_mm(lost)} mm")
    if not FE.check(m["pos"], m["tri"])["closed"]:
        raise ValueError("No se ha podido cerrar")
    return m["pos"], m["tri"], notes
