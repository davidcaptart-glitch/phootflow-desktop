"""CINEMATICS como espacio de trabajo (D-542), sobre el marco común (`workspaces.view_kit`): el inicio con tus proyectos y, detrás, la ventana de siempre.

`SceneSpace` vale para los dos espacios que comparten proyecto: aquí Cinema (`cinematics.view.CinemaView`) y, en `engineering.space`, Mechanics. Lo que aún no
existe sale de la ficha del espacio (`workflows`, «Próximamente»). Con la escena delante mandan sus tareas (`video_frame.CinemaDeck`), no las del espacio."""
from __future__ import annotations

import os
import time

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import QListWidgetItem, QVBoxLayout, QWidget

import shell_spaces as SS
import workspaces.view_kit as VK
from cinematics.store import STORE
from print3d.home import NOTE, PIC, Jobs

COVER = "portada.png"


def _when(t: float) -> str:
    days = (time.time() - t) / 86400
    return "hoy" if time.strftime("%Y%j", time.localtime(t)) == time.strftime("%Y%j") else "ayer" if days < 2 else time.strftime("%d/%m/%Y", time.localtime(t))


class _Scene(QWidget):
    """La página de la escena: presta sus tareas al marco y llega a los cuatro bordes."""

    def __init__(self, film):
        super().__init__()
        self.film = film
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(film)

    def lends(self) -> bool:
        return True

    def bleed(self, _px: int) -> None:
        pass


class HomePage(VK.Page):
    def __init__(self, v):
        super().__init__(v.HOME, v.ABOUT)
        self.v = v
        self.b_go = self.ghost("Seguir", "play", "Vuelve a lo que tienes abierto")
        self.b_go.clicked.connect(v.go_scene)
        self.primary("  " + v.NEW, "plus").clicked.connect(lambda: v.new_doc())
        self.list = Jobs(v.color)
        self.list.setAccessibleName(v.HOME)
        self.list.itemActivated.connect(lambda it: v.open_project(it.data(Qt.UserRole)))
        self.list.itemClicked.connect(lambda it: v.open_project(it.data(Qt.UserRole)))
        self.add(self.list, 1)
        self.empty = VK.note(v.EMPTY, "empty")
        self.add(self.empty)
        rows = [(n, t) for k, n, t in v.SOON]
        self.soon = self.row(*(n for n, _t in rows)) if rows else []
        for c, (_n, t) in zip(self.soon, rows):
            c.add(VK.note("Próximamente", "faint"))
            c.add(VK.note(t, "muted"))
        self.foot = self.add(VK.note(v.FOOT, "muted"))
        self.fill()

    def fill_list(self) -> None:
        rows = self.v.projects()
        self.list.clear()
        for r in rows:
            more = f"{r['mechs']} mecanismo{'s' * (r['mechs'] != 1)}" if self.v.film.MECH else f"{r['shots']} plano{'s' * (r['shots'] != 1)}"
            it = QListWidgetItem(r["name"] + "  ·  " + more)
            it.setData(Qt.UserRole, r["id"])
            it.setData(NOTE, _when(r["modified"]))
            pm = QPixmap(os.path.join(os.path.dirname(r["path"]), COVER))
            if not pm.isNull():
                it.setData(PIC, pm)
            else:
                it.setIcon(QIcon(SS.badge(self.v.frame.ws, 48)))
            it.setToolTip(r["name"])
            self.list.addItem(it)
        self.list.setVisible(bool(rows))
        self.empty.setVisible(not rows)
        self.b_go.setVisible(self.v.film.has())
        self.lay.setStretch(self.lay.count() - 1, 0 if rows else 1)


