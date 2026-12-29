"""PORTRAIT STUDIO, luz y fondo (sin Qt).

**Analizador de luz** (`analyze_face`, `analyze_photo`): con la malla de la cara de MediaPipe (`masks.face_points`)
y la luminancia de la foto, sin modelo nuevo ni nada generativo, mide:
- de qué lado y a qué altura viene la luz principal (plano ajustado a la luz de la cara en sus propios ejes);
- la relación luz/sombra entre las dos mitades de la cara (1:N y en pasos);
- el patrón: Rembrandt (triángulo de luz en la mejilla de sombra), loop (sombra de la nariz hacia un lado),
  butterfly (sombra bajo la nariz, centrada), split (media cara a oscuras) o plana; y si es luz ancha o corta
  según hacia dónde gira la cara;
- los reflejos en los ojos (catchlights): cuántos, a qué hora del reloj y su forma, que dice qué modificador fue;
- luz de recorte (rim) en el contorno de la cara y si la cara está a contraluz.
Cada dato va con su explicación; el resultado es una lectura, no una orden.

**Corrección** como capas de EDITS marcadas `portrait_studio` (las quita `remove_photo` sin tocar lo demás):
- «Rellenar sombras» (`fill`): un «Volver a iluminar» desde el lado de la sombra, con máscara de la persona. Es un
  **ajuste fotográfico**: levanta la luz que ya hay.
- «Luz de recorte» (`rim`): un foco estrecho detrás del lado en sombra. Es una **simulación**: añade luz que no
  había, y así se rotula.
- «Fondo de estudio» (`backdrop`): capa Fondo en modo `replace` con `backdrops.py` y sombra de contacto.
Todo reversible: cada función devuelve el documento de Edits anterior para `portrait.retouch.undo`.
"""
from __future__ import annotations

import copy
import math

import numpy as np

import portrait.retouch as RTC
from textos import claro, coma

MARK = RTC.MARK
LIGHT_MARKS = {"fill": "Rellenar sombras", "rim": "Luz de recorte", "backdrop": "Fondo de estudio"}
KIND_LABEL = {"fill": "Ajuste fotográfico", "rim": "Simulación", "backdrop": "Simulación"}
PATTERNS = {"rembrandt": "Rembrandt", "loop": "Loop", "butterfly": "Butterfly (Paramount)", "split": "Split",
            "clamshell": "Clamshell", "flat": "Plana (frontal)", "backlight": "Contraluz"}
SHAPES = {"round": ("redonda", "paraguas, octa o plato de belleza"),
          "rect": ("rectangular", "softbox o ventana"),
          "long": ("alargada", "stripbox o ventana alta")}
FLAT_STOPS = 0.5          # por debajo, la cara está iluminada casi igual por los dos lados
SPLIT_STOPS = 2.0         # por encima (1:4) y sin triángulo, media cara a oscuras
MIN_IRIS_PX = 4.0         # radio del iris por debajo del cual no se buscan reflejos
FACE_OVAL = [10, 338, 297, 332, 284, 251, 389, 356, 454, 323, 361, 288, 397, 365, 379, 378, 400, 377, 152, 148,
             176, 149, 150, 136, 172, 58, 132, 93, 234, 127, 162, 21, 54, 103, 67, 109]
IRIS = ((468, (469, 470, 471, 472)), (473, (474, 475, 476, 477)))   # centro y contorno, ojo derecho e izquierdo


def _lum_lin(img: np.ndarray) -> np.ndarray:
    x = np.clip(np.asarray(img[..., :3], np.float32), 0, 1)
    lin = np.where(x <= 0.04045, x / 12.92, ((x + 0.055) / 1.055) ** 2.4)
    return lin[..., 0] * 0.2126 + lin[..., 1] * 0.7152 + lin[..., 2] * 0.0722


def _luma(img: np.ndarray) -> np.ndarray:
    x = np.clip(np.asarray(img[..., :3], np.float32), 0, 1)
    return x[..., 0] * 0.2126 + x[..., 1] * 0.7152 + x[..., 2] * 0.0722


