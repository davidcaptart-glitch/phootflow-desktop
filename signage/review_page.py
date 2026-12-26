"""SIGNAGE STUDIO · Página «Revisión y archivos» (lámina aprobada SignageProduccion, 6).

A la izquierda, lo que impide fabricar y lo que conviene mirar, cada cosa con su botón; a la derecha, qué sale para el taller y qué solo sirve para enseñar.
«Guardar para el taller» no se puede pulsar mientras algo lo impida: para enseñar está la prueba."""
from __future__ import annotations

import copy
import os
import threading
import time

from PySide6.QtCore import Qt, QThread, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QFileDialog, QFrame, QHBoxLayout, QLabel, QScrollArea, QVBoxLayout, QWidget

import icons as I
import production as PR
import theme as T
import workspaces.view_kit as VK
from signage import page_kit as PK
from signage import panels as PN
from signage import produce as PD
from signage import review as RV
from signage import store as SS
from textos import claro

SHOP = (("panels", "save", "PDF por paños, a tamaño real", "Con número, corte y marcas de unión"),
        ("vinyl", "vector", "Vinilo de corte", "Letras y franjas en trazados: PDF, SVG y DXF"),
        ("mount", "tec_dim", "Hoja para quien lo coloca", "Orden de los paños y distancias desde las puertas"))


class _Make(QThread):
    step = Signal(str)

    def __init__(self, fn):
        super().__init__()
        self.fn, self.out, self.error = fn, None, None
        self.stop = threading.Event()

    def run(self) -> None:
        try:
            self.out = self.fn(lambda _k, name: self.step.emit(name), self.stop)
        except Exception as e:                       # noqa: BLE001 — se cuenta en la ventana
            self.error = e


class FileRow(QFrame):
    def __init__(self, icon: str, title: str, more: str, state: str, tint: str, last: bool, fn=None, tip: str = ""):
        super().__init__()
        self.state, self.fn = state, fn
        self.setObjectName("sgFile")
        self.setStyleSheet(f"QFrame#sgFile {{ border: none; {'' if last else f'border-bottom: 1px solid {T.LINE};'} }}")
        self.setToolTip(tip)
        if fn:
            self.setCursor(Qt.PointingHandCursor)
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 8, 0, 8)
        h.setSpacing(12)
        ic = QLabel()
        ic.setPixmap(I.icon(icon, 18, tint).pixmap(18, 18))
        h.addWidget(ic)
        v = QVBoxLayout()
        v.setSpacing(2)
        v.addWidget(PK.text(title, T.TEXT_STRONG, 13, True))
        v.addWidget(PK.text(more, T.MUTED, 12))
        h.addLayout(v, 1)
        h.addWidget(PK.text(state, tint, 12, True, wrap=False))

    def mousePressEvent(self, e) -> None:
        if self.fn:
            self.fn()


