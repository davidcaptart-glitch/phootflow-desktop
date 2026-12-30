"""VECTOR: enganches de la ventana — menú Objeto, extras de Archivo, paneles nuevos y la instalación del registro.

`VectorView` solo llama a:

- `install(view)` al final de `__init__`: símbolos al día en cada paso (`vector_symbols.install`) y las acciones del
  registro común enlazadas (`vector_actions.attach`: Ctrl+K, recetas de Academy).
- `fill_object_menu(view, menu)`: el menú Objeto (trazo, ancho, texto en trazado, símbolos, efectos, Buscatrazos y
  capa: fusión, recorte, transparencia y máscaras). Cada entrada sale del registro (`entry`): nombre, teclas y la
  función enlazada; no hay listas aparte.
- `fill_file_extras(view, menu)`: Exportar PDF… y Exportar EPS / PS / DXF….
- `add_panels(view, host)`: Símbolos, Efectos, Pinceles de pintura (biblioteca de `draw.library`) y el editor del
  perfil de anchura dentro del panel Trazo.

Sin QSS ni colores propios (los de `vector_studio`/`theme`). Los diálogos de archivo y avisos pasan por `_ask_path`
e `_info`, que las pruebas sustituyen.
"""
from __future__ import annotations

import os

from PySide6.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QHBoxLayout, QLineEdit, QListWidget,
                               QListWidgetItem, QMessageBox, QPushButton, QVBoxLayout, QWidget)
from PySide6.QtCore import Qt

from actions import bind as AB
from actions import registry as R
import vector_model as VM
from textos import claro


# ------------------------------------------------------------------ instalación
def install(view) -> None:
    import vector_actions as VA
    import vector_symbols as VSYM
    VSYM.install(view.history, lambda: view.doc)
    import vector_pattern_ui as VPTU
    import vector_warp as VWP
    VWP.install(view.history, lambda: view.doc)       # después de los patrones se pone delante: van con el color ya al día
    VPTU.install(view)
    import vector_weave as VWV
    VWV.install(view.history, lambda: view.doc)       # el primero de todos: patrones y símbolos van con los cruces al día
    VA.attach(view)
    import vector_technical_ui as VTEU        # capa técnica (D-216): Capas, grupo «Técnico»
    VTEU.install(view)
    import vector_return                      # «Volver a FORMS» con el desplegado de una chapa (D-275)
    vector_return.install(view)
    import vector_laser                       # una pieza para láser que ha cambiado en FORMS (D-300)
    vector_laser.install(view)


# ------------------------------------------------------------------ entradas de menú desde el registro
def entry(menu, aid: str, enabled: bool = True, checked: bool | None = None, text: str = ""):
    """Una entrada de menú de la acción `aid` del registro (nombre y teclas de allí; la función, la enlazada)."""
    a = R.get(aid)
    if a is None:
        raise KeyError(aid)
    label = text or a.name
    if a.keys and a.kind != "gesture":
        label += "  (" + AB.display_keys(a.keys[:1]) + ")"
    act = menu.addAction(label, lambda: AB.run(aid, external=False))
    act.setData(aid)
    act.setEnabled(enabled and AB.handler(aid) is not None)
    if checked is not None:
        act.setCheckable(True)
        act.setChecked(checked)
    return act


def _targets(view) -> list[str]:
    """Lo elegido o, sin nada, la capa activa (como pintar en la máscara)."""
    c = view.canvas
    if c.doc is None:
        return []
    ids = [i for i in c.sel if VM.find(c.doc, i)[0] is not None]
    return ids or ([c.active_layer] if c.active_layer and VM.find(c.doc, c.active_layer)[0] is not None else [])


def _first(view) -> dict | None:
    ids = _targets(view)
    return VM.find(view.canvas.doc, ids[0])[0] if ids else None


