"""SIGNAGE STUDIO · Las propuestas para el cliente, por el camino común de proponer (`collab.proposals`, `proposals_ui`). Sin ventanas.

- Cada propuesta del proyecto es una **rama con nombre** de un archivo del historial, `signage:<proyecto>`: `record` apunta cómo están sus
  láminas ahora. Lo que se envía es una imagen fija de ese momento y, si después se toca la lámina, la elección ya no la aprueba.
- `compose` = lo que ve el cliente de cada una: las cinco vistas, los cuatro lados en plano con sus medidas y el aviso. Nunca es un archivo
  para fabricar, y lo pone en la imagen.
- `SignageProposals.apply_choice`: al confirmar tú la elegida, **esa** propuesta queda aprobada y bloqueada (la bloquea quien abre el
  proyecto, con `chosen`). Sin ningún diseño no se aprueba (D-344).
- `save_pdf` = lo mismo en un PDF para enseñarlo o mandarlo a mano, con la misma comprobación de quién sale en las fotos.
"""
from __future__ import annotations

import hashlib
import json
import os

import graphics_engine as G
from collab import proposals as P
from signage import catalog as C
from signage import mesh3d as M3
from signage import model as SM
from signage import sheet as SH

NO_DESIGN = "«{n}» todavía no tiene ningún diseño puesto: no se puede aprobar."
ROUGH = "Las medidas son orientativas: el vehículo todavía no se ha medido."
MEASURED = "Medidas tomadas en el vehículo. Los colores de la pantalla pueden cambiar un poco al imprimir."
SIDES4 = ("left", "right", "front", "rear")
W = 2048


def key_of(doc: dict) -> str:
    return "signage:" + doc["id"]


def sheets(cfg: str, doc: dict, var: dict) -> dict:
    out = {}
    for f in C.FACES:
        try:
            d = SH.load_face(cfg, doc["id"], var["id"], f)
        except (OSError, ValueError):                     # un archivo dañado: como si esa cara no tuviera nada
            d = None
        if d is not None:
            out[f] = d
    return out


def has_design(cfg: str, doc: dict, var: dict) -> bool:
    return any(SH.art_elements(d) for d in sheets(cfg, doc, var).values())


def why_lost(cfg: str, doc: dict, vs: list[dict]) -> str:
    """"" si están todas las fotos y los logos de esas propuestas; si no, cuáles faltan."""
    names = sorted({os.path.basename(p) for v in vs for d in sheets(cfg, doc, v).values() for p in SH.lost_images(d)})
    if not names:
        return ""
    many = len(names) > 1
    return (f"No se encuentra{'n' if many else ''} " + ", ".join(f"«{n}»" for n in names[:5]) + (f" y {len(names) - 5} más" if len(names) > 5 else "")
            + f": el rótulo saldría sin {'ellas' if many else 'ella'}. Di dónde {'están' if many else 'está'} en Diseño.")


