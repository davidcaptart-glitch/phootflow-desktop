"""BRAND STUDIO: la ventana del espacio (Qt). Los datos y la lógica están en brand_core (sin Qt).

Secciones de la fase 1 (docs/brand_studio_arquitectura.md §11):
- Panel: estado de la marca, colores, tipografía y logotipos de un vistazo, avisos (archivos que faltan o
  cambiaron, CMYK sin perfil, fuentes sin licencia comprobada) y documentos de Flow que la usan y se han quedado
  atrás.
- Identidad: relación con otras marcas (submarca, línea de producto…), concepto, misión, visión, valores,
  personalidad, voz de la marca y normas de uso.
- Logotipos: cada uno con su variante, fondo, tamaño mínimo y área de protección; se dibujan en la VectorView del
  Shell (prestada, como en TATTOO STUDIO) y se derivan variantes de color en archivos nuevos.
- Color: nombre, papel, HEX/RGB/HSL, contraste WCAG, CMYK (con el perfil ICC del fabricante o aproximado, siempre
  dicho), referencias tipo Pantone solo escritas a mano, tintes, usos y restricciones.
- Tipografía: familias con papel, pesos y licencia; jerarquía (título, subtítulo, texto, pie…) con muestra.
- Recursos: los archivos de la marca por referencia, con categoría, soporte, estado, versión, idioma y campaña.
- Manual, Aplicaciones, Mockups (la marca sobre cosas de verdad con RENDER, `mockups_ui`), Coherencia y Portal
  (paquete de marca y enlace de Drive de solo lectura).
- Familias: una submarca hereda de su madre lo que se marque en Identidad (`brand_core.family`).
"""
from __future__ import annotations

import copy
import json
import os
import threading
import time

from PySide6.QtCore import QRect, QSettings, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QIcon, QImageReader, QKeySequence, QPainter, QPixmap, QShortcut
from PySide6.QtWidgets import (QCheckBox, QColorDialog, QComboBox, QDoubleSpinBox, QFileDialog, QFontComboBox,
                               QFormLayout, QGridLayout, QHBoxLayout, QInputDialog, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QMenu, QMessageBox, QPlainTextEdit, QPushButton,
                               QSpinBox, QToolButton, QVBoxLayout, QWidget)

import flow_assets as FA
import flow_history as FH
import icons as I
import theme
import ui as UI
import workspaces.view_kit as VK
import workspaces.wall as WL
import workspaces.view_layout as VL
from academy.ui.bg import Background
from brand_core import applications as BA
from brand_core import check as CK
from brand_core import family as BF
from brand_core import color as C
from brand_core import guidelines as GL
from brand_core import kit as BK
from brand_core import logos as BL
from brand_core import migrate as MG
from brand_core import model as BM
from brand_core import package as PK
from brand_core import refs as RF
from brand_core import store as BS
from brand_core import suggest as SG
from brand_studio.open_docs import OpenDocs
from textos import claro, coma
import sistema

APP = "PhootFlow"
OPEN_ENV = {"vector": "vector", "design": "graphics", "image": "edits", "photo": "edits"}
FIND, FIND_TIP = "Decir dónde está…", "Si lo has movido. Busca también los demás que falten en esa carpeta"
LINK_TEXT = {"ok": "", "modified": "El archivo ha cambiado desde que se añadió.",
             "missing": "No se encuentra el archivo (se movió o se borró)."}
# clave de la página, icono y título; las secciones futuras salen del catálogo (`frame.add_planned`)
SECTIONS = (("panel", "info", "Panel"), ("identity", "star", "Identidad"), ("logos", "vector", "Logotipos"),
            ("colors", "palette", "Color"), ("type", "text", "Tipografía"), ("assets", "folder", "Recursos"),
            ("guidelines", "flow", "Manual de marca"), ("applications", "graphics", "Aplicaciones"),
            ("mockups", "image", "Mockups"), ("consistency", "check", "Coherencia"), ("portal", "cloud", "Portal"))
KEEP = ("guidelines", "applications", "portal")       # lo hecho con la marca: no se deshace con ella
LIST_STEPS = ("Quitar manual", "Estado del manual", "Quitar aplicación", "Estado de la aplicación")
SECTION_KEYS = tuple(k for k, _i, _t in SECTIONS)
MANUAL_STATUS = {"draft": "Borrador", "in_review": "En revisión", "approved": "Aprobado", "published": "Publicado",
                 "archived": "Archivado"}
MANUAL_STATE = {"current": "al día", "outdated": "la marca ha cambiado", "missing": "no se encuentra el archivo"}



def _doc_name(path: str) -> str:
    """El nombre que el usuario puso al diseño o documento; el del archivo es un código que no le dice nada."""
    try:
        with open(path, encoding="utf-8") as f:
            return str(json.load(f).get("name") or "") or os.path.basename(path)
    except (OSError, ValueError, AttributeError):
        return os.path.basename(path)


def _btn(text: str, kind: str = "ghost", icon: str | None = None, tip: str = "", fn=None) -> QPushButton:
    b = QPushButton(text)
    b.setObjectName(kind)
    b.setCursor(Qt.PointingHandCursor)
    if icon:
        b.setIcon(I.icon(icon, 16))
    if tip:
        b.setToolTip(tip)
    if fn is not None:
        b.clicked.connect(fn)
    return b


def _label(text: str, kind: str = "") -> QLabel:
    lab = QLabel(text)
    if kind:
        lab.setObjectName(kind)
    lab.setWordWrap(True)
    return lab


def _swatch(c: str, w: int = 28, h: int = 28) -> QIcon:
    pm = QPixmap(w, h)
    pm.fill(QColor(c[:7]))
    return QIcon(pm)


def _strip(colors: list[str], w: int = 260, h: int = 26) -> QPixmap:
    pm = QPixmap(w, h)
    pm.fill(Qt.transparent)
    if colors:
        p = QPainter(pm)
        step = w / len(colors)
        for i, c in enumerate(colors):
            p.fillRect(int(i * step), 0, int(step + 1), h, QColor(c[:7]))
        p.end()
    return pm


def _lines(text: str) -> list[str]:
    return [x.strip() for x in text.splitlines() if x.strip()]


def _page(title: str, intro: str = "") -> tuple[VK.Page, QVBoxLayout]:
    """Página del kit común (h1 + línea muted) con su contenido en una tarjeta."""
    page = VK.Page(title, intro)
    page.fill()
    return page, page.card(stretch=1).lay


