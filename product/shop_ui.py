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

from PySide6.QtCore import QTimer, Qt, QUrl
from PySide6.QtGui import QDesktopServices, QImage, QPixmap
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLabel,
                               QMessageBox, QProgressBar, QStackedWidget, QVBoxLayout, QWidget)

import product.model as PM
import product.shop as SH
import theme as T
import workspaces.view_kit as VK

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
        top.addWidget(self.c_prod, 1)
        top.addStretch(2)
        pg.add(top)
        pg.add(VK.note("DÓNDE LAS VAS A PONER", "faint"))
        self.stores_grid = QGridLayout()
        self.stores_grid.setSpacing(10)
        pg.add(self.stores_grid)
        self.store_checks: dict[str, QCheckBox] = {}
        pg.add(VK.note("QUÉ FOTOS", "faint"))
        self.roles_row = QHBoxLayout()
        pg.add(self.roles_row)
        self.role_checks: dict[str, QCheckBox] = {}
        for r, (name, sub) in SH.ROLES.items():
            c = QCheckBox(f"{name}  ·  {sub}")
            c.setObjectName("chip")
            c.setChecked(r in SH.DEFAULT_ROLES)
            c.toggled.connect(lambda _on: self._sync())
            self.role_checks[r] = c
            self.roles_row.addWidget(c)
        self.roles_row.addStretch(1)
        self.where = VK.note("", "muted")
        pg.add(self.where)
        self.missing_note = VK.note("", "warn")
        pg.add(self.missing_note)
        pg.add(VK.note("Las medidas de cada tienda salen de su página oficial, con la fecha en que se comprobaron. "
                       "Cambian: compruébalas en la tuya. Lo que no se pudo confirmar dice «sin comprobar».", "faint"))
        self.setup_page = pg
        self.addWidget(pg)

    def refresh(self) -> None:
        doc = self.doc
        self.c_prod.clear()
        if not doc:
            return
        for p in doc["products"]:
            self.c_prod.addItem(f"{p['name']} · {p.get('sku') or 'sin referencia'}", p["id"])
        self._fill_stores()
        self._fill_setup()
        self.setCurrentIndex(0)

    def _fill_stores(self) -> None:
        VK.clear_layout(self.stores_grid)
        self.store_checks = {}
        for i, (sid, s) in enumerate(SH.stores(self.cfg).items()):
            card = QFrame()
            card.setObjectName("wsCard")
            v = QVBoxLayout(card)
            c = QCheckBox(s["name"])
            c.setChecked(sid in ("amazon", "shopify", "instagram"))
            c.toggled.connect(lambda _on: self._sync())
            self.store_checks[sid] = c
            v.addWidget(c)
            v.addWidget(VK.note(f"{s.get('label') or s['aspect']} · {s['aspect']}, {s['long_px']} px", "muted"))
            chk = SH.checked_text(s)
            n = VK.note(chk if len(chk) < 70 else chk[:68] + "…", "warn" if SH.unverified(s) else "faint")
            n.setToolTip(chk + (f"\n{s['url']}" if s.get("url") else ""))
            v.addWidget(n)
            self.stores_grid.addWidget(card, i // 4, i % 4)

    def _fill_setup(self) -> None:
        self._sync()

    def selected_stores(self) -> list[str]:
        return [k for k, c in self.store_checks.items() if c.isChecked()]

    def selected_roles(self) -> list[str]:
        return [k for k, c in self.role_checks.items() if c.isChecked()]

    def _sync(self) -> None:
        pid = self.c_prod.currentData()
        if not self.doc or not pid:
            self.b_review.setEnabled(False)
            return
        self.jobs = SH.plan(self.doc, self.selected_stores(), self.selected_roles(), self.cfg, pids={pid})
        miss = SH.missing(self.doc, pid, self.selected_roles())
        self.missing_note.setText(" · ".join(miss) + (" (se hace en Recorte o en Escena)." if miss else ""))
        self.missing_note.setVisible(bool(miss))
        p = PM.product(self.doc, pid)
        self.where.setText(f"{SH.TIENDA} › <tienda> › {SH.file_name(p, 'principal')} · el nombre sale de la "
                           "referencia del producto. Se guarda en sRGB, en JPG.")
        self.b_review.setText(f"Revisar y guardar {len(self.jobs)} ›" if self.jobs else "Revisar y guardar ›")
        self.b_review.setEnabled(bool(self.jobs))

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
        self.r_img = QLabel()
        self.r_img.setAlignment(Qt.AlignCenter)
        self.r_img.setMinimumSize(420, 420)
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
            self.res[i] = SH.make(self.doc, self.jobs[i], self.cfg)
            self.res[i]["checks"] = SH.review(self.res[i])
        return self.res[i]

    def show_job(self, i: int) -> None:
        if not self.jobs:
            return
        self.i = i % len(self.jobs)
        j = self.jobs[self.i]
        s = SH.stores(self.cfg)[j["store"]]
        self.r_title.setText(f"Revisión · {s['name']} · {SH.ROLES[j['role']][0]}   {self.i + 1} de {len(self.jobs)}")
        try:
            r = self._result(self.i)
        except Exception as e:  # noqa: BLE001
            self.r_img.clear()
            self.r_status.setText(f"No se ha podido hacer: {e}")
            return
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
            self.r_checks.addWidget(box)
        if s.get("url") or SH.unverified(s):
            self.r_checks.addWidget(VK.note(SH.checked_text(s), "faint"))
        self.r_checks.addStretch(1)
        ok = sum(1 for k in range(len(self.jobs)) if k in self.res and SH.can_save(self.res[k]["checks"]))
        self.b_save_all.setText(f"Guardar las {len(self.jobs)}")
        self.r_status.setText(f"Revisadas {len(self.res)} de {len(self.jobs)} · {ok} se pueden guardar. "
                              "Las que tienen algo que impide guardar se quedan fuera.")

    def save_all(self) -> int:
        """Guarda las que se pueden (las no revisadas se revisan igual al guardar)."""
        st = SH.load_state(self.doc)
        n, blocked = 0, 0
        for k, j in enumerate(self.jobs):
            r = self._result(k)
            if SH.can_save(r["checks"]):
                SH.write(self.doc, j, r, st)
                n += 1
            else:
                blocked += 1
        SH.save_state(self.doc, st)
        self.r_status.setText(f"Guardadas {n} en «{SH.TIENDA}»" + (f" · {blocked} sin guardar por un aviso que lo "
                                                                  "impide." if blocked else "."))
        return n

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
        roles = self.selected_roles()
        for p in doc["products"]:
            row = QFrame()
            row.setObjectName("wsCard")
            h = QHBoxLayout(row)
            h.addWidget(QLabel(f"<b>{p['name']}</b><br><span style='color:{T.MUTED}'>{p.get('sku') or ''}</span>"), 2)
            n = len(SH.plan(doc, self.selected_stores(), roles, self.cfg, pids={p["id"]}))
            h.addWidget(VK.note(f"{n} fotos", "muted"), 1)
            saved = SH.saved_for(doc, p["id"])
            miss = SH.missing(doc, p["id"], ["principal"])
            if miss:
                h.addWidget(VK.note("⚠ " + miss[0], "warn"), 2)
            else:
                h.addWidget(VK.note(f"✓ {len(saved)} archivos guardados" if saved else "Sin guardar", "muted"), 2)
            self.rows.addWidget(row)
        pend = SH.Batch.pending(doc)
        self.b_run.setText(f"Seguir ({pend} pendientes)" if pend else "Hacer todas")
        self.b_stop.setEnabled(self._thread is not None and self._thread.is_alive())
        old = SH.outdated(doc)
        self.old_text.setText(f"<b style='color:{T.WARN}'>Has cambiado fotos, recortes o escenas</b><br>"
                              f"{len(old)} archivo{'s' if len(old) != 1 else ''} de la tienda son de antes. Se avisa y "
                              "decides tú: nada se rehace solo.")
        self.old.setVisible(bool(old))

    def run_all(self, wait: bool = False) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        if not self.has_folder():
            return
        doc = self.doc
        if SH.Batch.pending(doc):
            self.batch = SH.Batch(doc, None, self.cfg)          # reanudar el lote parado
        else:
            self.batch = SH.Batch(doc, SH.plan(doc, self.selected_stores(), self.selected_roles(), self.cfg),
                                  self.cfg)
        self._prog = (0, len(self.batch.jobs))
        self._thread = threading.Thread(target=lambda: self.batch.run(
            lambda d, t, j: setattr(self, "_prog", (d, t))), daemon=True)
        self._thread.start()
        self.b_stop.setEnabled(True)
        if wait:
            self._thread.join()
            self._tick()
        else:
            self._poll.start()

    def _tick(self) -> None:
        d, t = getattr(self, "_prog", (0, 0))
        self.bar.setMaximum(max(1, t))
        self.bar.setValue(d)
        self.bar.setFormat(f"{d} de {t}")
        if self._thread is None or not self._thread.is_alive():
            self._poll.stop()
            self.fill_all()

    def stop(self) -> None:
        if self.batch is not None:
            self.batch.cancel()

    def redo_outdated(self) -> None:
        jobs = SH.outdated(self.doc)
        if jobs:
            self.batch = SH.Batch(self.doc, jobs, self.cfg)
            self._prog = (0, len(jobs))
            self._thread = threading.Thread(target=lambda: self.batch.run(
                lambda d, t, j: setattr(self, "_prog", (d, t))), daemon=True)
            self._thread.start()
            self._poll.start()

    def catalog(self) -> str | None:
        import product.catalog as CT
        try:
            path, warns = CT.build(self.cfg, self.doc)
        except ValueError as e:
            self.old_text.setText(str(e))
            return None
        self.last_catalog = (path, warns)
        if getattr(self.view, "open_in", None) is not None:
            self.view.save_now()
            self.view.open_in("flow", path)
        return path

    def export_csv(self) -> str | None:
        path = self.ask_csv()
        return SH.write_csv(self.doc, path) if path else None
