"""Panel «Marca» común de GRAPHICS, FLOW y VECTOR (D-325, D-329; lámina «PanelMarca», vista 1).

Una sola pieza para los tres módulos. Lo que dice y decide sale de `brand_core.panel` (sin Qt); cada módulo da un
anfitrión con su documento (`GraphicsPanelHost`, `FlowPanelHost`, `VectorPanelHost`, sobre los de
`brandcheck_ui`, que ya saben comprobar y corregir):

- elegir la marca (la misma para todos: `brand_core.kit.set_active`);
- «Puesta en este diseño · al día», o el aviso ámbar «La marca ha cambiado» con el antes → después de los colores,
  «Actualizar» (vuelve a ponerla, en un paso de Ctrl+Z) y «Dejarlo así» (no cambia nada y no vuelve a avisar hasta
  el próximo cambio);
- colores y paletas, letras (títulos y texto) y logotipos que se arrastran al documento (doble clic lo coloca);
- casillas Colores y Letras, «Solo esta página» (Graphics, Flow) o «Solo lo elegido» (Vector);
- «Poner la marca» / «Volver a ponerla» y «Comprobar» (el diálogo común de `brandcheck_ui`);
- abajo, «Editar en Brand Studio ›» con el espacio, o «Editar mi marca ›» sin él (abre «Mi marca»).

Aquí no se edita la marca: eso es de BRAND STUDIO o de «Mi marca». Estilo común: theme.py, sin colores propios.
"""
from __future__ import annotations

import os

from PySide6.QtCore import QMimeData, QSize, Qt, QUrl, Signal
from PySide6.QtGui import QColor, QDrag, QFont, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton,
                               QScrollArea, QSizePolicy, QVBoxLayout, QWidget)

import brandcheck_ui as BCK
import icons as I
import theme as T
from brand_core import model as BM
from brand_core import panel as BP

SWATCH = 28
MOVED_KEY = "brand/moved_notice_seen"     # el aviso «la marca se edita ahora en…» sale una sola vez


def _settings():
    from PySide6.QtCore import QSettings
    return QSettings("PhootFlow", "PhootFlow")


def _rgba(col: str, a: float) -> str:
    c = col.lstrip("#")
    return f"rgba({int(c[0:2], 16)}, {int(c[2:4], 16)}, {int(c[4:6], 16)}, {a})"


def _label(text: str, name: str = "", wrap: bool = False) -> QLabel:
    lab = QLabel(text)
    if name:
        lab.setObjectName(name)
    lab.setWordWrap(wrap)
    return lab


def _button(text: str, name: str = "ghost", icon: str = "", tip: str = "") -> QPushButton:
    b = QPushButton(text)
    b.setObjectName(name)
    b.setCursor(Qt.PointingHandCursor)
    if icon:
        b.setIcon(I.icon(icon, 16))
    if tip:
        b.setToolTip(tip)
    return b


def shell_of(view):
    w = view.window() if view is not None else None
    return w if hasattr(w, "open_in") and hasattr(w, "switch") else None


def has_studio(view) -> bool:
    """¿Este equipo tiene BRAND STUDIO? Fuera del Shell (pruebas) se toma lo que diga `view.brand_studio`."""
    forced = getattr(view, "brand_studio", None)
    if forced is not None:
        return bool(forced)
    sh = shell_of(view)
    if sh is None or not hasattr(sh, "_entitlements"):
        return False
    try:
        import workspaces.gate as WG
        return WG.target_access("ws:brand", sh._entitlements()).ok
    except Exception:  # noqa: BLE001 — sin licencia legible: sin el espacio
        return False


# ------------------------------------------------------------------ anfitriones
class _Host:
    module = ""

    def ref(self):
        doc = self.doc()
        return doc.get("brand") if isinstance(doc, dict) and isinstance(doc.get("brand"), dict) else None

    def has_doc(self) -> bool:
        return isinstance(self.doc(), dict)