def axes(pts: np.ndarray) -> dict:
    """Ejes de la cara (como `masks.face_axes`, sin importar MediaPipe): `E` centro de los ojos, `u` hacia el ojo
    263 (derecha de la foto en una cara de frente), `v` hacia la barbilla, `fw` ancho, `d` ojos-boca."""
    E = (pts[33] + pts[263]) / 2
    M = (pts[61] + pts[291]) / 2
    u = pts[263] - pts[33]
    u = u / (np.linalg.norm(u) + 1e-6)
    v = np.array([-u[1], u[0]], np.float32)
    if np.dot(M - E, v) < 0:
        v = -v
    return {"E": E, "M": M, "u": u, "v": v, "fw": float(np.linalg.norm(pts[454] - pts[234])) + 1e-6,
            "d": float(np.linalg.norm(M - E)) + 1e-6}


def _face_coords(shape, ax) -> tuple[np.ndarray, np.ndarray]:
    h, w = shape[:2]
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    dx, dy = xx - ax["E"][0], yy - ax["E"][1]
    s = (dx * ax["u"][0] + dy * ax["u"][1]) / ax["fw"]
    t = (dx * ax["v"][0] + dy * ax["v"][1]) / ax["d"]
    return s, t


def _disc(s, t, ax, s0, t0, r) -> np.ndarray:
    """Disco de radio `r` (en anchos de cara) en el punto (s0, t0) de la cara."""
    ds = (s - s0) * ax["fw"]
    dt = (t - t0) * ax["d"]
    return ds * ds + dt * dt <= (r * ax["fw"]) ** 2


def _med(y, m) -> float:
    v = y[m]
    return float(np.median(v)) if v.size >= 6 else float("nan")


def catchlights(img: np.ndarray, pts: np.ndarray, ax: dict | None = None) -> dict:
    """Reflejos de la luz en los iris: por ojo, [{clock, shape, size}] y un resumen con el modificador probable."""
    import cv2
    ax = ax or axes(pts)
    Y = _luma(img)
    h, w = Y.shape
    out = {"eyes": [], "too_small": False}
    for c_idx, ring in IRIS:
        if len(pts) <= max(ring):
            out["too_small"] = True
            continue
        c = pts[c_idx]
        r = float(np.mean([np.linalg.norm(pts[i] - c) for i in ring]))
        if r < MIN_IRIS_PX:
            out["too_small"] = True
            continue
        R = int(math.ceil(r * 1.2)) + 1
        x0, y0 = int(max(0, c[0] - R)), int(max(0, c[1] - R))
        x1, y1 = int(min(w, c[0] + R + 1)), int(min(h, c[1] + R + 1))
        if x1 - x0 < 3 or y1 - y0 < 3:
            continue
        crop = Y[y0:y1, x0:x1]
        yy, xx = np.mgrid[y0:y1, x0:x1].astype(np.float32)
        inside = (xx - c[0]) ** 2 + (yy - c[1]) ** 2 <= (r * 0.92) ** 2   # solo el iris: el blanco del ojo brilla
        med = float(np.median(crop[inside]))
        thr = max(0.6, med + 0.55 * (1 - med))
        mask = ((crop > thr) & inside).astype(np.uint8)
        n, lab, stats, cent = cv2.connectedComponentsWithStats(mask, 8)
        found = []
        for i in range(1, n):
            area = int(stats[i, cv2.CC_STAT_AREA])
            if area < max(2, int(0.004 * math.pi * r * r)):
                continue
            cx, cy = cent[i][0] + x0 - c[0], cent[i][1] + y0 - c[1]
            dx, dy = cx * ax["u"][0] + cy * ax["u"][1], cx * ax["v"][0] + cy * ax["v"][1]
            clock = round((math.degrees(math.atan2(dx, -dy)) % 360) / 30) % 12 or 12
            ys, xs = np.nonzero(lab == i)
            rect = cv2.minAreaRect(np.stack([xs, ys], 1).astype(np.float32))
            a, b = max(rect[1]), max(1.0, min(rect[1]))
            aspect = a / b
            fill = area / max(1.0, rect[1][0] * rect[1][1])
            shape = "long" if aspect > 2.2 else ("rect" if fill > 0.82 and area >= 20 else "round")
            centered = math.hypot(dx, dy) < 0.25 * r
            found.append({"clock": 12 if centered else clock, "shape": shape, "size": round(math.sqrt(area) / r, 2),
                          "centered": centered})
        out["eyes"].append(found)
    lights = max((len(e) for e in out["eyes"]), default=0)
    out["count"] = lights
    flat = [c for e in out["eyes"] for c in e]
    if flat:
        big = max(flat, key=lambda c: c["size"])
        out["main"] = big
        out["modifier"] = SHAPES[big["shape"]][1]
        hours = {c["clock"] for c in flat}
        out["clamshell"] = bool(hours & {10, 11, 12, 1, 2}) and bool(hours & {4, 5, 6, 7, 8}) and lights >= 2
    return out


