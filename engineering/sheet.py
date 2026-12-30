"""El informe de resistencia (D-552): las mismas hojas en la ventana y en el PDF. QtGui, sin ventanas.

«Orientativo, no certificado», lo que no cuadra y lo que no se ha tenido en cuenta salen siempre: no hay forma de quitarlos."""
from __future__ import annotations

import datetime

from PySide6.QtCore import QMarginsF, QRectF, QSizeF, Qt
from PySide6.QtGui import QColor, QImage, QPageLayout, QPageSize, QPainter, QPdfWriter, QPen

import engineering.case as C
import engineering.study as S
import engineering.trust as TR
import theme as T

PAPERS = {"A4": (794, 1123), "Carta": (816, 1056)}      # a 96 ppp
PARTS = (("material", "La pieza y su material"), ("loads", "Cómo se sujeta y cuánto carga"), ("result", "El resultado y su dibujo"), ("mesh", "La malla y cuánto cambia al afinarla"))
EDGE, FOOT = 50, 70
INK, SOFT, LINE, WARM, PALE = "#16191F", "#565D6B", "#DADEE6", "#A35A12", "#FFF1DE"      # tinta sobre papel: no cambia con el aspecto de la ventana
OWN = ("El peso de la propia pieza: solo cuentan las fuerzas que has puesto.",)


def rows(c: dict, pc, r: dict, skip=()) -> list[tuple[str, str]]:
    say, m, out = S.say(c, r), c["material"], []
    v = lambda k: C.value(c, "material", k)
    if "material" not in skip:
        out += [("Pieza", f"{pc.name} · " + " × ".join(S.num(x) for x in sorted(pc.pos.max(0) - pc.pos.min(0), reverse=True)) + " mm"),
                ("Material", " ".join(x for x in (m["name"], m["state"]) if x) + f" · cede a {S.num(v('limit'))} MPa · rigidez {S.num(v('young'))} MPa · Poisson {S.num(v('poisson'))}"),
                ("De dónde sale", "; ".join(dict.fromkeys(m["values"][k]["source"] for k in C.NEEDED if m["values"][k]["source"])))]
        if S.weight(c, r) is not None:
            out.append(("Pesa", S.num(S.weight(c, r)) + " g"))
    if "loads" not in skip:
        n = len(c["holds"])
        out += [("Sujeción", f"{n} cara{'s' * (n != 1)}, sin moverse nada"), ("Carga", S.load_text(c))]
    if "result" not in skip:
        far = " (fuera de la sujeción)" if say["near"] else ""
        if say["peak"]:
            out.append(("Lo más cargado", S.num(say["peak"]) + " MPa" + far))
        out += [("Margen", f"{S.num(say['margin'], 2)} veces{far}" if say["margin"] else "No se puede dar"), ("Se dobla", S.num(r["move"], 2) + " mm")]
    if "mesh" not in skip:
        t = r["meshes"]
        out.append(("Malla", " → ".join(S.num(x["tets"]) for x in t) + " trozos"))
        out.append(("Tensión con cada una", " → ".join(S.num(x) for x in (r["calm"] if say["near"] else r["peaks"])) + " MPa"))
    return out


class _Pen:
    """Va llenando hojas hacia abajo. Sin `p` solo mide."""

    def __init__(self, w: int, h: int, new):
        self.w, self.h, self.new, self.page = w, h, new, 0
        self.p, self.y = new(0), EDGE

    def room(self, h: float) -> None:
        if self.y + h > self.h - FOOT:
            self.page += 1
            self.p, self.y = self.new(self.page), EDGE

    def text(self, s: str, px: int, weight: int = 400, color: str = INK, x: float = EDGE, w: float | None = None, after: float = 4, move: bool = True) -> float:
        w = w or self.w - x - EDGE
        f = T.ui_font(T.UI_TEXT, px, weight)
        self.p.setFont(f)
        box = QRectF(x, 0, w, 9999)
        h = self.p.boundingRect(box, Qt.TextWordWrap, s).height()
        if move:
            self.room(h)
            self.p.setFont(f)
        self.p.setPen(QColor(color))
        self.p.drawText(QRectF(x, self.y, w, h + 2), Qt.TextWordWrap, s)
        if move:
            self.y += h + after
        return h


