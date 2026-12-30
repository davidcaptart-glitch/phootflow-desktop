"""REAL ESTATE STUDIO · página «Entrega» (lámina aprobada RealEstateEntrega, D-339, pantallas 5 y 6). Qt.

- **Entrega**: el orden de las fotos (se arrastra), a qué tamaño (portales, imprenta, redes, escaparate), qué le llega
  a la agencia (fotos, plano, ficha y folleto), cómo lo recibe (carpeta o enlace de Drive, 90 días) y dónde queda
  («Piso calle Olmo › Entrega › Portales › 01_salon-comedor.jpg»). PhootFlow no sube nada a los portales.
- **Revisión de la entrega**: la foto con su aviso dentro, lo que impide (un documento que se lee, marcado por el
  usuario), lo que avisa (el número del portal si solo se enseña la zona, la etiqueta energética) y lo que ya está
  bien (la ubicación fuera); la lista «Compruébalo tú» y, ya entregada, lo de después: el enlace, lo que comentó la
  agencia, quitar el enlace si se vendió y rehacer solo las fotos cambiadas. «Preparar la entrega» no se puede pulsar
  con algo que impide.

El motor es `realestate.handover`; preparar y subir van en un hilo con una copia de la propiedad.
"""
from __future__ import annotations

import copy
import os

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QGuiApplication, QIcon, QImage, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QFileDialog, QGridLayout, QHBoxLayout, QInputDialog,
                               QLabel, QListWidget, QListWidgetItem, QMenu, QPushButton, QSizePolicy, QVBoxLayout,
                               QWidget)

import realestate.delivery as DL
import realestate.handover as HO
import realestate.model as RM
import shell_inside_old as OLD
import theme as T
from realestate.marketing_view import Thumb, _chips, note
from textos import claro
from workspaces import photo_sessions as PSS
from workspaces import view_kit as VK

NO_DRIVE = "Conecta tu Drive en Ajustes › Almacenamiento y nube para mandar un enlace. La carpeta ya está preparada."
STEPS = {"setup": ("Entrega", "Qué le llega a la agencia, y cómo"),
         "review": ("Revisión de la entrega", "Antes de preparar: lo que impide, lo que avisa y lo que ya está bien")}