def analyze_face(img: np.ndarray, pts: np.ndarray) -> dict:
    """Lectura de la luz de una cara (`img` sRGB 0..1, `pts` malla de 478 puntos en píxeles de `img`)."""
    import cv2
    pts = np.asarray(pts, np.float32)
    ax = axes(pts)
    h, w = img.shape[:2]
    oval = np.zeros((h, w), np.uint8)
    cv2.fillPoly(oval, [np.round(pts[FACE_OVAL]).astype(np.int32)], 1)
    face = oval.astype(bool)
    Yl = _lum_lin(img)
    s, t = _face_coords(img.shape, ax)
    res = {"face_px": round(ax["fw"]), "explain": [], "confidence": 0.0}
    if face.sum() < 200 or ax["fw"] < 40:
        res.update(pattern="", side="", height="", ratio=None, stops=None,
                   catchlights=catchlights(img, pts, ax), rim=[], backlit=False)
        res["explain"].append("La cara es demasiado pequeña en la foto para leer la luz con fiabilidad.")
        return res
    sel = face & (t > -0.9) & (t < 1.6)
    # dirección: plano L = a + b·s + c·t en escala logarítmica (la luz que cae sobre la cara)
    L = np.log2(np.maximum(Yl[sel], 1e-4))
    A = np.stack([np.ones_like(L), s[sel], t[sel]], 1)
    coef, *_ = np.linalg.lstsq(A, L, rcond=None)
    c = float(coef[2])           # < 0: más luz arriba
    left = _med(Yl, sel & (s < -0.05))
    right = _med(Yl, sel & (s > 0.05))
    hi, lo = max(left, right), max(min(left, right), 1e-4)
    ratio = hi / lo
    stops = math.log2(ratio)
    lit_pos = right >= left            # lado iluminado: +u (s > 0) o −u
    ux = float(ax["u"][0])
    lit_img_right = lit_pos if ux >= 0 else not lit_pos
    side = "center" if stops < FLAT_STOPS * 0.6 else ("right" if lit_img_right else "left")
    height = "high" if c < -0.25 else ("low" if c > 0.25 else "eye")
    sg = 1 if lit_pos else -1          # signo de s del lado iluminado; la sombra está en −sg
    # triángulo de Rembrandt: luz bajo el ojo en la mejilla de sombra, rodeada de sombra
    tri = _med(Yl, _disc(s, t, ax, -sg * 0.2, 0.45, 0.06) & face)
    dark = _med(Yl, _disc(s, t, ax, -sg * 0.36, 0.7, 0.07) & face)
    tri_ratio = tri / max(dark, 1e-4) if not (math.isnan(tri) or math.isnan(dark)) else 1.0
    triangle = stops >= FLAT_STOPS and tri_ratio > 1.45
    # sombra de la nariz: bajo la punta y a cada lado
    under = _med(Yl, _disc(s, t, ax, 0, 0.82, 0.04) & face)
    cheeks = np.nanmean([_med(Yl, _disc(s, t, ax, x, 0.55, 0.07) & face) for x in (-0.25, 0.25)])
    nose_shadow = (not math.isnan(under)) and under < 0.72 * cheeks
    nose_side_dark = _med(Yl, _disc(s, t, ax, -sg * 0.11, 0.62, 0.035) & face)
    nose_side_lit = _med(Yl, _disc(s, t, ax, sg * 0.11, 0.62, 0.035) & face)
    loop_shadow = (not math.isnan(nose_side_dark)) and nose_side_dark < 0.7 * nose_side_lit
    cl = catchlights(img, pts, ax)
    # contraluz y recorte: borde de la cara frente a su interior, y la cara frente al resto de la foto
    dist = cv2.distanceTransform(oval, cv2.DIST_L2, 3)
    border = face & (dist < 0.05 * ax["fw"])
    inner = face & (dist >= 0.07 * ax["fw"]) & (dist < 0.16 * ax["fw"])
    rim = []
    for nm, m in (("left", s * (1 if ux >= 0 else -1) < -0.2), ("right", s * (1 if ux >= 0 else -1) > 0.2)):
        bo, inn = _med(Yl, border & m), _med(Yl, inner & m)
        if not (math.isnan(bo) or math.isnan(inn)) and bo > 1.6 * inn and bo > 0.25:
            rim.append(nm)
    face_med = float(np.median(Yl[face]))
    around = _med(Yl, ~face & (np.abs(s) < 1.6) & (t > -2.0) & (t < 2.5))
    backlit = (not math.isnan(around)) and around > 3.0 * face_med
    if backlit:
        pattern = "backlight"
    elif stops < FLAT_STOPS:
        pattern = "clamshell" if cl.get("clamshell") else ("butterfly" if nose_shadow and height == "high"
                                                           else "flat")
    elif triangle:
        pattern = "rembrandt"
    elif stops >= SPLIT_STOPS:
        pattern = "split"
    elif loop_shadow or stops >= FLAT_STOPS:
        pattern = "loop"
    else:
        pattern = "flat"
    # luz ancha o corta: la nariz apunta al lado lejano; el lado cercano (más ancho en la foto) es el «ancho»
    turn = float(np.dot(pts[1] - ax["E"], ax["u"])) / ax["fw"]
    broad = ""
    if abs(turn) > 0.06 and side != "center":
        near_pos = turn < 0
        broad = "broad" if near_pos == lit_pos else "short"
    conf = {"rembrandt": min(1.0, (tri_ratio - 1.2) / 1.0), "split": min(1.0, (stops - 1.5) / 1.5),
            "loop": 0.55 + (0.2 if loop_shadow else 0), "flat": min(1.0, 0.4 + (FLAT_STOPS - stops)),
            "butterfly": 0.6, "clamshell": 0.7, "backlight": 0.7}.get(pattern, 0.4)
    side_txt = {"left": "la izquierda de la foto", "right": "la derecha de la foto", "center": "delante"}[side]
    ex = [f"Luz principal desde {side_txt}, "
          f"{ {'high': 'por encima de los ojos', 'eye': 'a la altura de los ojos', 'low': 'desde abajo'}[height]}.",
          f"Relación luz/sombra 1:{coma(ratio):.1f} ({coma(stops):.1f} pasos)."]
    why = {"rembrandt": "Hay un triángulo de luz bajo el ojo en la mejilla en sombra.",
           "loop": "La sombra de la nariz cae hacia un lado sin cerrarse con la de la mejilla.",
           "butterfly": "Sombra centrada bajo la nariz y luz alta y de frente.",
           "split": "La mitad de la cara queda en sombra sin triángulo en la mejilla.",
           "clamshell": "Luz alta de frente con relleno de abajo: dos reflejos en cada ojo, arriba y abajo.",
           "flat": "Las dos mitades de la cara reciben casi la misma luz.",
           "backlight": "Lo que rodea la cara está mucho más iluminado que la cara."}[pattern]
    ex.append(why)
    if broad:
        ex.append("Luz ancha (broad): ilumina el lado de la cara que da a la cámara." if broad == "broad" else
                  "Luz corta (short): ilumina el lado de la cara que se aleja de la cámara.")
    if cl.get("too_small") and not cl["count"]:
        ex.append("Los ojos son demasiado pequeños en la foto para ver los reflejos.")
    elif cl["count"]:
        m = cl["main"]
        pos = "en el centro" if m.get("centered") else f"a las {m['clock']}"
        ex.append(f"{cl['count']} reflejo{'' if cl['count'] == 1 else 's'} por ojo; el principal {pos}, de forma {SHAPES[m['shape']][0]} "
                  f"({cl['modifier']}).")
    else:
        ex.append("No hay reflejos en los ojos: la mirada puede verse apagada.")
    if rim:
        ex.append("Luz de recorte en el contorno: " + " y ".join({"left": "izquierda", "right": "derecha"}[r]
                                                                 for r in rim) + ".")
    res.update(pattern=pattern, side=side, height=height, ratio=round(ratio, 2), stops=round(stops, 2),
               broad=broad, catchlights=cl, rim=rim, backlit=backlit, confidence=round(max(0.2, conf), 2),
               lit_pos=lit_pos, explain=ex, axes={"E": ax["E"].tolist(), "u": ax["u"].tolist(),
                                                   "v": ax["v"].tolist(), "fw": ax["fw"], "d": ax["d"]},
               size=[w, h])
    return res


