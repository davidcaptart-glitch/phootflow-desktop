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
from sculpt.progress import beat, tick

from . import layers as L
from . import orient as O
from .hollow import _hits

LEVELS = ("stop", "risk", "info")
SPOTS = 40                                  # sitios que se enseñan de cada aviso
SAMPLES = 25_000
NEAR = 2.8                                  # a cuántos grosores se busca dónde cabe la bola
CLOSE = 1.5                                  # lo mismo, si sus dos caras van paralelas
RAYS = 60
STEPS = np.array([0.0, 0.2, 0.4, 0.6, 0.8])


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


def _buried(p, t, q: np.ndarray) -> np.ndarray:
    """Qué puntos quedan dentro de la pieza, contando caras hacia arriba (con todo un poco girado: ningún rayo pasa justo por un lado)."""
    a, b = 0.0123, 0.0217
    turn = np.array([[1, 0, a], [0, 1, b], [0, 0, 1.0]])
    c, q = (p @ turn.T)[t], q @ turn.T
    lo, hi = c[:, :, :2].min(axis=1), c[:, :, :2].max(axis=1)
    out = np.zeros(len(q), bool)
    for i, x in enumerate(q):
        k = c[((lo <= x[:2]) & (hi >= x[:2])).all(axis=1)]
        e = [(k[:, (j + 1) % 3, 0] - k[:, j, 0]) * (x[1] - k[:, j, 1]) - (k[:, (j + 1) % 3, 1] - k[:, j, 1]) * (x[0] - k[:, j, 0]) for j in range(3)]
        up, down = (e[0] > 0) & (e[1] > 0) & (e[2] > 0), (e[0] < 0) & (e[1] < 0) & (e[2] < 0)
        z = (e[1] * k[:, 0, 2] + e[2] * k[:, 1, 2] + e[0] * k[:, 2, 2]) / np.where(up | down, e[0] + e[1] + e[2], 1)
        out[i] = (up & (z > x[2])).sum() > (down & (z > x[2])).sum()
    return out


def _edge(sf, x: np.ndarray, least: float, flat: np.ndarray) -> np.ndarray:
    """De cada punto (dentro, en lo fino), si es solo el canto de algo grueso: cerca y sin salir de la pieza cabe una bola de `least`.

    `flat`: sus dos caras van paralelas. Un canto se abre; una varilla o una pared, no: a esas solo se las perdona pegadas a lo grueso
    (el relieve de una letra), no a mitad de camino entre dos cosas gruesas."""
    def deep(q):                                          # mm hasta la superficie; negativo fuera
        f, b, d = sf.at(q, k=6)
        return np.where(np.sum((q - sf.take(sf.p, f, b)) * sf.n[f], axis=1) < 0, d, -d)
    g = np.arange(-9, 10) * least / 3
    ball = np.stack(np.meshgrid(g, g, g, indexing="ij"), axis=-1).reshape(-1, 3)
    ball = ball[np.argsort(np.sum(ball ** 2, axis=1), kind="stable")]
    ball = ball[np.linalg.norm(ball, axis=1) <= NEAR * least * (1 + 1e-9)]
    few = (np.round(ball / (least / 3)).astype(int) % 2 == 0).all(axis=1)
    out = _roomy(deep, x, ball[few], least, flat)
    left = np.nonzero(~out)[0]
    out[left] = _roomy(deep, x[left], ball[~few], least, flat[left])
    return out


def _roomy(deep, x: np.ndarray, ball: np.ndarray, least: float, flat: np.ndarray) -> np.ndarray:
    out, close = np.zeros(len(x), bool), np.linalg.norm(ball, axis=1) <= CLOSE * least
    for s in range(0, len(x), 100):
        beat()
        q = x[s:s + 100, None] + ball[None]
        ok = deep(q.reshape(-1, 3)).reshape(q.shape[:2]) >= least * 0.47
        ok &= close | ~flat[s:s + 100, None]
        # de las que caben, las más cercanas; y el camino hasta ellas, por dentro
        i, j = np.nonzero(ok & (np.cumsum(ok, axis=1) <= 6))
        if len(i):
            way = q[i, j][:, None] * STEPS[:, None] + x[s + i][:, None] * (1 - STEPS[:, None])
            inside = (deep(way.reshape(-1, 3)).reshape(len(i), -1) > 0).all(axis=1)
            out[s + i[inside]] = True
    return out