class SceneSpace(QWidget):
    """El marco del espacio con la escena dentro. Lo que el programa pide a una vista (guardar, abrir, exportar, el nombre) va a la escena."""
    ID, KEY, PAGE, ICON = "cinematics", "cinema", "Cinema", "play"
    HOME, NEW = "Tus rodajes", "Rodaje nuevo"
    ABOUT = "Graba tus escenas, piezas, figuras y prendas 3D: cámara, planos, luces y movimiento. Aquí manda lo que se ve."
    EMPTY = "Aún no hay ninguno. Empieza uno y trae algo de Render, Forms, Sculpt o Fashion."
    FOOT = "Para saber si algo aguanta, cuánto se calienta o cómo le da el aire, Engineering."
    SOON = (("animate", "Animate", "Personajes con esqueleto, caras y movimientos ya hechos."),
            ("simulate", "Simulate", "Telas, líquidos, humo y cosas que caen o se rompen. Para que parezca real, no para medirlo."))
    renamed = Signal()

    def __init__(self, cfg_dir: str, host=None):
        super().__init__()
        self.cfg, self.host = cfg_dir, host
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        self.frame = fr = VK.WorkspaceFrame(self.ID, layout="route")
        self.color = VK.space_color(fr.ws)
        v.addWidget(fr)
        self.film = self.scene_view(cfg_dir)
        self.film.renamed.connect(self.renamed.emit)
        self.film.renamed.connect(self._named)
        self.home = HomePage(self)
        fr.add_page("panel", SS.nice_name(fr.ws), "info", self.home)
        self.scene = _Scene(self.film)
        fr.add_page(self.KEY, self.PAGE, self.ICON, self.scene)
        fr.add_planned()
        fr.pageChanged.connect(self._page)
        fr.go("panel")
        self._page("panel")

    def scene_view(self, cfg: str):
        from cinematics.view import CinemaView
        return CinemaView(cfg)

    # ------------------------------------------------------------ páginas
    def _page(self, key: str) -> None:
        if key == "panel":
            self.save_now()
            self.home.fill_list()

    def _named(self) -> None:
        fc = getattr(self.window(), "frame_c", None)       # el nombre de arriba
        if fc is not None and fc.on:
            fc._soon.start()

    def go_scene(self) -> None:
        self.frame.go(self.KEY)

    def showEvent(self, e):
        super().showEvent(e)
        if self.frame.current() == "panel":
            self.home.fill_list()

    def set_air(self, _m) -> None:
        """La escena llega a los cuatro bordes; el inicio se aparta de los grupos del marco."""
        m = _m or [0, 0, 0, 0]
        self.home.lay.setContentsMargins(28 + m[0], 24 + m[1], 28 + m[2], 24 + m[3])

    # ------------------------------------------------------------ proyectos
    def projects(self) -> list[dict]:
        return [r for r in STORE.list_projects(self.cfg) if r["home"] == self.ID]

    def new_doc(self) -> None:
        if self.film.has() or self.film.path:
            self.film.new_doc()
        self.go_scene()

    def open_project(self, pid: str) -> bool:
        ok = pid == self.film.doc["id"] or self.film.open_project(pid)
        if ok:
            self.go_scene()
        return ok

    def open_path(self, path: str) -> bool:
        ok = self.film.open_path(path)
        if ok is not False:
            self.go_scene()
        return ok

    # ------------------------------------------------------------ lo que pide el programa
    doc = property(lambda self: self.film.doc if self.film.has() or self.film.path else None)
    ed = property(lambda self: self.film.ed)
    path = property(lambda self: self.film.path)

    def set_name(self, name: str) -> None:
        self.film.set_name(name)

    def export_current(self) -> None:
        self.go_scene()
        self.film.export()

    def save_now(self) -> bool:
        ok = self.film.save_now()
        self._cover()
        return ok

    def _cover(self) -> None:
        """La portada del proyecto: lo que se ve ahora. Sin 3D en el equipo, se queda el dibujo del espacio."""
        p, f = self.film.path, self.film
        if not p:
            return
        out = os.path.join(os.path.dirname(p), COVER)
        try:
            if os.path.exists(out) and os.path.getmtime(out) >= os.path.getmtime(p):
                return
            im = f.im
            if im is not None:
                im.scaled(QSize(720, 480), Qt.KeepAspectRatio, Qt.SmoothTransformation).save(out)
        except (OSError, RuntimeError):
            pass

    def may_close(self) -> bool:
        return self.film.may_close()

    def shutdown(self) -> None:
        self.film.shutdown()

    def theme_changed(self) -> None:
        self.film.theme_changed()
        self.home.fill_list()
