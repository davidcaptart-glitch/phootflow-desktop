"""La vista de PODCAST: la de VIDEO (`video.view`), con las tareas de la charla y sus propios trabajos. Lo que se monta aquí se guarda en MP4 tal cual, o se lleva a
Montar para ponerle títulos y música."""
from __future__ import annotations

import os

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QMenu, QMessageBox

import podcast.montar as PM
import video.podcast_ui as PU
import video.view as VV
from podcast.store import STORE, old

TASKS = [("pcams", "Cámaras", "Las cámaras de la charla: cuáles son y de quién"), ("pmics", "Voces", "Los micrófonos: de quién es cada uno"),
         ("ptalk", "Quién habla", "Cuánto habla cada persona, y sus nombres"), ("pquiet", "Silencios", "Quitar los silencios largos. Se recuperan"),
         ("pshots", "Planos", "Aceptar o cambiar los planos propuestos"), None,
         ("pedit", "Llevar a Montar", "Pasar los planos y el sonido a un montaje de Video, para ponerle títulos y música")]
PARTS = (("pod", "Podcast", (*PU.PAGES, "pedit")),)
SAMPLES = {"ptalk": ("Maximiliano",), "pquiet": ("888",), "pshots": ("888 propuestos",), "pedit": ("ha cambiado",)}      # lo más largo que enseñan: el ancho no baila


class PodcastView(VV.VideoView):
    TASKS, PARTS, SAMPLES, STORE = TASKS, PARTS, SAMPLES, STORE
    HEAD = ("El podcast abierto: cambiarle el nombre, otro nuevo o los de antes", "Guardar la charla montada en MP4 (Ctrl+E)")
    ENV, WHAT, TITLE, NAMING = "podcast", "el podcast", "Podcast", "Nombre del podcast"

    def deck(self):
        """Sus tareas en el marco."""
        from podcast_frame import PodcastDeck
        return PodcastDeck

    def _attach(self) -> None:
        import podcast_actions as PA
        PA.attach(self)

    def new_project(self) -> dict:
        return dict(self.M.new_project(), name="Podcast sin título")

    # -------------------------------------------------------------- Montar
    _there = (None, None)

    def taken(self) -> str:
        """¿Está en Montar? Su archivo solo se vuelve a leer si ha cambiado."""
        p = VV.STORE.path_of(self.cfg, PM.montage(self.cfg, self.doc))
        key = (p, os.path.getmtime(p)) if os.path.exists(p) else ("", 0)
        if self._there[0] != key:
            self._there = key, PM.cuts_of(PM.there(self.cfg, self.doc)) if key[0] else None
        got = self._there[1]
        return "" if got is None else "ok" if got == PM.cuts(self.doc) else "old"

    def out(self) -> dict:
        return PM.flat(self.doc) if self.pod.has() else self.doc

    def to_montar(self) -> bool:
        """La charla, al montaje de VIDEO, y allí. False = se ha dejado."""
        shell, pid = self.window(), PM.montage(self.cfg, self.doc)
        if not self.pod.has() or self.pod.work is not None:
            return False
        v = shell.made("video") if hasattr(shell, "made") else None
        if v is not None and v.doc["id"] == pid:
            if not v.save():                                     # abierto allí: primero, lo que tenga sin guardar
                return False
        there = PM.there(self.cfg, self.doc)
        state = PM.state(self.cfg, self.doc, there)
        if state == "old" and PM.touched(there) and QMessageBox.question(
                self, "Podcast", "En Montar has cambiado los planos que se llevaron. ¿Los cambio por los de ahora? Los títulos y la música se quedan.") != QMessageBox.Yes:
            return False
        self.player.stop()
        try:
            path = VV.STORE.path_of(self.cfg, pid) if state == "ok" else PM.take(self.cfg, self.doc, there)
        except (self.M.VideoError, OSError, ValueError) as e:
            import errores
            errores.report(e, accion="podcast.montar")
            self.say("⚠  No se ha podido llevar a Montar: mira que quede sitio en el disco. Tu charla sigue igual.")
            return False
        if not self.save():
            return False
        self._sync()
        if hasattr(shell, "open_in"):
            if v is not None and v.doc["id"] == pid and state != "ok":
                v.open_doc(VV.STORE.load(self.cfg, pid))      # el de allí es el de antes
            return bool(shell.open_in("video", path, "ws:podcast", True))
        self.say("✓  La charla está en Montar, en Video.")
        return True

    def come(self, pid: str, paths: list[str]) -> bool:
        """Desde VIDEO: su charla, si ya la hay; si no, una nueva con esos archivos para elegir de quién es cada uno."""
        if pid and pid in {r["id"] for r in self.STORE.list_projects(self.cfg)}:
            return pid == self.doc["id"] or self.open_project(pid)
        if not self.fresh:
            self.new_doc()
        if paths and self.fresh:
            QTimer.singleShot(0, lambda: self.pod.setup(paths))
        return self.fresh

    # -------------------------------------------------------------- abrir
    def open_path(self, path: str) -> bool:
        ext = os.path.splitext(path)[1].lower()
        if ext == VV.STORE.ext:                                  # una charla de cuando Podcast estaba en Video
            r = next((r for r in old(self.cfg) if os.path.normcase(os.path.abspath(r["path"])) == os.path.normcase(os.path.abspath(path))), None)
            if r is None:
                self.say(f"«{os.path.basename(path)}» es un vídeo, no una charla: se abre en Video.")
                return False
            return self.open_project(r["id"])
        if ext != self.STORE.ext:
            QTimer.singleShot(0, lambda: self.pod.setup([path]))
            return True
        return super().open_path(path)

    def fill_name(self, m: QMenu) -> None:
        m.addAction("Cambiar el nombre…", self.rename)
        m.addAction("Podcast nuevo", self.new_doc)
        m.addSeparator()
        m.addAction("Llevar el montaje a otro programa…", self.export_edit).setEnabled(self.has() and self.job is None)
        rows = [r for r in self.STORE.list_projects(self.cfg) if r["id"] != self.doc["id"]][:12]
        if rows:
            m.addSeparator()
            for r in rows:
                m.addAction(r["name"].replace("&", "&&"), lambda r=r: self.open_project(r["id"]))
