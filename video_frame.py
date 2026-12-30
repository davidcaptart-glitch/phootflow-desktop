"""Los módulos del entorno Video (VIDEO, MOTION) en el marco nuevo (dirección C, D-493): sus tareas abajo, su panel a la derecha y la línea de tiempo encima de las tareas.

La vista (`video.room.Room`) ya nació con esta forma: aquí solo se cambian sus grupos por los del marco. El nombre, Exportar y deshacer los pone
el marco; las tareas son sus `TASKS` y cada una hace `view.press(clave)`; el panel enseña las mismas páginas (`view.stack`)."""
from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, Qt, QTimer
from PySide6.QtWidgets import QFrame, QMenu, QScrollArea, QSizePolicy, QVBoxLayout

import shell_frame_tasks as FT
from settings_link import tr
from shell_frame import EDGE_GAP

GAP = 12


class VideoDeck(FT.Deck):
    env, rest = "video", "Lo demás de Video"
    look = "video", "PF-VID"                                             # de quién son la letra y el color de sus páginas (`shell_inside`)
    icons = {"add": "anadir", "music": "musica", "text": "texto", "split": "partir_clip", "remove": "quitar", "clip": "trozo", "step": "paso", "color": "color",
             "format": "formato", "sound": "volumen", "record": "grabar", "mix": "pistas_mezcla", "clean": "limpiar_voz", "level": "nivel", "more": "mas",
             "pcams": "camara", "pmics": "grabar", "ptalk": "personas", "pquiet": "partir_clip", "pshots": "claqueta", "pedit": "al_editor"}
    words = ("step", "color", "clean", "level", "pmics", "ptalk", "pshots", "pedit")                          # lo que no es una cifra se lee en la ayuda, no junto al dibujo
    overflow = ("sound", "step", "music", "color", "text", "remove", "clip", "level", "pmics", "ptalk")

    def __init__(self, fc, view):
        self.parts, self.names = view.PARTS, view.PANELS
        self.specs = tuple(t and (t[0], tr(t[1]), tr(t[2]), view.SAMPLES.get(t[0], ()), None) for t in view.TASKS) + (None, ("more", tr("Más"), tr(self.rest), (), None))
        self._own = QVBoxLayout()                          # la vista se coloca sola: no tiene distribución que apartar
        self.free, self._menu = QRect(), None
        super().__init__(fc, view)

    def build(self) -> None:
        import assistant_ui as AU
        v = self.view
        self.add_tasks(self.specs)
        low = v.minimumSize()
        self._undo.append(lambda: (v.setMinimumSize(low), v.resizeEvent()))
        v.setMinimumSize(320, 300)
        for g in (v.left, v.right, v.low, v.bar, v.panel, v.pick):
            if g is not None:
                self.hide_for_now(g)
        self.panel.pin.hide()                              # el de Video no se cierra al tocar el vídeo ni la línea de tiempo
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.take(v.stack)
        self._undo.append(lambda: self.scroll.takeWidget())
        self.scroll.setWidget(v.stack)
        self.panel.box.addWidget(self.scroll, 1)
        for w in v.page.values():
            self._undo.append(lambda w=w, p=w.sizePolicy(): w.setSizePolicy(p))
        was = v.line.property(AU.AVOID)
        v.line.setProperty(AU.AVOID, True)
        self._undo.append(lambda: v.line.setProperty(AU.AVOID, was))
        self._undo.append(lambda: [b.set_mode("mouse") for b in self._transport()])
        self.keys = v.put_keys(self.panel)                 # con el panel fuera de la vista, sus teclas siguen valiendo en él
        self.at = v.open_page
        self.set_part(v.part_for(self.part)) if self.parts else v.set_part(v.part)

    def away(self) -> list[str]:
        """Las de las otras partes; una tarea puede estar en dos."""
        mine = next((ts for k, _w, ts in self.parts if k == self.part), ())
        return [t for t in super().away() if t not in mine]

    def part_of(self, key: str) -> str:
        return self.part if any(k == self.part and key in ts for k, _w, ts in self.parts) else super().part_of(key)

    def set_part(self, part: str) -> None:
        super().set_part(part)
        if part and part != self.view.part:
            self.view.set_part(part)

    def drop(self) -> None:
        v = self.view
        super().drop()
        if v.open_page:
            v.show_page(v.open_page)
        v.resizeEvent()

    def margin_layout(self):
        return self._own

    def _transport(self) -> list:
        v = self.view
        return [v.b_back, v.b_play, v.b_next, v.b_full, v.b_notice, v.b_later, *v.starters]

    # ------------------------------------------------------------ las tareas
    def value(self, key: str) -> str:
        return "" if key == "more" else self.view.bt[key].value()

    def short(self, key: str, value: str) -> str:
        return "" if key in self.words else value

    def title(self, key: str) -> str:
        return tr(self.names[key])

    def press(self, key: str) -> None:
        v = self.view
        if key == "more":
            m = QMenu(self.bt["more"])
            self.fill_more(m)
            self._pop(m, self.bt["more"])
        elif v.menu_of(key):
            if v.bt[key].isEnabled():
                m = QMenu(self.bt[key])
                v.menu_of(key)(m)
                self._pop(m, self.bt[key] if self.bt[key].isVisible() else self.bt["more"])
        else:
            v.press(key)

    def _pop(self, m: QMenu, b) -> None:
        self._menu = m
        b.set_on(True)
        z = m.sizeHint()
        side = self.pen_side()
        m.exec(b.mapToGlobal(QPoint(b.width() + 8, 0) if side == "left" else QPoint(-z.width() - 8, 0) if side else QPoint(0, -z.height() - 12)))
        self._menu = None
        self.soon.start()

    def fill_more(self, m: QMenu) -> None:
        v = self.view
        for t in self.specs:
            if t and t[0] in self.hidden and t[0] != "more":
                a = m.addAction(t[1], lambda k=t[0]: self.press(k))
                a.setEnabled(v.bt[t[0]].isEnabled())
        if self.hidden:
            m.addSeparator()
        v.fill_name(m)

    def open(self, key: str) -> None:
        self.view.show_page(key)

    def close(self) -> None:
        self.view.show_page("")

    def touch(self) -> None:
        pass

    def follow(self) -> None:
        """La vista ha abierto o cerrado una página."""
        v, key = self.view, self.view.open_page
        if key:
            for k, w in v.page.items():                    # el alto es el de la página que se ve, no el de la más larga
                w.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred if k == key else QSizePolicy.Ignored)
            super().open(key)
            self.scroll.verticalScrollBar().setValue(0)
        else:
            super().close()

    # ------------------------------------------------------------ deshacer y zoom del marco
    def undo(self) -> None:
        self.view.undo()

    def redo(self) -> None:
        self.view.redo()

    def can_undo(self) -> bool:
        return self.view.ed.history.can_undo()

    def can_redo(self) -> bool:
        return self.view.ed.history.can_redo()

    # ------------------------------------------------------------ colocar
    def width_of(self, key: str) -> int:
        return 360 if self.fc.mode == "touch" else FT.PINNED_W

    def need_h(self, w: int) -> int:
        p = self.view.page.get(self.at)
        lay = p.layout() if p is not None else None
        if lay is None:
            return 200
        lay.activate()
        h = lay.totalHeightForWidth(w - 40) if lay.hasHeightForWidth() else lay.totalSizeHint().height()
        return h + self.panel.head.sizeHint().height() + 48

    def lay_extra(self, d: dict, show: bool, m: list) -> None:
        v, r, side = self.view, d["r"], self.pen_side()
        off = v.mapTo(self.host, QPoint(0, 0)) if self.host is not v else QPoint(0, 0)
        x0, x1 = d["left"], r.right() + 1 - EDGE_GAP
        if side == "left":
            x0 += self.side_w() + GAP
        elif side:
            x1 -= self.side_w() + GAP
        floor = d["floor"] if side or self.host is v else min(d["floor"], d["bottom"] - self.fc.low - 4)
        th = min(v.tl.wanted_height(), max(84, r.height() * 2 // 5 if v.tl.big else r.height() // 3)) + (62 if self.fc.mode == "touch" else 46)
        lined = getattr(v, "wants_line", lambda: True)()   # lo que está quieto (Resistencia, en ENGINEERING) no la lleva
        th = th if lined else -GAP
        line = QRect(x0, floor - th - 2, x1 - x0, th)
        left, right = x0, x1
        if show and self.at and self.has_panel():
            p = self.panel.geometry()
            if v.tl.beside and side != "left" and x1 - x0 - p.width() >= 560:      # el panel, a todo lo alto, y la línea de tiempo a su lado
                self.panel.setGeometry(p.x(), p.y(), p.width(), max(140, min(line.bottom() + 1 - d["top"], self.need_h(p.width()))))
                line.setRight(p.x() - 14)
            else:
                self.panel.setGeometry(p.x(), p.y(), p.width(), max(140, min(line.y() - GAP - d["top"], self.need_h(p.width()))))
            if x1 - x0 - p.width() - 14 >= 260:            # en uno muy estrecho, el panel va encima
                left, right = (p.right() + 15, x1) if side == "left" else (x0, p.x() - 14)
        free = QRect(left, d["top"], max(80, right - left), max(60, line.y() - GAP - d["top"])).translated(-off)
        self.free = free.adjusted(v.lay_side(free) if show else 0, 0, 0, 0)
        for b in self._transport():
            b.set_mode(self.fc.mode or "mouse")
        v.line.setGeometry(line.translated(-off))
        v.line.setVisible(show and lined)
        v.lay_picture(self.free)
        self.place_notice()

    def place_notice(self) -> None:
        """Arriba, entre los dos grupos del marco; si no cabe, encima del vídeo."""
        v, fc, n = self.view, self.fc, self.view.notice
        h = fc.d["group"]
        n.setFixedHeight(h)
        w = n.layout().sizeHint().width()
        if self.host is not v:
            off = v.mapTo(self.host, QPoint(0, 0))
            a, b = (fc.left if fc.notice.isHidden() else fc.notice).geometry().right() + 13, fc.right.x() - 12
            s = self.sel.geometry() if self.sel is not None and self.sel.isVisible() and self.sel.y() < fc.left.geometry().bottom() else None
            for a, b in ((a, b),) if s is None else ((s.right() + 13, b), (a, s.x() - 12)):
                if b - a >= w:
                    n.setGeometry(QRect(max(a, min((self.host.width() - w) // 2, b - w)), fc.left.y(), w, h).translated(-off))
                    return
        w = min(w, self.free.width())
        n.setGeometry(self.free.x() + (self.free.width() - w) // 2, self.free.y(), w, h)

    # ------------------------------------------------------------ al día
    def sync(self) -> None:
        for k, b in self.view.bt.items():
            self.bt[k].setEnabled(b.isEnabled())
        super().sync()

    def paint(self, tone: str) -> None:
        self.panel.setStyleSheet(self.view._css() + FT.css(tone, self.fc.mode) + self._round())
        import shell_inside as IN
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)      # solo se desplaza hacia abajo
        IN.dress(self.view.stack, *self.look, self.fc.mode or "mouse")

    def _round(self) -> str:
        """Con dedo o lápiz, la bola de los reguladores crece redonda y entera, y la barra de desplazar no se come el panel."""
        d = {"touch": 28, "pen": 22}.get(self.fc.mode)
        return "" if d is None else f"""
#mcPanel QSlider:horizontal {{ min-height: {d + 6}px; }}
#mcPanel QSlider::groove:horizontal {{ height: 4px; border-radius: 2px; }}
#mcPanel QSlider::handle:horizontal {{ width: {d}px; height: {d}px; margin: -{(d - 4) // 2}px 0; border-radius: {d // 2}px; }}
#mcPanel QScrollBar:vertical {{ width: 12px; }}
#mcPanel QScrollBar::handle:vertical {{ border-radius: 5px; min-height: 44px; }}
"""


class MotionDeck(VideoDeck):
    env, rest = "motion", "Lo demás de Motion"
    look = "motion", "PF-VID"
    icons = {"add": "anadir", "text": "texto", "shape": "formas", "move": "movimiento", "keys": "puntos_clave", "ease": "curva_tiempo", "time": "duracion",
             "bg": "fondo", "editor": "al_editor", "more": "mas"}
    words = ("move", "ease", "bg", "editor")
    overflow = ("ease", "time", "bg", "shape", "keys", "text")


class CinemaDeck(VideoDeck):
    """La escena de CINEMATICS y la de ENGINEERING (3D Design), con la misma forma; su visor va por debajo de los grupos. Va dentro de su espacio
    (`cinematics.space.SceneSpace`): se ve cuando la página de la escena está delante, y «Más» lleva al inicio y dice lo que vendrá."""
    icons = {"select": "elegir_2d", "move": "mover_3d", "motor": "motor", "clash": "choques", "joints": "uniones", "limits": "limites", "trace": "recorrido", "measure": "medir",
             "anim": "movimiento", "shots": "claqueta", "camera": "camara", "lights": "luces", "env": "entorno", "preview": "vista_previa", "format": "formato",
             "piece": "elegir_2d", "material": "materiales", "hold": "pieza_fija", "force": "fuerza", "mesh": "malla", "calc": "progreso", "result": "resultados", "compare": "comparar",
             "what": "revisar_hoja", "notes": "notas", "views": "galeria", "brand": "marca", "pdf": "exportar", "skeleton": "esqueleto", "pose": "posturas", "moves": "movimiento", "keys": "puntos_clave", "curve": "curva_tiempo", "video": "a_video", "scene": "escena", "more": "mas"}
    words = ()
    overflow = ("env", "lights", "format", "video", "preview", "move", "scene", "joints", "trace")

    def __init__(self, fc, view):
        self.env, self.rest, self.look = "ws:" + view.MODULE, "Lo demás de " + view.TITLE, (view.MODULE, "PF-3D")
        self.space = next(s for s in fc.shell._ws_views().values() if getattr(s, "film", None) is view)
        super().__init__(fc, view)

    def build(self) -> None:
        super().build()
        import forms_frame as OF
        self.names_of = OF.VIEWS
        OF.FormsDeck._views(self)                          # las vistas junto al nombre, las mismas que en Forms y Render
        for k, b in self.v_btn.items():                    # allí llaman a `look`, que aquí es la letra y el color
            b.clicked.disconnect()
            b.clicked.connect(lambda _=False, k=k: self.view.look_from(k))

    def sync(self) -> None:
        super().sync()
        for k in self.view.SOON:                           # lo que aún no existe se ve, apagado
            if k in self.picks:
                self.picks[k].setEnabled(False)
                self.picks[k].setToolTip(self.picks[k].word() + " · " + tr("Próximamente"))
        lay = self.view.stage.layout3d
        now = "" if self.view.stage.through else "quad" if lay.mode == "quad" else getattr(lay.cams[lay.active], "view", "")
        for k, b in self.v_btn.items():
            b.look(self.fc.color(self.env), k == now, self.fc.mode or "mouse")

    def lay_extra(self, d: dict, show: bool, m: list) -> None:
        super().lay_extra(d, show, m)
        self.v_box.setVisible(show and self.alone() and self.view.has())
        QTimer.singleShot(0, self, self._name_fits)

    def _name_fits(self) -> None:
        import forms_frame as OF
        OF.FormsDeck._name_fits(self)

    def title(self, key: str) -> str:
        return self.view.page_title(key)

    def alone(self) -> bool:
        s = self.fc.shell
        return self.space.window() is s and s.stack.currentWidget() is self.space and self.space.frame.current() == self.space.KEY

    def showing(self) -> bool:
        return not self.tucked and self.view.isVisible() and (self.alone() or self.view.window() is not self.fc.shell)

    def fill_more(self, m: QMenu) -> None:
        super().fill_more(m)
        fr = self.space.frame
        if not self.v_box.isVisible() and self.view.has():           # con la ventana partida no hay sitio junto al nombre
            for k, text, _s in self.names_of:
                m.addAction("Vista: " + ("perspectiva" if k == "persp" else tr(text).lower()), lambda k=k: self.view.look_from(k))
        m.addSeparator()
        m.addAction(tr("Inicio de {e}").format(e=self.view.TITLE), lambda: fr.go("panel"))
        for k in fr.keys():
            if fr.is_locked(k):
                m.addAction(f"{self.space.mc.name(k)} · " + tr("Próximamente")).setEnabled(False)