class ReviewPage(PK.WorkPage):
    def __init__(self, view):
        super().__init__(view, "Revisión y archivos", " ", need="sheet")
        self.b_proof = self.ghost("Guardar la prueba", tip="Un PDF a escala 1:10 para enseñar o repasar: lleva «No apta para producción» en cada hoja")
        self.b_proof.clicked.connect(lambda: self.v.export_proof())
        self.b_make = self.primary("Guardar para el taller")
        self.b_make.clicked.connect(lambda: self.make() if self.work is None else self.work.stop.set())
        self.cards: list[dict] = []
        self.said: list[PK.Notice] = []
        self.got: dict = {}
        self.work: _Make | None = None
        b = QVBoxLayout(self.body)
        b.setContentsMargins(0, 0, 0, 0)
        b.setSpacing(12)
        two = QHBoxLayout()
        two.setSpacing(22)
        left = QVBoxLayout()
        left.setSpacing(8)
        left.addWidget(PK.cap("Antes de fabricar"))
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QScrollArea.NoFrame)
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        box = QWidget()
        self.list = QVBoxLayout(box)
        self.list.setContentsMargins(0, 0, 8, 0)
        self.list.setSpacing(9)
        sc.setWidget(box)
        left.addWidget(sc, 1)
        two.addLayout(left, 1)
        right = QVBoxLayout()
        right.setSpacing(8)
        self.shop, self.show_ = VK.Card(), VK.Card()
        for head, card in (("Para el taller", self.shop), ("Solo para enseñar", self.show_)):
            card.lay.setContentsMargins(16, 4, 16, 4)
            card.lay.setSpacing(0)
            right.addWidget(PK.cap(head))
            right.addWidget(card)
            right.addSpacing(6)
        self.last = QWidget()
        lh = QHBoxLayout(self.last)
        lh.setContentsMargins(0, 0, 0, 0)
        self.last_text = PK.text("", T.MUTED, 12)
        lh.addWidget(self.last_text, 1)
        self.b_open = VK.button("Abrir la carpeta", "ghost")
        self.b_open.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(self.rec["folder"])))
        lh.addWidget(self.b_open)
        right.addWidget(self.last)
        right.addStretch(1)
        two.addLayout(right, 1)
        b.addLayout(two, 1)
        band = VK.Card()
        band.lay.setContentsMargins(16, 10, 16, 10)
        h = QHBoxLayout()
        h.setSpacing(14)
        ic = QLabel()
        ic.setPixmap(I.icon("shield", 20, PK.color()).pixmap(20, 20))
        h.addWidget(ic)
        t = QVBoxLayout()
        t.setSpacing(2)
        t.addWidget(PK.text("Aunque todo esté en verde, imprime antes un trozo y pruébalo en el vehículo.", T.TEXT_STRONG, 13, True))
        t.addWidget(PK.text("PhootFlow no sabe cuánto se estira el vinilo en las curvas, los remaches ni los hundidos de la chapa.", T.MUTED, 12))
        h.addLayout(t, 1)
        band.add(h)
        b.addWidget(band)

    # --- al día
    def profile(self) -> dict:
        return self.v.profiles.get(self.doc["production"]["profile"])

    def fill_page(self) -> None:
        v = self.v._project_vehicle()
        self.sheets = PN.faces(self.v.cfg, self.doc, self.var, v)
        self.got = PD.check(self.v.cfg, self.doc, self.var, self.profile(), cache=self.v.gcache) if self.sheets else {}
        self.cards = RV.cards(v, self.sheets, self.got)
        VK.clear_layout(self.list)
        self.said = []
        for c in self.cards:
            n = PK.Notice(c["kind"], c["title"], c["more"], [(c["button"], lambda c=c: self.go(*c["go"]))])
            self.said.append(n)
            self.list.addWidget(n)
        if not self.cards:
            n = PK.Notice("ok", "Todo listo para fabricar", "Las medidas están comprobadas y nada pisa donde no debe.") if self.got else \
                PK.Notice("info", "Ninguna cara tiene nada que imprimir", "Pon el rótulo en la lámina y vuelve aquí.")
            self.said.append(n)
            self.list.addWidget(n)
        self.list.addStretch(1)
        self.sub.setText(RV.summary(self.cards) if self.got else "Sin nada que imprimir")
        wait = RV.files_state(self.cards) if self.got else "Falta el rótulo"
        self.b_make.setEnabled(not wait and self.work is None)
        self.b_make.setToolTip("Antes hay que arreglar lo que está en rojo" if wait else "Todos los archivos, en una carpeta nueva")
        VK.clear_layout(self.shop.lay)
        big = [f for f, x in self.got.items() if x.scale > 1]                 # un paño de más de 5 m no cabe en un PDF a tamaño real
        words = {"panels": ("PDF por paños, a escala 1:10" if len(big) == len(self.got) else "PDF por paños, a tamaño real y a 1:10",
                              "Un paño de más de 5 m no cabe a tamaño real: se imprime al 1000 %")} if big else {}
        self.files = [FileRow(ic, *words.get(k, (a, m)), wait or "Listo", T.WARN if wait else T.OK, i == len(SHOP) - 1)
                      for i, (k, ic, a, m) in enumerate(SHOP)]
        VK.clear_layout(self.show_.lay)
        can = bool(self.got)
        self.shows = [FileRow("part3d", "Imágenes en 3D", "Nunca se fabrica con ellas", "Listas" if can else wait, T.OK if can else T.WARN, False,
                              lambda: self.v.show_section("look3d"), "Se guardan en «Vista 3D»"),
                      FileRow("save", "Prueba en PDF, a escala 1:10", "Con «No apta para producción» en cada hoja", "Lista" if can else wait, T.OK if can else T.WARN, True,
                              (lambda: self.v.export_proof()) if can else None, "Guardar la prueba")]
        for w in self.files:
            self.shop.add(w)
        for w in self.shows:
            self.show_.add(w)
        self._last()

    def _last(self) -> None:
        self.rec = next((r for r in reversed(self.doc["exports"]) if r.get("variant") == self.var["id"] and r.get("folder")), None)
        self.last.setVisible(self.rec is not None)
        if self.rec is None:
            return
        st = PD.state(self.v.cfg, self.doc, self.rec, self.profile())
        when = time.strftime("%d/%m/%Y a las %H:%M", time.localtime(self.rec.get("when") or 0))
        self.last_text.setText(f"Guardado el {when}. " + {"ok": "Sigue siendo lo que hay en la lámina.", "missing": "Los archivos ya no están donde se guardaron.",
                                                         "modified": "El rótulo o las medidas han cambiado desde entonces: vuelve a guardarlo."}[st])
        self.last_text.setStyleSheet(self.last_text.styleSheet().replace(T.MUTED, T.WARN) if st != "ok" else self.last_text.styleSheet().replace(T.WARN, T.MUTED))
        self.b_open.setEnabled(st != "missing")

    # --- cada botón, a su sitio
    def go(self, what: str, face: str = "", el: str = "") -> None:
        if what == "icc":
            self.pick_icc()
            return
        if what == "panels" and face:
            self.v.panels.face = face
        if what == "measure" and face:
            self.v.measure.face = face
        self.v.show_section({"panels": "production"}.get(what, what))
        if what == "design" and face:
            self.v.pick_face(face)
        if what == "move3d":
            p = self.v.move3d
            if p.has(face):
                p.show_el(face, {"id": el})

    def pick_icc(self, path: str | None = None) -> bool:
        if path is None:
            if not self.v.ask:
                return False
            path, _ = QFileDialog.getOpenFileName(self, "Perfil de color de la imprenta", "", "Perfil de color (*.icc *.icm)")
            if not path:
                return False
        info = PR.icc_info(path)
        if not info["ok"] or info["space"] != "CMYK":
            self.v._warn("Ese archivo no es un perfil de color que se pueda leer." if not info["ok"] else
                         "Ese perfil es de pantalla o de foto. Hace falta el de su máquina, en CMYK: pídeselo a tu taller.")
            return False
        self.doc["production"]["icc"] = path
        self.v._changed("Perfil de color de la imprenta")
        self.fill_page()
        return True

    # --- guardar
    def make(self, folder: str | None = None) -> bool:
        if self.work is not None or not self.b_make.isEnabled():
            return False
        if folder is None and self.v.ask:
            folder = QFileDialog.getExistingDirectory(self, "Dónde guardar los archivos para el taller", SS.output_dir(self.v.cfg, self.doc["id"]))
            if not folder:
                return False
        doc, pro, cfg = self.doc, self.profile(), self.v.cfg
        now, var = copy.deepcopy(doc), copy.deepcopy(self.var)               # lo que se guarda es lo de ahora, aunque se siga tocando

        def fn(progress, stop):
            return PD.produce(cfg, now, var, pro, folder=folder, progress=progress, cancel=stop)
        self.work = _Make(fn)
        if not self.v.ask:
            self.work.run()
            return self._made(doc)
        self.b_make.setText("Cancelar")
        self.work.step.connect(lambda n: self.v.saved_lbl.setText(f"Preparando los archivos: {n.lower()}…"))
        self.work.finished.connect(lambda: self._made(doc))
        self.work.start()
        return True

    def _made(self, doc: dict) -> bool:
        w, self.work = self.work, None
        self.b_make.setText("Guardar para el taller")
        if w is None:
            return False
        if w.error is not None:
            self.v.saved_lbl.setText("Cancelado: no se ha guardado nada" if isinstance(w.error, InterruptedError) else "No se ha guardado nada")
            if not isinstance(w.error, InterruptedError):
                self.v._warn(claro(w.error))
        elif self.doc is not None and self.doc["id"] == doc["id"]:
            self.doc["exports"].append(w.out)
            self.v._changed("Archivos para el taller")
            self.v.save_now()
            self.v.saved_lbl.setText("Guardado para el taller: " + os.path.basename(w.out["folder"]))
        if self.doc is not None:
            self.refresh()
        return w.error is None

    def release(self) -> None:
        if self.work is not None:
            self.work.stop.set()
            self.work.wait()
            self.work = None
