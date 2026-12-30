"""PRODUCT STUDIO · página «Tienda» (Qt; lámina «ProductLuzTienda», vistas 4 a 6). La lógica está en product/shop.py.

4. Para la tienda: dónde las vas a poner (tarjetas de tienda con su medida y si está comprobada en su página) y qué
   fotos (principal, secundaria, promocional, detalle); el nombre y la carpeta. «Revisar y guardar ›».
5. Revisión, una a una: avisos con su arreglo (algo pequeña, fondo, cuánto ocupa) y lo que impide guardar (el
   producto ha cambiado o se sale del cuadro). «Guardar las N» guarda las que se pueden.
6. Todos los productos: una fila por producto con lo que tiene, el progreso del lote con Parar y Seguir, lo que se
   quedó atrás (Rehacer / Dejarlos), «Lista en CSV…» y «Abrir la carpeta». Nada se sube a ninguna tienda.
Sin estilos propios: kit de los workspaces y tokens de `theme`.
"""
from __future__ import annotations

import os
import threading

from PySide6.QtCore import QRectF, QTimer, Qt, QUrl
from PySide6.QtGui import QDesktopServices, QImage, QPainter, QPixmap
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout,
                               QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QProgressBar,
                               QPushButton, QSpinBox, QStackedWidget, QVBoxLayout, QWidget)

import product.model as PM
import product.shop as SH
import product.scene as SC
import product.thumbs as PT
import theme as T
import workspaces.view_kit as VK
from workspaces.strip_icons import FitLabel
from textos import claro

ROWS = {"all": "Todos", "warn": "Con avisos", "todo": "Sin guardar"}
STORE_PIC, ROLE_PIC, ROW_PIC = (150, 96), (52, 60), (48, 48)
LEVEL = {"ok": ("check", T.OK), "warn": ("warn", T.WARN), "block": ("warn", T.DANGER)}


def _pix(rgb, w: int, h: int) -> QPixmap:
    import numpy as np
    a = np.ascontiguousarray(rgb)
    im = QImage(a.data, a.shape[1], a.shape[0], a.strides[0], QImage.Format_RGB888).copy()
    return QPixmap.fromImage(im).scaled(w, h, Qt.KeepAspectRatio, Qt.SmoothTransformation)


def _box(col: str) -> str:
    c = col.lstrip("#")
    r, g, b = int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)
    return (f"QFrame#shopBox {{ background: rgba({r},{g},{b},0.10); border: 1px solid rgba({r},{g},{b},0.6);"
            f" border-radius: 8px; }}")