def thin(p: np.ndarray, t: np.ndarray, least: float) -> dict | None:
    """Dónde hay menos de `least` mm de una cara a la de enfrente: {"min", "at", "share"}.

    El canto vivo de algo grueso no es una pared: solo cuenta donde, alrededor, no cabe por dentro una bola de `least`. Una cuña avisa
    si es tan afilada (menos de unos 20°) que lo fino llega lejos: como una hoja. Una varilla fina avisa.
    """
    area = RM.surface_area(p, t)
    sf = L.Exact(p, t, max(least / 2, (area / SAMPLES) ** 0.5))
    tri, own = sf.tri, sf.own
    if len(tri) > SAMPLES:
        size = np.linalg.norm(np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]), axis=1)
        k = np.random.default_rng(1).choice(len(tri), SAMPLES, replace=False, p=(size + size.mean() * 0.05) / (size + size.mean() * 0.05).sum())
        tri, own = tri[k], own[k]
    c, n = tri.mean(axis=1), sf.n[own]
    f, b, _d = sf.at(c - n * least / 2, k=10)
    q = sf.take(sf.p, f, b)
    w = np.sum((c - q) * n, axis=1)
    bad = np.nonzero((np.sum(sf.n[f] * n, axis=1) < -0.5) & (w > 1e-6) & (w < least * 0.995))[0]
    if not len(bad):
        return None
    # un punto por zona, el más fino
    cell = np.floor(c[bad] / least).astype(np.int64)
    order = np.argsort(w[bad], kind="stable")
    _u, first, inv = np.unique(cell[order], axis=0, return_index=True, return_inverse=True)
    one, zone = bad[order[first]], np.empty(len(bad), np.int64)
    zone[order] = inv.reshape(-1)
    real = np.ones(len(one), bool)
    if M.components(t, len(p))[0] > 1:                    # lo que queda metido en otro cuerpo no es superficie
        eps = least * 0.01
        real &= ~_buried(p, t, c[one] + n[one] * eps) & ~_buried(p, t, q[one] + sf.n[f[one]] * eps)
    face = sf.at(c[one] - n[one] * w[one, None], k=6)[0]     # la de enfrente, derecha: en una varilla de pocas caras, la más cercana es la vecina
    flat = np.sum(sf.n[face] * n[one], axis=1) < -0.97
    real[real] = ~_edge(sf, c[one[real]] - n[one[real]] * w[one[real], None] / 20, least, flat[real])
    bad, one = bad[real[zone]], one[real]
    if not len(bad):
        return None
    size = np.linalg.norm(np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]), axis=1)
    one = one[np.argsort(w[one], kind="stable")]
    # el grosor de verdad, derecho de cara a cara, en los que parecen más finos
    wide = [d[k[0]] for i in one[:RAYS] if len(k := np.nonzero((d := _hits(p, t, c[i], -n[i])[0]) > 1e-6)[0])]
    return {"min": float(min(wide, default=w[one[0]])), "at": c[one[:SPOTS]], "share": float(size[bad].sum() / size.sum())}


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
    base = max(0.0, base_area(p, t))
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


