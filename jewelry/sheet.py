"""Las dos fichas de una joya en PDF (A4), sin ventana: la del **taller** (medidas, versiones, piedras, avisos) y la del **cliente** (imagen y lo que se lleva).

No son la misma: en la del cliente no van costes ni avisos internos. Los dibujos salen de la malla, a escala exacta; las cotas, de lo elegido. La foto
(`picture`) la pone quien la tenga: aquí no se pinta con RENDER.
"""
from __future__ import annotations

import errno
import math
import os
import time

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPolygonF

from forms_weld_pdf import INK, LINE, SOFT, H, M, W, _Page
from textos import coma

from . import checks as C
from . import gems as G
from . import hand as HD
from . import make as MK
from . import metals as ME
from . import pieces as PC
from . import rings as R
from . import shop as SH
from . import sizes as SZ
from . import stones as ST
from . import versions as V
from . import words as WD

PX = 24                                      # píxeles por mm de la pieza en los dibujos
VIEWS = {"front": ((1, 0, 0), (0, 0, 1)), "side": ((0, 1, 0), (0, 0, 1)), "top": ((1, 0, 0), (0, 1, 0))}       # (hacia la derecha, hacia arriba)
STONE = (176, 205, 232)
PAD = 0.3                                    # mm de aire alrededor de la pieza


def drawing(meshes: list, view: str, px: float = PX) -> tuple[QImage, QRectF]:
    """La pieza de frente, de lado o por arriba, en gris sobre transparente: (imagen, lo que abarca en mm). `meshes` = [(puntos, triángulos, color)]."""
    u, v = (np.array(a, float) for a in VIEWS[view])
    n = np.cross(u, v)
    every = np.concatenate([p for p, _t, _c in meshes])
    x, y, pad = every @ u, every @ v, PAD
    box = QRectF(x.min() - pad, y.min() - pad, np.ptp(x) + 2 * pad, np.ptp(y) + 2 * pad)
    im = QImage(math.ceil(box.width() * px), math.ceil(box.height() * px), QImage.Format.Format_ARGB32_Premultiplied)
    im.fill(0)
    todo = []
    for pos, tri, color in meshes:
        P = pos[tri]
        m = np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0])
        k = (m @ n) / np.maximum(np.linalg.norm(m, axis=1), 1e-12)
        see = k > 1e-6                                         # lo que mira hacia aquí
        P, k = P[see], k[see]
        rgb = (np.array(color) * (0.45 + 0.55 * k[:, None])).astype(int)
        at = np.stack([(P @ u - box.x()) * px, (box.y() + box.height() - P @ v) * px], axis=2)
        todo += list(zip((P @ n).mean(axis=1).tolist(), at.tolist(), rgb.tolist()))
    p = QPainter(im)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    for _z, q, c in sorted(todo, key=lambda t: t[0]):
        col = QColor(*c)
        p.setPen(QPen(col, 0.7))
        p.setBrush(col)
        p.drawPolygon(QPolygonF([QPointF(*a) for a in q]))
    p.end()
    return im, box


def _meshes(job: MK.Job) -> list:
    s = job.finished()
    out = [(s.pos, s.tri, (205, 208, 214))]
    out += [(pos, tri, STONE) for _p, pos, tri in MK.stone_meshes(job.ring)]
    if _pair(job.ring):                                        # de un par, uno: lo que los separa en el dibujo no es una medida
        out = [(pos, t, c) for pos, tri, c in out if len(t := tri[pos[tri][:, :, 0].mean(axis=1) > 0])]
        out = [(pos[u], i.reshape(-1, 3), c) for pos, t, c in out for u, i in [np.unique(t, return_inverse=True)]]
    return out


def _pair(r: dict) -> bool:
    return r.get("kind") == "earrings" and r["fit"]["pair"] == "mirror"


