"""VECTOR: lienzo infinito con mesas de trabajo y las herramientas.

Coordenadas: mundo (las del documento) → pantalla con la vista (zoom + desplazamiento). Todo cambio del documento va
por vector_ops / una transacción del historial; un arrastre es una sola transacción que se confirma al soltar.
"""
from __future__ import annotations

import copy
import json
import math
import os

from PySide6.QtCore import QEvent, QMimeData, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (QBrush, QColor, QCursor, QFont, QGuiApplication, QKeySequence, QMouseEvent, QPainter,
                           QPainterPath, QPen, QPixmap, QPolygonF)
from PySide6.QtWidgets import QPlainTextEdit, QWidget

import theme as T
import vector_geom as VG
import vector_grid as VGR
import vector_model as VM
import vector_ops as VO
import vector_paint as VP
import vector_render as VR
import vector_brush as VB
import vector_fill as VFL
import vector_perspective as VPE
import vector_retouch as VRT
import vector_snap as VSN
import vector_symmetry_ui as VSYU
from textos import claro, coma

CLIP_MIME = "application/x-phootflow-vector"
NEED_SEL = "Elige antes algo del dibujo: con Selección (V), clic en un objeto"

TOOLS = {  # clave: (nombre, atajo)
    "select": ("Selección", "V"), "direct": ("Selección directa (nodos)", "A"), "pen": ("Pluma", "P"),
    "pencil": ("Lápiz (mano alzada)", "N"), "brush": ("Pincel", "B"), "paint": ("Pintar (píxeles)", "Shift+B"),
    "erase": ("Borrador vectorial", "E"), "width": ("Corregir grosor", "W"),
    "fill": ("Relleno", "K"), "builder": ("Generador de formas", "Shift+M"),
    "perspective": ("Reglas de perspectiva", "Shift+P"), "rect": ("Rectángulo", "M"), "ellipse": ("Elipse", "L"),
    "polygon": ("Polígono y estrella", "Y"), "line": ("Línea", "\\"), "text": ("Texto", "T"),
    "eyedropper": ("Cuentagotas", "I"), "gradient": ("Degradado", "G"),
    "artboard": ("Mesa de trabajo", "Shift+O"), "hand": ("Mano", "H"), "zoom": ("Zoom", "Z"),
    # capa técnica (D-216): solo dibujan en una capa técnica (vector_technical_tools)
    "tec_line": ("Línea técnica", "Shift+L"), "tec_circle": ("Círculo", "Shift+C"), "tec_arc": ("Arco", "Shift+A"),
    "tec_ellipse": ("Elipse técnica", "Shift+E"), "tec_spline": ("Curva libre", "Shift+S"),
    "tec_point": ("Punto", "Shift+D"),
    "tec_trim": ("Recortar", "Shift+T"), "tec_extend": ("Alargar", "Shift+G"),
    "tec_fillet": ("Redondear esquina", "Shift+R"), "tec_split": ("Partir", "Shift+K"),
}
DEFAULT_TOOL_KEYS = {t: k for t, (_n, k) in TOOLS.items()}


def tool_keys(tool: str) -> tuple:
    """Teclas en vigor de una herramienta: las del perfil de atajos (Academy E1, `actions.bind.keys_for`) o, si el
    registro no la tiene, la de siempre."""
    from actions import bind as AB
    from actions import registry as R
    R.load_builtin()
    if R.get("vector.tool." + tool) is None:
        k = DEFAULT_TOOL_KEYS.get(tool, "")
        return (k,) if k else ()
    return tuple(AB.keys_for("vector.tool." + tool))


def apply_profile() -> None:
    """Pone en `TOOLS` (lo que enseñan los botones y la ayuda) la primera tecla en vigor de cada herramienta."""
    for t, (name, _k) in list(TOOLS.items()):
        ks = tool_keys(t)
        TOOLS[t] = (name, ks[0] if ks else "")


HINTS = {
    "tec_line": "Clic: empezar · escribe el largo · Tab: ángulo · Intro: aceptar · Esc: acabar · Q: construcción · "
                "Ctrl: sin imán",
    "tec_circle": "Clic: centro · escribe el radio o clic en el borde · Q: construcción · Ctrl: sin imán",
    "tec_arc": "Clic: centro · inicio (o escribe el radio) · fin (o escribe el ángulo; el sentido es el del ratón) · "
               "Ctrl: sin imán",
    "tec_ellipse": "Clic: centro · extremo del eje mayor · anchura (o escribe los semiejes, Tab entre ellos)",
    "tec_spline": "Clic en los puntos por los que pasa · Intro o doble clic: acabar · Esc: cancelar · "
                  "Ctrl: sin imán",
    "tec_point": "Clic: punto suelto · o escribe X, Tab, Y desde el cero de la capa · Ctrl: sin imán",
    "tec_trim": "Pasa por encima: el trozo que se iría se pinta en rojo · clic: quitarlo",
    "tec_extend": "Toca cerca del extremo que quieres alargar · se ve hasta dónde llegará",
    "tec_fillet": "Escribe el radio · toca la primera línea · toca la segunda: se ve el arco",
    "tec_split": "Toca la línea donde quieres partirla · el imán ayuda (punto medio, cruce)",
    "select": "Clic: elegir · Mayús: añadir · Ctrl+clic: dentro de grupos · Alt+arrastrar: duplicar · "
              "fuera de una esquina: girar",
    "direct": "Clic en un nodo: elegir · arrastrar nodos y tiradores · doble clic en un nodo: suave/esquina · "
              "doble clic en el trazo: añadir nodo · Supr: quitar nodos · Alt en un tirador: romperlo",
    "pen": "Clic: esquina · arrastrar: curva · clic en el primer nodo: cerrar · Intro o Esc: terminar",
    "pencil": "Arrastra para dibujar; si acabas cerca del inicio, se cierra",
    "brush": "Dibuja con la tableta (presión) o el ratón · [ y ] cambian el tamaño · el color es el del relleno",
    "paint": "Pinta píxeles en la capa activa (se crea una «Pintura» del tamaño de la mesa) · lápiz, tinta, "
             "aerógrafo o borrador en la barra · punta trasera del lápiz: borrar · [ y ] cambian el tamaño",
    "erase": "Borra líneas (pincel, lápiz, pluma, líneas sin relleno) · modo en la barra: zona, línea entera o "
             "hasta el cruce · [ y ] cambian el tamaño",
    "width": "Arrastra sobre un trazo de pincel para engordarlo · con Alt, adelgazarlo · [ y ] cambian el tamaño",
    "perspective": "Arrastra un punto de fuga o el horizonte · Alt: inclinar el horizonte · línea, pluma, lápiz y "
                   "pincel siguen la perspectiva (Ctrl al dibujar: libre)",
    "fill": "Clic dentro de una zona rodeada de líneas: se rellena con el color de relleno (aunque haya huecos) · "
            "clic en un relleno: cambiarle el color",
    "builder": "Con varias formas elegidas: arrastra por las regiones para unirlas · Alt + clic o arrastrar: "
               "borrarlas",
    "rect": "Arrastra · Mayús: cuadrado · Alt: desde el centro · clic: 100 × 100",
    "ellipse": "Arrastra · Mayús: círculo · Alt: desde el centro",
    "polygon": "Arrastra · Mayús: sin girar · lados y estrella en Propiedades",
    "line": "Arrastra · Mayús: a 45°",
    "text": "Clic: texto nuevo (la línea base en el clic) · clic en un texto: editarlo · Esc: terminar",
    "eyedropper": "Clic en un objeto: su relleno y trazo pasan a lo elegido",
    "gradient": "Arrastra sobre lo elegido: trazar el degradado · mueve sus puntos · Mayús: a 45° (lineal) o "
                "círculo (radial) · Alt+arrastrar el centro: el foco · clic en otro objeto: elegirlo",
    "artboard": "Arrastra en vacío: mesa nueva · arrastra una mesa: moverla · asas: tamaño · Supr: quitarla",
    "hand": "Arrastra para desplazar (también Espacio, o el botón central)",
    "zoom": "Clic: acercar · Alt+clic: alejar",
}
HANDLES = ("nw", "n", "ne", "e", "se", "s", "sw", "w")
RULER = 20  # grosor de las reglas, en píxeles


def _has_technical(doc) -> bool:
    """¿Hay alguna capa técnica? (para no recorrer nada en los documentos de siempre)"""
    return any(n.get("technical") for n in doc["root"]["children"])
CANVAS_BG = T.PASTEBOARD  # alrededor de las mesas: el gris de la maqueta aprobada (theme.py)
RULER_BG = T.CHROME
GUIDE_COLOR = QColor(0, 194, 255)
ACTIVE = T.OK   # lo activo en la zona de trabajo de Vector: el verde de la maqueta VectorMezcla (#4CC38A)
H_SIZE = 7
SNAP_PX = 6


def _pt(p) -> tuple[float, float]:
    return float(p.x()), float(p.y())


class _TextEditor(QPlainTextEdit):
    """Cuadro flotante para escribir el texto: lo que se teclea se ve al momento en el lienzo."""

    def __init__(self, canvas):
        super().__init__(canvas)
        self.canvas = canvas
        self.setObjectName("vecTextEdit")
        self.setTabChangesFocus(True)
        self.setStyleSheet(f"QPlainTextEdit#vecTextEdit {{ background: {T.SURFACE}; border: 1px solid {ACTIVE};"
                           f" border-radius: 6px; padding: 4px; color: {T.TEXT_STRONG}; font-size: 10.5pt; }}")
        self.setPlaceholderText("Escribe el texto…  (Esc: terminar)")
        self._closing = False

    @staticmethod
    def _closes(e) -> bool:
        return e.key() == Qt.Key_Escape or (e.key() in (Qt.Key_Return, Qt.Key_Enter)
                                            and bool(e.modifiers() & Qt.ControlModifier))

    def event(self, e):
        # Esc y Ctrl+Intro son del cuadro aunque haya un atajo con esa tecla en la ventana
        if e.type() == QEvent.ShortcutOverride and self._closes(e):
            e.accept()
            return True
        return super().event(e)

    def keyPressEvent(self, e):
        if self._closes(e):
            self.canvas.finish_text_edit()
            return
        super().keyPressEvent(e)

    def focusOutEvent(self, e):
        super().focusOutEvent(e)
        if not self._closing:
            QTimer.singleShot(0, self.canvas.finish_text_edit)


def dropped_paths(md) -> list[str]:
    """Archivos de un arrastre: los de LIBRARY (`library.link.MIME`, la ruta de cada ficha) y las rutas del Explorador,
    sin repetir y solo los que existen."""
    out: list[str] = []
    try:
        from library import link as LL
        if md.hasFormat(LL.MIME):
            out += [r["path"] for r in LL.read_payload(bytes(md.data(LL.MIME)))]
    except Exception:  # noqa: BLE001  (sin LIBRARY: solo las rutas)
        pass
    out += [u.toLocalFile() for u in md.urls() if u.isLocalFile()]
    seen, res = set(), []
    for p in out:
        k = os.path.normcase(os.path.abspath(p)) if p else ""
        if k and k not in seen and os.path.isfile(p):
            seen.add(k)
            res.append(os.path.normpath(p))
    return res


LIVE_FROM = 400                    # objetos a partir de los que se arrastra con lo quieto en imágenes
LIVE_DRAGS = ("move", "scale", "rotate", "nodes", "handle", "warp")


def _can_split(root: dict, before: set, after: set) -> bool:
    """¿Se puede pintar por separado lo de debajo y lo de encima? No si un grupo que quedaría partido se compone entero (opacidad,
    fusión, máscara, efectos, simetría, recortes) ni si algo de encima se funde con lo que tiene debajo."""
    def rec(n):                                                  # → qué partes hay dentro: 1 debajo, 2 en medio, 4 encima; None = no
        if n.get("type") != "group":
            part = 1 if n["id"] in before else 4 if n["id"] in after else 2
        else:
            part = 0
            for c in n.get("children", ()):
                k = rec(c)
                if k is None:
                    return None
                part |= k
            if part not in (0, 1, 2, 4) and (float(n.get("opacity", 1.0)) < 0.999 or n.get("mask") or n.get("symmetry") or n.get("fx")
                                             or any(c.get("clip") for c in n.get("children", ()))):
                return None
        return None if (n.get("blend") or "normal") != "normal" and part != 1 else part
    return rec(root) is not None