class GraphicsPanelHost(BCK.GraphicsHost, _Host):
    module = "graphics"

    def doc(self):
        return getattr(self.view, "d", None)

    def apply(self, b, colors, fonts, only) -> int:
        import graphics_engine as G
        v = self.view
        G.sync_page(v.d)
        n = BP.graphics(v.d, b, colors, fonts, v.d.get("page", 0) if only else None)
        G.ensure_pages(v.d)
        v.canvas.resetCachedContent()
        v.rebuild()
        v.commit()
        v.refresh_pages()
        return n

    def set_ref(self, r) -> None:
        self.view.d["brand"] = r
        self.view.commit()

    def place_logo(self, path: str) -> None:
        self.view.place_photo(path)

    def apply_color(self, col: str) -> None:
        self.view.apply_color(col)

    def apply_palette(self, i: int) -> None:
        import brand_core.kit as BK
        self.view.brand = BK.load(self.view.cfg_dir)     # la misma marca que ve el panel
        self.view.apply_palette(i)


class FlowPanelHost(BCK.FlowHost, _Host):
    module = "flow"

    def doc(self):
        return getattr(self.view, "doc", None)

    def _done(self, label):
        v = self.view
        v.commit(label)
        if hasattr(v, "refresh_props"):
            v.refresh_props()
        v.canvas.update()
        v.refresh_pages()
        if hasattr(v, "refresh_brand"):
            v.refresh_brand()

    def apply(self, b, colors, fonts, only) -> int:
        n = BP.flow(self.view.doc, b, colors, fonts, self.view.page if only else None)
        self._done("Poner la marca")
        return n

    def set_ref(self, r) -> None:
        self.view.doc["brand"] = r
        self._done("Dejar la marca como estaba")

    def place_logo(self, path: str) -> None:
        import flow_assets as FA
        self.view.place_asset(FA.asset_record(path, "brand"))

    def apply_color(self, col: str) -> None:
        if hasattr(self.view, "apply_color"):
            self.view.apply_color(col)

    apply_palette = None


class VectorPanelHost(BCK.VectorHost, _Host):
    module = "vector"

    def doc(self):
        return getattr(self.view, "doc", None)

    def apply(self, b, colors, fonts, only) -> int:
        c = self.view.canvas
        ids = list(c.sel) if only else None
        todo = BP.vector_changes(self.view.doc, b, colors, fonts, ids)
        ref = BP.doc_ref(b)

        def run(tx):
            import vector_model as VM
            done = 0
            for nid, key, value in todo:
                n, _p, _i = VM.find(c.doc, nid)
                if n is not None and n.get(key) != value:
                    tx.set(n, key, value)
                    done += 1
            tx.set(c.doc, "brand", ref)
            return done
        return c.do("Poner la marca", run) or 0

    def set_ref(self, r) -> None:
        c = self.view.canvas
        c.do("Dejar la marca como estaba", lambda tx: tx.set(c.doc, "brand", r))

    def place_logo(self, path: str) -> None:
        doc = self.view.doc
        ab = (doc.get("artboards") or [{}])[0]
        self.view._files_dropped([path], ab.get("x", 0) + ab.get("w", 0) / 2, ab.get("y", 0) + ab.get("h", 0) / 2)

    apply_color = None
    apply_palette = None


HOSTS = {"graphics": GraphicsPanelHost, "flow": FlowPanelHost, "vector": VectorPanelHost}


# ------------------------------------------------------------------ piezas
class Swatch(QFrame):
    clicked = Signal(str)

    def __init__(self, col: str, size: int = SWATCH, tip: str = ""):
        super().__init__()
        self.col = col
        self.setFixedSize(size, size)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(tip or col)
        self.setStyleSheet(f"QFrame {{ background: {col[:7]}; border: 1px solid {_rgba(T.WHITE, 0.18)};"
                           f" border-radius: 6px; }}")

    def mouseDoubleClickEvent(self, _e):
        self.clicked.emit(self.col)