class OrderList(QListWidget):
    """Las fotos en el orden de la entrega: se arrastran para cambiarlo."""

    def __init__(self, on_moved):
        super().__init__()
        self.on_moved = on_moved
        self.setViewMode(QListWidget.IconMode)
        self.setFlow(QListWidget.LeftToRight)
        self.setWrapping(False)
        self.setMovement(QListWidget.Snap)
        self.setDragDropMode(QAbstractItemView.InternalMove)
        self.setDefaultDropAction(Qt.MoveAction)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setMinimumHeight(146)
        self.setMaximumHeight(340)
        self.setContextMenuPolicy(Qt.CustomContextMenu)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.lay()

    def lay(self):
        """Las fotos, tan grandes como quepan todas; con muchas, se desplazan."""
        n = max(1, self.count())
        h = max(88, min(self.height() - 58, ((self.width() - 12) // n - 14) * 2 // 3))
        self.setIconSize(QSize(h * 3 // 2, h))
        self.setGridSize(QSize(h * 3 // 2 + 14, h + 34))

    def dropEvent(self, e):
        super().dropEvent(e)
        self.on_moved([self.item(i).data(Qt.UserRole) for i in range(self.count())])


class HandoverPage:
    def __init__(self, view):
        self.view = view
        self.step = "setup"
        self.share_factory = None          # las pruebas ponen un Drive falso
        page = self.page = VK.Page(*STEPS["setup"])
        self.b_back = page.ghost("‹ Volver", None, "Volver a qué le llega a la agencia")
        self.b_back.clicked.connect(lambda: self.set_step("setup"))
        self.b_gallery = page.ghost("Galería para que elijan…", "cloud_up",
                                    "Una galería con marca de agua para que la agencia o el propietario elijan")
        self.b_gallery.clicked.connect(self.gallery)
        self.b_go = page.primary("Revisar y preparar ›")
        self.b_go.clicked.connect(self._primary)
        self._build_setup()
        self._build_review()
        page.fill()

    @property
    def doc(self):
        return self.view.doc

    def _commit(self, label):
        self.view._changed(label)
        self.view._refresh_all()

    # ================================================================ pantalla 5
    def _build_setup(self):
        box = self.setup_box = QWidget()
        v = QVBoxLayout(box)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(12)
        order = VK.Card("Orden de las fotos · arrástralas para cambiarlo")
        self.order = OrderList(self._moved)
        self.order.customContextMenuRequested.connect(self._menu)
        order.add(self.order, 1)
        self.order_hint = VK.note("Clic derecho en una foto para marcar lo que no debe verse.", "faint")
        order.add(self.order_hint)
        v.addWidget(order, 1)
        row = QHBoxLayout()
        row.setSpacing(12)
        sizes = VK.Card("A qué tamaño")
        grid = QGridLayout()
        grid.setSpacing(8)
        self.size_btn = {}
        for i, (k, s) in enumerate(HO.SIZES.items()):
            b = QPushButton(f"{s['name']}\n{s['text']}")
            b.setObjectName("chip")
            b.setCheckable(True)
            b.setMinimumHeight(52)
            b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            b.clicked.connect(lambda on, k=k: self._size(k, on))
            self.size_btn[k] = b
            grid.addWidget(b, i // 2, i % 2)
        sizes.add(grid)
        sizes.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Maximum)
        row.addWidget(sizes, 3, Qt.AlignTop)
        right = QVBoxLayout()
        right.setSpacing(12)
        inc = VK.Card("Para la agencia")
        self.inc_box = {}
        for k, t in HO.INCLUDE.items():
            c = QCheckBox(t)
            c.toggled.connect(lambda on, k=k: self._include(k, on))
            self.inc_box[k] = c
            inc.add(c)
        right.addWidget(inc)
        how = VK.Card("Cómo lo recibe")
        hr, self.how_btn = _chips(HO.HOW, self._how)
        how.add(hr)
        self.how_note = VK.note("", "muted")
        how.add(self.how_note)
        dr = QHBoxLayout()
        self.dest_lbl = VK.note("", "faint")
        b = VK.button("Elegir carpeta…", "ghost")
        b.clicked.connect(self.choose_dest)
        dr.addWidget(self.dest_lbl, 1)
        dr.addWidget(b)
        how.add(dr)
        right.addWidget(how)
        right.addStretch(1)
        row.addLayout(right, 2)
        v.addLayout(row)
        pr = QHBoxLayout()
        self.path_lbl = VK.note("", "muted")
        self.path_lbl.setTextInteractionFlags(Qt.TextSelectableByMouse)
        pr.addWidget(self.path_lbl, 1)
        b = VK.button("Cambiar los nombres…", "ghost")
        b.clicked.connect(self.change_names)
        pr.addWidget(b)
        v.addLayout(pr)
        self.page.add(box, 1)

    def _moved(self, ids):
        if self.doc is None:
            return
        HO.set_option(self.doc, "order", ids)
        self._commit("Ordenar las fotos")

    def _size(self, k, on):
        s = HO.settings(self.doc)["sizes"]
        HO.set_option(self.doc, "sizes", [x for x in HO.SIZES if (x in s or x == k) and not (x == k and not on)])
        self._commit("A qué tamaño")

    def _include(self, k, on):
        if self.view._loading or self.doc is None:
            return
        s = HO.settings(self.doc)["include"]
        HO.set_option(self.doc, "include", [x for x in HO.INCLUDE if (x in s or x == k) and not (x == k and not on)])
        self._commit("Para la agencia")

    def _how(self, k):
        HO.set_option(self.doc, "how", k)
        self._commit("Cómo lo recibe")

    def choose_dest(self, path: str | None = None) -> None:
        if self.doc is None:
            return
        if not path:                                           # el clic del botón manda False
            path = QFileDialog.getExistingDirectory(self.page, "Dónde se guarda la entrega",
                                                    HO.settings(self.doc)["dest"])
            if not path:
                return
        HO.set_option(self.doc, "dest", path)
        self._commit("Carpeta de la entrega")

    def change_names(self) -> None:
        if self.doc is None:
            return
        ph = HO.photos(self.doc)
        x = ph[0] if ph else None
        opts = [f"{HO.name_for(self.doc, 0, x, k) if x else v}.jpg" for k, v in HO.NAMES.items()]
        cur = list(HO.NAMES).index(HO.settings(self.doc)["names"])
        pick, ok = QInputDialog.getItem(self.page, "Cómo se llaman los archivos", "Así se llamará la primera:", opts,
                                        cur, False)
        if ok:
            HO.set_option(self.doc, "names", list(HO.NAMES)[opts.index(pick)])
            self._commit("Nombres de los archivos")

    def _menu(self, pos) -> None:
        it = self.order.itemAt(pos)
        if it is None or self.doc is None:
            return
        x = RM.item(self.doc, it.data(Qt.UserRole))
        m = QMenu(self.order)
        for k, t in HO.MARKS.items():
            a = m.addAction(t)
            a.setCheckable(True)
            a.setChecked(k in HO.marks(x))
            a.triggered.connect(lambda on, k=k: self.mark(x["id"], k, on))
        m.addSeparator()
        m.addAction("Abrir en EDITS", lambda: self.open_edits(x["id"]))
        m.exec(self.order.mapToGlobal(pos))

    def mark(self, iid: str, k: str, on: bool) -> None:
        HO.set_mark(self.doc, iid, k, on)
        self._commit(HO.MARKS[k] if on else "Quitar la marca")

    def open_edits(self, iid: str) -> None:
        x = RM.item(self.doc, iid)
        if x and self.view.open_in:
            self.view.open_in("edits", RM.item_path(self.doc, x))

    # ================================================================ pantalla 6
    def _build_review(self):
        box = self.review_box = QWidget()
        h = QHBoxLayout(box)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(16)
        left = VK.Card("Así sale")
        self.prev = Thumb()
        left.add(self.prev, 1)
        self.prev_note = VK.note("", "muted")
        left.add(self.prev_note)
        h.addWidget(left, 4)
        right = QVBoxLayout()
        right.setSpacing(10)
        self.checks = QVBoxLayout()
        self.checks.setSpacing(6)
        right.addLayout(self.checks)
        mine = VK.Card("Compruébalo tú · PhootFlow no lo busca")
        self.check_box = {}
        for t in HO.CHECKLIST:
            c = QCheckBox(t)
            c.toggled.connect(lambda on, t=t: self._checked(t, on))
            self.check_box[t] = c
            mine.add(c)
        right.addWidget(mine)
        self.after_card = VK.Card("Después de entregar")
        self.after_col = QVBoxLayout()
        self.after_col.setSpacing(6)
        self.after_card.add(self.after_col)
        right.addWidget(self.after_card)
        right.addStretch(1)
        h.addLayout(right, 5)
        self.page.add(box, 1)
        self._check_widgets: list[QWidget] = []
        self._after_widgets: list[QWidget] = []

    def _checked(self, t, on):
        if self.view._loading or self.doc is None:
            return
        s = HO.settings(self.doc)["checked"]
        HO.set_option(self.doc, "checked", [x for x in HO.CHECKLIST if (x in s or x == t) and not (x == t and not on)])
        self.view._changed("Compruébalo tú")

    def _row(self, col, keep, mark, color, title, text, action=None):
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 2, 0, 2)
        ic = QLabel(mark)
        ic.setStyleSheet(f"color: {color}; font-weight: 600;")
        ic.setFixedWidth(18)
        h.addWidget(ic, 0, Qt.AlignTop)
        lb = QLabel(f"<b>{title}</b>" + (f"<br>{text}" if text else ""))
        lb.setWordWrap(True)
        h.addWidget(lb, 1)
        if action:
            b = VK.button(action[0], "ghost")
            b.clicked.connect(action[1])
            h.addWidget(b, 0, Qt.AlignVCenter)
        col.addWidget(w)
        keep.append(w)
        return w

    def _clear(self, col, keep):
        for w in keep:
            col.removeWidget(w)
            w.hide()
            w.setParent(None)
            w.deleteLater()
        keep.clear()

    def _action(self, c):
        a = c["action"]
        if a == "edits":
            return ("Abrir en EDITS", lambda _=False, i=c["item"]: self.open_edits(i))
        if a == "view":
            return ("Ver", lambda _=False, i=c["item"]: self._show(i))
        if a == "energy":
            return ("Añadirla", self._energy)
        if a == "dest":
            return ("Elegir carpeta…", lambda _=False: self.choose_dest())
        if a == "plans":
            return ("Ir a Planos", lambda _=False: self.view.show_section("plans"))
        if a == "select":
            return ("Ir a Selección", lambda _=False: self.view.show_section("selection"))
        return None

    def _energy(self):
        self.view.show_section("marketing")
        self.view.extra["marketing"].put("energy")

    def _show(self, iid: str) -> None:
        x = RM.item(self.doc, iid)
        if x is None:
            return
        try:
            rgb = DL._read(RM.item_path(self.doc, x))
        except (OSError, ValueError):
            self.prev.set_image(None)
            return
        warn = RM.disclosure(x)
        if warn:
            rgb = HO.with_notice(rgb, warn)
        import numpy as np
        rgb = np.ascontiguousarray(rgb[::max(1, rgb.shape[0] // 700), ::max(1, rgb.shape[0] // 700)])
        img = QImage(rgb.data, rgb.shape[1], rgb.shape[0], rgb.strides[0], QImage.Format_RGB888).copy()
        self.prev.set_image(img)
        self.prev_note.setText("El aviso va dentro de la foto y también en los datos del archivo." if warn
                               else f"«{x['name']}» sin cambios: sale tal cual, sin la ubicación.")

    # ================================================================ preparar y compartir
    def _primary(self) -> None:
        if self.step == "setup":
            self.set_step("review")
        else:
            self.prepare()

    def set_step(self, step: str) -> None:
        self.step = step
        self.refresh()

    def _merge(self, snap: dict) -> None:
        """Lo que hizo el hilo con su copia, a la propiedad de la ventana (lo demás que se tocó mientras, se queda)."""
        have = {e.get("id") for e in self.doc["deliveries"]}
        for e in snap["deliveries"]:
            if e.get("id") in have:
                old = next(d for d in self.doc["deliveries"] if d.get("id") == e.get("id"))
                old.clear()
                old.update(e)
            else:
                self.doc["deliveries"].append(e)
        self.doc["status"] = snap["status"]
        self.doc["log"] = snap.get("log", self.doc.get("log"))

    def prepare(self, wait: bool = False) -> None:
        if self.doc is None or not HO.can_prepare(self.doc):
            return
        snap, cfg = copy.deepcopy(self.doc), self.view.cfg
        self.b_go.setEnabled(False)
        self.view.saved_lbl.setText("Preparando la entrega…")

        def done(entry):
            self._merge(snap)
            self._commit("Preparar la entrega")
            say = [f"Entrega preparada: {len(entry['files'])} archivos en «{entry['root']}»."] + entry["notes"][:6]
            if HO.settings(self.doc)["how"] == "drive":
                self.share()
            else:
                self.view._info("\n".join(say))

        self._run(lambda pr: HO.prepare(cfg, snap, pr), done, wait)

    def _run(self, fn, done, wait=False):
        if wait:
            try:
                r = fn(lambda *_: None)
            except (OSError, ValueError) as e:
                self.view._info(claro(e))
                self.refresh()
                return
            done(r)
            return
        self.view._start(fn, done, self.refresh)

    def _drive(self):
        if self.share_factory is not None:
            return self.share_factory()
        import module_share_ui as MSU
        return MSU._drive(self.view.cfg)

    def share(self, wait: bool = False) -> None:
        e = HO.latest(self.doc)
        if e is None:
            return
        drive = self._drive()
        if drive is None:
            self.view._info(NO_DRIVE)
            return
        if not self.view._ask(f"Se sube la entrega tal cual ({len(e['files'])} archivos, sin marca de agua) con un "
                              f"enlace que dura {HO.DRIVE_DAYS} días: la agencia puede ver, descargar y comentar.\n\n"
                              "¿Subirla a tu Drive?"):
            return
        snap, cfg = copy.deepcopy(self.doc), self.view.cfg
        work = HO.latest(snap)

        def done(out):
            self._merge(snap)
            self._commit("Entrega por Drive")
            if out.get("url"):
                QGuiApplication.clipboard().setText(out["url"])
            self.view._info("Entrega subida. El enlace está copiado: pégalo en el mensaje." +
                            ("\n" + "\n".join(out.get("notes") or []) if out.get("notes") else ""))

        self._run(lambda pr: HO.share(drive, cfg, snap, work, progress=lambda a, b, *_: pr(a, b)), done, wait)

    def gallery(self, wait: bool = False) -> None:
        if self.doc is None:
            return
        drive = self._drive()
        if drive is None:
            self.view._info(NO_DRIVE.replace(" La carpeta ya está preparada.", ""))
            return
        n = len(DL.plan_gallery(self.view.cfg, self.doc)["rows"])
        if not n or not self.view._ask(f"Se suben {n} fotos reducidas y con marca de agua, para que elijan. ¿Seguir?"):
            return
        snap, cfg = copy.deepcopy(self.doc), self.view.cfg

        def done(out):
            self.doc["galleries"] = snap["galleries"]
            self._commit("Galería para que elijan")
            if out.get("url"):
                QGuiApplication.clipboard().setText(out["url"])
            self.view._info("Galería subida. El enlace está copiado.")

        self._run(lambda pr: DL.publish_gallery(drive, cfg, snap, progress=lambda a, b, *_: pr(a, b)), done, wait)

    def redo(self, wait: bool = False) -> None:
        e = HO.latest(self.doc)
        if e is None:
            return
        snap, cfg = copy.deepcopy(self.doc), self.view.cfg
        work = HO.latest(snap)

        def done(files):
            self._merge(snap)
            self._commit("Poner la entrega al día")
            self.view._info(f"Puesta al día: {RM.count(len(files), 'archivo rehecho', 'archivos rehechos')}; lo demás no se ha tocado." +
                            (" Vuelve a subirla para que el enlace lo tenga." if e.get("url") else ""))

        self._run(lambda pr: HO.redo(cfg, snap, work, progress=pr), done, wait)

    def take_down(self) -> None:
        drive = self._drive()
        if drive is None:
            self.view._info(NO_DRIVE.replace(" La carpeta ya está preparada.", ""))
            return
        if not self.view._ask("La agencia dejará de ver la entrega con el enlace. En tu Drive y en tu equipo no se "
                              "borra nada. ¿Quitar el enlace?"):
            return
        try:
            HO.take_down(drive, self.view.cfg, self.doc)
        except (OSError, ValueError) as e:
            return self.view._info(claro(e))
        self._commit("Quitar el enlace")

    def copy_link(self) -> None:
        a = HO.after(self.view.cfg, self.doc)
        url = (a.get("link") or {}).get("url") or (a.get("entry") or {}).get("url")
        if url:
            QGuiApplication.clipboard().setText(url)
            self.view._info("Enlace copiado.")

    # ================================================================ refrescar
    def refresh(self) -> None:
        st = self.step
        self.page.set_title(*STEPS[st])
        self.setup_box.setVisible(st == "setup")
        self.review_box.setVisible(st == "review")
        self.b_back.setVisible(st == "review")
        self.b_gallery.setVisible(st == "setup")
        has = self.doc is not None
        self.b_go.setText("Revisar y preparar ›" if st == "setup" else "Preparar la entrega")
        if not has:
            self.b_go.setEnabled(False)
            return
        d = self.doc
        s = HO.settings(d)
        self.view._loading, was = True, self.view._loading
        try:
            self._fill_order()
            for k, b in self.size_btn.items():
                b.setChecked(k in s["sizes"])
            for k, c in self.inc_box.items():
                c.setChecked(k in s["include"])
            for k, b in self.how_btn.items():
                b.setChecked(k == s["how"])
            for t, c in self.check_box.items():
                c.setChecked(t in s["checked"])
        finally:
            self.view._loading = was
        self.how_note.setText(f"Dura {HO.DRIVE_DAYS} días; pueden ver, descargar y comentar." if s["how"] == "drive"
                              else "Una carpeta en tu equipo; se la mandas como quieras.")
        self.dest_lbl.setText(PSS.short(s["dest"]) or "Sin carpeta elegida")
        self.dest_lbl.setToolTip(s["dest"])
        self.path_lbl.setText(f"{HO.example_path(d)} — {HO.NOT_UPLOADED}")
        rv = HO.review(d)
        self.b_go.setEnabled(st == "setup" or not rv["block"])
        self.b_go.setToolTip("Antes: " + "; ".join(b["title"] for b in rv["block"]) if rv["block"] and st == "review"
                             else "")
        if st == "review":
            self._fill_review(rv)

    def _fill_order(self) -> None:
        self.order.clear()
        for i, x in enumerate(HO.photos(self.doc)):
            pm = self.view._thumb(x)
            tag = " ⚠" if HO.marks(x) else ""
            it = QListWidgetItem(QIcon(pm) if not pm.isNull() else QIcon(), f"{i + 1:02d} · "
                                 f"{RM.ROOMS.get(x['room'], '') if x['room'] else x['name']}{tag}")
            it.setData(Qt.UserRole, x["id"])
            it.setToolTip(", ".join(HO.MARKS[m] for m in HO.marks(x)) or x["name"])
            self.order.addItem(it)
        self.order.lay()

    def _fill_review(self, rv) -> None:
        self._clear(self.checks, self._check_widgets)
        for c in rv["block"]:
            self._row(self.checks, self._check_widgets, "✕", T.DANGER, c["title"],
                      c["text"], self._action(c))
        for c in rv["warn"]:
            self._row(self.checks, self._check_widgets, "⚠", T.WARN, c["title"], c["text"], self._action(c))
        for c in rv["ok"]:
            self._row(self.checks, self._check_widgets, "✓", T.OK, c["title"], c["text"], self._action(c))
        ph = HO.photos(self.doc)
        show = next((x for x in ph if RM.disclosure(x)), ph[0] if ph else None)
        if show:
            self._show(show["id"])
        self._fill_after()

    def _fill_after(self) -> None:
        self._clear(self.after_col, self._after_widgets)
        a = HO.after(self.view.cfg, self.doc)
        self.after_card.setVisible(bool(a))
        if not a:
            return
        import time as _t
        e = a["entry"]
        when = "hoy" if _t.strftime("%Y%m%d", _t.localtime(e["t"])) == _t.strftime("%Y%m%d") \
            else _t.strftime("el %d/%m", _t.localtime(e["t"]))
        link = f" · el enlace caduca en {a['days']} días" if a.get("link") and a.get("days") is not None else ""
        self._row(self.after_col, self._after_widgets, "✓", T.OK, f"Entregado {when}", f"{a['files']} archivos{link}",
                  ("Copiar el enlace", self.copy_link) if a.get("link") or e.get("url") else None)
        for c in a["comments"][:3]:
            where = f"la foto {c['photo_n']}" if c.get("photo_n") else "la entrega"
            self._row(self.after_col, self._after_widgets, "●", OLD.tone(self), f"La agencia ha comentado {where}",
                      str(c.get("text") or "")[:140], ("Ver", lambda _=False, c=c: self.view._info(str(c.get("text")))))
        if a["sold"]:
            self._row(self.after_col, self._after_widgets, "⚠", T.WARN,
                      f"{RM.STATUSES[self.doc['status']]}: ¿quitar el enlace?", "La agencia ya no lo necesita.",
                      ("Quitar el enlace", self.take_down))
        if a["changed"]:
            n = len(a["changed"])
            self._row(self.after_col, self._after_widgets, "⚠", T.WARN,
                      f"Has cambiado {n} {'foto' if n == 1 else 'fotos'} después de entregar",
                      "Solo se rehacen esas.", ("Ponerla al día", lambda _=False: self.redo()))

    def wait(self) -> None:
        pass