def _loops(t: np.ndarray, n: int) -> list[np.ndarray] | None:
    """Los bordes de los agujeros, en el sentido en que los recorre la cara que falta. None si no son vueltas sueltas y limpias."""
    a, b = t.reshape(-1).astype(np.int64), np.roll(t, -1, axis=1).reshape(-1).astype(np.int64)
    k = a * n + b
    if len(np.unique(k)) != len(k):
        return None                                                 # un lado usado dos veces igual: no es solo un agujero
    lone = ~np.isin(b * n + a, k)
    go = dict(zip(b[lone].tolist(), a[lone].tolist()))
    if len(go) != int(lone.sum()) or len(set(go.values())) != len(go):
        return None
    out = []
    while go:
        first, at = go.popitem()
        ring = [first]
        while at != first:
            ring.append(at)
            at = go.pop(at, None)
            if at is None:
                return None
        out.append(np.array(ring))
    return out


def _one_in_another(p: np.ndarray, rings: list[np.ndarray]) -> bool:
    """¿Hay dos bordes en el mismo plano y con las cajas metidas una en otra?"""
    box = [(p[r].min(axis=0), p[r].max(axis=0)) for r in rings]
    tol = 1e-4 * float(np.ptp(p, axis=0).max())
    for i, (lo, hi) in enumerate(box):
        for j, (a, b) in enumerate(box):
            if i != j and (a >= lo - tol).all() and (b <= hi + tol).all():
                return True
    return False


def _lids(p: np.ndarray, t: np.ndarray) -> tuple[np.ndarray, np.ndarray] | None:
    """Tapa cada agujero plano con una cara plana, sin mover ningún punto. None si alguno no lo es o si así no queda bien cerrada."""
    from signage.mesh3d import triangulate
    rings = _loops(t, len(p))
    if not rings or len(rings) > 200:
        return None
    size, pos, tri = float(np.ptp(p, axis=0).max()), [p], [t]
    n = len(p)
    for ring in rings:
        q = p[ring]
        c = q.mean(axis=0)
        up = np.cross(q - c, np.roll(q, -1, axis=0) - c).sum(axis=0)
        if len(ring) < 3 or np.linalg.norm(up) < 1e-9 * size * size:
            return None
        up /= np.linalg.norm(up)
        if np.abs((q - c) @ up).max() > 1e-4 * size:
            return None                                             # no es plano: la tapa se la inventaría
        x = np.cross(up, np.eye(3)[np.argmin(np.abs(up))])
        x /= np.linalg.norm(x)
        flat = np.stack([(q - c) @ x, (q - c) @ np.cross(up, x)], 1)
        nxt = np.roll(flat, -1, axis=0)
        if (flat[:, 0] * nxt[:, 1] - flat[:, 1] * nxt[:, 0] > 0).all():        # desde el centro se ve todo el borde
            tri.append(np.stack([np.full(len(ring), n), ring, np.roll(ring, -1)], 1))
            pos.append(c[None])
            n += 1
        else:
            ears = triangulate(flat) if len(ring) <= 400 else []
            if len(ears) != len(ring) - 2:
                return None
            tri.append(ring[np.array(ears)])
    q, s = np.vstack(pos), np.vstack(tri)
    if not M.closed(s) or abs(M.volume(q, s)) < 1e-4 * size * float(np.linalg.norm(M.face_normals(q, s), axis=1).sum()) or len(cuts(q, s)):
        return None
    if len(rings) > 1 and _one_in_another(p, rings):
        return None                                                 # la boca de un tubo: dos tapas, una encima de otra
    return q, s


def repair(p: np.ndarray, t: np.ndarray, one_skin: bool = False, detail: int = B.SHUT) -> tuple[np.ndarray, np.ndarray, list[str]]:
    """La malla cerrada y con las caras hacia fuera. Lo que ya estaba bien no se mueve; un agujero plano se
    tapa con su cara; lo demás abierto se rehace, y se dice.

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
        lids = _lids(p, t)
        if lids is not None:
            notes.append("Le faltaban caras planas: se han puesto, y lo demás no se ha movido")
            m = B._outwards({"pos": lids[0], "rest": lids[0], "tri": lids[1], "side": np.zeros(len(lids[1]), np.uint8), "mask": np.zeros(len(lids[0]))})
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
