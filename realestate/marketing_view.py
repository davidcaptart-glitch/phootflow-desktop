"""REAL ESTATE STUDIO · página «Ficha y folleto» (lámina aprobada RealEstateEntrega, D-339, pantallas 3 y 4). Qt.

- **Ficha**: los datos comprobados con su fuente (lo que falta dice «Falta» y «Ponerlo»; la etiqueta energética que
  falta se avisa —en España un anuncio de venta o alquiler tiene que llevarla— pero se deja seguir), qué dirección
  se enseña (solo la zona, la calle o completa) y «Así queda · una hoja A4» con sus estilos: Clara, Con plano,
  Escaparate. «Abrir en GRAPHICS» y «Guardar en PDF…».
- **Folleto**: cuatro páginas (portada, por dentro, plano, datos) con el estilo elegido, de dónde sale (marca, fotos,
  tamaño), el texto de «Por dentro» que escribe el usuario, el aviso de cada foto cambiada (no se quita mientras la
  foto sea esa) y, si algo cambió después de hacerlo («El precio ha cambiado: …»), «Ponerlos al día» o «Dejarlos».

Los diseños son de Graphics (`realestate.marketing`); la vista previa se dibuja en un hilo sin guardar nada.
"""
from __future__ import annotations

import copy
import os

from PySide6.QtCore import QSize, QThread, Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (QComboBox, QFileDialog, QGridLayout, QHBoxLayout, QInputDialog, QLabel,
                               QPlainTextEdit, QPushButton, QSizePolicy, QVBoxLayout, QWidget)

import realestate.marketing as MK
import realestate.model as RM
import theme as T
from textos import claro
from workspaces import view_kit as VK


def note(text: str, kind: str = "muted") -> QLabel:
    """`VK.note` con «ok» (lo comprobado, en el verde de theme.py)."""
    if kind != "ok":
        return VK.note(text, kind)
    lab = VK.note(text, "muted")
    lab.setStyleSheet(f"color: {T.OK};")
    return lab

TABS = (("sheet", "Ficha"), ("brochure", "Folleto"))
SUBTITLE = {"sheet": "Una hoja, con los datos que tienes", "brochure": "Cuatro páginas, listas para retocar"}


class _Preview(QThread):
    """Las páginas de un diseño sin guardarlo (con una copia de la propiedad: la ventana sigue)."""
    ready = Signal(int, list, list)

    def __init__(self, gen, doc, kind, style, px, parent=None):
        super().__init__(parent)
        self.gen, self.doc, self.kind, self.style, self.px = gen, doc, kind, style, px

    def run(self):
        import graphics_engine as G
        try:
            d, warns = MK.BUILDERS[self.kind](self.doc, self.style)
            pages = G.page_views(d) if d.get("pages") else [d]
            imgs = [G.render_image(pv, G.ImageCache(), self.px / max(pv["w"], pv["h"]), opaque=True) for pv in pages]
        except (OSError, ValueError) as e:
            imgs, warns = [], [claro(e)]
        self.ready.emit(self.gen, imgs, warns)


class Thumb(QLabel):
    def __init__(self, caption=""):
        super().__init__()
        self.setAlignment(Qt.AlignCenter)
        self.setMinimumSize(120, 160)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.caption = caption
        self._pm: QPixmap | None = None

    def sizeHint(self) -> QSize:
        return self.minimumSize()       # con la hoja puesta, QLabel pide lo que mide: la página se quedaba más alta que la pantalla

    minimumSizeHint = sizeHint

    def set_image(self, img) -> None:
        self._pm = QPixmap.fromImage(img) if img is not None else None
        self._fit()

    def _fit(self):
        if self._pm is None:
            self.setText("…")
            return
        self.setPixmap(self._pm.scaled(self.width() - 4, self.height() - 4, Qt.KeepAspectRatio,
                                       Qt.SmoothTransformation))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self._pm is not None:
            self._fit()


def _chips(names: dict, on_pick) -> tuple[QHBoxLayout, dict]:
    row = QHBoxLayout()
    row.setSpacing(6)
    out = {}
    for key, name in names.items():
        b = QPushButton(name)
        b.setObjectName("chip")
        b.setCheckable(True)
        b.setAutoExclusive(True)
        b.clicked.connect(lambda _=False, k=key: on_pick(k))
        out[key] = b
        row.addWidget(b)
    row.addStretch(1)
    return row, out


