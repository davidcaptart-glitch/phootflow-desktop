"""Traer un modelo 3D para esculpirlo: STL, OBJ, GLB, 3MF o PLY (sin Qt).

    info = read(ruta)                              # qué trae, cuánto mide y si hay que preguntar las unidades
    choices(info["open"])                          # viene abierto y con mucho detalle: con cuántos triángulos se puede cerrar
    d = objects(info, units="mm", up="Z")          # {"layers": [{"name", "mesh", "color", "tex"}], "notes": […]}
    model.add_models(d)                            # una parte por objeto (`doc.Model`)

- **Unidades:** GLB y 3MF las dicen. Los demás no: `suggest` es solo una propuesta y `objects` sin `units` es un error.
- **Siempre cerrada:** lo que llega cerrado se queda como está, con sus triángulos; lo abierto se remalla, y se dice. Una lámina sin
  grosor no se puede esculpir: se deja fuera, y se dice.
- **Su pintura:** un color, color liso; una textura, la suya; varios materiales, todos en una sola textura.
- El archivo no se toca. Lee `library.models3d`, con sus topes y sin salir de la carpeta del modelo.
"""
from __future__ import annotations

import math
import os

import cv2
import numpy as np

from . import mesh as M
from . import remesh as RM
from .progress import Cancelled, tick
from .volume import MAX_MM

EXTS = (".stl", ".obj", ".glb", ".3mf", ".ply")
Z_UP = (".stl", ".3mf")                     # de impresión 3D: lo de arriba suele ser Z (en 3MF, por norma)
MOST = 2_000_000                            # triángulos
MANY = 60                                   # más objetos que estos llegan unidos en una parte
SHUT = 60_000                               # con cuántos triángulos se cierra cada trozo abierto, si no se pide más
MORE = (SHUT, 250_000, 500_000, 1_000_000)
LOOSE = 20                                  # más trozos abiertos que estos se cierran todos a la vez
SIDE = 4096                                 # px de la textura
PAD = 4
GREY = "#C8C8C8"


def read(path: str) -> dict:
    """{"name", "ext", "scene", "size", "tris", "ask", "suggest", "up", "notes"}. `size`: en mm, o en las unidades del archivo si `ask`."""
    from library import models3d as L3
    from render3d import model_import as MI
    from render3d import scene as SC
    ext = os.path.splitext(path)[1].lower()
    if ext not in EXTS:
        raise ValueError(f"Los archivos {ext or 'sin extensión'} no se pueden traer")
    m, sc = L3.read(path, want_scene=True)
    if sc is None:
        raise ValueError(m["error"] or "No se ha podido leer")
    if (m["tris"] or 0) > MOST:
        raise ValueError(f"Tiene {m['tris']:,} triángulos: como mucho {MOST:,}. Redúcelo antes en su programa".replace(",", "."))
    box = SC.bbox(sc)
    if box is None or not (size := (box[1] - box[0])).max() > 0:
        raise ValueError("No tiene nada que se vea")
    ask = m["units"] != "mm"
    notes = [n for n in m["notes"] if not n.startswith("El archivo no dice sus unidades")]
    if ext == ".ply" and _ply_colours(path):
        notes.append("El color de cada punto del PLY no se trae")
    if m["textures"] and ext == ".3mf":
        notes.append("La textura del 3MF no se trae")
    return {"name": os.path.splitext(os.path.basename(path))[0], "ext": ext, "scene": sc, "size": size.tolist(), "tris": m["tris"], "ask": ask,
            "suggest": MI.suggest_units(float(size.max())) if ask else None, "up": "Z" if ext in Z_UP else "Y", "notes": notes,
            "open": _open(sc) if (m["tris"] or 0) > SHUT else []}


def _open(sc: dict) -> list[int]:
    """Los triángulos de cada trozo abierto que perdería detalle al cerrarse; [] si no hay ninguno."""
    out = []
    for _name, prims in _listed(sc, np.eye(4), "", []):
        pos, tri, _uvc, _mat = _raw(prims)
        if len(tri) > SHUT:
            p, t, _keep = _sealed(pos, tri)
            if len(t) and not M.closed(t):
                out += [len(q["tri"]) for q in _split({"pos": p, "rest": p, "tri": t, "mask": np.zeros(len(p))})[1] if len(q["tri"]) > SHUT]
    return out