def _fit(pm: QPixmap | None, w: int, h: int, aspect: float | None = None, fill: float = 1.0) -> QPixmap:
    """`pm` entera, centrada en una caja de w × h; con `aspect`, dentro de una hoja blanca de esa proporción."""
    out = QPixmap(w, h)
    out.fill(Qt.transparent)
    p = QPainter(out)
    p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
    bw, bh = float(w), float(h)
    if aspect:
        bw, bh = (w, w / aspect) if w / h < aspect else (h * aspect, h)
        p.fillRect(QRectF((w - bw) / 2, (h - bh) / 2, bw, bh), Qt.white)
    if pm is not None and not pm.isNull():
        s = pm.scaled(int(bw * fill), int(bh * fill), Qt.KeepAspectRatio, Qt.SmoothTransformation)
        p.drawPixmap((w - s.width()) // 2, (h - s.height()) // 2, s)
    p.end()
    return out


class StoreDialog(QDialog):
    """Una tienda o medida: nueva, o los cambios tuyos sobre una de las que vienen (`product.shop.save_store`)."""

    def __init__(self, parent, stores: dict[str, dict]):
        super().__init__(parent)
        self.setWindowTitle("Otra tienda o medida")
        self.stores = stores
        f = QFormLayout(self)
        self.c_which = QComboBox()
        self.c_which.addItem("Nueva", "")
        for k, s in stores.items():
            self.c_which.addItem(f"Cambiar {s['name']}", k)
        self.e_name = QLineEdit()
        self.e_name.setPlaceholderText("Mi tienda")
        self.c_aspect = QComboBox()
        self.c_aspect.addItems(list(SC.ASPECTS))
        self.s_long = QSpinBox()
        self.s_long.setRange(200, 8000)
        self.s_long.setValue(2000)
        self.s_long.setSuffix(" px")
        self.c_white = QCheckBox("Pide el fondo blanco puro")
        for t, w in (("Tienda", self.c_which), ("Nombre", self.e_name), ("Proporción", self.c_aspect),
                     ("Lado largo", self.s_long), ("", self.c_white)):
            f.addRow(t, w)
        f.addRow(VK.note("Mira en la página de tu tienda qué medida pide.", "faint"))
        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        self.b_ok = bb.button(QDialogButtonBox.Save)
        self.b_ok.setText("Guardar")
        bb.button(QDialogButtonBox.Cancel).setText("Cancelar")
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        f.addRow(bb)
        self.c_which.currentIndexChanged.connect(lambda _i: self._load())
        self.e_name.textChanged.connect(lambda _t: self.b_ok.setEnabled(bool(self.e_name.text().strip())))
        self._load()
        self.b_ok.setEnabled(False)

    def _load(self) -> None:
        s = self.stores.get(self.c_which.currentData() or "")
        self.e_name.setText(s["name"] if s else "")
        self.c_aspect.setCurrentText(s["aspect"] if s else "1:1")
        self.s_long.setValue(s["long_px"] if s else 2000)
        self.c_white.setChecked(bool(s) and s["background"] == "white")

    def profile(self) -> dict:
        """El perfil para guardar: lo escrito es tuyo, así que ya no lleva la página ni la fecha de comprobación."""
        name, k = self.e_name.text().strip(), self.c_which.currentData()
        if not k:
            base = k = PM.safe_name(name).lower()
            n = 2
            while k in self.stores:
                k, n = f"{base}-{n}", n + 1
        px, asp = self.s_long.value(), self.c_aspect.currentText()
        return {"id": k, "name": name, "aspect": asp, "long_px": px, "min_px": 0, "width_px": None, "url": "",
                "verified": [], "background": "white" if self.c_white.isChecked() else "any", "label": "Medida tuya"}


class NamesDialog(QDialog):
    """Cómo se llaman las fotos de tienda: texto y datos del producto, con el resultado a la vista."""

    def __init__(self, parent, pattern: str, product: dict, store: str):
        super().__init__(parent)
        self.setWindowTitle("Cambiar los nombres")
        self.setMinimumWidth(460)
        self.p, self.store = product, store
        v = QVBoxLayout(self)
        self.e = QLineEdit(pattern)
        self.e.setAccessibleName("Nombre de los archivos")
        v.addWidget(self.e)
        row = QHBoxLayout()
        for k, name in SH.NAME_FIELDS.items():
            b = VK.button(name, "ghost", "plus", f"Pone {{{k}}} donde está el cursor")
            b.setAutoDefault(False)
            b.clicked.connect(lambda _=False, k=k: (self.e.insert(f"{{{k}}}"), self.e.setFocus()))
            row.addWidget(b)
        row.addStretch(1)
        v.addLayout(row)
        self.sample = VK.note("", "muted")
        v.addWidget(self.sample)
        self.wrong = VK.note("", "warn")
        v.addWidget(self.wrong)
        v.addWidget(VK.note("Vale para las que guardes desde ahora: las ya guardadas conservan su nombre.", "faint"))
        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        self.b_ok = bb.button(QDialogButtonBox.Save)
        self.b_ok.setText("Guardar")
        bb.button(QDialogButtonBox.Cancel).setText("Cancelar")
        b_def = bb.addButton("Los de siempre", QDialogButtonBox.ResetRole)
        b_def.clicked.connect(lambda: self.e.setText(SH.NAME))
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)
        self.e.textChanged.connect(lambda _t: self._sync())
        self._sync()

    def _sync(self) -> None:
        bad = SH.name_error(self.e.text())
        self.wrong.setText(bad)
        self.wrong.setVisible(bool(bad))
        self.sample.setText("" if bad else "Por ejemplo: " + SH.file_name(self.p, "principal", self.e.text(), self.store))
        self.b_ok.setEnabled(not bad)


