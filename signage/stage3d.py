"""SIGNAGE STUDIO · El vehículo en su plató: fondo, luces, cámaras y lo que se dibuja encima. Todo es para enseñar.

- `VIEWS`: los cinco sitios desde los que se mira; `camera(car, clave, ancho/alto)` = la cámara de cada uno.
- `dress(car)` pone el fondo infinito y las luces de estudio en su escena (una vez); `turn(sc, yaw)` lleva el fondo detrás del vehículo.
- `shown(car, joints, zones)` = la misma escena con las juntas y las zonas que no se imprimen marcadas (el rótulo no se toca).
- `hidden(car, faces, extras)` = los objetos que no se ven. `picture(off, car, clave, …)` = una imagen acabada, con su aviso.
- `CarView` = el visor: girar arrastrando y rueda, sin meterse debajo del suelo.
"""
from __future__ import annotations

import math

import cv2
import numpy as np

from render3d import lights as LI
from render3d import link as L
from render3d import scene as SC
from render3d import shots as SHO
from render3d.views import ViewCamera
from render3d.viewer import SceneViewer
from signage import sheet as SH

SIDES = {"left": "Lado izquierdo", "right": "Lado derecho", "rear": "Trasera", "front": "Frontal", "top": "Techo"}
VIEWS = (("quarter", "Tres cuartos", 42, 9, 1.0), ("left", "Lado izquierdo", 90, 3, 0.96), ("front", "Frontal", 0, 4, 0.8),
         ("rear", "Trasera", 180, 4, 0.8), ("quarter_rear", "Tres cuartos atrás", 215, 10, 1.0))       # …, giro, altura y cuánto se acerca
EXPOSURE = -0.45                         # con las luces de estudio, que la chapa blanca no se queme
FOCAL = 70.0
FLOOR = "#E9EDF0"
STAMP = "Vista para enseñar · no sirve para fabricar"
PITCH = (1.0, 80.0)                      # el suelo tapa lo que se mirase desde abajo
JOINT, ZONE = (64, 120, 255), (60, 60, 230)      # BGR: naranja y rojo


def box(car) -> tuple[np.ndarray, np.ndarray]:
    """La caja del vehículo, sin el fondo."""
    return SC.bbox(car.scene, {n["id"] for n in car.scene["nodes"] if n.get("role") != "backdrop"})


def dress(car) -> None:
    sc = car.scene
    if any(n.get("role") == "backdrop" for n in sc["nodes"]):
        return
    lo, hi = box(car)
    c, r = (lo + hi) / 2, float(np.linalg.norm(hi - lo) / 2)
    prim = LI.backdrop_prim(r)
    prim["mat"] = SC.add_material(sc, SC.material(name="Fondo", color=FLOOR, roughness=0.95, double_sided=True))
    nid = SC.add_object(sc, prim, "Fondo")
    SC.node(sc, nid)["role"] = "backdrop"
    sc["lights"] = [LI.make(x, c, r) for x in LI.recipes()[0]["lights"]]
    turn(sc, VIEWS[0][2])


def turn(sc: dict, yaw: float) -> None:
    a = math.radians(yaw)
    m = np.eye(4)
    m[:3, :3] = [[math.cos(a), 0, math.sin(a)], [0, 1, 0], [-math.sin(a), 0, math.cos(a)]]
    for n in sc["nodes"]:
        if n.get("role") == "backdrop":
            n["matrix"] = m


def camera(car, key: str, aspect: float = 1.6) -> ViewCamera:
    _k, _n, yaw, pitch, near = next(v for v in VIEWS if v[0] == key)
    c = ViewCamera()
    c.yaw, c.pitch, c.ortho, c.view, c.fov = yaw, pitch, False, "persp", SHO.fov(FOCAL, (max(aspect, 0.2), 1.0))
    c.fit(box(car), aspect)
    c.dist *= near
    return c


def nodes_of(car, face: str) -> list[str]:
    n = L.FACE_NAMES[face]
    return [x["id"] for x in car.scene["nodes"] if x["name"] in (n, f"{n} (cristal)")]


def hidden(car, faces=(), extras: bool = True) -> set[str]:
    """Los objetos de las caras que no se quieren ver y, sin `extras`, retrovisores y ruedas."""
    out = {i for f in faces for i in nodes_of(car, f)}
    return out if extras else out | {n["id"] for n in car.scene["nodes"] if n["name"].startswith(("Retrovisor", "Rueda", "Llanta"))}


def _marked(v: dict, face: str, png: bytes, joints: bool, zones: bool) -> bytes:
    img = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_COLOR)
    u0, v0, u1, v1 = (float(x) for x in v["faces"][face]["rect_mm"])
    k = img.shape[1] / (u1 - u0)
    px = lambda pts: np.round([[(u - u0) * k, (v1 - w) * k] for u, w in pts]).astype(np.int32)  # noqa: E731
    if zones:
        over = img.copy()
        ps = [px(z["poly_mm"]) for z in v["zones"] if z["face"] == face and z["kind"] in ("glass", "no_print") and len(z.get("poly_mm") or ()) > 2]
        cv2.fillPoly(over, ps, ZONE, cv2.LINE_AA)
        img = cv2.addWeighted(over, 0.45, img, 0.55, 0)
        cv2.polylines(img, ps, True, ZONE, max(2, round(10 * k)), cv2.LINE_AA)
    if joints:
        for g in v["gaps"]:
            if g["face"] == face:
                cv2.polylines(img, [px(g["line_mm"])], False, JOINT, max(2, round(16 * k)), cv2.LINE_AA)
    return cv2.imencode(".png", img, [cv2.IMWRITE_PNG_COMPRESSION, 1])[1].tobytes()