def write(new, paper: str, name: str, c: dict, pc, r: dict, image: QImage | None, scale: tuple, notes: str = "", skip=(), when=None) -> int:
    """`new(n)` da el pintor de la hoja n. `scale` = (qué es, el máximo con su unidad). Devuelve cuántas hojas."""
    w, h = PAPERS[paper]
    q = _Pen(w, h, new)
    say = S.say(c, r)
    q.p.fillRect(QRectF(0, 0, w, 8), QColor(WARM))
    q.text(name, 27, 700, after=2)
    q.text(f"Informe de resistencia · {(when or datetime.date.today()).strftime('%d/%m/%Y')}", 13, 400, SOFT, after=12)

    def box(text: str) -> None:
        f = T.ui_font(T.UI_TEXT, 14, 600)
        q.p.setFont(f)
        inner = QRectF(EDGE + 14, 0, w - 2 * EDGE - 28, 9999)
        th = q.p.boundingRect(inner, Qt.TextWordWrap, text).height()
        q.room(th + 24)
        q.p.setPen(QPen(QColor(WARM), 1))
        q.p.setBrush(QColor(PALE))
        q.p.drawRoundedRect(QRectF(EDGE, q.y, w - 2 * EDGE, th + 22), 7, 7)
        q.p.setFont(f)
        q.p.setPen(QColor("#7A420A"))
        q.p.drawText(QRectF(EDGE + 14, q.y + 11, w - 2 * EDGE - 28, th + 2), Qt.TextWordWrap, text)
        q.y += th + 34
    box("Orientativo, no certificado. No sustituye la revisión de un técnico competente ni un ensayo.")
    if say["kind"] != "ok":                                # lo que no cuadra sale aunque se quite el resultado
        box(say["head"] + ". " + say["more"])
    if "result" not in skip:
        if say["kind"] == "ok":
            q.text(say["head"] + ". " + say["more"], 15, 600, after=10)
        if image is not None and not image.isNull():
            iw = w - 2 * EDGE
            ih = min(iw * image.height() / image.width(), 330)
            q.room(ih + 40)
            aw = ih * image.width() / image.height()
            q.p.drawImage(QRectF(EDGE + (iw - aw) / 2, q.y, aw, ih), image)
            q.y += ih + 6
            for i, col in enumerate(S.STRESS):
                q.p.fillRect(QRectF(EDGE + iw * i / len(S.STRESS), q.y, iw / len(S.STRESS) + .5, 9), QColor(col))
            q.y += 13
            q.p.setFont(T.ui_font(T.UI_TEXT, 12, 400))
            q.p.setPen(QColor(SOFT))
            line = QRectF(EDGE, q.y, iw, 16)
            q.p.drawText(line, Qt.AlignLeft, scale[1])
            q.p.drawText(line, Qt.AlignHCenter, scale[0])
            q.p.drawText(line, Qt.AlignRight, scale[2])
            q.y += 26
    for a, b in rows(c, pc, r, skip):
        q.p.setFont(T.ui_font(T.UI_TEXT, 14, 600))
        bh = q.p.boundingRect(QRectF(0, 0, w - 2 * EDGE - 170, 9999), Qt.TextWordWrap, b).height()
        q.room(bh + 13)
        q.text(a, 14, 400, SOFT, EDGE, 165, move=False)
        q.text(b, 14, 600, INK, EDGE + 170, w - 2 * EDGE - 170, move=False)
        q.y += bh + 6
        q.p.setPen(QPen(QColor(LINE), 1))
        q.p.drawLine(EDGE, int(q.y), w - EDGE, int(q.y))
        q.y += 7

    def part(head: str, lines) -> None:
        lines = [x for x in lines if x]
        if lines:
            q.y += 8
            q.room(60)
            q.text(head, 15, 700, after=4)
            for x in lines:
                q.text(x, 13, 400, SOFT, after=4)
    part("¿Te puedes fiar?", say["why"])
    part("Notas", [notes.strip()])
    part("Lo que se da por hecho", TR.ASSUMES)
    part("Qué no se ha tenido en cuenta", (*OWN, *TR.UNCHECKED, *C.unused(c)))
    return q.page + 1


def _foot(p: QPainter, w: int, h: int, n: int, of: int) -> None:
    p.setFont(T.ui_font(T.UI_TEXT, 12, 400))
    p.setPen(QColor(SOFT))
    r = QRectF(EDGE, h - 46, w - 2 * EDGE, 18)
    p.drawText(r, Qt.AlignLeft, "Hecho con PhootFlow Engineering · Orientativo, no certificado")
    p.drawText(r, Qt.AlignRight, f"{n + 1} / {of}")


def images(k: float, paper: str, *a, **kw) -> list[QImage]:
    """Las hojas como imágenes, a `k` puntos por px de hoja."""
    w, h = PAPERS[paper]
    pages, ps = [], []

    def new(_n):
        if ps:
            ps[-1].end()
        im = QImage(max(1, round(w * k)), max(1, round(h * k)), QImage.Format_RGB32)
        im.fill(Qt.white)
        pages.append(im)
        p = QPainter(im)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform | QPainter.TextAntialiasing)
        p.scale(k, k)
        ps.append(p)
        return p
    n = write(new, paper, *a, **kw)
    ps[-1].end()
    for i, im in enumerate(pages):
        p = QPainter(im)
        p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)
        p.scale(k, k)
        _foot(p, w, h, i, n)
        p.end()
    return pages


def pdf(path: str, paper: str, *a, **kw) -> int:
    """El informe en PDF, escrito aparte y puesto en su sitio al acabar. Devuelve las hojas."""
    import os
    w, h = PAPERS[paper]
    of = len(images(.2, paper, *a, **kw))
    tmp = path + ".tmp"
    out = QPdfWriter(tmp)
    out.setTitle(str(a[0]))
    out.setCreator("PhootFlow Engineering")
    out.setResolution(300)
    out.setPageLayout(QPageLayout(QPageSize(QSizeF(w / 96, h / 96), QPageSize.Inch), QPageLayout.Portrait, QMarginsF(0, 0, 0, 0)))
    p = QPainter()
    if not p.begin(out):
        raise OSError("No se puede escribir ahí.")
    p.scale(300 / 96, 300 / 96)

    def new(n):
        if n:
            _foot(p, w, h, n - 1, of)
            out.newPage()
        return p
    try:
        n = write(new, paper, *a, **kw)
        _foot(p, w, h, n - 1, n)
    finally:
        p.end()
    os.replace(tmp, path)
    return n
