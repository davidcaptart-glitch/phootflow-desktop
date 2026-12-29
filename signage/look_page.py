"""SIGNAGE STUDIO · Página «Vista 3D» (lámina aprobada SignageProduccion, 1): el vehículo con el rótulo puesto, para enseñarlo.

Se gira arrastrando; las miniaturas son los sitios de siempre (`stage3d.VIEWS`). Cómo se ve el vinilo se guarda en la propuesta; lo que se
marca encima y las partes que se esconden, no: son solo para mirar. «Guardar imagen…» escribe lo que se ve, siempre con su aviso."""
from __future__ import annotations

import os
import time

from PySide6.QtCore import QEvent, Qt, QTimer
from PySide6.QtWidgets import QApplication, QButtonGroup, QFileDialog, QHBoxLayout, QLabel, QVBoxLayout, QWidget

import icons as I
import theme as T
import ui as UI
import workspaces.view_kit as VK
from signage import catalog as C
from signage import model as SM
from signage import page_kit as PK
from signage import sheet as SH
from signage import stage3d as S3
from textos import claro, coma

NO_GL = "Este equipo no puede enseñar el 3D (hace falta OpenGL 3.3). La lámina y la producción funcionan igual."
SIZE = (2400, 1500)


def about(v: dict) -> str:
    d = [v["dims_mm"].get(k) for k in ("length", "width", "height")]
    size = f" de {' × '.join(f'{x / 1000:.2f}'.replace('.', ',') for x in d)} m" if all(d) else ""
    what = "un modelo genérico" if v["origin"] == "parametric" else "un vehículo medido por ti" if v.get("survey") else "un modelo"
    return f"«{v['name']}» es {what}{size}. Los metros son la chapa de cada lado, con los cristales sin descontar."


class Tag(QLabel):
    """El aviso que va siempre encima del 3D."""

    def __init__(self, parent, words: str = S3.STAMP):
        super().__init__(words, parent)
        self.setStyleSheet(f"background: rgba(14, 18, 28, 0.82); color: {T.WHITE}; border-radius: 6px; padding: 4px 9px; font-size: 12px;")
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.adjustSize()
        self.move(10, 10)

    def event(self, e) -> bool:
        done = super().event(e)
        if e.type() in (QEvent.Show, QEvent.Polish, QEvent.StyleChange, QEvent.FontChange):      # la letra del marco es más ancha
            self.adjustSize()
        return done