def compare(res: dict, scheme: str) -> str:
    """¿Encaja lo medido con el esquema planificado? Una frase."""
    import portrait.model as RM
    if not scheme or not res.get("pattern"):
        return ""
    want = RM.LIGHTING.get(scheme, scheme)
    got = res["pattern"]
    same = {"rembrandt": {"rembrandt"}, "loop": {"loop"}, "butterfly": {"butterfly", "clamshell"},
            "clamshell": {"clamshell", "butterfly"}, "split": {"split"}, "backlight": {"backlight"},
            "broad": {res.get("broad") == "broad" and got or "_"}, "short": {res.get("broad") == "short" and got or "_"},
            "rim": {got} if res.get("rim") else set(), "high_key": {"flat", "clamshell", "butterfly"},
            "window": {"loop", "rembrandt", "split"}, "natural": {got}, "multi": {got}}.get(scheme, set())
    if got in same:
        return f"Encaja con lo planificado ({want})."
    return f"Planificado: {want}; en la foto se lee {PATTERNS.get(got, got)}."


# ------------------------------------------------------------------ fotos

def analyze_photo(path: str, max_px: int = 1600, img=None) -> dict:
    """Lee la luz de la cara más grande de la foto (revelada como en Edits). {"faces": n, …analyze_face}."""
    import masks as M
    img = img if img is not None else RTC.base_image(path, max_px)
    faces = M.faces_scaled(img, key=path + "#light", work_px=1024)
    if not faces:
        return {"faces": 0, "pattern": "", "explain": ["No se ha encontrado ninguna cara."], "confidence": 0.0}
    pts = max(faces, key=lambda p: float(np.ptp(p[:, 0])))
    res = analyze_face(img, pts)
    res["faces"] = len(faces)
    return res


