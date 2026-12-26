"""La lista de corte en PDF para el taller: la pieza, qué cortar, las placas, cómo sale de las barras y los cordones. En A4, en blanco, con letra que
se lee a un metro de la sierra."""
from __future__ import annotations

import errno
import os
import time

from PySide6.QtCore import QMarginsF, QRectF, QSizeF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPageSize, QPainter, QPdfWriter, QPen

import forms_weld_art as WA
from forms import weld_pick as WP

DPI = 300
W, H, M = 210.0, 297.0, 14.0                                   # mm
INK, SOFT, LINE = "#14181F", "#5A6473", "#C9D0DA"
NOTE = ("PhootFlow no calcula si aguanta, ni la soldadura ni los perfiles: que lo decida quien la fabrica o la calcula. El largo es de punta a punta; en los ingletes, el "
        "del lado más largo. El peso es aproximado, antes de taladrar. El reparto en barras es una propuesta: puede haber otro mejor.")


class _Page:
    def __init__(self, path: str, title: str):
        self.w = QPdfWriter(path)
        self.w.setResolution(DPI)
        self.w.setPageSize(QPageSize(QSizeF(W, H), QPageSize.Millimeter))
        self.w.setPageMargins(QMarginsF(0, 0, 0, 0))
        self.w.setTitle(title)
        self.w.setCreator("PhootFlow FORMS")
        self.p = QPainter()
        if not self.p.begin(self.w):
            raise OSError("no se puede escribir en ese sitio")
        self.p.scale(DPI / 25.4, DPI / 25.4)                    # todo en milímetros
        self.p.setRenderHint(QPainter.Antialiasing)
        self.title, self.n, self.y = title, 1, M

    def font(self, mm: float, bold: bool = False) -> None:
        f = QFont("Segoe UI")
        f.setPixelSize(100)                                    # Qt redondea los tamaños pequeños: se escribe grande y se reduce
        f.setBold(bold)
        self.p.setFont(f)
        self.k = mm / 100

    def text(self, x, y, w, h, text, color=INK, flags=Qt.AlignLeft | Qt.AlignVCenter) -> float:
        """Escribe y devuelve el alto que ocupa."""
        p, k = self.p, self.k
        p.save()
        p.translate(x, y)
        p.scale(k, k)
        p.setPen(QColor(color))
        r = QRectF(0, 0, w / k, h / k)
        if not flags & Qt.TextWordWrap:
            wide = p.fontMetrics().horizontalAdvance(text) * k
            if wide > w:                                       # antes de cortar una medida, la letra se encoge
                k *= max(0.68, w / wide * 0.98)
                p.restore()
                p.save()
                p.translate(x, y)
                p.scale(k, k)
                p.setPen(QColor(color))
                r = QRectF(0, 0, w / k, h / k)
            text = p.fontMetrics().elidedText(text, Qt.ElideRight, int(w / k))
        got = p.drawText(r, flags, text)
        p.restore()
        return got.height() * k

    def tall(self, w, text) -> float:
        return self.p.fontMetrics().boundingRect(0, 0, int(w / self.k), 10 ** 6, Qt.TextWordWrap, text).height() * self.k

    def need(self, h: float) -> None:
        if self.y + h > H - M - 6:
            self.foot()
            self.w.newPage()
            self.n += 1
            self.y = M
            self.font(3.2)
            self.text(M, self.y, W - 2 * M, 5, self.title, SOFT)
            self.y += 9

    def foot(self) -> None:
        self.font(2.7)
        self.text(M, H - M, W - 2 * M, 4, f"Hecho con PhootFlow · {time.strftime('%d/%m/%Y')}", SOFT)
        self.text(M, H - M, W - 2 * M, 4, f"Página {self.n}", SOFT, Qt.AlignRight | Qt.AlignVCenter)

    def head(self, text: str, room: float = 20) -> None:
        self.need(10 + room)
        self.y += 4
        self.font(4.2, True)
        self.text(M, self.y, W - 2 * M, 6, text)
        self.y += 8

    def table(self, cols, rows, colors=()) -> None:
        """`cols` = [(rótulo, ancho en mm, ¿a la derecha?)]."""
        def row(cells, bold, color=INK, dot=None):
            x = M
            for i, (c, (_t, w, right)) in enumerate(zip(cells, cols)):
                if i == 0 and dot:
                    self.p.setPen(QPen(QColor(INK), 0.15))
                    self.p.setBrush(QColor(dot))
                    self.p.drawRoundedRect(QRectF(x, self.y + 1, 6, 5), 1, 1)
                    self.font(3.6, True)
                    self.text(x, self.y + 1, 6, 5, c, INK, Qt.AlignCenter)
                else:
                    self.font(3.5 if color == INK else 2.9, bold)
                    self.text(x, self.y, w - 2, 7, c, color, (Qt.AlignRight if right else Qt.AlignLeft) | Qt.AlignVCenter)
                x += w
            self.y += 7
            self.p.setPen(QPen(QColor(LINE), 0.2))
            self.p.drawLine(QRectF(M, self.y, W - 2 * M, 0).topLeft(), QRectF(M, self.y, W - 2 * M, 0).topRight())
        row([c[0] for c in cols], True, SOFT)
        for i, r in enumerate(rows):
            self.need(8)
            row(r, False, INK, colors[i] if colors else None)

    def end(self) -> None:
        self.foot()
        if not self.p.end():
            raise OSError("no se ha podido acabar de escribir")