def art_sig(cfg: str, doc: dict, var: dict) -> str:
    """Huella de lo que se ve de una propuesta. De una foto cuenta cuál es, no en qué carpeta está."""
    def slim(x):
        if isinstance(x, dict):
            return {k: os.path.basename(y) if k == "path" and isinstance(y, str) else slim(y) for k, y in x.items()}
        return [slim(y) for y in x] if isinstance(x, list) else x
    got = {f: [d["w"], d["h"], d.get("bg"), slim(SH.art_elements(d))] for f, d in sheets(cfg, doc, var).items()}
    return hashlib.sha256(json.dumps([got, var["base_color"], var["finish"]], sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def seal(cfg: str, doc: dict, var: dict) -> None:
    """Apunta qué dibujo es el que se aprobó."""
    if var.get("approved"):
        var["approved"]["art"] = art_sig(cfg, doc, var)


def unseal_changed(cfg: str, doc: dict) -> list[str]:
    """Quita la aprobación a las propuestas cuyo dibujo ya no es el que se aprobó. Devuelve sus nombres."""
    out = []
    for v in doc["variants"]:
        ap = v.get("approved")
        if ap and ap.get("art") and not SH.damaged(cfg, doc, v) and ap["art"] != art_sig(cfg, doc, v):
            SM.unlock_variant(doc, v["id"])
            out.append(v["name"])
    return out


def why_not_approve(cfg: str, doc: dict, var: dict) -> str:
    """"" si se puede aprobar; si no, por qué (D-344)."""
    if bad := SH.damaged(cfg, doc, var):
        return f"La lámina «{C.FACES[bad[0]]}» está dañada: recupérala en Diseño antes de aprobar."
    return why_lost(cfg, doc, [var]) if has_design(cfg, doc, var) else NO_DESIGN.format(n=var["name"])


def ready(cfg: str, doc: dict) -> list[dict]:
    """Las propuestas marcadas para enseñar que tienen algo que enseñar."""
    return [v for v in doc["variants"] if v["show"] and has_design(cfg, doc, v)]


# ------------------------------------------------------------------ el historial
def state(cfg: str, doc: dict, var: dict) -> dict:
    """Lo que hace que una propuesta sea la que es. El nombre y las notas no cuentan."""
    drop = {"modified", "saved", "thumb"}
    return {"signage": 1, "project": doc["id"], "variant": var["id"], "finish": var["finish"], "color": var["base_color"],
            "vehicle": {k: (doc["vehicle"] or {}).get(k) for k in ("id", "sha256")},
            "sheets": {f: {k: x for k, x in d.items() if k not in drop} for f, d in sheets(cfg, doc, var).items()}}


def record(cfg: str, store, doc: dict, thumbs: dict | None = None) -> tuple[str, dict]:
    """Apunta cómo está cada propuesta con diseño. Devuelve (archivo del historial, {rama: propuesta})."""
    fid = store.file_for(key=key_of(doc), module="signage", name=doc["name"])
    main = store.main_branch(fid)
    if main["head"] is None:
        store.open(fid, {"signage": 1, "project": doc["id"]}, "signage", "Proyecto")
    active, out = store.file(fid)["active"], {}
    try:
        for v in doc["variants"]:
            if not has_design(cfg, doc, v):
                continue
            bid = store.tagged_branch(fid, "variant:" + v["id"], v["name"])
            if store.branch(bid)["name"] != v["name"]:
                store.rename_branch(bid, v["name"])
            store.checkout(fid, bid)
            store.record(fid, state(cfg, doc, v), "Cambiar el rótulo", "signage")
            if (thumbs or {}).get(v["id"]):
                store.set_thumb(store.branch(bid)["head"], thumbs[v["id"]])
            out[bid] = v["id"]
    finally:
        store.checkout(fid, active)
    return fid, out


# ------------------------------------------------------------------ lo que ve el cliente
def _text(p, x, y, w, h, words, px, bold=False, color="#1B2133", align=None) -> None:
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QFont
    f = QFont("Segoe UI")
    f.setPixelSize(px)
    f.setBold(bold)
    p.setFont(f)
    p.setPen(QColor(color))
    p.drawText(QRectF(x, y, w, h), int(align if align is not None else Qt.AlignLeft | Qt.AlignVCenter) | int(Qt.TextWordWrap), words)


def metres(mm: float) -> str:
    return f"{mm / 1000:.2f} m".replace(".", ",")


def flat(v: dict, face: str, sh: dict, color: str, cache, width: int):
    """Un lado en plano con su ancho y su alto (QImage)."""
    from PySide6.QtCore import QLineF, QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen, QPolygonF
    from signage import stage3d as S3
    u0, v0, u1, v1 = (float(x) for x in v["faces"][face]["rect_mm"])
    side, foot = round(width * 0.10), round(width * 0.09)
    k = (width - side) / (u1 - u0)
    w, h = width - side, round((v1 - v0) * k)
    img = QImage(width, h + foot, QImage.Format_ARGB32)
    img.fill(QColor("white"))
    p = QPainter(img)
    p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
    out = QPainterPath()
    out.addPolygon(QPolygonF([QPointF((a - u0) * k, (v1 - b) * k) for a, b in v["faces"][face]["outline_mm"]]))
    out.closeSubpath()
    p.save()
    p.setClipPath(out)
    p.drawImage(QRectF(0, 0, w, h), S3.face_picture(v, face, sh.get(face), color, cache, k))
    p.restore()
    p.setBrush(QColor("#2A2F3A"))
    p.setPen(Qt.NoPen)
    for z in v["zones"]:
        if z["face"] == face and str(z.get("name", "")).startswith("Rueda"):
            p.drawPolygon(QPolygonF([QPointF((a - u0) * k, (v1 - b) * k) for a, b in z["poly_mm"]]))
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(QColor("#8A93A6"), 1.5))
    p.drawPath(out)
    y, x = h + foot * 0.28, w + side * 0.2
    p.setPen(QPen(QColor("#5B657B"), 1.5))
    for a, b in (((1, y), (w - 1, y)), ((1, y - 6), (1, y + 6)), ((w - 1, y - 6), (w - 1, y + 6)),
                 ((x, 1), (x, h - 1)), ((x - 6, 1), (x + 6, 1)), ((x - 6, h - 1), (x + 6, h - 1))):
        p.drawLine(QLineF(QPointF(*a), QPointF(*b)))
    px = max(11, round(width * 0.036))
    _text(p, 0, y + 4, w, foot * 0.7, metres(u1 - u0), px, align=Qt.AlignHCenter | Qt.AlignTop)
    p.translate(x + px * 0.9, h / 2)
    p.rotate(-90)
    _text(p, -h / 2, -px, h, px * 2, metres(v1 - v0), px, align=Qt.AlignCenter)
    p.end()
    return img


def pictures(off, car, big=(1968, 900), small=(480, 300), samples: int = 32) -> list:
    """[(nombre, QImage)] de las cinco vistas; la primera, grande."""
    from signage import stage3d as S3
    return [(name, S3.picture(off, car, key, big if i == 0 else small, samples, mark=i == 0))
            for i, (key, name, *_x) in enumerate(S3.VIEWS)]


def compose(v: dict, sh: dict, color: str, shots: list, take: dict, cache=None):
    """La imagen de una propuesta (QImage de `W` px de ancho): vistas, lados en plano y aviso, lo que se haya elegido."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor, QImage, QPainter
    from signage import stage3d as S3
    cache = cache or G.ImageCache()
    m, gap = 40, 16
    views = shots if take.get("views", True) else []
    faces = [f for f in SIDES4 if f in v["faces"]] if take.get("flats", True) or not views else []
    cell = (W - 2 * m - 3 * gap) // 4
    half = (W - 2 * m - gap) // 2
    longs, shorts = [f for f in faces if f in ("left", "right")], [f for f in faces if f in ("front", "rear")]
    flats = {f: flat(v, f, sh, color, cache, half if f in longs else round(half * 0.62)) for f in faces}
    h = m
    if views:
        h += views[0][1].height() + gap + views[1][1].height() * cell // views[1][1].width() + 34 + gap * 2
    for row in (longs, shorts):
        if row:
            h += 40 + max(flats[f].height() for f in row) + gap
    img = QImage(W, h + 70 + m // 2, QImage.Format_RGB32)
    img.fill(QColor("white"))
    p = QPainter(img)
    p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
    y = m
    if views:
        p.drawImage(m, y, views[0][1])
        y += views[0][1].height() + gap
        ch = views[1][1].height() * cell // views[1][1].width()
        for i, (name, im) in enumerate(views[1:]):
            x = m + i * (cell + gap)
            p.drawImage(x, y, im.scaled(cell, ch, Qt.IgnoreAspectRatio, Qt.SmoothTransformation))
            _text(p, x, y + ch, cell, 34, name, 22, color="#5B657B")
        y += ch + 34 + gap * 2
    for row in (longs, shorts):
        if not row:
            continue
        for i, f in enumerate(row):
            x = m + i * (half + gap)
            _text(p, x, y, half, 34, S3.SIDES[f], 24, True)
            p.drawImage(x, y + 40, flats[f])
        y += 40 + max(flats[f].height() for f in row) + gap
    rough = not all(C.production_ready(C.face_precision(v, f)) for f in SIDES4 if f in v["faces"])
    note = S3.STAMP + "." + (" " + (ROUGH if rough else MEASURED) if take.get("notice", True) or rough else "")
    p.fillRect(0, y, W, img.height() - y, QColor("#EEF1F6"))
    _text(p, m, y, W - 2 * m, img.height() - y, note, 26, True)
    p.end()
    return img


def picture_of(cfg: str, doc: dict, var: dict, off=None, car=None):
    """La imagen de una propuesta tal como está ahora en el disco. `off()` da el pintor 3D; sin él, solo los lados en plano."""
    v = vehicle_of(cfg, doc)
    if v is None:
        raise P.CannotRender("El vehículo de este proyecto ya no está en el catálogo.")
    sh, shots = sheets(cfg, doc, var), []
    if doc["proposal"]["views"]:
        from signage import vehicle3d as V3
        try:
            if off is not None:
                if car is None:
                    car = V3.open_car(cfg, doc["id"], var["id"])
                else:
                    car.refresh()                         # el que ya está abierto, al día con el disco
                shots = pictures(off(), car)
        except RuntimeError:                              # un equipo sin OpenGL
            shots = []
    return compose(v, sh, M3.body_color(sh, var), shots, doc["proposal"])


def vehicle_of(cfg: str, doc: dict) -> dict | None:
    ref = doc["vehicle"]
    return C.Catalog(cfg).get(ref["id"]) if ref else None


# ------------------------------------------------------------------ proponer
class SignageProposals(P.Proposals):
    """Las propuestas comunes, sabiendo de dónde sale la imagen y qué se bloquea al elegir. `load()` = el proyecto abierto;
    `chosen_fn(propuesta)` lo aprueba y lo guarda."""

    def __init__(self, cfg: str, store, load, chosen_fn=None, off=None, cars=None, **kw):
        super().__init__(cfg, store, **kw)
        self.load, self.chosen_fn, self.off, self.cars = load, chosen_fn, off, cars or (lambda _vid: None)

    def _do_render(self, frow, b, st, out):
        import free_export as FE
        doc = self.load()
        var = SM.variant(doc, (st or {}).get("variant", ""))
        if var is None:
            raise P.CannotRender("Esa propuesta ya no está en el proyecto.")
        img = picture_of(self.cfg, doc, var, self.off, self.cars(var["id"]))
        if not img.save(out, "JPG", 92):
            raise P.CannotRender("No se ha podido guardar la imagen.")
        FE.finish("graphics", [out])
        return out

    def create(self, fid, branch_ids, people, **kw):
        record(self.cfg, self.hist, self.load())          # lo que se envía es lo que hay ahora mismo
        return super().create(fid, branch_ids, people, **kw)

    def apply_choice(self, rid, branch=None, by=P.OWNER):
        doc = self.load()
        _fid, of = record(self.cfg, self.hist, doc)       # si la lámina ha cambiado desde el envío, la huella ya no es la misma
        want = branch or self.chosen(rid)["branch"]
        var = SM.variant(doc, of.get(want, "")) if want else None
        if want and var is None:
            return {"ok": False, "why": "Esa propuesta ya no está en el proyecto o se ha quedado sin diseño."}
        r = super().apply_choice(rid, branch, by)
        if r["ok"] and self.chosen_fn is not None:
            self.chosen_fn(var["id"])
        return r


def sent(cfg: str, doc: dict) -> dict | None:
    """La última propuesta de este proyecto que sigue abierta, sin crear nada."""
    import json
    folder, fid, live = P.default_dir(cfg), doc["proposal"]["fid"], []
    if not fid or not os.path.isdir(folder):
        return None
    for n in os.listdir(folder):
        try:
            with open(os.path.join(folder, n, "propuesta.json"), encoding="utf-8") as f:
                p = json.load(f)
        except (OSError, ValueError):
            continue
        if p.get("fid") == fid and p.get("status") != "withdrawn":
            live.append(p)
    return max(live, key=lambda p: p.get("created", 0)) if live else None


# ------------------------------------------------------------------ en PDF
def check_people(cfg: str, doc: dict, vs: list[dict], catalog=None) -> dict:
    """La misma comprobación de quién sale en las fotos que al enviar un enlace."""
    from collab import proposal_render as PR
    p = P.Proposals(cfg, None, reviews=object(), inbox=object(), catalog=catalog)      # solo para comprobar: no guarda nada
    return p.check({v["id"]: PR.photos_in({"module": "signage"}, state(cfg, doc, v)) for v in vs}, [v["id"] for v in vs],
                   {v["id"]: v["name"] for v in vs})


def save_pdf(cfg: str, doc: dict, vs: list[dict], path: str, off=None, cars=None) -> str:
    """Una hoja por propuesta, con el nombre que verá el cliente («Propuesta 1»…)."""
    from PySide6.QtCore import QMarginsF, QRectF, QSizeF
    from PySide6.QtGui import QPageLayout, QPageSize, QPainter, QPdfWriter
    from signage import stage3d as S3
    if not vs:
        raise ValueError("No hay ninguna propuesta que enseñar.")
    tmp = path + ".part"
    w = QPdfWriter(tmp)
    w.setResolution(200)
    w.setCreator("PhootFlow · SIGNAGE STUDIO")
    w.setTitle(doc["name"])
    dev, p = 200 / 25.4, None
    for n, v in enumerate(vs, 1):
        img = picture_of(cfg, doc, v, off, cars(v["id"]) if cars else None)
        wide, head = 277.0, 16.0
        size = QPageSize(QSizeF(wide + 20, wide * img.height() / img.width() + head + 20), QPageSize.Millimeter, "", QPageSize.ExactMatch)
        w.setPageLayout(QPageLayout(size, QPageLayout.Portrait, QMarginsF(0, 0, 0, 0), QPageLayout.Millimeter))
        if p is None:
            p = QPainter(w)
            if not p.isActive():
                raise OSError("no se puede escribir ahí")
        else:
            w.newPage()
        _text(p, 10 * dev, 7 * dev, 180 * dev, 12 * dev, f"Propuesta {n}", round(7 * dev), True)
        _text(p, 150 * dev, 7 * dev, 137 * dev, 12 * dev, f"{doc['name']} · {S3.STAMP}", round(3.6 * dev), align=0x82)
        p.drawImage(QRectF(10 * dev, (10 + head) * dev, wide * dev, wide * img.height() / img.width() * dev), img)
    p.end()
    os.replace(tmp, path)
    return path