def fill_object_menu(view, m) -> None:
    import vector_effects as VFX
    import vector_symbols_ui as VSU
    import vector_textpath_ui as VTU
    import vector_width as VW
    import actions.vector as AV
    m.clear()
    c = view.canvas
    sel = bool(c.sel)
    n = _first(view)
    st = (n or {}).get("style") or {}
    # trazo
    entry(m, "vector.object.expand_stroke", sel)
    entry(m, "vector.object.offset_path", sel)
    wm = m.addMenu("Ancho del trazo")
    cur = VW.preset_of(st.get("width")) if VW.has_profile(st) else "uniform"
    for k, _name in AV.WIDTH:
        entry(wm, "vector.stroke.width_" + k, sel, checked=(cur == k and sel), text=_name)
    m.addSeparator()
    # texto en trazado
    tm = m.addMenu("Texto en trazado")
    entry(tm, "vector.text.on_path", sel)
    on = VTU.selected_text_on_path(c) is not None
    entry(tm, "vector.text.on_path_options", on)
    entry(tm, "vector.text.release_path", on)
    # símbolos
    sm = m.addMenu("Símbolos")
    entry(sm, "vector.object.symbol_create", sel)
    entry(sm, "vector.object.symbol_detach", VSU.selected_instance(c) is not None)
    import vector_pattern_ui as VPTU
    import vector_warp_ui as VWPU
    VWPU.fill_menu(view, m.addMenu("Deformar"), entry)
    import vector_weave_ui as VWVU
    VWVU.fill_menu(view, m.addMenu("Entrelazar"), entry)
    VPTU.fill_menu(view, m.addMenu("Patrón"), entry)
    # efectos
    fm = m.addMenu("Efectos")
    for k in VFX.TYPES:
        entry(fm, "vector.fx." + k, sel)
    fm.addSeparator()
    entry(fm, "vector.fx.clear", sel and any((VM.find(c.doc, i)[0] or {}).get("fx") for i in c.sel))
    # Buscatrazos
    bm = m.addMenu("Buscatrazos")
    two = len(c.sel) >= 2
    for k, _name in AV.BOOL:
        entry(bm, "vector.bool." + k, two)
    bm.addSeparator()
    entry(bm, "vector.object.compound", two)
    entry(bm, "vector.object.release_compound", sel)
    m.addSeparator()
    # capa: fusión, recorte, transparencia, máscaras
    lm = m.addMenu("Capa y máscara")
    blend = (n or {}).get("blend") or "normal"
    fu = lm.addMenu("Fusión")
    for k, name in AV.BLEND:
        entry(fu, "vector.layer.blend_" + k, n is not None, checked=(n is not None and blend == k), text=name)
    entry(lm, "vector.layer.clip", n is not None, checked=bool((n or {}).get("clip")))
    entry(lm, "vector.layer.lock_alpha", n is not None and n.get("type") == "raster",
          checked=bool((n or {}).get("lock_alpha")))
    lm.addSeparator()
    mk = (n or {}).get("mask")
    entry(lm, "vector.layer.mask_paint", n is not None and not mk)
    entry(lm, "vector.layer.mask_from_shape", len(c.sel) == 2 and not mk)
    entry(lm, "vector.layer.mask_invert", bool(mk))
    entry(lm, "vector.layer.mask_toggle", bool(mk), checked=bool(mk) and mk.get("visible", True))
    entry(lm, "vector.layer.mask_remove", bool(mk))
    entry(lm, "vector.layer.mask_mode", True, checked=c.raster.mask_mode)


def fill_file_extras(view, m) -> None:
    import free_export as FE
    import free_export_ui as FEU
    # versión gratuita (D-274): las de imprenta y taller se ven, con su motivo
    FEU.tag(entry(m, "vector.file.export_pdf"), "vector", FE.PRINT, "El PDF de imprenta")
    FEU.tag(entry(m, "vector.file.export_eps"), "vector", FE.PRINT, "Exportar en EPS, PostScript o DXF")
    m.addSeparator()
    entry(m, "vector.file.open_pdf")
    entry(m, "vector.file.open_dxf")
    FEU.tag(entry(m, "vector.file.save_dxf"), "vector", FE.PRINT, "Guardar en DXF")
    m.addSeparator()
    entry(m, "vector.file.place_graphics")
    entry(m, "vector.file.place_flow")
    m.addSeparator()
    entry(m, "vector.file.brand_check")


# ------------------------------------------------------------------ funciones de las acciones nuevas
def place_in(view, dest: str) -> bool:
    """«Colocar en GRAPHICS / FLOW»: guarda el dibujo y lo coloca en el diseño o documento abierto allí (en
    Graphics, enlazado: avisa si cambia aquí). Por la puerta del Shell (`shell_open.place_in`)."""
    import settings_link as SL
    import shell_open as SO
    view.save()                          # también un dibujo nuevo aún sin tocar
    if not view.path or not os.path.isfile(view.path):
        _info(view, SL.tr("Colocar el dibujo"), SL.tr("Guarda antes el dibujo con «Guardar como…»."))
        return False
    shell = view.window()
    if not hasattr(shell, "switch"):
        _info(view, SL.tr("Colocar el dibujo"), SL.tr("Esto solo funciona dentro de PhootFlow."))
        return False
    ok, msg = SO.place_in(shell, dest, view.path, "vector")
    if not ok and msg:
        _info(view, SL.tr("Colocar el dibujo"), SL.tr(msg))
    return ok