def write(path: str, name: str, *a, **k) -> None:
    """Entero o nada: si el disco se llena o el PDF está abierto en otro programa, el de antes sigue como estaba."""
    part = path + ".part"
    try:
        _write(part, name, *a, **k)
        with open(part, "rb") as f:
            f.seek(-64, os.SEEK_END)
            if b"%%EOF" not in f.read():
                raise OSError(errno.ENOSPC, "")               # Qt no avisa cuando no cabe
        os.replace(part, path)
    finally:
        if os.path.exists(part):
            os.remove(part)


def _write(path: str, name: str, weld: dict, cut: dict, plan: list[dict], color_of, picture: QImage | None = None, beads: list[str] = (), size: str = "") -> None:
    n = WP.num
    g = _Page(path, f"{name} · lista de corte")
    try:
        g.font(6.5, True)
        g.text(M, g.y, W - 2 * M, 10, name)
        g.y += 10
        g.font(3.6)
        g.text(M, g.y, W - 2 * M, 6, "Lista de corte · " + " · ".join(t for t in (f"medida final {size}" if size else "", f"{n(cut['kg'])} kg aprox." + (" · parcial: a algo le falta el material" if cut.get("partial") else "")) if t), SOFT)
        g.y += 8
        if picture is not None and not picture.isNull():
            s = picture.size().scaled(1000, 460, Qt.KeepAspectRatio)
            w, h = s.width() * (W - 2 * M) / 1000, s.height() * (W - 2 * M) / 1000
            g.p.drawImage(QRectF(M + (W - 2 * M - w) / 2, g.y, w, h), picture)
            g.y += h + 2
        if cut["rows"]:
            g.head("Trozos")
            g.table((("", 10, False), ("Trozo", 38, False), ("Perfil", 43, False), ("Material", 23, False), ("Cuántos", 15, True), ("Largo mm", 18, True), ("  Cortes", 21, False), ("Peso kg", 14, True)),
                    [(r["letter"], r["name"] or "—", r["size"], r["material"], str(r["count"]), n(r["length"]), "  " + WP.cuts(r), WP.kilos(r["kg"])) for r in cut["rows"]], [color_of(r["letter"]) for r in cut["rows"]])
        if cut["plates"]:
            g.head("En chapa")
            g.table((("Pieza", 62, False), ("Medidas mm", 50, False), ("Material", 32, False), ("Cuántas", 20, True), ("Peso kg", 18, True)),
                    [(r["name"], WP.plate_size(r), r["material"], str(r["count"]), WP.kilos(r["kg"])) for r in cut["plates"]])
        if any(x["bars"] or x["too_long"] for x in plan):
            g.head("De las barras")
            for x in plan:
                g.need(16)
                g.font(3.4)
                k = len(x["bars"])
                g.text(M, g.y, W - 2 * M, 6, f"{x['size']} · {x['material']}: {k} {'barra' if k == 1 else 'barras'} de {n(x['bar'])} mm, corte de {n(x['kerf'])} mm", SOFT)
                g.y += 7
                for i, b in enumerate(x["bars"], 1):
                    g.need(10)
                    g.font(3.2)
                    g.text(M, g.y, 14, 7, f"Barra {i}")
                    _bar(g, QRectF(M + 15, g.y, W - 2 * M - 15 - 30, 7), x, b, color_of)
                    g.font(3.2)
                    g.text(W - M - 28, g.y, 28, 7, f"sobran {n(b['left'])}", INK, Qt.AlignRight | Qt.AlignVCenter)
                    g.y += 9
                for k in x["too_long"]:
                    g.need(8)
                    g.font(3.2, True)
                    g.text(M, g.y, W - 2 * M, 6, f"El trozo {k} no cabe en esa barra: hay que partirlo o traer una más larga.", "#B3261E")
                    g.y += 7
        if beads:
            g.head("Cordones", 8)
            g.font(3.4)
            for t in beads:
                h = max(4.8, g.tall(W - 2 * M, t))
                g.need(h + 1)
                g.font(3.4)
                g.text(M, g.y, W - 2 * M, h, t, INK, Qt.AlignLeft | Qt.TextWordWrap)
                g.y += h + 0.6
        g.font(3.0)
        h = g.tall(W - 2 * M - 8, NOTE)
        g.need(h + 14)
        g.y += 5
        g.p.setPen(QPen(QColor(LINE), 0.3))
        g.p.setBrush(Qt.NoBrush)
        g.p.drawRoundedRect(QRectF(M, g.y, W - 2 * M, h + 6), 2, 2)
        g.font(3.0)
        g.text(M + 4, g.y + 3, W - 2 * M - 8, h + 1, NOTE, SOFT, Qt.AlignLeft | Qt.TextWordWrap)
    except BaseException:
        g.p.end()
        raise
    g.end()


def _bar(g: _Page, r: QRectF, x: dict, b: dict, color_of) -> None:
    p = g.p
    p.save()
    k = 0.03                                                   # se pinta grande y se reduce, para que las letras salgan
    p.translate(r.x(), r.y())
    p.scale(k, k)
    f = QFont("Segoe UI")
    f.setPixelSize(100)
    p.setFont(f)
    WA.draw_bar(p, QRectF(0, 0, r.width() / k, r.height() / k), x["bar"], {**b, "kerf": x["kerf"]}, color_of, INK, LINE)
    p.restore()