class LookPage(PK.WorkPage):
    def __init__(self, view):
        super().__init__(view, "Vista 3D", "Gira el vehículo arrastrando · la rueda acerca")
        self.b_save = self.primary("Guardar imagen…", tip="Lo que se ve ahora, en grande, para enseñarlo")
        self.b_save.clicked.connect(lambda: self.save_image())
        self.car = None
        self.vid = ""
        self.off: set[str] = set()
        self.view: S3.CarView | None = None
        h = QHBoxLayout(self.body)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(22)
        left = QVBoxLayout()
        left.setSpacing(10)
        self.stage = QWidget()
        self.stage.setMinimumHeight(300)
        self.stage.setStyleSheet("background: transparent;")
        self.stage_lay = QVBoxLayout(self.stage)
        self.stage_lay.setContentsMargins(0, 0, 0, 0)
        self.wait = VK.note("Preparando el vehículo…", "empty")
        self.wait.setAlignment(Qt.AlignCenter)
        self.stage_lay.addWidget(self.wait)
        left.addWidget(self.stage, 1)
        row = QHBoxLayout()
        row.setSpacing(12)
        self.shots: dict[str, PK.Shot] = {}
        for key, name, *_ in S3.VIEWS:
            b = PK.Shot(name)
            b.clicked.connect(lambda _=False, k=key: self.look(k))
            row.addWidget(b)
            self.shots[key] = b
        left.addLayout(row)
        self.foot = VK.note("", "muted")
        left.addWidget(self.foot)
        self.warn = VK.note("", "warn")
        left.addWidget(self.warn)
        h.addLayout(left, 1)
        side = QWidget()
        side.setFixedWidth(PK.SIDE_W)
        s = QVBoxLayout(side)
        s.setContentsMargins(0, 0, 0, 0)
        s.setSpacing(9)
        s.addWidget(PK.cap("Cómo se ve el vinilo"))
        chips = QHBoxLayout()
        chips.setSpacing(8)
        self.finish = QButtonGroup(self)
        self.fins = {}
        for k, name in SM.FINISHES.items():
            b = UI.chip(name)
            b.clicked.connect(lambda _=False, k=k: self.set_finish(k))
            self.finish.addButton(b)
            self.fins[k] = b
            chips.addWidget(b)
        chips.addStretch(1)
        s.addLayout(chips)
        s.addSpacing(6)
        s.addWidget(PK.cap("Ver encima"))
        self.c_joints = PK.check("Juntas entre puertas")
        self.c_zones = PK.check("Zonas donde no se imprime")
        self.c_extras = PK.check("Retrovisores y ruedas", True)
        for c in (self.c_joints, self.c_zones):
            c.toggled.connect(lambda _on: self._paint(False))
            s.addWidget(c)
        self.c_extras.toggled.connect(lambda _on: self._hide())
        s.addWidget(self.c_extras)
        s.addSpacing(6)
        s.addWidget(PK.cap("Partes"))
        self.parts = QVBoxLayout()
        self.parts.setSpacing(0)
        s.addLayout(self.parts)
        self.eyes: dict = {}
        self.b_render = VK.button("Hacer una foto mejor en RENDER ›", "ghost", tip="Con otras luces y otros fondos, y vuelta aquí")
        self.b_render.clicked.connect(lambda: self.v.to_render())
        self.b_render.setVisible(hasattr(view.host, "open_in"))
        s.addSpacing(6)
        s.addWidget(self.b_render)
        s.addStretch(1)
        h.addWidget(side)
        self.mini = QTimer(self, singleShot=True, interval=60, timeout=self._minis)
        view.cars.ready.connect(self._ready)

    # --- al día
    def fill_page(self) -> None:
        var, v = self.var, self.v._project_vehicle()
        self.vid = var["id"]
        self.fins[var["finish"]].setChecked(True)
        for b in self.fins.values():
            b.setEnabled(not SM.is_locked(var))
            b.setToolTip("La propuesta está aprobada: haz una copia para cambiarla" if SM.is_locked(var) else "")
        self.foot.setText(about(v))
        VK.clear_layout(self.parts)
        self.eyes = {}
        faces = SH.faces_of(v)
        self.off &= set(faces)
        for f in sorted(faces, key=list(S3.SIDES).index):
            row = QWidget()
            row.setObjectName("sgPart")
            row.setStyleSheet(f"QWidget#sgPart {{ border-bottom: 1px solid {T.LINE}; }}")
            r = QHBoxLayout(row)
            r.setContentsMargins(0, 5, 0, 5)
            r.addWidget(PK.text(S3.SIDES[f], T.TEXT_SOFT), 1)
            r.addWidget(PK.text(f"{coma(C.printable_area(v, f)):.2f} m²", T.TEXT_STRONG, 13, True, wrap=False))
            b = UI.icon_button("eye", "Enseñar o esconder esta parte", size=16)
            b.clicked.connect(lambda _=False, f=f: self.toggle(f, f in self.off))
            r.addWidget(b)
            self.eyes[f] = b
            self.parts.addWidget(row)
        self._eyes()
        self.b_save.setEnabled(False)
        if self.view is None and self.car is None:
            self.wait.setText("Preparando el vehículo…")
        self.v.cars.want(self.vid)

    def _ready(self, vid: str, car, err: str) -> None:
        if vid != self.vid or not self.isVisibleTo(self.v):
            return
        self.car = car
        if car is None:
            self._fail(f"No se ha podido preparar el vehículo: {err}")
            return
        if self.view is None:
            self.view = S3.CarView(self.stage)
            self.view.glFailed.connect(lambda _w: self._fail(NO_GL))
            self.view.cameraChanged.connect(lambda _i: self._mark_shot())
            self.stage_lay.addWidget(self.view)
            self.tag = Tag(self.view)
        self.wait.hide()
        self.view.show()
        self.warn.setText("\n".join(n for n in car.notes if not n.startswith("Medidas orientativas")))
        self.b_save.setEnabled(True)
        self._paint()

    def _fail(self, why: str) -> None:
        if self.view is not None:
            self.view.hide()
        self.wait.setText(why)
        self.wait.show()
        self.b_save.setEnabled(False)

    def _paint(self, minis: bool = True) -> None:
        if self.view is None or self.car is None:
            return
        self.view.show_car(self.car, S3.shown(self.car, self.c_joints.isChecked(), self.c_zones.isChecked()))
        self._hide()
        self._mark_shot()
        if minis:
            self.mini.start()

    def _minis(self) -> None:
        if self.view is None or not self.view.r.ok:
            return
        for k, b in self.shots.items():
            b.set_image(self.view.small(k, 2 * max(120, b.width()), 2 * b.h))

    # --- mirar
    def look(self, key: str) -> None:
        if self.view is not None:
            self.view.look(key)
        self._mark_shot()

    def _mark_shot(self) -> None:
        for k, b in self.shots.items():
            b.setChecked(self.view is not None and self.view.view_key == k)

    def _hide(self) -> None:
        if self.view is not None and self.car is not None:
            self.view.set_hidden(S3.hidden(self.car, self.off, self.c_extras.isChecked()))

    def _eyes(self) -> None:
        for f, b in self.eyes.items():
            b.setIcon(I.icon("eye_off" if f in self.off else "eye", 16, T.FAINT if f in self.off else T.ICON))

    def toggle(self, face: str, on: bool) -> None:
        (self.off.discard if on else self.off.add)(face)
        self._eyes()
        self._hide()

    def set_finish(self, finish: str) -> None:
        if self.var is None or SM.is_locked(self.var) or self.var["finish"] == finish:
            return
        SM.set_variant(self.doc, self.var["id"], finish=finish)
        self.v._changed("Cómo se ve el vinilo", "finish")
        self.fins[finish].setChecked(True)
        self.v.cars.want(self.vid)

    # --- guardar
    def save_image(self, path: str | None = None, size=SIZE, samples: int = 48) -> str | None:
        if self.view is None or self.car is None or not self.view.r.ok:
            return None
        var = self.var
        if path is None:
            if not self.v.ask:
                return None
            path, _ = QFileDialog.getSaveFileName(self, "Guardar imagen", f"{self.doc['name']} - {var['name']}.jpg", "Imagen (*.jpg *.png)")
            if not path:
                return None
        if not path.lower().endswith((".jpg", ".jpeg", ".png")):
            path += ".jpg"
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            img = S3.picture(self.v.offscreen(), self.car, size=size, samples=samples, cam=self.view.cam, scene=self.view.sc,
                             hide=S3.hidden(self.car, self.off, self.c_extras.isChecked()))
            if not img.save(path, quality=92):
                raise OSError("no se puede escribir ahí")
        except (OSError, RuntimeError) as e:
            self.v._warn(f"No se ha podido guardar la imagen: {claro(e)}")
            return None
        finally:
            QApplication.restoreOverrideCursor()
            self.view.update()
        import export_visible as EV
        EV.note_exports([path], None, "graphics")
        self.doc["renders"].append({"when": time.time(), "variant": var["id"], "path": path})
        self.v._changed("Guardar una imagen")
        self.v._refresh_project()
        self.v.saved_lbl.setText(f"Guardada: {os.path.basename(path)}")
        return path

    def release(self) -> None:
        if self.view is not None:
            self.view.release_gl()