def shown(car, joints: bool = False, zones: bool = False) -> dict:
    """La escena que se enseña. Sin nada marcado es la del vehículo; marcada, comparte con ella piezas, luces y cámara."""
    if not (joints or zones):
        return car.scene
    sc = {**car.scene, "materials": dict(car.scene["materials"]), "textures": dict(car.scene["textures"])}
    by_name = {n: f for f, n in L.FACE_NAMES.items()}
    for i, m in car.scene["materials"].items():
        f = by_name.get(m["name"])
        if f in SH.faces_of(car.vehicle) and m["maps"].get("base"):
            data = _marked(car.vehicle, f, sc["textures"][m["maps"]["base"]]["data"], joints, zones)
            sc["materials"][i] = {**m, "maps": {**m["maps"], "base": SC.add_texture(sc, data, name=m["name"], wrap="clamp")}}
    return sc


def stamp(img, text: str = STAMP):
    """El aviso escrito en la propia imagen, abajo a la izquierda: vaya donde vaya, se lee que no es para fabricar."""
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QFont, QFontMetricsF, QImage, QPainter
    img = img.convertToFormat(QImage.Format_RGB32)
    u = max(9.0, min(img.width(), img.height() * 1.6) / 70)
    f = QFont("Segoe UI")
    f.setPixelSize(round(u))
    w = QFontMetricsF(f).horizontalAdvance(text)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    r = QRectF(u, img.height() - 3 * u, w + 1.6 * u, 2 * u)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(14, 18, 28, 205))
    p.drawRoundedRect(r, u * 0.45, u * 0.45)
    p.setFont(f)
    p.setPen(QColor("white"))
    p.drawText(r, Qt.AlignCenter, text)
    p.end()
    return img


def picture(off, car, key: str = "quarter", size=(1600, 1000), samples: int = 48, cam: ViewCamera | None = None, scene: dict | None = None,
            hide=(), mark: bool = True):
    """Una imagen acabada (`render3d.still`: sombras suaves) desde uno de los sitios, o desde `cam`. Siempre lleva su aviso."""
    from render3d import still as ST
    dress(car)
    sc = scene or car.scene
    c = cam or camera(car, key, size[0] / size[1])
    turn(sc, c.yaw)
    s = SHO.new(sc, size=size, focal=FOCAL, view={**c.state(), "fov": SHO.fov(FOCAL, size)})
    s["auto"], s["exposure"] = False, EXPOSURE
    img = ST.render(off, sc, s, samples, hidden=hide)
    return stamp(img) if mark else img


class CarView(SceneViewer):
    """El vehículo, para mirarlo. Lo que se elige y se mueve lo pone quien lo hereda (`signage.move3d`)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.car = None
        self.view_key = "quarter"
        self.cube = False
        self.r.opts.update(grid=False, edges=False, exposure=EXPOSURE)
        self.cameraChanged.connect(self._stay)

    def show_car(self, car, scene: dict | None = None) -> None:
        """Pone el vehículo; si es el mismo, sigue mirando desde donde estaba."""
        new = self.car is not car
        self.car = car
        dress(car)
        self.set_scene(scene or car.scene, refit=False)
        if new:
            self.look(self.view_key)
        self._stay()

    def bbox(self):
        return box(self.car) if self.car else super().bbox()

    @property
    def cam(self) -> ViewCamera:
        return self.layout3d.cams[self.layout3d.main]

    def look(self, key: str) -> None:
        self.view_key = key
        if self.car:
            self.cam.restore(camera(self.car, key, self.width() / max(1, self.height())).state())
            self._stay()

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        if self.view_key:                            # mientras no se haya girado a mano, el vehículo sigue encuadrado
            self.look(self.view_key)

    def _stay(self, *_a) -> None:
        c = self.cam
        c.pitch = min(PITCH[1], max(PITCH[0], c.pitch))
        c.dist = min(c.radius * 9, max(c.radius * 0.8, c.dist))
        if self.sc:
            turn(self.sc, c.yaw)
        self.update()

    def _click(self, x, y, add) -> None:             # aquí no se elige nada
        pass

    def mouseMoveEvent(self, e) -> None:
        super().mouseMoveEvent(e)
        if self._press and self._press["moved"]:
            self.view_key = ""

    def wheelEvent(self, e) -> None:
        super().wheelEvent(e)
        self.view_key = ""
        e.accept()

    def small(self, key: str, w: int, h: int):
        """La vista desde otro sitio, a w×h px, con lo que ya tiene cargado el visor."""
        from render3d import gl as RG
        if not (self.r.ok and self.car):
            return None
        c = camera(self.car, key, w / h)
        turn(self.sc, c.yaw)
        self.makeCurrent()
        try:
            self._sync()
            return RG.render_to_image(lambda fbo: self.r.draw([(c, (0, 0, w, h), None)], w, h, fbo), w, h)
        finally:
            self.doneCurrent()
            turn(self.sc, self.cam.yaw)