def _light_layer(EE, doc, mark: str, p: dict) -> dict:
    lay = EE.add_layer(doc, "adjust", adj="relight")
    lay["p"].update(p)
    lay["mask"] = {"shapes": [{"type": "part", "part": "person", "op": "add"}], "feather": 0.0}
    lay.update(name=f"Portrait · {LIGHT_MARKS[mark]} ({KIND_LABEL[mark]})", **{MARK: mark})
    return lay


def light_params(res: dict, mark: str, amount: float = 50) -> dict:
    """Parámetros de «Volver a iluminar» para rellenar la sombra o poner luz de recorte, sacados de la lectura."""
    ax = res["axes"]
    w, h = res["size"]
    E, u = np.array(ax["E"]), np.array(ax["u"])
    sg = 1 if res.get("lit_pos", True) else -1
    a = max(0.0, min(100.0, float(amount))) / 100.0
    if mark == "fill":
        c = E - u * sg * ax["fw"] * 0.9
        st = res.get("stops") or 1.0
        return {"x": float(np.clip(c[0] / w, 0, 1)), "y": float(np.clip(c[1] / h, 0, 1)), "color": "#fff3e6",
                "intensity": float(np.clip((st - 0.3) * 30, 8, 45) * a * 2), "radius": 40.0, "ambient": 0.0,
                "relief": 20.0}
    c = E - u * sg * ax["fw"] * 0.75 - np.array(ax["v"]) * ax["d"] * 0.4
    return {"x": float(np.clip(c[0] / w, 0, 1)), "y": float(np.clip(c[1] / h, 0, 1)), "color": "#ffffff",
            "intensity": float(60 * a), "radius": 14.0, "ambient": 0.0, "relief": 85.0}


def marks_of(doc: dict | None) -> set:
    return {l.get(MARK) for l in (doc or {}).get("layers", []) if l.get(MARK) in LIGHT_MARKS}


def photo_marks(path: str) -> set:
    return marks_of(RTC._EE().load(RTC._folder(path), path))


def counts(folder: str) -> tuple[int, int]:
    """(fotos con el retoque de Portrait, fotos con su luz o su fondo) en esa carpeta, sin abrir las fotos."""
    import json
    import os
    d = RTC._EE().edits_dir(folder)
    try:
        names = [e.path for e in os.scandir(d) if e.name.endswith(".json") and e.is_file()]
    except OSError:
        return 0, 0
    a = b = 0
    for p in names:
        try:
            with open(p, encoding="utf-8") as f:
                doc = json.load(f)
            a += bool(RTC.level_of(doc))
            b += bool(marks_of(doc))
        except (OSError, ValueError, AttributeError, TypeError):
            continue
    return a, b


def remove_from_doc(doc: dict, marks=None) -> int:
    marks = set(marks or LIGHT_MARKS)
    n = len(doc["layers"])
    doc["layers"] = [l for l in doc["layers"] if l.get(MARK) not in marks]
    return n - len(doc["layers"])