def _dim(g: _Page, a: tuple, b: tuple, text: str, off: float) -> None:
    """Una cota de `a` a `b` (mm del papel), horizontal o vertical, separada `off`."""
    p, flat = g.p, abs(a[1] - b[1]) < abs(a[0] - b[0])
    p.setPen(QPen(QColor(SOFT), 0.18))
    if flat:
        y = (max(a[1], b[1]) if off > 0 else min(a[1], b[1])) + off
        for q in (a, b):
            p.drawLine(QPointF(q[0], q[1]), QPointF(q[0], y + math.copysign(1, off)))
            p.drawLine(QPointF(q[0] - 0.7, y + 0.7), QPointF(q[0] + 0.7, y - 0.7))
        p.drawLine(QPointF(a[0], y), QPointF(b[0], y))
        g.font(2.9, True)
        g.text((a[0] + b[0]) / 2 - 20, y + (0.4 if off > 0 else -4.4), 40, 4, text, INK, Qt.AlignmentFlag.AlignCenter)
        return
    x = (max(a[0], b[0]) if off > 0 else min(a[0], b[0])) + off
    for q in (a, b):
        p.drawLine(QPointF(q[0], q[1]), QPointF(x + math.copysign(1, off), q[1]))
        p.drawLine(QPointF(x - 0.7, q[1] + 0.7), QPointF(x + 0.7, q[1] - 0.7))
    p.drawLine(QPointF(x, a[1]), QPointF(x, b[1]))
    g.font(2.9, True)
    g.text(x + 1 if off > 0 else x - 31, (a[1] + b[1]) / 2 - 2, 30, 4, text, INK, (Qt.AlignmentFlag.AlignLeft if off > 0 else Qt.AlignmentFlag.AlignRight) | Qt.AlignmentFlag.AlignVCenter)


def _drawn(job: MK.Job) -> tuple:
    """Lo lento de `_views`, una vez aunque la ficha se mida varias."""
    ms = _meshes(job)
    return R.values(job.ring), ms, drawing(ms, "top" if _flat(job.ring) else "front"), drawing(ms, "side")


def _flat(r: dict) -> bool:
    """Una pulsera se entiende desde arriba, no de frente."""
    return r.get("kind") == "bracelet"


def _views(g: _Page, job: MK.Job, drawn: tuple, tight: float = 1.0, beside: QImage | None = None) -> None:
    """De frente y de lado a la misma escala, con lo que hay que medir. `beside` = la foto, en el hueco de la derecha."""
    r, (v, ms, (fi, fb), (si, sb)) = job.ring, drawn
    high = max(fb.height(), sb.height())
    k = min(2.6, 78 / high, 100 / fb.width(), (W - 2 * M - 76) / (fb.width() + sb.width())) * tight
    g.need(high * k + 24)
    y0, x1, x2 = g.y + 8, M + 14, M + 14 + fb.width() * k + 38
    mm = lambda n: f"{coma(n):.2f}".removesuffix("0")  # noqa: E731

    def at(box, x0):
        return lambda x, z: (x0 + (x - box.x()) * k, y0 + (box.y() + box.height() - z) * k)
    for im, b, x in ((fi, fb, x1), (si, sb, x2)):
        g.p.drawImage(QRectF(x, y0, b.width() * k, b.height() * k), im)
    f, s = at(fb, x1), at(sb, x2)
    if PC.ours(r):
        fb, sb = (b.adjusted(PAD, PAD, -PAD, -PAD) for b in (fb, sb))
        _dim(g, f(fb.x(), fb.y()), f(fb.x() + fb.width(), fb.y()), f"{mm(fb.width())} de ancho", 4)
        if not _flat(r):
            _dim(g, s(sb.x(), sb.y()), s(sb.x() + sb.width(), sb.y()), f"{mm(sb.width())} de fondo", 4)
        _dim(g, f(fb.x() + fb.width(), fb.y()), f(fb.x() + fb.width(), fb.y() + fb.height()), f"{mm(fb.height())} de {'fondo' if _flat(r) else 'alto'}", 4)
        if _flat(r):
            _dim(g, s(sb.x() + sb.width(), sb.y()), s(sb.x() + sb.width(), sb.y() + sb.height()), f"{mm(sb.height())} de alto", 4)
        return _views_end(g, y0, k, tight, x2 + sb.width() * k + 14, high, beside, "Desde arriba" if _flat(r) else "Uno de los dos, de frente" if _pair(r) else "De frente")
    R0, R1, half = v["radio"], v["radio"] + v["grueso"], v["ancho"] / 2
    _dim(g, f(-R0, 0), f(R0, 0), f"Ø {mm(2 * R0)}", 2)
    _dim(g, f(0, -R1), f(0, -R0), f"{mm(v['grueso'])} de grosor", x1 + fb.width() * k - f(0, 0)[0] + 4)
    _dim(g, s(-half, -R1), s(half, -R1), f"{mm(2 * half)} de ancho", 4)
    if r["stone"]:
        top = float(ms[0][0][:, 2].max())
        _dim(g, s(half, -R1), s(half, top), mm(top + R1), s(sb.x() + sb.width(), 0)[0] - s(half, 0)[0] + 3)
    _views_end(g, y0, k, tight, x2 + sb.width() * k + 14, fb.height(), beside)


