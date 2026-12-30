"""Mechanics, el primer apartado de ENGINEERING: la escena de CINEMATICS con las tareas del mecanismo en lugar de las de rodar (sin planos, cámara ni luces a la
vista). El proyecto es el mismo: lo que haya de cámara y luces se queda dentro, sin tocar."""
from __future__ import annotations

from PySide6.QtWidgets import QMenu

import brand_icons as BI
import cinematics.ops as O
import cinematics.view as CV
import engineering.mech_view as MP
from cinematics import model as M
from render3d import scene_doc as SD

UNNAMED = "Engineering sin título"
NO_JOINTS = "Eso no trae uniones: se ve, pero no se mueve. Únelo antes en un ensamblaje de Forms."


class MechanicsView(MP.MechPages, CV.CinemaView):
    TASKS = [CV.TASKS[0], *MP.TASKS, None, ("scene", "La escena", "Lo que has traído: si ha cambiado en Forms, abrirlo o quitarlo")]
    PARTS, SOON, part = (), (), ""
    SAMPLES, PANELS = MP.SAMPLES, {**CV.PANELS, **MP.PANELS}
    HEAD = ("El proyecto abierto: su nombre, traer algo más, otro nuevo o los de antes", "Exportar el vídeo del movimiento (Ctrl+E)")
    MODULE, TONE = "engineering", BI.ACCENT["engineering"]
    WHAT, TITLE, NAMING = "el proyecto", "Engineering", "Nombre del proyecto"
    NEW = "Proyecto nuevo"

    def _begin(self, v) -> None:
        self.b_start = self._begin_text(v, "¿Qué quieres mover?", "Un ensamblaje de Forms, con sus uniones y sus topes. Llega enlazado: si lo cambias allí, te avisa y tú decides.",
                                        "Un ensamblaje de Forms", lambda: self.bring("part"))
        self.starters = []

    def new_project(self) -> dict:
        return {**M.new_project(UNNAMED), "home": "engineering"}

    def _arrive(self, label: str, fn, *a) -> None:
        def go(d, blobs, *a):
            got = fn(d, blobs, *a)
            if not d["shots"]:                             # el tiempo del ensayo: un plano quieto que coge la escena entera
                O.add_shot(d, SD.resolve(d["scene"], blobs)[0])
            return got
        super()._arrive(label, go, *a)
        if not self.doc["mechs"] and self.has():
            self.say(NO_JOINTS)

    def put_keys(self, w) -> None:
        self._put_keys(w, {"Delete": self.remove, "Backspace": self.remove, "Ctrl+Z": self.undo, "Ctrl+Y": self.redo, "Ctrl+Shift+Z": self.redo, "Ctrl+E": self.export,
                           "Ctrl+S": self.save, "Ctrl++": lambda: self.tl.zoom(1.4), "Ctrl+-": lambda: self.tl.zoom(1 / 1.4), "Ctrl+0": self.see_all, "Esc": self._esc})

    def set_through(self, on: bool) -> None:
        super().set_through(False)                         # aquí no se mira por la cámara

    def fill_shot(self, m: QMenu) -> None:
        pass

    def shot_menu(self, at) -> None:
        pass

    def add_key(self) -> None:
        pass
