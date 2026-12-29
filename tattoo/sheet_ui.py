"""La página «Hoja para el stencil» (Qt): el dibujo en varios tamaños, cada uno con su letra, para guardar o imprimir a tamaño real."""
from __future__ import annotations

import os

from PySide6.QtCore import QMarginsF, QPointF, QRectF, QSettings, QSizeF, Qt
from PySide6.QtGui import QColor, QFont, QPageLayout, QPageSize, QPainter, QPen
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFileDialog, QFrame, QHBoxLayout, QLabel, QMessageBox, QPushButton, QScrollArea, QVBoxLayout,
                               QWidget)

import tattoo.styles as ST
import theme as T
import workspaces.view_kit as VK
from tattoo import placement as PL
from tattoo import sheets as SH
from textos import claro

KEY = "tattoo/stencil_mirror"


class _Preview(QWidget):
    def __init__(self, page):
        super().__init__()
        self.page, self.color = page, QColor(VK.space_color(VK._ws("tattoo")))
        self.setAccessibleName("Vista de la hoja")

    def paintEvent(self, _e) -> None:
        g = self.page
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(T.SURFACE_3))
        pages = g.plan["pages"] if g.plan else []
        if not pages:
            p.setPen(QColor(T.MUTED))
            p.drawText(self.rect(), Qt.AlignCenter, "Nada que imprimir: añade un ancho que quepa en el papel.")
            return
        _n, pw, ph = SH.PAPERS[g.paper]
        cols = 1 if len(pages) == 1 else 2
        rows = -(-len(pages) // cols)
        k = min((self.width() - 24 * (cols + 1)) / (pw * cols), (self.height() - 40 * (rows + 1)) / (ph * rows))
        x0 = (self.width() - cols * pw * k - 24 * (cols - 1)) / 2
        for i, items in enumerate(pages):
            x, y = x0 + (i % cols) * (pw * k + 24), 28 + (i // cols) * (ph * k + 40)
            p.save()
            p.translate(x, y)
            p.scale(k, k)
            p.setClipRect(QRectF(0, 0, pw, ph))
            SH.paint(p, items, g.sizes, g.view_pics, g.name, g.mirror.isChecked(), g.paper, (i + 1, len(pages)))
            for it in items:
                if abs(it["w"] - g.here) < 0.06:                                             # el del 3D: este marco no se imprime
                    p.setPen(QPen(self.color, 1.6 / k))
                    p.setBrush(Qt.NoBrush)
                    p.drawRoundedRect(QRectF(it["x"] - 1.5, it["y"] - 1.5, it["w"] + 3, it["h"] + 3), 1.5, 1.5)
            p.restore()
        p.setPen(QColor(T.MUTED))
        p.drawText(QRectF(0, self.height() - 26, self.width(), 20), Qt.AlignCenter,
                   f"{len(pages)} hoja{'s' if len(pages) > 1 else ''} · en papel, todo a tamaño real · el marco de color no se imprime")


class MirrorDialog(QDialog):
    """La primera vez: cómo hace el stencil quien tatúa."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("¿Cómo haces tú el stencil?")
        self.value: bool | None = None
        v = QVBoxLayout(self)
        v.setContentsMargins(24, 20, 24, 20)
        v.setSpacing(12)
        t = QLabel("¿Cómo haces tú el stencil?")
        t.setObjectName("h1")
        v.addWidget(t)
        v.addWidget(VK.note("Elige cómo tiene que salir la hoja de la impresora.", "muted"))
        h = QHBoxLayout()
        self.b = {}
        for mirror, name, text in ((False, "Tal cual", "Se lee del derecho en el papel."), (True, "Del revés, en espejo", "Se lee del revés en el papel, para calcar por contacto.")):
            c = QVBoxLayout()
            c.addWidget(_Sample(mirror))
            b = QPushButton(name)
            b.setObjectName("ghost")
            b.clicked.connect(lambda _=False, m=mirror: self._take(m))
            c.addWidget(b)
            n = VK.note(text, "muted")
            n.setAlignment(Qt.AlignCenter)
            c.addWidget(n)
            self.b[mirror] = b
            h.addLayout(c)
        v.addLayout(h)
        v.addWidget(VK.note("Solo se pregunta la primera vez. Se recuerda, y lo cambias cuando quieras con «En espejo».", "faint"))

    def _take(self, m: bool) -> None:
        self.value = m
        self.accept()


class _Sample(QWidget):
    """Una hoja pequeña con una flor y su nombre, para que se vea qué quiere decir «en espejo»."""

    def __init__(self, mirror: bool):
        super().__init__()
        self.mirror = mirror
        self.setFixedSize(230, 150)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor(T.WHITE))
        if self.mirror:
            p.translate(self.width(), 0)
            p.scale(-1, 1)
        p.setPen(QPen(QColor(T.INK), 2))
        p.save()
        p.translate(66, 58)
        for _i in range(6):
            p.rotate(60)
            p.drawEllipse(QPointF(0, -23), 9, 16)
        p.drawEllipse(QPointF(0, 0), 7, 7)
        p.restore()
        p.drawLine(QPointF(66, 97), QPointF(66, 136))
        p.drawArc(QRectF(66, 100, 34, 28), 90 * 16, 90 * 16)
        f = QFont(self.font())
        f.setPixelSize(38)
        f.setItalic(True)
        p.setFont(f)
        p.drawText(QRectF(112, 40, 110, 60), Qt.AlignLeft | Qt.AlignVCenter, "Flor")


class SheetPage(QWidget):
    def __init__(self, page):
        super().__init__()
        self.page = page
        self.qs = QSettings("PhootFlow", "PhootFlow")
        self.p, self.plan, self.sizes, self.view_pics, self.pic = None, None, [], [], None
        self.widths: list[float] = []
        self.name, self.here, self.paper = "", 0.0, "a4_h"
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        bar = QFrame()
        bar.setObjectName("wsBand")
        h = QHBoxLayout(bar)
        h.setContentsMargins(12, 7, 12, 7)
        b = VK.button("‹ Volver a colocar", "ghost")
        b.clicked.connect(page.close_sheet)
        h.addWidget(b)
        t = QLabel("Hoja para el stencil")
        t.setObjectName("h1")
        h.addWidget(t)
        h.addStretch(1)
        self.c_paper = QComboBox()
        for k, x in SH.PAPERS.items():
            self.c_paper.addItem(x[0], k)
        self.c_paper.setAccessibleName("Papel")
        self.c_paper.activated.connect(lambda _: self._set_paper(self.c_paper.currentData()))
        h.addWidget(self.c_paper)
        v.addWidget(bar)
        row = QHBoxLayout()
        row.setSpacing(0)
        self.view = _Preview(self)
        row.addWidget(self.view, 1)
        side = QWidget()
        side.setFixedWidth(330)
        side.setObjectName("sidebar")
        side.setAttribute(Qt.WA_StyledBackground, True)
        side.setProperty("assistantAvoid", True)
        s = QVBoxLayout(side)
        s.setContentsMargins(16, 14, 16, 14)
        s.setSpacing(9)
        self.t_sizes = QLabel("Tamaños")
        self.t_sizes.setObjectName("h1")
        s.addWidget(self.t_sizes)
        h = QHBoxLayout()
        h.addWidget(VK.note("De mayor a menor", "muted"), 1)
        self.b_add = VK.button("Añadir un ancho", "ghost", "plus")
        self.b_add.clicked.connect(self.add)
        h.addWidget(self.b_add)
        s.addLayout(h)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.NoFrame)
        w = QWidget()
        self.rows = QVBoxLayout(w)
        self.rows.setContentsMargins(0, 0, 0, 0)
        self.rows.setSpacing(8)
        sc.setWidget(w)
        s.addWidget(sc, 1)
        self.mirror = QCheckBox("En espejo")
        self.mirror.toggled.connect(self._mirrored)
        s.addWidget(self.mirror)
        s.addWidget(VK.note("Imprime al 100 % y mide la regla. Si no mide 50 mm, la impresora ha cambiado el tamaño y la hoja no vale.", "warn"))
        self.old = VK.note("", "warn")
        s.addWidget(self.old)
        h = QHBoxLayout()
        self.b_png = VK.button("Guardar PNG…", "ghost", "save")
        self.b_png.clicked.connect(self.save)
        self.b_print = VK.button("Imprimir…", "primary")
        self.b_print.clicked.connect(self.print_it)
        h.addWidget(self.b_png)
        h.addWidget(self.b_print, 1)
        s.addLayout(h)
        row.addWidget(side)
        v.addLayout(row, 1)

    # ------------------------------------------------------------------
    def load(self, p: dict) -> None:
        self.p, self.name, self.here = p, p["name"], p["size_mm"][0]
        kept = p.get("sheet") if isinstance(p.get("sheet"), dict) else {}
        ws = [float(w) for w in kept.get("widths") or [] if isinstance(w, (int, float)) and 3 <= w <= PL.MAX_SIDE]
        self.widths = ws if any(abs(w - self.here) < 0.06 for w in ws) else (ws + [self.here] if ws else SH.start_widths(self.here))
        self.paper = kept.get("paper") if kept.get("paper") in SH.PAPERS else "a4_h"
        self.c_paper.setCurrentIndex(self.c_paper.findData(self.paper))
        try:
            self.pic = PL.picture(self.page.doc, p, 3200 / max(p["size_mm"]), self.page.folder())[0]
        except (PL.SurfaceError, OSError, ValueError) as e:
            self.pic = None
            QMessageBox.warning(self, "TATTOO STUDIO", claro(e))
        self.thin = SH.thinnest(self.pic, 1.0) if self.pic is not None else 0.0                # por cada mm de ancho
        self.min_line = ST.get(self.page.view.cfg, self.page.doc["style"])["stencil"]["min_line_mm"]
        if self.qs.value(KEY) is None:
            m = self._ask_mirror()
            if m is not None:
                self.qs.setValue(KEY, "1" if m else "0")
        self.mirror.blockSignals(True)
        self.mirror.setChecked(str(self.qs.value(KEY, "0")) == "1")
        self.mirror.blockSignals(False)
        self.lay_out()

    def _ask_mirror(self) -> bool | None:
        d = MirrorDialog(self)
        d.exec()
        return d.value

    def _mirrored(self, on: bool) -> None:
        self.qs.setValue(KEY, "1" if on else "0")
        self.view.update()

    def lay_out(self) -> None:
        self.widths = sorted({round(w, 1) for w in self.widths}, reverse=True)[:SH.MAX_SIZES]
        k = self.p["size_mm"][1] / self.p["size_mm"][0]
        self.sizes = [(w, w * k) for w in self.widths]
        self.plan = SH.arrange(self.sizes, self.paper) if self.pic is not None else {"pages": [], "big": []}
        if self.pic is not None:
            full = SH.image(self.pic)                                                        # reducido aquí: al pintarlo pequeño se perderían líneas
            self.view_pics = [full.scaledToWidth(min(full.width(), max(60, round(w * 5))), Qt.SmoothTransformation) for w, _h in self.sizes]
        self.t_sizes.setText(f"Tamaños · {len(self.sizes)}")
        VK.clear_layout(self.rows)
        for i, (w, h) in enumerate(self.sizes):
            self.rows.addWidget(self._row(i, w, h))
        self.rows.addStretch(1)
        self.b_add.setEnabled(len(self.sizes) < SH.MAX_SIZES)
        for b in (self.b_png, self.b_print):
            b.setEnabled(bool(self.plan["pages"]))
        st = {PL.sheet_state(self.p, s) for s in PL.sheets(self.page.doc, self.p)}
        self.old.setText("Hay una hoja guardada de una versión anterior del dibujo. No se ha tocado: guarda otra si la necesitas." if "old" in st else "")
        self.old.setVisible("old" in st)
        self.view.update()

    def _row(self, i: int, w: float, h: float) -> QWidget:
        f = VK.Card()
        f.lay.setContentsMargins(10, 8, 8, 8)
        r = QHBoxLayout()
        a = QLabel(SH.letter(i))
        a.setObjectName("h1")
        r.addWidget(a)
        s = QDoubleSpinBox(decimals=0 if abs(w - round(w)) < 0.05 else 1, minimum=3, maximum=PL.MAX_SIDE, value=w, suffix=" mm")
        s.setKeyboardTracking(False)
        s.setFixedWidth(88)
        s.setAccessibleName(f"Ancho {SH.letter(i)}")
        s.editingFinished.connect(lambda: self._resize(i, s.value()))
        r.addWidget(s)
        r.addWidget(VK.note(f"× {h:.0f} mm", "muted"), 1)
        if abs(w - self.here) < 0.06:
            t = QLabel("EN EL 3D")
            t.setObjectName("chipAccent")
            r.addWidget(t)
        else:
            u = VK.button("Usar", "small", tip="El tatuaje del 3D pasa a este tamaño, en el mismo sitio")
            u.setEnabled(not self.p["locked"])
            u.clicked.connect(lambda: self.use(w))
            r.addWidget(u)
        x = VK.button("×", "flat")
        x.setAccessibleName(f"Quitar {SH.letter(i)}")
        x.setEnabled(len(self.sizes) > 1)
        x.clicked.connect(lambda: self.drop(w))
        r.addWidget(x)
        f.add(r)
        if i in self.plan["big"]:
            f.add(VK.note("No cabe en este papel: elige uno mayor o quítalo.", "warn"))
        elif 0 < self.thin * w < self.min_line:
            f.add(VK.note(f"Líneas de {self.thin * w:.2f} mm: demasiado finas".replace(".", ","), "warn"))
        return f

    def _keep(self) -> None:
        """Se recuerda con el tatuaje, sin gastar un paso de Ctrl+Z."""
        self.p["sheet"] = {"widths": list(self.widths), "paper": self.paper}
        self.page.view.quiet_change()

    def _set_paper(self, k: str) -> None:
        self.paper = k
        self.lay_out()
        self._keep()

    def add(self) -> None:
        w = max(5.0, round(min(self.widths) * 0.75 / 5) * 5)
        if any(abs(w - x) < 0.06 for x in self.widths):
            w = max(self.widths) + 10
        self.widths.append(w)
        self.lay_out()
        self._keep()

    def drop(self, w: float) -> None:
        self.widths.remove(w)
        self.lay_out()
        self._keep()

    def _resize(self, i: int, w: float) -> None:
        if i < len(self.widths) and abs(self.widths[i] - w) > 0.04:
            self.widths[i] = w
            self.lay_out()
            self._keep()

    def use(self, w: float) -> None:
        """El tatuaje del 3D pasa a ese tamaño, en el mismo sitio."""
        try:
            PL.change(self.page.map(), self.p["id"], w_mm=w)
        except PL.SurfaceError as e:
            QMessageBox.warning(self, "TATTOO STUDIO", claro(e))
            return
        self.here = w
        self.page.view._changed("Cambiar el tamaño")
        self.lay_out()

    # ------------------------------------------------------------------ sacar
    def _pics(self, dpi: int) -> list:
        """El dibujo a la resolución del papel, uno por tamaño."""
        out = []
        for w, h in self.sizes:
            q = {**self.p, "size_mm": [w, h]}
            try:
                out.append(SH.image(PL.picture(self.page.doc, q, min(dpi / 25.4, 6000 / max(w, h)), self.page.folder())[0]))
            except PL.SurfaceError:
                out.append(self.view_pics[0])
        return out

    def save(self) -> None:
        f, _ = QFileDialog.getSaveFileName(self, "Guardar la hoja", f"{self.name} - stencil.png", "PNG (*.png)")
        if not f:
            return
        try:
            files = SH.save(f, self.plan, self.sizes, self._pics(SH.DPI), self.name, self.mirror.isChecked(), self.paper)
        except OSError as e:
            QMessageBox.warning(self, "TATTOO STUDIO", claro(e))
            return
        for x in files:
            PL.note_sheet(self.page.doc, self.p, x, self.mirror.isChecked(), self.widths)
        self.page.view._changed("Guardar la hoja del stencil")
        self.page.view._refresh_project()
        self.lay_out()

    def print_it(self) -> None:
        from PySide6.QtPrintSupport import QPrintDialog, QPrinter
        pr = QPrinter(QPrinter.HighResolution)
        self.set_page(pr)
        pr.setDocName(f"{self.name} - stencil")
        if QPrintDialog(pr, self).exec() != QDialog.Accepted:
            return
        self.set_page(pr)                                                                    # el diálogo puede haber cambiado el papel
        if not self.print_to(pr):
            QMessageBox.warning(self, "TATTOO STUDIO", "No se ha podido imprimir.")

    def set_page(self, pr) -> None:
        _n, w, h = SH.PAPERS[self.paper]
        size = QPageSize(QSizeF(min(w, h), max(w, h)), QPageSize.Millimeter, "", QPageSize.FuzzyMatch)
        pr.setPageLayout(QPageLayout(size, QPageLayout.Landscape if w > h else QPageLayout.Portrait, QMarginsF(0, 0, 0, 0)))
        pr.setFullPage(True)

    def print_to(self, pr) -> bool:
        """A tamaño real: los milímetros salen de los puntos de la impresora, nunca de «ajustar a la página»."""
        pics, p = self._pics(min(600, pr.resolution())), QPainter()
        if not p.begin(pr):
            return False
        k = pr.resolution() / 25.4
        for i, items in enumerate(self.plan["pages"]):
            if i:
                pr.newPage()
            p.save()
            p.scale(k, k)
            SH.paint(p, items, self.sizes, pics, self.name, self.mirror.isChecked(), self.paper, (i + 1, len(self.plan["pages"])))
            p.restore()
        return p.end()