def _views_end(g: _Page, y0: float, k: float, tight: float, left: float, high: float, beside: QImage | None, how: str = "De frente") -> None:
    if beside is not None and not beside.isNull():
        a = min((W - M - left) / beside.width(), high * k / beside.height())
        g.p.drawImage(QRectF(W - M - beside.width() * a, y0, beside.width() * a, beside.height() * a), beside)
    g.y = y0 + high * k + 12
    g.font(2.9)
    g.text(M, g.y, W - 2 * M, 4, f"{how} y de lado, {coma(k):.1f} veces su tamaño. Medidas de la joya terminada, en mm.", SOFT)
    g.y += 6


class _Shown(_Page):
    """Lo mismo en imágenes, para verlo antes de guardarlo: `pages`."""

    def __init__(self, title: str, px: float = 7.0):
        self.px, self.pages, self.w, self.p = px, [], self, QPainter()
        self.title, self.n, self.y = title, 1, M
        self.newPage()

    def newPage(self) -> None:
        if self.p.isActive():
            self.p.end()
        im = QImage(round(W * self.px), round(H * self.px), QImage.Format.Format_RGB32)
        im.fill(QColor("#FFFFFF"))
        self.pages.append(im)
        self.p.begin(im)
        self.p.scale(self.px, self.px)
        self.p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)

    def setCreator(self, _t) -> None:
        pass


def _start(path: str | None, title: str, sub: str) -> _Page:
    g = _Page(path, title) if path else _Shown(title)
    g.w.setCreator("PhootFlow")
    g.font(6.5, True)
    g.text(M, g.y, W - 2 * M, 10, title)
    g.y += 10
    g.font(3.6)
    g.text(M, g.y, W - 2 * M, 6, sub, SOFT)
    g.y += 8
    return g


def _pairs(g: _Page, rows: list, tight: float = 1.0) -> None:
    for a, b in rows:
        g.font(3.5 * tight)
        wide = W - 2 * M - 52
        h = max(g.tall(wide, b), 5 * tight)
        g.need(h + 2)
        g.font(3.5 * tight)
        g.text(M, g.y + 0.6, 50, 5 * tight, a, SOFT)
        g.text(M + 52, g.y + 0.6, wide, h + 1, b, INK, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap)
        g.y += h + 1.8 * tight
        g.p.setPen(QPen(QColor(LINE), 0.2))
        g.p.drawLine(QPointF(M, g.y), QPointF(W - M, g.y))