def drawing_group(src: dict, name: str = "") -> dict | None:
    """El contenido de un dibujo de VECTOR como un grupo (ids nuevos): cada capa visible pasa a un grupo con su
    matriz; las guías de otros espacios (`pf_role`) no vienen. None si no hay nada."""
    import copy
    parts = []
    for lay in VM.layers(src):
        if not lay.get("visible", True) or lay.get("pf_role") or not lay.get("children"):
            continue
        g = VM.group(copy.deepcopy(lay["children"]), name=lay.get("name") or "")
        g["transform"] = list(lay.get("transform", VM.IDENTITY))
        g["opacity"] = lay.get("opacity", 1.0)
        for k in ("blend", "mask", "clip", "symmetry"):
            if k in lay:
                g[k] = copy.deepcopy(lay[k])
        parts.append(g)
    if not parts:
        return None
    out = parts[0] if len(parts) == 1 else VM.group(parts)
    out["name"] = name or src.get("name") or "Dibujo"
    return VM.clone(out)


def place_drawing(view, path: str, wx: float | None = None, wy: float | None = None) -> str | None:
    """Soltar un `.pfvector` en el lienzo: su contenido entra como un grupo centrado donde se suelta (en el mismo paso
    de Ctrl+Z). Los símbolos que traiga se crean aquí al registrarse (`vector_symbols.adopt`). Devuelve el id."""
    try:
        src = VM.load(path)
    except (OSError, ValueError) as e:
        view.canvas.message.emit(f"No se pudo leer el dibujo: {claro(e)}")
        return None
    return place_document(view, src, os.path.splitext(os.path.basename(path))[0], wx, wy)


def place_document(view, src: dict, name: str, wx: float | None = None, wy: float | None = None) -> str | None:
    """El contenido de otro documento como un grupo del que está abierto (lo usan soltar un dibujo y un PDF)."""
    import vector_geom as VG
    import vector_ops as VO
    g = drawing_group(src, name)
    if g is None:
        view.canvas.message.emit("El dibujo está vacío")
        return None
    c = view.canvas
    if wx is None:
        wx, wy = c.to_world(c.width() / 2, c.height() / 2)
    lay, _, _ = VM.find(view.doc, c.active_layer)
    g["transform"] = VG.mul(VG.inv(lay.get("transform", VM.IDENTITY)), g.get("transform", VM.IDENTITY))

    def fn(tx):
        VO.add_node(tx, view.doc, g, c.active_layer)
        box = VO.bbox_of(view.doc, [g["id"]])
        if box:
            VO.transform_world(tx, view.doc, [g["id"]], VG.translate(wx - (box[0] + box[2]) / 2,
                                                                     wy - (box[1] + box[3]) / 2))
    c.do("Colocar el dibujo", fn)
    c.set_selection([g["id"]])
    return g["id"]


