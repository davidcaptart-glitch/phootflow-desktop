"""SIGNAGE STUDIO · Página «Propuestas para el cliente» (lámina aprobada SignageProduccion, 3).

Todas las propuestas desde el mismo sitio, cuáles se enseñan, qué recibe el cliente y cómo. «Preparar el envío ›» abre la hoja común de
proponer (`proposals_ui.ProposeSheet`): a quién, la comprobación de quién sale, la caducidad y las respuestas son las de siempre."""
from __future__ import annotations

import os
import time

from PySide6.QtCore import QBuffer, QEvent, QIODevice, QPoint, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (QApplication, QButtonGroup, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QMenu, QSizePolicy, QVBoxLayout,
                               QWidget)

import icons as I
import theme as T
import ui as UI
import workspaces.view_kit as VK
from proposals_ui import ProposeSheet
from signage import client as CL
from signage import look_page as LP
from signage import model as SM
from signage import page_kit as PK
from signage import sheet as SH
from signage import stage3d as S3
from textos import claro

PIC = (1200, 712)
WAIT = "Preparando el vehículo…"
LINK = ("El cliente ve «Propuesta 1», «Propuesta 2»…, comenta y elige una. Tú confirmas su elección.")
PDF = ("Una hoja por propuesta para enseñarla o mandarla tú. Lo que te conteste no llega aquí solo: cuando elija, apruébala en Proyecto.")


class ClientSheet(ProposeSheet):
    """La hoja común, solo con las propuestas de este proyecto marcadas para enseñar."""
    WORD = "propuesta"

    def __init__(self, *a, of=None, **kw):
        self.of: dict = of or {}
        super().__init__(*a, **kw)

    def branches(self) -> list[dict]:
        order = {b: i for i, b in enumerate(self.of)}
        return sorted((dict(b, is_main=False) for b in super().branches() if b["id"] in self.of), key=lambda b: order[b["id"]])


class Picture(QWidget):
    clicked = Signal()

    def __init__(self):
        super().__init__()
        self.pix, self.words = QPixmap(), WAIT
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMinimumHeight(190)
        self.setCursor(Qt.PointingHandCursor)
        self.tag = LP.Tag(self)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        r = QRectF(self.rect())
        path = QPainterPath()
        path.addRoundedRect(r.adjusted(0, 0, 0, 12), 11, 11)
        p.setClipPath(path)
        p.fillRect(r, QColor(T.SURFACE_3 if self.pix.isNull() else "#E9ECF1"))
        if self.pix.isNull():
            p.setPen(QColor(T.MUTED))
            p.drawText(r.adjusted(20, 30, -20, -10), int(Qt.AlignCenter) | int(Qt.TextWordWrap), self.words)
            return
        k = max(r.width() / self.pix.width(), r.height() / self.pix.height())
        w, h = self.pix.width() * k, self.pix.height() * k
        p.drawPixmap(QRectF(r.center().x() - w / 2, r.center().y() - h / 2, w, h), self.pix, QRectF(self.pix.rect()))

    def mousePressEvent(self, _e) -> None:
        self.clicked.emit()