def choices(opened: list[int], others: int = 0, free: float | None = None) -> list[dict]:
    """Con cuánto detalle se puede cerrar: [{"detail", "tris", "fits"}], de menos a más. `others`: los triángulos que ya hay. `fits`:
    cabe en la memoria libre (medido: unos 8 KB por triángulo, 4,5 GB como mucho)."""
    free, out = free_ram() if free is None else free, []
    for k in MORE:
        k = min(k, max(opened, default=0))
        n = sum(min(x, k) for x in opened)
        if out and n <= out[-1]["tris"] or n + others > MOST and out:
            break
        out.append({"detail": k, "tris": n, "fits": k <= SHUT or min(400e6 + 8000 * k, 4.5e9) < 0.7 * free})
    return out


def free_ram() -> float:
    """La memoria libre, en bytes; 0 si no se sabe."""
    import ctypes

    class Status(ctypes.Structure):
        _fields_ = [("size", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [(k, ctypes.c_ulonglong) for k in ("all", "free", "pt", "pf", "vt", "vf", "x")]
    s = Status()
    s.size = ctypes.sizeof(s)
    try:
        return float(s.free) if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s)) else 0.0
    except (AttributeError, OSError):
        return 0.0


def _ply_colours(path: str) -> bool:
    with open(path, "rb") as f:
        head = f.read(8192).split(b"end_header")[0]
    return any(line.split()[-1:] in ([b"red"], [b"diffuse_red"]) for line in head.splitlines() if line.startswith(b"property"))


def _listed(sc: dict, base: np.ndarray, title: str, notes: list[str]) -> list[tuple]:
    """[(nombre, [(malla, matriz)])] de lo que se ve; si son muchísimos, uno solo."""
    from render3d import scene as SC
    world, got = SC.world_matrices(sc), []
    for n in SC.visible_nodes(sc):
        me = sc["meshes"].get(n["mesh"])
        if me:
            w = base @ world[n["id"]]
            got.append((n["name"], [(p, w) for p in me["prims"] if len(p["tri"])]))
    got = [g for g in got if g[1]]
    if len(got) > MANY:
        notes.append(f"Trae {len(got)} objetos: llegan unidos en una parte")
        got = [(title, [x for _n, ps in got for x in ps])]
    return got


def objects(info: dict, units: str | None = None, up: str | None = None, detail: int = SHUT, lid=None) -> dict:
    """Los objetos del archivo, en mm, centrados y cada uno con su malla cerrada. `detail`: lo más que tiene cada trozo que se cierra.
    `lid(puntos, triángulos)`: otra manera de cerrar, que se prueba antes; None si con ese trozo no vale."""
    from render3d import model_import as MI
    if info["ask"] and units not in MI.UNITS:
        raise ValueError("Este archivo no dice sus unidades: hay que elegirlas")
    k = MI.UNITS[units] if info["ask"] else 1.0
    base = np.diag([k, k, k, 1.0]) @ (MI.UP_Z if (up or info["up"]) == "Z" else np.eye(4))
    sc, notes = info["scene"], list(info["notes"])
    got = _listed(sc, base, info["name"], notes)
    out = []
    for i, (name, prims) in enumerate(got):
        name = name if len(got) > 1 and name else info["name"]
        tick(i / len(got), name)
        L = _object(sc, name, prims, notes, detail, lid)
        if L:
            out.append(L)
    if not out:
        raise ValueError("; ".join(notes[-3:]) or "No tiene nada que se pueda esculpir")
    pts = np.vstack([L["mesh"]["pos"] for L in out])
    lo, hi = pts.min(axis=0), pts.max(axis=0)
    if (hi - lo).max() > MAX_MM / 2:
        raise ValueError("A ese tamaño mide más de 50 metros: elige otras unidades")
    for L in out:
        L["mesh"]["pos"] = L["mesh"]["pos"] - (lo + hi) / 2
        L["mesh"]["rest"] = L["mesh"]["pos"].copy()
    return {"layers": out, "notes": notes}


# ------------------------------------------------------------------ la malla
def _raw(prims: list) -> tuple:
    """(puntos, triángulos, uv de cada esquina, material de cada uno) de todas las mallas del objeto, juntas."""
    pos, tri, uvc, mat, n = [], [], [], [], 0
    for p, w in prims:
        t = p["tri"][:, ::-1] if np.linalg.det(w[:3, :3]) < 0 else p["tri"]
        pos.append(p["pos"] @ w[:3, :3].T + w[:3, 3])
        tri.append(t + n)
        uvc.append(p["uv"][t] if p.get("uv") is not None and len(p["uv"]) == len(p["pos"]) else np.zeros((len(t), 3, 2)))
        mat += [p["mat"]] * len(t)
        n += len(p["pos"])
    return np.vstack(pos), np.vstack(tri), np.vstack(uvc).astype(float), mat


