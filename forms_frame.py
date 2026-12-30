"""FORMS en el marco nuevo (dirección C, D-505…D-508; `final/forms.png` y `final/forms_arrastrar.png`): el selector Pieza · Chapa · Soldada · Ensamblaje, las tareas de
cada tipo con su fila de herramientas, las vistas junto al nombre y el árbol a la derecha. Con un croquis abierto, su barra y Terminar / Cancelar arriba.

Nada se hace dos veces: cada botón llama a lo de siempre (`set_tool`, `WeldDesk.go`, `set_tab`…) y el panel de la derecha es el de FORMS, prestado. Una pieza y un
ensamblaje son dos `Ui`: `_mount` presta los mandos de la que se ve y `_unmount` los devuelve, al cambiar de una a otra o al apagar el marco."""
from __future__ import annotations

import math

import numpy as np
from PySide6.QtCore import QEvent, QPoint, QRect, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QFontMetricsF, QPainter
from PySide6.QtWidgets import QAbstractButton, QCheckBox, QHBoxLayout, QLabel, QMenu, QPushButton, QVBoxLayout, QWidget

import fold_panel as FP
import forms_assembly_panels as FAP
import forms_colors_ui as CUI
import forms_combine_card as CC
import forms_free_card as FR
import forms_gem_card as GC
import forms_inplace_view as FIV
import forms_jewel as JW
import forms_move_card as MC
import forms_panels as FPN
import forms_prefs as FPR
import forms_sketch_start as SKN
import forms_sweep_card as SW
from forms import sizes as SZ
import forms_weld_view as FWV
import icons
import settings_link as SL
import shell_buttons as B
import shell_frame_tasks as FT
import qt_gc
import theme as T
from forms_canvas import fine_step
from forms_weld_view import WP
from shell_frame import EDGE_GAP, Group, _line
from ui import FlowLayout

tr = SL.tr

VIEWS = (("persp", "3D", ""), ("top", "Planta", "vista_planta"), ("front", "Alzado", "vista_alzado"), ("left", "Perfil", "vista_perfil"),
         ("iso", "Isométrica", "vista_iso"), ("quad", "Cuatro vistas", "vista_cuatro"))
# las herramientas de cada tarea, por tipo. Lo que no está en ninguna fila, en «Más» (`MORE`)
SHOP = ("laser", "mass")
DRAW_ROW = ("sketch", *SKN.PLANES, "helper", "vector")
RULE_ROW = ("horizontal", "vertical", "parallel", "perpendicular", "tangent", "equal", "midpoint", "concentric", "symmetric", "fixed")
ROWS = {
    "piece": {"place": ("move", "rotate"), **{k: (k,) for k in JW.TOOLS}, "draw": DRAW_ROW, "volume": ("push", "sweep", "loft", "revolve", "gear"),
              "combine": ("fillet", "chamfer", "shell", "hole", "thread", "slot", "union", "subtract", "intersect", "split", "fit"), "dims": ("dim", "section"), "shop": SHOP},
    "sheet": {"draw": DRAW_ROW, "flange": ("flange", "bend", "fold"), "bends": ("unfold",), "unfold": ("unfold",), "review": ("unfold",), "shop": (*SHOP, "section")},
    "surf": {k: (k,) for k in FR.TOOLS},
    "weld": {"w_lines": ("wl_line", "wl_rect"), "w_members": ("wl_member", "wl_gusset", "wl_end"), "w_corners": ("wl_corner",), "w_beads": ("wl_bead",),
             "w_after": ("hole", "skim", "sketch", "push"), "w_list": ("wl_list", "mass", "laser", "section")},
    "asm": {"place": ("move", "rotate"), "a_add": ("add", "copy", "gears"), "a_join": ("fixed", "faces", "axes", "angle", "gear"), "a_clash": ("clash", "section", "see"), "a_list": ("list", "laser"),
            "a_mass": ("mass",)},
    "sketch": {**{k: (k,) for k in ("line", "rect", "circle", "arc", "polygon")}, "touch": ("trim", "round"), "rules": RULE_ROW},
}
FREE = ("place", "draw", "volume", "combine", "dims", "shop")                       # tareas de una pieza cualquiera
BARS = {"piece": (FREE[0], *JW.TOOLS, *FREE[1:]),                                    # «Añadir» y «Piedra», solo con una joya (`away`)
         "sheet": ("draw", "flange", "bends", "unfold", "review", "shop"),
         "surf": FR.TOOLS,
        "weld": ("w_lines", "w_members", "w_corners", "w_beads", "w_after", "w_list"), "asm": ("place", "a_add", "a_join", "a_clash", "a_list", "a_mass"),
        "sketch": ("line", "rect", "circle", "arc", "polygon", "touch", "cota", "rules", "magnet")}
MORE = (("Repetir", ("linear", "circular", "mirror")), ("Gemas", ("gem_one", "gem_many", "gem_size", "gem_off")), ("Acabar", ("text3d", "skim", "material", "bucket")))
WORD = {"sketch": "Cara", "push": "Empujar", "laser": "Láser", "dim": "Medir", "mass": "Peso", "helper": "Auxiliar", "fit": "Ajuste", "fold": "Perfil", "thread": "Rosca", "vector": "De VECTOR", "wl_line": "Línea", "wl_rect": "Rectángulo",
        "wl_end": "Tapa, pie o placa", "add": "Añadir"}
LONG = {"push": "Empujar / tirar", "mass": "Peso y centro", "laser": "Piezas para láser", "add": "Añadir pieza", "angle": "Ángulo", "fit": "Ajuste para imprimir", "bend": "Doblar por una línea", "fold": "Desde un perfil", "thread": "Rosca por fuera"}
# el dibujo de cada herramienta de las filas (`assets/interfaz/barra/`), con la clave de `self.tb`: (¿es del croquis?, herramienta)
ROW_ICON = {(False, k): n for k, n in {
    "move": "mover_3d", "rotate": "girar", "sketch": "croquis", "pl_xy": "plano_suelo", "pl_xz": "plano_frente", "pl_yz": "plano_lado", "helper": "auxiliar",
    "vector": "de_vector", "push": "empujar", "sweep": "barrido", "loft": "transicion", "revolve": "revolucion", "gear": "engranajes", "fillet": "redondeo",
    "chamfer": "chaflan", "shell": "vaciado", "hole": "agujero", "thread": "rosca_fuera", "slot": "ranura", "union": "unir", "subtract": "restar",
    "intersect": "intersecar", "split": "partir", "fit": "ajuste_impresion", "dim": "medir", "laser": "laser", "mass": "peso", "section": "seccion", "see": "transparencia", "flange": "pestana",
    "bend": "doblar_linea", "fold": "perfil_chapa", "unfold": "desplegar", "wl_line": "esqueleto", "wl_rect": "rect", "wl_member": "trozo_perfil",
    "wl_gusset": "cartela", "wl_end": "tapa_placa", "wl_corner": "inglete", "wl_bead": "soldar", "wl_list": "lista_corte", "skim": "planear", "add": "crear",
    "copy": "duplicar", "fixed": "pieza_fija", "faces": "cara_cara", "axes": "eje_eje", "angle": "angulo", "gears": "engranajes", "gear": "engrane", "clash": "choques", "list": "lista_corte"}.items()}
ROW_ICON.update({(True, k): n for k, n in {
    "trim": "retocar_tecnico", "round": "redondear", "horizontal": "r_horizontal", "vertical": "r_vertical", "parallel": "r_paralela", "perpendicular": "r_perpendicular",
    "tangent": "r_tangente", "equal": "r_igual", "midpoint": "r_medio", "concentric": "r_concentrica", "symmetric": "r_simetrica", "fixed": "r_fija"}.items()})
RULES = {"horizontal": "Horizontal", "vertical": "Vertical", "parallel": "Paralela", "perpendicular": "Perpendicular", "tangent": "Tangente", "equal": "Igual",
         "midpoint": "Punto medio", "concentric": "Concéntrica", "symmetric": "Simétrica", "fixed": "Fija", "coincident": "Coincidente", "point_on": "Punto en la línea"}
GO = (*FR.TOOLS, *JW.TOOLS, *SW.WAYS, "helper", "text3d", *GC.PUT, *MC.TOOLS, *CC.TOOLS)               # las que llevan su botón en la tarjeta
CARD = {"piece": ("Pieza", "Nueva pieza"), "sheet": ("Chapa", "Nueva chapa"), "weld": ("Soldada", "Nueva soldada"),
        "surf": ("Superficies", "Nueva superficie"), "asm": ("Ensamblaje", "Nuevo ensamblaje")}
NEED = "Aún no es de chapa: con «Pestaña», toca una arista de una pieza plana y se dobla. O trae un STEP plegado"


NARROW = 1500                              # px de ventana: con menos, las vistas van en un desplegable
FLAT = ("piece", "sheet", "surf")          # la misma pieza, vista de tres maneras