class VectorCanvas(QWidget):
    selectionChanged = Signal()
    docChanged = Signal()  # cambió el documento (después de una transacción o en vivo)
    viewChanged = Signal()
    cursorMoved = Signal(float, float)
    toolChanged = Signal(str)
    message = Signal(str)
    filesDropped = Signal(list, float, float)  # rutas, punto del mundo
    viewOptionsChanged = Signal()
    brushChanged = Signal()  # el tamaño del pincel cambió desde el teclado  # reglas, guías, cuadrícula o imán encendidos/apagados

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setTabletTracking(True)     # el lápiz sin tocar también avisa: el círculo del pincel y un «soltar» perdido
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAttribute(Qt.WA_OpaquePaintEvent)
        self.setMinimumSize(300, 200)
        self.setAcceptDrops(True)
        self.doc: dict | None = None
        self.history = None
        self.sel: list[str] = []
        self._live = None                                # arrastrando: (clave, imágenes de debajo y de encima)
        self.warp_sel: set[int] = set()                  # puntos elegidos de la malla de deformar (vector_warp_ui)
        self.nodesel: set[tuple[str, int, int]] = set()  # (id, subtrazado, nodo) en la selección directa
        self.ab_sel = -1  # mesa elegida con la herramienta de mesas
        self.active_layer: str | None = None
        self.tool = "select"
        import vector_paint_tool as VPT
        self.raster = VPT.RasterTool(self)  # herramienta Pintar (píxeles)
        from draw import qt_input as DQ
        self.tablet_in = DQ.TabletInput(None)
        self.zoom = 1.0
        self.pan = [0.0, 0.0]
        self.pad = (0, 0, 0, 0)  # lo que tapan los mandos del marco (izquierda, arriba, derecha, abajo): encajar deja la mesa en el hueco
        self.rotation = 0.0  # giro de la vista en grados (solo la vista: el documento no cambia)
        self.current_style = VM.style(fill="#F50D8A", stroke=None, stroke_w=1.0)
        self.polygon_sides, self.polygon_star = 6, 0.0
        self.rect_radius = 0.0  # esquinas de los rectángulos nuevos
        self.pencil_smooth = 1.0  # tolerancia del ajuste del lápiz (× la de siempre)
        self.brush = dict(VB.PRESETS[VB.DEFAULT], key=VB.DEFAULT, opacity=1.0)  # pincel activo (tamaño en px)
        self._hover_in = False
        self.erase_mode = "area"  # area | line | cross
        self.erase_size = 12.0  # radio en píxeles de pantalla
        self.width_size = 24.0
        self.width_amount = 0.5  # cuánto engorda/adelgaza por pasada (0..1)
        self.retouch_layer_only = False
        self.fill_gap = 8.0  # hueco que cierra el bote, en píxeles de pantalla
        self.fill_behind = True  # el relleno va debajo de todo en su capa (detrás de las líneas)
        self.fill_layer_only = False
        self._board = None  # generador de formas: (clave, vector_builder.Board)
        self.builder_hover = None
        self.text_defaults = dict(VM.TEXT_DEFAULTS)
        self.grad_target = "fill"  # qué pintura edita la herramienta Degradado (lo cambia el panel Apariencia)
        self.grad_kind = "linear"  # tipo de un degradado nuevo trazado sobre un color plano
        self.editor: _TextEditor | None = None
        self.edit_id: str | None = None
        self.align_to = "selection"
        self.drag: dict | None = None
        self.hover: str | None = None
        self.hover_handle: str | None = None
        self.guides: list[tuple[str, float]] = []  # líneas del imán mientras se arrastra (no las guías)
        self.snap_mark: tuple[float, float] | None = None  # punto al que se ha pegado
        self._cursor_override = False
        self.pen_id: str | None = None
        self.mouse_world = (0.0, 0.0)
        self._space = False
        self._cache: QPixmap | None = None
        self._cache_key = None
        self._doc_rev = 0
        self._big = None                                 # ((revisión, documento), ¿miles de objetos?)
        self._job = None                                 # la imagen que se está pintando a ratos (vector_big.Paint)
        self._shown = None                               # (documento, matriz de la vista) de `_cache`
        self._job_timer = QTimer(self)
        self._job_timer.setSingleShot(True)
        self._job_timer.timeout.connect(self._paint_turn)

    # ------------------------------------------------------------------ documento y vista
    def set_document(self, doc: dict, history) -> None:
        self.finish_text_edit()
        self.doc = doc
        self.history = history
        self.sel = []
        self.nodesel = set()
        self.ab_sel = -1
        self.pen_id = None
        self.drag = None
        self.active_layer = VM.layers(doc)[-1]["id"]
        self.touch()
        QTimer.singleShot(0, self.fit_all)
        self.selectionChanged.emit()

    def is_big(self) -> bool:
        """¿Tiene tantos objetos que hay que trabajar a ratos? (`vector_big`)"""
        if self._big is None or self._big[0] != (self._doc_rev, id(self.doc)):
            import vector_big as VBG
            self._big = ((self._doc_rev, id(self.doc)), VBG.is_big(self.doc))
        return self._big[1]

    def touch(self) -> None:
        """El documento cambió: repintar y avisar a los paneles."""
        self._doc_rev += 1
        if self.doc is not None:
            ids = VM.all_ids(self.doc)
            sel = [i for i in self.sel if i in ids]
            if sel != self.sel:
                self.sel = sel
                self.selectionChanged.emit()
            self.nodesel = {k for k in self.nodesel if k[0] in ids}
            if self.active_layer not in {x["id"] for x in VM.layers(self.doc)}:
                self.active_layer = VM.layers(self.doc)[-1]["id"]
            if self.ab_sel >= len(self.doc["artboards"]):
                self.ab_sel = -1
        self.update()
        self.docChanged.emit()

    # La vista = giro alrededor del centro del lienzo (Rc) · zoom y desplazamiento («plano»). Lo que va alineado con
    # los ejes del documento (mesas, cuadrícula, guías) se dibuja en el plano con el pintor girado por Rc.
    def _rc(self) -> list[float]:
        if not self.rotation:
            return list(VM.IDENTITY)
        t = math.radians(self.rotation)
        c, s = math.cos(t), math.sin(t)
        cx, cy = self.width() / 2, self.height() / 2
        return [c, s, -s, c, cx - (c * cx - s * cy), cy - (s * cx + c * cy)]

    def _flat(self) -> list[float]:
        return [self.zoom, 0.0, 0.0, self.zoom, self.pan[0], self.pan[1]]

    def view(self) -> list[float]:
        return VG.mul(self._rc(), self._flat()) if self.rotation else self._flat()

    def to_world(self, sx: float, sy: float) -> tuple[float, float]:
        if self.rotation:
            sx, sy = self.to_flat(sx, sy)
        return (sx - self.pan[0]) / self.zoom, (sy - self.pan[1]) / self.zoom

    def to_screen(self, x: float, y: float) -> tuple[float, float]:
        fx, fy = x * self.zoom + self.pan[0], y * self.zoom + self.pan[1]
        return VG.apply(self._rc(), fx, fy) if self.rotation else (fx, fy)

    def to_flat(self, sx: float, sy: float) -> tuple[float, float]:
        """Punto de pantalla -> plano sin girar (donde se dibujan mesas, cuadrícula y guías)."""
        return VG.apply(VG.inv(self._rc()), sx, sy) if self.rotation else (sx, sy)

    def flat_of(self, x: float, y: float) -> tuple[float, float]:
        return x * self.zoom + self.pan[0], y * self.zoom + self.pan[1]

    def _unrotate(self, dx: float, dy: float) -> tuple[float, float]:
        """Un desplazamiento de pantalla en el plano (para desplazar la vista girada)."""
        if not self.rotation:
            return dx, dy
        t = math.radians(self.rotation)
        c, s = math.cos(t), math.sin(t)
        return c * dx + s * dy, -s * dx + c * dy

    def _flat_painter(self, p: QPainter) -> None:
        if self.rotation:
            p.setTransform(VR.qtransform(self._rc()), True)

    def _flat_extent(self) -> tuple[float, float, float, float]:
        """Rectángulo del plano que cubre la pantalla (más grande con giro)."""
        pts = [self.to_flat(x, y) for x, y in ((0, 0), (self.width(), 0), (0, self.height()),
                                               (self.width(), self.height()))]
        return (min(q[0] for q in pts), min(q[1] for q in pts), max(q[0] for q in pts), max(q[1] for q in pts))

    def world_extent(self) -> tuple[float, float, float, float]:
        """Caja del mundo que se ve en pantalla (con giro, la que la contiene)."""
        pts = [self.to_world(x, y) for x, y in ((0, 0), (self.width(), 0), (0, self.height()),
                                                (self.width(), self.height()))]
        return (min(q[0] for q in pts), min(q[1] for q in pts), max(q[0] for q in pts), max(q[1] for q in pts))

    def set_rotation(self, deg: float) -> None:
        """Gira la vista alrededor del centro del lienzo (−180..180; 0 = recta)."""
        deg = (float(deg) + 180.0) % 360.0 - 180.0
        if abs(deg) < 1e-9:
            deg = 0.0
        cw = self.to_world(self.width() / 2, self.height() / 2)
        self.rotation = deg
        self.pan = [self.width() / 2 - cw[0] * self.zoom, self.height() / 2 - cw[1] * self.zoom]
        self.update()
        self._view_moved()

    def rotate_view(self, step: float) -> None:
        self.set_rotation(self.rotation + step)

    def _view_moved(self) -> None:
        self._place_editor()
        self.viewChanged.emit()

    def set_zoom(self, z: float, anchor: tuple[float, float] | None = None) -> None:
        z = max(0.02, min(64.0, z))
        ax, ay = anchor if anchor else (self.width() / 2, self.height() / 2)
        wx, wy = self.to_world(ax, ay)
        self.zoom = z
        fx, fy = self.to_flat(ax, ay)
        self.pan = [fx - wx * z, fy - wy * z]
        self.update()
        self._view_moved()

    def fit_rect(self, box, margin: float = 48) -> None:
        if not box:
            return
        w, h = max(1.0, box[2] - box[0]), max(1.0, box[3] - box[1])
        l, t, r, b = self.pad
        W, H = self.width() - l - r, self.height() - t - b
        if any(self.pad):
            W, H = max(40, W), max(40, H)
        margin = min(margin, W / 8, H / 8) if any(self.pad) else margin
        z = min((W - 2 * margin) / w, (H - 2 * margin) / h)
        self.zoom = max(0.02, min(64.0, z))
        cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
        self.pan = [l + W / 2 - cx * self.zoom, t + H / 2 - cy * self.zoom]
        self.update()
        self._view_moved()

    def fit_all(self) -> None:
        if self.doc is None:
            return
        box = None
        for a in self.doc["artboards"]:
            box = VG.union(box, (a["x"], a["y"], a["x"] + a["w"], a["y"] + a["h"]))
        import vector_svg as VS
        import vector_big as VBG
        box = VG.union(box, VBG.content_box(self.doc) if self.is_big() else VS.content_bbox(self.doc))
        self.fit_rect(box or (0, 0, 1000, 1000))

    def fit_artboard(self, i: int | None = None) -> None:
        if self.doc is None or not self.doc["artboards"]:
            return
        a = self.doc["artboards"][i if i is not None else max(0, self.current_artboard())]
        self.fit_rect((a["x"], a["y"], a["x"] + a["w"], a["y"] + a["h"]))

    def current_artboard(self) -> int:
        """La mesa elegida, la que tiene la selección o la que está en el centro de la vista."""
        if self.doc is None or not self.doc["artboards"]:
            return -1
        if 0 <= self.ab_sel < len(self.doc["artboards"]):
            return self.ab_sel
        box = VO.bbox_of(self.doc, self.sel) if self.sel else None
        cx, cy = ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2) if box else self.to_world(self.width() / 2,
                                                                                            self.height() / 2)
        best, bd = 0, float("inf")
        for k, a in enumerate(self.doc["artboards"]):
            dx = max(a["x"] - cx, 0, cx - a["x"] - a["w"])
            dy = max(a["y"] - cy, 0, cy - a["y"] - a["h"])
            d = math.hypot(dx, dy)
            if d < bd:
                best, bd = k, d
        return best

    # ------------------------------------------------------------------ selección
    def set_selection(self, ids, nodes: set | None = None) -> None:
        self.sel = list(dict.fromkeys(ids))
        self.nodesel = nodes if nodes is not None else {k for k in self.nodesel if k[0] in self.sel}
        if self.sel:
            lay = VM.layer_of(self.doc, self.sel[-1])
            if lay is not None:
                self.active_layer = lay["id"]
        self.update()
        self.selectionChanged.emit()

    def selected_nodes(self) -> list[dict]:
        return [n for n in (VM.find(self.doc, i)[0] for i in self.sel) if n is not None]

    def select_all(self) -> None:
        if self.doc is None:
            return
        ids = [c["id"] for lay in VM.layers(self.doc) if lay.get("visible", True) and not lay.get("locked")
               for c in lay["children"] if c.get("visible", True) and not c.get("locked")]
        self.set_selection(ids)
        if not ids:
            self.message.emit("No hay nada que elegir: el dibujo está vacío, o sus capas, ocultas o bloqueadas")

    def _picked(self) -> bool:
        """¿Hay algo elegido? Si no, lo dice: una orden nunca se queda callada."""
        if self.doc is not None and self.sel:
            return True
        self.message.emit(NEED_SEL)
        return False

    def _changed_by(self, label: str, fn):
        """(lo que devuelve fn, si el dibujo ha cambiado): un paso sin cambios no entra en el historial."""
        last = self.history.undo_stack[-1] if self.history.undo_stack else None
        out = self.do(label, fn)
        return out, bool(self.history.undo_stack) and self.history.undo_stack[-1] is not last

    def set_tool(self, tool: str) -> None:
        if tool == self.tool:
            return
        import vector_technical_tools as VTT
        if VTT.is_tech_tool(tool) and self.tech_layer() is None:
            self.message.emit(VTT.NOT_TECH)
            return
        self.settle()                    # cambiar de herramienta con el lápiz apoyado no pierde lo dibujado
        self.finish_pen()
        self.finish_text_edit()
        self.raster.cancel()
        self.tool = tool
        if tool != "direct":
            self.nodesel = set()
        if tool != "artboard":
            self.ab_sel = -1
        self.setCursor(self._tool_cursor())
        self.tech_tools().set_tool(tool)
        self.update()
        self.toolChanged.emit(tool)
        self.message.emit(HINTS.get(tool) or self.tech_tools().hint())

    def _tool_cursor(self) -> QCursor:
        return QCursor({"hand": Qt.OpenHandCursor, "zoom": Qt.CrossCursor, "pen": Qt.CrossCursor,
                        "pencil": Qt.CrossCursor, "brush": Qt.CrossCursor, "paint": Qt.CrossCursor,
                        "erase": Qt.CrossCursor,
                        "width": Qt.CrossCursor, "fill": Qt.PointingHandCursor,
                        "builder": Qt.CrossCursor, "perspective": Qt.SizeAllCursor, "rect": Qt.CrossCursor, "ellipse": Qt.CrossCursor,
                        "polygon": Qt.CrossCursor, "line": Qt.CrossCursor, "text": Qt.IBeamCursor,
                        "tec_line": Qt.CrossCursor, "tec_circle": Qt.CrossCursor, "tec_arc": Qt.CrossCursor,
                        "tec_ellipse": Qt.CrossCursor, "tec_spline": Qt.CrossCursor, "tec_point": Qt.CrossCursor,
                        "tec_trim": Qt.PointingHandCursor, "tec_extend": Qt.PointingHandCursor,
                        "tec_fillet": Qt.PointingHandCursor, "tec_split": Qt.CrossCursor,
                        "eyedropper": Qt.PointingHandCursor,
                        "gradient": Qt.CrossCursor}.get(self.tool, Qt.ArrowCursor))

    # ------------------------------------------------------------------ reglas, guías, cuadrícula e imán
    def view_opt(self, key: str):
        return VSN.view_opt(self.doc, key) if self.doc is not None else VM.VIEW_DEFAULT[key]

    def set_view_opt(self, key: str, value) -> None:
        """Lo que se ve y el imán: se guarda en el documento, fuera del historial."""
        if self.doc is None:
            return
        self.doc.setdefault("view", {})[key] = value
        self._cache = None
        self.update()
        self.viewOptionsChanged.emit()

    def snap_pt(self, wx: float, wy: float, exclude_ids=(), exclude_keys=frozenset(), t=None):
        """Punto con el imán (guías, mesas, nodos, cajas y cuadrícula). Marca lo que ha pegado."""
        if t is None:
            t = VSN.targets(self.doc, exclude_ids)
        x, y, self.guides, self.snap_mark = VSN.snap_point(t, wx, wy, SNAP_PX / self.zoom, exclude_keys)
        return x, y

    def rulers_fit(self) -> bool:
        """Las reglas se ven sin giro y con giros rectos (90°, 180°, −90°): los ejes del documento siguen alineados
        con los bordes de la pantalla. Con un giro libre no hay reglas (sus marcas no caerían en una línea)."""
        return abs(self.rotation / 90.0 - round(self.rotation / 90.0)) < 1e-6

    def _ruler_axes(self) -> tuple[str, str]:
        """(eje del documento que mide la regla de arriba, el que mide la de la izquierda)."""
        return ("y", "x") if round(self.rotation / 90.0) % 2 else ("x", "y")

    def _ruler_hit(self, sx: float, sy: float):
        if not self.view_opt("rulers") or not self.rulers_fit():
            return None
        top, left = sy < RULER, sx < RULER
        return "corner" if top and left else "top" if top else "left" if left else None

    def _guide_at(self, sx: float, sy: float) -> int | None:
        if not self.view_opt("guides") or self.view_opt("lock_guides"):
            return None
        best, bd = None, 5.0
        sx, sy = self.to_flat(sx, sy)
        for k, g in enumerate(self.doc.get("guides", [])):
            gs = self.flat_of(g["pos"], g["pos"])
            d = abs((sx if g["axis"] == "x" else sy) - (gs[0] if g["axis"] == "x" else gs[1]))
            if d <= bd:
                best, bd = k, d
        return best

    def add_guide(self, axis: str, pos: float) -> None:
        g = VM.guide(axis, pos)
        self.do("Guía", lambda tx: tx.set(self.doc, "guides", self.doc.get("guides", []) + [g]))

    def clear_guides(self) -> None:
        if self.doc.get("guides"):
            self.do("Borrar las guías", lambda tx: tx.set(self.doc, "guides", []))

    def guides_from_selection(self) -> None:
        """Guías en los bordes y el centro de lo elegido (o de la mesa, sin nada elegido)."""
        b = VO.bbox_of(self.doc, self.sel) if self.sel else None
        if b is None:
            a = self.doc["artboards"][self.current_artboard()] if self.doc["artboards"] else None
            if a is None:
                return
            b = (a["x"], a["y"], a["x"] + a["w"], a["y"] + a["h"])
        have = {(g["axis"], round(g["pos"], 6)) for g in self.doc.get("guides", [])}
        new = [VM.guide(ax, v) for ax, v in (("x", b[0]), ("x", (b[0] + b[2]) / 2), ("x", b[2]),
                                             ("y", b[1]), ("y", (b[1] + b[3]) / 2), ("y", b[3]))
               if (ax, round(v, 6)) not in have]
        if new:
            self.do("Guías", lambda tx: tx.set(self.doc, "guides", self.doc.get("guides", []) + new))

    def edit_guide(self, i: int) -> None:
        """Doble clic en una guía: su posición exacta (desde el cero de las reglas)."""
        from PySide6.QtWidgets import QInputDialog
        g = self.doc["guides"][i]
        o = self._origin()[0 if g["axis"] == "x" else 1]
        v, ok = QInputDialog.getDouble(self, "Guía", f"Posición {'X' if g['axis'] == 'x' else 'Y'} (px):",
                                       g["pos"] - o, -1e6, 1e6, 2)
        if ok:
            new = [dict(x, pos=float(v + o)) if x["id"] == g["id"] else x for x in self.doc["guides"]]
            self.do("Mover la guía", lambda tx: tx.set(self.doc, "guides", new))

    def tech_layer(self) -> dict | None:
        """La capa activa si es técnica (D-216): reglas en mm con su cero, cuadrícula de plano y la etiqueta."""
        import vector_technical as VTE
        return VTE.active_technical(self.doc, self.active_layer)

    def event(self, e):
        # con una herramienta técnica, las teclas de la medida (Tab, números, Intro, Esc) son del lienzo aunque la
        # ventana tenga un atajo con ellas (Tab pliega los paneles)
        if e.type() == QEvent.ShortcutOverride and self.tool.startswith("tec_") \
                and self.tech_tools().wants_key(e):
            e.accept()
            return True
        return super().event(e)

    def focusNextPrevChild(self, nxt: bool) -> bool:
        """Con una herramienta técnica, Tab pasa a la casilla siguiente de la medida (no a otro control)."""
        if self.tool.startswith("tec_"):
            return False
        return super().focusNextPrevChild(nxt)

    def tech_tools(self):
        """Las herramientas de la capa técnica (vector_technical_tools), creadas la primera vez."""
        t = getattr(self, "_tech_tools", None)
        if t is None:
            import vector_technical_tools as VTT
            t = self._tech_tools = VTT.TechTools(self)
        return t

    def tech_origin(self) -> tuple[float, float] | None:
        lay = self.tech_layer()
        if lay is None:
            return None
        o = (lay.get("sketch_meta") or {}).get("origin") or (0.0, 0.0)
        return float(o[0]), float(o[1])

    def _origin(self) -> tuple[float, float]:
        """Cero de las reglas: la esquina de la mesa actual."""
        if self.doc and self.doc["artboards"]:
            a = self.doc["artboards"][self.current_artboard()]
            return a["x"], a["y"]
        return 0.0, 0.0

    # ------------------------------------------------------------------ transacciones
    def begin(self, label: str, merge: str = ""):
        return self.history.begin(label, merge)

    def commit(self, tx) -> None:
        tx.commit()
        self.touch()

    def do(self, label: str, fn, merge: str = ""):
        """Hace fn(tx) como un paso del historial."""
        if self.doc is None:
            return None
        tx = self.begin(label, merge)
        try:
            out = fn(tx)
        except Exception:
            tx.cancel()
            self.touch()
            raise
        self.commit(tx)
        return out

    # ------------------------------------------------------------------ acciones (menús, atajos y paneles)
    def delete_selection(self) -> None:
        if self.tool == "direct" and self.nodesel:
            return self.delete_nodes()
        if self.tool == "artboard" and 0 <= self.ab_sel < len(self.doc["artboards"]):
            if len(self.doc["artboards"]) > 1:
                ab = self.doc["artboards"][self.ab_sel]
                self.do("Quitar la mesa", lambda tx: tx.remove(self.doc["artboards"], ab))
                self.ab_sel = -1
            else:
                self.message.emit("Es la única mesa: un dibujo tiene al menos una")
            return
        if self._picked():
            self.do("Borrar", lambda tx: VO.delete(tx, self.doc, self.sel))
            self.set_selection([])

    def duplicate(self) -> None:
        if self._picked():
            ids = self.do("Duplicar", lambda tx: VO.duplicate(tx, self.doc, self.sel, 10, 10))
            self.set_selection(ids or [])

    def group(self) -> None:
        if self._picked():
            gid = self.do("Agrupar", lambda tx: VO.group(tx, self.doc, self.sel))
            if gid:
                self.set_selection([gid])

    def ungroup(self) -> None:
        if self._picked():
            ids, did = self._changed_by("Desagrupar", lambda tx: VO.ungroup(tx, self.doc, self.sel))
            self.set_selection(ids or [])
            if not did:
                self.message.emit("Lo elegido no es un grupo: no hay nada que desagrupar")

    def reorder(self, how: str) -> None:
        if self._picked():
            _r, did = self._changed_by("Orden", lambda tx: VO.reorder(tx, self.doc, self.sel, how))
            if not did:
                self.message.emit("Ya está delante de todo" if how in ("front", "forward") else "Ya está detrás de todo")

    def align(self, mode: str) -> None:
        if not self._picked():
            return
        ab = None
        if self.align_to == "artboard" or len(VO.top_level(self.doc, self.sel)) == 1:
            k = self.current_artboard()
            ab = self.doc["artboards"][k] if k >= 0 else None
        to = "artboard" if ab is not None and (self.align_to == "artboard"
                                               or len(VO.top_level(self.doc, self.sel)) == 1) else self.align_to
        _r, did = self._changed_by("Alinear", lambda tx: VO.align(tx, self.doc, self.sel, mode, to, ab))
        if not did:
            self.message.emit("Ya está alineado así")

    def distribute(self, axis: str, mode: str = "spacing") -> None:
        if len(self.sel) >= 3:
            _r, did = self._changed_by("Distribuir", lambda tx: VO.distribute(tx, self.doc, self.sel, axis, mode))
            if not did:
                self.message.emit("Ya hay el mismo hueco entre ellos")
        else:
            self.message.emit("Para distribuir hacen falta al menos tres objetos")

    def nudge(self, dx: float, dy: float) -> None:
        if self.tool == "direct" and self.nodesel:
            self._move_nodes_by(dx, dy, "Mover nodos", merge="nudge")
        elif self.sel:
            self.do("Mover", lambda tx: VO.transform_world(tx, self.doc, self.sel, VG.translate(dx, dy)),
                    merge="nudge")

    def convert_to_path(self) -> None:
        def fn(tx):
            for n in VO.leaves(self.doc, self.sel):
                VO.convert_to_path(tx, n)
        if self._picked():
            _r, did = self._changed_by("Convertir en trazado", fn)
            if not did:
                self.message.emit("Lo elegido ya es un trazado")

    def boolean(self, op: str) -> None:
        import vector_bool as VB
        if len(VO.top_level(self.doc, self.sel)) < 2:
            self.message.emit("El Buscatrazos necesita al menos dos objetos")
            return
        nid = self.do(VB.OPS[op], lambda tx: VB.apply(tx, self.doc, self.sel, op))
        self.set_selection([nid] if nid else [])
        if not nid:
            self.message.emit("No queda nada: los objetos no tienen área en común")

    def make_compound(self) -> None:
        if not self._picked():
            return
        nid = self.do("Trazado compuesto", lambda tx: VO.make_compound(tx, self.doc, self.sel))
        if nid:
            self.set_selection([nid])
        else:
            self.message.emit("Para un trazado compuesto hacen falta al menos dos formas")

    def release_compound(self) -> None:
        if self._picked():
            ids, did = self._changed_by("Liberar trazado compuesto",
                                        lambda tx: VO.release_compound(tx, self.doc, self.sel))
            self.set_selection(ids or [])
            if not did:
                self.message.emit("Lo elegido no es un trazado compuesto: no hay nada que liberar")

    # ------------------------------------------------------------------ texto
    def new_text(self, wx: float, wy: float) -> None:
        st = copy.deepcopy(self.current_style)
        if not st.get("fill") and not st.get("stroke"):
            st["fill"] = "#05070F"
        lx, ly = VG.apply(self._layer_inv(), wx, wy)
        node = VM.text("Texto", lx, ly, st, **self.text_defaults)
        self.do("Texto", lambda tx: VO.add_node(tx, self.doc, node, self.active_layer))
        self.start_text_edit(node["id"], select_all=True)

    def start_text_edit(self, nid: str, select_all: bool = False) -> None:
        self.finish_text_edit()
        n, _, _ = VM.find(self.doc, nid)
        if n is None or n.get("type") != "text":
            return
        self.edit_id = nid
        self.set_selection([nid])
        ed = _TextEditor(self)
        ed.setPlainText(n.get("text", ""))
        if select_all:
            ed.selectAll()
        else:
            ed.moveCursor(ed.textCursor().End)
        ed.textChanged.connect(self._text_typed)
        self.editor = ed
        self._place_editor()
        ed.show()
        ed.setFocus()
        self.message.emit("Escribe el texto · Intro: otra línea · Esc o clic fuera: terminar")

    def _place_editor(self) -> None:
        if not self.editor or not self.edit_id:
            return
        b = VG.world_bbox(self.doc, self.edit_id)
        n, _, _ = VM.find(self.doc, self.edit_id)
        if b is None and n is not None:
            P = VG.mul(VG.parent_matrix(self.doc, n["id"]), n.get("transform", VM.IDENTITY))
            x, y = VG.apply(P, n["x"], n["y"])
            b = (x, y, x, y)
        if b is None:
            return
        x0, _ = self.to_screen(b[0], b[1])
        _, y1 = self.to_screen(b[2], b[3])
        w, h = 300, 96
        x = max(6, min(self.width() - w - 6, round(x0)))
        y = round(y1 + 10)
        if y + h > self.height() - 6:
            _, y0 = self.to_screen(b[0], b[1])
            y = max(6, round(y0 - h - 10))
        self.editor.setGeometry(x, y, w, h)

    def _text_typed(self) -> None:
        n, _, _ = VM.find(self.doc, self.edit_id) if self.edit_id else (None, None, -1)
        if n is None or self.editor is None:
            return
        txt = self.editor.toPlainText()
        vals = {"text": txt}
        if n.get("name") == VM.text_name(n):  # el nombre sigue al texto mientras no lo cambies a mano
            vals["name"] = VM.text_name({"text": txt})
        self.do("Escribir", lambda tx: tx.update(n, vals), merge="text-" + n["id"])
        self._place_editor()

    def finish_text_edit(self) -> None:
        ed = self.editor
        if ed is None:
            return
        ed._closing = True
        self.editor = None
        nid, self.edit_id = self.edit_id, None
        ed.hide()
        ed.deleteLater()
        n, par, _ = VM.find(self.doc, nid) if (self.doc and nid) else (None, None, -1)
        if n is not None and not (n.get("text") or "").strip():
            self.do("Quitar el texto vacío", lambda tx: tx.remove(par["children"], n))
            self.set_selection([])
        self.setFocus()
        self.message.emit(HINTS.get(self.tool, ""))

    def copy_selection(self, cut: bool = False) -> None:
        if not self._picked():
            return
        items = []
        for i in VO.paint_order(self.doc, VO.top_level(self.doc, self.sel)):
            n, _, _ = VM.find(self.doc, i)
            c = copy.deepcopy(n)
            c["transform"] = VG.mul(VG.parent_matrix(self.doc, i), n.get("transform", VM.IDENTITY))
            items.append(c)
        md = QMimeData()
        md.setData(CLIP_MIME, json.dumps({"nodes": items}).encode("utf-8"))
        import vector_svg as VS
        tmp = VM.new_document()
        tmp["root"]["children"] = [VM.group(copy.deepcopy(items), layer=True)]
        md.setData("image/svg+xml", VS.to_svg(tmp, None).encode("utf-8"))
        QGuiApplication.clipboard().setMimeData(md)
        if cut:
            self.delete_selection()

    def paste(self, in_place: bool = False) -> None:
        md = QGuiApplication.clipboard().mimeData()
        nodes = []
        if md.hasFormat(CLIP_MIME):
            try:
                nodes = json.loads(bytes(md.data(CLIP_MIME)).decode("utf-8"))["nodes"]
            except (ValueError, KeyError):
                nodes = []
        elif md.hasFormat("image/svg+xml") or (md.hasText() and md.text().lstrip().startswith("<svg")):
            import vector_svg as VS
            raw = bytes(md.data("image/svg+xml")) if md.hasFormat("image/svg+xml") else md.text().encode()
            try:
                g, _rep = VS.parse_svg(raw, untrusted=True)  # del portapapeles: de cualquier programa
                nodes = [g]
            except (ValueError, SyntaxError) as e:
                self.message.emit(f"No se pudo pegar el SVG: {claro(e)}")
                return
        if not nodes:
            self.message.emit("No hay ningún dibujo copiado que pegar")
            return
        lay, _, _ = VM.find(self.doc, self.active_layer)
        Li = VG.inv(lay.get("transform", VM.IDENTITY))
        fresh = []
        for n in nodes:
            c = VM.clone(n)
            c["transform"] = VG.mul(Li, c.get("transform", VM.IDENTITY))
            fresh.append(c)

        def fn(tx):
            for c in fresh:
                VO.add_node(tx, self.doc, c, self.active_layer)
            if not in_place:
                box = VO.bbox_of(self.doc, [c["id"] for c in fresh])
                if box:
                    cx, cy = self.to_world(self.width() / 2, self.height() / 2)
                    vis = self.world_extent()
                    inside = vis[0] <= box[0] and box[2] <= vis[2] and vis[1] <= box[1] and box[3] <= vis[3]
                    if not inside:
                        VO.transform_world(tx, self.doc, [c["id"] for c in fresh],
                                           VG.translate(cx - (box[0] + box[2]) / 2, cy - (box[1] + box[3]) / 2))
                    else:
                        VO.transform_world(tx, self.doc, [c["id"] for c in fresh], VG.translate(10, 10))
        self.do("Pegar", fn)
        self.set_selection([c["id"] for c in fresh])

    def add_nodes(self, nodes: list[dict], label: str = "Añadir") -> None:
        def fn(tx):
            for n in nodes:
                VO.add_node(tx, self.doc, n, self.active_layer)
        self.do(label, fn)
        self.set_selection([n["id"] for n in nodes])

    def apply_style_to_selection(self, key: str, value, merge: str = "") -> None:
        self.current_style[key] = copy.deepcopy(value)
        if self.sel:
            self.do("Apariencia", lambda tx: VO.set_style(tx, self.doc, self.sel, key, value), merge=merge)

    # ------------------------------------------------------------------ pintar
    def theme_changed(self) -> None:
        """El fondo de alrededor de las mesas va dentro de la imagen guardada: se vuelve a pintar."""
        self._cache = self._live = self._job = None

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(CANVAS_BG))
        if self.doc is None:
            p.end()
            return
        grid = self.doc.get("grid") or VM.GRID_DEFAULT
        import references_calco as RCA        # el calco: debajo del dibujo, fuera del documento (no se exporta)
        calco = (self.doc.get("view") or {}).get("calco")
        import vector_weave_ui as VWVU
        stale = VWVU.stale(self)
        key = (self._doc_rev, self.zoom, tuple(self.pan), self.rotation, self.width(), self.height(), bool(self.view_opt("grid")),
               grid["size"], grid["every"], grid.get("kind"), grid.get("angle"), RCA.key(calco), self.tech_origin(), str(stale))
        live = False
        if self.raster.paint_live(p):  # pintando píxeles: debajo + el nodo + encima, sin rehacer la caché
            pass
        elif self.drag and stale is None and self._paint_dragging(p, key[1:]):   # arrastrando en un dibujo grande: solo se rehace lo que se mueve
            if self.is_big():
                self._cache_key = None                   # se queda para enseñarla mientras se pinta la nueva
            else:
                self._cache = None
            live = True
        elif self.is_big() and (self._cache is None or self._cache_key != key):
            live = self._paint_in_turns(p, key, calco, stale)
        elif self._cache is None or self._cache_key != key:
            dpr = self.devicePixelRatioF()
            pm = QPixmap(round(self.width() * dpr), round(self.height() * dpr))
            pm.setDevicePixelRatio(dpr)
            pm.fill(QColor(CANVAS_BG))
            q = QPainter(pm)
            q.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
            self._paint_artboards(q)
            if self.view_opt("grid"):
                self._paint_grid(q)
            q.setTransform(VR.qtransform(self.view()))
            RCA.paint(q, calco)
            VR.paint_document(q, self.doc, stale, screen=True)   # tinta azul de la capa técnica: solo aquí
            q.end()
            self._cache, self._cache_key = pm, key
        if not self.raster.active and not live:
            p.drawPixmap(0, 0, self._cache)
        p.setRenderHint(QPainter.Antialiasing)
        self._paint_artboard_labels(p)
        if self.view_opt("guides"):
            self._paint_guides(p)
        VSYU.paint_axes(self, p)
        self._paint_perspective(p)
        self._paint_overlays(p)
        if self.doc is not None and _has_technical(self.doc):
            import vector_technical_tools as VTT
            VTT.paint_points(self, p)
        if self.tool.startswith("tec_"):
            self.tech_tools().paint(p)
        if self.view_opt("rulers") and self.rulers_fit():  # con un giro que no es recto no hay reglas
            self._paint_rulers(p)
        self._paint_tech_badge(p)
        p.end()

    def _paint_base(self, q: QPainter, calco) -> None:
        import references_calco as RCA
        self._paint_artboards(q)
        if self.view_opt("grid"):
            self._paint_grid(q)
        q.setTransform(VR.qtransform(self.view()))
        RCA.paint(q, calco)

    def _new_pixmap(self, color) -> QPixmap:
        dpr = self.devicePixelRatioF()
        pm = QPixmap(round(self.width() * dpr), round(self.height() * dpr))
        pm.setDevicePixelRatio(dpr)
        pm.fill(QColor(color))
        return pm

    def _paint_in_turns(self, p: QPainter, key, calco, stale) -> bool:
        """Con miles de objetos: la imagen nueva se pinta a ratos y mientras se ve lo último que había, movido con la vista. True = ya
        está dibujado lo provisional; False = `_cache` es la buena."""
        import vector_big as VBG
        V = VR.qtransform(self.view())
        if self._job is None or self._job.key != key:
            self._job = VBG.Paint(key, self.doc, self._new_pixmap(CANVAS_BG), V, lambda q: self._paint_base(q, calco), stale)
            self._job_timer.start(60 if self._cache is not None else 0)      # con la rueda llegan varias vistas seguidas: se espera a la última
        if self._live and self._live[1] and len(self._live) > 2 and self._live[0][0] == key[1:]:       # recién soltado: lo quieto y lo que se movió
            self._paint_live_parts(p)
        elif self._cache is not None and self._shown and self._shown[0] is self.doc:
            old, ok = self._shown[1].inverted()
            p.save()
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            p.setTransform(old * V, True)
            p.drawPixmap(0, 0, self._cache)
            p.restore()
        else:
            p.drawPixmap(0, 0, self._job.pm)
        return True

    def _paint_turn(self) -> None:
        j = self._job
        if j is None or self.doc is not j.doc or j.key[0] != self._doc_rev:      # ha cambiado: el repintado que ya viene empieza otra
            self._job = None
            self.update()
            return
        first = self._cache is None or not self._shown or self._shown[0] is not self.doc
        if j.run():
            self._cache, self._cache_key, self._job, self._live = j.pm, j.key, None, None
            self._shown = (self.doc, j.view)
            self.update()
            return
        if first:
            self.update()                                # al abrir se ve cómo va saliendo
        self._job_timer.start(1)

    def finish_painting(self) -> None:
        """Acaba de una vez lo que se esté pintando a ratos (capturas y pruebas)."""
        self.grab()
        while self._job is not None:
            self._job_timer.stop()
            self._paint_turn()
            self.grab()

    def _paint_live_parts(self, p: QPainter) -> None:
        p.drawPixmap(0, 0, self._live[1][0])
        p.save()
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        p.setTransform(VR.qtransform(self.view()))
        VR.paint_document(p, self.doc, self._live[2], screen=True)
        p.restore()
        p.drawPixmap(0, 0, self._live[1][1])

    def _paint_dragging(self, p: QPainter, view_key: tuple) -> bool:
        """Con muchos objetos: lo de debajo y lo de encima de lo que se arrastra, en dos imágenes; en cada paso solo se pinta lo de
        en medio. False = pintar todo como siempre (dibujo pequeño, o algo que no se puede partir en dos sin que cambie)."""
        if self.drag.get("mode") not in LIVE_DRAGS or not self.sel:
            return False
        import vector_paint_tool as VPAT
        if self.is_big():
            return self._paint_dragging_big(p, view_key)
        order = VPAT.leaf_order(self.doc)
        if len(order) < LIVE_FROM:
            return False
        mine = {x["id"] for i in self.sel for x, _, _ in VM.walk(VM.find(self.doc, i)[0] or {"id": i})}
        idx = [k for k, i in enumerate(order) if i in mine]
        if not idx:
            return False
        before, after = set(order[:idx[0]]), set(order[idx[-1] + 1:])
        key = (view_key, id(self.drag), len(order), idx[0], idx[-1])
        if self._live is None or self._live[0] != key:
            parts = None
            if (len(before) + len(after)) * 2 > len(order) and _can_split(self.doc["root"], before, after):
                rest = set(order[idx[0]:idx[-1] + 1])
                parts = (self._layer_pixmap(after | rest, True), self._layer_pixmap(before | rest, False))
            self._live = (key, parts)
        if self._live[1] is None:
            return False
        p.drawPixmap(0, 0, self._live[1][0])
        p.save()
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        p.setTransform(VR.qtransform(self.view()))
        VR.paint_document(p, self.doc, before | after, screen=True)
        p.restore()
        p.drawPixmap(0, 0, self._live[1][1])
        return True

    def _paint_dragging_big(self, p: QPainter, view_key: tuple) -> bool:
        """Lo mismo con miles de objetos: lo quieto se pinta a ratos; hasta que está, se ve la imagen de antes con lo que se mueve encima.
        En `_live`, además: lo que no se mueve y las dos imágenes a medias."""
        import references_calco as RCA
        import vector_big as VBG
        key = (view_key, id(self.drag), "big")
        if self._live is None or self._live[0] != key:
            import vector_paint_tool as VPAT
            order = VPAT.leaf_order(self.doc)
            mine = {x["id"] for i in self.sel for x in VM.flat(VM.find(self.doc, i)[0] or {"id": i})}
            idx = [k for k, i in enumerate(order) if i in mine]
            jobs, still = None, set()
            if idx:
                before, after = set(order[:idx[0]]), set(order[idx[-1] + 1:])
                rest = set(order[idx[0]:idx[-1] + 1])
                still = before | after
                if len(still) * 2 > len(order) and _can_split(self.doc["root"], before, after):
                    V = VR.qtransform(self.view())
                    calco = (self.doc.get("view") or {}).get("calco")
                    jobs = [VBG.Paint(key, self.doc, self._new_pixmap(CANVAS_BG), V, lambda q: self._paint_base(q, calco), after | rest),
                            VBG.Paint(key, self.doc, self._new_pixmap(Qt.transparent), V, None, before | rest)]
            self._live = (key, None, still, jobs)
            self._job = None
        key, parts, still, jobs = self._live
        if not still or jobs is None and self._cache is None:
            return False
        if parts is None:
            if jobs is not None and all(j.run(VBG.TURN / 2) for j in jobs):
                self._live = (key, (jobs[0].pm, jobs[1].pm), still, jobs)
            else:
                if jobs is not None:                     # si no se puede partir (recortes, fusiones), lo que se mueve va encima hasta soltarlo
                    QTimer.singleShot(1, self, self.update)
                if self._cache is not None and self._shown and self._shown[0] is self.doc and self._shown[1] == VR.qtransform(self.view()):
                    p.drawPixmap(0, 0, self._cache)
                elif jobs is not None:
                    p.drawPixmap(0, 0, jobs[0].pm)
                else:
                    return False
                p.save()
                p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
                p.setTransform(VR.qtransform(self.view()))
                VR.paint_document(p, self.doc, still, screen=True)
                p.restore()
                return True
        self._paint_live_parts(p)
        return True

    def _layer_pixmap(self, skip: set, base: bool) -> QPixmap:
        import references_calco as RCA
        dpr = self.devicePixelRatioF()
        pm = QPixmap(round(self.width() * dpr), round(self.height() * dpr))
        pm.setDevicePixelRatio(dpr)
        pm.fill(QColor(CANVAS_BG) if base else Qt.transparent)
        q = QPainter(pm)
        q.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        if base:
            self._paint_artboards(q)
            if self.view_opt("grid"):
                self._paint_grid(q)
        q.setTransform(VR.qtransform(self.view()))
        if base:
            RCA.paint(q, (self.doc.get("view") or {}).get("calco"))
        VR.paint_document(q, self.doc, skip, screen=True)
        q.end()
        return pm

    def _paint_grid(self, p: QPainter) -> None:
        """Cuadrícula sobre las mesas: celdas finas y una línea marcada cada «every» celdas. Si las celdas se ven
        muy pequeñas, solo las marcadas."""
        grid = self.doc.get("grid") or VM.GRID_DEFAULT
        size, every = grid["size"], max(1, int(grid["every"]))
        off = {"x": 0.0, "y": 0.0}
        tech = self.tech_origin()
        if tech is not None:              # cuadrícula de plano: 1 mm y una marcada cada 10 mm, desde su cero
            import vector_technical as VTE
            size, every = VTE.PX_PER_MM, 10
            off = {"x": tech[0], "y": tech[1]}
        elif grid.get("kind") == "iso":
            return self._paint_iso_grid(p, grid)
        fx0, fy0, fx1, fy1 = self._flat_extent()
        x0, y0 = (fx0 - self.pan[0]) / self.zoom, (fy0 - self.pan[1]) / self.zoom
        x1, y1 = (fx1 - self.pan[0]) / self.zoom, (fy1 - self.pan[1]) / self.zoom
        minor = QPen(QColor(120, 140, 170, 60), 0)
        major = QPen(QColor(120, 140, 170, 130), 0)
        step = size
        if size * self.zoom < 5:
            step = size * every
            if step * self.zoom < 5:
                return
        p.save()
        p.setRenderHint(QPainter.Antialiasing, False)
        self._flat_painter(p)
        self._clip_artboards(p)
        for axis, a0, a1 in (("x", x0, x1), ("y", y0, y1)):
            o = off[axis]
            k = math.floor((a0 - o) / step)
            while o + k * step <= a1:
                rel = k * step
                v = o + rel
                is_major = abs(rel / (size * every) - round(rel / (size * every))) < 1e-6
                p.setPen(major if is_major else minor)
                if axis == "x":
                    sx = round(self.flat_of(v, 0)[0]) + 0.5
                    p.drawLine(QPointF(sx, fy0), QPointF(sx, fy1))
                else:
                    sy = round(self.flat_of(0, v)[1]) + 0.5
                    p.drawLine(QPointF(fx0, sy), QPointF(fx1, sy))
                k += 1
        p.restore()

    def _clip_artboards(self, p: QPainter) -> None:
        clip = QPainterPath()  # solo dentro de las mesas (sin mesas, en todo el lienzo)
        for a in self.doc.get("artboards", []):
            sx0, sy0 = self.flat_of(a["x"], a["y"])
            sx1, sy1 = self.flat_of(a["x"] + a["w"], a["y"] + a["h"])
            clip.addRect(QRectF(QPointF(sx0, sy0), QPointF(sx1, sy1)).normalized())
        if not clip.isEmpty():
            p.setClipPath(clip)

    def _paint_iso_grid(self, p: QPainter, grid: dict) -> None:
        """Verticales y las dos familias inclinadas; si se ven muy juntas, solo las marcadas."""
        k = 1 if min(VGR.iso(grid)) * self.zoom >= 5 else grid["every"]
        if min(VGR.iso(grid)) * k * self.zoom < 5:
            return
        f = self._flat_extent()
        box = [(f[i] - self.pan[i % 2]) / self.zoom for i in range(4)]
        p.save()
        self._flat_painter(p)
        self._clip_artboards(p)
        minor, major = QPen(QColor(120, 140, 170, 60), 1), QPen(QColor(120, 140, 170, 130), 1)
        for x0, y0, x1, y1, big in VGR.lines(grid, box, k):
            p.setPen(major if big else minor)
            p.drawLine(QPointF(*self.flat_of(x0, y0)), QPointF(*self.flat_of(x1, y1)))
        p.restore()

    def _paint_guides(self, p: QPainter) -> None:
        drag = self.drag or {}
        p.save()
        p.setRenderHint(QPainter.Antialiasing, False)
        self._flat_painter(p)
        fx0, fy0, fx1, fy1 = self._flat_extent()
        for k, g in enumerate(self.doc.get("guides", [])):
            active = drag.get("mode") == "guide" and drag.get("gid") == g["id"]
            col = QColor(T.ACCENT_HOVER) if active else GUIDE_COLOR
            col.setAlpha(255 if active else 230)
            p.setPen(QPen(col, 1))
            if g["axis"] == "x":
                sx = round(self.flat_of(g["pos"], 0)[0]) + 0.5
                p.drawLine(QPointF(sx, fy0), QPointF(sx, fy1))
            else:
                sy = round(self.flat_of(0, g["pos"])[1]) + 0.5
                p.drawLine(QPointF(fx0, sy), QPointF(fx1, sy))
        p.restore()

    def _ruler_ticks(self, axis: str, dim: int, origin: float, sub: float, parts: int, length: float):
        """Marcas de una regla: (valor desde el cero, posición en pantalla, principal, media) del eje `axis` del
        documento a lo largo de la coordenada `dim` de la pantalla (0 = x arriba, 1 = y a la izquierda). Con la
        vista girada 180° o 90° el valor puede bajar hacia la derecha o hacia abajo."""
        k = 0 if axis == "x" else 1
        a = self.to_world(*((RULER, 0) if dim == 0 else (0, RULER)))[k]
        b = self.to_world(*((length, 0) if dim == 0 else (0, length)))[k]
        lo, hi = min(a, b), max(a, b)
        n = math.floor((lo - origin) / sub)
        while origin + n * sub <= hi:
            v = n * sub
            pt = (origin + v, 0.0) if axis == "x" else (0.0, origin + v)
            s = round(self.to_screen(*pt)[dim]) + 0.5
            if s >= RULER:
                yield v, s, n % parts == 0, parts % 2 == 0 and n % (parts // 2) == 0
            n += 1

    def _paint_rulers(self, p: QPainter) -> None:
        p.save()
        p.setRenderHint(QPainter.Antialiasing, False)
        bg, line, txt = QColor(RULER_BG), QColor(T.EDGE), QColor(T.MUTED)
        W, H = self.width(), self.height()
        p.fillRect(QRectF(0, 0, W, RULER), bg)
        p.fillRect(QRectF(0, 0, RULER, H), bg)
        f = p.font()
        f.setPointSizeF(7.0)
        p.setFont(f)
        origin = dict(zip("xy", self._origin()))
        step, parts = VSN.ruler_steps(self.zoom)
        label = lambda axis, v: VSN.fmt(v, step)  # noqa: E731
        tech = self.tech_origin()
        if tech is not None:          # capa técnica: mm desde su cero, con la y hacia arriba (como en un plano)
            import vector_technical as VTE
            origin = {"x": tech[0], "y": tech[1]}
            step_mm, parts = VSN.ruler_steps(self.zoom * VTE.PX_PER_MM)
            step = step_mm * VTE.PX_PER_MM
            label = lambda axis, v: VSN.fmt((v if axis == "x" else -v) / VTE.PX_PER_MM, step_mm)  # noqa: E731
        sub = step / parts
        top_ax, left_ax = self._ruler_axes()
        # arriba
        for v, sx, major, half in self._ruler_ticks(top_ax, 0, origin[top_ax], sub, parts, W):
            h = RULER - 1 if major else (7 if half else 4)
            p.setPen(QPen(txt if major else line, 1))
            p.drawLine(QPointF(sx, RULER - h), QPointF(sx, RULER))
            if major:
                p.setPen(txt)
                p.drawText(QPointF(sx + 3, 9), label(top_ax, v))
        # izquierda (números girados)
        for v, sy, major, half in self._ruler_ticks(left_ax, 1, origin[left_ax], sub, parts, H):
            w = RULER - 1 if major else (7 if half else 4)
            p.setPen(QPen(txt if major else line, 1))
            p.drawLine(QPointF(RULER - w, sy), QPointF(RULER, sy))
            if major:
                p.save()
                p.translate(9, sy + 3)
                p.rotate(-90)
                p.setPen(txt)
                p.drawText(QPointF(-p.fontMetrics().horizontalAdvance(label(left_ax, v)) - 3, 0),
                           label(left_ax, v))
                p.restore()
        # bordes, esquina y dónde está el ratón
        p.setPen(QPen(line, 1))
        p.drawLine(QPointF(0, RULER - 0.5), QPointF(W, RULER - 0.5))
        p.drawLine(QPointF(RULER - 0.5, 0), QPointF(RULER - 0.5, H))
        p.fillRect(QRectF(0, 0, RULER, RULER), bg)
        mx, my = self.to_screen(*self.mouse_world)
        p.setPen(QPen(QColor(ACTIVE), 1))
        if mx >= RULER:
            p.drawLine(QPointF(mx, 0), QPointF(mx, RULER))
        if my >= RULER:
            p.drawLine(QPointF(0, my), QPointF(RULER, my))
        p.restore()

    def _paint_tech_badge(self, p: QPainter) -> None:
        """Arriba a la derecha, con una capa técnica activa: «Capa técnica · mm · 1:1» en azul."""
        if self.tech_layer() is None:
            return
        import vector_technical as VTE
        text = VTE.badge_text()
        p.save()
        f = p.font()
        f.setPointSizeF(8.5)
        f.setBold(True)
        p.setFont(f)
        w = p.fontMetrics().horizontalAdvance(text) + 20
        top = (RULER if self.view_opt("rulers") else 0) + 8
        r = QRectF(self.width() - self.pad[2] - w - 10, top, w, 22)
        blue = QColor(VTE.screen_ink())
        fill = QColor(blue)
        fill.setAlpha(36)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(blue, 1))
        p.setBrush(fill)
        p.drawRoundedRect(r, 6, 6)
        p.setPen(blue)
        p.drawText(r, Qt.AlignCenter, text)
        p.restore()

    def _ab_screen(self, a) -> QRectF:
        """La mesa en el plano (sin girar): pintar con `_flat_painter`, comparar con `to_flat`."""
        x0, y0 = self.flat_of(a["x"], a["y"])
        return QRectF(x0, y0, a["w"] * self.zoom, a["h"] * self.zoom)

    def _paint_artboards(self, p: QPainter) -> None:
        p.save()
        self._flat_painter(p)
        try:
            self._paint_artboards_flat(p)
        finally:
            p.restore()

    def _paint_artboards_flat(self, p: QPainter) -> None:
        for a in self.doc["artboards"]:
            r = self._ab_screen(a)
            p.fillRect(r.translated(0, 2).adjusted(-1, -1, 1, 1), QColor(0, 0, 0, 90))
            bg = a.get("bg")
            if not bg or (len(bg) == 9 and bg.endswith("00")):
                self._checker(p, r)
            else:
                if len(bg) == 9:
                    self._checker(p, r)
                p.fillRect(r, VR.qcolor(bg))

    def _checker(self, p: QPainter, r: QRectF) -> None:
        tile = QPixmap(16, 16)
        tile.fill(QColor("#ffffff"))
        t = QPainter(tile)
        t.fillRect(0, 0, 8, 8, QColor("#e6e6e6"))
        t.fillRect(8, 8, 8, 8, QColor("#e6e6e6"))
        t.end()
        p.fillRect(r, QBrush(tile))

    def _paint_artboard_labels(self, p: QPainter) -> None:
        p.save()
        self._flat_painter(p)
        try:
            self._paint_artboard_labels_flat(p)
        finally:
            p.restore()

    def _paint_artboard_labels_flat(self, p: QPainter) -> None:
        f = QFont(p.font())
        f.setPointSizeF(8)
        p.setFont(f)
        for k, a in enumerate(self.doc["artboards"]):
            r = self._ab_screen(a)
            sel = k == self.ab_sel or (self.tool == "artboard" and k == self.current_artboard() and self.ab_sel < 0)
            p.setPen(QColor(ACTIVE if k == self.ab_sel else T.MUTED))
            p.drawText(QPointF(r.left(), r.top() - 6), f"{a['name']}")
            if self.tool == "artboard":
                p.setPen(QPen(QColor(ACTIVE if sel else "#5b6275"), 1, Qt.SolidLine if sel else Qt.DashLine))
                p.setBrush(Qt.NoBrush)
                p.drawRect(r)
                if k == self.ab_sel:
                    self._paint_handles(p, [r.topLeft(), r.topRight(), r.bottomRight(), r.bottomLeft()], True)

    def _world_qpath(self, nid: str) -> QPainterPath:
        n, _, _ = VM.find(self.doc, nid)
        if n is None:
            return QPainterPath()
        W = VG.mul(self.view(), VG.parent_matrix(self.doc, nid))
        return VR.qtransform(W).map(self._node_outline(n))

    def _node_outline(self, n: dict, m=None) -> QPainterPath:
        m = VG.mul(m or VM.IDENTITY, n.get("transform", VM.IDENTITY))
        if n.get("type") == "group":
            out = QPainterPath()
            for c in n.get("children", ()):
                if c.get("visible", True) and not c.get("weave_patch"):
                    out.addPath(self._node_outline(c, m))
            return out
        return VR.qtransform(m).map(VR.node_qpath(n))

    def _frame(self):
        """Marco de la selección: (F, caja) en el mundo, o None."""
        if not self.sel:
            return None
        F, box = VG.selection_frame(VO.nodes_with_parent_matrix(self.doc, self.sel))
        return (F, box) if box else None

    def _frame_screen_pts(self, F, box) -> dict[str, QPointF]:
        x0, y0, x1, y1 = box
        xm, ym = (x0 + x1) / 2, (y0 + y1) / 2
        pts = {"nw": (x0, y0), "n": (xm, y0), "ne": (x1, y0), "e": (x1, ym), "se": (x1, y1), "s": (xm, y1),
               "sw": (x0, y1), "w": (x0, ym)}
        M = VG.mul(self.view(), F)
        return {k: QPointF(*VG.apply(M, *v)) for k, v in pts.items()}

    def _paint_handles(self, p: QPainter, pts, square=True) -> None:
        p.setPen(QPen(QColor(ACTIVE), 1))
        p.setBrush(QColor("#ffffff"))
        for q in pts:
            r = QRectF(q.x() - H_SIZE / 2, q.y() - H_SIZE / 2, H_SIZE, H_SIZE)
            p.drawRect(r) if square else p.drawEllipse(r)

    def _paint_overlays(self, p: QPainter) -> None:
        acc = QColor(ACTIVE)
        if self.sel:
            import vector_pattern_ui as VPTU
            VPTU.paint_source(self, p)
        self._paint_builder(p)
        self._paint_brush_preview(p)
        # objeto bajo el ratón
        if self.hover and self.hover not in self.sel and self.drag is None and self.tool in ("select", "direct",
                                                                                             "eyedropper"):
            p.setPen(QPen(acc, 1.5))
            p.setBrush(Qt.NoBrush)
            p.drawPath(self._world_qpath(self.hover))
        # selección
        if self.sel:
            p.setPen(QPen(QColor(ACTIVE), 1))
            p.setBrush(Qt.NoBrush)
            for i in self.sel:
                p.drawPath(self._world_qpath(i))
            if self.tool == "select":
                fr = self._frame()
                if fr:
                    pts = self._frame_screen_pts(*fr)
                    poly = QPolygonF([pts["nw"], pts["ne"], pts["se"], pts["sw"]])
                    p.setPen(QPen(acc, 1))
                    p.drawPolygon(poly)
                    if not (self.drag and self.drag.get("mode") in ("move", "marquee")):
                        self._paint_handles(p, [pts[h] for h in HANDLES])
            if self.tool == "direct":
                self._paint_nodes(p)
                import vector_warp_ui as VWPU
                import vector_weave_ui as VWVU
                VWPU.paint(self, p)
                if not self.drag:
                    VWVU.paint(self, p)
            if self.tool == "gradient":
                self._paint_gradient_handles(p)
        # guías de imán
        p.setPen(QPen(QColor("#00d1ff"), 1))
        for axis, v in self.guides:
            if axis == "x":
                sx, _ = self.to_screen(v, 0)
                p.drawLine(QPointF(sx, 0), QPointF(sx, self.height()))
            else:
                _, sy = self.to_screen(0, v)
                p.drawLine(QPointF(0, sy), QPointF(self.width(), sy))
        if self.snap_mark is not None and self.drag is not None:
            q = QPointF(*self.to_screen(*self.snap_mark))
            p.setPen(QPen(QColor("#00d1ff"), 1.5))
            p.setBrush(Qt.NoBrush)
            p.drawRect(QRectF(q.x() - 4, q.y() - 4, 8, 8))
        d = self.drag or {}
        if d.get("mode") in ("marquee", "nodemarquee", "zoombox"):
            r = QRectF(d["start_s"], d["cur_s"]).normalized()
            p.setPen(QPen(acc, 1, Qt.DashLine))
            p.setBrush(QColor(245, 13, 138, 25))
            p.drawRect(r)
        if d.get("mode") == "pencil" and len(d["pts"]) > 1:
            poly = QPolygonF([QPointF(*self.to_screen(*q)) for q in d["pts"]])

            def pencil():
                p.setPen(QPen(QColor(ACTIVE), 1.5))
                p.drawPolyline(poly)
            self._with_symmetry(p, pencil)
        if self.tool == "pen":
            self._with_symmetry(p, lambda: self._paint_pen_preview(p))

    # ------------------------------------------------------------------ herramienta Degradado
    def _grad_leaves(self) -> list[dict]:
        return [n for n in VO.leaves(self.doc, self.sel) if n.get("type") not in ("group", "image", "raster")]

    def _grad_info(self, n: dict):
        """(degradado, caja local, matriz al mundo) del objeto, o None si su pintura no es un degradado."""
        g = (n.get("style") or {}).get(self.grad_target)
        if not VP.is_grad(g):
            return None
        W = VG.mul(VG.parent_matrix(self.doc, n["id"]), n.get("transform", VM.IDENTITY))
        return g, VR.geometry_box(n), W

    def _grad_handles_screen(self, n: dict) -> dict:
        info = self._grad_info(n)
        if info is None:
            return {}
        g, box, W = info
        return {k: QPointF(*self.to_screen(*VG.apply(W, *pt))) for k, pt in VP.handles(g, box).items()}

    def _paint_gradient_handles(self, p: QPainter) -> None:
        acc = QColor(ACTIVE)
        for n in self._grad_leaves():
            info = self._grad_info(n)
            if info is None:
                continue
            g, box, W = info
            hs = self._grad_handles_screen(n)
            dark = QPen(QColor(0, 0, 0, 160), 3)
            if g["type"] == "linear":
                a, b = hs["start"], hs["end"]
                for pen in (dark, QPen(QColor("#ffffff"), 1.2)):
                    p.setPen(pen)
                    p.drawLine(a, b)
                for st in g["stops"]:  # las paradas, a lo largo de la línea
                    q = a + (b - a) * st["o"]
                    p.setPen(QPen(QColor("#ffffff"), 1))
                    p.setBrush(VR.qcolor(st["c"]))
                    p.drawEllipse(q, 3.5, 3.5)
                pts = (("start", "circle"), ("end", "square"))
            else:
                c = VP.handles(g, box)
                cx, cy = c["center"]
                rx, ry = c["radius"][0] - cx, c["radius_y"][1] - cy
                ring = QPolygonF([QPointF(*self.to_screen(*VG.apply(W, cx + rx * math.cos(t), cy + ry * math.sin(t))))
                                  for t in [k * math.tau / 72 for k in range(73)]])
                for pen in (dark, QPen(QColor("#ffffff"), 1.2, Qt.DashLine)):
                    p.setPen(pen)
                    p.setBrush(Qt.NoBrush)
                    p.drawPolyline(ring)
                p.setPen(QPen(QColor("#ffffff"), 1.2))
                p.drawLine(hs["center"], hs["radius"])
                p.drawLine(hs["center"], hs["radius_y"])
                pts = (("center", "circle"), ("radius", "square"), ("radius_y", "square"), ("focus", "diamond"))
            for key, shape in pts:
                q = hs[key]
                if key == "focus" and (q - hs["center"]).manhattanLength() < 2:
                    continue  # foco en el centro: se ve el centro (Alt+arrastrar el centro lo saca)
                p.setPen(QPen(acc, 1.5))
                p.setBrush(QColor("#ffffff"))
                if shape == "circle":
                    p.drawEllipse(q, 5, 5)
                elif shape == "square":
                    p.drawRect(QRectF(q.x() - 4, q.y() - 4, 8, 8))
                else:
                    p.drawPolygon(QPolygonF([q + QPointF(0, -5), q + QPointF(5, 0), q + QPointF(0, 5),
                                             q + QPointF(-5, 0)]))

    def _grad_handle_at(self, sx: float, sy: float):
        for n in reversed(self._grad_leaves()):
            hs = self._grad_handles_screen(n)
            # el foco va primero: suele estar encima del centro
            for key in ("focus", "start", "end", "radius", "radius_y", "center"):
                q = hs.get(key)
                if q is not None and abs(q.x() - sx) <= 7 and abs(q.y() - sy) <= 7:
                    if key == "focus" and "center" in hs and (hs["center"] - q).manhattanLength() < 2:
                        continue  # foco en el centro: se coge el centro (Alt+arrastrar el centro saca el foco)
                    return n["id"], key
        return None

    def _press_gradient(self, sx, sy, wx, wy, mods) -> None:
        h = self._grad_handle_at(sx, sy)
        if h:
            nid, key = h
            n, _, _ = VM.find(self.doc, nid)
            g, box, W = self._grad_info(n)
            if key == "center" and mods & Qt.AltModifier and g["type"] == "radial":
                key = "focus"
            self.drag = {"mode": "grad_handle", "id": nid, "key": key, "g0": g, "box": box, "W": W,
                         "tx": self.begin("Degradado", ""), "start": (wx, wy)}
            return
        hit = VR.hit_test(self.doc, wx, wy, self._tol(), deep=True)
        if not self.sel or (hit and hit not in self.sel and not any(
                hit == n["id"] for n in self._grad_leaves())):
            if hit:
                self.set_selection([hit])
            if not hit:
                self.set_selection([])
            if not self.sel:
                return
        self.drag = {"mode": "grad_new", "start": (wx, wy), "start_s": QPointF(sx, sy), "tx": None}

    def _drag_gradient(self, d, wx, wy, sx, sy, mods) -> None:
        shift = bool(mods & Qt.ShiftModifier)
        if d["mode"] == "grad_handle":
            n, _, _ = VM.find(self.doc, d["id"])
            if n is None:
                return
            g0, box, W = d["g0"], d["box"], d["W"]
            lx, ly = VG.apply(VG.inv(W), wx, wy)
            key = d["key"]
            if shift and g0["type"] == "linear" and key in ("start", "end"):
                other = VP.handles(g0, box)["end" if key == "start" else "start"]
                ox, oy = VG.apply(W, *other)
                ang = round(math.atan2(wy - oy, wx - ox) / (math.pi / 4)) * (math.pi / 4)
                L = math.hypot(wx - ox, wy - oy)
                lx, ly = VG.apply(VG.inv(W), ox + L * math.cos(ang), oy + L * math.sin(ang))
            pts = {key: (lx, ly)}
            g = VP.from_handles(g0, box, **pts)
            if shift and g0["type"] == "radial" and key in ("radius", "radius_y"):  # círculo en el objeto
                bw, bh = max(box[2] - box[0], 1e-9), max(box[3] - box[1], 1e-9)
                L = (g["r"] * bw) if key == "radius" else (VP.ry_of(g) * bh)
                g = VP.with_props(g, r=L / bw, ry=L / bh)
            st = dict(n["style"], **{self.grad_target: g})
            d["tx"].set(n, "style", st)
            self.touch()
            return
        # degradado nuevo trazado sobre lo elegido
        if d["tx"] is None:
            if (d["start_s"] - QPointF(sx, sy)).manhattanLength() < 4:
                return
            d["tx"] = self.begin("Degradado", "")
        x0, y0 = d["start"]
        if shift:
            ang = round(math.atan2(wy - y0, wx - x0) / (math.pi / 4)) * (math.pi / 4)
            L = math.hypot(wx - x0, wy - y0)
            wx, wy = x0 + L * math.cos(ang), y0 + L * math.sin(ang)
        for n in self._grad_leaves():
            st = n.get("style") or VM.style()
            cur = st.get(self.grad_target)
            g = cur if VP.is_grad(cur) else VP.from_color(VP.main_color(cur) or "#05070F", self.grad_kind)
            box = VR.geometry_box(n)
            Wi = VG.inv(VG.mul(VG.parent_matrix(self.doc, n["id"]), n.get("transform", VM.IDENTITY)))
            a, b = VG.apply(Wi, x0, y0), VG.apply(Wi, wx, wy)
            if g["type"] == "linear":
                g = VP.from_handles(g, box, start=a, end=b)
            else:
                bw, bh = max(box[2] - box[0], 1e-9), max(box[3] - box[1], 1e-9)
                L = math.hypot(b[0] - a[0], b[1] - a[1])
                g = VP.from_handles(VP.with_props(g, fx=g["cx"], fy=g["cy"]), box, center=a)
                g = VP.with_props(g, r=max(L, 1e-6) / bw, ry=max(L, 1e-6) / bh, fx=g["cx"], fy=g["cy"])
            new = dict(st, **{self.grad_target: g})
            if self.grad_target == "stroke" and new.get("stroke_w", 0) <= 0:
                new["stroke_w"] = 2.0
            d["tx"].set(n, "style", new)
        self.touch()

    def _anchor_screen(self, nid: str):
        """[(si, ni, p, i, o)] en pantalla para los nodos del objeto."""
        n, _, _ = VM.find(self.doc, nid)
        if n is None or n.get("type") in ("group", "image", "raster"):
            return []
        M = VG.mul_all(self.view(), VG.parent_matrix(self.doc, nid), n.get("transform", VM.IDENTITY))
        out = []
        for si, s in enumerate(VG.shape_subs(n)):
            for ni, q in enumerate(s["nodes"]):
                out.append((si, ni, QPointF(*VG.apply(M, *q["p"])), QPointF(*VG.apply(M, *q["i"])),
                            QPointF(*VG.apply(M, *q["o"]))))
        return out

    def _near(self, nid: str, anchors) -> set:
        """Nodos cuyos tiradores se ven: los elegidos y sus vecinos."""
        counts: dict[int, int] = {}
        for si, *_ in anchors:
            counts[si] = counts.get(si, 0) + 1
        near = set()
        for si, ni, *_ in anchors:
            if (nid, si, ni) in self.nodesel:
                c = counts[si]
                near |= {(si, (ni - 1) % c), (si, ni), (si, (ni + 1) % c)}
        return near

    def _paint_nodes(self, p: QPainter) -> None:
        for nid in self.sel:
            anchors = self._anchor_screen(nid)
            near = self._near(nid, anchors)
            for si, ni, P, Ii, O in anchors:
                if (si, ni) in near:
                    p.setPen(QPen(QColor("#9aa3b8"), 1))
                    for H in (Ii, O):
                        if (H - P).manhattanLength() > 0.5:
                            p.drawLine(P, H)
                            p.setBrush(QColor(ACTIVE))
                            p.drawEllipse(H, 3.2, 3.2)
            for si, ni, P, _i, _o in anchors:
                on = (nid, si, ni) in self.nodesel
                p.setPen(QPen(QColor(ACTIVE), 1))
                p.setBrush(QColor(ACTIVE) if on else QColor("#ffffff"))
                p.drawRect(QRectF(P.x() - 3.5, P.y() - 3.5, 7, 7))

    def _paint_pen_preview(self, p: QPainter) -> None:
        if not self.pen_id:
            return
        n, _, _ = VM.find(self.doc, self.pen_id)
        if n is None or not n.get("subs"):
            return
        s = n["subs"][-1]
        M = VG.mul_all(self.view(), VG.parent_matrix(self.doc, self.pen_id), n.get("transform", VM.IDENTITY))
        last = s["nodes"][-1]
        a = QPointF(*VG.apply(M, *last["p"]))
        o = QPointF(*VG.apply(M, *last["o"]))
        if not (self.drag and self.drag.get("mode") == "pen"):
            mx, my = self.to_screen(*self.mouse_world)
            path = QPainterPath(a)
            path.cubicTo(o, QPointF(mx, my), QPointF(mx, my))
            p.setPen(QPen(QColor(T.ACCENT_HOVER), 1, Qt.DashLine))
            p.setBrush(Qt.NoBrush)
            p.drawPath(path)
        p.setPen(QPen(QColor("#9aa3b8"), 1))
        if (o - a).manhattanLength() > 0.5:
            p.drawLine(a, o)
            p.drawLine(a, QPointF(*VG.apply(M, *last["i"])))
        for q in s["nodes"]:
            P = QPointF(*VG.apply(M, *q["p"]))
            p.setPen(QPen(QColor(ACTIVE), 1))
            p.setBrush(QColor("#ffffff"))
            p.drawRect(QRectF(P.x() - 3.5, P.y() - 3.5, 7, 7))

    # ------------------------------------------------------------------ ratón
    def _tol(self) -> float:
        return 4.0 / self.zoom

    def _handle_at(self, sx: float, sy: float):
        """«nw»…«w» (escala), «rot» (giro, fuera de las esquinas) o None."""
        fr = self._frame()
        if not fr or self.tool != "select":
            return None
        pts = self._frame_screen_pts(*fr)
        for h in HANDLES:
            q = pts[h]
            if abs(q.x() - sx) <= H_SIZE and abs(q.y() - sy) <= H_SIZE:
                return h
        for h in ("nw", "ne", "se", "sw"):
            q = pts[h]
            d = math.hypot(q.x() - sx, q.y() - sy)
            if H_SIZE < d < 22:
                poly = QPolygonF([pts["nw"], pts["ne"], pts["se"], pts["sw"]])
                if not poly.containsPoint(QPointF(sx, sy), Qt.OddEvenFill):
                    return "rot"
        return None

    def settle(self) -> None:
        """Termina lo que haya a medias como si se soltara ahora: un trazo a medias se queda, no se pierde."""
        d = self.drag
        if d is None:
            return
        if d["mode"] == "shape" and d["id"] is None or self.doc is None:     # aún no hay nada dibujado
            self.drag = None
            self.update()
            return
        p = QPointF(*self.to_screen(*self.mouse_world)) if self.mouse_world else QPointF()
        d["tablet"] = False
        self.mouseReleaseEvent(QMouseEvent(QEvent.MouseButtonRelease, p, self.mapToGlobal(p), Qt.LeftButton, Qt.NoButton, Qt.NoModifier))

    def _pen_drawing(self) -> bool:
        """Hay un trazo de tableta a medias: el ratón (o la palma, que Qt convierte en ratón) no lo toca."""
        return self.drag is not None and bool(self.drag.get("tablet"))

    def hideEvent(self, e) -> None:
        self.settle()                     # cambiar de módulo o de vista con el lápiz apoyado: el trazo se queda
        super().hideEvent(e)

    def focusOutEvent(self, e) -> None:
        super().focusOutEvent(e)
        if self._space:                  # la tecla se soltó en otra ventana: que no se quede en «mano»
            self._space = False
            self.setCursor(self._tool_cursor())
        if self._pen_drawing():
            self.settle()

    def mousePressEvent(self, e) -> None:
        if self.doc is None or self._pen_drawing():
            return
        self.settle()
        self.setFocus()
        sx, sy = _pt(e.position())
        wx, wy = self.to_world(sx, sy)
        self.mouse_world = (wx, wy)
        if e.button() == Qt.MiddleButton or (e.button() == Qt.LeftButton and (self._space or self.tool == "hand")):
            self.drag = {"mode": "pan", "start_s": QPointF(sx, sy), "pan0": list(self.pan)}
            self.setCursor(Qt.ClosedHandCursor)
            return
        if e.button() != Qt.LeftButton:
            return
        if self.editor is not None:
            self.finish_text_edit()
        mods = e.modifiers()
        tool = self.tool
        if not tool.startswith("tec_") and _has_technical(self.doc):
            import vector_technical_contours_ui as VCU
            if VCU.marker_click(self, sx, sy):      # una marca de aviso de los contornos: se resalta su aviso
                return
        r = self._ruler_hit(sx, sy)
        if r == "corner":
            return
        if r in ("top", "left"):  # guía nueva sacada de la regla: paralela a esa regla en la pantalla
            top_ax, left_ax = self._ruler_axes()
            axis = left_ax if r == "top" else top_ax
            g = VM.guide(axis, wy if axis == "y" else wx)
            self.drag = {"mode": "guide", "gid": g["id"], "new": g, "tx": None, "start_s": QPointF(sx, sy)}
            return
        if tool in ("select", "direct") and not (tool == "select" and self._handle_at(sx, sy)) \
                and not (tool == "direct" and (self._anchor_at(sx, sy) or self._handle_pt_at(sx, sy))):
            gi = self._guide_at(sx, sy)
            if gi is not None:
                g = self.doc["guides"][gi]
                self.drag = {"mode": "guide", "gid": g["id"], "new": None, "tx": None, "start_s": QPointF(sx, sy)}
                return
        if tool == "text":
            hit = VR.hit_test(self.doc, wx, wy, self._tol(), deep=True)
            hn = VM.find(self.doc, hit)[0] if hit else None
            if hn is not None and hn.get("type") == "text":
                self.start_text_edit(hit)
            else:
                self.new_text(wx, wy)
            return
        if tool == "zoom":
            self.set_zoom(self.zoom / 2 if mods & Qt.AltModifier else self.zoom * 2, (sx, sy))
            return
        if tool.startswith("tec_"):
            return self.tech_tools().press(e, wx, wy)
        if tool == "select":
            return self._press_select(sx, sy, wx, wy, mods)
        if tool == "direct":
            return self._press_direct(sx, sy, wx, wy, mods, e)
        if tool in ("rect", "ellipse", "polygon", "line"):
            t = VSN.targets(self.doc)
            start = self.snap_pt(wx, wy, t=t)
            self.drag = {"mode": "shape", "start": start, "start_s": QPointF(sx, sy), "id": None, "tx": None,
                         "snapt": t}
            return
        if tool == "perspective":
            self._press_perspective(wx, wy, sx, sy, mods)
            return
        if tool == "pencil":
            self.drag = {"mode": "pencil", "pts": [(wx, wy)], "lock": self.persp_lock(wx, wy, mods)}
            return
        if tool == "brush":
            self._brush_begin(wx, wy, 1.0, sx, sy, tablet=False)
            return
        if tool == "paint":
            if self.raster.press(wx, wy, self.tablet_in.from_mouse(wx, wy, self._now_ms())):
                self.drag = {"mode": "paint", "tablet": False}
            return
        if tool in ("erase", "width"):
            self._retouch_begin(tool, wx, wy, mods)
            return
        if tool == "fill":
            self.bucket(wx, wy)
            return
        if tool == "builder":
            b = self.builder_board()
            if b is None:
                self.message.emit("Generador de formas: elige antes dos o más formas que se solapen")
                return
            k = b.at(wx, wy)
            self.drag = {"mode": "builder", "picked": [] if k is None else [k],
                         "delete": bool(mods & Qt.AltModifier)}
            self.update()
            return
        if tool == "pen":
            if not mods & Qt.ControlModifier:
                wx, wy = self.snap_pt(wx, wy)
            self.guides, self.snap_mark = [], None
            return self._press_pen(sx, sy, wx, wy)
        if tool == "eyedropper":
            return self._eyedrop(wx, wy)
        if tool == "gradient":
            return self._press_gradient(sx, sy, wx, wy, mods)
        if tool == "artboard":
            return self._press_artboard(sx, sy, wx, wy, mods)

    def mouseDoubleClickEvent(self, e) -> None:
        if self.doc is None or e.button() != Qt.LeftButton:
            return
        sx, sy = _pt(e.position())
        wx, wy = self.to_world(sx, sy)
        if self.tool.startswith("tec_"):
            self.tech_tools().double()
            return
        gi = self._guide_at(sx, sy) if self.tool in ("select", "direct") else None
        if gi is not None:
            self.edit_guide(gi)
            return
        if self.tool == "select":
            hit = VR.hit_test(self.doc, wx, wy, self._tol(), deep=True)
            hn = VM.find(self.doc, hit)[0] if hit else None
            if hn is not None and hn.get("warp"):                # algo deformado: enseñar su original para cambiarlo
                self.set_selection([hit])
                import actions.bind as AB
                AB.run("vector.warp.edit", external=False)
            elif hn is not None and hn.get("type") == "text":
                self.start_text_edit(hit)
            elif hit:
                self.set_tool("direct")
                self.set_selection([hit], set())
            return
        if self.tool == "direct":
            k = self._anchor_at(sx, sy)
            if k:
                nid, si, ni = k
                n, _, _ = VM.find(self.doc, nid)

                def fn(tx):
                    VO.convert_to_path(tx, n)
                    subs = copy.deepcopy(n["subs"])
                    q = subs[si]["nodes"][ni]
                    if VG.is_corner(q) or VG.is_smooth(q):
                        VG.make_corner(q) if not VG.is_corner(q) else VG.make_smooth(subs[si], ni)
                    else:
                        VG.make_smooth(subs[si], ni)
                    tx.set(n, "subs", subs)
                self.do("Nodo suave / esquina", fn)
                return
            for nid in self.sel:
                n, _, _ = VM.find(self.doc, nid)
                if n is None or n.get("type") in ("group", "image", "raster"):
                    continue
                W = VG.mul(VG.parent_matrix(self.doc, nid), n.get("transform", VM.IDENTITY))
                lx, ly = VG.apply(VG.inv(W), wx, wy)
                near = VG.nearest_on_subs(VG.shape_subs(n), lx, ly)
                if near and near[3] * self.zoom * max(abs(VG.decompose(W)["sx"]), 1e-9) < 6:
                    si, gi, t = near[0], near[1], near[2]

                    def fn(tx, n=n, si=si, gi=gi, t=t):
                        VO.convert_to_path(tx, n)
                        subs = copy.deepcopy(n["subs"])
                        ni = VG.insert_node(subs[si], gi, t)
                        tx.set(n, "subs", subs)
                        return ni
                    ni = self.do("Añadir nodo", fn)
                    self.nodesel = {(nid, si, ni)}
                    self.update()
                    return

    def _press_select(self, sx, sy, wx, wy, mods) -> None:
        h = self._handle_at(sx, sy)
        if h:
            F, box = self._frame()
            starts = {i: list(VM.find(self.doc, i)[0].get("transform", VM.IDENTITY))
                      for i in VO.top_level(self.doc, self.sel)}
            self.drag = {"mode": "rotate" if h == "rot" else "scale", "handle": h, "F": F, "box": box,
                         "start": (wx, wy), "starts": starts, "tx": self.begin("Girar" if h == "rot" else "Escalar")}
            return
        deep = bool(mods & Qt.ControlModifier)
        hit = VR.hit_test(self.doc, wx, wy, self._tol(), deep=deep)
        if hit:
            if mods & Qt.ShiftModifier:
                sel = [i for i in self.sel if i != hit] if hit in self.sel else self.sel + [hit]
                self.set_selection(sel)
                if hit not in self.sel:
                    return
            elif hit not in self.sel:
                self.set_selection([hit])
            self._start_move(wx, wy, sx, sy, dup=bool(mods & Qt.AltModifier))
            return
        if not mods & Qt.ShiftModifier:
            self.set_selection([])
        self.drag = {"mode": "marquee", "start_s": QPointF(sx, sy), "cur_s": QPointF(sx, sy),
                     "add": bool(mods & Qt.ShiftModifier), "base": list(self.sel), "deep": deep}

    def _start_move(self, wx, wy, sx, sy, dup=False) -> None:
        tx = self.begin("Duplicar" if dup else "Mover")
        if dup:
            ids = VO.duplicate(tx, self.doc, self.sel)
            self.sel = ids
            self.selectionChanged.emit()
        ids = VO.top_level(self.doc, self.sel)
        starts = {i: list(VM.find(self.doc, i)[0].get("transform", VM.IDENTITY)) for i in ids}
        box = VO.bbox_of(self.doc, ids)
        self.drag = {"mode": "move", "start": (wx, wy), "start_s": QPointF(sx, sy), "starts": starts, "tx": tx,
                     "box": box, "snapt": VSN.targets(self.doc, ids), "moved": False,
                     "grab": self._grab_point(ids, wx, wy)}

    def _grab_point(self, ids, wx, wy):
        """El nodo o la esquina de lo que se mueve que está bajo el ratón: es lo que se pega a otros puntos."""
        own = VSN.targets(dict(self.doc, view=dict(self.doc.get("view") or {}, snap=True, snap_points=True,
                                                   guides=False)))
        mine = set()
        for i in ids:
            n, _, _ = VM.find(self.doc, i)
            if n is not None:
                mine |= {x["id"] for x, _, _ in VM.walk(n)}
        best, bd = None, 2 * SNAP_PX / self.zoom
        for (px, py), key in zip(own.pts.tolist(), own.keys):
            if key is not None and key[0] not in mine:
                continue
            d = math.hypot(px - wx, py - wy)
            if d <= bd:
                best, bd = (px, py), d
        if best is None:  # las esquinas y el centro de la caja de lo que se mueve
            b = VO.bbox_of(self.doc, ids)
            if b:
                for q in ((b[0], b[1]), (b[2], b[1]), (b[2], b[3]), (b[0], b[3]),
                          ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)):
                    d = math.hypot(q[0] - wx, q[1] - wy)
                    if d <= bd:
                        best, bd = q, d
        return best

    def _drag_guide(self, d, wx, wy, sx, sy, mods) -> None:
        if d["tx"] is None:
            if (d["start_s"] - QPointF(sx, sy)).manhattanLength() < 2 and d["new"] is None:
                return
            d["tx"] = self.begin("Guía" if d["new"] else "Mover la guía")
            if d["new"]:
                d["tx"].set(self.doc, "guides", self.doc.get("guides", []) + [d["new"]])
            d["snapt"] = VSN.targets(self.doc)
        guides = self.doc["guides"]
        g = next((x for x in guides if x["id"] == d["gid"]), None)
        if g is None:
            return
        v = wx if g["axis"] == "x" else wy
        if not mods & Qt.ControlModifier:
            v = VSN.snap_value(d["snapt"], g["axis"], v, SNAP_PX / self.zoom)
        if mods & Qt.ShiftModifier:  # a números enteros
            v = round(v)
        d["tx"].set(self.doc, "guides", [dict(x, pos=float(v)) if x["id"] == d["gid"] else x for x in guides])
        o = self._origin()[0 if g["axis"] == "x" else 1]
        self.message.emit(f"{'X' if g['axis'] == 'x' else 'Y'}: {coma(v - o):.2f}  ·  suéltala en la regla para quitarla")
        self.touch()

    def _anchor_at(self, sx, sy):
        for nid in reversed(self.sel):
            for si, ni, P, _i, _o in self._anchor_screen(nid):
                if abs(P.x() - sx) <= 5 and abs(P.y() - sy) <= 5:
                    return nid, si, ni
        return None

    def _handle_pt_at(self, sx, sy):
        for nid in reversed(self.sel):
            anchors = self._anchor_screen(nid)
            near = self._near(nid, anchors)
            for si, ni, P, Ii, O in anchors:
                if (si, ni) not in near:
                    continue
                for which, H in (("i", Ii), ("o", O)):
                    if (H - P).manhattanLength() > 0.5 and math.hypot(H.x() - sx, H.y() - sy) <= 5:
                        return nid, si, ni, which
        return None

    def _press_direct(self, sx, sy, wx, wy, mods, e) -> None:
        import vector_warp_ui as VWPU
        import vector_weave_ui as VWVU
        if VWPU.press(self, sx, sy, wx, wy, mods):              # un punto de la malla de deformar
            return
        if VWVU.press(self, sx, sy):                            # un cruce de trazos entrelazados
            return
        hp = self._handle_pt_at(sx, sy)
        if hp:
            nid, si, ni, which = hp
            n, _, _ = VM.find(self.doc, nid)
            tx = self.begin("Tirador")
            VO.convert_to_path(tx, n)
            q = n["subs"][si]["nodes"][ni]
            self.drag = {"mode": "handle", "id": nid, "si": si, "ni": ni, "which": which, "tx": tx,
                         "smooth": VG.is_smooth(q) and not mods & Qt.AltModifier,
                         "subs0": copy.deepcopy(n["subs"]), "W": VG.mul(VG.parent_matrix(self.doc, nid),
                                                                      n.get("transform", VM.IDENTITY))}
            return
        k = self._anchor_at(sx, sy)
        if k:
            if mods & Qt.ShiftModifier:
                self.nodesel ^= {k}
            elif k not in self.nodesel:
                self.nodesel = {k}
            self.update()
            self._start_node_move(wx, wy, grab=self._anchor_world(k))
            return
        hit = VR.hit_test(self.doc, wx, wy, self._tol(), deep=True)
        if hit:
            if mods & Qt.ShiftModifier:
                self.set_selection(self.sel + [hit] if hit not in self.sel else self.sel)
            elif hit not in self.sel:
                self.set_selection([hit], set())
            else:
                self.nodesel = set()
            # arrastrar el objeto entero desde su trazo
            self._start_move(wx, wy, sx, sy)
            return
        if not mods & Qt.ShiftModifier:
            self.nodesel = set()
        self.drag = {"mode": "nodemarquee", "start_s": QPointF(sx, sy), "cur_s": QPointF(sx, sy),
                     "add": bool(mods & Qt.ShiftModifier)}
        self.update()

    def _anchor_world(self, k):
        nid, si, ni = k
        n, _, _ = VM.find(self.doc, nid)
        subs = n.get("subs") if n.get("type") == "path" else VG.shape_subs(n)
        W = VG.mul(VG.parent_matrix(self.doc, nid), n.get("transform", VM.IDENTITY))
        return VG.apply(W, *subs[si]["nodes"][ni]["p"])

    def _start_node_move(self, wx, wy, grab=None) -> None:
        tx = self.begin("Mover nodos")
        data = {}
        for nid in {k[0] for k in self.nodesel}:
            n, _, _ = VM.find(self.doc, nid)
            VO.convert_to_path(tx, n)
            data[nid] = (copy.deepcopy(n["subs"]), VG.mul(VG.parent_matrix(self.doc, nid),
                                                           n.get("transform", VM.IDENTITY)))
        self.drag = {"mode": "nodes", "start": (wx, wy), "tx": tx, "data": data, "grab": grab,
                     "snapt": VSN.targets(self.doc, boxes=False)}

    def _apply_node_delta(self, tx, data, dx, dy) -> None:
        for nid, (subs0, W) in data.items():
            n, _, _ = VM.find(self.doc, nid)
            Wi = VG.inv(W)
            ldx = Wi[0] * dx + Wi[2] * dy
            ldy = Wi[1] * dx + Wi[3] * dy
            subs = copy.deepcopy(subs0)
            for (i, si, ni) in self.nodesel:
                if i != nid or si >= len(subs) or ni >= len(subs[si]["nodes"]):
                    continue
                q = subs[si]["nodes"][ni]
                for key in ("p", "i", "o"):
                    q[key] = [q[key][0] + ldx, q[key][1] + ldy]
            tx.set(n, "subs", subs)

    def _move_nodes_by(self, dx, dy, label, merge="") -> None:
        def fn(tx):
            data = {}
            for nid in {k[0] for k in self.nodesel}:
                n, _, _ = VM.find(self.doc, nid)
                VO.convert_to_path(tx, n)
                data[nid] = (copy.deepcopy(n["subs"]), VG.mul(VG.parent_matrix(self.doc, nid),
                                                               n.get("transform", VM.IDENTITY)))
            self._apply_node_delta(tx, data, dx, dy)
        self.do(label, fn, merge=merge)

    def delete_nodes(self) -> None:
        def fn(tx):
            for nid in {k[0] for k in self.nodesel}:
                n, par, _ = VM.find(self.doc, nid)
                VO.convert_to_path(tx, n)
                picks = {(si, ni) for (i, si, ni) in self.nodesel if i == nid}
                subs = VG.delete_nodes(n["subs"], picks)
                if subs:
                    tx.set(n, "subs", subs)
                else:
                    tx.remove(par["children"], n)
        self.do("Quitar nodos", fn)
        self.nodesel = set()
        self.touch()

    def _press_pen(self, sx, sy, wx, wy) -> None:
        lay, _, _ = VM.find(self.doc, self.active_layer)
        Li = VG.inv(VG.mul(VG.parent_matrix(self.doc, lay["id"]), lay.get("transform", VM.IDENTITY)))
        lx, ly = VG.apply(Li, wx, wy)
        n = VM.find(self.doc, self.pen_id)[0] if self.pen_id else None
        if n is not None:
            s = n["subs"][-1]
            first = s["nodes"][0]
            fx, fy = self.to_screen(*VG.apply(VG.mul(VG.parent_matrix(self.doc, n["id"]), n["transform"]),
                                              *first["p"]))
            if len(s["nodes"]) >= 2 and math.hypot(fx - sx, fy - sy) < 7:
                tx = self.begin("Cerrar trazado")
                subs = copy.deepcopy(n["subs"])
                subs[-1]["closed"] = True
                tx.set(n, "subs", subs)
                self.drag = {"mode": "pen", "tx": tx, "id": n["id"], "idx": 0, "anchor": (fx, fy), "close": True,
                             "Li": Li}
                return
            if self.persp_active(QGuiApplication.keyboardModifiers()):
                Wn = VG.mul(VG.parent_matrix(self.doc, n["id"]), n["transform"])
                px, py = VG.apply(Wn, *s["nodes"][-1]["p"])
                lx, ly = VG.apply(Li, *VPE.constrain(self.persp(), px, py, wx, wy))
            tx = self.begin("Añadir punto")
            subs = copy.deepcopy(n["subs"])
            subs[-1]["nodes"].append(VM.corner(lx, ly))
            tx.set(n, "subs", subs)
            self.drag = {"mode": "pen", "tx": tx, "id": n["id"], "idx": len(subs[-1]["nodes"]) - 1, "Li": Li}
            return
        st = copy.deepcopy(self.current_style)
        if not st.get("stroke") or st.get("stroke_w", 0) <= 0:
            st["stroke"], st["stroke_w"] = st.get("stroke") or "#05070F", 1.0
        node = VM.path([{"nodes": [VM.corner(lx, ly)], "closed": False}], st, "Trazado")
        tx = self.begin("Pluma")
        VO.add_node(tx, self.doc, node, self.active_layer)
        self.pen_id = node["id"]
        self.sel = [node["id"]]
        self.drag = {"mode": "pen", "tx": tx, "id": node["id"], "idx": 0, "Li": Li}

    def finish_pen(self) -> None:
        if not self.pen_id:
            return
        n, par, _ = VM.find(self.doc, self.pen_id)
        self.pen_id = None
        if n is not None and len(n["subs"][-1]["nodes"]) < 2:
            self.do("Quitar el punto suelto", lambda tx: tx.remove(par["children"], n))
            self.set_selection([])
        elif n is not None:
            self.set_selection([n["id"]])
        self.update()

    def _eyedrop(self, wx, wy) -> None:
        hit = VR.hit_test(self.doc, wx, wy, self._tol(), deep=True)
        if not hit:
            return
        src, _, _ = VM.find(self.doc, hit)
        st = src.get("style")
        if not st:
            return
        self.current_style.update(copy.deepcopy(st))
        targets = [i for i in self.sel if i != hit]
        if targets:
            def fn(tx):
                for n in VO.leaves(self.doc, targets):
                    tx.set(n, "style", copy.deepcopy(st))
            self.do("Cuentagotas", fn)
        self.selectionChanged.emit()

    def _artboard_at(self, wx, wy) -> int:
        for k in range(len(self.doc["artboards"]) - 1, -1, -1):
            a = self.doc["artboards"][k]
            if a["x"] <= wx <= a["x"] + a["w"] and a["y"] <= wy <= a["y"] + a["h"]:
                return k
        return -1

    def _press_artboard(self, sx, sy, wx, wy, mods) -> None:
        if 0 <= self.ab_sel < len(self.doc["artboards"]):
            a = self.doc["artboards"][self.ab_sel]
            r = self._ab_screen(a)
            fx, fy = self.to_flat(sx, sy)
            for h, q in zip(("nw", "ne", "se", "sw"), (r.topLeft(), r.topRight(), r.bottomRight(), r.bottomLeft())):
                if abs(q.x() - fx) <= H_SIZE and abs(q.y() - fy) <= H_SIZE:
                    self.drag = {"mode": "ab_resize", "handle": h, "a0": dict(a), "tx": self.begin("Tamaño de la mesa")}
                    return
        k = self._artboard_at(wx, wy)
        if k >= 0:
            self.ab_sel = k
            self.selectionChanged.emit()
            self.drag = {"mode": "ab_move", "start": (wx, wy), "a0": dict(self.doc["artboards"][k]),
                         "tx": self.begin("Mover la mesa")}
            self.update()
            return
        self.drag = {"mode": "ab_new", "start": (wx, wy), "tx": None, "ab": None}

    def mouseMoveEvent(self, e) -> None:
        if self.doc is None or self._pen_drawing():
            return
        if self.drag is not None and not e.buttons():             # se soltó sin que llegara el aviso
            self.settle()
        sx, sy = _pt(e.position())
        wx, wy = self.to_world(sx, sy)
        self.mouse_world = (wx, wy)
        self.cursorMoved.emit(wx, wy)
        d = self.drag
        mods = e.modifiers()
        if self.view_opt("rulers"):
            self.update()  # la marca del ratón en las reglas
        if d is None and self.tool.startswith("tec_"):
            self.tech_tools().move(e, wx, wy)
            return
        if d is None and self.tool == "builder":
            b = self.builder_board() if self.sel else None
            k = b.at(wx, wy) if b is not None else None
            if k != self.builder_hover:
                self.builder_hover = k
                self.update()
        if d is None:
            over = self._ruler_hit(sx, sy) or (self._guide_at(sx, sy) if self.tool in ("select", "direct")
                                               and not self._handle_at(sx, sy) else None)
            if over is not None:
                gi = over if isinstance(over, int) else None
                if gi is not None:
                    upright = (self.doc["guides"][gi]["axis"] == "x") == (self._ruler_axes()[0] == "x")
                    self.setCursor(Qt.SplitHCursor if upright else Qt.SplitVCursor)
                else:
                    self.setCursor(Qt.ArrowCursor)
                self._cursor_override = True
                self.hover_handle = "__guide__"
                if self.hover is not None:
                    self.hover = None
                    self.update()
                return
            if self._cursor_override:
                self._cursor_override = False
                self.hover_handle = None
                self.setCursor(self._tool_cursor())
            if self.tool in ("select", "direct", "eyedropper"):
                h = self._handle_at(sx, sy)
                if h != self.hover_handle:
                    self.hover_handle = h
                    shape = {"rot": Qt.CrossCursor, "n": Qt.SizeVerCursor, "s": Qt.SizeVerCursor,
                             "e": Qt.SizeHorCursor, "w": Qt.SizeHorCursor, "nw": Qt.SizeFDiagCursor,
                             "se": Qt.SizeFDiagCursor, "ne": Qt.SizeBDiagCursor, "sw": Qt.SizeBDiagCursor}
                    self.setCursor(shape.get(h, Qt.ArrowCursor) if self.tool != "eyedropper"
                                   else Qt.PointingHandCursor)
                hv = None if h else VR.hit_test(self.doc, wx, wy, self._tol(), deep=self.tool != "select"
                                                or bool(mods & Qt.ControlModifier))
                if hv != self.hover:
                    self.hover = hv
                    self.update()
            elif self.tool == "pen" and self.pen_id:
                self.update()
            return
        mode = d["mode"]
        if mode == "pan":
            delta = QPointF(sx, sy) - d["start_s"]
            ux, uy = self._unrotate(delta.x(), delta.y())
            self.pan = [d["pan0"][0] + ux, d["pan0"][1] + uy]
            self.update()
            self._view_moved()
        elif mode == "move":
            dx, dy = wx - d["start"][0], wy - d["start"][1]
            if not d["moved"] and math.hypot(sx - d["start_s"].x(), sy - d["start_s"].y()) < 3:
                return
            d["moved"] = True
            if mods & Qt.ShiftModifier:
                if abs(dx) > abs(dy) * 2:
                    dy = 0.0
                elif abs(dy) > abs(dx) * 2:
                    dx = 0.0
                else:
                    m = (abs(dx) + abs(dy)) / 2
                    dx, dy = math.copysign(m, dx), math.copysign(m, dy)
            if mods & Qt.ControlModifier:  # Ctrl: sin imán
                self.guides, self.snap_mark = [], None
            else:
                dx, dy, self.guides, self.snap_mark = VSN.snap_delta(d["snapt"], d["box"], dx, dy,
                                                                     SNAP_PX / self.zoom, d.get("grab"))
            VO.transform_world(d["tx"], self.doc, list(d["starts"]), VG.translate(dx, dy), d["starts"], bake=False)
            self.touch()
        elif mode == "scale":
            self._drag_scale(d, wx, wy, mods)
        elif mode == "rotate":
            F, box = d["F"], d["box"]
            cx, cy = VG.apply(F, (box[0] + box[2]) / 2, (box[1] + box[3]) / 2)
            a0 = math.atan2(d["start"][1] - cy, d["start"][0] - cx)
            a1 = math.atan2(wy - cy, wx - cx)
            deg = math.degrees(a1 - a0)
            if mods & Qt.ShiftModifier:
                deg = round(deg / 15) * 15
            VO.transform_world(d["tx"], self.doc, list(d["starts"]), VG.about(VG.rotate(deg), cx, cy), d["starts"],
                               bake=False)
            self.message.emit(f"Giro: {coma(deg):.1f}°")
            self.touch()
        elif mode in ("marquee", "nodemarquee", "zoombox"):
            d["cur_s"] = QPointF(sx, sy)
            self.update()
        elif mode == "nodes":
            dx, dy = wx - d["start"][0], wy - d["start"][1]
            if d.get("grab") is not None and not mods & Qt.ControlModifier:
                gx, gy = d["grab"]
                x, y = self.snap_pt(gx + dx, gy + dy, exclude_keys=frozenset(self.nodesel), t=d["snapt"])
                dx, dy = x - gx, y - gy
            else:
                self.guides, self.snap_mark = [], None
            self._apply_node_delta(d["tx"], d["data"], dx, dy)
            self.touch()
        elif mode in ("grad_handle", "grad_new"):
            self._drag_gradient(d, wx, wy, sx, sy, mods)
        elif mode == "guide":
            self._drag_guide(d, wx, wy, sx, sy, mods)
        elif mode == "handle":
            self._drag_handle(d, wx, wy, mods)
        elif mode == "warp":
            import vector_warp_ui as VWPU
            VWPU.drag(self, d, wx, wy, mods)
        elif mode == "shape":
            self._drag_shape(d, wx, wy, sx, sy, mods)
        elif mode == "pencil":
            lk = d.get("lock")
            if lk is not None:
                if lk.feed(wx, wy):
                    d["pts"] = [lk.apply(*q) for q in d["pts"]]
                wx, wy = lk.apply(wx, wy)
            last = d["pts"][-1]
            if math.hypot((wx - last[0]) * self.zoom, (wy - last[1]) * self.zoom) >= 1.5:
                d["pts"].append((wx, wy))
                self.update()
        elif mode in ("persp", "persp_h"):
            self._drag_perspective(d, wx, wy, mods)
        elif mode == "brush":
            if not d["tablet"]:
                self._brush_add(wx, wy, 1.0, sx, sy)
        elif mode == "paint":
            if not d["tablet"]:
                self.raster.move(wx, wy, self.tablet_in.from_mouse(wx, wy, self._now_ms()))
        elif mode in ("erase", "width"):
            self._retouch_move(d, wx, wy, mods)
        elif mode == "builder":
            b = self.builder_board()
            k = b.at(wx, wy) if b is not None else None
            if k is not None and k not in d["picked"]:
                d["picked"].append(k)
                self.update()
        elif mode == "pen":
            self._drag_pen(d, wx, wy, sx, sy, mods)
        elif mode in ("ab_move", "ab_resize", "ab_new"):
            self._drag_artboard(d, wx, wy, mods)

    def _drag_scale(self, d, wx, wy, mods) -> None:
        F, box, h = d["F"], d["box"], d["handle"]
        if abs(F[1]) < 1e-9 and abs(F[2]) < 1e-9 and not mods & Qt.ControlModifier:  # marco sin girar
            if "snapt" not in d:
                d["snapt"] = VSN.targets(self.doc, list(d["starts"]))
            wx, wy = self.snap_pt(wx, wy, t=d["snapt"])
        Fi = VG.inv(F)
        qx, qy = VG.apply(Fi, wx, wy)
        x0, y0, x1, y1 = box
        hx = {"w": x0, "nw": x0, "sw": x0, "e": x1, "ne": x1, "se": x1}.get(h)
        hy = {"n": y0, "nw": y0, "ne": y0, "s": y1, "sw": y1, "se": y1}.get(h)
        center = bool(mods & Qt.AltModifier)
        ax = (x0 + x1) / 2 if center else ({"w": x1, "nw": x1, "sw": x1, "e": x0, "ne": x0, "se": x0}.get(h, x0))
        ay = (y0 + y1) / 2 if center else ({"n": y1, "nw": y1, "ne": y1, "s": y0, "sw": y0, "se": y0}.get(h, y0))
        sx = (qx - ax) / (hx - ax) if hx is not None and abs(hx - ax) > 1e-9 else 1.0
        sy = (qy - ay) / (hy - ay) if hy is not None and abs(hy - ay) > 1e-9 else 1.0
        if mods & Qt.ShiftModifier:
            if hx is not None and hy is not None:
                s = max(abs(sx), abs(sy))
                sx, sy = math.copysign(s, sx), math.copysign(s, sy)
            elif hx is not None:
                sy = abs(sx)
            else:
                sx = abs(sy)
        sx = sx if abs(sx) > 1e-4 else 1e-4
        sy = sy if abs(sy) > 1e-4 else 1e-4
        M = VG.mul_all(F, VG.about(VG.scale(sx, sy), ax, ay), Fi)
        VO.transform_world(d["tx"], self.doc, list(d["starts"]), M, d["starts"], bake=False)
        w, hgt = abs((x1 - x0) * sx), abs((y1 - y0) * sy)
        self.message.emit(f"An: {coma(w):.1f}  Al: {coma(hgt):.1f}")
        self.touch()

    def _drag_handle(self, d, wx, wy, mods) -> None:
        n, _, _ = VM.find(self.doc, d["id"])
        lx, ly = VG.apply(VG.inv(d["W"]), wx, wy)
        subs = copy.deepcopy(d["subs0"])
        q = subs[d["si"]]["nodes"][d["ni"]]
        q[d["which"]] = [lx, ly]
        if d["smooth"] and not mods & Qt.AltModifier:
            VG.mirror_handle(q, d["which"])
        d["tx"].set(n, "subs", subs)
        self.touch()

    def _shape_geo(self, tool, x0, y0, x1, y1, mods) -> dict:
        shift, alt = bool(mods & Qt.ShiftModifier), bool(mods & Qt.AltModifier)
        dx, dy = x1 - x0, y1 - y0
        if tool == "line":
            if not shift and self.persp_active(mods):
                ex, ey = VPE.constrain(self.persp(), x0, y0, x0 + dx, y0 + dy)
                dx, dy = ex - x0, ey - y0
            g = self.doc.get("grid") or {}
            if shift and g.get("kind") == "iso" and self.view_opt("grid"):      # las direcciones de la isométrica
                dx, dy = VGR.constrain(g, dx, dy)
            elif shift:
                ang = round(math.atan2(dy, dx) / (math.pi / 4)) * (math.pi / 4)
                L = math.hypot(dx, dy)
                dx, dy = L * math.cos(ang), L * math.sin(ang)
            sx0, sy0 = (x0 - dx, y0 - dy) if alt else (x0, y0)
            return {"x1": sx0, "y1": sy0, "x2": x0 + dx, "y2": y0 + dy}
        if shift and tool != "polygon":
            m = max(abs(dx), abs(dy))
            dx, dy = math.copysign(m, dx or 1), math.copysign(m, dy or 1)
        if tool == "polygon":
            r = math.hypot(dx, dy)
            ang = 0.0 if shift else math.degrees(math.atan2(dy, dx)) + 90
            return {"cx": x0, "cy": y0, "rx": r, "ry": r, "angle": ang}
        if alt:
            bx0, by0, bx1, by1 = x0 - dx, y0 - dy, x0 + dx, y0 + dy
        else:
            bx0, by0, bx1, by1 = x0, y0, x0 + dx, y0 + dy
        bx0, bx1 = min(bx0, bx1), max(bx0, bx1)
        by0, by1 = min(by0, by1), max(by0, by1)
        if tool == "rect":
            return {"x": bx0, "y": by0, "w": bx1 - bx0, "h": by1 - by0}
        return {"cx": (bx0 + bx1) / 2, "cy": (by0 + by1) / 2, "rx": (bx1 - bx0) / 2, "ry": (by1 - by0) / 2}

    def _layer_inv(self):
        lay, _, _ = VM.find(self.doc, self.active_layer)
        return VG.inv(VG.mul(VG.parent_matrix(self.doc, lay["id"]), lay.get("transform", VM.IDENTITY)))

    def _drag_shape(self, d, wx, wy, sx, sy, mods) -> None:
        if d["id"] is None:
            if math.hypot(sx - d["start_s"].x(), sy - d["start_s"].y()) < 3:
                return
            st = copy.deepcopy(self.current_style)
            name = {"rect": "Rectángulo", "ellipse": "Elipse", "polygon": "Polígono", "line": "Línea"}[self.tool]
            if self.tool == "rect":
                node = VM.rect(0, 0, 1, 1, st=st)
                node["rx"] = self.rect_radius
            elif self.tool == "ellipse":
                node = VM.ellipse(0, 0, 1, 1, st=st)
            elif self.tool == "polygon":
                node = VM.polygon(0, 0, 1, self.polygon_sides, self.polygon_star, st=st,
                                  name="Estrella" if self.polygon_star > 0 else name)
            else:
                lst = copy.deepcopy(st)
                if not lst.get("stroke") or lst.get("stroke_w", 0) <= 0:
                    lst["stroke"] = lst.get("stroke") or lst.get("fill") or "#05070F"
                    lst["stroke_w"] = 2.0
                node = VM.line(0, 0, 1, 1, st=lst)
            d["tx"] = self.begin(name)
            VO.add_node(d["tx"], self.doc, node, self.active_layer)
            d["id"] = node["id"]
            d["Li"] = self._layer_inv()
            self.sel = [node["id"]]
            self.selectionChanged.emit()
        n, _, _ = VM.find(self.doc, d["id"])
        if not mods & Qt.ControlModifier:
            wx, wy = self.snap_pt(wx, wy, t=d["snapt"])
        else:
            self.guides, self.snap_mark = [], None
        x0, y0 = VG.apply(d["Li"], *d["start"])
        x1, y1 = VG.apply(d["Li"], wx, wy)
        d["tx"].update(n, self._shape_geo(self.tool, x0, y0, x1, y1, mods))
        self.touch()

    def _drag_pen(self, d, wx, wy, sx, sy, mods) -> None:
        n, _, _ = VM.find(self.doc, d["id"])
        lx, ly = VG.apply(d["Li"], wx, wy)
        subs = copy.deepcopy(n["subs"])
        q = subs[-1]["nodes"][d["idx"]]
        px, py = q["p"]
        if math.hypot(lx - px, ly - py) * self.zoom < 2:
            return
        q["o"] = [lx, ly]
        q["i"] = [2 * px - lx, 2 * py - ly]
        d["tx"].set(n, "subs", subs)
        self.touch()

    def _drag_artboard(self, d, wx, wy, mods) -> None:
        if d["mode"] == "ab_move":
            a = self.doc["artboards"][self.ab_sel]
            dx, dy = wx - d["start"][0], wy - d["start"][1]
            d["tx"].update(a, {"x": round(d["a0"]["x"] + dx), "y": round(d["a0"]["y"] + dy)})
        elif d["mode"] == "ab_resize":
            a = self.doc["artboards"][self.ab_sel]
            a0, h = d["a0"], d["handle"]
            x0, y0, x1, y1 = a0["x"], a0["y"], a0["x"] + a0["w"], a0["y"] + a0["h"]
            if "w" in h:
                x0 = min(wx, x1 - 1)
            else:
                x1 = max(wx, x0 + 1)
            if "n" in h:
                y0 = min(wy, y1 - 1)
            else:
                y1 = max(wy, y0 + 1)
            d["tx"].update(a, {"x": round(x0), "y": round(y0), "w": round(x1 - x0), "h": round(y1 - y0)})
        else:
            x0, y0 = d["start"]
            if d["ab"] is None:
                if math.hypot((wx - x0) * self.zoom, (wy - y0) * self.zoom) < 4:
                    return
                d["tx"] = self.begin("Mesa nueva")
                name = VM.unique_name([a["name"] for a in self.doc["artboards"]], "Mesa de trabajo")
                d["ab"] = VM.artboard(x0, y0, 1, 1, name)
                d["tx"].append(self.doc["artboards"], d["ab"])
                self.ab_sel = len(self.doc["artboards"]) - 1
            d["tx"].update(d["ab"], {"x": round(min(x0, wx)), "y": round(min(y0, wy)),
                                     "w": max(1, round(abs(wx - x0))), "h": max(1, round(abs(wy - y0)))})
            self.selectionChanged.emit()
        self.touch()

    def mouseReleaseEvent(self, e) -> None:
        if self._pen_drawing():
            return
        d = self.drag
        self.drag = None
        self.guides = []
        self.snap_mark = None
        if d is None or self.doc is None:
            return
        mode = d["mode"]
        sx, sy = _pt(e.position())
        if mode == "pan":
            self.setCursor(Qt.OpenHandCursor if self.tool == "hand" or self._space else Qt.ArrowCursor)
        elif mode in ("move", "scale", "rotate"):
            if mode != "move" or d.get("moved"):
                for i in d["starts"]:
                    n, _, _ = VM.find(self.doc, i)
                    if n is not None:
                        VO.bake_node(d["tx"], n)
            self.commit(d["tx"])
        elif mode == "marquee":
            r = QRectF(d["start_s"], QPointF(sx, sy)).normalized()
            if r.width() > 2 or r.height() > 2:
                cs = [self.to_world(q.x(), q.y()) for q in (r.topLeft(), r.topRight(), r.bottomLeft(),
                                                             r.bottomRight())]
                found = self._in_rect((min(q[0] for q in cs), min(q[1] for q in cs), max(q[0] for q in cs),
                                       max(q[1] for q in cs)), d["deep"])
                self.set_selection((d["base"] if d["add"] else []) + [i for i in found if i not in d["base"]])
            self.update()
        elif mode == "nodemarquee":
            r = QRectF(d["start_s"], QPointF(sx, sy)).normalized()
            picked = set()
            for nid in self.sel:
                for si, ni, P, _i, _o in self._anchor_screen(nid):
                    if r.contains(P):
                        picked.add((nid, si, ni))
            if not self.sel and (r.width() > 2 or r.height() > 2):
                x0, y0 = self.to_world(r.left(), r.top())
                x1, y1 = self.to_world(r.right(), r.bottom())
                self.set_selection(self._in_rect((x0, y0, x1, y1), True), set())
            self.nodesel = (self.nodesel | picked) if d["add"] else picked
            self.update()
        elif mode in ("nodes", "handle"):
            self.commit(d["tx"])
        elif mode == "warp":
            if d["tx"] is not None:
                self.commit(d["tx"])
        elif mode == "shape":
            if d["id"] is None:  # clic sin arrastrar: tamaño por defecto
                wx, wy = d["start"]
                self._drag_shape(d, wx + 0.0, wy + 0.0, d["start_s"].x() + 10, d["start_s"].y() + 10, Qt.NoModifier)
                n, _, _ = VM.find(self.doc, d["id"])
                x0, y0 = VG.apply(d["Li"], wx, wy)
                geo = self._shape_geo(self.tool, x0 - 50, y0 - 50, x0 + 50, y0 + 50, Qt.NoModifier)
                if self.tool == "polygon":
                    geo = {"cx": x0, "cy": y0, "rx": 50, "ry": 50, "angle": 0.0}
                d["tx"].update(n, geo)
            n, _, _ = VM.find(self.doc, d["id"])
            self.commit(d["tx"])
            self.set_selection([d["id"]])
        elif mode == "pencil":
            self._finish_pencil(d["pts"])
        elif mode in ("persp", "persp_h"):
            if d.get("moved"):
                self.commit(d["tx"])
            else:
                d["tx"].cancel()
            self.update()
        elif mode == "brush":
            self._brush_end(d)
        elif mode in ("erase", "width"):
            self._retouch_end(d)
        elif mode == "builder":
            self._builder_end(d)
        elif mode == "pen":
            self.commit(d["tx"])
            if d.get("close"):
                self.pen_id = None
                self.set_selection([d["id"]])
            self.update()
        elif mode in ("ab_move", "ab_resize", "ab_new"):
            if d.get("tx") is not None:
                self.commit(d["tx"])
            self.selectionChanged.emit()
        elif mode in ("grad_handle", "grad_new"):
            if d.get("tx") is not None:
                self.commit(d["tx"])
            self.selectionChanged.emit()
        elif mode == "paint":
            self.raster.release()
        elif mode == "guide":
            if d.get("tx") is not None:
                if self._ruler_hit(sx, sy):  # soltada en la regla: fuera
                    d["tx"].set(self.doc, "guides", [g for g in self.doc["guides"] if g["id"] != d["gid"]])
                    d["tx"].label = "Quitar la guía"
                self.commit(d["tx"])
            self.update()

    def _in_rect(self, r, deep: bool) -> list[str]:
        out = []
        for lay in VM.layers(self.doc):
            if not lay.get("visible", True) or lay.get("locked"):
                continue
            items = [c for c, _, _ in VO.own(lay) if c is not lay and c.get("type") != "group"] if deep \
                else lay["children"]
            for c in items:
                if not c.get("visible", True) or c.get("locked"):
                    continue
                b = VG.world_bbox(self.doc, c["id"])
                if b and not (b[2] < r[0] or b[0] > r[2] or b[3] < r[1] or b[1] > r[3]):
                    out.append(c["id"])
        return out

    # ------------------------------------------------------------------ pincel
    def tabletEvent(self, e) -> None:
        """Tableta: la presión llega aquí. Con el pincel se acepta (Qt ya no manda el ratón sintético); con el
        resto de herramientas se ignora y Qt la convierte en ratón."""
        t, pen = e.type(), self._pen_drawing()
        if self.doc is None or not pen and (self.tool not in ("brush", "paint") or self._space):
            e.ignore()
            return
        if t == QEvent.TabletPress:
            self.settle()                # el trazo anterior no llegó a soltarse
        elif pen and t == QEvent.TabletMove and not e.buttons():
            self.settle()
        if self.tool == "paint":
            return self._tablet_paint(e)
        sx, sy = _pt(e.position())
        wx, wy = self.to_world(sx, sy)
        pr = self.tablet_in.pressure(e)
        if t == QEvent.TabletPress and e.button() == Qt.LeftButton:
            if self._ruler_hit(sx, sy):
                e.ignore()
                return
            self.setFocus()
            if self.tablet_in.from_tablet(e, wx, wy, self._now_ms()).eraser:  # la punta de borrar borra, sin cambiar de herramienta
                self._retouch_begin("erase", wx, wy, Qt.NoModifier)
                self.drag["tablet"] = True
                e.accept()
                return
            self._brush_begin(wx, wy, pr, sx, sy, tablet=True)
        elif t == QEvent.TabletMove:
            self.mouse_world = (wx, wy)
            self.cursorMoved.emit(wx, wy)
            d = self.drag
            if d is not None and d.get("mode") == "brush":
                self._brush_add(wx, wy, pr, sx, sy)
            elif d is not None and d.get("mode") == "erase":
                self._retouch_move(d, wx, wy, Qt.NoModifier)
            else:
                self.update()
        elif t == QEvent.TabletRelease:
            d = self.drag
            if d is not None and d.get("mode") in ("brush", "erase"):
                self.drag = None
                self._brush_end(d) if d["mode"] == "brush" else self._retouch_end(d)
        e.accept()

    def _tablet_paint(self, e) -> None:
        """Tableta con Pintar: presión, inclinación y punta de borrar con el perfil del dispositivo."""
        sx, sy = _pt(e.position())
        wx, wy = self.to_world(sx, sy)
        t = e.type()
        if t == QEvent.TabletPress and e.button() == Qt.LeftButton:
            if self._ruler_hit(sx, sy):
                e.ignore()
                return
            self.setFocus()
            if self.raster.press(wx, wy, self.tablet_in.from_tablet(e, wx, wy, self._now_ms())):
                self.drag = {"mode": "paint", "tablet": True}
        elif t == QEvent.TabletMove:
            self.mouse_world = (wx, wy)
            self.cursorMoved.emit(wx, wy)
            d = self.drag
            if d is not None and d.get("mode") == "paint":
                self.raster.move(wx, wy, self.tablet_in.from_tablet(e, wx, wy, self._now_ms()))
            else:
                self.update()
        elif t == QEvent.TabletRelease:
            d = self.drag
            if d is not None and d.get("mode") == "paint":
                self.drag = None
                self.raster.release()
        e.accept()

    def _now_ms(self) -> float:
        import time
        return time.perf_counter() * 1000.0

    def _brush_begin(self, wx, wy, pr, sx, sy, tablet: bool) -> None:
        if self.sel:
            self.set_selection([])
        b = self.brush
        st = VB.Stabilizer(int(b.get("stab", 0)))
        x, y, p = st.add(wx, wy, pr)
        self.drag = {"mode": "brush", "tablet": tablet, "stab": st, "pts": [[x, y, p]], "last_s": (sx, sy),
                     "last_t": self._now_ms(), "speed": 0.0,
                     "lock": self.persp_lock(x, y, QGuiApplication.keyboardModifiers())}
        self.update()

    def _brush_add(self, wx, wy, pr, sx, sy) -> None:
        d = self.drag
        lx, ly = d["last_s"]
        dist = math.hypot(sx - lx, sy - ly)
        if dist < 0.75:
            return
        now = self._now_ms()
        dt = max(1.0, now - d["last_t"])
        d["speed"] = d["speed"] * 0.6 + (dist / dt) * 0.4  # suavizada: un evento suelto no da un salto
        d["last_s"], d["last_t"] = (sx, sy), now
        p = VB.velocity_pressure(pr, d["speed"], float(self.brush.get("velocity", 0.0)))
        q = list(d["stab"].add(wx, wy, p))
        lk = d.get("lock")
        if lk is not None:
            if lk.feed(q[0], q[1]):
                d["pts"] = [[*lk.apply(a[0], a[1]), a[2]] for a in d["pts"]]
            q[0], q[1] = lk.apply(q[0], q[1])
        d["pts"].append(q)
        self.mouse_world = (wx, wy)
        self.update()

    def brush_color(self):
        c = self.current_style.get("fill")
        return copy.deepcopy(c) if c else "#05070F"

    def _brush_end(self, d) -> None:
        lk = d.get("lock")
        tail = [list(q) for q in d["stab"].finish()]
        if lk is not None and lk.d is not None:
            tail = [[*lk.apply(a[0], a[1]), a[2]] for a in tail]
        pts = d["pts"] + tail
        self.update()
        lay, _, _ = VM.find(self.doc, self.active_layer)
        if lay is None or lay.get("locked") or not lay.get("visible", True):
            self.message.emit("La capa activa está bloqueada u oculta: no se puede pintar en ella")
            return
        pts = VB.simplify(pts, 0.35 / self.zoom)
        Li = self._layer_inv()
        node = VM.brush_stroke(VB.transform_pts(pts, Li), self.brush["size"] * VB.scale_of(Li),
                               VB.node_brush(self.brush), "#05070F", opacity=float(self.brush.get("opacity", 1.0)))
        node["style"]["fill"] = self.brush_color()
        self.do("Pincel", lambda tx: VO.add_node(tx, self.doc, node, self.active_layer))

    # ------------------------------------------------------------------ retoque de líneas
    def _retouch_layer(self):
        return self.active_layer if self.retouch_layer_only else None

    def _retouch_begin(self, tool, wx, wy, mods) -> None:
        tx = self.begin("Borrar" if tool == "erase" else "Corregir grosor")
        self.drag = {"mode": tool, "tx": tx, "last": (wx, wy), "touched": {}, "n": 0,
                     "sign": -1.0 if mods & (Qt.AltModifier | Qt.ShiftModifier) else 1.0}
        if self.sel:
            self.set_selection([])
        self._retouch_move(self.drag, wx, wy, mods, first=True)

    def _retouch_move(self, d, wx, wy, mods, first: bool = False) -> None:
        self.mouse_world = (wx, wy)
        tx, lay = d["tx"], self._retouch_layer()
        if d["mode"] == "erase":
            r = self.erase_size / self.zoom
            if self.erase_mode == "cross":
                if first:
                    d["n"] += int(VRT.erase_to_cross(tx, self.doc, wx, wy, max(r, 4 / self.zoom), lay))
            elif self.erase_mode == "line":
                d["n"] += VRT.erase_lines(tx, self.doc, wx, wy, r, lay)
            else:
                x0, y0 = d["last"]
                d["n"] += (VRT.erase_circle(tx, self.doc, wx, wy, r, lay) if first else
                           VRT.erase_capsule(tx, self.doc, x0, y0, wx, wy, r, lay))
        else:
            r = self.width_size / self.zoom
            sign = -1.0 if (mods & (Qt.AltModifier | Qt.ShiftModifier) or d["sign"] < 0) else 1.0
            x0, y0 = d["last"]
            steps = max(1, int(math.hypot(wx - x0, wy - y0) / max(r * 0.35, 1e-6)))
            for n, m in VRT.lines(self.doc, lay):
                if n.get("type") != "brush":
                    continue
                for k in range(1 if not first else 0, steps + 1):
                    t = k / steps
                    cx, cy = x0 + (wx - x0) * t, y0 + (wy - y0) * t
                    pts = d["touched"].get(n["id"])
                    if pts is None:  # al tocarlo: denso y con la presión al mando de todo el grosor
                        trs = VRT.tracks(n, m)
                        if not (trs and VRT.touches(trs[0], cx, cy, r)):
                            continue
                        b, flat, size = VRT.flat_pressure(dict(n, pts=VRT.densify(n)))
                        tx.set(n, "brush", b)
                        tx.set(n, "size", size)
                        pts = d["touched"][n["id"]] = flat
                    step_len = math.hypot(wx - x0, wy - y0) / steps if not first else r * 0.35
                    amt = sign * self.width_amount * 0.8 * min(1.0, step_len / r)
                    if VRT.adjust_width(pts, m, cx, cy, r, amt):
                        tx.set(n, "pts", [list(q) for q in pts])
        d["last"] = (wx, wy)
        self.touch()

    def _retouch_end(self, d) -> None:
        tx = d["tx"]
        if d["mode"] == "width":  # menos puntos otra vez, conservando los cambios de grosor
            for nid, pts in d["touched"].items():
                n, _, _ = VM.find(self.doc, nid)
                if n is not None:
                    pts2, size = VRT.fit_size(pts, n["size"], n.get("brush"))
                    tx.set(n, "size", size)
                    tx.set(n, "pts", VB.simplify(pts2, max(VRT.brush_step(n) * 0.15, 0.02), ptol=0.03))
        if d["mode"] == "erase" and not d["n"] or d["mode"] == "width" and not d["touched"]:
            tx.cancel()
            self.touch()
            if d["mode"] == "width":
                self.message.emit("Corregir grosor solo cambia trazos de pincel")
            return
        self.commit(tx)

    # ------------------------------------------------------------------ perspectiva
    def persp(self) -> dict | None:
        """La perspectiva del documento si se ve (las reglas solo mandan cuando están a la vista)."""
        if self.doc is None or not self.view_opt("persp"):
            return None
        return VPE.normalize(self.doc.get("perspective"))

    def persp_active(self, mods) -> bool:
        return self.persp() is not None and bool(self.view_opt("persp_snap")) and not mods & Qt.ControlModifier

    def persp_lock(self, wx: float, wy: float, mods):
        return VPE.Lock(self.persp(), wx, wy, VPE.LOCK_PX / self.zoom) if self.persp_active(mods) else None

    def set_perspective(self, mode: int | None) -> None:
        """Pone (o quita, con None) la perspectiva; al cambiar de modo conserva el horizonte."""
        if self.doc is None:
            return
        if mode is None:
            if self.doc.get("perspective"):
                self.do("Quitar la perspectiva", lambda tx: tx.set(self.doc, "perspective", None))
            return
        ab = self.doc["artboards"][self.current_artboard()] if self.doc["artboards"] else \
            {"x": 0, "y": 0, "w": 1000, "h": 1000}
        new = VPE.with_mode(self.doc.get("perspective"), mode, ab)
        self.do(f"Perspectiva de {VPE.MODES[mode]}", lambda tx: tx.set(self.doc, "perspective", new))
        if not self.view_opt("persp"):
            self.set_view_opt("persp", True)

    def _press_perspective(self, wx, wy, sx, sy, mods) -> None:
        p = VPE.normalize(self.doc.get("perspective"))
        if p is None:
            self.message.emit("No hay perspectiva: elige 1, 2 o 3 puntos en la barra de contexto o en el menú")
            return
        if not self.view_opt("persp"):
            self.set_view_opt("persp", True)
        i = VPE.vp_at(p, wx, wy, 10 / self.zoom)
        if i is not None:
            self.drag = {"mode": "persp", "i": i, "p0": p, "start": (wx, wy), "tx": self.begin("Mover el punto de fuga"),
                         "moved": False}
            return
        (hx, hy), (ux, uy) = VPE.horizon(p)
        if abs((wx - hx) * uy - (wy - hy) * ux) * self.zoom <= 6:  # sobre el horizonte
            self.drag = {"mode": "persp_h", "p0": p, "start": (wx, wy), "tx": self.begin("Mover el horizonte"),
                         "moved": False}

    def _drag_perspective(self, d, wx, wy, mods) -> None:
        p0 = d["p0"]
        dx, dy = wx - d["start"][0], wy - d["start"][1]
        if d["mode"] == "persp":
            vx, vy = p0["vps"][d["i"]]
            new = VPE.move_vp(p0, d["i"], vx + dx, vy + dy, keep_level=not mods & Qt.AltModifier)
        else:  # el horizonte sube o baja con sus puntos
            vps = [list(q) for q in p0["vps"]]
            for k in range(min(2, len(vps))):
                vps[k][1] += dy
            new = {"mode": p0["mode"], "vps": vps}
        d["tx"].set(self.doc, "perspective", new)
        d["moved"] = True
        self.update()

    def _paint_perspective(self, p: QPainter) -> None:
        if self.doc is None or not self.view_opt("persp"):
            return
        per = VPE.normalize(self.doc.get("perspective"))
        if per is None:
            return
        S = VR.qtransform(self.view())
        p.save()
        clip = QPainterPath()
        for ab in self.doc["artboards"]:  # con la vista girada, la mesa es un polígono en pantalla
            clip.addPolygon(S.map(QPolygonF(QRectF(ab["x"], ab["y"], ab["w"], ab["h"]))))
            clip.closeSubpath()
        boxes = [(a["x"], a["y"], a["x"] + a["w"], a["y"] + a["h"]) for a in self.doc["artboards"]]
        box = (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes),
               max(b[3] for b in boxes)) if boxes else self.world_extent()
        editing = self.tool == "perspective"
        p.save()
        if not clip.isEmpty():
            p.setClipPath(clip)
        for i, x0, y0, x1, y1 in VPE.rays(per, box):
            col = QColor(VPE.COLORS[i])
            col.setAlpha(110 if editing else 70)
            pen = QPen(col, 1)
            pen.setCosmetic(True)
            p.setPen(pen)
            p.drawLine(S.map(QPointF(x0, y0)), S.map(QPointF(x1, y1)))
        p.restore()
        (hx, hy), (ux, uy) = VPE.horizon(per)
        L = (self.width() + self.height()) / max(self.zoom, 1e-6) + max(abs(hx), abs(hy)) * 2
        hp = QPen(QColor(T.ACCENT), 1.5 if editing else 1)
        p.setPen(hp)
        p.drawLine(S.map(QPointF(hx - ux * L, hy - uy * L)), S.map(QPointF(hx + ux * L, hy + uy * L)))
        r = 7 if editing else 5
        for i, (vx, vy) in enumerate(per["vps"]):
            c = S.map(QPointF(vx, vy))
            p.setPen(QPen(QColor("#FFFFFF"), 3))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(c, r, r)
            p.setPen(QPen(QColor(VPE.COLORS[i]), 2))
            p.drawEllipse(c, r, r)
            p.drawLine(c + QPointF(-r - 4, 0), c + QPointF(r + 4, 0))
            p.drawLine(c + QPointF(0, -r - 4), c + QPointF(0, r + 4))
        p.restore()

    # ------------------------------------------------------------------ relleno y generador de formas
    def bucket(self, wx: float, wy: float) -> str | None:
        """Bote de relleno en (wx, wy). → id del relleno nuevo o repintado, o None."""
        color = copy.deepcopy(self.current_style.get("fill")) or "#05070F"
        lay, _, _ = VM.find(self.doc, self.active_layer)
        if lay is None or lay.get("locked") or not lay.get("visible", True):
            self.message.emit("La capa activa está bloqueada u oculta: no se puede rellenar en ella")
            return None
        got = VFL.fill_region(self.doc, wx, wy, self.fill_gap / self.zoom,
                              self.active_layer if self.fill_layer_only else None)
        if got is None:
            self.message.emit("Ahí no hay zona que rellenar (has hecho clic sobre una línea)")
            return None
        subs, border = got
        # un relleno del bote que ya ocupa esa misma zona: se le cambia el color en vez de poner otro encima
        box = VG.subs_bbox(subs)
        size = max(box[2] - box[0], box[3] - box[1], 1e-9)
        for n, _par, _dep in VM.walk(self.doc["root"]):
            if n.get("bucket") and n.get("visible", True):
                nb = VG.world_bbox(self.doc, n["id"])
                same = nb is not None and max(abs(a - b) for a, b in zip(nb, box)) < size * 0.03
                if same and self._fill_contains(n, wx, wy):
                    self.do("Relleno", lambda tx, n=n: VO.set_style(tx, self.doc, [n["id"]], "fill", color))
                    return n["id"]
        Lm = VG.mul(VG.parent_matrix(self.doc, lay["id"]), lay.get("transform", VM.IDENTITY))
        node = VFL.make_fill(subs, color, Lm)
        self.do("Relleno", lambda tx: VO.add_node(tx, self.doc, node, lay["id"],
                                                  0 if self.fill_behind else None))
        if border:
            self.message.emit("La zona no estaba cerrada: el relleno llega al borde de la mesa (sube «Cerrar "
                              "huecos» o cierra las líneas)")
        return node["id"]

    def _fill_contains(self, n: dict, wx: float, wy: float) -> bool:
        return VR.qtransform(VG.world_matrix(self.doc, n["id"])).map(VR.node_qpath(n)).contains(QPointF(wx, wy))

    def builder_board(self):
        import vector_builder as VBU
        key = (self._doc_rev, tuple(self.sel))
        if self._board is None or self._board[0] != key:
            b = VBU.board(self.doc, self.sel) if len(VO.top_level(self.doc, self.sel)) >= 2 else None
            self._board = (key, b)
        return self._board[1]

    def _builder_end(self, d) -> None:
        import vector_builder as VBU
        b = self.builder_board()
        if b is None or not d["picked"]:
            self.update()
            return
        out = []
        self.do("Generador de formas", lambda tx: out.extend(VBU.apply(tx, self.doc, b, d["picked"], d["delete"])))
        self.set_selection(out)

    def _paint_builder(self, p: QPainter) -> None:
        b = self.builder_board() if self.tool == "builder" and self.sel else None
        if b is None:
            return
        d = self.drag if (self.drag or {}).get("mode") == "builder" else None
        S = VR.qtransform(self.view())
        p.save()
        pen = QPen(QColor(T.ACCENT), 1, Qt.DashLine)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        for k in range(len(b.regions)):  # bordes de todas las regiones
            p.drawPath(S.map(b.world_path(k)))
        ks = list(d["picked"]) if d else ([self.builder_hover] if self.builder_hover is not None else [])
        dele = bool(d and d["delete"])
        col = QColor(230, 40, 40, 90) if dele else QColor(ACTIVE)
        if not dele:
            col.setAlpha(70)
        p.setPen(QPen(QColor(230, 40, 40) if dele else QColor(ACTIVE), 2))
        p.setBrush(QBrush(col, Qt.BDiagPattern if dele else Qt.SolidPattern))
        for k in ks:
            if k is not None and k < len(b.regions):
                p.drawPath(S.map(b.world_path(k)))
        p.restore()

    def simplify_selection(self, tol_px: float = 2.0) -> int:
        """Simplificar: menos puntos y nodos en los trazos de pincel y trazados elegidos (tolerancia en píxeles de
        pantalla). → cuántos cambió."""
        if not self.sel or self.doc is None:
            return 0
        done = []

        def fn(tx):
            for n in VO.leaves(self.doc, self.sel):
                m = VG.world_matrix(self.doc, n["id"])
                vals = VRT.simplify_values(n, tol_px / self.zoom / (VB.scale_of(m) or 1.0))
                if vals:
                    tx.update(n, vals)
                    done.append(n["id"])
        self.do("Simplificar", fn)
        return len(done)

    def retouch_size(self, f: float) -> None:
        if self.tool == "erase":
            self.erase_size = max(1.0, min(400.0, round(self.erase_size * f, 1)))
        else:
            self.width_size = max(2.0, min(400.0, round(self.width_size * f, 1)))
        self.update()

    def set_brush(self, **kw) -> None:
        self.brush.update(kw)
        self.brush["size"] = max(0.1, min(2000.0, float(self.brush["size"])))
        self.update()

    def _paint_brush_preview(self, p: QPainter) -> None:
        d = self.drag
        b = self.brush
        if d is not None and d.get("mode") == "brush" and d["pts"]:
            self._paint_brush_stroke(p, d)
        elif self.tool in ("brush", "erase", "width", "paint") and self._hover_in and (
                d is None or d.get("mode") in ("erase", "width", "paint")):  # el tamaño bajo el ratón
            cx, cy = self.to_screen(*self.mouse_world)
            r = {"brush": max(1.0, b["size"] * self.zoom / 2), "erase": self.erase_size,
                 "width": self.width_size}.get(self.tool) or self.raster.screen_radius()
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(0, 0, 0, 160), 1))
            p.drawEllipse(QPointF(cx, cy), r + 0.5, r + 0.5)
            p.setPen(QPen(QColor(255, 255, 255, 200), 1))
            p.drawEllipse(QPointF(cx, cy), r - 0.5, r - 0.5)

    def symmetry_screen(self) -> list:
        """Simetría de la capa activa (vector_symmetry): las copias como QTransform de pantalla a pantalla, para
        repetir lo que se está dibujando. Vacío sin simetría."""
        import vector_symmetry as VSY
        lay = VM.find(self.doc, self.active_layer)[0] if self.doc is not None else None
        ts = VSY.transforms(lay.get("symmetry")) if lay is not None else []
        if not ts:
            return []
        W = VG.mul(VG.parent_matrix(self.doc, lay["id"]), lay.get("transform", VM.IDENTITY))
        S = self.view()
        Wi, Si = VG.inv(W), VG.inv(S)
        return [VR.qtransform(VG.mul_all(S, W, T, Wi, Si)) for T in ts]

    def _with_symmetry(self, p: QPainter, fn) -> None:
        fn()
        for qt in self.symmetry_screen():
            p.save()
            p.setWorldTransform(qt, True)
            fn()
            p.restore()

    def _paint_brush_stroke(self, p: QPainter, d) -> None:
        b = self.brush
        pts = d["pts"]
        path = QPainterPath()
        path.setFillRule(Qt.WindingFill)
        for poly in VB.outline(pts, b["size"], b, step=max(b["size"] * 0.3, 1.0 / self.zoom)):
            V = self.view()
            xs = poly[:, 0] * V[0] + poly[:, 1] * V[2] + V[4]
            ys = poly[:, 0] * V[1] + poly[:, 1] * V[3] + V[5]
            path.moveTo(xs[0], ys[0])
            for x, y in zip(xs[1:], ys[1:]):
                path.lineTo(x, y)
            path.closeSubpath()
        c = self.brush_color()
        col = QColor(*VP.rgba(VP.main_color(c)))
        col.setAlphaF(col.alphaF() * float(b.get("opacity", 1.0)))
        p.setPen(Qt.NoPen)
        p.setBrush(col)
        self._with_symmetry(p, lambda: p.drawPath(path))  # el contorno se calcula una vez para todas las copias

    def enterEvent(self, e) -> None:
        self._hover_in = True
        super().enterEvent(e)

    def leaveEvent(self, e) -> None:
        self._hover_in = False
        self.update()
        super().leaveEvent(e)

    def _finish_pencil(self, pts) -> None:
        if len(pts) < 2:
            return
        Li = self._layer_inv()
        local = [VG.apply(Li, *q) for q in pts]
        first, last = pts[0], pts[-1]
        closed = len(pts) > 6 and math.hypot((first[0] - last[0]) * self.zoom, (first[1] - last[1]) * self.zoom) < 10
        tol = max(0.3, 2.5 * self.pencil_smooth / self.zoom * math.hypot(Li[0], Li[1]))
        subs = VG.fit_curve(local, tol, closed)
        st = copy.deepcopy(self.current_style)
        if not closed:
            st["stroke"] = st.get("stroke") or st.get("fill") or "#05070F"
            st["stroke_w"] = st.get("stroke_w") if st.get("stroke_w", 0) > 0 else 2.0
            st["fill"] = None
            st["cap"], st["join"] = "round", "round"
        node = VM.path(subs, st, "Trazo")
        self.add_nodes([node], "Lápiz")

    def wheelEvent(self, e) -> None:
        if self.doc is None:
            return
        dy = e.angleDelta().y()
        dx = e.angleDelta().x()
        if e.modifiers() & Qt.ControlModifier or e.modifiers() & Qt.AltModifier:
            f = 1.0015 ** dy
            self.set_zoom(self.zoom * f, _pt(e.position()))
            return
        if e.modifiers() & Qt.ShiftModifier and not dx:
            dx, dy = dy, 0
        ux, uy = self._unrotate(dx * 0.6, dy * 0.6)
        self.pan = [self.pan[0] + ux, self.pan[1] + uy]
        self.update()
        self._view_moved()

    # ------------------------------------------------------------------ teclado
    def keyPressEvent(self, e) -> None:
        k = e.key()
        mods = e.modifiers()
        if k == Qt.Key_Space and not e.isAutoRepeat():
            self._space = True
            self.setCursor(Qt.OpenHandCursor)
            return
        if self.doc is None:
            return
        if self.tool.startswith("tec_") and self.tech_tools().key(e):
            return
        step = 10.0 if mods & Qt.ShiftModifier else 1.0
        if k in (Qt.Key_Left, Qt.Key_Right, Qt.Key_Up, Qt.Key_Down):
            dx = {Qt.Key_Left: -step, Qt.Key_Right: step}.get(k, 0.0)
            dy = {Qt.Key_Up: -step, Qt.Key_Down: step}.get(k, 0.0)
            self.nudge(dx, dy)
            return
        if k in (Qt.Key_Delete, Qt.Key_Backspace):
            self.delete_selection()
            return
        if k in (Qt.Key_Return, Qt.Key_Enter):
            self.finish_pen()
            return
        if k == Qt.Key_Escape:
            if self.pen_id:
                self.finish_pen()
            elif self.tool == "direct" and self.nodesel:
                self.nodesel = set()
                self.update()
            else:
                self.set_selection([])
            return
        combo = QKeySequence(e.keyCombination()).toString(QKeySequence.PortableText)
        for tool in TOOLS:                       # las teclas del perfil de atajos en vigor
            if any(QKeySequence(key).toString(QKeySequence.PortableText) == combo for key in tool_keys(tool)):
                self.set_tool(tool)
                return
        if mods & (Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier):
            return super().keyPressEvent(e)
        if self.tool in ("erase", "width") and k in (Qt.Key_BracketLeft, Qt.Key_BracketRight):
            self.retouch_size(1.15 if k == Qt.Key_BracketRight else 1 / 1.15)
            self.brushChanged.emit()
            return
        if self.tool == "paint" and k in (Qt.Key_BracketLeft, Qt.Key_BracketRight):
            self.raster.set_size(round(self.raster.brush["size"] * (1.15 if k == Qt.Key_BracketRight else 1 / 1.15), 1))
            self.brushChanged.emit()
            self.update()
            return
        if self.tool == "brush" and k in (Qt.Key_BracketLeft, Qt.Key_BracketRight):
            f = 1.15 if k == Qt.Key_BracketRight else 1 / 1.15
            self.set_brush(size=max(0.1, round(self.brush["size"] * f, 1)))
            self.brushChanged.emit()
            return
        super().keyPressEvent(e)

    def keyReleaseEvent(self, e) -> None:
        if e.key() == Qt.Key_Space and not e.isAutoRepeat():
            self._space = False
            self.setCursor(Qt.OpenHandCursor if self.tool == "hand" else
                           (Qt.CrossCursor if self.tool in ("pen", "pencil", "rect", "ellipse", "polygon", "line",
                                                            "zoom") else Qt.ArrowCursor))
            return
        super().keyReleaseEvent(e)

    def dragEnterEvent(self, e) -> None:
        if e.mimeData().hasUrls() or dropped_paths(e.mimeData()):
            e.acceptProposedAction()

    def dragMoveEvent(self, e) -> None:
        self.dragEnterEvent(e)

    def dropEvent(self, e) -> None:
        paths = dropped_paths(e.mimeData())
        if paths:
            wx, wy = self.to_world(*_pt(e.position()))
            self.filesDropped.emit(paths, wx, wy)
            e.acceptProposedAction()

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        self._view_moved()