def _sealed(pos, tri) -> tuple:
    """(puntos, triángulos, cuáles de los de antes), con lo que se toca unido."""
    size = float(np.ptp(pos, axis=0).max())
    for tol in (0.0, 1e-6 * size, 1e-5 * size):            # primero, solo lo que está exactamente en el mismo sitio
        p, t, keep = _weld(pos, tri, tol)
        if len(t) and M.closed(t):
            break
    return p, t, keep


def _object(sc: dict, name: str, prims: list, notes: list[str], detail: int = SHUT, lid=None) -> dict | None:
    pos, tri, uvc, mat = _raw(prims)
    kinds = list(dict.fromkeys(mat))
    of = np.array([kinds.index(m) for m in mat])
    color, tex, uvc = _paint([sc["materials"].get(m) for m in kinds], of, uvc, sc["textures"], notes, name)
    if not float(np.ptp(pos, axis=0).max()) > 0:
        return None
    p, t, keep = _sealed(pos, tri)
    if not len(t):
        return None
    m = {"pos": p, "rest": p, "tri": t, "side": np.zeros(len(t), np.uint8), "mask": np.zeros(len(p)), **({} if uvc is None else {"uvc": uvc[keep]})}
    m = _outwards(m) if M.closed(t) else _shut(m, name, notes, detail, lid)
    return m and {"name": name, "mesh": m, "color": color, "tex": tex}