class LogoStage(QWidget):
    """El logotipo elegido, en grande y sobre el fondo para el que está hecho."""

    def __init__(self):
        super().__init__()
        self.setMinimumSize(320, 220)
        self.pic: QPixmap | None = None
        self.bg = QColor("#FFFFFF")
        self.note = ""

    def show_logo(self, path: str, bg: str, note: str = "") -> None:
        self.pic, self.bg, self.note = None, QColor(bg[:7]), note
        if path:
            r = QImageReader(path)
            r.setAutoTransform(True)
            if r.size().isValid() and max(r.size().width(), r.size().height()) > 1600:
                r.setScaledSize(r.size().scaled(1600, 1600, Qt.KeepAspectRatio))
            pm = QPixmap.fromImage(r.read())
            self.pic = None if pm.isNull() else pm
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        if self.pic is None:
            p.setPen(QColor(theme.MUTED))
            p.drawText(self.rect().adjusted(20, 0, -20, 0), Qt.AlignCenter | Qt.TextWordWrap, self.note)
            return
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        p.setPen(Qt.NoPen)
        p.setBrush(self.bg)
        p.drawRoundedRect(self.rect(), 10, 10)
        size = self.pic.size().scaled(self.width() * 7 // 10, self.height() * 7 // 10, Qt.KeepAspectRatio)
        p.drawPixmap(QRect((self.width() - size.width()) // 2, (self.height() - size.height()) // 2,
                           size.width(), size.height()), self.pic)


class DesignerPage(VK.BorrowBand):
    """La VectorView del Shell dentro de BRAND STUDIO, bajo la banda común con «Volver» (como en TATTOO STUDIO): qué
    logotipo se edita y los colores de la marca a un clic (relleno; clic derecho, trazo)."""

    def __init__(self):
        super().__init__("brand", "Volver a la marca")
        self.option(VK.note("Colores de la marca:", "muted"))
        holder = QWidget()
        self.swatches = QHBoxLayout(holder)
        self.swatches.setContentsMargins(0, 0, 0, 0)
        self.swatches.setSpacing(3)
        self.option(holder)

    def attach(self, view, brand: dict, logo: dict) -> None:  # noqa: D102
        super().attach(view)
        self.set_text(logo["asset"].get("name", "Logotipo"),
                      f"{brand['name']}  ·  {BM.LOGO_VARIANTS[logo['variant']]}  ·  "
                      f"{BM.BACKGROUNDS[logo['background']]}")
        VK.clear_layout(self.swatches)
        for c in BM.palette(brand)[:12]:     # los colores de la marca: contenido, no estilo
            tb = QToolButton()
            tb.setIcon(_swatch(c, 18, 18))
            tb.setToolTip(f"{c}: clic = relleno de lo que dibujes · clic derecho = trazo")
            tb.clicked.connect(lambda _=False, c=c: self._set("fill", c))
            tb.setContextMenuPolicy(Qt.CustomContextMenu)
            tb.customContextMenuRequested.connect(lambda _p, c=c: self._set("stroke", c))
            self.swatches.addWidget(tb)

    def _set(self, key: str, c: str) -> None:
        canvas = getattr(self.view, "canvas", None)
        if canvas is not None:
            canvas.current_style[key] = c


class BrandStudioView(QWidget):
    def __init__(self, cfg_dir: str, host=None, settings: QSettings | None = None):
        super().__init__()
        self.cfg = cfg_dir
        self.host = host
        self.open_in = getattr(host, "open_from_flow", None)
        self.qs = settings if settings is not None else QSettings(APP, APP)   # las pruebas pasan uno temporal
        self.b: dict | None = None
        self.hist: FH.History | None = None
        self._rev = 1
        self._dirty = False
        self._loading = False
        self._designing: str | None = None
        self._drive_job: dict | None = None
        self._big: dict = {}
        self._used_bg, self._used_n, self._used_at = Background(self), 0, ""
        self._used_bg.done.connect(self._used_done)
        try:
            MG.migrate(cfg_dir)
        except (OSError, ValueError):
            pass
        self.save_timer = QTimer(self, singleShot=True, interval=1200, timeout=self.save_now)

        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.frame = VK.WorkspaceFrame("brand")
        v.addWidget(self.frame)
        self.nav, self.pages = self.frame.nav, self.frame.pages
        # barra izquierda + tira y propiedades: docs/estilo_comun.md §6
        self.strip = self.frame.strip("Logotipos", add=lambda: self.add_logo_files(),
                                      add_tip="Añadir archivo… (.pfvector, SVG, PNG…, por referencia)",
                                      empty="Aún no hay logotipos. Añade un archivo con «+» o dibújalo con «Nuevo en "
                                            "Vector».")
        self.l_list = self.strip.list
        self.strip.picked.connect(lambda _i: self._load_logo())
        self.strip.opened.connect(lambda _i: self.edit_logo())
        self.strip.menuAsked.connect(self._logo_menu)
        self.props = self.frame.props(width=280)
        self.side_timer = QTimer(self, singleShot=True, interval=0, timeout=self._refresh_side)
        for key in SECTION_KEYS:                       # los logotipos, en su página; Mockups ya trae su columna
            if key not in ("panel", "logos"):
                self.frame.sides_for(key, strip=False, props=key != "mockups")
        self._topbar()
        builders = (self._dash_page, self._identity_page, self._logos_page, self._color_page, self._type_page,
                    self._assets_page, self._manual_page, self._apps_page, self._mockups_page, self._check_page,
                    self._portal_page)
        for (key, icon, title), build in zip(SECTIONS, builders):
            self.frame.add_page(key, title, icon, build())
        self.frame.add_planned()             # lo que el catálogo aún tenga planificado, con candado
        self.props.page_card("logos", self.l_side)
        for key, title in (("color", "Color"), ("type", "Tipografía"), ("check", "Coherencia")):
            self.props.fact(key, title)
        self.props.table("Proyecto", [("brand", "Marca"), ("colors", "Colores"), ("manual", "Manual"),
                                      ("apps", "Aplicaciones")])
        self.designer = DesignerPage()
        self.designer.back.connect(self.close_designer)
        self.frame.add_hidden("designer", self.designer)
        self.empty = VK.Page("Tus marcas", "Logotipos, color, tipografía, voz y el manual de marca, para usarlos en Graphics, Flow y Vector.")
        self.empty.card(stretch=1).add(VK.Blank("brand", "Tu primera marca", "Todavía no hay marcas. Con una basta para que todo lo que diseñes hable el mismo idioma.",
                                                "Nueva marca", self.new_brand), 1)
        self.empty.fill()
        self.frame.add_hidden("empty", self.empty)
        self.frame.sides_for("empty", strip=False, props=False)
        self.frame.pageChanged.connect(self._go)
        for seq, fn in ((QKeySequence.Undo, self.undo), (QKeySequence.Redo, self.redo),
                        (QKeySequence("Ctrl+Shift+Z"), self.redo), (QKeySequence.Save, self.save_now)):
            QShortcut(seq, self, fn, context=Qt.WidgetWithChildrenShortcut)
        self.frame.go("panel")
        self._fill_pick(self.qs.value("brand/last", "") or BK.active_id(cfg_dir))
        self._open_selected()

    # ------------------------------------------------------------------ barra superior
    @property
    def doc(self) -> dict | None:
        """La marca abierta, con el nombre que esperan el marco y «Últimos trabajos» en todos los espacios."""
        return getattr(self, "b", None)

    def _topbar(self) -> None:
        """La cabecera común del espacio: marca abierta, gestión, nombre y estado a la izquierda; Graphics a la
        derecha."""
        f = self.frame
        self.pick = QComboBox(self)                 # cuál está abierta; se elige en «Abrir otra marca», que el nombre ya está arriba
        self.pick.activated.connect(lambda _i: self._open_selected())
        self.pick.hide()
        more = UI.icon_button("menu", "Tus marcas: abrir otra, crear, duplicar, submarca, importar, exportar, papelera y versiones")
        more.setPopupMode(QToolButton.InstantPopup)
        m = QMenu(more)
        self.m_open = m.addMenu("Abrir otra marca")
        m.aboutToShow.connect(self._fill_open)
        m.addAction(I.icon("plus", 16), "Nueva marca", lambda: self.new_brand())
        m.addSeparator()
        m.addAction("Duplicar la marca", self.duplicate)
        m.addAction("Nueva submarca o línea de producto…", self.new_child)
        m.addSeparator()
        m.addAction("Importar una marca (.pfbrand)…", self.import_brand)
        m.addAction("Exportar una copia (.pfbrand)…", self.export_brand)
        m.addSeparator()
        m.addAction("Versiones guardadas…", self.show_versions)
        m.addAction("Recuperar de la papelera…", self.restore_brand)
        m.addAction("Llevar a la papelera", self.delete_brand)
        more.setMenu(m)
        f.header_left(more)
        self.name = QLineEdit()
        self.name.setObjectName("wsTitle")
        self.name.setPlaceholderText("Nombre de la marca")
        self.name.editingFinished.connect(self._set_name)
        self.name.setMinimumWidth(220)
        f.header_left(self.name)
        self.status = QComboBox()
        for k, n in BM.STATUSES.items():
            self.status.addItem(n, k)
        self.status.setToolTip("Estado de la marca. Una marca aprobada o publicada se puede seguir editando: cada "
                               "cambio sube su revisión y los documentos que la usan avisan.")
        self.status.activated.connect(lambda _i: self._set("status", self.status.currentData(), "Estado"))
        f.header_left(self.status)
        self.b_active = _btn("Usar en Graphics", "ghost", "graphics",
                             "Que esta sea la marca de la pestaña «Marca» de Graphics", self.use_in_graphics)
        f.header_right(self.b_active)
        self.saved = _label("", "muted")
        self.saved.setWordWrap(False)
        f.header_right(self.saved)
        QShortcut(QKeySequence("Ctrl+N"), self, self.new_brand, context=Qt.WidgetWithChildrenShortcut)

    def _fill_open(self) -> None:
        """Las marcas guardadas, con la abierta señalada."""
        self.m_open.clear()
        for i in range(self.pick.count()):
            a = self.m_open.addAction(self.pick.itemText(i), lambda i=i: (self.pick.setCurrentIndex(i), self._open_selected()))
            a.setCheckable(True)
            a.setChecked(i == self.pick.currentIndex())
        self.m_open.setEnabled(self.pick.count() > 1)

    def _fill_pick(self, select: str = "") -> None:
        rows = BS.list_brands(self.cfg)
        by_parent: dict[str, list] = {}
        ids = {r["id"] for r in rows}
        for r in rows:
            by_parent.setdefault(r["parent"] if r["parent"] in ids else "", []).append(r)
        self.pick.blockSignals(True)
        self.pick.clear()

        def add(parent: str, depth: int):
            for r in sorted(by_parent.get(parent, []), key=lambda r: r["name"].lower()):
                self.pick.addItem(("    " * depth + "↳ " if depth else "") + r["name"], r["id"])
                if depth < 4:
                    add(r["id"], depth + 1)
        add("", 0)
        i = self.pick.findData(select)
        self.pick.setCurrentIndex(i if i >= 0 else 0)
        self.pick.blockSignals(False)

    # ------------------------------------------------------------------ marca abierta
    def _open_selected(self) -> None:
        self.save_now()
        bid = self.pick.currentData()
        b = BS.load(self.cfg, bid) if bid else None
        self.b = b
        self.hist = FH.History(b) if b else None
        self._rev = b["revision"] if b else 1
        self._dirty = False
        if b:
            self.qs.setValue("brand/last", b["id"])
        self._show_all()

    def _show_all(self) -> None:
        b = self.b
        has = b is not None
        for w in (self.name, self.status, self.b_active):
            w.setEnabled(has)
        for key in SECTION_KEYS[1:]:
            self.frame.set_enabled(key, has)
        if not has:
            self.name.setText("")
            self.frame.go("empty")
            return
        if self.frame.current() in ("empty", ""):
            self.frame.go("panel")
        self._loading = True
        self.name.setText(b["name"])
        self.status.setCurrentIndex(max(0, self.status.findData(b["status"])))
        self._loading = False
        self._active_state()
        self._fill_identity()
        self._fill_logos()
        self._fill_colors()
        self._fill_type()
        self._fill_assets()
        self._fill_manuals()
        self._fill_apps()
        self._fill_rules()
        self._fill_portal()
        self._fill_inherit_notes()
        self._fill_dash()
        self._saved_text()

    def _go(self, key: str) -> None:
        """Al cambiar de página (señal del marco común)."""
        if key not in SECTION_KEYS:
            return
        if self.b is None:
            self.frame.go("empty")
            return
        if self.designer.view is not None:
            self.close_designer(go=False)
        if key == "panel":
            self._fill_dash()
        elif key == "guidelines":
            self._fill_manuals()
        elif key == "applications":
            self._fill_apps()
        elif key == "mockups":
            if self._dirty:
                self.save_now()
            self.mockups.set_brand(self.b)
        self.side_timer.start()

    # ------------------------------------------------------------------ propiedades
    def _refresh_side(self) -> None:
        """Lo de la derecha: cómo está la marca y qué toca ahora. No cambia nada."""
        b, pr = self.b, self.props
        if b is None:
            return
        colors, f = b["colors"], BM.fonts_for(b)
        if colors:
            c = colors[0]
            ink = "sin CMYK" if not c.get("cmyk") else "CMYK aproximado" if c["cmyk"].get("source") == "aprox" else \
                "CMYK comprobado"
            pr.set_fact("color", f"{c['name']} {c['hex'][:7]} · {ink}" if c["name"] != c["hex"] else
                        f"{c['hex'][:7]} · {ink}", ink != "CMYK comprobado")
        else:
            pr.set_fact("color", "Sin colores todavía", True)
        fonts = [x for x in dict.fromkeys((f["title"], f["body"])) if x]
        pr.set_fact("type", " / ".join(fonts) or "Sin tipografía todavía", not fonts)
        res = self._ck_results if self._ck_brand == b["id"] else None
        bad = {p for p, i in res or [] if i["level"] != "info"}
        pr.set_fact("check", "Sin comprobar" if res is None else "Todo en su sitio" if not bad else
                    f"{len(bad)} documento{'s' if len(bad) != 1 else ''} con avisos", bool(bad))
        manuals = [GL.state(g, b) for g in GL.entries(b)]
        done = BA.superseded(b)
        apps = [BA.state(g, b)[0] for g in BA.entries(b) if g["id"] not in done]
        old = sum(s != "current" for s in apps)
        pr.set_row("brand", f"revisión {b['revision']}")
        pr.set_row("colors", str(len(colors)) if colors else "")
        pr.set_row("manual", "" if not manuals else MANUAL_STATE["current"].capitalize() if
                   all(s == "current" for s in manuals) else "por actualizar")
        pr.set_row("apps", (f"{len(apps)}" + (f" · {old} por actualizar" if old else "")) if apps else "")
        for need, text, key in ((not b["logos"], "Añadir un logotipo", "logos"),
                                (not colors, "Elegir los colores", "colors"),
                                (not fonts, "Elegir la tipografía", "type"),
                                (not manuals, "Crear el manual", "guidelines"),
                                (any(s != "current" for s in manuals), "Actualizar el manual", "guidelines"),
                                (old, "Actualizar las aplicaciones", "applications"),
                                (res is None, "Comprobar la coherencia", "consistency"),
                                (True, "Compartir la marca", "portal")):
            if need:
                break
        here = self.frame.current() == key
        pr.set_next("" if here else text, None if here else (lambda: self.frame.go(key)))
        pr.set_quiet(self.frame.current() == "portal")     # allí la acción principal es «Preparar paquete»

    def _changed(self, label: str, key: str | None = None, refresh: bool = False) -> None:
        if self.b is None or self._loading:
            return
        if self.hist is not None and not self.hist.commit(self.b, label, key):
            return
        self._dirty = True
        self.saved.setText("Sin guardar…")
        self.save_timer.start()
        self.side_timer.start()
        if refresh:
            self._show_all()

    def _set(self, key: str, value, label: str) -> None:
        if self.b is not None and not self._loading and self.b.get(key) != value:
            self.b[key] = value
            self._changed(label, key=key)

    def save_now(self) -> None:
        self.save_timer.stop()
        if self.b is None or not self._dirty:
            return
        self.b["revision"] = self._rev
        try:
            self.b = BS.save(self.cfg, self.b)
        except (OSError, ValueError) as e:
            self.saved.setText(f"No se pudo guardar: {claro(e)}")
            return
        self._rev = self.b["revision"]
        if self.hist is not None:
            self.hist.cur = FH._dump(self.b) if hasattr(FH, "_dump") else self.hist.cur
        self._dirty = False
        self._saved_text()
        self._refresh_pick_name()
        if self.frame.current() == "panel":                        # la revisión que enseña es la que se acaba de guardar
            self._fill_dash()

    def _saved_text(self) -> None:
        if self.b is not None:
            self.saved.setText(f"Revisión {self.b['revision']}" + ("  ·  sin guardar" if self._dirty else ""))
            self.side_timer.start()

    def _refresh_pick_name(self) -> None:
        i = self.pick.findData(self.b["id"]) if self.b else -1
        if i >= 0:
            prefix = self.pick.itemText(i)[:len(self.pick.itemText(i)) - len(self.pick.itemText(i).lstrip(" ↳"))]
            self.pick.setItemText(i, prefix + self.b["name"])

    def undo(self) -> None:
        if self.hist is not None and self.frame.current() != "designer":
            self._step(self.hist.next_undo(), self.hist.undo())

    def redo(self) -> None:
        if self.hist is not None and self.frame.current() != "designer":
            self._step(self.hist.next_redo(), self.hist.redo())

    def _step(self, label: str, d: dict | None) -> None:
        if d is None:
            return
        self._keep_made(d, KEEP[2:] if label in LIST_STEPS else KEEP)
        self.b = d
        self.hist.cur = FH._dump(d)
        self._dirty = True
        self.save_timer.start()
        self._show_all()

    def _keep_made(self, d: dict, keys=()) -> None:
        """Deshacer o volver a una versión cambia la marca, no lo hecho con ella: los manuales, las aplicaciones y los enlaces
        de Drive siguen existiendo, y sin su apunte no se podrían ni cerrar."""
        for k in keys or KEEP:
            if k in self.b:
                d[k] = copy.deepcopy(self.b[k])
            else:
                d.pop(k, None)

    def _made(self) -> None:
        """Se ha hecho algo con la marca (un manual, una aplicación, un paquete, un enlace): se apunta y se guarda, sin
        paso de Ctrl+Z."""
        if self.hist is not None:
            self.hist.cur = FH._dump(self.b)
        self._dirty = True
        self.save_now()
        self.side_timer.start()

    def _docs(self, paths, why: str = "Marca puesta al día") -> OpenDocs:
        return OpenDocs(self.host, paths, why)

    def showEvent(self, e) -> None:
        """Al volver: la marca pudo cambiar en «Mi marca» o en su madre, y sus diseños en GRAPHICS o FLOW."""
        super().showEvent(e)
        if self.b is None or self._dirty or self.designer.view is not None:
            return
        now = BS.load(self.cfg, self.b["id"])
        if now is not None and (now["revision"] != self._rev or GL.brand_hash(now) != GL.brand_hash(self.b)):
            self._reload()
            self._fill_pick(self.b["id"])
        else:
            self._go(self.frame.current())

    def _set_name(self) -> None:
        n = self.name.text().strip()
        if n and self.b is not None and n != self.b["name"]:
            self.b["name"] = n[:120]
            self._changed("Nombre")
            self.save_now()

    # ------------------------------------------------------------------ gestión de marcas
    def new_brand(self, parent: str = "", relation: str = "") -> None:
        name, ok = QInputDialog.getText(self, "Nueva marca", "Nombre de la marca:")
        if not ok or not name.strip():
            return
        self.save_now()
        b = BS.create(self.cfg, name.strip(), parent=parent, relation=relation)
        self._fill_pick(b["id"])
        self._open_selected()
        self.frame.go("identity")

    def new_child(self) -> None:
        if self.b is None:
            return
        items = [n for k, n in BM.RELATIONS.items() if k]
        it, ok = QInputDialog.getItem(self, "Nueva marca relacionada", f"Relación con «{self.b['name']}»:", items,
                                      0, False)
        if ok:
            rel = next(k for k, n in BM.RELATIONS.items() if n == it)
            self.new_brand(self.b["id"], rel)

    def duplicate(self) -> None:
        if self.b is None:
            return
        self.save_now()
        b = BS.duplicate(self.cfg, self.b)
        self._fill_pick(b["id"])
        self._open_selected()

    def delete_brand(self) -> None:
        if self.b is None:
            return
        if QMessageBox.question(self, "BRAND STUDIO", f"¿Llevar «{self.b['name']}» a la papelera de marcas? Se puede "
                                "recuperar. Los documentos que la usan no cambian.") != QMessageBox.Yes:
            return
        bid = self.b["id"]
        self._dirty = False
        BS.delete(self.cfg, bid)
        if BK.active_id(self.cfg) == "" and self.host is not None and hasattr(self.host, "graphics"):
            pass
        self.b = None
        self._fill_pick()
        self._open_selected()

    def restore_brand(self) -> None:
        gone = BS.deleted(self.cfg)
        if not gone:
            QMessageBox.information(self, "BRAND STUDIO", "La papelera de marcas está vacía.")
            return
        import time as _t
        items = [f"{g['name']}  ·  {_t.strftime('%d/%m/%Y %H:%M', _t.localtime(g['deleted']))}" for g in gone]
        it, ok = QInputDialog.getItem(self, "Recuperar marca", "Marca:", items, 0, False)
        if ok:
            try:
                BS.restore_deleted(self.cfg, gone[items.index(it)]["folder"])
            except (OSError, ValueError) as e:
                QMessageBox.warning(self, "BRAND STUDIO", claro(e))
                return
            self._fill_pick(gone[items.index(it)]["id"])
            self._open_selected()

    def show_versions(self) -> None:
        if self.b is None:
            return
        self.save_now()
        vs = BS.versions(self.cfg, self.b["id"])
        if not vs:
            QMessageBox.information(self, "BRAND STUDIO", "Aún no hay versiones guardadas de esta marca.")
            return
        import time as _t
        items = [_t.strftime("%d/%m/%Y %H:%M:%S", _t.localtime(v["when"])) + (f"  ·  {v['label']}" if v["label"]
                                                                              else "") for v in vs]
        it, ok = QInputDialog.getItem(self, "Versiones", "Volver a la versión (lo de ahora queda como versión):",
                                      items, 0, False)
        if not ok:
            return
        old = BS.STORE.restore_version(vs[items.index(it)]["path"])
        BS.STORE.snapshot(self.cfg, self.b, label="Antes de volver a una versión")
        old["id"], old["revision"] = self.b["id"], self._rev
        self._keep_made(old)
        self.b = old
        self._changed("Volver a una versión")
        self.save_now()
        self._reload()                                  # lo heredado, como está ahora la madre

    def import_brand(self) -> None:
        p, _ = QFileDialog.getOpenFileName(self, "Importar marca", "", f"Marca de PhootFlow (*{BM.EXT})")
        if not p:
            return
        try:
            b = BS.import_file(self.cfg, p)
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, "BRAND STUDIO", f"No se pudo importar:\n{claro(e)}")
            return
        self._fill_pick(b["id"])
        self._open_selected()

    def export_brand(self) -> None:
        if self.b is None:
            return
        self.save_now()
        p, _ = QFileDialog.getSaveFileName(self, "Exportar una copia", self.b["name"] + BM.EXT,
                                           f"Marca de PhootFlow (*{BM.EXT})")
        if p:
            from flow_store import _write_json
            try:
                _write_json(p, BS.for_others(self.b), compact=False)
            except OSError as e:
                QMessageBox.warning(self, "BRAND STUDIO", f"No se pudo exportar:\n{claro(e)}")

    def use_in_graphics(self) -> None:
        if self.b is None:
            return
        self.save_now()
        BK.set_active(self.cfg, self.b["id"])
        g = getattr(self.host, "graphics", None)
        if g is not None and hasattr(g, "brand_reload"):
            g.brand_reload()
        self._active_state()

    def _active_state(self) -> None:
        on = self.b is not None and BK.active_id(self.cfg) == self.b["id"]
        self.b_active.setText("  Marca de Graphics" if on else "  Usar en Graphics")
        self.b_active.setIcon(I.icon("check" if on else "graphics", 16))
        self.b_active.setEnabled(self.b is not None and not on)

    # ------------------------------------------------------------------ Panel
    def _dash_page(self) -> QWidget:
        sc = VK.Page("La marca de un vistazo", "Sus logotipos, sus colores y lo que queda por mirar.")
        logos, side = sc.row("Logotipos", "Resumen", stretches=(5, 3))
        sc.fill()
        v = side.lay
        self.d_logos = WL.Wall(VK.space_color(VK._ws("brand")))
        self.d_logos.setToolTip("Clic: verlo en Logotipos")
        self.d_logos.itemClicked.connect(lambda it: self._from_panel(it.data(Qt.UserRole)))
        logos.add(self.d_logos, 1)
        self.d_none = logos.add(VK.Blank("brand", "Aún sin logotipos", "Dibuja el primero en Vector o añade un archivo que ya tengas.", "Ir a Logotipos",
                                         lambda: self.frame.go("logos")), 1)
        self.d_head = _label("", "muted")
        v.addWidget(self.d_head)
        self.d_colors = QLabel()
        v.addWidget(self.d_colors)
        self.d_type = _label("")
        v.addWidget(self.d_type)
        v.addWidget(_label("AVISOS", "cardTitle"))
        self.d_warn = _label("", "warn")
        v.addWidget(self.d_warn)
        v.addWidget(_label("DONDE SE USA", "cardTitle"))
        self.d_used = _label("", "muted")
        v.addWidget(self.d_used)
        v.addStretch(1)
        return sc

    def _fill_dash(self) -> None:
        b = self.b
        if b is None or not hasattr(self, "d_head"):
            return
        rel = BM.RELATIONS.get(b["relation"], "")
        parent = BS.load(self.cfg, b["parent"]) if b["parent"] else None
        kids = BS.children(self.cfg, b["id"])
        bits = [BM.STATUSES[b["status"]], f"revisión {b['revision']}"]
        if parent:
            bits.append(f"{rel} de «{parent['name']}»")
        if kids:
            bits.append(f"{len(kids)} marca{'s' if len(kids) != 1 else ''} relacionada{'s' if len(kids) != 1 else ''}")
        if BK.active_id(self.cfg) == b["id"]:
            bits.append("marca de Graphics")
        self.d_head.setText("  ·  ".join(bits) + (f"\n{b['identity']['tagline']}" if b["identity"]["tagline"]
                                                    else ""))
        pal = BM.palette(b)
        self.d_colors.setPixmap(_strip(pal, 260, 40) if pal else QPixmap())
        self.d_colors.setToolTip("  ".join(pal))
        f = BM.fonts_for(b)
        self.d_type.setText(f"Títulos: {f['title'] or '—'}    ·    Texto: {f['body'] or '—'}")
        self.d_logos.clear()
        for lg in b["logos"]:
            it = QListWidgetItem(I.icon("vector", 64), BM.LOGO_VARIANTS[lg["variant"]])
            it.setData(Qt.UserRole, lg["id"])
            it.setData(WL.NOTE, lg["asset"].get("name", ""))
            it.setData(WL.PAPER, self._logo_bg(lg)[:7])
            it.setData(WL.PIC, self._logo_big(lg))
            self.d_logos.addItem(it)
        self.d_logos.setVisible(bool(b["logos"]))
        self.d_none.setVisible(not b["logos"])
        self.d_warn.setText("\n".join("• " + w for w in self.warnings()) or "Sin avisos.")
        self._ask_used()

    def _logo_big(self, lg: dict) -> QPixmap | None:
        """Un logotipo del Panel, en grande; cada archivo se pinta una vez mientras no cambie."""
        path = lg["asset"].get("path") or ""
        try:
            key = (path, os.stat(path).st_mtime_ns, self.b["id"])
        except OSError:
            return None
        if key not in self._big:
            png = BA.logo_png(self.cfg, self.b, lg)
            pm = QPixmap(png[0]) if png else QPixmap()
            self._big[key] = None if pm.isNull() else pm.scaled(WL.SIDE, WL.SIDE, Qt.KeepAspectRatio, Qt.SmoothTransformation) if max(pm.width(), pm.height()) > WL.SIDE else pm
        return self._big[key]

    def _from_panel(self, lid: str) -> None:
        self.frame.go("logos")
        for i in range(self.l_list.count()):
            if self.l_list.item(i).data(Qt.UserRole) == lid:
                self.l_list.setCurrentRow(i)

    def _ask_used(self) -> None:
        """«Dónde se usa», en otro hilo: hay que leer todos los diseños, y con cientos la ventana se paraba al entrar."""
        if self._used_at != self.b["id"]:
            self.d_used.setText("Mirando qué diseños la usan…")
        self._used_n += 1
        b, cfg = copy.deepcopy(self.b), self.cfg
        self._used_bg.run((self._used_n, b["id"]), lambda: RF.summary(cfg, b))

    def _used_done(self, tag, text) -> None:
        if tag[0] == self._used_n and isinstance(text, str):          # solo lo último que se preguntó
            self._used_at = tag[1]
            self.d_used.setText(text)

    def warnings(self) -> list[str]:
        b = self.b
        out = []
        for sh in PK.due(b):
            out.append(f"El enlace «{sh['name']}» caducó el {sh['expires']} y sigue abierto: ciérralo en Portal.")
        if not b["logos"]:
            out.append("La marca no tiene logotipos.")
        elif not BM.logos_by_variant(b, "principal"):
            out.append("Ningún logotipo está marcado como principal.")
        for lg in b["logos"]:
            st = FA.link_status(lg["asset"]) if lg["asset"].get("path") else "missing"
            if st != "ok":
                out.append(f"Logotipo «{lg['asset'].get('name')}»: {LINK_TEXT[st].lower()}")
        if not b["colors"]:
            out.append("La marca no tiene colores.")
        for c in b["colors"]:
            if not c.get("cmyk"):
                out.append(f"«{c['name']}» no tiene CMYK para imprenta.")
            elif c["cmyk"].get("source") == "aprox":
                out.append(f"«{c['name']}»: CMYK aproximado (sin perfil ICC de la imprenta).")
        seen = set()
        for fam in b["typography"]["families"]:
            if fam["license"] in ("?", "personal") and fam["family"] not in seen:
                seen.add(fam["family"])
                out.append(f"Fuente «{fam['family']}»: licencia {BM.FONT_LICENSES[fam['license']].lower()}.")
        for r in b["assets"]:
            if r["asset"].get("path") and FA.link_status(r["asset"]) == "missing":
                out.append(f"Recurso «{r['asset'].get('name')}»: no se encuentra el archivo.")
        return out

    # ------------------------------------------------------------------ Identidad
    def _identity_page(self) -> QWidget:
        sc, v = _page("Identidad", "Concepto, valores y voz de la marca. Se guarda solo.")
        f = QFormLayout()
        self.i_rel = QComboBox()
        for k, n in BM.RELATIONS.items():
            self.i_rel.addItem(n, k)
        self.i_rel.activated.connect(lambda _i: self._set_relation())
        self.i_parent = QComboBox()
        self.i_parent.activated.connect(lambda _i: self._set_relation())
        r = QHBoxLayout()
        r.addWidget(self.i_rel)
        r.addWidget(QLabel("de"))
        r.addWidget(self.i_parent, 1)
        f.addRow("Relación", r)
        inh = QWidget()
        g = QGridLayout(inh)
        g.setContentsMargins(0, 0, 0, 0)
        self.i_inh: dict[str, QCheckBox] = {}
        for n, (area, text) in enumerate(BM.INHERIT.items()):
            cb = QCheckBox(text)
            cb.setToolTip("Se toma de la marca madre y sigue sus cambios. Si lo cambias en esta marca, pasa a ser "
                          "suyo. Quitar la marca conserva lo que ves como copia propia.")
            cb.toggled.connect(lambda on, area=area: self._set_inherit(area, on))
            g.addWidget(cb, n // 3, n % 3)
            self.i_inh[area] = cb
        f.addRow("Hereda", inh)
        self.i_from = _label("", "muted")
        f.addRow("", self.i_from)
        self.i_fields = {}
        for key, lab, multi in (("tagline", "Eslogan", False), ("description", "Descripción institucional", True),
                                ("story", "Historia y concepto", True), ("mission", "Misión", True),
                                ("vision", "Visión", True), ("values", "Valores (uno por línea)", True),
                                ("personality", "Personalidad (un rasgo por línea)", True)):
            w = QPlainTextEdit() if multi else QLineEdit()
            if multi:
                w.setFixedHeight(64)
                w.textChanged.connect(lambda key=key: self._ident(key))
            else:
                w.textEdited.connect(lambda _t, key=key: self._ident(key))
            self.i_fields[key] = w
            f.addRow(lab, w)
        v.addLayout(f)
        v.addWidget(_label("VOZ DE LA MARCA", "cardTitle"))
        f2 = QFormLayout()
        self.v_fields = {}
        for key, lab in (("tone", "Tono de comunicación"), ("messages", "Mensajes principales (uno por línea)"),
                         ("terms", "Terminología (uno por línea)"), ("prefer", "Palabras recomendadas"),
                         ("avoid", "Palabras que se evitan"), ("boilerplate", "Texto corporativo")):
            w = QPlainTextEdit()
            w.setFixedHeight(56 if key != "boilerplate" else 80)
            w.textChanged.connect(lambda key=key: self._voice(key))
            self.v_fields[key] = w
            f2.addRow(lab, w)
        v.addLayout(f2)
        v.addWidget(_label("NORMAS DE USO", "cardTitle"))
        self.i_notes = QPlainTextEdit()
        self.i_notes.setPlaceholderText("Lo que no cabe en otro sitio: qué no hacer, excepciones, contactos…")
        self.i_notes.setFixedHeight(80)
        self.i_notes.textChanged.connect(lambda: self._set("notes", self.i_notes.toPlainText(), "Normas de uso"))
        v.addWidget(self.i_notes)
        v.addStretch(1)
        return sc

    def _fill_identity(self) -> None:
        b = self.b
        self._loading = True
        self.i_rel.setCurrentIndex(max(0, self.i_rel.findData(b["relation"])))
        self.i_parent.clear()
        self.i_parent.addItem("—", "")
        banned = {b["id"]} | self._descendants(b["id"])
        for r in BS.list_brands(self.cfg):
            if r["id"] not in banned:
                self.i_parent.addItem(r["name"], r["id"])
        self.i_parent.setCurrentIndex(max(0, self.i_parent.findData(b["parent"])))
        for area, cb in self.i_inh.items():
            cb.setEnabled(bool(b["parent"]))
            cb.setChecked(area in (b.get("inherit") or []))
        src = BF.source(b)
        self.i_from.setText(f"Lo marcado se toma de «{src['name']}» y sigue sus cambios." if src else
                            "Sin marca madre: no hereda nada." if not b["parent"] else
                            "No se encuentra la marca madre: se usa lo que tiene esta marca.")
        for key, w in self.i_fields.items():
            val = b["identity"].get(key, "")
            text = "\n".join(val) if isinstance(val, list) else val
            if isinstance(w, QLineEdit):
                w.setText(text)
            elif w.toPlainText() != text:
                w.setPlainText(text)
        for key, w in self.v_fields.items():
            val = b["voice"].get(key, "")
            text = "\n".join(val) if isinstance(val, list) else val
            if w.toPlainText() != text:
                w.setPlainText(text)
        if self.i_notes.toPlainText() != b.get("notes", ""):
            self.i_notes.setPlainText(b.get("notes", ""))
        self._loading = False

    def _descendants(self, bid: str) -> set:
        rows = BS.list_brands(self.cfg)
        out, todo = set(), [bid]
        while todo:
            cur = todo.pop()
            for r in rows:
                if r["parent"] == cur and r["id"] not in out:
                    out.add(r["id"])
                    todo.append(r["id"])
        return out

    def _set_relation(self) -> None:
        if self.b is None or self._loading:
            return
        parent = self.i_parent.currentData() or ""
        rel = self.i_rel.currentData() or ""
        if parent and not rel:
            rel = "sub"
        if not parent:
            rel = ""
        if parent and not self.b.get("parent"):
            self.b["inherit"] = BF.default_inherit(self.b)   # hereda lo que aún no tiene
        self.b["parent"], self.b["relation"] = parent, rel
        self._changed("Relación")
        self.save_now()
        self._reload()
        self._fill_pick(self.b["id"])
        self._loading = True
        self.i_rel.setCurrentIndex(max(0, self.i_rel.findData(rel)))
        self._loading = False

    def _ident(self, key: str) -> None:
        if self.b is None or self._loading:
            return
        w = self.i_fields[key]
        text = w.text() if isinstance(w, QLineEdit) else w.toPlainText()
        self.b["identity"][key] = _lines(text) if key in ("values", "personality") else text
        self._changed("Identidad", key="ident-" + key)

    def _voice(self, key: str) -> None:
        if self.b is None or self._loading:
            return
        text = self.v_fields[key].toPlainText()
        self.b["voice"][key] = text if key in ("tone", "boilerplate") else _lines(text)
        self._changed("Voz de la marca", key="voice-" + key)

    # ------------------------------------------------------------------ Logotipos
    def _thumb_icon(self, rec: dict) -> QIcon:
        import tattoo.thumbs as TT
        p = TT.thumbnail(self.cfg, rec, sub="marcas")
        return QIcon(p) if p else I.icon("image", 48)

    def _logos_page(self) -> QWidget:
        sc, v = _page("Logotipos", "Cada logotipo es un archivo de la biblioteca (por referencia: nunca se copia). Se "
                                   "dibujan en Vector; las variantes de color se crean en un archivo nuevo.")
        v.addWidget(self._inh_note("logos"))
        chips = UI.FlowLayout()
        for t, tip, fn in (("Paleta", "Los colores de la marca", lambda: self.frame.go("colors")),
                           ("Tipografía", "Las fuentes de la marca", lambda: self.frame.go("type")),
                           ("Manual", "El manual de marca", lambda: self.frame.go("guidelines")),
                           ("Comprobar coherencia", "Mira si los diseños que usan la marca la respetan",
                            self._check_now)):
            chips.addWidget(_btn(t, "chip", None, tip, lambda _=False, f=fn: f()))
        v.addLayout(chips)
        self.l_stage = LogoStage()
        v.addWidget(self.l_stage, 1)
        self.l_side = QWidget()                        # sus datos van a Propiedades
        right = QVBoxLayout(self.l_side)
        right.setContentsMargins(0, 0, 0, 0)
        f = QFormLayout()
        f.setRowWrapPolicy(QFormLayout.WrapLongRows)
        self.l_variant = QComboBox()
        for k, n in BM.LOGO_VARIANTS.items():
            self.l_variant.addItem(n, k)
        self.l_variant.activated.connect(lambda _i: self._logo_set("variant", self.l_variant.currentData()))
        f.addRow("Variante", self.l_variant)
        self.l_bg = QComboBox()
        for k, n in BM.BACKGROUNDS.items():
            self.l_bg.addItem(n, k)
        self.l_bg.activated.connect(lambda _i: self._logo_set("background", self.l_bg.currentData()))
        f.addRow("Fondo", self.l_bg)
        self.l_min_mm = QDoubleSpinBox(decimals=1, minimum=0, maximum=10000, suffix=" mm", specialValueText="—")
        self.l_min_px = QSpinBox(minimum=0, maximum=100000, suffix=" px", specialValueText="—")
        self.l_min_mm.valueChanged.connect(lambda x: self._logo_set("min", {"mm": x, "px": self.l_min_px.value()},
                                                                    hist="min"))
        self.l_min_px.valueChanged.connect(lambda x: self._logo_set("min", {"mm": self.l_min_mm.value(), "px": x},
                                                                    hist="min"))
        f.addRow("Mínimo impreso", self.l_min_mm)
        f.addRow("Mínimo en pantalla", self.l_min_px)
        self.l_cs = QDoubleSpinBox(decimals=2, minimum=0, maximum=1000)
        self.l_cs_unit = QComboBox()
        for k, n in BM.CLEAR_UNITS.items():
            self.l_cs_unit.addItem(n, k)
        self.l_cs.valueChanged.connect(lambda _x: self._logo_cs())
        self.l_cs_unit.activated.connect(lambda _i: self._logo_cs())
        f.addRow("Área de protección", self.l_cs)
        f.addRow("", self.l_cs_unit)
        self.l_uses = {}
        ug = QGridLayout()
        for i, (k, n) in enumerate((k, n) for k, n in BM.SUPPORTS.items() if k):
            cb = QCheckBox(n)
            cb.toggled.connect(lambda _on: self._logo_uses())
            self.l_uses[k] = cb
            ug.addWidget(cb, i // 2, i % 2)
        f.addRow("Soportes", ug)
        self.l_notes = QPlainTextEdit()
        self.l_notes.setFixedHeight(60)
        self.l_notes.textChanged.connect(lambda: self._logo_set("notes", self.l_notes.toPlainText(), hist="notes"))
        f.addRow("Notas", self.l_notes)
        right.addLayout(f)
        self.l_link = _label("", "warn")
        right.addWidget(self.l_link)
        self.l_find = _btn(FIND, "ghost", "folder", FIND_TIP, lambda: self.find_file(self._cur_logo()))
        right.addWidget(self.l_find)
        g = UI.FlowLayout()
        need = []
        for i, (t, icon, tip, fn) in enumerate((
                ("Nuevo en Vector", "plus", "Un documento de Vector vacío con los colores de la marca", self.new_logo),
                ("Añadir archivo…", "folder", ".pfvector, SVG, PNG… (por referencia)", self.add_logo_files),
                ("Editar", "pen", "En Vector (los .pfvector, aquí mismo) o en su entorno", self.edit_logo),
                ("Crear variante…", "invert", "Monocromático, negativo o positivo en un archivo nuevo",
                 self.derive_logo),
                ("Subir", "up", "", lambda: self._move_logo(-1)), ("Bajar", "down", "", lambda: self._move_logo(1)),
                ("Quitar de la marca", "trash", "El archivo no se borra", self.remove_logo))):
            b = _btn(t, "ghost", icon, tip, fn)
            if i > 1:
                need.append(b)
            g.addWidget(b)
        VK.needs(self.l_list, *need)
        v.addLayout(g)
        sc.fill()
        return sc

    def _check_now(self) -> None:
        self.frame.go("consistency")
        self.run_check()

    def _logo_menu(self, _lid: str, pos) -> None:
        m = QMenu(self)
        m.addAction(I.icon("pen", 16), "Editar", self.edit_logo)
        m.addAction(I.icon("invert", 16), "Crear variante…", self.derive_logo)
        m.addAction(I.icon("up", 16), "Subir", lambda: self._move_logo(-1))
        m.addAction(I.icon("down", 16), "Bajar", lambda: self._move_logo(1))
        m.addSeparator()
        m.addAction(I.icon("trash", 16), "Quitar de la marca", self.remove_logo)
        m.exec(pos)

    def _logo_bg(self, lg: dict) -> str:
        """El fondo para el que está hecho el logotipo: sobre el del programa, uno oscuro o uno claro no se leerían."""
        pal = BM.palette(self.b)
        return {"dark": "#14161B", "color": pal[0] if pal else "#14161B"}.get(lg["background"], "#FFFFFF")

    def _logo_icon(self, lg: dict, w: int = 120, h: int = 80) -> QIcon:
        got = self._thumb_icon(lg["asset"])
        if not lg["asset"].get("path") or FA.link_status(lg["asset"]) == "missing":
            return got
        pm = QPixmap(w * 2, h * 2)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(self._logo_bg(lg)[:7]))
        p.drawRoundedRect(pm.rect(), 16, 16)
        got.paint(p, pm.rect().adjusted(16, 14, -16, -14))
        p.end()
        return QIcon(pm)

    def _show_stage(self) -> None:
        lg = self._cur_logo()
        if lg is None:
            self.l_stage.show_logo("", "#FFFFFF", "Aquí se ve el logotipo que elijas a la izquierda.")
            return
        png = BA.logo_png(self.cfg, self.b, lg)
        self.l_stage.show_logo(png[0] if png else "", self._logo_bg(lg), "Este archivo no se puede ver aquí.")

    def _cur_logo(self) -> dict | None:
        it = self.l_list.currentItem()
        if it is None or self.b is None:
            return None
        return next((lg for lg in self.b["logos"] if lg["id"] == it.data(Qt.UserRole)), None)

    def _fill_logos(self, select: str | None = None) -> None:
        cur = select or (self.l_list.currentItem().data(Qt.UserRole) if self.l_list.currentItem() else None)
        ids = [lg["id"] for lg in self.b["logos"]]
        self.strip.set_items([(lg["id"], lg["asset"].get("name", ""), BM.LOGO_VARIANTS[lg["variant"]],
                               self._logo_icon(lg),
                               not lg["asset"].get("path") or FA.link_status(lg["asset"]) == "missing")
                              for lg in self.b["logos"]], cur if cur in ids else (ids or [""])[0])
        self._load_logo()

    def _load_logo(self) -> None:
        lg = self._cur_logo()
        self._loading = True
        for w in (self.l_variant, self.l_bg, self.l_min_mm, self.l_min_px, self.l_cs, self.l_cs_unit, self.l_notes,
                  *self.l_uses.values()):
            w.setEnabled(lg is not None)
        if lg:
            self.l_variant.setCurrentIndex(self.l_variant.findData(lg["variant"]))
            self.l_bg.setCurrentIndex(self.l_bg.findData(lg["background"]))
            self.l_min_mm.setValue(lg["min"]["mm"])
            self.l_min_px.setValue(lg["min"]["px"])
            self.l_cs.setValue(lg["clear_space"]["value"])
            self.l_cs_unit.setCurrentIndex(self.l_cs_unit.findData(lg["clear_space"]["unit"]))
            for k, cb in self.l_uses.items():
                cb.setChecked(k in lg["uses"])
            if self.l_notes.toPlainText() != lg["notes"]:
                self.l_notes.setPlainText(lg["notes"])
            st = FA.link_status(lg["asset"]) if lg["asset"].get("path") else "missing"
            self.l_link.setText(LINK_TEXT[st] + (f"\n{lg['asset'].get('path', '')}" if st != "ok" else ""))
            self.l_link.setToolTip(lg["asset"].get("path", ""))
        else:
            self.l_link.setText("")
        self.l_find.setVisible(lg is not None and st == "missing")
        self._loading = False
        self._show_stage()

    def _add_logo_record(self, rec: dict, variant: str = "") -> dict:
        lg = BM.new_logo(rec, variant or ("principal" if not self.b["logos"] else "secundario"))
        self.b["logos"].append(lg)
        return lg

    def new_logo(self) -> None:
        if self.b is None:
            return
        name, ok = QInputDialog.getText(self, "Nuevo logotipo", "Nombre:", text=f"{self.b['name']} logotipo")
        if not ok:
            return
        path = BL.new_logo_document(self.cfg, self.b, name)
        lg = self._add_logo_record(FA.asset_record(path, "vector"))
        self._changed("Nuevo logotipo")
        self.save_now()
        self._fill_logos(lg["id"])
        self.edit_logo()

    def add_logo_files(self) -> None:
        if self.b is None:
            return
        paths, _ = QFileDialog.getOpenFileNames(self, "Añadir logotipos", "",
                                                "Logotipos (*.pfvector *.svg *.png *.webp *.jpg *.jpeg *.tif *.tiff);;"
                                                "Todos los archivos (*)")
        last, bad = None, []
        have = {os.path.normcase(lg["asset"].get("path", "")) for lg in self.b["logos"]}
        for p in paths:
            if os.path.normcase(os.path.abspath(p)) in have:
                continue
            try:
                if p.lower().endswith(".svg"):
                    from ai_core.vectorize.sanitize import sanitize
                    with open(p, "rb") as f:
                        sanitize(f.read())   # un SVG roto o peligroso no entra
                last = self._add_logo_record(FA.asset_record(p, "file"))
            except Exception as e:  # noqa: BLE001
                bad.append(f"{os.path.basename(p)}: {claro(e)}")
        if last:
            self._changed("Añadir logotipos")
            self._fill_logos(last["id"])
        if bad:
            QMessageBox.warning(self, "BRAND STUDIO", "No se añadieron:\n" + "\n".join(bad))

    def remove_logo(self) -> None:
        lg = self._cur_logo()
        if lg:
            self.b["logos"] = [x for x in self.b["logos"] if x["id"] != lg["id"]]
            self._changed("Quitar logotipo")
            self._fill_logos()

    def _move_logo(self, d: int) -> None:
        lg = self._cur_logo()
        if not lg:
            return
        i = self.b["logos"].index(lg)
        j = i + d
        if 0 <= j < len(self.b["logos"]):
            self.b["logos"][i], self.b["logos"][j] = self.b["logos"][j], self.b["logos"][i]
            self._changed("Ordenar logotipos")
            self._fill_logos(lg["id"])

    def _logo_cs(self) -> None:
        self._logo_set("clear_space", {"unit": self.l_cs_unit.currentData(), "value": self.l_cs.value()},
                       hist="cs")

    def _logo_uses(self) -> None:
        self._logo_set("uses", [k for k, cb in self.l_uses.items() if cb.isChecked()], hist="uses")

    def derive_logo(self) -> None:
        lg = self._cur_logo()
        if not lg:
            return
        src = lg["asset"].get("path", "")
        if not src.lower().endswith(".pfvector") or not os.path.isfile(src):
            QMessageBox.information(self, "BRAND STUDIO", "Las variantes de color se crean a partir de un logotipo "
                                    "hecho en Vector (.pfvector). Para un PNG o un SVG, ábrelo en Vector y guárdalo.")
            return
        items = list(BL.DERIVED.values())
        it, ok = QInputDialog.getItem(self, "Crear variante", "Variante (el original no cambia):", items, 0, False)
        if not ok:
            return
        kind = list(BL.DERIVED)[items.index(it)]
        color = ""
        if kind == "monocromo":
            pal = BM.palette(self.b)
            choices = pal + ["Negro"]
            c, ok = QInputDialog.getItem(self, "Monocromático", "Color:", choices, 0, False)
            if not ok:
                return
            color = "" if c.startswith("Negro") else c    # sin color = negro
        try:
            path, rep = BL.derive_variant(src, kind, color)
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, "BRAND STUDIO", claro(e))
            return
        new = self._add_logo_record(FA.asset_record(path, "vector"), kind)
        new["background"] = {"negativo": "dark", "positivo": "light"}.get(kind, lg["background"])
        new["min"], new["clear_space"] = dict(lg["min"]), dict(lg["clear_space"])
        self._changed("Crear variante")
        self.save_now()
        self._fill_logos(new["id"])
        if rep["images"]:
            QMessageBox.information(self, "BRAND STUDIO", "Variante creada. El logotipo lleva dentro alguna "
                                    "imagen, y a las imágenes no se les puede cambiar el color: revísalo en Vector.")

    def find_file(self, item: dict | None) -> int:
        """«Decir dónde está…»: el archivo movido, y con él los demás perdidos que estén en esa misma carpeta."""
        if not item:
            return 0
        old = item["asset"].get("path", "")
        p, _ = QFileDialog.getOpenFileName(self, f"¿Dónde está «{os.path.basename(old)}»?", "",
                                           f"Archivos iguales (*{os.path.splitext(old)[1] or '.*'});;Todos los archivos (*)")
        if not p:
            return 0
        found = {item["id"]: p}
        for x in self.b["logos"] + self.b["assets"]:
            q = os.path.join(os.path.dirname(p), os.path.basename(x["asset"].get("path", "")))
            if x["id"] not in found and FA.link_status(x["asset"]) == "missing" and os.path.isfile(q):
                found[x["id"]] = q
        for x in self.b["logos"] + self.b["assets"]:
            if x["id"] in found:                  # con su id de siempre: si es el mismo archivo, nada se queda atrás
                rec = FA.asset_record(found[x["id"]], x["asset"].get("module", "file"))
                x["asset"].update({k: rec[k] for k in ("path", "mtime", "size") if k in rec})
        self._changed("Decir dónde está")
        self._fill_logos()
        self._fill_assets()
        return len(found)

    # ---- Designer (la VectorView del Shell)
    def edit_logo(self) -> None:
        lg = self._cur_logo()
        if not lg:
            return
        path = lg["asset"].get("path", "")
        if not os.path.isfile(path):
            QMessageBox.warning(self, "BRAND STUDIO", "No se encuentra el archivo del logotipo.")
            return
        if path.lower().endswith(".pfvector") and self.open_designer(lg, path):
            return
        env = OPEN_ENV.get(lg["asset"].get("kind", ""))
        if path.lower().endswith(".svg"):
            env = "vector"
        if env is None or self.open_in is None:
            QMessageBox.information(self, "BRAND STUDIO", path)
            return
        self.save_now()
        self.open_in(env, path)

    def open_designer(self, lg: dict, path: str) -> bool:
        borrow = getattr(self.host, "borrow_view", None)
        view = borrow("vector", self) if borrow else None
        if view is None:
            return False
        self.save_now()
        if not view.open_path(path):
            self.host.return_views()
            return False
        self.designer.attach(view, self.b, lg)
        self._designing = lg["id"]
        self.frame.go("designer")
        return True

    def release_view(self, env: str, view) -> None:
        """El Shell recoge la vista prestada (al cambiar de entorno o desde «Volver a la marca»)."""
        if self.designer.view is view:
            view.save_now()
            self.designer.detach()
            self._after_design()

    def shutdown(self) -> None:
        """Al cerrar PhootFlow: el logotipo que se estaba dibujando y lo último escrito quedan guardados."""
        if self.designer.view is not None:
            self.close_designer(go=False)
        if self._drive_job is not None and self._drive_job["over"].wait(20):    # que no quede un enlace abierto sin apuntar
            self._drive_done("", self._drive_job)
        self.save_now()

    def close_designer(self, go: bool = True) -> None:
        if self.designer.view is not None and hasattr(self.host, "return_views"):
            self.host.return_views()
        elif self.designer.view is not None:
            self.designer.view.save_now()
            self.designer.detach()
            self._after_design()
        if go:
            self.frame.go("logos")

    def _after_design(self) -> None:
        lid, self._designing = self._designing, None
        lg = next((x for x in (self.b or {}).get("logos", []) if x["id"] == lid), None)
        if lg and lg["asset"].get("path") and os.path.isfile(lg["asset"]["path"]):
            new = FA.asset_record(lg["asset"]["path"], lg["asset"].get("module", "vector"),
                                  name=lg["asset"].get("name", ""))
            if (new["mtime"], new["size"]) != (lg["asset"].get("mtime"), lg["asset"].get("size")):
                lg["asset"].update(mtime=new["mtime"], size=new["size"])   # lo cambiado aquí no es «cambió fuera»
                self._changed("Editar logotipo")
                self.save_now()
            self._fill_logos(lid)
            self._fill_dash()

    # ------------------------------------------------------------------ Color
    def _color_page(self) -> QWidget:
        sc, v = _page("Color", "Colores con nombre y papel. El CMYK con el perfil ICC de tu imprenta es el fiable; "
                               "sin perfil es una aproximación y se dice. Pantone y otras referencias: solo las que "
                               "escribas tú (márcalas como verificadas cuando las compruebes con la carta).")
        v.addWidget(self._inh_note("colors"))
        h = QHBoxLayout()
        left = QVBoxLayout()
        self.c_list = QListWidget()
        self.c_list.setIconSize(QSize(28, 28))
        self.c_list.setMinimumWidth(180)
        self.c_list.currentRowChanged.connect(lambda _r: self._load_color())
        left.addWidget(self.c_list, 1)
        r = QHBoxLayout()
        r.addWidget(_btn("Añadir", "ghost", "plus", "", self.add_color))
        need = [_btn("", "ghost", "up", "Subir", lambda: self._move_color(-1)),
                _btn("", "ghost", "down", "Bajar", lambda: self._move_color(1)),
                _btn("", "ghost", "trash", "Quitar", self.remove_color)]
        for b in need:
            b.setFixedWidth(36)
            r.addWidget(b)
        left.addLayout(r)
        left.addWidget(_btn("Propuestas…", "ghost", "wand", "Armonías, neutros, colores del logo o de una imagen y "
                            "variantes accesibles. Solo cambian la marca si aceptas una.", lambda: self.suggest_colors()))
        h.addLayout(left, 1)
        f = QFormLayout()
        self.c_name = QLineEdit()
        self.c_name.textEdited.connect(lambda t: self._color_set("name", t.strip() or self._cur_color()["hex"]))
        f.addRow("Nombre", self.c_name)
        self.c_role = QComboBox()
        for k, n in BM.COLOR_ROLES.items():
            self.c_role.addItem(n, k)
        self.c_role.activated.connect(lambda _i: self._color_set("role", self.c_role.currentData(), refresh=True))
        f.addRow("Papel", self.c_role)
        self.c_hex = QLineEdit()
        self.c_hex.setMaxLength(7)
        self.c_hex.editingFinished.connect(self._color_hex)
        r = QHBoxLayout()
        r.addWidget(self.c_hex)
        need.append(_btn("Elegir…", "ghost", "dropper", "", self._color_pick))
        r.addWidget(need[-1])
        f.addRow("HEX", r)
        self.c_info = _label("", "muted")
        f.addRow("", self.c_info)
        self.c_cmyk = [QSpinBox(minimum=0, maximum=100, prefix=p) for p in ("C ", "M ", "Y ", "K ")]
        r = QHBoxLayout()
        for sp in self.c_cmyk:
            sp.valueChanged.connect(lambda _x: self._color_cmyk_manual())
            r.addWidget(sp)
        f.addRow("CMYK", r)
        self.c_cmyk_src = _label("", "muted")
        r = QHBoxLayout()
        need += [_btn("Con perfil ICC…", "ghost", "", "El perfil CMYK de tu imprenta (.icc/.icm)", self._color_icc),
                 _btn("Aproximado", "ghost", "", "Fórmula simple, sin perfil", self._color_approx)]
        r.addWidget(need[-2])
        r.addWidget(need[-1])
        VK.needs(self.c_list, *need)
        r.addWidget(self.c_cmyk_src, 1)
        f.addRow("", r)
        self.c_ref_sys = QLineEdit()
        self.c_ref_sys.setPlaceholderText("Pantone, RAL, HKS…")
        self.c_ref_code = QLineEdit()
        self.c_ref_ok = QCheckBox("Verificada")
        for w in (self.c_ref_sys, self.c_ref_code):
            w.textEdited.connect(lambda _t: self._color_ref())
        self.c_ref_ok.toggled.connect(lambda _on: self._color_ref())
        r = QHBoxLayout()
        r.addWidget(self.c_ref_sys)
        r.addWidget(self.c_ref_code)
        r.addWidget(self.c_ref_ok)
        f.addRow("Referencia", r)
        self.c_tints = QLineEdit()
        self.c_tints.setToolTip("Porcentajes del color, separados por comas (80, 60, 40, 20)")
        self.c_tints.editingFinished.connect(self._color_tints)
        f.addRow("Tintes (%)", self.c_tints)
        self.c_tint_strip = QLabel()
        f.addRow("", self.c_tint_strip)
        self.c_uses = QPlainTextEdit()
        self.c_uses.setFixedHeight(50)
        self.c_uses.textChanged.connect(lambda: self._color_set("uses", self.c_uses.toPlainText(), hist="uses"))
        f.addRow("Usos recomendados", self.c_uses)
        self.c_restr = QPlainTextEdit()
        self.c_restr.setFixedHeight(50)
        self.c_restr.textChanged.connect(lambda: self._color_set("restrictions", self.c_restr.toPlainText(),
                                                                 hist="restr"))
        f.addRow("Restricciones", self.c_restr)
        h.addLayout(f, 2)
        v.addLayout(h)
        v.addWidget(_label("PALETAS GUARDADAS (Graphics)", "cardTitle"))
        self.c_pals = _label("", "muted")
        v.addWidget(self.c_pals)
        v.addStretch(1)
        return sc

    def _cur_color(self) -> dict | None:
        it = self.c_list.currentItem()
        if it is None or self.b is None:
            return None
        return BM.color(self.b, it.data(Qt.UserRole))

    def _fill_colors(self, select: str | None = None) -> None:
        cur = select or (self.c_list.currentItem().data(Qt.UserRole) if self.c_list.currentItem() else None)
        self.c_list.blockSignals(True)
        self.c_list.clear()
        for c in self.b["colors"]:
            it = QListWidgetItem(_swatch(c["hex"]), f"{c['name']}\n{BM.COLOR_ROLES[c['role']]} · {c['hex']}")
            it.setData(Qt.UserRole, c["id"])
            self.c_list.addItem(it)
            if c["id"] == cur:
                self.c_list.setCurrentItem(it)
        if self.c_list.currentRow() < 0 and self.c_list.count():
            self.c_list.setCurrentRow(0)
        self.c_list.blockSignals(False)
        pals = self.b.get("palettes") or []
        self.c_pals.setText("  ·  ".join(f"{p['name']} ({len(p['colors'])})" for p in pals) or "—")
        self._load_color()

    def _load_color(self) -> None:
        c = self._cur_color()
        self._loading = True
        for w in (self.c_name, self.c_role, self.c_hex, self.c_ref_sys, self.c_ref_code, self.c_ref_ok,
                  self.c_tints, self.c_uses, self.c_restr, *self.c_cmyk):
            w.setEnabled(c is not None)
        if c:
            self.c_name.setText(c["name"])
            self.c_role.setCurrentIndex(self.c_role.findData(c["role"]))
            self.c_hex.setText(c["hex"])
            d = C.describe(c["hex"])
            self.c_info.setText(f"RGB {d['rgb'][0]}, {d['rgb'][1]}, {d['rgb'][2]}   ·   HSL {d['hsl'][0]:g}°, "
                                f"{coma(d['hsl'][1]):g} %, {coma(d['hsl'][2]):g} %\nContraste con blanco {coma(d['on_white']):g}:1 "
                                f"({C.wcag(d['on_white']) or 'insuficiente para texto'})   ·   con negro "
                                f"{coma(d['on_black']):g}:1 ({C.wcag(d['on_black']) or 'insuficiente para texto'})")
            cm = c.get("cmyk") or {}
            for sp, k in zip(self.c_cmyk, "cmyk"):
                sp.setValue(int(cm.get(k, 0)))
            self.c_cmyk_src.setText(C.cmyk_label(cm) if cm else "Sin CMYK")
            ref = (c.get("refs") or [{}])[0]
            self.c_ref_sys.setText(ref.get("system", ""))
            self.c_ref_code.setText(ref.get("code", ""))
            self.c_ref_ok.setChecked(bool(ref.get("verified")))
            self.c_tints.setText(", ".join(str(t) for t in c["tints"]))
            self.c_tint_strip.setPixmap(_strip([c["hex"]] + [C.tint(c["hex"], t) for t in c["tints"]], 300, 24))
            if self.c_uses.toPlainText() != c["uses"]:
                self.c_uses.setPlainText(c["uses"])
            if self.c_restr.toPlainText() != c["restrictions"]:
                self.c_restr.setPlainText(c["restrictions"])
        else:
            self.c_info.setText("")
            self.c_tint_strip.clear()
        self._loading = False

    def _color_set(self, field: str, value, hist: str = "", refresh: bool = False) -> None:
        c = self._cur_color()
        if c is None or self._loading or c.get(field) == value:
            return
        c[field] = value
        self._changed("Color", key=f"color-{c['id']}-{hist or field}")
        if refresh or field in ("name", "hex", "role"):
            it = self.c_list.currentItem()
            it.setText(f"{c['name']}\n{BM.COLOR_ROLES[c['role']]} · {c['hex']}")
            it.setIcon(_swatch(c["hex"]))

    def suggest_colors(self, show: bool = True):
        if self.b is None:
            return None
        from brand_studio.suggest_ui import SuggestDialog
        self.save_now()

        def take(prop, mode):
            added = SG.accept(self.b, prop, mode)
            if added:
                self._changed("Propuesta de color")
                self._fill_colors()
                self._fill_dash()
            return added
        dlg = SuggestDialog(self.cfg, self.b, take, self)
        if show:
            dlg.exec()
        return dlg

    def add_color(self) -> None:
        if self.b is None:
            return
        q = QColorDialog.getColor(QColor(theme.of("ACCENT", theme.NIGHT)), self, "Color de la marca")      # el de partida, igual de noche y de día: va a la marca
        if not q.isValid():
            return
        c = BM.new_color(q.name().upper(), "", "primary" if not self.b["colors"] else "secondary")
        c["name"] = f"Color {len(self.b['colors']) + 1}"
        self.b["colors"].append(c)
        self._changed("Añadir color")
        self._fill_colors(c["id"])

    def remove_color(self) -> None:
        c = self._cur_color()
        if c:
            self.b["colors"] = [x for x in self.b["colors"] if x["id"] != c["id"]]
            self._changed("Quitar color")
            self._fill_colors()

    def _move_color(self, d: int) -> None:
        c = self._cur_color()
        if not c:
            return
        i = self.b["colors"].index(c)
        j = i + d
        if 0 <= j < len(self.b["colors"]):
            self.b["colors"][i], self.b["colors"][j] = self.b["colors"][j], self.b["colors"][i]
            self._changed("Ordenar colores")
            self._fill_colors(c["id"])

    def _color_hex(self) -> None:
        c = self._cur_color()
        h = C.norm_hex(self.c_hex.text())
        if c is None or self._loading:
            return
        if h is None:
            self.c_hex.setText(c["hex"])
            return
        if h != c["hex"]:
            c["hex"] = h
            if c.get("cmyk") and c["cmyk"].get("source") != "manual":
                c["cmyk"] = None    # el CMYK calculado era de otro color
            self._changed("Color")
            self._fill_colors(c["id"])

    def _color_pick(self) -> None:
        c = self._cur_color()
        if c is None:
            return
        q = QColorDialog.getColor(QColor(c["hex"]), self, "Color de la marca")
        if q.isValid():
            self.c_hex.setText(q.name().upper())
            self._color_hex()

    def _color_cmyk_manual(self) -> None:
        c = self._cur_color()
        if c is None or self._loading:
            return
        c["cmyk"] = {k: sp.value() for k, sp in zip("cmyk", self.c_cmyk)} | {"source": "manual"}
        self.c_cmyk_src.setText(C.cmyk_label(c["cmyk"]))
        self._changed("CMYK", key=f"cmyk-{c['id']}")

    def _color_approx(self) -> None:
        c = self._cur_color()
        if c is not None:
            c["cmyk"] = C.cmyk_approx(c["hex"])
            self._changed("CMYK aproximado")
            self._load_color()

    def _color_icc(self) -> None:
        if self._cur_color() is None:
            return
        p, _ = QFileDialog.getOpenFileName(self, "Perfil ICC CMYK de la imprenta", self.qs.value("brand/icc", ""),
                                           "Perfiles ICC (*.icc *.icm)")
        if not p:
            return
        self.qs.setValue("brand/icc", p)
        all_, ok = QInputDialog.getItem(self, "CMYK con perfil", "¿A qué colores?",
                                        ["Solo a este", "A todos los colores de la marca"], 0, False)
        if not ok:
            return
        targets = self.b["colors"] if all_.startswith("A todos") else [self._cur_color()]
        try:
            for c in targets:
                c["cmyk"] = C.cmyk_icc(c["hex"], p)
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, "BRAND STUDIO", f"No se pudo convertir:\n{claro(e)}")
            return
        self._changed("CMYK con perfil")
        self._load_color()

    def _color_ref(self) -> None:
        c = self._cur_color()
        if c is None or self._loading:
            return
        code = self.c_ref_code.text().strip()
        c["refs"] = ([{"system": self.c_ref_sys.text().strip(), "code": code, "verified": self.c_ref_ok.isChecked()}]
                     if code else [])
        self._changed("Referencia de color", key=f"ref-{c['id']}")

    def _color_tints(self) -> None:
        c = self._cur_color()
        if c is None or self._loading:
            return
        vals = []
        for x in self.c_tints.text().replace(";", ",").split(","):
            try:
                v = int(float(x.strip()))
            except ValueError:
                continue
            if 0 < v < 100:
                vals.append(v)
        c["tints"] = sorted(set(vals), reverse=True)
        self._changed("Tintes")
        self._load_color()

    # ------------------------------------------------------------------ Tipografía
    def _type_page(self) -> QWidget:
        sc, v = _page("Tipografía", "Familias de la marca y su jerarquía. «Título» y «Texto» son las que Graphics y "
                                    "Flow ponen al aplicar la marca. Respeta la licencia de cada fuente.")
        v.addWidget(self._inh_note("typography"))
        h = QHBoxLayout()
        left = QVBoxLayout()
        left.addWidget(_label("FAMILIAS", "cardTitle"))
        self.t_fams = QListWidget()
        self.t_fams.currentRowChanged.connect(lambda _r: self._load_family())
        left.addWidget(self.t_fams, 1)
        r = QHBoxLayout()
        r.addWidget(_btn("Añadir", "ghost", "plus", "", self.add_family))
        b = _btn("Quitar", "ghost", "trash", "", self.remove_family)
        VK.needs(self.t_fams, b)
        r.addWidget(b)
        left.addLayout(r)
        f = QFormLayout()
        self.t_family = QFontComboBox()
        self.t_family.currentFontChanged.connect(lambda q: self._fam_set("family", q.family()))
        f.addRow("Familia", self.t_family)
        self.t_role = QComboBox()
        for k, n in BM.FONT_ROLES.items():
            self.t_role.addItem(n, k)
        self.t_role.activated.connect(lambda _i: self._fam_set("role", self.t_role.currentData()))
        f.addRow("Papel", self.t_role)
        self.t_weights = QLineEdit()
        self.t_weights.setToolTip("Pesos que usa la marca: 300, 400, 700…")
        self.t_weights.editingFinished.connect(self._fam_weights)
        f.addRow("Pesos", self.t_weights)
        self.t_license = QComboBox()
        for k, n in BM.FONT_LICENSES.items():
            self.t_license.addItem(n, k)
        self.t_license.activated.connect(lambda _i: self._fam_set("license", self.t_license.currentData()))
        f.addRow("Licencia", self.t_license)
        left.addLayout(f)
        h.addLayout(left, 1)
        right = QVBoxLayout()
        right.addWidget(_label("JERARQUÍA", "cardTitle"))
        self.t_levels = QListWidget()
        self.t_levels.currentRowChanged.connect(lambda _r: self._load_level())
        right.addWidget(self.t_levels, 1)
        r = QHBoxLayout()
        r.addWidget(_btn("Añadir nivel", "ghost", "plus", "", self.add_level))
        r.addWidget(_btn("Quitar", "ghost", "trash", "Los niveles título, subtítulo, texto y pie no se quitan",
                         self.remove_level))
        right.addLayout(r)
        f = QFormLayout()
        self.h_fam = QComboBox()
        self.h_fam.activated.connect(lambda _i: self._lvl_set("family", self.h_fam.currentData()))
        f.addRow("Familia", self.h_fam)
        self.h_weight = QSpinBox(minimum=100, maximum=1000, singleStep=100)
        self.h_weight.valueChanged.connect(lambda x: self._lvl_set("weight", x))
        f.addRow("Peso", self.h_weight)
        self.h_size = QDoubleSpinBox(decimals=1, minimum=1, maximum=2000, suffix=" pt")
        self.h_size.valueChanged.connect(lambda x: self._lvl_set("size_pt", x))
        f.addRow("Tamaño", self.h_size)
        self.h_lead = QDoubleSpinBox(decimals=2, minimum=0.5, maximum=4, singleStep=0.05)
        self.h_lead.valueChanged.connect(lambda x: self._lvl_set("leading", x))
        f.addRow("Interlineado", self.h_lead)
        self.h_track = QDoubleSpinBox(decimals=0, minimum=-200, maximum=1000, suffix=" ‰")
        self.h_track.valueChanged.connect(lambda x: self._lvl_set("tracking", x))
        f.addRow("Espaciado", self.h_track)
        self.h_uses = QLineEdit()
        self.h_uses.textEdited.connect(lambda t: self._lvl_set("uses", t))
        f.addRow("Usos", self.h_uses)
        right.addLayout(f)
        self.h_preview = QLabel("Aa Bb Cc 123")
        self.h_preview.setMinimumHeight(70)
        self.h_preview.setWordWrap(True)
        right.addWidget(self.h_preview)
        h.addLayout(right, 1)
        v.addLayout(h, 1)
        return sc

    def _cur_family(self) -> dict | None:
        it = self.t_fams.currentItem()
        return BM.family(self.b, it.data(Qt.UserRole)) if it and self.b else None

    def _cur_level(self) -> dict | None:
        it = self.t_levels.currentItem()
        return BM.level(self.b, it.data(Qt.UserRole)) if it and self.b else None

    def _fill_type(self, fam: str | None = None, lvl: str | None = None) -> None:
        t = self.b["typography"]
        cur_f = fam or (self.t_fams.currentItem().data(Qt.UserRole) if self.t_fams.currentItem() else None)
        cur_l = lvl or (self.t_levels.currentItem().data(Qt.UserRole) if self.t_levels.currentItem() else None)
        self.t_fams.blockSignals(True)
        self.t_fams.clear()
        for f in t["families"]:
            it = QListWidgetItem(f"{f['family']}  ·  {BM.FONT_ROLES[f['role']]}")
            it.setFont(QFont(f["family"], 11))
            if f["license"] in ("?", "personal"):
                it.setToolTip("Licencia: " + BM.FONT_LICENSES[f["license"]])
            it.setData(Qt.UserRole, f["id"])
            self.t_fams.addItem(it)
            if f["id"] == cur_f:
                self.t_fams.setCurrentItem(it)
        if self.t_fams.currentRow() < 0 and self.t_fams.count():
            self.t_fams.setCurrentRow(0)
        self.t_fams.blockSignals(False)
        self.t_levels.blockSignals(True)
        self.t_levels.clear()
        for lv in t["hierarchy"]:
            fam_ = BM.family(self.b, lv["family"])
            it = QListWidgetItem(f"{lv['name']}  ·  {fam_['family'] if fam_ else '—'} {lv['weight']}  "
                                 f"{coma(lv['size_pt']):g} pt")
            it.setData(Qt.UserRole, lv["id"])
            self.t_levels.addItem(it)
            if lv["id"] == cur_l:
                self.t_levels.setCurrentItem(it)
        if self.t_levels.currentRow() < 0 and self.t_levels.count():
            self.t_levels.setCurrentRow(0)
        self.t_levels.blockSignals(False)
        self.h_fam.clear()
        self.h_fam.addItem("—", "")
        for f in t["families"]:
            self.h_fam.addItem(f["family"], f["id"])
        self._load_family()
        self._load_level()

    def _load_family(self) -> None:
        f = self._cur_family()
        self._loading = True
        for w in (self.t_family, self.t_role, self.t_weights, self.t_license):
            w.setEnabled(f is not None)
        if f:
            self.t_family.setCurrentFont(QFont(f["family"]))
            self.t_role.setCurrentIndex(self.t_role.findData(f["role"]))
            self.t_weights.setText(", ".join(str(w) for w in f["weights"]))
            self.t_license.setCurrentIndex(self.t_license.findData(f["license"]))
        self._loading = False

    def _load_level(self) -> None:
        lv = self._cur_level()
        self._loading = True
        for w in (self.h_fam, self.h_weight, self.h_size, self.h_lead, self.h_track, self.h_uses):
            w.setEnabled(lv is not None)
        if lv:
            self.h_fam.setCurrentIndex(max(0, self.h_fam.findData(lv["family"])))
            self.h_weight.setValue(lv["weight"])
            self.h_size.setValue(lv["size_pt"])
            self.h_lead.setValue(lv["leading"])
            self.h_track.setValue(lv["tracking"])
            self.h_uses.setText(lv["uses"])
            fam = BM.family(self.b, lv["family"])
            q = QFont(fam["family"] if fam else "Segoe UI")
            q.setWeight(QFont.Weight(min(900, max(100, lv["weight"]))))
            q.setPointSizeF(min(48.0, lv["size_pt"]))
            q.setLetterSpacing(QFont.PercentageSpacing, 100 + lv["tracking"] / 10)
            self.h_preview.setFont(q)
            self.h_preview.setText(self.b["identity"].get("tagline") or self.b["name"] or "Aa Bb Cc 123")
        self._loading = False

    def _fam_set(self, key: str, value) -> None:
        f = self._cur_family()
        if f is None or self._loading or f.get(key) == value:
            return
        f[key] = value
        self._changed("Tipografía", key=f"fam-{f['id']}-{key}")
        self._fill_type(f["id"])

    def _fam_weights(self) -> None:
        f = self._cur_family()
        if f is None or self._loading:
            return
        ws = []
        for x in self.t_weights.text().split(","):
            try:
                ws.append(max(100, min(1000, int(x.strip()))))
            except ValueError:
                pass
        f["weights"] = sorted(set(ws)) or [400]
        self._changed("Pesos")

    def add_family(self) -> None:
        if self.b is None:
            return
        fams = self.b["typography"]["families"]
        f = BM.new_family("Segoe UI", "primary" if not fams else "secondary" if len(fams) == 1 else "support")
        fams.append(f)
        for lv in self.b["typography"]["hierarchy"]:
            if not lv["family"]:
                lv["family"] = f["id"]
        self._changed("Añadir familia")
        self._fill_type(f["id"])

    def remove_family(self) -> None:
        f = self._cur_family()
        if not f:
            return
        t = self.b["typography"]
        t["families"] = [x for x in t["families"] if x["id"] != f["id"]]
        for lv in t["hierarchy"]:
            if lv["family"] == f["id"]:
                lv["family"] = t["families"][0]["id"] if t["families"] else ""
        self._changed("Quitar familia")
        self._fill_type()

    def _lvl_set(self, key: str, value) -> None:
        lv = self._cur_level()
        if lv is None or self._loading or lv.get(key) == value:
            return
        lv[key] = value
        self._changed("Jerarquía", key=f"lvl-{lv['id']}-{key}")
        it = self.t_levels.currentItem()
        fam_ = BM.family(self.b, lv["family"])
        it.setText(f"{lv['name']}  ·  {fam_['family'] if fam_ else '—'} {lv['weight']}  {coma(lv['size_pt']):g} pt")
        self._load_level()

    def add_level(self) -> None:
        if self.b is None:
            return
        name, ok = QInputDialog.getText(self, "Nivel tipográfico", "Nombre (cita, botón, destacado…):")
        if not ok or not name.strip():
            return
        fams = self.b["typography"]["families"]
        lv = {"id": BM.new_id("h"), "name": name.strip()[:60], "family": fams[0]["id"] if fams else "",
              "weight": 400, "size_pt": 12.0, "leading": 1.3, "tracking": 0.0, "uses": ""}
        self.b["typography"]["hierarchy"].append(lv)
        self._changed("Añadir nivel")
        self._fill_type(lvl=lv["id"])

    def remove_level(self) -> None:
        lv = self._cur_level()
        if not lv or lv["id"] in {h[0] for h in BM.DEFAULT_HIERARCHY}:
            return
        self.b["typography"]["hierarchy"] = [x for x in self.b["typography"]["hierarchy"] if x["id"] != lv["id"]]
        self._changed("Quitar nivel")
        self._fill_type()

    # ------------------------------------------------------------------ Recursos
    def _assets_page(self) -> QWidget:
        sc, v = _page("Recursos de la marca", "Fotografías, iconos, patrones, plantillas, documentos… por referencia "
                                             "(no se copian). Cada uno con su estado: borrador, en revisión, "
                                             "aprobado, publicado o archivado.")
        r = QHBoxLayout()
        self.a_cat = QComboBox()
        self.a_cat.addItem("Todas las categorías", "")
        for k, n in BM.ASSET_CATEGORIES.items():
            self.a_cat.addItem(n, k)
        self.a_state = QComboBox()
        self.a_state.addItem("Todos los estados", "")
        for k, n in BM.STATUSES.items():
            self.a_state.addItem(n, k)
        for cb in (self.a_cat, self.a_state):
            cb.activated.connect(lambda _i: self._fill_assets())
            r.addWidget(cb)
        r.addStretch(1)
        r.addWidget(_btn("Añadir archivos…", "ghost", "plus", "", self.add_assets))
        need = [_btn("Abrir", "ghost", "open", "En su entorno", self.open_asset),
                _btn("Quitar de la marca", "ghost", "trash", "El archivo no se borra", self.remove_asset)]
        for b in need:
            r.addWidget(b)
        v.addLayout(r)
        h = QHBoxLayout()
        self.a_list = QListWidget()
        VK.needs(self.a_list, *need)
        self.a_list.setViewMode(QListWidget.IconMode)
        self.a_list.setIconSize(QSize(110, 80))
        self.a_list.setGridSize(QSize(130, 118))
        self.a_list.setResizeMode(QListWidget.Adjust)
        self.a_list.setMovement(QListWidget.Static)
        self.a_list.currentRowChanged.connect(lambda _r: self._load_asset())
        self.a_list.itemDoubleClicked.connect(lambda _it: self.open_asset())
        h.addWidget(self.a_list, 2)
        f = QFormLayout()
        self.a_fields = {}
        for key, lab, opts in (("category", "Categoría", BM.ASSET_CATEGORIES), ("support", "Soporte", BM.SUPPORTS),
                               ("status", "Estado", BM.STATUSES)):
            cb = QComboBox()
            for k, n in opts.items():
                cb.addItem(n, k)
            cb.activated.connect(lambda _i, key=key, cb=cb: self._asset_set(key, cb.currentData()))
            self.a_fields[key] = cb
            f.addRow(lab, cb)
        for key, lab in (("version", "Versión"), ("lang", "Idioma"), ("campaign", "Campaña"), ("license", "Licencia"),
                         ("author", "Autor")):
            le = QLineEdit()
            le.textEdited.connect(lambda t, key=key: self._asset_set(key, t.strip()))
            self.a_fields[key] = le
            f.addRow(lab, le)
        self.a_notes = QPlainTextEdit()
        self.a_notes.setFixedHeight(60)
        self.a_notes.textChanged.connect(lambda: self._asset_set("notes", self.a_notes.toPlainText()))
        f.addRow("Notas", self.a_notes)
        self.a_link = _label("", "warn")
        f.addRow("", self.a_link)
        self.a_find = _btn(FIND, "ghost", "folder", FIND_TIP, lambda: self.find_file(self._cur_asset()))
        f.addRow("", self.a_find)
        h.addLayout(f, 1)
        v.addLayout(h, 1)
        return sc

    def _cur_asset(self) -> dict | None:
        it = self.a_list.currentItem()
        if it is None or self.b is None:
            return None
        return next((r for r in self.b["assets"] if r["id"] == it.data(Qt.UserRole)), None)

    def _fill_assets(self, select: str | None = None) -> None:
        cur = select or (self.a_list.currentItem().data(Qt.UserRole) if self.a_list.currentItem() else None)
        cat, state = self.a_cat.currentData(), self.a_state.currentData()
        self.a_list.blockSignals(True)
        self.a_list.clear()
        for r in self.b["assets"]:
            if (cat and r["category"] != cat) or (state and r["status"] != state):
                continue
            it = QListWidgetItem(self._thumb_icon(r["asset"]),
                                 f"{r['asset'].get('name', '')}\n{BM.STATUSES[r['status']]}")
            it.setData(Qt.UserRole, r["id"])
            self.a_list.addItem(it)
            if r["id"] == cur:
                self.a_list.setCurrentItem(it)
        if self.a_list.currentRow() < 0 and self.a_list.count():
            self.a_list.setCurrentRow(0)
        self.a_list.blockSignals(False)
        self._load_asset()

    def _load_asset(self) -> None:
        r = self._cur_asset()
        self._loading = True
        for w in (*self.a_fields.values(), self.a_notes):
            w.setEnabled(r is not None)
        if r:
            for key, w in self.a_fields.items():
                if isinstance(w, QComboBox):
                    w.setCurrentIndex(max(0, w.findData(r[key])))
                else:
                    w.setText(r[key])
            if self.a_notes.toPlainText() != r["notes"]:
                self.a_notes.setPlainText(r["notes"])
            st = FA.link_status(r["asset"]) if r["asset"].get("path") else "missing"
            self.a_link.setText(LINK_TEXT[st])
            self.a_link.setToolTip(r["asset"].get("path", ""))
        else:
            self.a_link.setText("")
        self.a_find.setVisible(r is not None and st == "missing")
        self._loading = False

    def _asset_set(self, key: str, value) -> None:
        r = self._cur_asset()
        if r is None or self._loading or r.get(key) == value:
            return
        r[key] = value
        self._changed("Recurso", key=f"asset-{r['id']}-{key}")
        if key in ("status", "category"):
            it = self.a_list.currentItem()
            it.setText(f"{r['asset'].get('name', '')}\n{BM.STATUSES[r['status']]}")

    def add_assets(self) -> None:
        if self.b is None:
            return
        paths, _ = QFileDialog.getOpenFileNames(self, "Añadir recursos a la marca", "", "Todos los archivos (*)")
        have = {os.path.normcase(r["asset"].get("path", "")) for r in self.b["assets"]}
        last = None
        for p in paths:
            if os.path.normcase(os.path.abspath(p)) in have:
                continue
            rec = FA.asset_record(p, "file")
            cat = {"photo": "photo", "vector": "illustration", "font": "font", "design": "template"}.get(rec["kind"],
                                                                                                        "other")
            if os.path.splitext(p)[1].lower() in (".pdf", ".docx", ".txt", ".md", ".pfflow"):
                cat = "document"
            last = BM.new_resource(rec, cat)
            self.b["assets"].append(last)
        if last:
            self._changed("Añadir recursos")
            self._fill_assets(last["id"])

    def remove_asset(self) -> None:
        r = self._cur_asset()
        if r:
            self.b["assets"] = [x for x in self.b["assets"] if x["id"] != r["id"]]
            self._changed("Quitar recurso")
            self._fill_assets()

    def open_asset(self) -> None:
        r = self._cur_asset()
        if not r:
            return
        path = r["asset"].get("path", "")
        if not os.path.exists(path):
            QMessageBox.warning(self, "BRAND STUDIO", "No se encuentra el archivo.")
            return
        env = OPEN_ENV.get(r["asset"].get("kind", ""))
        if env and self.open_in is not None:
            self.save_now()
            self.open_in(env, path)
        else:
            sistema.open_path(os.path.dirname(path))

    # ------------------------------------------------------------------ logo: ajustes (al final por claridad)
    def _logo_set(self, field: str, value, hist: str = "") -> None:
        lg = self._cur_logo()
        if lg is None or self._loading or lg.get(field) == value:
            return
        lg[field] = value
        self._changed("Logotipo", key=f"logo-{lg['id']}-{hist or field}")
        if field in ("variant", "background"):
            self.l_list.currentItem().setData(VL.SUB_ROLE, BM.LOGO_VARIANTS[lg["variant"]])
            self.l_list.currentItem().setIcon(self._logo_icon(lg))
            self._show_stage()

    # ------------------------------------------------------------------ Manual de marca
    def _manual_page(self) -> QWidget:
        sc, v = _page("Manual de marca", "El manual se genera como un documento de Flow con los datos de la marca. "
                                        "Edítalo en Flow con libertad: al actualizarlo se conservan los cambios hechos "
                                        "a mano y las páginas añadidas, y antes se guarda una versión. Un manual "
                                        "aprobado nunca se sobrescribe: queda guardado y el nuevo vuelve a borrador.")
        h = QHBoxLayout()
        left = QVBoxLayout()
        left.addWidget(_label("MANUALES DE ESTA MARCA", "cardTitle"))
        self.m_list = QListWidget()
        self.m_list.currentRowChanged.connect(lambda _r: self._load_manual())
        self.m_list.itemDoubleClicked.connect(lambda _it: self.open_manual())
        left.addWidget(self.m_list, 1)
        f = QFormLayout()
        self.m_status = QComboBox()
        for k, n in MANUAL_STATUS.items():
            self.m_status.addItem(n, k)
        self.m_status.activated.connect(lambda _i: self._manual_set_status())
        f.addRow("Estado", self.m_status)
        left.addLayout(f)
        self.m_info = _label("", "muted")
        left.addWidget(self.m_info)
        g = QGridLayout()
        need = []
        for i, (t, icon, tip, fn) in enumerate((
                ("Crear manual", "plus", "Un documento de Flow nuevo con las secciones marcadas", self.create_manual),
                ("¿Qué cambiaría?", "search", "Qué secciones cambiarían al actualizarlo (no toca nada)",
                 self.manual_changes),
                ("Actualizar…", "refresh", "Guarda una versión y lo pone al día con la marca", self.update_manual),
                ("Abrir en Flow", "flow", "Editar, presentar o exportar en Flow", self.open_manual),
                ("Exportar PDF…", "export", "Para pantalla o para imprenta", self.export_manual),
                ("Quitar de la lista", "trash", "El documento no se borra", self.remove_manual))):
            b = _btn(t, "ghost", icon, tip, fn)
            if i:
                need.append(b)
            g.addWidget(b, i // 2, i % 2)
        VK.needs(self.m_list, *need)
        left.addLayout(g)
        h.addLayout(left, 1)
        right = QVBoxLayout()
        right.addWidget(_label("SECCIONES", "cardTitle"))
        self.m_secs = QListWidget()
        for sid, title, _fn in GL.SECTIONS:
            it = QListWidgetItem(title)
            it.setData(Qt.UserRole, sid)
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked)
            self.m_secs.addItem(it)
        right.addWidget(self.m_secs, 1)
        right.addWidget(_label("Las secciones sin datos todavía no generan páginas (se añaden al actualizar cuando "
                               "los tengan).", "muted"))
        h.addLayout(right, 1)
        v.addLayout(h, 1)
        return sc

    def _sections(self) -> list[str]:
        return [self.m_secs.item(i).data(Qt.UserRole) for i in range(self.m_secs.count())
                if self.m_secs.item(i).checkState() == Qt.Checked]

    def _cur_manual(self) -> dict | None:
        it = self.m_list.currentItem()
        return GL.entry(self.b, it.data(Qt.UserRole)) if it and self.b else None

    def _fill_manuals(self, select: str | None = None) -> None:
        cur = select or (self.m_list.currentItem().data(Qt.UserRole) if self.m_list.currentItem() else None)
        self.m_list.blockSignals(True)
        self.m_list.clear()
        for g in GL.entries(self.b):
            st = GL.state(g, self.b)
            it = QListWidgetItem(I.icon("flow", 18), f"{g.get('name', 'Manual')}\n"
                                 f"{MANUAL_STATUS.get(g.get('status'), '')} · {MANUAL_STATE[st]}")
            it.setData(Qt.UserRole, g["id"])
            if st != "current":
                it.setForeground(QColor(theme.WARN))
            self.m_list.addItem(it)
            if g["id"] == cur:
                self.m_list.setCurrentItem(it)
        if self.m_list.currentRow() < 0 and self.m_list.count():
            self.m_list.setCurrentRow(0)
        self.m_list.blockSignals(False)
        self._load_manual()

    def _load_manual(self) -> None:
        g = self._cur_manual()
        self._loading = True
        self.m_status.setEnabled(g is not None)
        if g:
            self.m_status.setCurrentIndex(max(0, self.m_status.findData(g.get("status", "draft"))))
            secs = set(g.get("sections") or GL.DEFAULT_SECTIONS)
            for i in range(self.m_secs.count()):
                it = self.m_secs.item(i)
                it.setCheckState(Qt.Checked if it.data(Qt.UserRole) in secs else Qt.Unchecked)
            import time as _t
            bits = [f"Generado con la revisión {g.get('brand_revision', '?')} de la marca",
                    MANUAL_STATE[GL.state(g, self.b)]]
            if g.get("approved_version"):
                bits.append("versión aprobada guardada en el historial del documento")
            if g.get("updated"):
                bits.append("actualizado el " + _t.strftime("%d/%m/%Y %H:%M", _t.localtime(g["updated"])))
            self.m_info.setText(" · ".join(bits))
            self.m_info.setToolTip(g.get("doc", ""))
        else:
            self.m_info.setText("Aún no hay manual. Marca las secciones y pulsa «Crear manual».")
        self._loading = False

    def _manual_set_status(self) -> None:
        g = self._cur_manual()
        if g is None or self._loading:
            return
        st = self.m_status.currentData()
        if st in ("approved", "published") and GL.state(g, self.b) == "outdated":
            if QMessageBox.question(self, "BRAND STUDIO", "La marca ha cambiado desde que se generó este manual. "
                                    "¿Marcarlo como aprobado igualmente?") != QMessageBox.Yes:
                return self._load_manual()
        g["status"] = st
        self._changed("Estado del manual")
        self._fill_manuals(g["id"])

    def create_manual(self) -> None:
        if self.b is None:
            return
        secs = self._sections()
        if not secs:
            return
        self.save_now()
        try:
            g = GL.create_manual(self.cfg, self.b, secs)
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, "BRAND STUDIO", f"No se pudo crear el manual:\n{claro(e)}")
            return
        self._made()
        self._fill_manuals(g["id"])

    def manual_changes(self) -> None:
        g = self._cur_manual()
        doc = GL.load_manual(g) if g else None
        if doc is None:
            return
        rep = GL.changes(doc, self.b, self._sections())
        QMessageBox.information(self, "Qué cambiaría", GL.changes_text(rep))

    def update_manual(self) -> None:
        g = self._cur_manual()
        if g is None:
            return
        doc = GL.load_manual(g)
        if doc is None:
            QMessageBox.warning(self, "BRAND STUDIO", "No se encuentra el documento del manual.")
            return
        rep = GL.changes(doc, self.b, self._sections())
        extra = ("\n\nEstá aprobado: la versión aprobada queda guardada y el manual vuelve a borrador."
                 if g.get("status") in ("approved", "published") else "")
        if QMessageBox.question(self, "Actualizar el manual", GL.changes_text(rep) + "\n\nAntes se guarda una "
                                "versión del documento tal como está." + extra + "\n\n¿Actualizar?") \
                != QMessageBox.Yes:
            return
        self.save_now()
        secs, g = self._sections(), GL.entry(self.b, g["id"])
        try:
            with self._docs([g["doc"]]):
                GL.update_manual(self.cfg, g, self.b, secs)
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, "BRAND STUDIO", f"No se pudo actualizar:\n{claro(e)}")
            return
        self._made()
        self._fill_manuals(g["id"])

    def open_manual(self) -> None:
        g = self._cur_manual()
        if g is None or not os.path.isfile(g.get("doc", "")):
            return
        self.save_now()
        if self.open_in is not None:
            self.open_in("flow", g["doc"])

    def _ask_target(self) -> str:
        """¿El manual es para leerlo o para imprimirlo? "" = cancelado."""
        box = QMessageBox(QMessageBox.Question, "BRAND STUDIO", "¿Para qué es el PDF?", parent=self)
        box.setInformativeText("Para pantalla: colores de pantalla y sin marcas de corte.\n"
                               "Para imprenta: CMYK, marcas de corte y revisión de imprenta.")
        screen = box.addButton("Para pantalla", QMessageBox.AcceptRole)
        paper = box.addButton("Para imprenta", QMessageBox.AcceptRole)
        box.addButton("Cancelar", QMessageBox.RejectRole)
        box.setDefaultButton(screen)
        box.exec()
        return {screen: "screen", paper: "print"}.get(box.clickedButton(), "")

    def export_manual(self) -> None:
        g = self._cur_manual()
        if g is None:
            return
        target = self._ask_target()
        if not target:
            return
        p, _ = QFileDialog.getSaveFileName(self, "Exportar el manual", g.get("name", "Manual") + ".pdf", "PDF (*.pdf)")
        if not p:
            return
        try:
            r, issues = GL.export_pdf(g, p, target=target)
        except (OSError, ValueError, RuntimeError) as e:
            QMessageBox.warning(self, "BRAND STUDIO", f"No se pudo exportar:\n{claro(e)}")
            return
        errs = [i for i in issues if i["level"] == "error"]
        warns = [i for i in issues if i["level"] == "warning"]
        msg = f"PDF de {r['pages']} páginas · {r['fonts_embedded']} fuentes incrustadas."
        if errs or warns:
            msg += ("\n\nAntes de mandarlo a imprenta, revisa:\n" if target == "print" else "\n\nRevisa:\n") + "\n".join(
                "• " + i["message"] for i in (errs + warns)[:8])
        QMessageBox.information(self, "BRAND STUDIO", msg)

    def remove_manual(self) -> None:
        g = self._cur_manual()
        if g is None:
            return
        if QMessageBox.question(self, "BRAND STUDIO", "¿Quitar este manual de la marca? El documento de Flow no se "
                                "borra.") != QMessageBox.Yes:
            return
        self.b["guidelines"] = [x for x in self.b["guidelines"] if x.get("id") != g["id"]]
        self._changed("Quitar manual")
        self._fill_manuals()

    # ------------------------------------------------------------------ Aplicaciones (fase 3)
    def _mockups_page(self) -> QWidget:
        """Mockups (D-326): la marca sobre cosas de verdad, con RENDER (`brand_studio.mockups_ui`)."""
        from brand_studio import mockups_ui as MKU
        self.mockups = MKU.MockupsSection(self.cfg, self)
        return self.mockups

    def _apps_page(self) -> QWidget:
        sc, v = _page("Aplicaciones de marca", "Papelería, redes e impresión como diseños de Graphics con los colores, "
                                              "las fuentes, el logotipo y los datos de la marca. Se editan en Graphics "
                                              "con libertad. Cuando la marca cambia, avisan; nada se cambia solo: al "
                                              "actualizar se conserva lo cambiado a mano y una aplicación aprobada no "
                                              "se toca (se crea una copia nueva en borrador).")
        h = QHBoxLayout()
        left = QVBoxLayout()
        left.addWidget(_label("CREAR", "cardTitle"))
        self.ap_kind = QComboBox()
        for grp in BA.GROUPS:
            for k, (n, g, _s, _z, _f) in BA.KINDS.items():
                if g == grp:
                    self.ap_kind.addItem(f"{g} · {n}", k)
        left.addWidget(self.ap_kind)
        left.addWidget(_btn("Crear aplicación", "ghost", "plus", "Un diseño de Graphics nuevo con la marca",
                            lambda: self.create_app()))
        self.ap_tpl = QComboBox()
        for grp, n in BA.templates():
            self.ap_tpl.addItem(f"{grp} · {n}", n)
        left.addWidget(self.ap_tpl)
        left.addWidget(_btn("Plantilla de Graphics con la marca", "ghost", "graphics",
                            "La plantilla con las fuentes de la marca y sus colores en lugar de los de la plantilla",
                            lambda: self.create_app(BA.TEMPLATE)))
        left.addWidget(_label("DATOS DE CONTACTO", "cardTitle"))
        f = QFormLayout()
        self.ap_contact = {}
        for k, n in BA.CONTACT.items():
            e = QLineEdit()
            e.editingFinished.connect(lambda k=k, e=e: self._contact_set(k, e.text()))
            self.ap_contact[k] = e
            f.addRow(n, e)
        left.addLayout(f)
        left.addWidget(_label("Los usan la tarjeta, la carta, el sobre, la firma y los carteles. Los que estén vacíos "
                              "no se ponen.", "muted"))
        left.addStretch(1)
        h.addLayout(left, 1)
        right = QVBoxLayout()
        right.addWidget(_label("APLICACIONES DE ESTA MARCA", "cardTitle"))
        self.ap_list = QListWidget()
        self.ap_list.currentRowChanged.connect(lambda _r: self._load_app())
        self.ap_list.itemDoubleClicked.connect(lambda _it: self.open_app())
        right.addWidget(self.ap_list, 1)
        f2 = QFormLayout()
        self.ap_status = QComboBox()
        for k, n in BA.STATUS.items():
            self.ap_status.addItem(n, k)
        self.ap_status.activated.connect(lambda _i: self._app_set_status())
        f2.addRow("Estado", self.ap_status)
        right.addLayout(f2)
        self.ap_info = _label("", "muted")
        right.addWidget(self.ap_info)
        g = QGridLayout()
        need = []
        for i, (t, icon, tip, fn) in enumerate((
                ("Abrir en Graphics", "graphics", "Editar y exportar en Graphics", self.open_app),
                ("¿Qué cambiaría?", "search", "Qué se cambiaría al actualizarla (no toca nada)", self.app_changes),
                ("Actualizar…", "refresh", "La pone al día con la marca sin tocar lo cambiado a mano",
                 self.update_app),
                ("Actualizar todas…", "refresh", "Todas las que se han quedado atrás, de una vez", self.update_all_apps),
                ("Quitar de la lista", "trash", "El diseño no se borra", self.remove_app))):
            b = _btn(t, "ghost", icon, tip, fn)
            if True:
                need.append(b)
            g.addWidget(b, i // 2, i % 2)
        VK.needs(self.ap_list, *need)
        right.addLayout(g)
        h.addLayout(right, 1)
        v.addLayout(h, 1)
        return sc

    def _contact_set(self, key: str, text: str) -> None:
        if self.b is not None and not self._loading and BA.set_contact(self.b, key, text):
            self._changed("Datos de contacto")

    def _cur_app(self) -> dict | None:
        it = self.ap_list.currentItem()
        return BA.entry(self.b, it.data(Qt.UserRole)) if it and self.b else None

    def _fill_apps(self, select: str | None = None) -> None:
        if self.b is None or not hasattr(self, "ap_list"):
            return
        self._loading = True
        c = BA.contact(self.b)
        for k, e in self.ap_contact.items():
            if e.text() != c[k]:
                e.setText(c[k])
        self._loading = False
        cur = select or (self.ap_list.currentItem().data(Qt.UserRole) if self.ap_list.currentItem() else None)
        self.ap_list.blockSignals(True)
        self.ap_list.clear()
        done = BA.superseded(self.b)
        for g in BA.entries(self.b):
            st, _areas = BA.state(g, self.b)
            old = g["id"] in done and st != "missing"
            it = QListWidgetItem(I.icon("graphics", 18), f"{g.get('name', 'Aplicación')}\n"
                                 f"{BA.STATUS.get(g.get('status'), '')} · "
                                 f"{'hay una copia más nueva' if old else BA.STATE[st]}")
            it.setData(Qt.UserRole, g["id"])
            if st != "current" and not old:
                it.setForeground(QColor(theme.WARN))
            self.ap_list.addItem(it)
            if g["id"] == cur:
                self.ap_list.setCurrentItem(it)
        if self.ap_list.currentRow() < 0 and self.ap_list.count():
            self.ap_list.setCurrentRow(0)
        self.ap_list.blockSignals(False)
        self._load_app()

    def _load_app(self) -> None:
        g = self._cur_app()
        self.ap_status.setEnabled(g is not None)
        if g is None:
            self.ap_info.setText("Todavía no hay aplicaciones: crea la primera a la izquierda.")
            return
        self.ap_status.setCurrentIndex(max(0, self.ap_status.findData(g.get("status", "draft"))))
        st, areas = BA.state(g, self.b)
        bits = [BA.kind_name(g.get("kind", ""), g.get("template", "")),
                f"tomó la revisión {g.get('brand_revision', '?')} de la marca"]
        if areas:
            bits.append("ha cambiado: " + ", ".join(BA.AREAS.get(a, a) for a in areas))
        if st == "missing":
            bits.append("no se encuentra el diseño")
        text = "  ·  ".join(bits)
        if g.get("notes"):
            text += "\n" + "\n".join(g["notes"])
        self.ap_info.setText(text)

    def create_app(self, kind: str | None = None) -> dict | None:
        if self.b is None:
            return None
        kind = kind or self.ap_kind.currentData()
        tpl = self.ap_tpl.currentData() if kind == BA.TEMPLATE else ""
        self.save_now()
        try:
            g = BA.create(self.cfg, self.b, kind, template=tpl)
        except (OSError, ValueError, KeyError) as e:
            QMessageBox.warning(self, "BRAND STUDIO", f"No se pudo crear la aplicación:\n{claro(e)}")
            return None
        self._made()
        self._fill_apps(g["id"])
        return g

    def _app_set_status(self) -> None:
        g = self._cur_app()
        st = self.ap_status.currentData()
        if g is None or g.get("status") == st:
            return
        if st in BA.LOCKED and BA.state(g, self.b)[0] == "outdated" and QMessageBox.question(
                self, "Aprobar", "La marca ha cambiado desde que se creó esta aplicación. ¿Aprobarla así?") \
                != QMessageBox.Yes:
            self.ap_status.setCurrentIndex(max(0, self.ap_status.findData(g.get("status", "draft"))))
            return
        g["status"] = st
        self._changed("Estado de la aplicación")
        self.save_now()
        self._fill_apps(g["id"])

    def open_app(self) -> None:
        g = self._cur_app()
        path = (g or {}).get("target", {}).get("path", "")
        if not path or not os.path.isfile(path):
            return
        self.save_now()
        if self.open_in is not None:
            self.open_in("graphics", path)
        else:
            QMessageBox.information(self, "BRAND STUDIO", path)

    def app_changes(self) -> None:
        g = self._cur_app()
        if g is None:
            return
        QMessageBox.information(self, "Qué cambiaría", "\n".join(BA.changes(self.cfg, g, self.b))
                                or "Está al día con la marca.")

    def update_app(self) -> None:
        g = self._cur_app()
        if g is None:
            return
        ch = BA.changes(self.cfg, g, self.b)
        if not ch:
            QMessageBox.information(self, "Actualizar", "Está al día con la marca.")
            return
        extra = "" if g.get("status") in BA.LOCKED else "\n\nAntes se guarda una copia del diseño tal como está."
        if QMessageBox.question(self, "Actualizar la aplicación", "\n".join(ch) + extra + "\n\n¿Actualizar?") \
                != QMessageBox.Yes:
            return
        self._update_apps([g["id"]])

    def _old_apps(self) -> list[dict]:
        """Las que se han quedado atrás (sin las aprobadas que ya tienen su copia al día)."""
        done = BA.superseded(self.b)
        return [g for g in BA.entries(self.b) if g["id"] not in done and BA.state(g, self.b)[0] == "outdated"]

    def update_all_apps(self) -> int:
        """«Actualizar todas…»: las que se han quedado atrás, de una vez."""
        old = self._old_apps() if self.b else []
        if not old:
            QMessageBox.information(self, "Actualizar", "Todas están al día con la marca.")
            return 0
        locked = sum(g.get("status") in BA.LOCKED for g in old)
        extra = ("\n\nDe las aprobadas se hace una copia nueva en borrador; la aprobada no se toca." if locked else "")
        if QMessageBox.question(self, "Actualizar las aplicaciones", "Se pondrán al día con la marca:\n"
                                + "\n".join("• " + g.get("name", "") for g in old[:15])
                                + (f"\n… y {len(old) - 15} más" if len(old) > 15 else "")
                                + "\n\nLo cambiado a mano se conserva, y antes se guarda una copia de cada diseño." + extra
                                + "\n\n¿Actualizar?") != QMessageBox.Yes:
            return 0
        return self._update_apps([g["id"] for g in old])

    def _update_apps(self, ids: list[str]) -> int:
        self.save_now()
        last, bad = "", []
        rows = [BA.entry(self.b, i) for i in ids]
        with self._docs([g["target"]["path"] for g in rows]):
            for g in rows:
                try:
                    last = BA.update_application(self.cfg, g, self.b)[0]["id"]
                except (OSError, ValueError) as e:
                    bad.append(f"{g.get('name', '')}: {claro(e)}")
        self._made()
        self._fill_apps(last or None)
        if bad:
            QMessageBox.warning(self, "BRAND STUDIO", "No se pudo actualizar:\n" + "\n".join(bad[:8]))
        return len(rows) - len(bad)

    def remove_app(self) -> None:
        g = self._cur_app()
        if g is None:
            return
        if QMessageBox.question(self, "Quitar de la lista", f"¿Quitar «{g.get('name')}» de las aplicaciones de la "
                                "marca? El diseño sigue en Graphics.") != QMessageBox.Yes:
            return
        BA.remove(self.b, g["id"])
        self._changed("Quitar aplicación")
        self.save_now()
        self._fill_apps()

    # ------------------------------------------------------------------ Coherencia (fase 5)
    def _check_page(self) -> QWidget:
        sc, v = _page("Coherencia de marca", "Revisa los diseños de Graphics y los documentos de Flow que usan la "
                                            "marca con las reglas de abajo. Solo avisa: nada se corrige solo. "
                                            "Colores y fuentes se pueden corregir uno a uno; antes se guarda "
                                            "una copia del documento.")
        h = QHBoxLayout()
        left = QVBoxLayout()
        left.addWidget(_label("REGLAS", "cardTitle"))
        self.ck_rules = QListWidget()
        self.ck_rules.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.ck_rules.setTextElideMode(Qt.ElideRight)
        self.ck_rules.itemChanged.connect(self._rule_toggled)
        self.ck_rules.currentRowChanged.connect(lambda _r: self._load_rule())
        left.addWidget(self.ck_rules, 1)
        f = QFormLayout()
        self.ck_sev = QComboBox()
        for k, n in CK.LEVELS.items():
            self.ck_sev.addItem(n, k)
        self.ck_sev.activated.connect(lambda _i: self._rule_set(severity=self.ck_sev.currentData()))
        f.addRow("Gravedad", self.ck_sev)
        self.ck_param = QDoubleSpinBox()
        self.ck_param.setRange(0, 100)
        self.ck_param.setDecimals(1)
        self.ck_param.editingFinished.connect(self._param_set)
        self.ck_param_lbl = QLabel("")
        f.addRow(self.ck_param_lbl, self.ck_param)
        left.addLayout(f)
        self.ck_desc = _label("", "muted")
        left.addWidget(self.ck_desc)
        h.addLayout(left, 1)
        right = QVBoxLayout()
        right.addWidget(_label("RESULTADO", "cardTitle"))
        g = QGridLayout()
        need = []
        for i, (t, icon, tip, fn) in enumerate((
                ("Comprobar documentos", "check", "Todos los que usan esta marca", lambda: self.run_check()),
                ("Comprobar un archivo…", "folder", "Un diseño de Graphics (.json) o un documento de Flow (.pfflow)",
                 self.check_file),
                ("Corregir…", "wand", "Solo la incidencia elegida (colores y fuentes)", self.fix_issue),
                ("Abrir el documento", "open", "En Graphics o en Flow", self.open_issue))):
            b = _btn(t, "ghost", icon, tip, fn)
            if i > 1:
                need.append(b)
            g.addWidget(b, i // 2, i % 2)
        right.addLayout(g)
        self.ck_list = QListWidget()
        VK.needs(self.ck_list, *need)
        self.ck_list.itemDoubleClicked.connect(lambda _it: self.open_issue())
        right.addWidget(self.ck_list, 1)
        self.ck_info = _label("Todavía no se ha comprobado nada.", "muted")
        right.addWidget(self.ck_info)
        h.addLayout(right, 2)
        v.addLayout(h, 1)
        self._ck_results: list[tuple[str, dict]] = []
        self._ck_brand = ""                            # de qué marca es lo comprobado
        return sc

    def _fill_rules(self) -> None:
        if self.b is None or not hasattr(self, "ck_rules"):
            return
        row = max(0, self.ck_rules.currentRow())
        self.ck_rules.blockSignals(True)
        self.ck_rules.clear()
        for r in CK.rules(self.b):
            it = QListWidgetItem(f"{r['name']}  ·  {CK.LEVELS[r['severity']].lower()}")
            it.setData(Qt.UserRole, r["kind"])
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked if r["enabled"] else Qt.Unchecked)
            self.ck_rules.addItem(it)
        self.ck_rules.setCurrentRow(min(row, self.ck_rules.count() - 1))
        self.ck_rules.blockSignals(False)
        self._load_rule()

    def _cur_rule(self) -> dict | None:
        it = self.ck_rules.currentItem()
        if it is None or self.b is None:
            return None
        return next((r for r in CK.rules(self.b) if r["kind"] == it.data(Qt.UserRole)), None)

    def _load_rule(self) -> None:
        r = self._cur_rule()
        if r is None:
            return
        self._loading = True
        self.ck_sev.setCurrentIndex(max(0, self.ck_sev.findData(r["severity"])))
        nums = [(k, v) for k, v in r["params"].items() if isinstance(v, float)]
        self.ck_param.setVisible(bool(nums))
        self.ck_param_lbl.setVisible(bool(nums))
        if nums:
            k, val = nums[0]
            self.ck_param_lbl.setText({"tolerance_de": "Tolerancia (ΔE)", "min": "Contraste mínimo",
                                       "mm": "Margen (mm)"}.get(k, k))
            self.ck_param.setValue(val)
        self.ck_desc.setText(CK.RULES[r["kind"]][3])
        self._loading = False

    def _rule_toggled(self, it: QListWidgetItem) -> None:
        self.ck_rules.setCurrentItem(it)
        self._rule_set(enabled=it.checkState() == Qt.Checked)

    def _rule_set(self, **kw) -> None:
        r = self._cur_rule()
        if r is None or self._loading:
            return
        if CK.set_rule(self.b, r["kind"], **kw):
            self._changed("Regla de coherencia")
            self._fill_rules()

    def _param_set(self) -> None:
        r = self._cur_rule()
        if r is None:
            return
        k = next((k for k, v in r["params"].items() if isinstance(v, float)), None)
        if k:
            self._rule_set(**{k: self.ck_param.value()})

    def _show_results(self) -> None:
        self.ck_list.clear()
        total = {k: 0 for k in CK.LEVELS}
        names = {p: _doc_name(p) for p in {p for p, _i in self._ck_results}}
        docs = len(names)
        for path, i in self._ck_results:
            total[i["level"]] += 1
            where = names[path] + (f" · pág. {i['page'] + 1}" if i["page"] >= 0 else "")
            it = QListWidgetItem(f"{CK.LEVELS[i['level']]} · {i['rule']}\n{where} · {i['message']}"
                                 + ("  (se puede corregir)" if i["fix"] else ""))
            if i["level"] != "info":
                it.setForeground(QColor(theme.DANGER if i["level"] == "error" else theme.WARN))
            self.ck_list.addItem(it)
        self.ck_info.setText("Sin incidencias." if not self._ck_results else
                             ", ".join(GL.n_of(total[k], one, many) for k, one, many in
                                       (("error", "error", "errores"), ("warning", "aviso", ""), ("info", "nota", ""))
                                       if total[k]) + f" en {GL.n_of(docs, 'documento')}.")

    def run_check(self, paths: list[str] | None = None) -> list[tuple[str, dict]]:
        if self.b is None:
            return []
        self.save_now()
        if paths is None:
            paths = [u["path"] for u in RF.uses(self.cfg, self.b)]
        self._ck_results = []
        self._ck_brand = self.b["id"]
        self.side_timer.start()
        for p in paths:
            try:
                doc = CK.load(p)
            except (OSError, ValueError) as e:
                self._ck_results.append((p, {"level": "error", "code": "", "rule": "Abrir", "page": -1,
                                             "message": f"No se pudo leer: {claro(e)}", "fix": False, "element": "",
                                             "data": {}}))
                continue
            self._ck_results += [(p, i) for i in CK.check(doc, self.b)]
        if not paths:
            self.ck_info.setText("Ningún documento usa esta marca todavía.")
            self.ck_list.clear()
            return []
        self._show_results()
        return self._ck_results

    def check_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Comprobar un archivo", "",
                                              "Diseños de PhootFlow (*.json *.pfflow)")
        if path:
            self.run_check([path])

    def _cur_issue(self) -> tuple[str, dict] | None:
        r = self.ck_list.currentRow()
        return self._ck_results[r] if 0 <= r < len(self._ck_results) else None

    def fix_issue(self) -> bool:
        cur = self._cur_issue()
        if cur is None or not cur[1]["fix"]:
            return False
        path, issue = cur
        if QMessageBox.question(self, "Corregir", f"{issue['message']}\n\nSe cambiará solo esto, con el color o la "
                                "fuente más parecidos de la marca. Antes se guarda una copia del documento. "
                                "¿Corregir?") != QMessageBox.Yes:
            return False
        try:
            with self._docs([path], "Marca corregida"):
                doc = CK.load(path)
                if not CK.fix(doc, issue, self.b):
                    QMessageBox.information(self, "Corregir", "No había nada que cambiar (¿ya se corrigió?).")
                    return False
                CK.save(self.cfg, doc, path, self.b)
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, "BRAND STUDIO", f"No se pudo corregir:\n{claro(e)}")
            return False
        self.run_check(sorted({p for p, _i in self._ck_results}))
        return True

    def open_issue(self) -> None:
        cur = self._cur_issue()
        if cur is None or not os.path.isfile(cur[0]):
            return
        env = "flow" if cur[0].lower().endswith(".pfflow") else "graphics"
        if self.open_in is not None:
            self.save_now()
            self.open_in(env, cur[0])

    # ------------------------------------------------------------------ familias (fase 6)
    def _inh_note(self, area: str):
        if not hasattr(self, "inh_notes"):
            self.inh_notes = {}
        lab = VK.note("", "muted")
        lab.setVisible(False)
        self.inh_notes[area] = lab
        return lab

    def _fill_inherit_notes(self) -> None:
        src = BF.source(self.b) if self.b else {}
        for area, lab in getattr(self, "inh_notes", {}).items():
            on = bool(src) and area in BF.inherited(self.b)
            lab.setVisible(on)
            if on:
                lab.setText(f"{BM.INHERIT[area]}: heredado de «{src['name']}». Si lo cambias aquí, pasa a ser de "
                            "esta marca y deja de seguir a la madre.")

    def _reload(self) -> None:
        """Vuelve a leer la marca (efectiva) tras cambiar la herencia o la madre."""
        if self.b is None:
            return
        b = BS.load(self.cfg, self.b["id"])
        if b is not None:
            self.b = b
            self.hist = FH.History(b)
            self._rev = b["revision"]
            self._show_all()

    def _set_inherit(self, area: str, on: bool) -> None:
        if self.b is None or self._loading:
            return
        if BF.set_inherit(self.b, area, on):
            self._changed("Herencia")
            self.save_now()
            self._reload()

    # ------------------------------------------------------------------ Portal (fase 6)
    def _portal_page(self) -> QWidget:
        sc, v = _page("Portal de marca", "Un paquete con lo que otros necesitan para usar la marca sin PhootFlow "
                                         "(logotipos, paleta, tipografía, manual en PDF, plantillas y recursos "
                                         "aprobados) y un enlace de Google Drive de solo lectura para compartirlo. "
                                         "Las fuentes nunca se copian. La caducidad es un recordatorio: el enlace "
                                         "solo se cierra al pulsar «Dejar de compartir».")
        h = QHBoxLayout()
        left = QVBoxLayout()
        left.addWidget(_label("PAQUETE", "cardTitle"))
        g = QGridLayout()
        self.pt_contents: dict[str, QCheckBox] = {}
        for n, (k, text) in enumerate(PK.CONTENTS.items()):
            cb = QCheckBox(text)
            cb.setChecked(True)
            g.addWidget(cb, n // 2, n % 2)
            self.pt_contents[k] = cb
        left.addLayout(g)
        r = UI.FlowLayout(spacing=8)
        r.addWidget(_btn("Preparar paquete", "primary", "export", "Carpeta y ZIP en tu equipo", self.build_package))
        need = [_btn("Abrir la carpeta", "ghost", "folder", "", self.open_package)]
        r.addWidget(need[0])
        need.append(_btn("Quitar de la lista", "ghost", None, "La carpeta y el ZIP se quedan en el disco",
                         self.forget_package))
        left.addLayout(r)
        r.addWidget(need[1])
        self.pt_pkgs = QListWidget()
        VK.needs(self.pt_pkgs, *need)
        self.pt_pkgs.currentRowChanged.connect(lambda _r: self._pkg_info())
        left.addWidget(self.pt_pkgs, 1)
        self.pt_pkg_info = _label("", "muted")
        left.addWidget(self.pt_pkg_info)
        h.addLayout(left, 1)
        right = QVBoxLayout()
        right.addWidget(_label("ENLACES DE DRIVE", "cardTitle"))
        self.pt_drive = _label("", "muted")
        right.addWidget(self.pt_drive)
        f = QFormLayout()
        self.pt_expires = QLineEdit()
        self.pt_expires.setPlaceholderText("AAAA-MM-DD (vacío = sin fecha)")
        f.addRow("Caduca el", self.pt_expires)
        right.addLayout(f)
        g2 = QGridLayout()
        need = []
        for i, (t, icon, tip, fn) in enumerate((
                ("Compartir el paquete…", "cloud", "Carpeta nueva en Drive, enlace de solo lectura", self.share_pkg),
                ("Poner al día", "export", "El paquete elegido en el mismo enlace", self.update_share),
                ("Copiar enlace", None, "", self.copy_link),
                ("Cambiar caducidad", None, "La fecha escrita arriba", self.set_expiry),
                ("Dejar de compartir…", "stop", "Quita el acceso con el enlace", self.stop_share),
                ("Quitar de la lista", None, "Solo los detenidos", self.forget_share))):
            b = _btn(t, "ghost", icon, tip, fn)
            if i:
                need.append(b)
            g2.addWidget(b, i // 2, i % 2)
        right.addLayout(g2)
        self.pt_shares = QListWidget()
        VK.needs(self.pt_shares, *need)
        self.pt_shares.currentRowChanged.connect(lambda _r: self._share_sel())
        right.addWidget(self.pt_shares, 1)
        self.pt_busy = _label("", "muted")
        right.addWidget(self.pt_busy)
        h.addLayout(right, 1)
        v.addLayout(h, 1)
        self._bg = Background(self)
        self._bg.done.connect(self._drive_done)
        return sc

    def _gdrive(self):
        if not hasattr(self, "_drive_obj"):
            import drive as gdrive
            self._drive_obj = gdrive.Drive(self.cfg)
        return self._drive_obj

    def _fill_portal(self, pkg: str = "", sid: str = "") -> None:
        if self.b is None or not hasattr(self, "pt_pkgs"):
            return
        cur = pkg or (self.pt_pkgs.currentItem().data(Qt.UserRole) if self.pt_pkgs.currentItem() else "")
        self.pt_pkgs.clear()
        for p in PK.packages(self.b):
            when = time.strftime("%d/%m/%Y %H:%M", time.localtime(p.get("created", 0)))
            it = QListWidgetItem(f"{p['name']} · revisión {p.get('revision', 1)} · {when}"
                                 + ("  ·  la marca ha cambiado" if PK.outdated(self.b, p) else ""))
            it.setData(Qt.UserRole, p["id"])
            self.pt_pkgs.addItem(it)
            if p["id"] == cur:
                self.pt_pkgs.setCurrentItem(it)
        if self.pt_pkgs.currentRow() < 0 and self.pt_pkgs.count():
            self.pt_pkgs.setCurrentRow(0)
        cur = sid or (self.pt_shares.currentItem().data(Qt.UserRole) if self.pt_shares.currentItem() else "")
        self.pt_shares.clear()
        for s in PK.shares(self.b):
            st = PK.status(s)
            it = QListWidgetItem(f"{PK.SHARE_STATUS[st]} · {s['name']}\n"
                                 + (f"caduca el {s['expires']}" if s.get("expires") else "sin fecha de caducidad")
                                 + f" · revisión {s.get('revision', 1)}")
            if st == "expired":
                it.setForeground(QColor(theme.WARN))
            it.setData(Qt.UserRole, s["id"])
            self.pt_shares.addItem(it)
            if s["id"] == cur:
                self.pt_shares.setCurrentItem(it)
        try:
            ok = self._gdrive().connected()
        except Exception:  # noqa: BLE001
            ok = False
        self.pt_drive.setText("Google Drive conectado ✓" if ok else
                              "Google Drive sin conectar: se conecta en Ajustes › Almacenamiento y nube.")
        self._pkg_info()

    def _cur_pkg(self) -> dict | None:
        it = self.pt_pkgs.currentItem()
        return PK.package(self.b, it.data(Qt.UserRole)) if it is not None and self.b else None

    def _cur_share(self) -> dict | None:
        it = self.pt_shares.currentItem()
        return PK.share(self.b, it.data(Qt.UserRole)) if it is not None and self.b else None

    def _pkg_info(self) -> None:
        p = self._cur_pkg()
        if p is None:
            self.pt_pkg_info.setText("Todavía no hay paquetes.")
            return
        txt = f"{len(p.get('files', []))} archivos: " + ", ".join(PK.CONTENTS[k].lower() for k in p["contents"])
        if p.get("notes"):
            txt += "\n" + "\n".join("· " + n for n in p["notes"])
        if p.get("withheld"):                    # lo que no entró por privacidad: solo aquí, nunca en el ZIP
            txt += "\n\nNo van en el paquete (LIBRARY no deja publicarlos):\n" + "\n".join(
                f"· {w['name']}: {w['why']}" for w in p["withheld"])
        self.pt_pkg_info.setText(txt)

    def _share_sel(self) -> None:
        s = self._cur_share()
        if s is not None:
            self.pt_expires.setText(s.get("expires", ""))

    def build_package(self) -> dict | None:
        if self.b is None:
            return None
        self.save_now()
        contents = [k for k, cb in self.pt_contents.items() if cb.isChecked()]
        from PySide6.QtWidgets import QApplication
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            pkg = PK.build(self.cfg, self.b, contents)
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, "BRAND STUDIO", f"No se pudo preparar el paquete:\n{claro(e)}")
            return None
        finally:
            QApplication.restoreOverrideCursor()
        self._made()
        self._fill_portal(pkg=pkg["id"])
        return pkg

    def open_package(self) -> None:
        p = self._cur_pkg()
        if p and os.path.isdir(p["folder"]):
            from PySide6.QtCore import QUrl
            from PySide6.QtGui import QDesktopServices
            QDesktopServices.openUrl(QUrl.fromLocalFile(p["folder"]))

    def forget_package(self) -> None:
        p = self._cur_pkg()
        if p and PK.forget_package(self.b, p["id"]):
            self._made()
            self._fill_portal()

    def _drive_ready(self) -> bool:
        d = self._gdrive()
        if not d.connected():
            QMessageBox.information(self, "BRAND STUDIO", "Conecta Google Drive primero, en Ajustes › Almacenamiento y nube.")
            return False
        if self._drive_job is not None:
            QMessageBox.information(self, "BRAND STUDIO", "Todavía está con lo anterior en Google Drive. Espera a que acabe.")
            return False
        return True

    def _run_drive(self, tag: str, fn, sid: str = "") -> None:
        """`fn(marca)` en otro hilo, sobre una copia: mientras sube puedes seguir cambiando la marca, o abrir otra. Al acabar,
        el enlace se apunta en la suya."""
        b = copy.deepcopy(self.b)
        job = {"bid": b["id"], "over": threading.Event(), "share": None, "error": ""}

        def run():
            try:
                res = fn(b)
                job["share"] = res if isinstance(res, dict) else PK.share(b, sid)
            except Exception as e:  # noqa: BLE001 - se dice al acabar
                job["error"], job["share"] = claro(e), PK.share(b, sid) if sid else None
            job["over"].set()
            return job
        self._drive_job = job
        self.pt_busy.setText("Subiendo a Google Drive…" if tag != "stop" else "Hablando con Google Drive…")
        self._bg.run(tag, run)

    def _drive_done(self, _tag, job) -> None:
        if self._drive_job is not job:
            return                                       # ya se apuntó al cerrar
        self._drive_job = None
        self.pt_busy.setText("")
        s = job["share"]
        if s is not None and self.b is not None and self.b["id"] == job["bid"]:
            PK.put_share(self.b, s)
            self._made()
            self._fill_portal(sid=s["id"])
        elif s is not None:
            b = BS.load(self.cfg, job["bid"])
            if b is not None:
                PK.put_share(b, s)
                BS.save(self.cfg, b)
        if job["error"]:
            QMessageBox.warning(self, "BRAND STUDIO", f"No se ha podido hacer en Google Drive:\n{job['error']}")

    def _expiry(self) -> str | None:
        """La fecha escrita, o None si no vale (ya se ha dicho)."""
        try:
            exp = PK.valid_date(self.pt_expires.text())
        except ValueError:
            QMessageBox.warning(self, "BRAND STUDIO", "La fecha va como AAAA-MM-DD (por ejemplo 2027-01-31).")
            return None
        if exp and exp < time.strftime("%Y-%m-%d"):
            QMessageBox.warning(self, "BRAND STUDIO", "Esa fecha ya ha pasado.")
            return None
        return exp

    def share_pkg(self) -> None:
        p = self._cur_pkg()
        if self.b is None or p is None:
            QMessageBox.information(self, "BRAND STUDIO", "Prepara (o elige) un paquete primero.")
            return
        exp = self._expiry()
        if exp is None or not self._drive_ready():
            return
        if PK.outdated(self.b, p) and QMessageBox.question(
                self, "BRAND STUDIO", "La marca ha cambiado desde que se preparó este paquete. ¿Compartirlo igual?"
        ) != QMessageBox.Yes:
            return
        if QMessageBox.question(self, "BRAND STUDIO", "Se subirá el paquete a una carpeta nueva de tu Google Drive y "
                                "cualquiera con el enlace podrá verla y descargarla (no cambiarla). ¿Compartir?"
                                ) != QMessageBox.Yes:
            return
        d = self._gdrive()
        self._run_drive("share", lambda b: PK.share_package(d, b, p, exp))

    def update_share(self) -> None:
        s, p = self._cur_share(), self._cur_pkg()
        if s is None or p is None or not self._drive_ready():
            return
        if QMessageBox.question(self, "BRAND STUDIO", f"¿Poner «{p['name']}» (revisión {p.get('revision', 1)}) en "
                                "este enlace? Quien lo tenga verá el paquete nuevo; lo que ya no va pasa a la "
                                "papelera de Drive.") != QMessageBox.Yes:
            return
        d = self._gdrive()
        self._run_drive("update", lambda b: PK.update_share(d, b, s["id"], p), s["id"])

    def stop_share(self) -> None:
        s = self._cur_share()
        if s is None or s.get("status") == "stopped" or not self._drive_ready():
            return
        box = QMessageBox(QMessageBox.Question, "Dejar de compartir",
                          "Quien tenga el enlace dejará de ver el paquete. ¿Qué hago con la carpeta de Drive?",
                          parent=self)
        keep = box.addButton("Dejarla en mi Drive", QMessageBox.AcceptRole)
        trash = box.addButton("Mandarla a la papelera de Drive", QMessageBox.DestructiveRole)
        box.addButton(QMessageBox.Cancel)
        box.exec()
        if box.clickedButton() not in (keep, trash):
            return
        d, t = self._gdrive(), box.clickedButton() is trash
        self._run_drive("stop", lambda b: PK.stop_share(d, b, s["id"], trash=t), s["id"])

    def copy_link(self) -> None:
        s = self._cur_share()
        if s and s.get("link") and s.get("status") != "stopped":
            from PySide6.QtWidgets import QApplication
            QApplication.clipboard().setText(s["link"])
            self.pt_busy.setText("Enlace copiado.")

    def set_expiry(self) -> None:
        s = self._cur_share()
        if s is None:
            return
        if self._drive_job is not None:                 # al acabar se apunta el enlace entero, con su fecha de antes
            self._drive_ready()
            return
        exp = self._expiry()
        if exp is not None and PK.set_expiry(self.b, s["id"], exp):
            self._made()
            self._fill_portal()

    def forget_share(self) -> None:
        s = self._cur_share()
        if s and PK.forget_share(self.b, s["id"]):
            self._made()
            self._fill_portal()