class MarketingPage:
    def __init__(self, view):
        self.view = view
        self.tab = "sheet"
        self.style = {"sheet": "clear", "brochure": "clear"}
        self._gen = 0
        self._jobs: list[_Preview] = []
        page = self.page = VK.Page("Ficha", SUBTITLE["sheet"])
        tabs, self.tab_btn = _chips(dict(TABS), self.set_tab)
        page.add(tabs)
        self.style_cb = QComboBox()
        for k, n in MK.BROCHURE_STYLES.items():
            self.style_cb.addItem(n, k)
        self.style_cb.activated.connect(lambda _: self.set_style(self.style_cb.currentData()))
        page.head_row.insertWidget(page.head_row.count(), self.style_cb, 0, Qt.AlignTop)
        self.b_open = page.ghost("Abrir en GRAPHICS", "graphics", "El diseño en GRAPHICS, para retocarlo")
        self.b_open.clicked.connect(self.open_in_graphics)
        self.b_pdf = page.primary("Guardar en PDF…")
        self.b_pdf.clicked.connect(self.save_pdf)

        # ---------------------------------------------- ficha
        self.sheet_box = QWidget()
        h = QHBoxLayout(self.sheet_box)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(16)
        left = QVBoxLayout()
        left.setSpacing(12)
        data = VK.Card("Datos comprobados y su fuente")
        self.grid = QGridLayout()
        self.grid.setHorizontalSpacing(12)
        self.grid.setVerticalSpacing(6)
        data.add(self.grid)
        left.addWidget(data)
        addr = VK.Card("Dirección que se enseña")
        row, self.addr_btn = _chips(RM.ADDRESS_SHOW, self.set_address)
        addr.add(row)
        self.zone_hint = VK.note("", "muted")
        addr.add(self.zone_hint)
        left.addWidget(addr)
        self.energy_card = VK.Card()
        eh = QHBoxLayout()
        self.energy_lbl = VK.note(f"<b>Falta la etiqueta energética</b><br>{RM.ENERGY_NOTE}", "warn")
        b_e = VK.button("Añadirla", "ghost")
        b_e.clicked.connect(lambda: self.put("energy"))
        eh.addWidget(self.energy_lbl, 1)
        eh.addWidget(b_e, 0, Qt.AlignVCenter)
        self.energy_card.add(eh)
        left.addWidget(self.energy_card)
        left.addStretch(1)
        h.addLayout(left, 5)
        right = VK.Card("Así queda · una hoja A4")
        self.sheet_img = Thumb()
        right.add(self.sheet_img, 1)
        row, self.sheet_style = _chips(MK.SHEET_STYLES, lambda k: self.set_style(k))
        right.add(row)
        h.addWidget(right, 4)
        page.add(self.sheet_box, 1)

        # ---------------------------------------------- folleto
        self.bro_box = QWidget()
        v = QVBoxLayout(self.bro_box)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(12)
        pages = VK.Card()
        ph = QHBoxLayout()
        ph.setSpacing(10)
        self.bro_imgs = []
        for i, name in enumerate(MK.BROCHURE_PAGES):
            col = QVBoxLayout()
            t = Thumb(name)
            self.bro_imgs.append(t)
            col.addWidget(t, 1)
            under = VK.note(f"{i + 1} · {name}", "faint")
            under.setAlignment(Qt.AlignCenter)
            col.addWidget(under)
            ph.addLayout(col, 1)
        pages.add(ph, 1)
        v.addWidget(pages, 1)
        low = QHBoxLayout()
        low.setSpacing(16)
        src = VK.Card("De dónde sale")
        self.src_grid = QGridLayout()
        src.add(self.src_grid)
        b_txt = VK.button("Texto de «Por dentro»…", "ghost")
        b_txt.clicked.connect(self.edit_text)
        src.add(b_txt)
        low.addWidget(src, 1, Qt.AlignTop)
        self.warn_col = QVBoxLayout()
        self.warn_col.setSpacing(8)
        self.warn_col.setAlignment(Qt.AlignTop)
        low.addLayout(self.warn_col, 1)
        v.addLayout(low)                 # lo que sobra, para las páginas: la tarjeta se estiraba con huecos
        page.add(self.bro_box, 1)
        page.fill()
        self.foot = page.add(VK.note("El texto solo dice lo que has escrito o lo que está en los datos. No se "
                                     "redactan cualidades que nadie ha comprobado.", "faint"))
        self._warn_widgets: list[QWidget] = []

    # -------------------------------------------------- datos
    @property
    def doc(self):
        return self.view.doc

    def _commit(self, label, key=None):
        self.view._changed(label, key)
        self.view._refresh_all()

    def set_tab(self, key: str) -> None:
        self.tab = key
        self.refresh()

    def set_style(self, key: str) -> None:
        self.style[self.tab] = key
        self.refresh()

    def set_address(self, key: str) -> None:
        if self.doc is None or self.doc["address_show"] == key:
            return
        if key == "zone" and not self.doc["zone"]:
            z, ok = QInputDialog.getText(self.page, "Zona", "¿Qué zona o barrio se enseña? (no se deduce de la "
                                         "dirección)")
            if not ok or not z.strip():
                return self.refresh()
            self.doc["zone"] = z.strip()[:120]
        self.doc["address_show"] = key
        self._commit("Dirección que se enseña")

    def put(self, key: str) -> None:
        """«Ponerlo»: el dato y de dónde sale (sin fuente no se acepta)."""
        if self.doc is None:
            return
        if key == "energy":
            letter, ok = QInputDialog.getItem(self.page, "Etiqueta energética", "Letra del certificado:",
                                              list(RM.ENERGY), 0, False)
        else:
            label, unit, _ = RM.FACTS[key]
            letter, ok = QInputDialog.getText(self.page, label, f"{label}" + (f" ({unit})" if unit else "") + ":")
        if not ok or not str(letter).strip():
            return
        src, ok = QInputDialog.getText(self.page, "De dónde sale", "¿De dónde sale? (certificado, nota simple, "
                                       "cliente…)")
        if not ok:
            return
        try:
            if key == "energy":
                RM.set_energy(self.doc, letter, src)
            else:
                if not src.strip():
                    raise ValueError("Di de dónde sale el dato.")
                RM.set_fact(self.doc, key, str(letter).replace(".", "").replace(",", "."), src)
        except ValueError as e:
            return self.view._info(claro(e))
        self._commit("Poner un dato")

    def edit_text(self) -> None:
        if self.doc is None:
            return
        from PySide6.QtWidgets import QDialog, QDialogButtonBox
        dlg = QDialog(self.page)
        dlg.setWindowTitle("Por dentro")
        lay = QVBoxLayout(dlg)
        lay.addWidget(VK.note("Lo que escribas sale tal cual en la página 2. PhootFlow no redacta nada.", "muted"))
        ed = QPlainTextEdit(self.doc["description"])
        lay.addWidget(ed)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        lay.addWidget(bb)
        if self._exec(dlg):
            self.doc["description"] = ed.toPlainText().strip()[:3000]
            self._commit("Texto de «Por dentro»")

    def _exec(self, dlg) -> bool:             # las pruebas lo sustituyen
        return bool(dlg.exec())

    # -------------------------------------------------- hacer el diseño
    def _ensure(self) -> dict | None:
        """El diseño de ahora (el último hecho si sigue al día y es de este estilo; si no, uno nuevo)."""
        if self.doc is None:
            return None
        e = MK.latest(self.doc, self.tab)
        if e and e.get("style") == self.style[self.tab] and e["sig"] == MK.signature(self.doc) \
                and os.path.isfile(e["path"]):
            return e
        try:
            MK.make(self.view.cfg, self.doc, self.tab, self.style[self.tab])
        except (OSError, ValueError) as err:
            self.view._info(claro(err))
            return None
        self.view._changed(f"{MK.KINDS[self.tab]} en GRAPHICS")
        return self.doc["deliveries"][-1]

    def open_in_graphics(self) -> None:
        e = self._ensure()
        if e is None:
            return
        if self.view.open_in:
            self.view.open_in("graphics", e["path"])
        else:
            self.view._info(f"Diseño guardado en GRAPHICS: {os.path.basename(e['path'])}.")

    def save_pdf(self, out: str | None = None) -> str:
        if self.doc is None:
            return ""
        if not out:                                            # el clic del botón manda False
            out, _ = QFileDialog.getSaveFileName(self.page, "Guardar en PDF",
                                                 f"{self.doc['name']} - {MK.KINDS[self.tab]}.pdf", "PDF (*.pdf)")
            if not out:
                return ""
        e = self._ensure()
        if e is None:
            return ""
        try:
            MK.export_pdf(e["path"], out)
        except (OSError, ValueError) as err:
            self.view._info(claro(err))
            return ""
        self.view._info(f"Guardado: {os.path.basename(out)}. El diseño sigue en GRAPHICS para retocarlo.")
        return out

    def bring_up_to_date(self, entry: dict) -> None:
        try:
            MK.update(self.view.cfg, self.doc, entry)
        except (OSError, ValueError) as e:
            return self.view._info(claro(e))
        self._commit("Ponerlos al día")

    def keep(self, entry: dict) -> None:
        MK.keep(self.doc, entry)
        self._commit("Dejarlos como están")

    # -------------------------------------------------- refrescar
    def refresh(self) -> None:
        tab = self.tab
        self.page.set_title(dict(TABS)[tab], SUBTITLE[tab])
        for k, b in self.tab_btn.items():
            b.setChecked(k == tab)
        self.sheet_box.setVisible(tab == "sheet")
        self.bro_box.setVisible(tab == "brochure")
        self.style_cb.setVisible(tab == "brochure")
        self.foot.setVisible(tab == "brochure")
        self.style_cb.setCurrentIndex(max(0, self.style_cb.findData(self.style["brochure"])))
        for k, b in self.sheet_style.items():
            b.setChecked(k == self.style["sheet"])
        has = self.doc is not None
        for b in (self.b_open, self.b_pdf):
            b.setEnabled(has)
        if not has:
            return
        d = self.doc
        self._fill_rows()
        for k, b in self.addr_btn.items():
            b.setChecked(k == d["address_show"])
        shown = RM.shown_address(d)
        self.zone_hint.setText(f"Se enseña: «{shown}»." if shown else "Escribe la zona: no se deduce de la dirección.")
        self.energy_card.setVisible(MK.missing_energy(d))
        self._fill_source()
        self._fill_warnings()
        self._preview()

    def _fill_rows(self) -> None:
        while self.grid.count():
            w = self.grid.takeAt(0).widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()
        for i, r in enumerate(MK.rows(self.doc)):
            self.grid.addWidget(VK.note(r["label"], "muted"), i, 0)
            val = QLabel(r["value"] or "")
            val.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.grid.addWidget(val, i, 1)
            if r["missing"]:
                self.grid.addWidget(VK.note("Falta", "warn"), i, 1, Qt.AlignRight)
                b = VK.button("Ponerlo", "ghost")
                b.clicked.connect(lambda _=False, k=r["key"]: self.put(k))
                self.grid.addWidget(b, i, 2)
            else:
                self.grid.addWidget(note(r["source"] or "sin fuente", "ok" if r["source"] else "warn"), i, 2)
        self.grid.setColumnStretch(0, 1)

    def _fill_source(self) -> None:
        while self.src_grid.count():
            w = self.src_grid.takeAt(0).widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()
        n = len(MK.photos(self.doc, 6))
        for i, (a, b) in enumerate((("Marca", self.doc["client"]["agency"] or "—"),
                                    ("Fotos", f"{n} de las elegidas" if n else "ninguna elegida"),
                                    ("Tamaño", "A4, para imprimir y para el móvil"))):
            self.src_grid.addWidget(VK.note(a, "muted"), i, 0)
            lb = QLabel(b)
            lb.setAlignment(Qt.AlignRight)
            self.src_grid.addWidget(lb, i, 1)

    def _card(self, html: str, kind: str, buttons=()) -> None:
        c = VK.Card()
        h = QHBoxLayout()
        h.addWidget(note(html, kind), 1)
        for text, fn in buttons:
            b = VK.button(text, "ghost")
            b.clicked.connect(fn)
            h.addWidget(b, 0, Qt.AlignVCenter)
        c.add(h)
        self.warn_col.addWidget(c)
        self._warn_widgets.append(c)

    def _fill_warnings(self) -> None:
        for w in self._warn_widgets:
            self.warn_col.removeWidget(w)
            w.hide()
            w.setParent(None)
            w.deleteLater()
        self._warn_widgets = []
        for t in MK.notices(self.doc):
            self._card(f"✓ <b>{t}</b><br>No se puede quitar ese aviso mientras la foto sea esa.", "ok")
        for e in MK.outdated(self.doc):
            if e.get("what") != "brochure":
                continue
            ch = MK.changes(self.doc, e)
            self._card("⚠ <b>" + "; ".join(ch) + "</b><br>La ficha y el folleto llevan el de antes.", "warn",
                       (("Ponerlos al día", lambda _=False, e=e: self.bring_up_to_date(e)),
                        ("Dejarlos", lambda _=False, e=e: self.keep(e))))
            break

    def _preview(self) -> None:
        self._gen += 1
        px = 700 if self.tab == "sheet" else 420
        job = _Preview(self._gen, copy.deepcopy(self.doc), self.tab, self.style[self.tab], px, self.view)
        job.ready.connect(self._shown)
        job.finished.connect(lambda j=job: j in self._jobs and self._jobs.remove(j))
        self._jobs.append(job)
        job.start()

    def _shown(self, gen: int, imgs: list, _warns: list) -> None:
        if gen != self._gen:
            return
        if self.tab == "sheet":
            self.sheet_img.set_image(imgs[0] if imgs else None)
        else:
            for i, t in enumerate(self.bro_imgs):
                t.set_image(imgs[i] if i < len(imgs) else None)

    def wait(self) -> None:
        for j in list(self._jobs):
            j.wait(30000)