def _weld(pos, tri, tol: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(puntos, triángulos, cuáles de los de antes): une lo que está en el mismo sitio y quita lo que se queda sin superficie."""
    key = np.round(pos / tol) if tol else pos + 0.0        # -0.0 y 0.0 son el mismo sitio
    _u, first, inv = np.unique(key, axis=0, return_index=True, return_inverse=True)
    t = inv.reshape(-1)[tri]
    keep = np.nonzero((t[:, 0] != t[:, 1]) & (t[:, 1] != t[:, 2]) & (t[:, 2] != t[:, 0]))[0]
    if len(keep):
        _u, one = np.unique(np.sort(t[keep], axis=1), axis=0, return_index=True)
        if len(one) < len(keep):                           # el mismo triángulo dos veces: una (o ninguna, si son las dos caras)
            keep = keep[np.sort(one)]
    ids, t = np.unique(t[keep], return_inverse=True)
    return pos[first][ids], t.reshape(-1, 3), keep


def _outwards(m: dict) -> dict:
    """Con las caras hacia fuera: cada trozo suelto del revés se le da la vuelta, salvo los huecos de dentro de otro."""
    p, t = m["pos"], m["tri"]
    n, lab = M.components(t, len(p))
    of = lab[t[:, 0]]
    a, b, c = (p[t[:, k]] - p.mean(axis=0) for k in range(3))
    vol = np.bincount(of, np.einsum("ij,ij->i", a, np.cross(b, c)), n)
    flip = np.full(n, vol.sum() < 0)
    vol = np.where(flip, -vol, vol)
    if (vol < 0).any() and n <= 2000:
        lo, hi = np.full((n, 3), np.inf), np.full((n, 3), -np.inf)
        np.minimum.at(lo, lab, p)
        np.maximum.at(hi, lab, p)
        for i in np.nonzero(vol < 0)[0]:
            if not ((vol > -vol[i]) & (lo <= lo[i]).all(axis=1) & (hi >= hi[i]).all(axis=1)).any():
                flip[i] = ~flip[i]
    turn = flip[of]
    if not turn.any():
        return m
    out = {**m, "tri": np.where(turn[:, None], t[:, ::-1], t)}
    if "uvc" in m:
        out["uvc"] = np.where(turn[:, None, None], m["uvc"][:, ::-1], m["uvc"])
    return out


def _take(m: dict, f: np.ndarray) -> dict:
    ids, t = np.unique(m["tri"][f], return_inverse=True)
    return {**{k: m[k][ids] for k in ("pos", "rest", "mask")}, **{k: m[k][f] for k in ("side", "uvc") if k in m}, "tri": t.reshape(-1, 3)}


def _join(ms: list[dict]) -> dict:
    at = np.cumsum([0, *(len(m["pos"]) for m in ms)])
    return {**{k: np.concatenate([m[k] for m in ms]) for k in ms[0] if k != "tri"}, "tri": np.vstack([m["tri"] + a for m, a in zip(ms, at)])}


def _split(m: dict) -> tuple[list[dict], list[dict]]:
    """(los trozos cerrados, los abiertos) de una malla."""
    n, lab = M.components(m["tri"], len(m["pos"]))
    of = lab[m["tri"][:, 0]]
    order = np.argsort(of, kind="stable")
    pieces = [_take(m, f) for f in np.split(order, np.cumsum(np.bincount(of, minlength=n))[:-1])] if n <= 2000 else [m]
    good = [_outwards(q) for q in pieces if M.closed(q["tri"])]
    bad = [q for q in pieces if not M.closed(q["tri"])]
    if len(bad) > LOOSE:
        good, bad = [], [m]
    return good, bad


def _shut(m: dict, name: str, notes: list[str], detail: int = SHUT, lid=None) -> dict | None:
    """Una malla con agujeros, cerrada: lo que ya lo estaba se queda igual y lo abierto se remalla."""
    good, bad = _split(m)
    if lid is not None:
        m, left = {k: v for k, v in m.items() if k != "uvc"}, []
        good = [{k: v for k, v in q.items() if k != "uvc"} for q in good]
        for q in bad:
            got = lid(q["pos"], q["tri"])
            if got is None:
                left.append(q)
            else:
                p, t = got
                good.append(_outwards({"pos": p, "rest": p, "tri": t, "side": np.zeros(len(t), np.uint8), "mask": np.zeros(len(p))}))
        if len(left) < len(bad):
            notes.append(f"A «{name}» le faltaban caras planas: se han puesto, y lo demás no se ha movido")
        bad = left
        if not bad:
            return _join(good)
    size, lost, off, had, has = float(np.ptp(m["pos"], axis=0).max()), 0, 0.0, 0, 0
    for q in bad:
        big = float(np.ptp(q["pos"], axis=0).max())
        want = int(np.clip(len(q["tri"]), 3_000 if big > 0.2 * size else 600, max(SHUT, detail)))
        try:
            r, d = RM.remesh(q, want, wound=False)
            if not M.closed(r["tri"]):
                raise ValueError
        except Cancelled:
            raise
        except ValueError:
            lost += 1
            continue
        good.append({k: r[k] for k in m if k in r})
        off = max(off, d)
        had, has = had + len(q["tri"]), has + len(r["tri"])
    if not good:
        notes.append(f"«{name}» es una lámina abierta, sin grosor: no se puede esculpir")
        return None
    text = f"«{name}» venía abierta: se ha cerrado con triángulos nuevos" if len(bad) > lost else ""
    if has < 0.98 * had:
        text += ", de " + f"{had:,} a {has:,}".replace(",", ".")
    if lost:
        text += (", y " if text else f"De «{name}», ") + (f"{lost} láminas sin grosor se han quedado fuera" if lost > 1 else "una lámina sin grosor se ha quedado fuera")
    if off > 0.03 * size:
        text += ". Algo muy fino o hueco ha cambiado: compárala con la original"
    notes.append(text)
    return _join(good)


# ------------------------------------------------------------------ la pintura
def _pixels(t: dict | None) -> np.ndarray | None:
    from library.models3d import _img_size
    if not t:
        return None
    wh = _img_size(t["data"])
    if wh and wh[0] * wh[1] > 1 << 28:
        return None
    im = cv2.imdecode(np.frombuffer(t["data"], np.uint8), cv2.IMREAD_COLOR)
    return im if im is None or max(im.shape) <= SIDE else _fit(im, SIDE / max(im.shape))


def _fit(im: np.ndarray, k: float) -> np.ndarray:
    return cv2.resize(im, (max(1, int(im.shape[1] * k)), max(1, int(im.shape[0] * k))), interpolation=cv2.INTER_AREA)


def _bgr(color: str) -> np.ndarray:
    return np.array([int(color[i:i + 2], 16) for i in (5, 3, 1)], np.uint8)


def _paint(mats: list, of: np.ndarray, uvc: np.ndarray, textures: dict, notes: list[str], name: str) -> tuple[str, bytes | None, np.ndarray | None]:
    """(color, PNG o None, uv de cada esquina o None). Con varios materiales, todos en una imagen."""
    from render3d.scene import tex_matrix
    colors = [m["color"] if m else GREY for m in mats]
    ims, uvc = [], uvc.copy()
    for i, m in enumerate(mats):
        tid = m["maps"].get("base") if m else None
        im, f = _pixels(textures.get(tid)) if tid else None, of == i
        if tid and im is None:
            notes.append(f"{name}: una textura no se puede leer; queda en color liso")
        if im is not None:
            u = uvc[f] @ tex_matrix(m["tex"]).T + np.asarray(m["tex"]["offset"], float)
            u = np.where(np.isfinite(u), u, 0.0)
            if u.min() < -1e-3 or u.max() > 1 + 1e-3:      # se repite: cada triángulo, a la primera copia, y las que hagan falta
                u -= np.floor(u.min(axis=1, keepdims=True) + 1e-6)
                many = np.clip(np.ceil(u.reshape(-1, 2).max(axis=0) - 1e-3), 1, 8).astype(int)
                if u.max() > 8.001:
                    notes.append(f"{name}: una textura que se repite muchas veces se ve recortada")
                if (big := max(im.shape[1] * many[0], im.shape[0] * many[1])) > SIDE:
                    im = _fit(im, SIDE / big)
                im = np.tile(im, (many[1], many[0], 1))
                u /= many
            uvc[f] = np.clip(u, 0, 1)
            if colors[i] != "#FFFFFF":                     # el color del material tiñe la textura, en luz
                k = (_bgr(colors[i]) / 255.0) ** 2.2
                lut = np.clip(np.round((np.linspace(0, 1, 256)[:, None] ** 2.2 * k) ** (1 / 2.2) * 255), 0, 255).astype(np.uint8)
                im = cv2.LUT(im, lut[:, None, :])
        ims.append(im)
    if all(im is None for im in ims) and len(set(colors)) == 1:
        return colors[0], None, None
    area = np.bincount(of, minlength=len(mats))
    main = colors[int(area.argmax())] if ims[int(area.argmax())] is None else "#%02X%02X%02X" % tuple(
        ims[int(area.argmax())].reshape(-1, 3).mean(axis=0).round().astype(int)[::-1])
    if len(mats) == 1:
        return main, _png(ims[0]), uvc
    flat = [im is None for im in ims]
    ims = [np.full((8, 8, 3), _bgr(c), np.uint8) if im is None else im for im, c in zip(ims, colors)]
    while True:
        spots, w, h = _shelves([im.shape[:2] for im in ims])
        if max(w, h) <= SIDE:
            break
        ims = [im if e else _fit(im, 0.85) for im, e in zip(ims, flat)]
        if all(e or max(im.shape) < 16 for im, e in zip(ims, flat)):
            raise ValueError(f"«{name}» tiene demasiados materiales")
    page = np.zeros((h, w, 3), np.uint8)
    for i, (im, (x, y)) in enumerate(zip(ims, spots)):
        a, b = im.shape[:2]
        page[y:y + a + 2 * PAD, x:x + b + 2 * PAD] = cv2.copyMakeBorder(im, PAD, PAD, PAD, PAD, cv2.BORDER_REPLICATE)
        f = of == i
        u = np.full((int(f.sum()), 3, 2), 0.5) if flat[i] else uvc[f]
        uvc[f] = (u * [b, a] + [x + PAD, y + PAD]) / [w, h]
    return main, _png(page), uvc


def _shelves(sizes: list, pad: int = PAD) -> tuple[list, int, int]:
    """Dónde va cada imagen (alto, ancho) en una página, en filas de más alta a más baja."""
    s = [(a + 2 * pad, b + 2 * pad) for a, b in sizes]
    wide = max(max(b for _a, b in s), int(math.sqrt(sum(a * b for a, b in s))))
    out, x, y, row = [None] * len(s), 0, 0, 0
    for i in sorted(range(len(s)), key=lambda i: -s[i][0]):
        a, b = s[i]
        if x + b > wide:
            x, y, row = 0, y + row, 0
        out[i] = (x, y)
        x, row = x + b, max(row, a)
    return out, wide, y + row


def _png(im: np.ndarray) -> bytes:
    return cv2.imencode(".png", im, [cv2.IMWRITE_PNG_COMPRESSION, 4])[1].tobytes()