def _para(g: _Page, text: str, color=INK, bold: bool = False, tight: float = 1.0) -> None:
    g.font(3.3 * tight, bold)
    h = g.tall(W - 2 * M, text)
    g.need(h + 1)
    g.font(3.3 * tight, bold)
    g.text(M, g.y, W - 2 * M, h + 1, text, color, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap)
    g.y += h + 1.4 * tight


def _sizes(mm: float) -> str:
    t = SZ.table(mm)
    return f"{t['mm']} mm de perímetro · España {t['es']} · EE. UU. {t['us']} · Reino Unido {t['uk']} · Ø {t['d']} mm"


def _held(st: dict) -> str:
    lay = {True: ", atravesada en el aro", False: ", a lo largo del dedo"}.get(st.get("across"), "")
    if st["type"] == "prongs":
        return f"{st['count']} garras de {coma(st['prong']):g} mm, a {coma(st['tilt']):g}°, asiento al {100 * st['cut']:.0f} % de la garra" + lay
    return f"Chatón de {coma(st['wall']):g} mm de pared" + lay


def _stones(r: dict) -> list:
    """Cada grupo con cuántas son, cómo son y cómo van."""
    deep = lambda s: "corona {:.2f} mm · culata {:.2f} mm · tabla {:.2f} mm".format(*(coma(s[k] * s["w"]) for k in ("crown", "pavilion", "table")))  # noqa: E731
    rows = []
    if r["stone"]:
        rows += [("Central" if r["groups"] else "1 piedra", MK.stone_text(r["stone"])), ("Alto y fondo", deep(r["stone"])), ("Engaste", _held(r["setting"]))]
    near = {x["b"]: x["gap"] for x in G.gaps(r, R.values(r)) if x["a"] == x["b"]} if r["groups"] else {}
    for g in r["groups"]:
        n = G.many(r, g)
        if g["kind"] == "halo":
            h = G.halo(r, R.values(r))
            rows += [(f"Halo · {n}", MK.stone_text(g["stone"]) + (" cada una" if ST.carats(g["stone"]) else "")),
                     ("Cómo van", f"Alrededor de la central, a {coma(G.halo_far(r, g)):.2f} mm, con granos compartidos, a {coma(h['gap']):.2f} mm una de otra · " + deep(g["stone"]))]
            continue
        how = _held(g["setting"]) if g["kind"] == "sides" else (f"{'En el centro' if G.middle(r, g) else str(g['count']) + (' por lado' if g['side'] == 'both' else ' a un lado')}, con granos compartidos"
                                                                  + (f", a {coma(near[g['id']]):.2f} mm una de otra" if g["id"] in near else ""))
        rows += [(f"{G.label(r, g['id'])} · {n}", f"{MK.stone_text(g['stone'])}" + (" cada una" if n > 1 and ST.carats(g["stone"]) else "")), ("Cómo van", how + " · " + deep(g["stone"]))]
    for items in HD.lines(r).values():                         # las engastadas a mano en FORMS
        s, gap = items[0]["stone"], min((HD.apart(a, b) for j, a in enumerate(items) for b in items[:j]), default=None)
        wide = sorted({round(g["stone"]["w"], 2) for g in items})
        size = f", de {coma(wide[0]):g} a {coma(wide[-1]):g} mm" if len(wide) > 1 else ""
        rows += [(f"A mano · {len(items)}", MK.stone_text(s) + size), ("Cómo van", {"beads": "Con granos", "bezel": "Con chatón", "prongs": "Con garras"}[items[0]["hold"]]
                                                                                 + (f", a {coma(gap):.2f} mm una de otra" if gap is not None else ""))]
    return rows


def _picture(g: _Page, picture: QImage | None, tall: float) -> None:
    if picture is None or picture.isNull():
        return
    s = picture.size().scaled(int((W - 2 * M) * 10), int(tall * 10), Qt.AspectRatioMode.KeepAspectRatio)
    w, h = s.width() / 10, s.height() / 10
    g.need(h + 3)
    g.p.drawImage(QRectF((W - w) / 2, g.y, w, h), picture)
    g.y += h + 3


