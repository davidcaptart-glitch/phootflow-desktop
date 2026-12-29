"""Los espacios de trabajo en el marco nuevo (D-493, docs/marco_c.md): sus apartados, abajo, en el sitio de las tareas.

Vale para todos los que usan `workspaces.view_kit.WorkspaceFrame`: la navegación de siempre sigue viva y escondida, y cada tarea la mueve
(`frame.go`). La cabecera del espacio (nombre, menú, guardar) y sus paneles de los lados se quedan como están."""
from __future__ import annotations

from PySide6.QtCore import QPoint, Qt
from PySide6.QtWidgets import QMenu

import settings_link as SL
import shell_frame_tasks as FT

tr = SL.tr
# espacio → el selector de arriba (D-505): solo los que lo llevan en su lámina
PARTS = {"celebration": (("prepare", "Preparar", ("event", "timeline", "people", "groups", "privacy")),
                         ("deliver", "Entregar", ("photos", "selection", "gallery", "album", "delivery")))}


def _celebration(v, key: str) -> str:
    import celebration.model as CM
    d = v.doc
    if d is None:
        return ""
    s = CM.summary(d)
    if key == "event":
        return s["type"]
    if key == "timeline":
        return tr("{a} de {b}").format(a=s["moments_done"], b=s["moments"]) if s["moments"] else ""
    if key == "privacy":
        n = len(CM.publish_blockers(d))
        return "" if not n else tr("1 aviso") if n == 1 else tr("{n} avisos").format(n=n)
    n = {"people": s["participants"], "groups": s["groups"], "selection": sum(x == "in" for x in d["selection"].values()),
         "gallery": len(d["galleries"]), "album": len(d["albums"]), "delivery": len(d["deliverables"])}.get(key, 0)
    return str(n) if n else ""


# el dibujo de cada apartado (`assets/interfaz/barra/`): el de su espacio, si dice otra cosa; si no, el de todos
ICONS = {
    "panel": "panel", "more": "mas", "photos": "fotos", "gallery": "galeria", "galleries": "galeria", "delivery": "entrega", "deliver": "entrega", "handover": "entrega",
    "privacy": "privacidad", "event": "evento", "events": "evento", "selection": "aprobar", "design": "diseno", "designs": "diseno", "export": "exportar",
    "identity": "identidad", "logos": "logotipos", "colors": "color", "type": "tipografia", "assets": "recursos", "guidelines": "manual", "applications": "aplicaciones",
    "mockups": "maqueta", "consistency": "revisar_hoja", "portal": "portal", "timeline": "cronologia", "people": "personas", "groups": "grupos", "album": "album",
    "job": "trabajo", "prep": "opciones", "white": "tinta_blanca", "gang_sheet": "planchas", "cut": "tecnicas_corte", "preflight": "revisar_hoja",
    "piece": "pieza_grabada", "image": "imagen", "material": "materiales", "operations": "operaciones", "preview": "vista_previa", "laser": "laser", "nesting": "planchas",
    "improve": "mejorar", "measures": "cinta_metrica", "poses": "posturas", "face": "cara", "model": "modelo_3d", "paint": "pincel", "sheet": "hoja_personaje",
    "stones": "piedra", "check": "revisar_pieza", "cost": "peso", "cull": "descartar", "plan": "trabajo", "retouch": "corrector", "light": "luz",
    "assistant": "sugerencias", "profiles": "retrato", "pieces": "piezas", "review": "revisar_pieza", "save": "ahorrar", "tray": "bandeja", "result": "impreso",
    "products": "productos", "cutout": "recortar_fondo", "scene": "escena", "shop": "tienda", "categories": "categorias", "virtual_light": "luz", "variants": "versiones",
    "viewer_3d": "modelo_3d", "view3d": "modelo_3d", "look3d": "modelo_3d", "catalogs": "manual", "property": "casa", "hdr": "hdr", "perspective": "perspectiva",
    "lighting": "luz", "plans": "planos", "marketing": "folleto", "video": "vista_previa", "project": "trabajo", "vehicle": "vehiculo", "production": "taller",
    "real_photo": "camara", "club": "escudo", "teams": "grupos", "athletes": "dorsal", "classify": "clasificar", "finder": "buscar", "sales": "precio",
    "body_mapping": "cuerpo", "styles": "estilos",
    "live.now": "camara", "live.review": "revisar", "live.wall": "presentar", "live.guests": "movil",
    "jewelry.design": "anillo", "jewelry.photos": "camara", "illustration.panel": "personas"}


VALUES = {"celebration": _celebration}        # espacio → el valor real de cada apartado, si su lámina lo enseña