def apply_to_doc(doc: dict, mark: str, res: dict | None = None, amount: float = 50,
                 backdrop: dict | None = None) -> dict:
    """Pone (o cambia) una corrección de Portrait en el documento de Edits."""
    EE = RTC._EE()
    remove_from_doc(doc, {mark})
    if mark in ("fill", "rim"):
        if not res or not res.get("axes"):
            raise ValueError("Sin cara en la foto: no se puede colocar la luz")
        _light_layer(EE, doc, mark, light_params(res, mark, amount))
    elif mark == "backdrop":
        bd = dict(backdrop or {"kind": "paper"})
        lay = EE.add_layer(doc, "background", mode="replace", detect="person",
                           backdrop={k: v for k, v in bd.items() if k not in ("shadow", "match")},
                           shadow=float(bd.get("shadow", 40)), match=float(bd.get("match", 25)))
        lay.update(name=f"Portrait · {LIGHT_MARKS[mark]} ({KIND_LABEL[mark]})", **{MARK: mark})
    else:
        raise ValueError(f"Corrección desconocida: {mark}")
    return doc


def apply_photo(path: str, mark: str, amount: float = 50, backdrop: dict | None = None, deliver: bool = True,
                res: dict | None = None) -> tuple:
    """Pone la corrección en la foto. Devuelve (ruta, documento anterior | None) para `portrait.retouch.undo`."""
    EE = RTC._EE()
    folder = RTC._folder(path)
    before = RTC._snapshot(path)
    doc = EE.load(folder, path) or EE.new_doc()
    if mark in ("fill", "rim") and res is None:
        res = analyze_photo(path)
    apply_to_doc(doc, mark, res, amount, backdrop)
    if deliver:
        doc["_events_override"] = True
    EE.save(folder, path, doc)
    return path, before


def remove_photo(path: str, marks=None) -> tuple | None:
    EE = RTC._EE()
    folder = RTC._folder(path)
    doc = EE.load(folder, path)
    if not doc or not remove_from_doc(doc, marks):
        return None
    before = RTC._snapshot(path)
    EE.save(folder, path, doc)
    return path, before


def apply_many(paths: list[str], mark: str, amount: float = 50, backdrop: dict | None = None,
               deliver: bool = True, progress=None, cancel=lambda: False) -> tuple[list, list]:
    entries, errors = [], []
    for i, p in enumerate(paths):
        if cancel():
            break
        try:
            entries.append(apply_photo(p, mark, amount, backdrop, deliver))
        except Exception as e:  # una foto sin cara o rota no para el lote
            errors.append((p, claro(e)))
        if progress:
            progress(i + 1, len(paths))
    return entries, errors


def preview(path: str, mark: str, amount: float = 50, backdrop: dict | None = None, max_px: int = 1000,
            res: dict | None = None):
    """(antes, después) sin guardar nada, recortados como en Edits."""
    EE = RTC._EE()
    folder = RTC._folder(path)
    doc = EE.load(folder, path) or EE.new_doc()
    s = EE.base_settings(folder, path, doc)
    base = EE.render_base(path, s, full=False, max_px=max_px)
    key = path + "#portrait-light"
    plain = copy.deepcopy(doc)
    remove_from_doc(plain, {mark})
    before, _ = EE.compose(base, plain, EE.crop_box(s), key)
    if mark in ("fill", "rim") and res is None:
        res = analyze_photo(path, img=base)
    after, _ = EE.compose(base, apply_to_doc(copy.deepcopy(plain), mark, res, amount, backdrop),
                          EE.crop_box(s), key)
    return before, after


def scheme_points(lights: list[dict]) -> list[dict]:
    """Planta del esquema (para dibujarlo): cada luz en coordenadas con el sujeto en (0, 0) y la cámara abajo
    (0, 1); el ángulo es desde la cámara, positivo a la izquierda del sujeto visto desde cámara."""
    out = []
    for lt in lights:
        a = math.radians(float(lt.get("angle", 0) or 0))
        dist = 0.75 if lt.get("role") != "background" else -0.8
        out.append({"x": -math.sin(a) * dist, "y": math.cos(a) * dist, "role": lt.get("role", ""),
                    "modifier": lt.get("modifier", ""), "power": float(lt.get("power", 1) or 1),
                    "height": float(lt.get("height", 0) or 0)})
    return out