def _save(path: str | None, fill):
    """Escribe aparte y lo pone de golpe en un nombre libre: nunca pisa ni deja uno a medias. Sin `path`, devuelve las páginas en imágenes."""
    if path is None:
        g = fill(None)
        g.end()
        return g.pages
    path = MK.free(path)
    tmp = path + ".part"
    g = None
    try:
        g = fill(tmp)
        g.end()
        with open(tmp, "rb") as f:                             # con el disco lleno, Qt no avisa: el PDF se queda corto
            f.seek(max(0, os.path.getsize(tmp) - 64))
            if b"%%EOF" not in f.read():
                raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))
        os.replace(tmp, path)
    finally:
        if g is not None and g.p.isActive():
            g.p.end()
        if os.path.exists(tmp):
            os.remove(tmp)
    return path


def workshop(path: str | None, job: MK.Job, picture: QImage | None = None) -> str:
    """La ficha del taller. Sale aunque falten datos: dice cuáles. Sin `path`, sus páginas en imágenes."""
    d, r, shop = job.doc, job.ring, job.shop
    m, issues, lost = ME.get(r["metal"]), job.issues(), V.missing(r, shop)
    told = [i for i in issues if not (lost and i.level == C.MISSING and i.where == "Taller")]      # eso ya se dice en su apartado
    cost = None if lost or any(i.level == C.STOP for i in issues) else job.cost()

    drawn = _drawn(job)

    def fill(tmp, tight=1.0):
        def head(g, text):
            g.head(text, 20 if tight == 1 else 8)
            g.y -= 0 if tight == 1 else 1.6
        g = _start(tmp, d["name"], " · ".join(t for t in ("Ficha del taller", d["client"], shop["name"], time.strftime("%d/%m/%Y")) if t))
        if tight == 1:
            _picture(g, picture, 60)
        _views(g, job, drawn, tight ** 3, picture if tight < 1 else None)
        head(g, "Qué se hace")
        w = ME.weight(job.finished().volume, r["metal"], SH.get(shop, "density", r["metal"]))
        rows = PC.told(r) if PC.ours(r) else [("Talla", _sizes(r["size"])), ("Aro", f"{R.BANDS[r['band']['type']]}, {coma(r['band']['width']):g} × {coma(r['band']['thick']):g} mm")]
        pair = " · los dos juntos" if _pair(r) else ""
        rows += [("Metal", f"{m['name']} · ley {m['fineness']}"), ("Baño", d["plating"] or "Ninguno apuntado"), ("Peso terminada", w.text() + " · calculado" + pair)]
        if cost:
            rows += [("Peso fundida", cost.cast.text() + ", sin bebedero" + pair)]
            if cost.melt:
                rows += [("Metal que hay que fundir", ME.Weight(*cost.melt, "").text() + ", con bebedero")]
        _pairs(g, rows, tight)
        if G.total(r):
            head(g, f"Piedras · {G.total(r)}" if r["groups"] else "Piedras")
            _pairs(g, _stones(r), tight)
        head(g, "De la pieza terminada al modelo de cera")
        if lost:
            _para(g, "No se puede preparar el modelo para imprimir. Falta de tu taller:", bold=True, tight=tight)
            for t in lost:
                _para(g, "·  " + t, tight=tight)
        else:
            for t in V.applied(r, shop):
                _para(g, "·  " + t, tight=tight)
        head(g, "Avisos")
        for i in told:
            tag = {C.STOP: "ASÍ NO SALE", C.ASK: "PREGUNTAR", C.MISSING: "SIN COMPROBAR"}[i.level]
            _para(g, f"{tag} · {i.where}: {WD.skin(r, i.text.removeprefix('Sin comprobar: '))}" + (f" ({i.source})" if i.source else "") + (f". {i.why}." if i.why and i.level != C.MISSING else "."), tight=tight)
        if not issues:
            _para(g, "Ninguno con los límites de este taller.", tight=tight)
        loose = [SH.DATA[k][0].split(" (")[0].lower() for k in SH.unconfirmed(shop) if k in SH.DATA]
        if loose:
            _para(g, "Datos copiados de una fuente que el taller aún no ha confirmado: " + "; ".join(loose) + ".", SOFT, tight=tight)
        if d["log"]:
            head(g, "Archivos entregados")
            for x in d["log"][-3:]:
                _para(g, f"·  {time.strftime('%d/%m/%Y %H:%M', time.localtime(x['date']))} · {x['file']} · huella {x['sha256'][:16]}", tight=tight)
        if d["notes"]:
            head(g, "Notas")
            _para(g, d["notes"], tight=tight)
        g.y += 3
        _para(g, "Pesos y quilates calculados, no certificados. PhootFlow no comprueba si la pieza aguanta la fundición: lo decide quien la funde.", SOFT, tight=tight)
        return g
    return _save(path, lambda tmp: fill(tmp, _fits(fill)))