def strip_pixmap(cols: list[str], w: int = 64, h: int = 16) -> QPixmap:
    pm = QPixmap(w, h)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    k = max(1, len(cols))
    for i, c in enumerate(cols):
        p.fillRect(int(i * w / k), 0, int((i + 1) * w / k) - int(i * w / k), h, QColor(c[:7]))
    p.end()
    return pm


class LogoTile(QLabel):
    """Un logotipo de la marca: se arrastra al documento (como un archivo) o se coloca con doble clic."""
    placed = Signal(str)

    def __init__(self, path: str, background: str):
        super().__init__()
        self.path = path
        dark = background == "dark"
        self.setFixedSize(96, 64)
        self.setAlignment(Qt.AlignCenter)
        self.setCursor(Qt.OpenHandCursor)
        self.setToolTip("Arrástralo al documento · doble clic lo coloca")
        bg = T.TEXT_STRONG if not dark else T.SURFACE_3
        self.setStyleSheet(f"QLabel {{ background: {bg}; border-radius: 8px; }}")
        pm = QPixmap(path)
        if not pm.isNull():
            self.setPixmap(pm.scaled(84, 54, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        else:
            self.setText(os.path.basename(path))

    def mousePressEvent(self, e):
        self._start = e.position().toPoint()

    def mouseMoveEvent(self, e):
        if (e.position().toPoint() - getattr(self, "_start", e.position().toPoint())).manhattanLength() < 6:
            return
        md = QMimeData()
        md.setUrls([QUrl.fromLocalFile(self.path)])
        dr = QDrag(self)
        dr.setMimeData(md)
        if self.pixmap() is not None and not self.pixmap().isNull():
            dr.setPixmap(self.pixmap())
        dr.exec(Qt.CopyAction)

    def mouseDoubleClickEvent(self, _e):
        self.placed.emit(self.path)


def follow(panel: "BrandPanel", signal, ms: int = 500) -> None:
    """Pone el panel al día tras los cambios del documento (agrupados; solo si se ve)."""
    from PySide6.QtCore import QTimer
    t = QTimer(panel)
    t.setSingleShot(True)
    t.setInterval(ms)
    t.timeout.connect(lambda: panel.isVisible() and panel.refresh())
    signal.connect(lambda *_a: t.start())
    panel._follow = t


def scrolled(w: QWidget) -> QScrollArea:
    sa = QScrollArea()
    sa.setWidgetResizable(True)
    sa.setFrameShape(QFrame.NoFrame)
    sa.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    sa.setWidget(w)
    return sa


# ------------------------------------------------------------------ el panel
class BrandPanel(QWidget):
    """El panel. `refresh()` lo pone al día (lo llama el módulo al abrir o cambiar el documento). Es un QWidget: quien
    lo aloja decide si va dentro de un desplazamiento (`scrolled`)."""

    editRequested = Signal(bool)     # True = Brand Studio; False = «Mi marca»

    def __init__(self, view, module: str, cfg_dir: str):
        super().__init__()
        self.view = view
        self.module = module
        self.cfg = cfg_dir
        self.host = HOSTS[module](view)
        self.b = None
        self._check = None
        v = QVBoxLayout(self)
        v.setContentsMargins(10, 10, 10, 10)
        v.setSpacing(8)
        self.pick = QComboBox()
        self.pick.setIconSize(QSize(22, 22))
        self.pick.setToolTip("La marca con la que trabajan GRAPHICS, FLOW y VECTOR (la misma en los tres)")
        self.pick.activated.connect(self._picked)
        v.addWidget(self.pick)
        self.status = _label("", "muted", True)
        v.addWidget(self.status)
        # aviso «la marca ha cambiado»
        self.warn = QFrame()
        self.warn.setObjectName("brandWarn")
        self.warn.setStyleSheet(f"QFrame#brandWarn {{ background: {_rgba(T.WARN, 0.10)};"
                                f" border: 1px solid {_rgba(T.WARN, 0.6)}; border-radius: 8px; }}")
        wl = QVBoxLayout(self.warn)
        wl.setContentsMargins(10, 8, 10, 8)
        self.warn_title = _label("La marca ha cambiado", "cardTitle")
        self.warn_title.setStyleSheet(f"color: {T.WARN};")
        wl.addWidget(self.warn_title)
        self.warn_text = _label("", "muted", True)
        wl.addWidget(self.warn_text)
        self.warn_row = QHBoxLayout()
        self.warn_row.setSpacing(4)
        wl.addLayout(self.warn_row)
        r = QHBoxLayout()
        self.b_update = _button("Actualizar", "ghost", tip="Vuelve a poner la marca de ahora (Ctrl+Z lo deshace)")
        self.b_update.clicked.connect(lambda: self.apply())
        self.b_keep = _button("Dejarlo así", "flat", tip="No cambia nada; no vuelve a avisar hasta el próximo cambio")
        self.b_keep.clicked.connect(self.keep)
        r.addWidget(self.b_update)
        r.addWidget(self.b_keep)
        r.addStretch(1)
        wl.addLayout(r)
        v.addWidget(self.warn)
        v.addWidget(_label("COLORES", "cardTitle"))
        self.cols = QGridLayout()
        self.cols.setSpacing(6)
        v.addLayout(self.cols)
        self.pals = QVBoxLayout()
        self.pals.setSpacing(4)
        v.addLayout(self.pals)
        v.addWidget(_label("LETRAS", "cardTitle"))
        self.f_title = _label("")
        self.f_body = _label("")
        for lab, word in ((self.f_title, "Títulos"), (self.f_body, "Texto")):
            row = QHBoxLayout()
            row.addWidget(lab, 1)
            row.addWidget(_label(word, "faint"))
            v.addLayout(row)
        h = QHBoxLayout()
        h.addWidget(_label("LOGOTIPO", "cardTitle"))
        h.addStretch(1)
        h.addWidget(_label(f"arrastra al {BP.DOC_WORD[module]}", "faint"))
        v.addLayout(h)
        self.logos = QGridLayout()
        self.logos.setSpacing(6)
        v.addLayout(self.logos)
        self.no_logo = _label("Sin logotipo todavía.", "faint", True)
        v.addWidget(self.no_logo)
        line = QFrame()
        line.setFrameShape(QFrame.HLine)
        line.setObjectName("line")
        v.addWidget(line)
        r = QHBoxLayout()
        self.c_colors = QCheckBox("Colores")
        self.c_fonts = QCheckBox("Letras")
        for c in (self.c_colors, self.c_fonts):
            c.setChecked(True)
            r.addWidget(c)
        r.addStretch(1)
        v.addLayout(r)
        self.c_only = QCheckBox(BP.SCOPE_TEXT[module])
        v.addWidget(self.c_only)
        r = QHBoxLayout()
        self.b_apply = _button("Poner la marca", "ghost")
        self.b_apply.clicked.connect(lambda: self.apply())
        self.b_check = _button("Comprobar", "ghost", tip="El documento contra la marca; no cambia nada hasta que "
                                                         "pides corregir")
        self.b_check.clicked.connect(self.check)
        r.addWidget(self.b_apply)
        r.addWidget(self.b_check)
        r.addStretch(1)
        v.addLayout(r)
        v.addStretch(1)
        # la primera vez tras el cambio (vista 4): una vez, en el primer módulo donde se abre «Marca»
        self.moved = QFrame()
        self.moved.setObjectName("wsCard")
        ml = QVBoxLayout(self.moved)
        ml.setContentsMargins(12, 10, 12, 10)
        self.moved_title = _label("", "cardTitle", True)
        ml.addWidget(self.moved_title)
        ml.addWidget(_label("Aquí la sigues usando: colores, letras y logotipo. Tus marcas y tus diseños están igual.",
                            "muted", True))
        r = QHBoxLayout()
        ok = _button("Entendido", "ghost")
        ok.clicked.connect(self.moved_seen)
        self.b_moved_open = _button("", "flat")
        self.b_moved_open.clicked.connect(lambda: (self.moved_seen(), self.edit()))
        r.addWidget(ok)
        r.addWidget(self.b_moved_open)
        r.addStretch(1)
        ml.addLayout(r)
        v.addWidget(self.moved)
        self.moved.hide()
        self.b_edit = _button("Editar en Brand Studio  ›", "ghost", "palette")
        self.b_edit.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.b_edit.clicked.connect(self.edit)
        v.addWidget(self.b_edit)
        self.result = _label("", "faint", True)
        v.addWidget(self.result)
        self.refresh()

    # ---------------------------------------------------------------- datos
    def _brands(self):
        import brand_core.store as BS
        try:
            return BS.list_brands(self.cfg)
        except Exception:  # noqa: BLE001 — una carpeta dañada no tumba el módulo
            return []

    def refresh(self) -> None:
        import brand_core.kit as BK
        import brand_core.store as BS
        try:
            BK.load(self.cfg)       # migra lo antiguo la primera vez
            self.b = BK.active(self.cfg)
            r = self.host.ref() if self.host.has_doc() else None   # el documento ya tiene marca: esa
            if r and r.get("id") and r["id"] != (self.b or {}).get("id") and BS.exists(self.cfg, r["id"]):
                self.b = BS.load(self.cfg, r["id"])
        except Exception:  # noqa: BLE001
            self.b = None
        studio = has_studio(self.view)
        mine = BP.mine(self.cfg)
        self.pick.blockSignals(True)
        self.pick.clear()
        for s in self._brands():
            full = BS.load(self.cfg, s["id"])
            icon = QIcon()
            if full:
                lg = next((p for p in BM.logo_paths(full) if os.path.exists(p)), "")
                if lg:
                    icon = QIcon(QPixmap(lg))
            self.pick.addItem(icon, s.get("name") or "Marca sin nombre", s["id"])
            sub = ("Mi marca · se puede editar" if s["id"] == mine else "Para usar") if not studio else \
                "Se edita en Brand Studio"
            self.pick.setItemData(self.pick.count() - 1, sub, Qt.ToolTipRole)
        if not self.pick.count():
            self.pick.addItem("Sin marca todavía", "")
        elif self.b is None:        # ninguna elegida aún (recién creada en Brand Studio): la que se ve en la lista
            self.b = BS.load(self.cfg, self.pick.itemData(0))
        i = self.pick.findData(self.b["id"]) if self.b else -1
        self.pick.setCurrentIndex(max(0, i))
        self.pick.blockSignals(False)
        self.b_edit.setText("Editar en Brand Studio  ›" if studio else "Editar mi marca  ›")
        seen = _settings().value(MOVED_KEY, False, type=bool)
        self.moved.setVisible(not seen and self.pick.itemData(0) not in (None, ""))
        self.moved_title.setText("La marca se edita ahora en Brand Studio" if studio else
                                 "Tu marca se edita ahora en «Mi marca»")
        self.b_moved_open.setText("Abrir Brand Studio ›" if studio else "Abrir Mi marca ›")
        self._fill()

    def moved_seen(self) -> None:
        _settings().setValue(MOVED_KEY, True)
        self.moved.hide()

    def _fill(self) -> None:
        b = self.b
        st = BP.state(self.host.ref() if self.host.has_doc() else None, b)
        self.st = st
        for lay in (self.cols, self.pals, self.logos, self.warn_row):
            while lay.count():
                it = lay.takeAt(0)
                w = it.widget()
                if w is not None:       # fuera ya: con solo deleteLater se seguiría viendo encima de lo nuevo
                    w.hide()
                    w.setParent(None)
                    w.deleteLater()
        has = b is not None
        for w in (self.c_colors, self.c_fonts, self.c_only, self.b_apply, self.b_check):
            w.setEnabled(has and self.host.has_doc())
        if not has:
            self.status.setText("Aún no hay ninguna marca. Créala con «Editar mi marca»." if not has_studio(self.view)
                                else "Aún no hay ninguna marca. Créala en Brand Studio.")
            self.warn.hide()
            self.f_title.setText("—")
            self.f_body.setText("—")
            self.no_logo.show()
            return
        ok = st["kind"] == "current"
        self.status.setText(("✓ " if ok else "") + BP.status_text(st, self.module))
        self.status.setObjectName("ok" if ok else "muted")
        self.status.setStyleSheet(f"color: {T.OK};" if ok else "")
        stale = st["kind"] == "stale"
        self.warn.setVisible(stale)
        self.status.setVisible(not stale)       # el aviso ya lo dice
        if stale:
            pairs = BP.changed_colors(st)
            for a, z in pairs[:4]:
                self.warn_row.addWidget(Swatch(a, 16, f"antes {a}"))
                self.warn_row.addWidget(_label("›", "faint"))
                self.warn_row.addWidget(Swatch(z, 16, f"ahora {z}"))
            self.warn_row.addStretch(1)
            self.warn_text.setText("Han cambiado " + ", ".join(BM.AREAS[p] for p in st["parts"])
                                   + ". Nada se actualiza solo.")
        pal = BM.palette(b)
        for i, c in enumerate(pal[:10]):
            sw = Swatch(c, SWATCH, f"{c} · doble clic: a lo elegido")
            if self.host.apply_color:
                sw.clicked.connect(self.host.apply_color)
            self.cols.addWidget(sw, i // 5, i % 5)
        for k, p in enumerate((b.get("palettes") or [])[:4]):
            row = QPushButton(QIcon(strip_pixmap(p.get("colors") or [])), "  " + (p.get("name") or "Paleta"))
            row.setObjectName("flat")
            row.setIconSize(QSize(64, 16))
            row.setToolTip("Clic: esta paleta en todo el documento (Ctrl+Z lo deshace)" if self.host.apply_palette
                           else "Paleta de la marca")
            if self.host.apply_palette:
                row.clicked.connect(lambda _c=False, k=k: self.host.apply_palette(k))
            self.pals.addWidget(row)
        f = BM.fonts_for(b)
        for lab, fam, size, bold in ((self.f_title, f["title"], 15, True), (self.f_body, f["body"], 10, False)):
            lab.setText(fam or "Sin elegir")
            font = QFont(fam) if fam else QFont()
            font.setPointSize(size)
            font.setBold(bold)
            lab.setFont(font)
        logos = [lg for lg in b.get("logos") or [] if os.path.exists(lg["asset"].get("path", ""))]
        for i, lg in enumerate(logos[:4]):
            t = LogoTile(lg["asset"]["path"], lg.get("background", "any"))
            t.placed.connect(self.host.place_logo)
            self.logos.addWidget(t, i // 2, i % 2)
        self.no_logo.setVisible(not logos)
        self.b_apply.setText(BP.action_text(st))

    # ---------------------------------------------------------------- acciones
    def _picked(self, i: int) -> None:
        import brand_core.kit as BK
        bid = self.pick.itemData(i) or ""
        if bid:
            BK.set_active(self.cfg, bid)
        self.refresh()

    def apply(self) -> int:
        if not (self.b and self.host.has_doc()):
            return 0
        n = self.host.apply(self.b, self.c_colors.isChecked(), self.c_fonts.isChecked(), self.c_only.isChecked())
        self.result.setText(f"«{self.b['name']}» puesta: {n} cambio{'s' if n != 1 else ''}. Ctrl+Z lo deshace.")
        self.refresh()
        return n

    def keep(self) -> None:
        r = self.host.ref()
        if self.b and r:
            self.host.set_ref(BP.keep(r, self.b))
            self.refresh()

    def check(self):
        if not self.b:
            return None
        self._check = BCK.BrandCheckDialog(self.view, self.host, self.b)
        self._check.show()
        return self._check

    def edit(self) -> None:
        studio = has_studio(self.view)
        self.editRequested.emit(studio)
        sh = shell_of(self.view)
        if sh is None:
            return
        if studio:
            sh.switch("ws:brand")
        else:                       # sin el espacio, la puerta del Shell abre solo «Mi marca»
            import brand_mine_ui as BMU
            BMU.show(sh)