class SpaceDeck(FT.Deck):
    def __init__(self, fc, view, key: str):
        self.env, self.fr = key, view.frame
        self.sid = key.removeprefix("ws:")
        self.parts = PARTS.get(self.sid, ())
        fr = self.fr
        self.seen = self._rows()
        main = [k for k in fr.keys() if k != "panel" and not fr.is_locked(k)]
        self.specs = tuple((k, self.name(k), self.name(k), (), None) for k in main) + (None, ("panel", self.name("panel"), tr("El resumen y lo siguiente"), (), None),
                                                                                       ("more", tr("Más"), tr("Lo demás del espacio"), (), None))
        self.overflow = tuple(reversed(main))
        self.icons = {k: ICONS.get(f"{self.sid}.{k}") or ICONS.get(k, "apartado") for k in (*main, "panel", "more")}
        self._menu_on = False
        super().__init__(fc, view)

    def _rows(self) -> list:
        return [(k, self.fr.is_locked(k)) for k in self.fr.keys()]

    def _item(self, key: str):
        return self.fr.nav.item(self.fr.keys().index(key))

    def name(self, key: str) -> str:
        import workspaces.view_kit as VK
        it = self._item(key)
        return it.data(VK.KEY_ROLE + 1) if self.fr.is_locked(key) else it.text()

    def build(self) -> None:
        fr = self.fr
        self.add_tasks(self.specs)
        self.hide_for_now(fr.nav)
        if fr.route is not None:
            self.hide_for_now(fr.route)
        fr.pageChanged.connect(self._moved)
        self._undo.append(lambda: fr.pageChanged.disconnect(self._moved))

    def _moved(self, _key: str) -> None:
        self.soon.start()

    # ------------------------------------------------------------ qué enseña
    def lent(self) -> bool:
        """Delante hay un módulo prestado (el dibujo de un tatuaje, la lámina de un vehículo): mandan sus tareas."""
        from workspaces.view_kit import BorrowBand
        w = self.fr.pages.currentWidget()
        return isinstance(w, BorrowBand) and w.view is not None

    def showing(self) -> bool:
        return super().showing() and not self.lent()

    def has_panel(self) -> bool:
        return False

    def value(self, key: str) -> str:
        fn = VALUES.get(self.sid)
        if fn is not None:
            return fn(self.view, key)
        return tr("Hecho") if self.fr.route is not None and key in self.fr.route.done else ""

    def short(self, key: str, value: str) -> str:
        """Junto al dibujo, las cifras y los avisos; lo demás, en la ayuda."""
        return value if any(c.isdigit() for c in value) else ""

    def is_on(self, key: str) -> bool:
        cur = self.fr.current()
        return key == cur or key == "more" and (self._menu_on or cur in self.hidden)

    def press(self, key: str) -> None:
        if key == "more":
            self._more()
        else:
            self.fr.go(key)
        self.sync()

    def _more(self) -> None:
        fr = self.fr
        m = QMenu(self.bt["more"])
        for k in fr.keys():
            if k in self.hidden:
                a = m.addAction(self.name(k), lambda k=k: self.press(k))
                a.setCheckable(True)
                a.setChecked(k == fr.current())
                a.setEnabled(self._ready(k))
        locked = [k for k in fr.keys() if fr.is_locked(k)]
        if locked and m.actions():
            m.addSeparator()
        for k in locked:
            m.addAction(f"{self.name(k)} · " + tr("Próximamente")).setEnabled(False)
        help_ = getattr(self.view, "b_help", None)
        if help_ is not None:
            if m.actions():
                m.addSeparator()
            m.addAction(tr("Ayuda de este espacio"), help_.click)
        if not m.actions():
            m.addAction(tr("No hay nada más por ahora")).setEnabled(False)
        self._pop(m)

    def _pop(self, m: QMenu) -> None:
        b, z, side = self.bt["more"], m.sizeHint(), self.pen_side()
        self._menu_on = True
        b.set_on(True)
        m.exec(b.mapToGlobal(QPoint(b.width() + 8, 0) if side == "left" else QPoint(-z.width() - 8, 0) if side else QPoint(0, -z.height() - 12)))
        self._menu_on = False
        self.soon.start()

    def _ready(self, key: str) -> bool:
        return bool(self._item(key).flags() & Qt.ItemIsEnabled)

    # ------------------------------------------------------------ poner al día
    def sync(self) -> None:
        if self.solo or not self.fc.on:
            return
        if self._rows() != self.seen:                     # un apartado que ya existe o uno nuevo: la barra se rehace
            self.drop()
            self.fc._soon.start()
            return
        for k, b in self.bt.items():
            if k != "more":
                b.setEnabled(self._ready(k))
        self.set_part(self.part_of(self.fr.current()) if self.fr.current() != getattr(self, "_page_was", None) else "")
        self._page_was = self.fr.current()                                    # nombre propio: `_was` ya es de TasksBar (los grupos)
        super().sync()

    def lay_extra(self, d: dict, show: bool, m: list) -> None:
        """Las páginas, entre los grupos de arriba y la barra: nada queda debajo, ni una tabla larga."""
        r = d["r"]
        if self.host is self.view:
            if show:
                m[3] = max(0, r.bottom() + 1 - d["floor"] + 6)
            return
        m[1] = d["top"] - r.top()
        m[3] = max(0, r.bottom() + 1 - d["floor"] + 6) if show else self.fc.low if self.lent() and not self.fc.tucked else 0
        if not self.pen_side() or not show:
            m[0] = max(m[0], d["left"] - r.left())
        elif show:
            m[0 if self.pen_side() == "left" else 2] = self.side_w() + FT.EDGE_GAP + 8 + (d["left"] - r.left() if self.pen_side() == "left" else 0)


def views(shell) -> dict:
    """Los espacios ya abiertos que usan el esqueleto común."""
    return {k: v for k, v in shell._ws_views().items() if getattr(getattr(v, "frame", None), "nav", None) is not None}