def layer_handlers(view) -> dict:
    import vector_layer_ops as VLO
    import actions.vector as AV
    c = view.canvas
    h = {}

    def run(label, fn, nothing=""):
        ids = _targets(view)
        if not ids:
            c.message.emit("Elige un objeto o una capa")
            return None
        out, did = c._changed_by(label, lambda tx: fn(tx, ids))
        if not did and nothing:
            c.message.emit(nothing)
        return out

    for k, name in AV.BLEND:
        h["vector.layer.blend_" + k] = lambda k=k, name=name: run(
            f"Fusión: {name}", lambda tx, ids: VLO.set_blend(tx, c.doc, ids, k), f"Ya estaba en «{name}»")
    h["vector.layer.clip"] = lambda: run("Recortar a la de abajo", lambda tx, ids: VLO.set_clip(
        tx, c.doc, ids, not (VM.find(c.doc, ids[0])[0] or {}).get("clip")))
    h["vector.layer.lock_alpha"] = lambda: run("Bloquear la transparencia", lambda tx, ids: VLO.set_lock_alpha(
        tx, c.doc, ids, not (VM.find(c.doc, ids[0])[0] or {}).get("lock_alpha")),
        "Solo se bloquea la transparencia de una capa de pintura: elige una")
    h["vector.layer.mask_paint"] = lambda: run("Añadir máscara", lambda tx, ids: VLO.add_paint_mask(tx, c.doc, ids[0]))

    def from_shape():
        if len(c.sel) != 2:
            c.message.emit("Elige dos objetos: la forma de encima será la máscara del de abajo")
            return
        order = [nd["id"] for nd, _, _ in VM.walk(c.doc["root"]) if nd["id"] in c.sel]   # de abajo arriba
        lower, upper = order[0], order[-1]
        c.do("Máscara con la forma", lambda tx: VLO.mask_from_shape(tx, c.doc, lower, upper))
        c.set_selection([lower])
    h["vector.layer.mask_from_shape"] = from_shape
    no_mask = "Lo elegido (o la capa activa) no tiene máscara"
    h["vector.layer.mask_invert"] = lambda: run("Invertir la máscara", lambda tx, ids: VLO.invert_mask(
        tx, c.doc, ids[0]), no_mask)
    h["vector.layer.mask_toggle"] = lambda: run("Ver u ocultar la máscara", lambda tx, ids: VLO.set_mask_visible(
        tx, c.doc, ids[0], not ((VM.find(c.doc, ids[0])[0] or {}).get("mask") or {}).get("visible", True)), no_mask)
    h["vector.layer.mask_remove"] = lambda: run("Quitar la máscara", lambda tx, ids: VLO.remove_mask(
        tx, c.doc, ids[0]), no_mask)

    def mask_mode():
        rt = c.raster
        rt.mask_mode = not rt.mask_mode
        c.message.emit("Pintar en la máscara: " + ("sí" if rt.mask_mode else "no"))
        p = getattr(view, "paint_brush_panel", None)
        if p is not None:
            p.sync()
    h["vector.layer.mask_mode"] = mask_mode
    h["vector.file.export_eps"] = lambda: export_eps_dialog(view)
    h["vector.file.place_graphics"] = lambda: place_in(view, "graphics")
    h["vector.file.place_flow"] = lambda: place_in(view, "flow")

    def brand_check():
        import brandcheck_ui as BCK
        view._brand_check = BCK.for_vector(view)
        return view._brand_check
    h["vector.file.brand_check"] = brand_check
    return h


# ------------------------------------------------------------------ EPS / PS / DXF
def _ask_path(view, title: str, start: str, filters: str) -> str:
    return QFileDialog.getSaveFileName(view, title, start, filters)[0]


def _info(view, title: str, text: str) -> None:
    QMessageBox.information(view, title, text)


def export_eps_dialog(view) -> list[str]:
    """Pide dónde y en qué formato (por la extensión) y exporta con `vector_export`; dice qué no pasó igual."""
    import free_export as FE
    import free_export_ui as FEU
    if FEU.deny(view, "vector", FE.PRINT, "Exportar en EPS, PostScript o DXF"):
        return []                         # versión gratuita (D-274): salidas de imprenta y taller, no
    import vector_export as VX
    doc = view.doc
    start = os.path.join(view.ui_state.get("export_dir", "") or os.path.expanduser("~"),
                         VX._safe(doc.get("name") or "vector") + ".eps")
    path = _ask_path(view, "Exportar EPS / PS / DXF", start,
                     "EPS (*.eps);;PostScript de varias páginas (*.ps);;DXF en mm (*.dxf)")
    if not path:
        return []
    try:
        files, rep = VX.export(doc, path)
    except (OSError, ValueError) as e:
        _info(view, "Exportar EPS / PS / DXF", f"No se pudo exportar: {claro(e)}")
        return []
    view.ui_state["export_dir"] = os.path.dirname(path)
    names = "\n".join(os.path.basename(f) for f in files)
    _info(view, "Exportar EPS / PS / DXF", f"Guardado:\n{names}\n\n{rep.summary()}")
    view.canvas.message.emit(f"Exportado: {len(files)} archivo{'s' if len(files) != 1 else ''}")
    return files