def _fits(fill) -> float:
    """Cuánto hay que apretar para que quepa en una página. Si ni así cabe, sin apretar: dos páginas que se lean bien."""
    for tight in (1.0, 0.94, 0.88, 0.84, 0.8):
        g = fill(None, tight)
        g.end()
        if len(g.pages) == 1:
            return tight
    return 1.0


def client(path: str | None, job: MK.Job, picture: QImage | None = None, price: str = "") -> str:
    """La ficha del cliente: lo que se lleva, en llano. `price` lo escribe el usuario; sin él, no se habla de precio."""
    d, r = job.doc, job.ring
    if any(i.level == C.STOP for i in C.ring(r)):
        raise MK.MakeError("Esta joya no se puede fabricar así: revisa los avisos antes de enseñársela al cliente")
    m = ME.get(r["metal"])

    def fill(tmp):
        g = _start(tmp, d["name"], " · ".join(t for t in (d["client"], time.strftime("%d/%m/%Y")) if t))
        if picture is None or picture.isNull():
            im, _b = drawing(_meshes(job), "top" if _flat(job.ring) else "front")
            _picture(g, im, 90)
        else:
            _picture(g, picture, 130)
        w = ME.weight(job.finished().volume, r["metal"], SH.get(job.shop, "density", r["metal"]))
        rows = [("Metal", m["name"] + (f", con baño de {d['plating'].lower()}" if d["plating"] else ""))]
        for x, n in G.stones(r):
            ct = ST.carats(x)
            rows.append(("Piedra" if n == 1 else f"{n} piedras", f"{ST.gem(x['gem'])['name']}, {ST.CUTS[x['cut']]['name'].lower()} de {coma(x['w']):g} mm"
                         + (f", unos {coma(n * sum(ct) / 2):.2f} quilates" + (" en total" if n > 1 else "") if ct else "")))
        if r["stone"]:
            rows.append(("Engaste", R.SETTINGS[r["setting"]["type"]]))
        t = {} if PC.ours(r) else SZ.table(r["size"])
        rows += PC.simply(r) if PC.ours(r) else [("Talla", f"{t['es']} española · {t['mm']} mm de perímetro"), ("Aro", f"{coma(r['band']['width']):g} mm de ancho")]
        if w.known:
            rows.append(("Peso aproximado", w.text() + (" · el par" if _pair(r) else "")))
        if price:
            rows.append(("Precio", price))
        g.y += 4
        _pairs(g, rows)
        g.y += 4
        _para(g, "Imagen de diseño: la pieza real puede variar un poco en peso, brillo y color. Los quilates y el peso son calculados, no certificados.", SOFT)
        return g
    return _save(path, fill)


__all__ = ["client", "drawing", "workshop", "H"]