class ShopPage(QStackedWidget):
    def __init__(self, view):
        super().__init__()
        self.view = view
        self.jobs: list[dict] = []
        self.i = 0
        self.res = {}
        self.batch = None
        self._thread = None
        self.ask_csv = lambda: QFileDialog.getSaveFileName(self, "Lista en CSV", "tienda.csv", "CSV (*.csv)")[0]
        self._setup_page()
        self._review_page()
        self._all_page()

    @property
    def doc(self):
        return self.view.doc

    @property
    def cfg(self):
        return getattr(self.view, "cfg", None)

    # ---------------------------------------------------------------- 4 · para la tienda
    def _setup_page(self) -> None:
        pg = VK.Page("Tienda", "Las fotos del producto, a la medida de cada sitio. Nada se sube: los archivos los "
                               "subes tú.")
        self.b_review = pg.primary("Revisar y guardar ›", "check")
        self.b_review.clicked.connect(self.start_review)
        self.b_all = pg.ghost("Todos los productos")
        self.b_all.clicked.connect(self.open_all)
        top = QHBoxLayout()
        self.c_prod = QComboBox()
        self.c_prod.activated.connect(lambda _i: self._fill_setup())
        self.c_prod.hide()                          # el producto se elige en la tira
        self.which = QLabel()
        self.which.setObjectName("blockTitle")
        top.addWidget(self.c_prod)
        top.addWidget(self.which, 1)
        pg.add(top)
        pg.add(VK.note("DÓNDE LAS VAS A PONER", "faint"))
        self.stores_grid = QGridLayout()
        self.stores_grid.setSpacing(10)
        pg.add(self.stores_grid)
        b_new = VK.button("Otra tienda o medida…", "ghost", "plus")
        b_new.clicked.connect(lambda: self.edit_store())
        nrow = QHBoxLayout()
        nrow.addWidget(b_new)
        nrow.addStretch(1)
        pg.add(nrow)
        self.store_pics: dict[str, QLabel] = {}
        self.store_checks: dict[str, QCheckBox] = {}
        pg.add(VK.note("QUÉ FOTOS", "faint"))
        self.roles_row = QGridLayout()
        self.roles_row.setSpacing(10)
        self.role_cards = []
        pg.add(self.roles_row)
        self.role_checks: dict[str, QCheckBox] = {}
        self.role_pics: dict[str, QLabel] = {}
        for r, (name, sub) in SH.ROLES.items():
            card = QFrame()
            card.setObjectName("wsCard")
            h = QHBoxLayout(card)
            pic = self.role_pics[r] = QLabel()
            pic.setFixedSize(*ROLE_PIC)
            h.addWidget(pic)
            tx = QVBoxLayout()
            c = QCheckBox(name)
            c.setChecked(r in SH.DEFAULT_ROLES)
            c.toggled.connect(lambda _on: self._sync())
            self.role_checks[r] = c
            tx.addWidget(c)
            tx.addWidget(VK.note(sub, "muted"))
            h.addLayout(tx, 1)
            self.role_cards.append(card)
        self.where = VK.note("", "muted")
        wrow = QHBoxLayout()
        wrow.addWidget(self.where, 1)
        self.b_names = VK.button("Cambiar los nombres…", "ghost", "pencil")
        self.b_names.clicked.connect(self.edit_names)
        wrow.addWidget(self.b_names, 0, Qt.AlignTop)
        pg.add(wrow)
        self.missing_note = VK.note("", "warn")
        pg.add(self.missing_note)
        pg.add(VK.note("Las medidas de cada tienda salen de su página oficial, con la fecha en que se comprobaron. "
                       "Cambian: compruébalas en la tuya. Lo que no se pudo confirmar dice «sin comprobar».", "faint"))
        self.store_cards = []
        self.setup_page = pg
        self.addWidget(pg)

    def refresh(self) -> None:
        doc = self.doc
        self.c_prod.clear()
        if not doc:
            return
        for p in doc["products"]:
            self.c_prod.addItem(f"{p['name']} · {p.get('sku') or 'sin referencia'}", p["id"])
        self.c_prod.setCurrentIndex(max(0, self.c_prod.findData(getattr(self.view, "current_pid", str)())))
        self._fill_stores()
        self._fill_setup()
        self.setCurrentIndex(0)

    def _fill_stores(self) -> None:
        VK.clear_layout(self.stores_grid)
        on = {k for k, c in self.store_checks.items() if c.isChecked()} or {"amazon", "shopify", "instagram"}
        self.store_checks, self.store_pics, self.store_cards = {}, {}, []
        for sid, s in SH.stores(self.cfg).items():
            card = QFrame()
            card.setObjectName("wsCard")
            v = QVBoxLayout(card)
            c = QCheckBox(s["name"])
            c.setChecked(sid in on)
            c.toggled.connect(lambda _on: self._sync())
            self.store_checks[sid] = c
            v.addWidget(c)
            pic = self.store_pics[sid] = QLabel()
            pic.setFixedHeight(STORE_PIC[1])
            pic.setAlignment(Qt.AlignCenter)
            v.addWidget(pic)
            v.addWidget(VK.note(f"{s.get('label') or s['aspect']} · {s['aspect']}, {s['long_px']} px", "muted"))
            chk = SH.checked_text(s)
            n = VK.note(chk if len(chk) < 70 else chk[:68] + "…", "warn" if SH.unverified(s) else "faint")
            n.setToolTip(chk + (f"\n{s['url']}" if s.get("url") else ""))
            v.addWidget(n)
            self.store_cards.append(card)
        self._reflow()

    def _reflow(self) -> None:
        """En una pantalla pequeña, tres tiendas por fila y las fotos de dos en dos: nada queda fuera."""
        wide = self.width() >= 900
        for grid, cards, n in ((self.stores_grid, self.store_cards, 4 if wide else 3), (self.roles_row, self.role_cards, 4 if wide else 2)):
            for i, c in enumerate(cards):
                grid.addWidget(c, i // n, i % n)
            for k in range(4):
                grid.setColumnStretch(k, int(k < n))

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        self._reflow()

    def _fill_setup(self) -> None:
        self.which.setText(self.c_prod.currentText())
        self._sync()
        self._pictures()

    def _thumb(self, im: dict | None) -> QPixmap | None:
        rec = self.doc["assets"].get(im["asset"]) if im else None
        try:
            t = PT.thumbnail(self.cfg, rec) if rec else None
        except Exception:  # noqa: BLE001 - una miniatura que no se puede hacer no para la página
            t = None
        return QPixmap(t) if t else None

    def _pictures(self) -> None:
        """El producto en la forma de cada tienda y la foto que iría en cada papel (con las miniaturas: orientativo)."""
        pid = self.c_prod.currentData()
        have = SH.sources(self.doc, pid) if self.doc and pid else {}
        pics = {r: self._thumb(have[r]["image"]) if r in have else None for r in SH.ROLES}
        main = pics["principal"] or pics["detalle"]
        for sid, s in SH.stores(self.cfg).items():
            if sid in self.store_pics:
                self.store_pics[sid].setPixmap(_fit(main, *STORE_PIC, SC.ASPECTS[s["aspect"]], 0.85))
        for r, lab in self.role_pics.items():
            lab.setPixmap(_fit(pics[r], *ROLE_PIC) if pics[r] else QPixmap())

    def edit_store(self, profile: dict | None = None) -> str:
        """Una tienda nueva o la medida cambiada de una; se guarda en el equipo y queda marcada."""
        if profile is None:
            dlg = StoreDialog(self, SH.stores(self.cfg))
            if dlg.exec() != QDialog.Accepted:
                return ""
            profile = dlg.profile()
        SH.save_store(self.cfg, profile)
        self._fill_stores()
        self.store_checks[profile["id"]].setChecked(True)
        self._fill_setup()
        return profile["id"]

    def selected_stores(self) -> list[str]:
        return [k for k, c in self.store_checks.items() if c.isChecked()]

    def selected_roles(self) -> list[str]:
        return [k for k, c in self.role_checks.items() if c.isChecked()]

    def _sync(self) -> None:
        pid = self.c_prod.currentData()
        self.b_names.setEnabled(bool(self.doc and pid))
        if not self.doc or not pid:
            self.b_review.setEnabled(False)
            return
        self.jobs = SH.plan(self.doc, self.selected_stores(), self.selected_roles(), self.cfg, pids={pid})
        miss = SH.missing(self.doc, pid, self.selected_roles())
        self.missing_note.setText(" · ".join(miss) + (" (se hace en Recorte o en Escena)." if miss else ""))
        self.missing_note.setVisible(bool(miss))
        p = PM.product(self.doc, pid)
        names, store = SH.name_pattern(self.doc), self._sample_store()
        self.where.setText(f"{SH.TIENDA} › {store} › {SH.file_name(p, 'principal', names, store)} · " +
                           ("el nombre sale de la referencia del producto. " if names == SH.NAME else "") +
                           "Se guarda en sRGB, en JPG.")
        self.b_review.setText(f"Revisar y guardar {len(self.jobs)} ›" if self.jobs else "Revisar y guardar ›")
        self.b_review.setEnabled(bool(self.jobs))

    def _sample_store(self) -> str:
        st, got = SH.stores(self.cfg), self.selected_stores()
        return st[got[0]]["name"] if got else next(iter(st.values()))["name"]

    def edit_names(self) -> None:
        if not self.doc or not self.c_prod.currentData() or not self.has_folder():
            return
        p = PM.product(self.doc, self.c_prod.currentData())
        dlg = NamesDialog(self, SH.name_pattern(self.doc), p, self._sample_store())
        if dlg.exec() == QDialog.Accepted:
            SH.set_name_pattern(self.doc, dlg.e.text())
            self._sync()

    def fit_product(self) -> None:
        """«Encajarlo»: más fondo alrededor en esta foto de esta tienda; el producto, tal cual."""
        SH.set_fitted(self.doc, self.jobs[self.i])
        self.res.pop(self.i, None)
        self.show_job(self.i)

    # ---------------------------------------------------------------- 5 · revisión
    def _review_page(self) -> None:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(28, 20, 28, 20)
        top = QHBoxLayout()
        back = VK.button("‹ Volver", "ghost")
        back.clicked.connect(lambda: self.setCurrentIndex(0))
        top.addWidget(back)
        self.r_title = QLabel()
        self.r_title.setObjectName("h1")
        top.addWidget(self.r_title)
        top.addStretch(1)
        self.b_next = VK.button("Siguiente ›", "ghost")
        self.b_next.clicked.connect(lambda: self.show_job(self.i + 1))
        self.b_save_all = VK.button("Guardar", "primary", "save")
        self.b_save_all.clicked.connect(self.save_all)
        top.addWidget(self.b_next)
        top.addWidget(self.b_save_all)
        v.addLayout(top)
        row = QHBoxLayout()
        self.r_img = FitLabel(300, 300)             # entera siempre: lo que se revisa es si algo se sale
        self.r_img.setStyleSheet(f"background: {T.SURFACE_3}; border-radius: 10px;")
        row.addWidget(self.r_img, 2)
        self.r_checks = QVBoxLayout()
        right = QWidget()
        right.setLayout(self.r_checks)
        row.addWidget(right, 3)
        v.addLayout(row, 1)
        self.r_status = VK.note("", "muted")
        v.addWidget(self.r_status)
        self.addWidget(w)

    def has_folder(self) -> bool:
        """Sin carpeta del proyecto no hay dónde guardar (irían a parar a la del programa): se pide antes."""
        if not self.view.folder_ok():
            return False
        if not self.doc["folder"]:
            QMessageBox.information(self, "PRODUCT STUDIO", "Este proyecto no tiene carpeta de fotos y las de tienda se "
                                    f"guardan dentro de ella, en «{SH.TIENDA}». Elige ahora qué carpeta es.")
            self.view._change_folder()
            self._fill_setup()
        return bool(self.doc["folder"])

    def start_review(self) -> None:
        if not self.jobs or not self.has_folder():
            return
        self.res = {}
        self.setCurrentIndex(1)
        self.show_job(0)

    def _result(self, i: int) -> dict:
        if i not in self.res:
            r = SH.make(self.doc, self.jobs[i], self.cfg)
            r["checks"] = SH.review(r)
            r["cutout"] = None                      # entero pesa mucho y ya se ha comparado
            self.res[i] = r
        return self.res[i]

    def show_job(self, i: int) -> None:
        if not self.jobs:
            return
        self.i = i % len(self.jobs)
        j = self.jobs[self.i]
        s = SH.stores(self.cfg)[j["store"]]
        self.r_title.setText(f"Revisión · {s['name']} · {SH.ROLES[j['role']][0]}   {self.i + 1} de {len(self.jobs)}")
        if self.i not in self.res:
            got = self.view.work("Preparando la foto…", [self.i], self._result)
            if not got:
                return
            if got[0][2]:
                self.r_img.clear()
                VK.clear_layout(self.r_checks)
                self.r_status.setText(f"No se ha podido hacer: {got[0][2]}")
                return
        r = self._result(self.i)
        self.r_img.setPixmap(_pix(r["img"], 520, 520))
        VK.clear_layout(self.r_checks)
        for c in r["checks"]:
            icon, col = LEVEL[c["level"]]
            box = QFrame()
            box.setObjectName("shopBox")
            box.setStyleSheet(_box(col))
            bl = QVBoxLayout(box)
            t = QLabel(f"<b>{c['title']}</b>")
            t.setStyleSheet(f"color: {col if c['level'] != 'ok' else T.TEXT_STRONG};")
            bl.addWidget(t)
            if c["text"]:
                bl.addWidget(VK.note(c["text"], "muted"))
            if c["key"] == "fits":
                b = VK.button("Encajarlo", "ghost", "artboard", "Deja más fondo alrededor en esta foto. El producto y tu escena "
                              "no cambian")
                b.clicked.connect(self.fit_product)
                bl.addWidget(b, 0, Qt.AlignLeft)
            self.r_checks.addWidget(box)
        if s.get("url") or SH.unverified(s):
            self.r_checks.addWidget(VK.note(SH.checked_text(s), "faint"))
        self.r_checks.addStretch(1)
        ok = sum(1 for k in range(len(self.jobs)) if k in self.res and SH.can_save(self.res[k]["checks"]))
        self.b_save_all.setText(f"Guardar las {len(self.jobs)}" if len(self.jobs) > 1 else "Guardarla")
        self.r_status.setText(f"Revisadas {len(self.res)} de {len(self.jobs)} · {ok} se pueden guardar. "
                              "Las que tienen algo que impide guardar se quedan fuera.")

    def save_all(self) -> int:
        """Guarda las que se pueden (las no revisadas se revisan igual al guardar)."""
        def one(k):
            r = self._result(k)
            if not SH.can_save(r["checks"]):
                return ""
            return SH.keep(self.doc, self.jobs[k], r)
        res = self.view.work("Guardando las fotos de la tienda…", range(len(self.jobs)), one)
        n = sum(bool(r[1]) for r in res)
        blocked = sum(1 for r in res if not r[1] and not r[2])
        self.r_status.setText(PM.n_of(n, "guardada", "guardadas").capitalize() + f" en «{SH.TIENDA}»"
                              + (f" · {blocked} sin guardar por un aviso que lo impide" if blocked else "")
                              + (f" · {len(self.jobs) - len(res)} sin hacer" if len(res) < len(self.jobs) else "") + ".")
        self.view.say_errors("Estas no se han podido guardar:", [self._job_name(self.jobs[k]) + f": {e}"
                                                                 for k, _r, e in res if e])
        return n

    def _job_name(self, j: dict) -> str:
        p, s = PM.product(self.doc, j["pid"]) if self.doc else None, SH.stores(self.cfg).get(j["store"])
        return f"{p['name'] if p else 'Producto quitado'} · {s['name'] if s else j['store']} · {SH.ROLES[j['role']][0]}"

    # ---------------------------------------------------------------- 6 · todos los productos
    def _all_page(self) -> None:
        pg = VK.Page("Tienda · Todos los productos", "De una vez, con lo que falta. Nada se sube: los archivos los "
                                                     "subes tú a cada una.")
        self.b_run = pg.primary("Hacer todas", "play")
        self.b_run.clicked.connect(self.run_all)
        self.b_stop = pg.ghost("Parar")
        self.b_stop.clicked.connect(self.stop)
        back = pg.ghost("‹ Volver")
        back.clicked.connect(lambda: self.setCurrentIndex(0))
        chips = QHBoxLayout()
        self._chips = QButtonGroup(self)
        self.chips = {}
        for k in ROWS:
            b = QPushButton()
            b.setObjectName("chip")
            b.setCheckable(True)
            b.clicked.connect(lambda _c=False, key=k: self._show_rows(key))
            self._chips.addButton(b)
            self.chips[k] = b
            chips.addWidget(b)
        self.chips["all"].setChecked(True)
        chips.addStretch(1)
        pg.add(chips)
        self.rows = QVBoxLayout()
        pg.add(self.rows)
        self.bar = QProgressBar()
        self.bar.setTextVisible(True)
        pg.add(self.bar)
        self.old = QFrame()
        self.old.setObjectName("shopBox")
        self.old.setStyleSheet(_box(T.WARN))
        ol = QHBoxLayout(self.old)
        self.old_text = QLabel()
        self.old_text.setWordWrap(True)
        ol.addWidget(self.old_text, 1)
        redo = VK.button("Rehacer", "ghost")
        redo.clicked.connect(self.redo_outdated)
        keep = VK.button("Dejarlos", "flat")
        keep.clicked.connect(lambda: self.old.hide())
        ol.addWidget(redo)
        ol.addWidget(keep)
        pg.add(self.old)
        foot = QHBoxLayout()
        foot.addWidget(VK.note(f"Una carpeta por tienda en «{SH.TIENDA}». No se pisa nada que no hizo PhootFlow: "
                               "se guarda con «-2».", "muted"), 1)
        b_csv = VK.button("Lista en CSV…", "ghost")
        b_csv.clicked.connect(self.export_csv)
        b_open = VK.button("Abrir la carpeta", "ghost", "folder")
        b_open.clicked.connect(self.open_folder)
        b_cat = VK.button("Catálogo en FLOW", "ghost", "flow",
                          "Un documento de FLOW con todos los productos (2 × 2 por página) para retocarlo allí")
        b_cat.clicked.connect(self.catalog)
        foot.addWidget(b_cat)
        foot.addWidget(b_csv)
        foot.addWidget(b_open)
        pg.add(foot)
        self.all_page = pg
        self.addWidget(pg)
        self._poll = QTimer(self, interval=200, timeout=self._tick)
        self._pics: list[tuple] = []
        self._pic_timer = QTimer(self, interval=0, timeout=self._next_pic)

    def _next_pic(self) -> None:
        """Las miniaturas, después y de una en una: con cien productos la página tardaba diez segundos en salir."""
        if not self._pics or self.doc is None:
            self._pic_timer.stop()
            return
        pic, im = self._pics.pop(0)
        pm = self._thumb(im)
        if pm:
            try:
                pic.setPixmap(_fit(pm, *ROW_PIC))
            except RuntimeError:                # esa fila ya no está
                pass

    def open_folder(self) -> None:
        d = SH.folder(self.doc)
        if self.doc["folder"] and os.path.isdir(d):
            QDesktopServices.openUrl(QUrl.fromLocalFile(d))
        else:
            QMessageBox.information(self, "PRODUCT STUDIO", "Todavía no hay fotos de tienda guardadas: la carpeta se crea "
                                    "al guardar la primera.")

    def open_all(self) -> None:
        self.setCurrentIndex(2)
        self.fill_all()

    def fill_all(self) -> None:
        VK.clear_layout(self.rows)
        doc = self.doc
        if doc is None:
            return
        import product.cutout as CO
        roles, st = self.selected_roles(), SH.load_state(doc)
        self.row_of, self._pics = {}, []
        names = " · ".join(s["name"] for k, s in SH.stores(self.cfg).items() if k in self.selected_stores())
        for p in doc["products"]:
            row = QFrame()
            row.setObjectName("wsCard")
            h = QHBoxLayout(row)
            have = SH.sources(doc, p["id"])
            pic = QLabel()
            pic.setFixedSize(*ROW_PIC)
            src = have.get("principal") or have.get("detalle")
            if src:
                self._pics.append((pic, src["image"]))
            h.addWidget(pic)
            h.addWidget(QLabel(f"<b>{p['name']}</b><br><span style='color:{T.MUTED}'>{p.get('sku') or ''}</span>"), 2)
            n = len(SH.plan(doc, self.selected_stores(), roles, self.cfg, pids={p["id"]}, state=st))
            h.addWidget(VK.note("1 foto" if n == 1 else f"{n} fotos", "muted"), 1)
            h.addWidget(VK.note(names, "muted"), 2)
            saved = SH.saved_for(doc, p["id"], st)
            miss = SH.missing(doc, p["id"], ["principal"])
            if not miss and any(CO.stale(doc, p["id"], im) for im in p["images"] if im["process"] == "cutout"):
                miss = ["El recorte es de antes de tu último cambio en la foto"]
            if miss:
                h.addWidget(VK.note("⚠ " + miss[0], "warn"), 2)
            else:
                h.addWidget(VK.note(("✓ 1 archivo guardado" if len(saved) == 1 else f"✓ {len(saved)} archivos guardados")
                                    if saved else "Sin guardar", "muted"), 2)
            b = VK.button("Ir a Recorte" if miss else "Abrir la carpeta", "ghost", None if miss else "folder")
            b.clicked.connect(lambda _c=False, pid=p["id"], m=bool(miss): self._row_action(pid, m))
            b.setEnabled(bool(miss or saved))
            if not (miss or saved):
                b.setToolTip("Todavía no hay fotos suyas guardadas")
            h.addWidget(b)
            self.rows.addWidget(row)
            self.row_of[p["id"]] = (row, bool(miss), not saved)
        self._show_rows()
        self._pic_timer.start()
        pend = SH.Batch.pending(doc)
        self.b_run.setText(f"Seguir ({pend})" if pend else "Hacer todas")
        self.b_run.setEnabled(not self._running())
        self.b_stop.setEnabled(self._running())
        old = SH.outdated(doc)
        self.old_text.setText(f"<b style='color:{T.WARN}'>Has cambiado fotos, recortes o escenas</b><br>"
                              f"{len(old)} archivo{'s' if len(old) != 1 else ''} de la tienda son de antes. Se avisa y "
                              "decides tú: nada se rehace solo.")
        self.old.setVisible(bool(old))

    def _show_rows(self, key: str = "") -> None:
        """Filtra la lista (Todos, Con avisos, Sin guardar) sin volver a hacerla."""
        self._row_key = key or getattr(self, "_row_key", "all")
        test = {"all": lambda r: True, "warn": lambda r: r[1], "todo": lambda r: r[2]}
        for k, t in ROWS.items():
            self.chips[k].setText(f"{t}  {sum(map(test[k], self.row_of.values()))}")
        for r in self.row_of.values():
            r[0].setVisible(test[self._row_key](r))

    def _row_action(self, pid: str, miss: bool) -> None:
        if miss:
            self.view.cutout_for(pid)
            return
        saved = SH.saved_for(self.doc, pid)
        if saved:
            QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(saved[0])))

    def run_all(self, wait: bool = False) -> None:
        if self._running() or not self.has_folder():
            return
        doc = self.doc
        if SH.Batch.pending(doc):
            self.batch = SH.Batch(doc, None, self.cfg)          # reanudar el lote parado
        else:
            self.batch = SH.Batch(doc, SH.plan(doc, self.selected_stores(), self.selected_roles(), self.cfg),
                                  self.cfg)
        self._start_batch()
        if wait:
            self._thread.join()
            self._tick()

    def _running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def _start_batch(self) -> None:
        self._prog, self._made = (len(self.batch.done), len(self.batch.jobs)), 0
        self.b_run.setEnabled(False)
        self.b_stop.setEnabled(True)
        self._told = False

        def go():
            self._made = self.batch.run(lambda d, t, j: setattr(self, "_prog", (d, t)))
        self._thread = threading.Thread(target=go, daemon=True)
        self._thread.start()
        self._poll.start()

    def _tell(self) -> None:
        """Al acabar: cuántas se han guardado y cuáles no, con su motivo."""
        b, self._told = self.batch, True
        t = PM.n_of(self._made, "foto guardada", "fotos guardadas") + "."
        if b.cancelled:
            t += " Parado: con «Seguir» se hacen las demás."
        self.bar.setFormat(t)
        self.view.say_errors(t + " Estas no:", [f"{self._job_name(j)}: {why}" for j, why in b.blocked + b.errors])

    def shutdown(self) -> None:
        """Al cerrar, acaba la que está y las demás quedan para «Seguir»."""
        self.stop()
        if self._running():
            self._thread.join(60)

    def _tick(self) -> None:
        d, t = getattr(self, "_prog", (0, 0))
        self.bar.setMaximum(max(1, t))
        self.bar.setValue(d)
        self.bar.setFormat(f"{d} de {t}")
        if not self._running():
            self._poll.stop()
            self.fill_all()
            if not self._told:
                self._tell()

    def stop(self) -> None:
        if self.batch is not None:
            self.batch.cancel()

    def redo_outdated(self) -> None:
        if self._running() or not self.has_folder():
            return
        jobs = SH.outdated(self.doc)
        if jobs:
            self.batch = SH.Batch(self.doc, jobs, self.cfg)
            self._start_batch()

    def catalog(self) -> str | None:
        import product.catalog as CT
        try:
            path, warns = CT.build(self.cfg, self.doc)
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, "PRODUCT STUDIO", f"No se ha podido hacer el catálogo: {claro(e)}")
            return None
        self.last_catalog = (path, warns)
        if warns:
            QMessageBox.information(self, "PRODUCT STUDIO", "El catálogo está hecho. Mira esto:\n\n"
                                    + "\n".join(f"· {w}" for w in warns[:8]))
        if getattr(self.view, "open_in", None) is not None:
            self.view.save_now()
            self.view.open_in("flow", path)
        return path

    def export_csv(self) -> str | None:
        path = self.ask_csv()
        if not path:
            return None
        try:
            return SH.write_csv(self.doc, path, self.cfg)
        except OSError as e:
            QMessageBox.warning(self, "PRODUCT STUDIO", f"No se ha podido guardar la lista (¿la tienes abierta en Excel?):\n"
                                                        f"{claro(e)}")
            return None