# ------------------------------------------------------------------ pinceles de pintura (draw.library)
class PaintBrushPanel(QWidget):
    """La biblioteca de pinceles de la herramienta Pintar: buscar, categorías, favoritos, recientes, duplicar,
    borrar, exportar e importar, y «Pintar en la máscara». No cambia el motor: usa `RasterTool` y `Library`."""
    ALL, FAV, RECENT = "", "\x01fav", "\x01recent"

    def __init__(self, view):
        super().__init__(view)
        self.view = view
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Buscar pinceles")
        self.search.textChanged.connect(self.refresh)
        lay.addWidget(self.search)
        self.cat = QComboBox()
        self.cat.currentIndexChanged.connect(self.refresh)
        lay.addWidget(self.cat)
        self.list = QListWidget()
        self.list.itemClicked.connect(self._choose)
        lay.addWidget(self.list, 1)
        row = QHBoxLayout()
        self.b_fav = QPushButton("★")
        self.b_fav.setToolTip("Favorito")
        self.b_fav.clicked.connect(self._fav)
        self.b_dup = QPushButton("Duplicar")
        self.b_dup.clicked.connect(self._dup)
        self.b_del = QPushButton("Borrar")
        self.b_del.clicked.connect(self._del)
        for b in (self.b_fav, self.b_dup, self.b_del):
            row.addWidget(b)
        lay.addLayout(row)
        row = QHBoxLayout()
        self.b_exp = QPushButton("Exportar…")
        self.b_exp.clicked.connect(self._export)
        self.b_imp = QPushButton("Importar…")
        self.b_imp.clicked.connect(self._import)
        row.addWidget(self.b_exp)
        row.addWidget(self.b_imp)
        lay.addLayout(row)
        self.mask = QCheckBox("Pintar en la máscara")
        self.mask.setToolTip("Pinta en la máscara de pintura de lo elegido o de la capa activa")
        self.mask.toggled.connect(self._mask)
        lay.addWidget(self.mask)
        self._fill_categories()
        self.refresh()

    @property
    def tool(self):
        return self.view.canvas.raster

    @property
    def lib(self):
        return self.tool.library

    def _fill_categories(self) -> None:
        keep = self.cat.currentData()
        self.cat.blockSignals(True)
        self.cat.clear()
        self.cat.addItem("Todos", self.ALL)
        self.cat.addItem("★ Favoritos", self.FAV)
        self.cat.addItem("Recientes", self.RECENT)
        for k in self.lib.categories():
            self.cat.addItem(k, k)
        i = self.cat.findData(keep)
        self.cat.setCurrentIndex(max(0, i))
        self.cat.blockSignals(False)

    def items(self) -> list[dict]:
        k, t = self.cat.currentData() or "", self.search.text()
        if k == self.RECENT:
            got = [b for b in self.lib.recent() if b]
            tl = t.strip().lower()
            return [b for b in got if not tl or tl in b.get("name", "").lower()]
        return self.lib.search(t, "" if k in (self.ALL, self.FAV) else k, favorites=(k == self.FAV))

    def refresh(self) -> None:
        cur = self.tool._bid
        favs = set(self.lib.state.get("favorites", []))
        self.list.clear()
        for b in self.items():
            it = QListWidgetItem(("★ " if b["id"] in favs else "") + b.get("name", b["id"]))
            it.setData(Qt.UserRole, b["id"])
            it.setToolTip(b.get("category") or "Otros")
            self.list.addItem(it)
            if b["id"] == cur:
                self.list.setCurrentItem(it)
        self.sync()

    def sync(self) -> None:
        self.mask.blockSignals(True)
        self.mask.setChecked(self.tool.mask_mode)
        self.mask.blockSignals(False)

    def current(self) -> str | None:
        it = self.list.currentItem()
        return it.data(Qt.UserRole) if it else None

    def _choose(self, it) -> None:
        self.tool.set_brush(it.data(Qt.UserRole))
        if hasattr(self.view, "_raster_ui"):
            _refill_raster_combo(self.view)
            self.view._raster_ui()

    def _fav(self) -> None:
        bid = self.current()
        if bid:
            self.lib.toggle_favorite(bid)
            self.refresh()

    def _dup(self) -> None:
        bid = self.current()
        if not bid:
            return
        b = self.lib.duplicate(bid)
        if b:
            self._changed(b["id"])

    def _del(self) -> None:
        bid = self.current()
        if not bid:
            return
        if not self.lib.delete(bid):
            self.view.canvas.message.emit("Ese pincel viene con PhootFlow: se puede duplicar, no borrar")
            return
        if self.tool._bid == bid:
            self.tool.set_brush("pencil")
        self._changed(None)

    def _export(self) -> None:
        bid = self.current()
        if not bid:
            return
        path = _ask_path(self.view, "Exportar pincel", self.lib.get(bid).get("name", bid) + ".pfbrush",
                         "Pincel (*.pfbrush);;Paquete de pinceles (*.pfbrushpack)")
        if path:
            n = self.lib.export([bid], path)
            self.view.canvas.message.emit(f"Exportado: {n} pincel{'es' if n != 1 else ''}")

    def _import(self) -> None:
        path = QFileDialog.getOpenFileName(self, "Importar pinceles", "",
                                           "Pinceles (*.pfbrush *.pfbrushpack *.abr *.brush *.brushset *.gbr *.gih *.vbr);;"
                                           "PhootFlow (*.pfbrush *.pfbrushpack);;Photoshop (*.abr);;"
                                           "Procreate (*.brush *.brushset);;GIMP (*.gbr *.gih *.vbr)")[0]
        if path:
            self.import_path(path)

    def import_path(self, path: str) -> int:
        try:
            got = self.lib.import_file(path)
        except (OSError, ValueError) as e:
            self.view.canvas.message.emit(f"No se pudo importar: {claro(e)}")
            return 0
        self._changed(got[0]["id"] if got else None)
        self.view.canvas.message.emit(f"Importados: {len(got)}")
        return len(got)

    def _changed(self, select: str | None) -> None:
        self.tool.brushes.clear()   # la copia de trabajo se rehace desde la biblioteca
        self._fill_categories()
        self.refresh()
        _refill_raster_combo(self.view)
        if select:
            for i in range(self.list.count()):
                if self.list.item(i).data(Qt.UserRole) == select:
                    self.list.setCurrentRow(i)

    def _mask(self, on: bool) -> None:
        self.tool.mask_mode = bool(on)
        self.view.canvas.message.emit("Pintar en la máscara: " + ("sí" if on else "no"))