class Card(QFrame):
    def __init__(self, page, var: dict, design: bool):
        super().__init__()
        self.setObjectName("sgProp")
        on = page.doc["active_variant"] == var["id"]
        self.setStyleSheet(f"QFrame#sgProp {{ background: {T.SURFACE_2}; border-radius: 12px; border: {2 if on else 1}px solid "
                           f"{PK.color() if on else T.LINE}; }}")
        v = QVBoxLayout(self)
        v.setContentsMargins(2, 2, 2, 2)
        v.setSpacing(0)
        self.pic = Picture()
        self.pic.tag.setVisible(design)
        self.pic.clicked.connect(lambda: page.v.activate_variant(var["id"]))
        v.addWidget(self.pic, 1)
        row = QHBoxLayout()
        row.setContentsMargins(14, 8, 14, 9)
        row.setSpacing(10)
        if SM.is_locked(var):
            lock = PK.text("", wrap=False)
            lock.setPixmap(I.icon("lock", 15, PK.color()).pixmap(15, 15))
            lock.setToolTip("Aprobada: queda bloqueada")
            row.addWidget(lock)
        row.addWidget(PK.text(var["name"], T.TEXT_STRONG, 14, True, wrap=False))
        note = PK.text((var["notes"].splitlines() or [""])[0][:60], T.MUTED, 12.5, wrap=False)
        note.setMinimumWidth(10)
        row.addWidget(note, 1)
        self.show_box = PK.check("Enseñar", var["show"] and design, "" if design else "Todavía no tiene nada puesto")
        self.show_box.setEnabled(design)
        self.show_box.toggled.connect(lambda x: page.set_show(var["id"], x))
        row.addWidget(self.show_box)
        v.addLayout(row)


