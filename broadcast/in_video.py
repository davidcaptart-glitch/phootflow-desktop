"""Broadcast dentro de VIDEO: la vista de siempre con una parte más. Solo se crea con su interruptor encendido (`video_shell.build`)."""
from __future__ import annotations

from PySide6.QtCore import QRect

import broadcast.finish as FI
import video.view as VV
from broadcast.view import Cast, clock
from video.room import GAP, TOP

MINE = ("bset", "bdesk", "bdone", "btv")
JOBS = (("bset", "Plató", "Las cámaras, los micrófonos, las escenas y los rótulos de tu plató"), ("bdesk", "Mesa", "Ver, cambiar de cámara y grabar"),
        ("bdone", "Grabado", "Lo que has grabado: verlo o llevarlo a Montar"), ("btv", "Pantalla", "Ver lo que sale en otra pantalla"))
ICONS = {"bset": "camara", "bdesk": "claqueta", "bdone": "a_video", "btv": "vista_previa"}
PLACE = {"set": "bset", "desk": "bdesk", "done": "bdone"}


class CastView(VV.VideoView):
    TASKS = (*VV.TASKS, *JOBS)
    PARTS = (*VV.PARTS, ("cast", "Broadcast", MINE))
    SAMPLES = {**VV.SAMPLES, "bset": ("8",), "bdone": ("88",)}
    PANELS = {**VV.PANELS, **{k: w for k, w, _t in JOBS}}
    cast: Cast | None = None

    def __init__(self, cfg: str, doc: dict | None = None):
        import video_frame as VF
        VF.VideoDeck.icons = {**VF.VideoDeck.icons, **ICONS}
        super().__init__(cfg, doc)
        self.cast = Cast(cfg, self)
        self.cast.hide()
        self.cast.changed.connect(self._cast_changed)
        self.cast.to_editor.connect(self.bring_recording)
        self._sync()

    # ------------------------------------------------------------ la parte
    def casting(self) -> bool:
        return self.part == "cast" and self.cast is not None

    def has(self) -> bool:
        return True if self.part == "cast" else super().has()

    def set_part(self, part: str) -> None:
        was = self.part
        if part == was:
            return
        super().set_part(part)
        if part == "cast":
            self.cast.setFocus()
        elif was == "cast":
            self.cast.hide()
            if not self.cast.desk.recording:                   # fuera de aquí no se queda ninguna cámara encendida
                self.cast.off()
            self.resizeEvent()

    def part_for(self, last: str) -> str:
        return super().part_for("cut" if last == "cast" else last)       # abrir Video nunca abre las cámaras ni tapa un montaje

    def press(self, key: str) -> None:
        c = self.cast
        if key in MINE:
            if self.part != "cast":
                self.set_part("cast")
            if key == "btv":
                c.screens_menu()
            else:
                c.go({v: k for k, v in PLACE.items()}[key])
        elif self.part == "cast":                                        # las teclas de montar, aquí, no hacen nada
            return
        else:
            super().press(key)

    def _sync(self) -> None:
        super()._sync()
        c = self.cast
        if c is None:
            return
        for k in MINE:
            self.bt[k].set_on(self.part == "cast" and PLACE.get(c.where) == k)
        self.bt["bset"].set_value(str(len(c.p["cams"])) if c.p else "")
        n = len(FI.recordings(self.cfg)) if self.part == "cast" else 0
        self.bt["bdone"].set_value(str(n) if n else "")
        self.bt["bdesk"].setEnabled(c.p is not None)

    def _cast_changed(self) -> None:
        self._sync()

    def _notices(self) -> None:
        c = self.cast
        if c is None:
            return super()._notices()
        st = c.desk.state
        if c.desk.recording and not (self.part == "cast" and c.where == "desk"):       # en la mesa ya lo dice su panel, y aquí taparía lo que sale
            text = f"●  Grabando · {clock(st.get('seconds', 0))}" if st.get("state") == "recording" else "Guardando…"
            return self._show_notice(text, "" if self.part == "cast" else "Ver", None if self.part == "cast" else lambda: self.press("bdesk"), alert=True)
        super()._notices()

    # ------------------------------------------------------------ colocarla
    def _place(self) -> None:
        c = self.cast
        if c is None:
            return
        on = self.part == "cast"
        if on:
            if self.mc is not None:
                r = self.mc.free
                line = self.line.geometry()
                r = QRect(r.x(), r.y(), max(r.width(), line.right() - r.x() + 1), line.bottom() + 1 - r.y())
            else:
                r = QRect(GAP, TOP, self.width() - 2 * GAP, self.bar.y() - 14 - TOP)
            c.setGeometry(r)
            for w in (self.line, self.start, self.stage):
                w.hide()
        elif not self.line.isVisible() and self.mc is None:
            self.line.show()
        c.setVisible(on)
        if on:
            c.lower()

    def lay_picture(self, r) -> None:
        super().lay_picture(r)
        self._place()

    def resizeEvent(self, e=None):
        super().resizeEvent(e)
        self._place()

    def _css(self) -> str:
        if self.cast is not None:
            self.cast.dress()
        return super()._css()

    # ------------------------------------------------------------ llevar a Montar, exportar y cerrar
    def bring_recording(self, rec: dict) -> None:
        import broadcast.montar as MO
        import video.model as M
        try:
            doc = MO.project(rec)
        except (M.VideoError, OSError, ValueError) as e:
            import errores
            errores.report(e, accion="broadcast.montar")
            return self.say(str(e) if isinstance(e, M.VideoError) else "No se ha podido llevar a Montar: algún archivo no se puede leer.")
        if not self.save():
            return
        self.STORE.save(self.cfg, doc)
        self.set_part("cut")
        self.open_doc(doc)

    def export(self) -> None:
        if self.part == "cast":
            return self.say("Lo grabado ya está guardado. Para retocarlo y exportarlo, ve a Grabado y pulsa «Llevar a Montar».")
        super().export()

    def may_close(self) -> bool:
        return self.cast.may_close() and super().may_close()

    def shutdown(self) -> None:
        if not self.gone and self.cast is not None:
            self.cast.shutdown()
        super().shutdown()
