"""BROADCAST: la vista entera, con lo que el programa espera de cualquiera (nombre, cerrar, exportar, sus tareas). No depende de VIDEO: solo le lleva
lo grabado con «Llevar a Montar». La forma en el marco nuevo la pone `broadcast_frame.CastDeck`."""
from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QVBoxLayout, QWidget

import broadcast.finish as FI
from broadcast.view import Cast

TASKS = (("bset", "Plató", "Las cámaras, los micrófonos, las escenas y los rótulos de tu plató", ("8",)), ("bdesk", "Mesa", "Ver, cambiar de cámara y grabar", ()),
         ("bdone", "Grabado", "Lo que has grabado: verlo o llevarlo a Montar", ("88",)), ("btv", "Pantalla", "Ver lo que sale en otra pantalla", ()))
PARTS = (("one", "Una pantalla", ("bdesk", "bdone", "btv")), ("many", "Multipantalla", ("bset", "bdesk", "bdone", "btv")))
PLACE = {"bset": "set", "bdesk": "desk", "bdone": "done"}


class BroadcastView(QWidget):
    renamed = Signal()
    turned = Signal()                                            # algo que enseña la barra
    st_ready = True

    def __init__(self, cfg: str):
        super().__init__()
        self.cfg, self.mc = cfg, None
        self.cast = Cast(cfg, self)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.addWidget(self.cast)
        self.cast.changed.connect(self._changed)
        self.cast.to_editor.connect(self.bring_recording)
        self._name, self.done = "", len(FI.recordings(cfg))

    @staticmethod
    def deck():
        """Sus tareas en el marco."""
        from broadcast_frame import CastDeck
        return CastDeck

    # ------------------------------------------------------------ lo que se ve arriba y en la barra
    @property
    def doc(self) -> dict:
        return {"name": self.cast.p["name"] if self.cast.p else "Broadcast"}

    def title(self) -> str:
        n = self.cast.p["name"] if self.cast.p else ""
        return f"● {n}" if self.cast.desk.recording else n

    def has(self) -> bool:
        return self.cast.p is not None

    def set_name(self, name: str) -> None:
        if self.cast.p is not None and name.strip():
            self.cast.p["name"] = name.strip()
            self.cast.change()

    @property
    def part(self) -> str:
        return "one" if self.cast.p is None or self.cast.p["one"] else "many"

    def set_part(self, part: str) -> None:
        if part != self.part or self.cast.p is None:
            self.cast.one_screen() if part == "one" else self.cast.many_screens()

    def value(self, key: str) -> str:
        n = {"bset": len(self.cast.p["cams"]) if self.cast.p else 0, "bdone": self.done}.get(key, 0)
        return str(n) if n else ""

    def is_on(self, key: str) -> bool:
        return PLACE.get(key) == self.cast.where

    def press(self, key: str) -> None:
        if key == "btv":
            self.cast.screens_menu()
        else:
            self.cast.go(PLACE[key])

    def _changed(self) -> None:
        if self.cast.where == "done":
            self.done = len(FI.recordings(self.cfg))
        if self.title() != self._name:
            self._name = self.title()
            self.renamed.emit()
        self.turned.emit()

    # ------------------------------------------------------------ salir y cerrar
    def hideEvent(self, e):
        super().hideEvent(e)
        if not e.spontaneous() and not self.cast.desk.recording:           # fuera de aquí no se queda ninguna cámara encendida; minimizar no es salir
            self.cast.off()

    def save_now(self) -> None:
        self.cast.save()

    def say(self, text: str) -> None:
        self.cast._said({"kind": "error", "text": text})

    def bring_recording(self, rec: dict) -> None:
        import broadcast.montar as MO
        import video.model as M
        import video.store as VT
        import video_shell as VS
        shell = self.window()
        if not VS.has("video") or not hasattr(shell, "open_in"):
            return self.say("Montar está en Video, que ahora no está encendido. Lo grabado sigue en su carpeta.")
        try:
            path = VT.STORE.save(self.cfg, MO.project(rec))
        except (M.VideoError, OSError, ValueError) as e:
            import errores
            errores.report(e, accion="broadcast.montar")
            return self.say(str(e) if isinstance(e, M.VideoError) else "No se ha podido llevar a Montar: algún archivo no se puede leer.")
        if shell.open_in("video", path, "ws:broadcast", True):             # con vuelta: «Volver a Broadcast»
            shell.video.set_part("cut")

    def export(self) -> None:
        self.cast.go("done")
        self.say("Lo grabado ya está guardado en su carpeta. Para retocarlo y exportarlo, pulsa «Llevar a Montar».")

    def may_close(self) -> bool:
        return self.cast.may_close()

    def shutdown(self) -> None:
        self.cast.shutdown()