class ViewBtn(QAbstractButton):
    """Una vista, junto al nombre: su dibujo (o «3D») y, puesta, llena del color del módulo."""

    def __init__(self, text: str, name: str):
        super().__init__()
        self.sign, self.word, self.color, self.on, self.mode = name, "" if name else text, T.TEXT, False, "mouse"
        self.setToolTip(tr(text) if name else tr("Perspectiva"))
        self.setAccessibleName(self.toolTip())
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.TabFocus)

    def sizeHint(self) -> QSize:
        z = {"touch": QSize(48, 48), "pen": QSize(40, 40)}.get(self.mode, QSize(36, 34))
        return QSize(max(z.width(), QFontMetricsF(T.ui_font(T.UI_TITLE, 16, 600)).horizontalAdvance(self.word) + 16), z.height()) if len(self.word) > 2 else z

    def look(self, color: str, on: bool, mode: str) -> None:
        self.color, self.on, self.mode = color, on, mode
        self.setFixedSize(self.sizeHint())
        self.setProperty("on", on)
        self.update()

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect())
        if self.on or self.underMouse():
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(self.color if self.on else T.SURFACE_3))
            p.drawPath(B.frame_path(r, 9, 9 * .3))
        ink = QColor(B.INK if self.on else T.TEXT_STRONG)
        if self.word:
            p.setPen(ink)
            p.setFont(T.ui_font(T.UI_TITLE, 16, 600))
            p.drawText(r, Qt.AlignCenter, self.word)
        else:
            pm = B.sign(self.sign, 20)
            if self.on:
                pm = pm.copy()
                q = QPainter(pm)
                q.setCompositionMode(QPainter.CompositionMode_SourceIn)
                q.fillRect(pm.rect(), ink)
                q.end()
            p.drawPixmap(QPoint((self.width() - 20) // 2, (self.height() - 20) // 2), pm)
        if self.hasFocus():
            p.setPen(QColor(T.TEXT_STRONG))
            p.setBrush(Qt.NoBrush)
            p.drawPath(B.frame_path(r.adjusted(.5, .5, -.5, -.5), 9, 9 * .3))
        p.end()


class Flow(FlowLayout):
    """Las casillas de una herramienta, en las filas que hagan falta. Lo que en la barra de siempre era un hueco elástico, aquí no es nada."""

    def addStretch(self, *_a) -> None:
        pass


def _named(v) -> dict:
    return {**FPN.INFO, **{k: (n, tip, "", 1) for k, (_p, n, tip) in SKN.PLANES.items()}, **FWV.INFO, **{k: (n, t, key, 1) for k, (n, t, key, _o) in FAP.AssemblyUi.INFO.items() if k not in FPN.INFO}}




class Section(QPushButton):
    """El rótulo de un apartado del panel, que lo abre y lo pliega. Plegado dice lo que hay dentro."""

    def __init__(self, text: str, inside: list, note: str, open_: bool, keep, extra: QWidget | None = None):
        super().__init__()
        self.setObjectName("mcSection")
        self.setCursor(Qt.PointingHandCursor)
        self.setCheckable(True)
        self.inside, self.extra, self.name = inside, extra, text
        self.mark, self.title, self.note = QLabel(), QLabel(text), QLabel(note)
        self.title.setObjectName("fmLbl")
        self.note.setObjectName("fmHint")
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(6)
        for w in (self.mark, self.title, self.note):
            w.setAttribute(Qt.WA_TransparentForMouseEvents)
            h.addWidget(w, 0, Qt.AlignVCenter)
        h.insertStretch(2, 1)
        if extra is not None:
            h.addWidget(extra)
        self.setChecked(open_)
        self.show_(open_)
        self.toggled.connect(self.show_)
        self.clicked.connect(keep)

    def show_(self, on: bool) -> None:
        self.mark.setPixmap(icons.pixmap("chev_up" if on else "chev_down", 16, T.TEXT_SOFT))
        self.note.setVisible(not on)
        if self.extra is not None:
            self.extra.setVisible(on)
        for w in self.inside:
            w.setVisible(on)
        self.setAccessibleName(f"{self.name}, " + (SL.tr("abierto") if on else SL.tr("plegado") + (f" · {self.note.text()}" if self.note.text() else "")))


class FormsDeck(FT.Deck):
    env = "forms"
    parts = (("piece", "Pieza", BARS["piece"]), ("sheet", "Chapa", BARS["sheet"]), ("weld", "Soldada", BARS["weld"]), ("surf", "Superficies", BARS["surf"]),
             ("asm", "Ensamblaje", BARS["asm"]))
    icons = {"stretch": "estirar", "fr_solid": "solidos", "fr_wall": "sacar_grosor", "jadd": "anadir", "jstone": "piedra", "select": "elegir_2d", "place": "mover_3d", "a_add": "piezas", "a_join": "cara_cara", "a_clash": "choques", "a_list": "lista_corte", "a_mass": "peso",
             "draw": "croquis", "volume": "empujar", "combine": "unir", "dims": "medir", "flange": "pestana", "bends": "pliegues", "unfold": "desplegar",
             "review": "revisar_pieza", "shop": "laser", "w_lines": "esqueleto", "w_members": "trozo_perfil", "w_corners": "inglete", "w_beads": "soldar",
             "w_after": "planear", "w_list": "lista_corte", "line": "linea", "rect": "rect", "circle": "circulo", "arc": "arco", "polygon": "poligono",
             "touch": "retocar_tecnico", "cota": "cota", "rules": "restricciones", "magnet": "iman", "more": "mas"}
    overflow = ("magnet", "shop", "dims", "place", "review", "a_mass", "a_list", "w_after", "w_beads", "rules", "touch", "polygon", "arc")
    whole = "La pieza entera"
    ready = False
    specs = (("select", "Elegir", "Elegir caras, aristas y piezas (V)", (), None), ("place", "Colocar", "Mover y girar", ("Mover",), None), None,
             ("a_add", "Piezas", "Añadir piezas y poner otra copia", ("88",), None), ("a_join", "Unir", "Fija, cara con cara, eje con eje y ángulo", ("88",), None),
             ("a_clash", "Choques", "Qué piezas se meten una en otra, y cuánto", ("88",), None), ("a_list", "Materiales", "Una fila por pieza, y sus contornos para láser", (), None),
             ("a_mass", "Peso", "Lo que pesa y dónde tiene el centro", (), None),
             ("stretch", "Estirar", "Coge un punto, un borde o una zona de la superficie y arrastra", (), None),
             ("fr_solid", "Maciza", "Rellena la superficie por dentro y tapa sus bocas", (), None),
             ("fr_wall", "Grosor", "Le da pared a la superficie: ya se puede fabricar", (), None),
             ("jadd", "Añadir", "Una forma, o la copia de otro diseño, pegada a la joya", (), None), ("jstone", "Piedra", "Toca la joya donde la quieras: se engasta sola", (), None),
             ("draw", "Croquis", "Elige una cara plana o un plano y dibuja de frente. También planos auxiliares y dibujos de VECTOR", ("88",), None),
             ("volume", "Volumen", "Empujar, barrido, transición y revolución", ("Transición",), None),
             ("combine", "Combinar", "Redondeo, chaflán, vaciado, agujero, unir, restar y partir", ("Intersecar",), None),
             ("dims", "Cotas", "Medir de punta a punta. Las cotas se cambian en el árbol", ("Medir",), None),
             ("flange", "Doblar", "Una pestaña en un borde, por una línea, o la chapa entera desde su perfil", ("90°",), None), ("bends", "Pliegues", "La lista de pliegues, en su orden", ("88",), None),
             ("unfold", "Desplegar", "La chapa abierta, para VECTOR o DXF", (), None), ("review", "Revisar", "Lo que hay que mirar antes de cortar", ("88 avisos",), None),
             ("shop", "Taller", "Piezas para láser, y peso y centro", ("Láser",), None),
             ("w_lines", "Líneas", "El esqueleto: líneas en el espacio, con su largo", ("88",), None), ("w_members", "Trozos", "Perfiles, cartelas, tapas, pies y placas", ("88",), None),
             ("w_corners", "Esquinas", "Cómo se encuentran dos trozos", ("Inglete",), None), ("w_beads", "Soldar", "Dónde se suelda, y con qué grosor", ("88",), None),
             ("w_after", "Después", "Lo que se hace con la pieza ya soldada", ("88",), None), ("w_list", "Lista", "Qué cortar y cómo sacarlo de las barras", (), None),
             ("line", "Línea", "Punto a punto; escribe el largo (L)", (), None), ("rect", "Rectángulo", "Escribe 60 × 40 (R)", (), None),
             ("circle", "Círculo", "Centro y diámetro (C)", (), None), ("arc", "Arco", "Inicio, final y por dónde pasa (A)", (), None),
             ("polygon", "Polígono", "Centro y una esquina (Y)", (), None), None, ("touch", "Retocar", "Recortar una línea o redondear una esquina", ("Redondear",), None), None,
             ("cota", "Cota", "Le pone una medida a lo elegido (D)", ("Faltan 8",), None), ("rules", "Restricciones", "Lo que sujeta el croquis", ("88",), None), None,
             ("magnet", "Imán", "Se pega a puntos, ejes y rejilla (Ctrl+U)", ("0,5 mm",), None), ("more", "Más", "Lo demás de Forms", (), None))

    # ------------------------------------------------------------ montar
    def build(self) -> None:
        v = self.view
        self.ui, self.mine, self.task, self.used, self._menu = None, [], "", {}, None
        self.kind, self._doc, self.pad, self._seen, self._row_now = "", None, (0, 0, 0, 0), None, None
        self.hole = QRect()
        self.add_tasks([t and (t[0], tr(t[1]), tr(t[2]), t[3], None) for t in self.specs])
        self._row()
        self._head()
        self._card()
        self._views()
        self._fold_views()
        self.page = QWidget()
        self.p_lay = QVBoxLayout(self.page)
        self.p_lay.setContentsMargins(0, 0, 7, 0)
        self.p_lay.setSpacing(8)
        self.panel.box.addWidget(self.page, 1)
        v.docChanged.connect(self.follow)
        self._undo.append(lambda: v.docChanged.disconnect(self.follow))
        # el viaje de vuelta («Volver a…»), en su propio grupo
        g = self.note = Group(v, tr("Aviso"))
        h = QHBoxLayout(g)
        h.setContentsMargins(4, 0, 4, 0)
        h.addWidget(self.take(v.ui.trip))
        self.extra.append(g)
        self.ready = True
        self.at = "tree"
        self.panel.title.setText(self.title("tree"))
        self.follow()

    def _row(self) -> None:
        g = self.row = Group(self.view, tr("Herramientas"))
        g.cut, g.square = 14, True
        self.row_lay, self.tb, info = None, {}, _named(self.view)
        for kind, row in ROWS.items():
            for task, tools in row.items():
                if len(tools) < 2:
                    continue
                for k in tools:
                    if (kind == "sketch", k) in self.tb:
                        continue
                    sk = kind == "sketch"
                    word = RULES[k] if k in RULES else {"trim": "Recortar", "round": "Redondear"}.get(k) if sk else LONG.get(k) or WORD.get(k) or info[k][0]
                    b = B.ToolButton(ROW_ICON[sk, k], tr(word), self._keys(k, sk, kind), self.env, tr(info[k][1]) if k in info and not sk else tr(word))
                    self.tb[sk, k] = b
                    b.setParent(g)
                    b.clicked.connect(lambda _=False, k=k: self.pick(k))
        self.rest = B.ToolButton("mas", tr("Más"), "", self.env, tr("Lo demás de esta tarea"))
        self.rest.setParent(g)
        self.rest.clicked.connect(lambda: self._pop(self._fill_rest, self.rest))
        self.left_out: list = []
        self.extra.append(g)

    @staticmethod
    def _keys(k: str, sketch: bool, kind: str) -> str:
        from actions import bind as AB
        aid = SK_ACTION.get(k) if sketch else (FAP.ACTION.get(k) if kind == "asm" else FPN.Ui.action_of(k))
        ks = AB.keys_for("forms." + aid) if aid else ()
        return str(ks[0]).replace("Ctrl+Shift", "Ctrl Mayús").replace("Shift", "Mayús").replace("+", " ") if ks else ""

    def _head(self) -> None:
        """«Croquis 1 · Cancelar · Terminar»: en el sitio del selector."""
        g = self.head = Group(self.view, tr("Lo que estás editando"))
        self.brief = False
        g.cut, g.square = 14, True
        h = QHBoxLayout(g)
        h.setContentsMargins(14, 0, 5, 0)
        h.setSpacing(0)
        self.h_name = QLabel()
        self.h_front = B.ToolButton("de_frente", tr("De frente"), "Ctrl+8", self.env, tr("Vuelve a mirar el croquis de frente, si lo has girado"))
        self.h_front.clicked.connect(lambda: self.view.sketch_front())
        self.h_no = B.ToolButton("dejarlo", tr("Cancelar"), "Esc", self.env, tr("Lo deja como estaba al abrirlo"))
        self.h_yes = B.ToolButton("terminar", tr("Terminar"), tr("Intro"), self.env, tr("Se queda con lo hecho"))
        self.h_no.clicked.connect(lambda: self.view.cancel_sketch() if self.view.skt else self.view.inside and self.view.inside.cancel())
        self.h_yes.clicked.connect(lambda: self.view.finish_sketch() if self.view.skt else self.view.inside and self.view.inside.finish())
        h.addWidget(self.h_name)
        h.addSpacing(16)
        h.addWidget(self.h_front)
        h.addWidget(self.h_no)
        h.addWidget(self.h_yes)
        self.extra.append(g)

    def _card(self) -> None:
        """Lo que sale al pulsar un tipo que no es el del archivo abierto: nunca cambia nada solo."""
        g = self.card = Group(self.view, tr("Otro tipo"))
        lay = QVBoxLayout(g)
        lay.setContentsMargins(16, 12, 16, 14)
        lay.setSpacing(8)
        self.c_title, self.c_text = QLabel(), QLabel()
        self.c_title.setStyleSheet(f"{T.ui_css(T.UI_TITLE)} font-size: 17px; font-weight: 600; color: {T.TEXT_STRONG};")
        self.c_text.setStyleSheet(f"{T.ui_css(T.UI_TEXT)} font-size: 14px; color: {T.TEXT_SOFT};")
        lay.addWidget(self.c_title)
        lay.addWidget(self.c_text)
        h = QHBoxLayout()
        h.setSpacing(8)
        self.c_new, self.c_with, self.c_open = QPushButton(), QPushButton(tr("Nuevo con esta pieza")), QPushButton(tr("Abrir una…"))
        self.c_new.clicked.connect(lambda: self._card_do(self._new))
        self.c_with.clicked.connect(lambda: self._card_do(self.view.new_assembly_with))
        self.c_open.clicked.connect(lambda: self._card_do(self.view.open_dialog))
        for b in (self.c_new, self.c_with, self.c_open):
            b.setCursor(Qt.PointingHandCursor)
            b.setStyleSheet(f"QPushButton {{ {T.ui_css(T.UI_TEXT)} font-size: 14px; font-weight: 600; min-height: 34px; padding: 0 12px; border: 1px solid {T.SURFACE_3};"
                            f" border-radius: 9px; background: {T.SURFACE_3}; color: {T.TEXT_STRONG}; }} QPushButton:hover {{ border-color: {T.EDGE_HOVER}; }}"
                            f" QPushButton:focus {{ border-color: {T.TEXT_STRONG}; }}")
            h.addWidget(b)
        h.addStretch(1)
        lay.addLayout(h)
        self.ask = ""
        self.extra.append(g)

    def _views(self) -> None:
        """Las vistas, a la derecha del nombre. Con la ventana partida no hay nombre al lado: están en «Más»."""
        box = self.v_box = QWidget()
        h = QHBoxLayout(box)
        h.setContentsMargins(2, 0, 2, 0)
        h.setSpacing(2)
        h.addWidget(_line(True, 24))
        h.addSpacing(4)
        self.v_btn = {}
        for k, text, name in VIEWS:
            b = self.v_btn[k] = ViewBtn(text, name)
            b.clicked.connect(lambda _=False, k=k: self.look(k))
            h.addWidget(b)
        box.hide()
        self.fc.left.layout().addWidget(box)

        def back():
            try:
                self.fc.left.layout().removeWidget(box)
                box.hide()
                box.setParent(None)
                box.deleteLater()
            except RuntimeError:                                          # el marco entero ya se ha quitado
                pass
        self._undo.append(back)

    def _fold_views(self) -> None:
        """Con cinco tipos y la ventana estrecha, las seis vistas se pliegan en una: «3D ▾»."""
        b = self.v_fold = ViewBtn("3D ▾", "")
        b.setToolTip(tr("Vistas"))
        b.setAccessibleName(tr("Vistas"))
        b.clicked.connect(lambda: self._pop_views())
        self.v_box.layout().addWidget(b)
        b.hide()

    def _pop_views(self) -> None:
        m = QMenu(self.v_fold)
        self._menu_views(m)
        m.exec(self.v_fold.mapToGlobal(QPoint(0, self.v_fold.height() + 6)))

    def _menu_views(self, m: QMenu) -> None:
        now = self._view_now()
        for k, text, name in VIEWS:
            a = m.addAction(tr("Perspectiva" if k == "persp" else text), lambda k=k: self.look(k))
            a.setCheckable(True)
            a.setChecked(k == now)

    def _view_now(self) -> str:
        lay = self.ui.viewer.layout3d
        return "quad" if lay.mode == "quad" else getattr(lay.cams[lay.active], "view", "")

    def narrow(self) -> bool:
        return self.view.window().width() < NARROW

    # ------------------------------------------------------------ lo prestado de la que se ve
    def mute(self, w) -> None:
        """Escondido mientras dure el marco; lo que FORMS le pida entretanto se cumple al volver."""
        want = [not w.isHidden()]
        w.hide()
        self._undo.append(lambda: w.setVisible(want[0]))                  # al deshacer va el último: ya sin lo de abajo
        self.put(w, "setVisible", lambda on: want.__setitem__(0, bool(on)))
        self.put(w, "show", lambda: want.__setitem__(0, True))
        self.put(w, "hide", lambda: want.__setitem__(0, False))

    def _mount(self, ui) -> None:
        outer, self._undo = self._undo, []
        self.ui = ui
        v, vw = ui.v, ui.viewer
        self._undo.append(lambda: self._old(ui))
        for w in (ui.ctx, ui.ctx2, ui.tool_area, *((ui.draw_area,) if ui.draw_area else ()), ui.bar, ui.views, ui.nav, *((ui.weld.tools,) if ui.weld else ()), *((ui.sk_head,) if ui.sk_head else ())):
            self.mute(w)
        self.put(ui, "fit_options", lambda: None)
        self._panel_of(ui)
        # los avisos y medidas que flotan, en el hueco que dejan los grupos
        place = ui.place

        def placed():
            place()
            self._floating()
        self.put(ui, "place", placed)
        views = ui._views
        self.put(ui, "_views", lambda: (views(), self.soon.start()))
        self.put(ui, "flip_magnet", lambda f=ui.flip_magnet: (f(), self.soon.start()))
        aim = vw._fit_views

        def fitted(only=None):
            aim(only)
            self._aim(vw)
        self.put(vw, "_fit_views", fitted)
        self.put(vw, "cube_off", (0, 0))
        self._undo.append(lambda: ui.work.layout().setContentsMargins(0, 0, 0, 0))
        vw.installEventFilter(self)
        links = ((v.toolChanged, self.tool_changed), (v.changed, self._changed), (vw.chosen, self._chosen))
        for sig, fn in links:
            sig.connect(fn)
        self._undo.append(lambda: (vw.removeEventFilter(self), [sig.disconnect(fn) for sig, fn in links]))
        self.mine, self._undo = self._undo, outer
        self.panel.setStyleSheet(self._css())
        ui.options()
        self._again = True
        self._row_now = None

    def _panel_of(self, ui) -> None:
        """El panel de la derecha, entero, dentro del del marco: las casillas de la herramienta y, debajo, el árbol con lo suyo."""
        r = self.take(ui.right)
        r.setMinimumWidth(0)
        r.setMaximumWidth(16777215)
        m = r.layout().contentsMargins()
        r.layout().setContentsMargins(0, 0, 0, 0)
        name = r.objectName()
        r.setObjectName("mcForms")
        self._undo.append(lambda: (r.setFixedWidth(322), r.layout().setContentsMargins(m), r.setObjectName(name)))
        head = ui.r_title if hasattr(ui, "r_title") else ui.title
        say = head.setText
        self.names = {"": head.text()}
        self.hide_for_now(head)

        def text(t):
            say(t)
            self.names[""] = t
            self.panel.title.setText(self.title("tree"))
        self.put(head, "setText", text)
        if hasattr(ui, "ops_lbl"):
            self.mute(ui.ops_lbl)                                         # el título ya lo dice; «Agrupar», con clic derecho y en «Más»
        fold = ui.folds[0]
        for w in (fold.strip, fold.pin_btn, fold.fold_btn):
            if w is not None:
                self.hide_for_now(w)
        was = fold._open
        self.put(fold, "set_open", lambda on, remember=True: self.open("tree") if on else self.close())
        self.put(fold, "toggle", lambda: self.press("tree"))
        self.put(fold, "is_open", lambda: self.at == "tree")
        self.put(fold, "touch", lambda: None)
        self._undo.append(lambda: (setattr(fold, "_open", was), fold._apply()))
        opts = self.opts = QWidget()
        if hasattr(ui, "opt_lay"):
            lay = Flow(opts, 6)
            self.put(ui, "opt_lay", lay)
            self.put(ui, "_opt_tool", None)
            self.put(ui, "opt_w", {})
            fill = ui.options

            def options():
                fill()
                if v_tool(ui) in GO:                                      # su botón ya está en la tarjeta: uno por panel
                    ui.apply_btn.hide()
                if v_tool(ui) == "hole":                                  # el diámetro y el fondo también: aquí, solo la pista
                    for w in qt_gc.widgets(lay)[1:]:
                        w.hide()
                self._wrap(lay)
            self.put(ui, "options", options)
            main, props = ui.apply_btn, ui._fill_props

            def filled():
                props()
                self._sections(ui)
                self.soon.start()
            self.put(ui, "_fill_props", filled)
            self._undo.append(lambda low=ui.tree.minimumHeight(), high=ui.tree.maximumHeight(): (ui.tree.setMinimumHeight(low), ui.tree.setMaximumHeight(high)))
        else:
            lay = QVBoxLayout(opts)
            lay.setContentsMargins(0, 0, 0, 0)
            self.take(ui.hint)
            al, wrap = ui.hint.alignment(), ui.hint.wordWrap()
            ui.hint.setAlignment(Qt.AlignLeft)
            ui.hint.setWordWrap(True)
            self._undo.append(lambda: (ui.hint.setAlignment(al), ui.hint.setWordWrap(wrap)))
            lay.addWidget(ui.hint)
            ui.hint.show()
            main, fill = ui.main, ui.options
            self.put(ui, "options", lambda: (fill(), main.setVisible(not main.isHidden() and v_tool(ui) not in FAP.JOIN)))      # al unir, el botón ya está en su tarjeta
        self.p_lay.addWidget(opts)
        self.p_lay.addWidget(self.take(main))
        self.p_lay.addWidget(r, 1)
        r.show()
        self._undo.append(lambda: (self.p_lay.removeWidget(opts), opts.hide(), opts.setParent(None), opts.deleteLater()))
        if ui.weld:                                                       # soldada: el árbol se ve siempre, y debajo lo de cada tarea
            box, i = r.layout(), r.layout().indexOf(ui.std)
            box.takeAt(i)
            box.insertWidget(1, ui.std)                                   # el árbol mide lo que se le da en `_heights`: el resto, para la tarea
            self._undo.append(lambda: (box.removeWidget(ui.std), box.addWidget(ui.std, 1), ui.area.show()))
            show = ui.weld.show

            def shown():
                show()
                both = ui.weld.on and v_tool(ui) not in ("mass", "laser") and ui.weld.tab != "after"
                if both:
                    ui.std.show()
                ui.area.setVisible(not both)
                self.names[""] = "Trozos" if both else self.names[""]
                self.panel.title.setText(self.title("tree"))
            self.put(ui.weld, "show", shown)
            pick = ui.weld.pick

            def picked(on):
                pick(on)
                if not on:                                                # deja de ser soldada: vuelve lo de debajo del árbol
                    ui.area.show()
            self.put(ui.weld, "pick", picked)

    def _sections(self, ui) -> None:
        """Material, Color y Parámetros se pliegan, y se quedan como los dejas."""
        ws, box = qt_gc.widgets(ui.p_lay), getattr(ui, "color_box", None)
        at = [(i, w) for i, w in enumerate(ws) if w is not None]
        end = next((i for i, w in at if w is getattr(ui, "sel_lbl", None)), len(ws))
        head = {w.text(): i for i, w in at if isinstance(w, QLabel) and w.objectName() == "fmLbl"}
        color = next((i for i, w in at if w is box), None)
        v, out = self.view, []
        if tr("MATERIAL") in head:
            i = head[tr("MATERIAL")]
            stop = color if color is not None and color > i else end
            names = v.material_names(None if v.mat_all or not v.chosen_bodies() else v.chosen_bodies())
            out.append(("mat", i, ws[i], ws[i + 1:stop], ", ".join(names) if names and all(names) else tr("Sin material")))
        if color is not None:
            stop = min(i for i in (*head.values(), end, len(ws)) if i > color)
            out.append(("color", color, box.title, ws[color:stop], ""))
        if tr("PARÁMETROS") in head:
            i = head[tr("PARÁMETROS")]
            out.append(("params", i, ws[i], ws[i + 1:], next((r["name"] for r in SZ.rows(v.part) if r["id"] == v.part["sizes"]["now"]), "") or str(len(v.part["params"]) or "")))
        for key, i, title, inside, note in reversed(out):
            on = str(self.fc.shell.s.value(self._key("sec_" + key), "0")) == "1" or key == "color" and v.tool == "bucket"      # con el bote en la mano, los colores a la vista

            def keep(open_, key=key):
                self.fc.shell.s.setValue(self._key("sec_" + key), "1" if open_ else "0")
                self._heights()
            title.hide()
            sec = Section(title.text(), [w for w in inside if w is not None], note, on, keep, box.other if key == "color" else None)
            sec.key = key
            ui.p_lay.insertWidget(i, sec)

    @staticmethod
    def _wrap(lay) -> None:
        """Un rótulo más ancho que el panel, en las líneas que haga falta."""
        ws = qt_gc.widgets(lay)
        for i, w in enumerate(ws):
            if isinstance(w, QLabel):
                w.ensurePolished()
                alone = i == 0 and len(ws) > 1 and isinstance(ws[1], QLabel)       # la pista, en su línea; las casillas, debajo
                if alone or QFontMetricsF(w.font()).horizontalAdvance(w.text()) > 262:
                    w.setWordWrap(True)
                    w.setFixedWidth(280)
                    w.setFixedHeight(w.heightForWidth(280))

    def _old(self, ui) -> None:
        """Lo último al devolver: FORMS vuelve a repartir lo suyo como está ahora."""
        if ui is not self.view.ui and (self.view.asm is None or ui is not self.view.asm.ui):
            return                                                        # un ensamblaje que ya se ha cerrado
        if hasattr(ui, "opt_lay"):
            ui._opt_tool = None
            ui._fill_props()                                              # sin los apartados que se pliegan
        ui._tool(ui.v.tool)
        ui.sync()
        ui.place()
        ui.fit_bar()
        QTimer.singleShot(0, ui, ui.fit)

    def _unmount(self) -> None:
        for f in reversed(self.mine):
            try:
                f()
            except RuntimeError:                                          # la vista de ese ensamblaje ya no existe
                pass
        self.mine, self.ui = [], None

    def follow(self, *_a) -> None:
        """Se ha abierto otra cosa, o se ha pasado de la pieza a un ensamblaje."""
        if not self.ready:
            return
        now = self.view.front.ui
        if now is not self.ui:
            if self.ui is not None:
                self._unmount()
            self._mount(now)
        self._kinds()
        self.soon.start()

    # ------------------------------------------------------------ qué es lo abierto
    def is_sheet(self) -> bool:
        p = self.view.part
        return any(f["type"] in ("flange", "bend", "fold") and not f.get("off") for f in p["features"]) or bool(self.view.ui.sheet.sheet) and any(f["type"] == "import" for f in p["features"])

    def real(self) -> str:
        v = self.view
        return "asm" if v.asm is not None else "weld" if v.part.get("weld") is not None else "sheet" if self.is_sheet() else "surf" if FR.has(v.part) else "piece"

    def _kinds(self) -> None:
        """El selector se pone solo en el tipo del archivo abierto."""
        k, d = self.real(), id(self.view) if self.view.inside else self.view.front.s.doc["id"]
        if (k, d) != (self.kind, self._doc):
            self.kind, self._doc = k, d
            self.set_part(k)
            self.task, self.ask = "", ""
            self.tool_changed(self.front.tool)
        elif self.part != k and not (self.part in FLAT and k in FLAT):
            self.set_part(k)

    @property
    def front(self):
        return self.view.front

    def bar_of(self) -> str:
        return "sketch" if self.view.asm is None and self.view.skt else self.part

    def away(self) -> list[str]:
        mine = {"select", "more", *BARS[self.bar_of()]} | {"magnet"}
        if self.bar_of() == "surf":                                       # «Estirar» se suelta con «Hecho» o pulsándolo otra vez
            mine.discard("select")
        if not self.is_jewel():
            mine -= set(JW.TOOLS)
        return [s[0] for s in self.specs if s and s[0] not in mine]

    def is_jewel(self) -> bool:
        """«Diseño libre» de Joyería (D-539): la pieza abierta es una joya."""
        return getattr(self.view, "is_jewel", lambda: False)()

    def _jewel_on(self):
        return getattr(self.ui, "jw_panel", None)

    def width_of(self, key: str) -> int:
        return max(super().width_of(key), 372) if self._jewel_on() else super().width_of(key)

    def need_h(self, w: int) -> int:
        """Con «Añadir» o «Piedra», lo que ocupan; lo demás, todo el alto."""
        p = self._jewel_on()
        if not p:
            return super().need_h(w)
        area = self.ui.area
        low = p.layout().totalHeightForWidth(max(area.viewport().width() - 4, 200))
        return self.panel.height() - area.viewport().height() + low + 14 if area.viewport().height() > 40 else super().need_h(w)

    def part_of(self, key: str) -> str:
        return ""                                                         # «Taller» y «Colocar» valen para varios: manda lo abierto

    def choose(self, part: str) -> None:
        v, k = self.view, self.real()
        self.ask = ""
        if part == k or part in FLAT and k in FLAT:                       # la misma pieza, vista como chapa, como pieza o por su superficie
            self.set_part(part)
            self.task = ""
            v.set_tool(FR.TOOL if part == "surf" else "select") if v.asm is None and v.tool != (FR.TOOL if part == "surf" else "select") else None
            if part == "sheet" and k == "piece":
                v.ui.say(NEED)
        else:
            self.ask = part
            word, new = CARD[part]
            name = "" if v.front.fresh else v.front.s.doc["name"]
            self.c_title.setText(tr(word))
            self.c_text.setText(tr("{} se queda como está.").format(name) if name else tr("Empieza una o abre una guardada."))
            self.c_new.setText(tr(new))
            self.c_with.setVisible(part == "asm" and bool(v.part["features"]))
            self.c_open.setText(tr("Abrir uno…") if part == "asm" else tr("Abrir una…"))
        self.sync()

    def _card_do(self, fn) -> None:
        self.kept, self.ask = self.ask, ""
        self.card.hide()
        fn()
        self.follow()

    def _new(self) -> None:
        v, k = self.view, self.kept
        {"weld": v.new_weld, "asm": v.new_assembly}.get(k, v.new_doc)()
        if k == "surf" and self.real() == "piece":
            self.follow()
            self.choose("surf")
        if k == "sheet" and self.real() == "piece":
            self.follow()
            self.set_part("sheet")
            v.ui.say("Haz antes la base: un dibujo y «Empujar» con el espesor de la chapa. O trae un STEP plegado")

    # ------------------------------------------------------------ lo que pasa en FORMS
    def rows(self) -> dict:
        return ROWS[self.bar_of()]

    def tool_changed(self, tool: str) -> None:
        """Una tecla, un clic en la fila o el propio FORMS han cambiado de herramienta."""
        self._kinds()
        if self.bar_of() in ("piece", "surf") and tool in ("flange", "bend", "fold", "unfold"):
            self.set_part("sheet")
        elif self.bar_of() in ("piece", "sheet") and tool in FR.TOOLS:
            self.set_part("surf")
        elif self.part in ("sheet", "surf") and self.view.asm is None and not self.view.skt and any(tool in t for k, t in ROWS["piece"].items() if k not in ("shop", "draw")):
            self.set_part("piece")
        if tool == "select":
            if self.task not in ("rules", "w_after", "a_join", "a_add") or self.task not in self.rows():
                self.task = ""
        elif self.task not in self.rows() or tool not in self.rows()[self.task]:
            self.task = next((k for k, tools in self.rows().items() if tool in tools), "")
        if self.task:
            self.used[self.bar_of(), self.task] = tool
        if (getattr(self.ui, "opt_w", None) or tool == SKN.TOOL) and not self.at:               # las casillas están en el panel
            self.open("tree")
        self.soon.start()

    def _changed(self) -> None:
        self._kinds()
        if self.view.asm is None and not self.view.skt and self.task in ("rules", "touch"):
            self.task = ""
        self.soon.start()

    def _chosen(self, *_a) -> None:
        self.soon.start()

    # ------------------------------------------------------------ valores
    def value(self, key: str) -> str:
        if self.ui is None:
            return ""
        v = self.view
        if key == "magnet":
            vw = self.ui.viewer
            i = vw.layout3d.active
            return FPN.show(fine_step(vw.layout3d.cams[i].half * 2 / max(vw._rect(i)[3], 1))) if vw.magnet else tr("no")
        if key in ("cota", "rules", "touch"):
            L = v.v.open
            if key == "touch":
                return tr({"round": "Redondear"}.get(self.used.get(("sketch", "touch")), "Recortar"))
            if L is None:
                return ""
            if key == "rules":
                return str(len(L.sk["constraints"]))
            n = L.rep.dof if L.rep and L.rep.ok else None
            return "" if n is None else tr("Todas") if not n else tr("Falta 1") if n == 1 else tr("Faltan {}").format(n)
        if key == "draw":
            return str(sum(f["type"] == "sketch" for f in v.part["features"]) or "")
        if key in ("place", "volume", "combine", "dims", "shop"):
            t = self.used.get((self.bar_of(), key)) or ROWS.get(self.bar_of(), {}).get(key, ("",))[0]
            return tr(WORD.get(t) or _INFO()[t][0]) if t else ""
        d, w = v.ui.sheet, v.ui.weld
        if key == "flange":
            f = next((f for f in reversed(v.part["features"]) if f["type"] in ("flange", "bend")), None)
            a = f and f.get("angle", 90)
            return (f"{a:g}".replace(".", ",") + "°" if isinstance(a, (int, float)) else "") if f else ""
        if key == "bends":
            n = len((d.u or {}).get("bends") or ()) or sum(len(f["edges"] if f["type"] == "flange" else f.get("lines") or ()) - (f["type"] == "fold") for f in v.part["features"] if f["type"] in ("flange", "bend", "fold") and not f.get("off"))
            return str(n) if n else ""
        if key == "review":
            if d.fix.r is None:
                return ""
            n = len(d.fix.todo())
            return tr("1 aviso") if n == 1 else tr("{n} avisos").format(n=n) if n else tr("sin avisos")
        if key[:2] == "w_" and w.on:
            if key == "w_lines":
                return str(len(w.lines))
            if key == "w_members":
                return str(len(w.s["members"]) + len(w.s["plates"]))
            if key == "w_corners":
                try:
                    return tr({k: t.replace("A inglete", "Inglete") for k, t, _x in (*WP.PAIR, *WP.ONE)}.get(w._here()[1], "")) if w.corner else FT.DASH
                except (KeyError, IndexError):
                    return ""
            if key == "w_beads":
                return str(len(w.w["beads"])) if w.w["beads"] else FT.DASH
            if key == "w_after":
                n = sum(1 for f in v.part["features"] if f["type"] not in ("sketch", "helper"))
                return str(n) if n else FT.DASH
        if v.asm is not None:
            a = v.asm
            if key == "a_add":
                return str(len(a.doc["copies"]))
            if key == "a_join":
                return str(len(a.doc["joints"]))
            if key == "a_clash":
                return "" if a.hits is None or a.stale_hits else str(sum(not x["accepted"] for x in a.hits["pairs"]))      # los que quedan por mirar
        return ""

    def short(self, key: str, value: str) -> str:
        """Junto al dibujo, lo que se cuenta y el paso del imán; la herramienta y cómo es la esquina, en la ayuda."""
        return "" if key in ("place", "volume", "combine", "dims", "shop", "touch", "w_corners") else value

    def _group_icons(self) -> None:
        """Volumen, Combinar y Taller enseñan la última herramienta usada; el nombre no cambia."""
        bar = self.bar_of()
        for key in ("volume", "combine", "shop", "touch"):
            if key not in BARS.get(bar, ()):
                continue
            k = (bar == "sketch", self.used.get((bar, key)))
            name, b = ROW_ICON.get(k, self.icons[key]), self.bt[key]
            if b.icon_name != name:
                b.icon_name = name
                b.update()

    def is_on(self, key: str) -> bool:
        if key == "more":
            return self._menu is not None
        if key == "magnet":
            return False
        if key == "select":
            return not self.task and self.front.tool == "select"
        return key == self.task

    # ------------------------------------------------------------ pulsar
    def press(self, key: str) -> None:
        v, f = self.view, self.front
        self.ask = ""
        if key == "tree":
            self.close() if self.at == "tree" else self.open("tree")
            return
        if key == "more":
            self._pop(self.fill_more, self.bt["more"])
        elif key == "magnet":
            self.ui.flip_magnet()
        elif key == "select":
            self.task = ""
            f.set_tab("piezas") if f is v.asm else f.set_tool("select")
        elif key == "cota":
            v.sketch_dim()
        elif self.task == key:                                            # otra vez la misma: se recoge
            self.task = ""
            if f.tool != "select":
                f.set_tool("select")
        elif key == "rules":
            if f.tool != "select":
                f.set_tool("select")
            self.task = key
        elif key == "w_after":
            v.ui.weld.go("after")
            self.task = key
        elif key == "a_join":
            f.set_tab("unir")
            self.task = key
        elif key in ("bends", "review", "unfold"):
            self.task = key
            if f.tool != "unfold":
                f.set_tool("unfold")
            if f.tool == "unfold":
                if key != "unfold":
                    v.ui.sheet.fix.show_tab(key)
            self.task = key if f.tool == "unfold" else ""
        else:
            tools = self.rows()[key]
            t = self.used.get((self.bar_of(), key), tools[0])
            t = tools[0] if t in ("vector", "copy", "material") or key == "draw" else t    # lo que se hace de una vez no se repite solo
            self.task = key
            f.set_tool(t)
            if f.tool != t:
                self.task = ""
        self.sync()

    def pick(self, k: str) -> None:
        """Una herramienta de la fila."""
        f = self.front
        if k in RULES and self.bar_of() == "sketch":
            self.view.sketch_constrain(k)
        elif k in SKN.PLANES:
            self.view.enter_sketch(SKN.PLANES[k][0])
        else:
            f.set_tool("select" if k == f.tool and k not in ("vector", "copy") else k)
        self.sync()

    def look(self, k: str) -> None:
        """Una vista con nombre. Con las cuatro puestas, vuelve a una sola."""
        if k == "quad":
            self.ui.set_mode("single" if self.ui.viewer.layout3d.mode == "quad" else "quad")
        else:
            if self.ui.viewer.layout3d.mode == "quad":
                self.ui.set_mode("single")
            self.ui.look(k)
        self.place()
        QTimer.singleShot(0, self, self.refit)
        self.sync()

    def _pop(self, fill, b) -> None:
        m = QMenu(b)
        fill(m)
        self._menu = m
        b.set_on(True)
        z, side = m.sizeHint(), self.pen_side()
        m.exec(b.mapToGlobal(QPoint(b.width() + 8, 0) if side == "left" else QPoint(-z.width() - 8, 0) if side else QPoint(0, -z.height() - 12)))
        self._menu = None
        self.soon.start()

    def _fill_rest(self, m: QMenu) -> None:
        for k in self.left_out:
            m.addAction(self.tb[self.bar_of() == "sketch", k].word(), lambda k=k: self.pick(k))

    # ------------------------------------------------------------ el panel
    def title(self, key: str) -> str:
        t = getattr(self, "names", {}).get("", "")
        same = {tr("Árbol y propiedades"): "Operaciones", tr("Piezas y uniones"): "Piezas", tr("Árbol"): "Trozos"}
        return tr(same.get(t, t))

    PIN = True

    def starting(self) -> bool:
        """Con el inicio delante: aún no hay nada que enseñar en el árbol."""
        return self.ui is self.view.ui and not self.ui.empty.isHidden()

    def has_panel(self) -> bool:
        return not self.starting()

    def has_sel(self) -> bool:
        return self.view.inside is None and self.bar_of() != "sketch"

    def showing(self) -> bool:
        return super().showing() and not self.view.why

    def editing(self) -> str:
        """Lo que se edita aparte: un croquis, o una pieza dentro de su ensamblaje."""
        v = self.view
        if v.asm is None and v.skt:
            return v.op_name(v.skt["fid"])
        return tr("Editando «{}»").format(v.inside.name) if v.inside else ""

    # ------------------------------------------------------------ colocar
    def _fill_row(self, cls: str, vertical: bool, bare: bool, room: int = 0) -> None:
        """`room`: con tan poco sitio que ni sin las teclas cabe, lo último pasa a «···»."""
        sk = self.bar_of() == "sketch"
        now = (self.bar_of(), self.task, cls, vertical, bare, room)
        if now == self._row_now:
            return
        self._row_now = now
        if self.row_lay is not None:
            while self.row_lay.count():
                self.row_lay.takeAt(0)
            QWidget().setLayout(self.row_lay)
        lay = self.row_lay = (QVBoxLayout if vertical else QHBoxLayout)(self.row)
        lay.setContentsMargins(5, 5, 5, 5)
        lay.setSpacing(0)
        items = self.rows().get(self.task, ())
        mine = [(sk, k) for k in items]
        for b in (*self.tb.values(), self.rest):
            b.set_mode(cls)
            b.hint = "" if bare else b.key_hint
            b.setMinimumWidth(0)
            b.setMaximumWidth(16777215)
            b.hide()
        while room and mine and sum(self.tb[k].sizeHint().width() for k in mine) + 10 + (self.rest.sizeHint().width() if len(mine) < len(items) else 0) > room:
            mine.pop()
        self.left_out = list(items[len(mine):])
        wide = max((self.tb[k].sizeHint().width() for k in mine), default=0)
        for k in mine:
            if vertical:
                self.tb[k].setFixedWidth(wide)
            lay.addWidget(self.tb[k])
            self.tb[k].show()
        if self.left_out:
            lay.addWidget(self.rest)
            self.rest.show()
        lay.activate()

    def has_row(self) -> bool:
        return len(self.rows().get(self.task, ())) > 1

    def dress(self, level: int, cls: str) -> None:
        """Lo que se edita, en el sitio del selector: 1 sin teclas y 2, además, sin repetir el nombre, que está en el panel."""
        if self.sel is not self.head:
            return super().dress(level, cls)
        for b in (self.h_front, self.h_no, self.h_yes):
            b.set_mode({"pick_touch": "pick_touch_slim"}.get(cls, "pick_slim") if level else cls)
        self.h_name.setVisible(level < 2)
        lay = self.head.layout()
        lay.setContentsMargins(14 if level < 2 else 5, 0, 5, 0)
        lay.itemAt(1).spacerItem().changeSize(16 if level < 2 else 0, 0)
        lay.invalidate()

    def _brief(self, on: bool) -> None:
        """El botón de terminar, con una palabra corta donde la entera no cabe; la entera, en la ayuda."""
        word = tr("Salir del croquis") if self.view.skt else tr("Terminar")
        self.h_yes.set_word(tr("Hecho") if on else word)
        self.h_yes.setToolTip(f"{word}: " + tr("Se queda con lo hecho") if on else tr("Se queda con lo hecho"))
        self.h_yes.setAccessibleName(f"{word}, {self.h_yes.key_hint}")
        self.head.layout().invalidate()
        self.brief = on

    def _place_sel(self, d: dict) -> int:
        """El selector, o en su sitio lo que se está editando; y la fila de herramientas encima de las tareas."""
        cls = {"pen": "pick_pen", "touch": "pick_touch"}.get(self.fc.mode, "pick")
        up, side, r = super()._place_sel(d), self.pen_side(), d["r"]
        if self.editing():
            had, sel, picks = self.has_sel, self.sel, self.picks
            self.sel, self.has_sel = self.head, lambda: True
            try:
                self._brief(False)
                up = super()._place_sel(d)
                if up and not side:                           # por unas letras no se va abajo, lejos de donde se busca
                    self._brief(True)
                    up = super()._place_sel(d)
                    if up:
                        self._brief(False)
                        up = super()._place_sel(d)
            finally:
                self.sel = sel
                del self.has_sel
        g = self.head if self.editing() else self.sel
        if not self.has_row():
            self.row.setGeometry(self.bar.x(), self.bar.y(), 0, 0)
            return up
        room, bare = r.width() - 2 * EDGE_GAP, self.fc.mode in ("pen", "touch")
        self._fill_row(cls, bool(side), bare)
        if not side and not bare and self.row_lay.sizeHint().width() > room:
            self._fill_row(cls, False, True)
        if not side and self.row_lay.sizeHint().width() > room:
            self._fill_row(cls, False, True, room)
        z = self.row_lay.sizeHint()
        if side:
            x = self.bar.geometry().right() + 7 if side == "left" else self.bar.x() - 6 - z.width()
            self.row.setGeometry(x, self.bar.y(), z.width(), z.height())
            return up
        w = min(z.width(), room)
        x = max(r.left() + EDGE_GAP, min(self.bar.x() + (self.bar.width() - w) // 2, r.right() + 1 - EDGE_GAP - w))
        self.row.setGeometry(x, self.bar.y() - z.height() - 6, w, z.height())
        self._row_h = z.height()
        if up:
            g.move(g.x(), g.y() - z.height() - 6)
        return up + z.height() + 6

    def side_w(self) -> int:
        return self.bar.width() + (6 + self.row.width() if self.has_row() else 0)

    def place(self) -> None:
        if self.ready and self.ui is not None:
            super().place()
            if not self.view.isVisible():                      # se ha ido a otro módulo con una herramienta en la mano
                for g in self.extra:
                    g.hide()

    def bleed(self) -> bool:
        """El lienzo, hasta los bordes y por debajo de los grupos. Con cuatro vistas, un desplegado al lado o una tabla debajo, solo en el hueco."""
        ui = self.ui
        side = [ui.laser and ui.laser.pane, ui.laser and ui.laser.list, ui.sheet and ui.sheet.pane, ui.sheet and ui.sheet.list, ui.weld and ui.weld.table, getattr(ui, "table", None)]
        return ui.viewer.layout3d.mode != "quad" and not any(w is not None and not isinstance(w, bool) and not w.isHidden() for w in side)

    def lay_extra(self, d: dict, show: bool, m: list) -> None:
        r, note = d["r"], not self.view.ui.trip.isHidden() and self.view.asm is None
        self.row.setVisible(show and self.has_row())
        self.head.setVisible(show and bool(self.editing()))
        a = max(r.left() + m[0], d["left"] if not self.pen_side() else 0)
        b = r.right() + 1 - (m[2] if show else 0)
        top = d["top"]
        g = self.head if self.editing() else self.sel
        if self.host is self.view and g is not None and g.y() < r.top() + 60:
            top = max(top, g.geometry().bottom() + 7)
        if self.ask and self.has_sel():
            self.card.adjustSize()
            z = self.card.layout().sizeHint()
            w = max(z.width(), 300)
            above = self.sel.y() > r.center().y()
            self.card.setGeometry(max(r.left() + 6, min(self.sel.x(), r.right() - w - 6)), self.sel.y() - z.height() - 8 if above else self.sel.geometry().bottom() + 9, w, z.height())
        self.card.setVisible(show and bool(self.ask) and self.has_sel())
        if note:
            h = self.note.layout().sizeHint().height()
            self.note.setGeometry(a, top, max(200, b - a), h)
            top += h + 8
        self.note.setVisible(show and note)
        low = d["floor"] if self.has_row() or self.pen_side() else d["floor"] - getattr(self, "_row_h", 44) - 6     # abrir una tarea no mueve la pieza
        self.hole = QRect(a, top, max(1, b - a), max(1, d["floor"] - top))
        pad = (max(0, a - r.left()), max(0, top - r.top()), max(0, r.right() + 1 - b), max(0, r.bottom() + 1 - low)) if show else (0, 0, 0, 0)
        m[:] = [0, 0, 0, 0]
        full = self.bleed()
        box = self.ui.work.layout() if hasattr(self.ui, "work") else None
        out = (0, 0, 0, 0) if full else pad
        if box is not None and (box.contentsMargins().left(), box.contentsMargins().top(), box.contentsMargins().right(), box.contentsMargins().bottom()) != out:
            box.setContentsMargins(*out)
        self.pad_in = pad if full else (0, 0, 0, 0)
        vw = self.ui.viewer
        off = (self.pad_in[2], max(0, self.pad_in[1] - 6))
        if vw.cube_off != off:
            vw.cube_off = off
            vw.update()
        if (pad, full) != self.pad:
            self.pad = (pad, full)
            QTimer.singleShot(0, self, self.refit)
        self._floating()
        self.v_box.setVisible(self.view.isVisible() and self.alone() and not self.view.why and not self.fc.tucked)
        QTimer.singleShot(0, self, self._name_fits)

    def _name_fits(self) -> None:
        """El grupo del nombre se mide con las vistas dentro."""
        g = self.fc.left if self.fc.on else None
        if g is not None and g.layout() is not None:
            g.layout().invalidate()
            w = g.layout().sizeHint().width()
            if g.width() != w:
                self.fc.place()

    def _floating(self) -> None:
        """Avisos, medida y espera de FORMS, en el hueco que dejan los grupos."""
        ui = self.ui
        if ui is None or not self.showing():
            return
        vw = ui.viewer
        l, t, r, b = self.pad_in if hasattr(self, "pad_in") else (0, 0, 0, 0)
        w, h = vw.width(), vw.height()
        mid = l + (w - l - r) // 2
        low = h - (vw.mapTo(self.host, QPoint(0, 0)).y() + h - self.hole.bottom() - 1) if self.host.isAncestorOf(vw) else h - b
        low = min(h, low)
        tw = min(ui.toast.maximumWidth(), max(220, w - l - r - 40), ui.toast.fontMetrics().horizontalAdvance(ui.toast.text()) + 48)
        ui.toast.resize(tw, ui.toast.heightForWidth(tw))
        ui.toast.move(mid - tw // 2, low - ui.toast.height() - 12)
        ui.measure.move(max(l + 8, w - r - ui.measure.width() - 14), low - ui.measure.height() - 12 - (0 if ui.toast.isHidden() else ui.toast.height() + 8))
        ui.busy.move(mid - ui.busy.width() // 2, t + 10)
        if ui.weld and ui.weld.legend:
            ui.weld.legend.move(l + 10, t + 8)
        e = ui.empty
        if hasattr(e, "fit"):
            e.fit(w - l - r, max(120, low - t))
            e.move(l + max(0, (w - l - r - e.width()) // 2), t + max(0, (low - t - e.height()) // 2))
        else:
            e.move(mid - e.width() // 2, t + max(0, (low - t - e.height()) // 2))
        a = getattr(ui, "adder", None)
        if a is not None and not a.isHidden():
            wide = min(450, w - l - r - 16)
            a.setGeometry(max(l + 8, w - r - wide - 12), t + 8, wide, min(440, max(160, low - t - 20)))

    # --- la cámara
    def _aim(self, vw) -> None:
        """Al encajar, la pieza queda en medio del hueco y no debajo de los grupos."""
        l, t, r, b = getattr(self, "pad_in", (0, 0, 0, 0))
        w, h, lay = vw.width(), vw.height(), vw.layout3d
        if not (l or t or r or b) or lay.mode == "quad" or w < 50 or h < 50:
            self._seen = (self._where(vw), vw)
            return
        cam = lay.cams[lay.shown()[0]]
        cam.dist /= max(.2, min((w - l - r) / w, (h - t - b) / h))
        ax, mm = cam.axes(), 2 * cam.half / h
        cam.target = np.asarray(cam.target, float) - ax[0] * ((l - r) / 2 * mm) + ax[1] * ((t - b) / 2 * mm)
        self._seen = (self._where(vw), vw)

    @staticmethod
    def _where(vw) -> tuple:
        c = vw.layout3d.cams[vw.layout3d.active]
        return (round(c.dist, 3), *(round(float(x), 3) for x in c.target), round(c.yaw, 2), round(c.pitch, 2), vw.layout3d.mode)

    def refit(self) -> None:
        """Cambia el hueco: si la pieza estaba encajada, se vuelve a encajar; si no, se queda como la persona la dejó."""
        if self.ready and self.ui is not None:
            vw = self.ui.viewer
            if self._again or self._seen is None or self._seen == (self._where(vw), vw):
                self._again = False
                self.ui.fit()

    def zoom(self, what: str) -> None:
        ui = self.ui
        cam = ui.viewer.layout3d.cams[ui.viewer.layout3d.active]
        if what == "fit":
            ui.fit()
        elif what == "100":                                               # a su tamaño, con 96 puntos por pulgada
            px = max(1, ui.viewer._rect(ui.viewer.layout3d.active)[3])
            cam.dist = px / 2 / (96 / 25.4) / math.tan(math.radians(cam.fov) / 2)
            ui.viewer.update()
        else:
            ui.zoom(1.25 if what == "+" else 1 / 1.25)
        self.soon.start()

    # ------------------------------------------------------------ poner al día
    def sync(self) -> None:
        if not self.ready or self.ui is None:
            return
        super().sync()
        if self.solo or not self.fc.on:
            return
        shade, tone = self.fc.shade(self.env), self.fc.color(self.env)
        sk, tool = self.bar_of() == "sketch", self.front.tool
        for (s, k), b in self.tb.items():
            b.set_key(self.env, shade)
            b.set_on(s == sk and k == tool and k not in RULES)
        self._group_icons()
        for b in (self.rest, self.h_front, self.h_no, self.h_yes):
            b.set_key(self.env, shade)
        text = self.editing()
        self.h_name.setText(text)
        self.h_name.setStyleSheet(f"{T.ui_css(T.UI_TITLE)} font-size: 15px; font-weight: 600; color: {T.TECH if self.view.skt else T.TEXT_STRONG};")
        self.h_yes.set_on(bool(text))
        self.h_front.setVisible(bool(self.view.skt))
        self._brief(self.brief)
        inside = self.view.inside
        ok = self.view.skt is not None or inside is None or inside.ok.isEnabled()
        self.h_yes.setEnabled(ok)
        if inside is not None:
            inside.band.hide()                                            # lo dice arriba
        lay = self.ui.viewer.layout3d
        now = "quad" if lay.mode == "quad" else getattr(lay.cams[lay.active], "view", "")
        for k, b in self.v_btn.items():
            b.look(tone, k == now, self.fc.mode or "mouse")
            b.setVisible(not self.narrow())
        self.v_fold.word = (tr("3D") if now == "persp" else tr(next((t for k, t, _n in VIEWS if k == now), "3D"))) + " ▾"
        self.v_fold.look(tone, True, self.fc.mode or "mouse")
        self.v_fold.setVisible(self.narrow())
        self._heights()

    def _heights(self) -> None:
        """El árbol, con el alto de sus filas; debajo, lo elegido."""
        ui = self.ui
        if ui is not self.view.ui:
            return
        t, n = ui.tree, 0
        todo = [t.topLevelItem(i) for i in range(t.topLevelItemCount())]
        while todo:
            it = todo.pop()
            n += 1
            if it.isExpanded():
                todo += [it.child(i) for i in range(it.childCount())]
        high = max(1, n) * max(24, t.sizeHintForRow(0)) + 8
        if not (ui.weld.on and ui.weld.panel.isVisible()):                # crece con sus operaciones; lo de debajo conserva un tercio, o lo que ocupe si es menos
            room = ui.tree.height() + ui.area.height()
            ui.p_lay.activate()
            low = min(ui.props.sizeHint().height(), max(120, room // 3))
            t.setFixedHeight(max(80, min(high, room - low)))
            return
        room, part = self.panel.height(), 3
        if room < 640 and v_tool(ui) != "select":                         # en una pantalla baja, con una herramienta en la mano, manda lo suyo
            part = 5
        t.setFixedHeight(max(80, min(high, room // part if room > 200 else high)))

    def _css(self) -> str:
        tone, front = self.fc.color(self.env), self.front
        hit = {"touch": 44, "pen": 36}.get(self.fc.mode, 34) - 2
        own = self.view.styleSheet() + (front.styleSheet() if front is not self.view else "") + FIV.QSS
        return own + FT.css(tone, self.fc.mode) + f"""
QFrame#mcForms, QWidget#mcPanel QTreeWidget, QWidget#mcPanel QWidget#fmTools {{ background: transparent; border: 0; }}
QWidget#mcPanel QTreeWidget {{ {T.ui_css(T.UI_TEXT)} font-size: 14px; outline: 0; }}
QWidget#mcPanel QTreeWidget::item:selected {{ background: {T.SURFACE_4}; color: {T.TEXT_STRONG}; }}
QWidget#mcPanel QLabel#fmLbl {{ {T.ui_css(T.UI_TITLE)} font-size: 13px; font-weight: 600; letter-spacing: 0; color: {T.TEXT_SOFT}; padding-top: 4px; }}
QWidget#mcPanel QPushButton#mcSection, QWidget#mcPanel QPushButton#mcSection:checked {{ background: transparent; border: 1px solid transparent; border-radius: 9px; padding: 0; }}
QWidget#mcPanel QPushButton#mcSection:hover {{ background: {T.SURFACE_3}; }}
QWidget#mcPanel QPushButton#mcSection:focus {{ border-color: {T.TEXT_STRONG}; }}
QWidget#mcPanel QPushButton#mcSection QLabel#fmLbl {{ padding: 4px 0; }}
QWidget#mcPanel QLabel#fmHint {{ font-size: 13px; color: {T.TEXT_SOFT}; }}
QWidget#mcPanel QPushButton {{ min-height: {hit}px; padding: 0 8px; font-size: 13px; }}
QWidget#mcPanel QPushButton:checked {{ color: {T.TEXT_STRONG}; }}
QWidget#mcPanel QFrame#fwNine QPushButton {{ min-width: 12px; max-width: 12px; min-height: 12px; max-height: 12px; padding: 0; }}
QWidget#mcPanel QFrame#fmSeg QPushButton:checked, QWidget#mcPanel QFrame#fmStyle QPushButton:checked {{ background: {tone}; border-color: {tone}; color: {B.INK}; }}
QWidget#mcPanel QPushButton#fmPrimary, QWidget#mcPanel QPushButton#primary {{ background: {tone}; border-color: {tone}; color: {B.INK}; font-weight: 600; }}
QWidget#mcPanel QPushButton#fmLink, QWidget#mcPanel QPushButton#faLink {{ background: transparent; border-color: transparent; color: {T.TEXT_SOFT}; padding: 0 4px; }}
QWidget#mcPanel QLineEdit, QWidget#mcPanel QComboBox {{ min-height: {hit - 2}px; }}
"""

    def paint(self, _tone: str) -> None:
        self.panel.setStyleSheet(self._css())

    def drop(self) -> None:
        self.ready = False
        inside = self.view.inside
        if self.ui is not None:
            self._unmount()
        if inside is not None:
            inside.band.show()
        super().drop()
        self.view.ui.sync()                                               # lo que en el marco decía otra cosa

    # ------------------------------------------------------------ Más
    def fill_more(self, m: QMenu) -> None:
        """Lo que no está en la barra ni en el panel."""
        ui, info, bar = self.ui, _named(self.view), self.bar_of()
        words = {t[0]: t[1] for t in self.specs if t}

        def add(text, fn, checked=None, menu=m):
            a = menu.addAction(tr(text), fn)
            if checked is not None:
                a.setCheckable(True)
                a.setChecked(bool(checked))
        for k in self.hidden:
            add(words[k], lambda k=k: self.press(k), self.is_on(k))
        if self.hidden:
            m.addSeparator()
        if bar == "sketch":
            for k in ("coincident", "point_on"):
                add(RULES[k], lambda k=k: self.view.sketch_constrain(k))
            add("Línea auxiliar", self.view.flip_lines)
            add("Borrar lo elegido", self.view.sketch_delete)
            m.addSeparator()
        elif bar != "asm":
            if bar == "surf":
                sub = m.addMenu(tr("Próximamente"))
                for name, tip in FR.SOON:
                    a = sub.addAction(f"{tr(name)}: {tr(tip)}")
                    a.setEnabled(False)
            for name, tools in MORE:
                sub = m.addMenu(tr(name))
                for k in tools:
                    add(info[k][0], lambda k=k: self.view.set_tool(k), self.view.tool == k, sub)
            add("Editar el croquis", self.view.edit_sketch)
            add("Agrupar lo elegido", lambda: CUI.make_group(self.view))
            add("Borrar lo elegido", lambda: self.view.set_tool("erase"))
            if self.view.inside is not None:
                add("Proyectar una arista de otra pieza", lambda: self.view.set_tool("project"))
            m.addSeparator()
        else:
            add("Editar aquí la pieza", self.view.asm.edit_here)
            m.addSeparator()
        sub = m.addMenu(tr("Vistas"))
        lay = ui.viewer.layout3d
        for k, text, _s in VIEWS:
            add("Perspectiva" if k == "persp" else text, lambda k=k: self.look(k), lay.mode == "quad" if k == "quad" else lay.mode != "quad" and getattr(lay.cams[lay.active], "view", "") == k, sub)
        sub.addSeparator()
        add("Girar a la izquierda", lambda: ui.turn(-45), menu=sub)
        add("Girar a la derecha", lambda: ui.turn(45), menu=sub)
        sub = m.addMenu(tr("Archivo"))
        ui.fill_file(sub)
        add("Panel de la derecha", lambda: self.press("tree"), self.at == "tree")

    # ------------------------------------------------------------ «Vista»
    def view_marks(self) -> list:
        """El estilo, los materiales, las roscas y lo auxiliar."""
        ui, out = self.ui, []
        styles = {tr(t): k for k, t in FPN.STYLES}

        def style(k):
            ui.set_style(k)
            for t, b in (getattr(self.fc, "view_marks", None) or {}).items():        # es uno u otro: los demás se sueltan
                if t in styles:
                    b.blockSignals(True)
                    b.setChecked(styles[t] == k)
                    b.blockSignals(False)
                    b.update()

        def mark(text, on, fn, tip=""):
            c = QCheckBox(tr(text))
            c.setToolTip(tr(tip))
            c.setChecked(bool(on))
            c.toggled.connect(fn)
            out.append(c)
        for k, t in FPN.STYLES:
            mark(t, ui.style_btn[k].isChecked(), lambda _on, k=k: style(k), "Cómo se pinta. No cambia la pieza")
        mark("Ver materiales", ui.mat_btn.isChecked(), ui.v.show_materials, "Cada cosa con su material")
        if ui.THREADS_ON:
            mark("Roscas detalladas", FPR.threads() == "detail", lambda on: FPR.set_threads("detail" if on else "simple"), "La hélice de verdad en las modeladas. No cambia lo que se exporta")
            mark("Planos y ejes auxiliares", FPR.helpers(), self.view.see_helpers, "Lo que te sirve de apoyo y no es parte de la pieza")
        self._marks = out
        return out

    def eventFilter(self, obj, e):
        t = e.type()
        if t == QEvent.KeyPress and e.key() == Qt.Key_Tab and not e.modifiers():
            FP.tab([self])
            return True
        if t == QEvent.MouseButtonPress and e.button() == Qt.LeftButton:
            if self.ask:
                self.ask = ""
                self.soon.start()
            if self.front.tool == "select":
                self.touch()
        elif t == QEvent.Resize:
            self.soon.start()
            QTimer.singleShot(60, self, self.refit)
        return False


SK_ACTION = {"trim": "sketch.trim", "round": "sketch.round"}


def _INFO() -> dict:
    return _named(None)


def v_tool(ui) -> str:
    return ui.v.tool