def _refill_raster_combo(view) -> None:
    """El selector de la barra de contexto con todos los pinceles de la biblioteca (no solo los cuatro básicos)."""
    cb = getattr(view, "r_preset", None)
    if cb is None:
        return
    rt = view.canvas.raster
    cb.blockSignals(True)
    cb.clear()
    for bid, name, _cat in rt.brush_choices():
        key = next((k for k, v in __import__("vector_paint_tool").ALIASES.items() if v == bid), bid)
        cb.addItem(name, key)
    i = cb.findData(rt.brush_key)
    cb.setCurrentIndex(max(0, i))
    cb.blockSignals(False)


# ------------------------------------------------------------------ paneles
def add_panels(view, host) -> None:
    """Los paneles nuevos en el DockHost (cada uno con su nombre) y el perfil de anchura dentro de «Trazo»."""
    import vector_effects_ui as VFU
    import vector_symbols_ui as VSU
    import vector_width_ui as VWU
    view.symbols_panel = VSU.SymbolsPanel(view)
    view.canvas.docChanged.connect(view.symbols_panel.refresh)
    host.add_panel("symbols", "Símbolos", view.symbols_panel, scroll=False)
    view.effects_panel = VFU.EffectsPanel(view)
    host.add_panel("effects", "Efectos", view.effects_panel)
    view.paint_brush_panel = PaintBrushPanel(view)
    host.add_panel("paint_brushes", "Pinceles de pintura", view.paint_brush_panel, scroll=False)
    import vector_technical_contours_ui as VCU
    view.contours_panel = VCU.ContoursPanel(view)
    host.add_panel("contours", "Contornos", view.contours_panel)
    import vector_technical_dxf_ui as VDU
    view.dxf_panel = VDU.DxfPanel(view)
    host.add_panel("dxf", "DXF y DWG", view.dxf_panel)
    import brand_panel as BPN       # el panel «Marca» común de GRAPHICS, FLOW y VECTOR (D-325, D-329)
    view.brand_panel = BPN.BrandPanel(view, "vector", view.cfg_dir)
    host.add_panel("brand", "Marca", view.brand_panel)
    BPN.follow(view.brand_panel, view.canvas.docChanged)
    view.width_editor = VWU.WidthProfileEditor(view)
    stroke = host.docks.get("stroke")
    page = stroke.widget() if stroke is not None else None
    page = page.widget() if hasattr(page, "widget") and page.widget() is not None else page
    lay = page.layout() if page is not None else None
    if lay is not None:
        lay.insertWidget(max(0, lay.count() - 1), view.width_editor)   # antes del estirado final
    else:
        host.add_panel("width", "Ancho del trazo", view.width_editor)
    _refill_raster_combo(view)