class ClientPage(PK.WorkPage):
    def __init__(self, view):
        super().__init__(view, "Propuestas para el cliente", "Las dos desde el mismo sitio, para compararlas bien", picker=False)
        self.b_more = self.ghost("Otra propuesta", "plus")
        m = QMenu(self.b_more)
        m.addAction("Copiar la elegida para cambiarla", lambda: self.another(True))
        m.addAction("Empezar una en blanco", lambda: self.another(False))
        self.b_more.setMenu(m)
        self.b_send = self.primary("Preparar el envío ›")
        self.b_send.clicked.connect(lambda: self.v.show_section("design") if self.empty else self.prepare())
        self.empty = False
        self.cards: dict[str, Card] = {}
        self.pix: dict = {}                      # {propuesta: (huella de lo pintado, QPixmap, PNG pequeño)}
        self.sheet: ClientSheet | None = None
        self.drive_factory = None                # las pruebas, un Drive simulado
        self.catalog = None
        self.own_store = None
        self.waiting, self.live = False, None
        b = QVBoxLayout(self.body)
        b.setContentsMargins(0, 0, 0, 0)
        b.setSpacing(14)
        self.answer = QVBoxLayout()
        b.addLayout(self.answer)
        self.grid = QGridLayout()
        self.grid.setHorizontalSpacing(22)
        self.grid.setVerticalSpacing(16)
        b.addLayout(self.grid, 1)
        two = QHBoxLayout()
        two.setSpacing(22)
        c1, c2 = VK.Card("Qué recibe el cliente"), VK.Card("Cómo")
        self.takes = {}
        for k, words in (("views", "Cinco vistas de cada propuesta"), ("flats", "Los cuatro lados en plano, con medidas"),
                         ("notice", "El aviso de que las medidas son orientativas")):
            c = PK.check(words, True)
            c.toggled.connect(lambda on, k=k: self.set_take(k, on))
            c1.add(c)
            self.takes[k] = c
        c1.lay.addStretch(1)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.how_g, self.how = QButtonGroup(self), {}
        for k, words in (("link", "Enlace para comentar"), ("pdf", "PDF")):
            x = UI.chip(words)
            x.clicked.connect(lambda _=False, k=k: self.set_how(k))
            self.how_g.addButton(x)
            self.how[k] = x
            row.addWidget(x)
        row.addStretch(1)
        c2.add(row)
        self.how_text = PK.text("", T.MUTED, 12.5)
        c2.add(self.how_text)
        c2.lay.addStretch(1)
        two.addWidget(c1, 1)
        two.addWidget(c2, 1)
        b.addLayout(two)
        b.addWidget(PK.Notice("info", "Cuando el cliente aprueba, esa propuesta queda bloqueada.",
                              "Para cambiarla se hace una copia: así lo que se fabrica es lo que aprobó."))
        self.later = QTimer(self, singleShot=True, interval=30, timeout=self._paint_next)
        self.todo: list = []
        view.cars.ready.connect(self._ready)
        view.installEventFilter(self)

    # --- al día
    def fill_page(self) -> None:
        doc = self.doc
        VK.clear_layout(self.grid)
        self.cards, self.todo = {}, []
        vs = doc["variants"]
        cols = 2 if len(vs) < 3 else 3
        for i in range(3):
            self.grid.setColumnStretch(i, 1 if i < cols else 0)
        for i, var in enumerate(vs):
            design = CL.has_design(self.v.cfg, doc, var)
            c = self.cards[var["id"]] = Card(self, var, design)
            self.grid.addWidget(c, i // cols, i % cols)
            if not design:
                c.pic.words = "Se aprobó sin ningún diseño puesto: no hay nada que enseñar." if SM.is_locked(var) else \
                    "Todavía no tiene nada puesto. Ponle el rótulo en Diseño."
                continue
            if var["id"] in self.pix:
                c.pic.pix = self.pix[var["id"]][1]
            self.v.cars.want(var["id"])
        p = doc["proposal"]
        rough = not self.measured()
        for k, c in self.takes.items():
            c.blockSignals(True)
            c.setChecked(p[k] or k == "notice" and rough)
            c.blockSignals(False)
        self.takes["notice"].setEnabled(not rough)
        self.takes["notice"].setToolTip("Con el vehículo sin medir va siempre" if rough else "")
        self.how[p["how"]].setChecked(True)
        self.how_text.setText(LINK if p["how"] == "link" else PDF)
        n = len(vs)
        self.sub.setText("Las dos desde el mismo sitio, para compararlas bien" if n == 2 else
                           "Todas desde el mismo sitio, para compararlas bien" if n > 2 else "Con dos o más, el cliente puede comparar y elegir")
        self._sent()
        self.empty = self.live is None and not any(CL.has_design(self.v.cfg, doc, x) for x in vs)
        self.b_send.setText("Falta el diseño ›" if self.empty else "Preparar el envío ›")
        self.b_send.setToolTip("Sin ningún diseño no hay nada que enviar. Te lleva a Diseño." if self.empty else "")

    def _sent(self) -> None:
        VK.clear_layout(self.answer)
        p = CL.sent(self.v.cfg, self.doc)
        self.live = p
        if p is None:
            return
        who = ", ".join(x["name"] for x in p["people"])
        if p.get("status") == "draft":
            t, more = "Hay una propuesta preparada sin enviar", f"Para {who}."
        elif p.get("applied"):
            it = next((i for i in p["items"] if i["branch"] == p["applied"]["branch"]), None)
            t, more = f"Elegida: {it['label'] if it else 'una propuesta'}", "La que eligió el cliente está bloqueada."
        else:
            t, more = f"Enviada a {who} el {time.strftime('%d/%m/%Y', time.localtime(p['created']))}", "Mira aquí lo que contesta y confirma su elección."
        self.answer.addWidget(PK.Notice("ok" if p.get("applied") else "info", t, more,
                                        [("Ver respuestas", lambda: self.prepare(True))]))

    def measured(self) -> bool:
        from signage import catalog as C
        v = self.v._project_vehicle()
        return all(C.production_ready(C.face_precision(v, f)) for f in CL.SIDES4 if f in v["faces"])

    # --- las imágenes
    def _ready(self, vid: str, car, err: str) -> None:
        c = self.cards.get(vid)
        if c is None or not self.isVisibleTo(self.v):
            return
        if car is None:
            c.pic.words = f"No se ha podido preparar el vehículo: {err}"
            c.pic.update()
            return
        self.todo.append((vid, car))
        if self.v.ask:
            self.later.start()
        else:
            self._paint_next()

    def _paint_next(self) -> None:
        if not self.todo:
            return
        vid, car = self.todo.pop(0)
        key = (car.finish, tuple(sorted(car.sigs.items())))
        c = self.cards.get(vid)
        if c is not None and (vid not in self.pix or self.pix[vid][0] != key):
            try:
                img = S3.picture(self.v.offscreen(), car, "quarter", PIC, 24, mark=False)
                buf = QBuffer()
                buf.open(QIODevice.WriteOnly)
                img.scaledToWidth(320, Qt.SmoothTransformation).save(buf, "PNG")
                self.pix[vid] = (key, QPixmap.fromImage(img), bytes(buf.data()))
            except RuntimeError:
                c.pic.words = LP.NO_GL
        if c is not None and vid in self.pix:
            c.pic.pix = self.pix[vid][1]
        if c is not None:
            c.pic.update()
        if self.todo:
            self.later.start()
        elif self.waiting and not any(x.pic.words == WAIT and x.pic.pix.isNull() for x in self.cards.values()):
            self.waiting = False
            self.v.saved_lbl.setText("")
            self.prepare()

    # --- elegir
    def set_show(self, vid: str, on: bool) -> None:
        SM.variant(self.doc, vid)["show"] = bool(on)
        self.v._changed("Enseñar al cliente", "show")

    def set_take(self, key: str, on: bool) -> None:
        p = self.doc["proposal"]
        p[key] = bool(on)
        if not p["views"] and not p["flats"]:                    # algo tiene que recibir
            other = "flats" if key == "views" else "views"
            p[other] = True
            self.takes[other].setChecked(True)
        self.v._changed("Qué recibe el cliente", "proposal")

    def set_how(self, how: str) -> None:
        self.doc["proposal"]["how"] = how
        self.how_text.setText(LINK if how == "link" else PDF)
        self.v._changed("Cómo se envía", "proposal")

    def another(self, copy: bool) -> None:
        if copy:
            self.v.duplicate_variant()
        else:
            self.v.add_variant()
        self.refresh()

    # --- enviar
    def store(self):
        import history_shell as HSH
        if HSH.store() is not None:
            return HSH.store()
        if self.own_store is None:
            from history.store import HistoryStore
            self.own_store = HistoryStore.for_cfg(self.v.cfg)
        return self.own_store

    def prepare(self, answers: bool = False) -> bool:
        """El PDF, o la hoja común de proponer (con lo ya enviado, sus respuestas)."""
        doc, vs = self.doc, CL.ready(self.v.cfg, self.doc)
        if not answers and (why := CL.why_lost(self.v.cfg, doc, vs)):
            self.v._warn(why)
            return False
        if not answers and doc["proposal"]["how"] == "pdf":
            return bool(self.save_pdf())
        if not answers and len(vs) < 2 and self.live is None:
            self.v._warn("Por enlace, el cliente elige entre dos o más. Marca otra en «Enseñar» o, si solo quieres enseñarle una, elige PDF.")
            return False
        if not answers and any(self.cards[x["id"]].pic.pix.isNull() and self.cards[x["id"]].pic.words == WAIT for x in vs):
            self.waiting = True                                  # se abre sola en cuanto estén las imágenes
            self.v.saved_lbl.setText("Preparando las imágenes…")
            return True
        self.v.save_now()
        st = self.store()
        fid, of = CL.record(self.v.cfg, st, doc, {k: x[2] for k, x in self.pix.items()})
        if doc["proposal"]["fid"] != fid:
            doc["proposal"]["fid"] = fid
            self.v._changed("Proponer al cliente", "proposal")
        self._drop_sheet()
        props = CL.SignageProposals(self.v.cfg, st, lambda: self.doc, self.v.client_chose, self.v.offscreen, self.car_of, catalog=self._catalog())
        shown = {b: v for b, v in of.items() if any(x["id"] == v for x in vs)}
        sh = self.sheet = ClientSheet(self.v.cfg, st, fid, self.v, of=shown, props=props, catalog=props.cat or False,
                                      drive_factory=self.drive_factory)
        sh.closed.connect(self._closed)
        self._place()
        sh.open()
        if sh.mode == "prepare":
            sh.show_prepare(list(shown)[:6])
        sh.show()
        sh.raise_()
        sh.setFocus()
        return True

    def car_of(self, vid: str):
        """El vehículo ya abierto de una propuesta, si no se está repintando ahora."""
        return None if self.v.cars.busy else self.v.cars.cars.get((self.doc["id"], vid))

    def _catalog(self):
        if self.catalog is None:
            try:
                from library import catalog as LC
                self.catalog = LC.Catalog.for_cfg(self.v.cfg, with_adapters=False)
            except Exception:  # noqa: BLE001 — sin LIBRARY se avisa de que no se ha podido comprobar quién sale
                self.catalog = False
        return self.catalog or None

    def _place(self) -> None:
        if self.sheet is not None:
            r, win = self.v.rect(), self.v.window()
            top, end = 52, r.height() - 12
            f = getattr(win, "frame_c", None)
            if f is not None and f.low:                          # sin meterse debajo de las barras que flotan arriba y abajo
                at = self.v.mapTo(win, QPoint(0, 0)).y()
                top, end = max(top, f.top - at + 6), min(end, win.height() - f.low - at - 6)
            self.sheet.setGeometry(max(0, (r.width() - 1240) // 2) + 12, top, min(r.width(), 1240) - 24, max(360, end - top))

    def hideEvent(self, e) -> None:
        super().hideEvent(e)
        if self.sheet is not None:                               # en otra sección no se queda encima; al volver sigue como estaba
            self.sheet.hide()

    def showEvent(self, e) -> None:
        super().showEvent(e)
        if self.sheet is not None:
            self._place()
            self.sheet.show()
            self.sheet.raise_()

    def eventFilter(self, o, e) -> bool:
        if e.type() == QEvent.Resize:
            self._place()
        return False

    def _closed(self) -> None:
        self._drop_sheet()
        if self.doc is not None:
            self.refresh()

    def _drop_sheet(self) -> None:
        sh, self.sheet = self.sheet, None
        if sh is not None:
            sh.hide()
            sh.props().close()
            sh.deleteLater()

    def save_pdf(self, path: str | None = None) -> str | None:
        vs = CL.ready(self.v.cfg, self.doc)
        if not vs:
            self.v._warn("No hay ninguna propuesta marcada con un diseño puesto.")
            return None
        self.v.save_now()
        chk = CL.check_people(self.v.cfg, self.doc, vs, self._catalog())
        if chk["blocked"]:
            why = "; ".join(f"«{SM.variant(self.doc, b)['name']}»: {', '.join(w)}" for b, w in chk["blocked"].items())
            self.v._warn(f"No se puede enseñar así. {why}. Quita esa foto o no la enseñes.")
            return None
        if chk["warnings"] and not self.v._confirm("\n".join(chk["warnings"]) + "\n\n¿Guardar el PDF igualmente?"):
            return None
        if path is None:
            if not self.v.ask:
                return None
            path, _ = QFileDialog.getSaveFileName(self, "Guardar el PDF para el cliente", f"{self.doc['name']} - propuestas.pdf", "PDF (*.pdf)")
            if not path:
                return None
        if not path.lower().endswith(".pdf"):
            path += ".pdf"
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            CL.save_pdf(self.v.cfg, self.doc, vs, path, self.v.offscreen, self.car_of)
        except (OSError, ValueError, RuntimeError) as e:
            self.v._warn(f"No se ha podido guardar el PDF: {claro(e)}")
            return None
        finally:
            QApplication.restoreOverrideCursor()
        import export_visible as EV
        EV.note_exports([path], None, "graphics")
        self.v.saved_lbl.setText(f"Guardado: {os.path.basename(path)}")
        return path

    def release(self) -> None:
        self._drop_sheet()
        if self.own_store is not None:
            self.own_store.close()
            self.own_store = None
        if self.catalog and hasattr(self.catalog, "close"):
            self.catalog.close()
        self.catalog = None
