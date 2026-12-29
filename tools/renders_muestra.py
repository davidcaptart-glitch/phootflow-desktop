"""Seis imágenes de RENDER con piezas nuestras (`tools/piezas_muestra.py`), solo con lo que trae el programa: materiales, luces, despiece y corte.

    python tools/renders_muestra.py <carpeta> [rueda|despiece|encapsulado|corte|producto|metales|valvula …] [prueba]

Cada escena se guarda como escena de RENDER en `<carpeta>/datos`, con la pieza enlazada a FORMS: se puede abrir y retocar con el programa. `prueba` = a
960 × 540 y con menos muestras. La primera vez tarda: la rueda se calcula en FORMS."""
from __future__ import annotations

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "windows" if sys.platform == "win32" else "cocoa" if sys.platform == "darwin" else "xcb")      # hace falta OpenGL
import numpy as np  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from forms.store import STORE as PARTS  # noqa: E402
from render3d import link as LNK, lights as LT, materials as MT, pbr, scene as SC, scene_doc as SD, shots as SH, still as ST  # noqa: E402
from tools import piezas_muestra as PZ  # noqa: E402

BLACK = "#050506"
WHITE = "#FFFFFF"


class Studio:
    def __init__(self, dest: str, trial: bool):
        self.dest, self.cfg, self.trial = dest, os.path.join(dest, "datos"), trial
        self.keep = self.cfg
        os.makedirs(self.cfg, exist_ok=True)
        self.lib, self.off = MT.Library(self.cfg), pbr.SceneOffscreen()

    def piece(self, name: str) -> dict:
        """La pieza de FORMS, leída como la lee RENDER. Lo ya calculado se guarda aparte."""
        import pickle
        path = os.path.join(self.keep, name + ".pieza")
        if os.path.isfile(path):
            with open(path, "rb") as f:                              # lo ha escrito este mismo programa
                return pickle.load(f)
        d = PZ.PIECES[name]()
        PARTS.save(self.cfg, d)
        got = LNK.read(self.cfg, {"kind": "part", "path": PARTS.path_of(self.cfg, d["id"]), "project": d["id"], "item": d["id"]})
        for n in got["notes"]:
            print("  ", n)
        with open(path, "wb") as f:
            pickle.dump(got, f)
        return got

    def scene(self, name: str, title: str, stand: bool = False) -> None:
        """Una escena nueva con esa pieza. `stand` = el eje, tumbado hacia quien mira."""
        self.doc = SD.new_doc(title)
        self.blobs = SD.Blobs(SD.STORE.project_dir(self.cfg, self.doc["id"]))
        self.mid, _ = LNK.add(self.doc, self.blobs, self.piece(name))
        if stand:
            self.place([[1, 0, 0, 0], [0, 0, -1, 0], [0, 1, 0, 0], [0, 0, 0, 1.0]])

    def place(self, m) -> None:
        r = SC.node(self.doc, self.doc["models"][self.mid]["root"])
        r["matrix"] = (np.array(m, float) @ np.asarray(r["matrix"], float)).tolist()
        self.ground()

    def ground(self) -> None:
        r = SC.node(self.doc, self.doc["models"][self.mid]["root"])
        low = SC.bbox(self.sc)[0][1]
        m = np.asarray(r["matrix"], float)
        m[1, 3] -= low
        r["matrix"] = m.tolist()

    @property
    def sc(self) -> dict:
        return SD.resolve(self.doc, self.blobs)[0]

    def ids(self, *names) -> list:
        return [n["id"] for n in self.doc["nodes"] if n.get("name") in names]

    def dress(self, table: dict) -> None:
        """{objeto: (material de la biblioteca, lo que se cambia)}."""
        for name, (lib, more) in table.items():
            ids = self.ids(name)
            assert ids, (name, [n["name"] for n in self.doc["nodes"]])
            mid = MT.put(self.doc, self.blobs, self.lib, lib)
            if more:
                self.doc["materials"][mid]["edited"] = True          # el suyo: otro objeto con el mismo no cambia
                MT.edit(self.doc, mid, name=name, **more)
            MT.assign(self.doc, ids, mid)

    def light(self, recipe: str, backdrop: str | None = None, floor: dict | None = None, strength: float | None = None, extra=()) -> None:
        LT.apply(self.doc, self.sc, self.blobs, recipe)
        if backdrop:
            LT.set_backdrop(self.doc, self.sc, self.blobs, backdrop)
        b = LT.backdrop(self.doc)
        if b is not None and floor:
            MT.edit(self.doc, self.doc["meshes"][b["mesh"]]["prims"][0]["mat"], **floor)
        if backdrop == BLACK:                                         # negro del todo: sin pared en la que den las luces
            LT.remove_backdrop(self.doc)
            self.doc["env"].update(bg=BLACK, show=False)
        if backdrop == WHITE:                                         # blanco hasta la esquina
            self.doc["env"].update(bg=WHITE, show=False)
        if strength is not None:
            self.doc["env"]["strength"] = strength
        c, rad, _y = LT.subject(self.sc)
        self.doc["lights"] += [LT.make(s, c, rad) for s in extra]

    def frame(self, name: str, yaw: float, pitch: float, focal: float = 85, zoom: float = 1.0, shift=(0, 0), size=(1920, 1080), **more) -> dict:
        """Una cámara nueva, que encuadra lo que hay."""
        from render3d.views import ViewCamera
        sc = self.sc
        s = SH.new(sc, name, list(size), focal)
        c = ViewCamera()
        c.restore(s["view"])
        c.yaw, c.pitch, c.fov = yaw, pitch, SH.fov(focal, size)
        box = SC.bbox(sc, {n["id"] for n in SC.visible_nodes(sc) if n.get("role") != "backdrop"})
        c.fit(box, size[0] / size[1])
        c.dist /= zoom
        a = c.axes()
        c.target = c.target + a[0] * shift[0] * c.half + a[1] * shift[1] * c.half
        s["view"] = c.state()
        s.update(more)
        s = SH.clean(s)
        SH.add(self.doc, s)
        return s

    def shoot(self, name: str, *a, **kw) -> str:
        s = self.frame(name, *a, **kw)
        SD.STORE.save(self.cfg, self.doc)
        size, sc = s["size"], self.sc
        t = time.time()
        img = ST.render(self.off, sc, s, 48 if self.trial else 400, (size[0] // 2, size[1] // 2) if self.trial else None)
        path = os.path.join(self.dest, name + ".png")
        img.save(path)
        print(f"{name}: {time.time() - t:.0f} s", flush=True)
        return path


GLOW = "#19D3FF"
RUBBER = {"color": "#0C0C0D", "roughness": 0.78}
RIM = [{"name": "Borde de arriba", "type": "area", "yaw": 175, "pitch": 62, "dist": 2.6, "size": [2.2, .5], "lux": 9.0, "kelvin": 6000},
       {"name": "Rasante", "type": "area", "yaw": -78, "pitch": 14, "dist": 2.8, "size": [.5, 2.2], "lux": 3.2, "kelvin": 7000, "shadow": False}]


def tyre(s: Studio) -> None:
    s.dress({"Cubierta": ("pf.rubber", RUBBER), "Letras": ("pf.rubber", {"color": "#7A7E86", "roughness": .6}),
             "Llanta": ("pf.black_metal", {"color": "#2A2C31", "metallic": 1.0, "roughness": .3}), "Luces": ("pf.neon", {"color": GLOW, "emissive": GLOW, "emissive_strength": 1.6}),
             "Aro de trazos": ("pf.neon", {"color": GLOW, "emissive": GLOW, "emissive_strength": 1.2}), "Tapa": ("pf.black_metal", {"color": "#1B1C20", "metallic": 1.0, "roughness": .25}),
             "Tornillos": ("pf.chrome", {}), "Disco de freno": ("pf.brushed_steel", {"color": "#7E8186"})})


def wheel(s: Studio) -> None:
    s.scene("rueda", "Rueda deportiva", True)
    tyre(s)
    s.light("backlight", BLACK, None, .22, RIM)
    s.shoot("1_rueda", 34, 6, 85, 1.0, exposure=.8, glow=18, mirror=40, mirror_blur=40)
    s.shoot("1_rueda_frente", 0, 2, 105, 1.0, glow=18)


def apart(s: Studio) -> None:
    s.scene("rueda", "Rueda, en despiece", True)
    tyre(s)
    s.dress({"Llanta": ("pf.brushed_steel", {"color": "#8A94A3", "roughness": .3}), "Letras": ("pf.rubber", {"color": "#8C97A3", "roughness": .55}),
             "Tornillos": ("pf.steel", {"color": "#9FB4C6"}), "Tapa": ("pf.steel", {"color": "#6B7078", "roughness": .3})})
    for names, z in ((("Tapa",), 330), (("Tornillos",), 240), (("Llanta", "Luces", "Aro de trazos"), 90), (("Disco de freno",), -60), (("Cubierta", "Letras"), -300)):
        for i in s.ids(*names):                                       # a mano, como con «Mover»: las letras van con su goma
            m = np.asarray(SC.node(s.doc, i)["matrix"], float)
            m[1, 3] += z
            SC.node(s.doc, i)["matrix"] = m.tolist()
    s.ground()
    s.light("backlight", BLACK, None, .75, RIM)
    s.shoot("2_rueda_despiece", 58, 12, 85, 1.15, exposure=.9, glow=18, mirror=55, mirror_blur=25)


def package(s: Studio) -> None:
    s.scene("encapsulado", "Encapsulado PF-250")
    s.dress({"Base": ("pf.gold", {"color": "#C9A866", "roughness": .36}), "Cerámica": ("pf.ceramic", {"color": "#F4F4F2", "roughness": .5, "clearcoat": 0.0}),
             "Rótulo": ("pf.plastic_matte", {"color": "#4B4D52"}), "Patas": ("pf.silver", {"color": "#CFC9BC", "roughness": .2})})
    s.light("studio", "#8D97AC", {"roughness": .3}, .8, [
        {"name": "Cielo de estudio", "type": "area", "yaw": -140, "pitch": 40, "dist": 3.0, "size": [3.4, 2.2], "lux": 5.0, "kelvin": 5200, "shadow": False},
        {"name": "Frontal", "type": "area", "yaw": 50, "pitch": 6, "dist": 3.0, "size": [2.6, 1.6], "lux": 2.0, "kelvin": 5600, "shadow": False},
        {"name": "Lateral", "type": "area", "yaw": -40, "pitch": 6, "dist": 3.0, "size": [2.6, 1.6], "lux": 1.4, "kelvin": 5600, "shadow": False}])
    s.shoot("3_encapsulado", 32, 30, 85, 1.05, exposure=.2, mirror=45, mirror_blur=15)


COLORS = {"Soporte": "#12A5A0", "Alojamiento": "#8DB2CF", "Eje": "#F0A35E", "Polea grande": "#E6D21C", "Polea pequeña": "#25C327", "Chavetas": "#A9ADB4", "Rodamiento 1": "#8E86D8",
          "Rodamiento 2": "#8E86D8", "Tornillos": "#5E86B5", "Cabezas": "#5E86B5", "Tuercas": "#5E86B5", "Arandela y tornillo": "#C99B62"}


def drive(s: Studio, title: str) -> None:
    s.scene("transmision", title, True)
    s.dress({k: ("pf.plastic", {"color": v, "roughness": .4, "clearcoat": .3}) for k, v in COLORS.items()})


def section(s: Studio) -> None:
    drive(s, "Transmisión, en corte")
    for i in s.ids("Tapa"):
        SC.node(s.doc, i)["visible"] = False
    s.place([[0, 0, -1, 0], [0, 1, 0, 0], [1, 0, 0, 0], [0, 0, 0, 1.0]])          # el eje, de lado a lado
    s.light("product", "#33366B", {"roughness": 1.0})
    whole = s.ids("Eje", "Tornillos", "Cabezas", "Tuercas", "Chavetas", "Arandela y tornillo")
    s.shoot("4_transmision_corte", 0, 2, 1200, 1.0, cut={"axis": "z", "at": 50, "skip": whole})
    s.shoot("4_transmision_corte_3d", -36, 18, 85, 1.0, cut={"axis": "z", "at": 50, "skip": whole})


def product(s: Studio) -> None:
    drive(s, "Transmisión, producto")
    s.dress({"Tapa": ("pf.acrylic", {"color": "#5FD6D2", "opacity": .38, "transmission": 0.0, "roughness": .12})})
    s.light("product", WHITE, {"emissive": WHITE, "emissive_strength": .45})
    s.shoot("4_transmision_producto", 42, 18, 85, 1.0, mirror=10, mirror_blur=30)


GREY = "#26272C"
SOFT = [{"name": "Cielo de estudio", "type": "area", "yaw": -150, "pitch": 48, "dist": 3.0, "size": [3.2, 1.8], "lux": 4.0, "kelvin": 5600, "shadow": False},
        {"name": "Tira", "type": "area", "yaw": -70, "pitch": 18, "dist": 2.6, "size": [.35, 2.6], "lux": 3.0, "kelvin": 6200, "shadow": False},
        {"name": "Pantalla izquierda", "type": "area", "yaw": -28, "pitch": 12, "dist": 3.0, "size": [1.0, 2.8], "lux": 1.6, "kelvin": 5600, "shadow": False},
        {"name": "Pantalla derecha", "type": "area", "yaw": 82, "pitch": 14, "dist": 3.0, "size": [1.4, 2.8], "lux": 2.4, "kelvin": 5400, "shadow": False}]


def metals(s: Studio) -> None:
    s.scene("instrumento", "Cápsula barométrica")
    s.dress({"Plato": ("pf.brass", {"roughness": .24}), "Cápsula": ("pf.chrome", {"color": "#D9DADC", "roughness": .24}), "Apoyo": ("pf.brass", {"roughness": .2}),
             "Columnas": ("pf.brass", {"color": "#E2BE66", "roughness": .42}), "Tuercas moleteadas": ("pf.steel", {"roughness": .2}), "Puente": ("pf.brass", {"roughness": .26}),
             "Brazo": ("pf.steel", {"roughness": .18}), "Vástago": ("pf.steel", {"roughness": .12}), "Tubo de cobre": ("pf.copper", {"roughness": .24})})
    s.light("jewelry", GREY, {"roughness": .5}, 1.5, SOFT)
    s.shoot("5_metales", 28, 24, 85, 1.15, exposure=.75, mirror=22, mirror_blur=35)
    s.shoot("5_metales_cerca", 28, 20, 105, 1.7, (.05, .1), exposure=.75, fstop=11, mirror=22, mirror_blur=35)


def valve(s: Studio) -> None:
    s.scene("valvula", "Válvula antirretorno, por dentro")
    s.dress({"Cuerpo": ("pf.brass", {"roughness": .25}), "Asiento": ("pf.plastic_matte", {"color": "#E9E6DC"}), "Bola": ("pf.chrome", {"roughness": .08}),
             "Muelle": ("pf.steel", {"roughness": .22}), "Tapón": ("pf.steel", {"color": "#A9B2BE", "roughness": .28}), "Junta": ("pf.rubber", {"color": "#151516"})})
    s.light("jewelry", GREY, {"roughness": .6}, .8, SOFT)
    s.shoot("6_valvula_corte", 24, 14, 85, 1.0, exposure=.4, cut={"axis": "z", "at": 50, "skip": s.ids("Bola", "Muelle"), "color": "#C62420"}, mirror=18, mirror_blur=40)


SCENES = {"rueda": wheel, "despiece": apart, "encapsulado": package, "corte": section, "producto": product, "metales": metals, "valvula": valve}


def main() -> None:
    QApplication.instance() or QApplication([])
    args = sys.argv[2:]
    s = Studio(os.path.abspath(sys.argv[1]), "prueba" in args)
    for k, f in SCENES.items():
        if not set(args) - {"prueba"} or k in args:
            f(s)


if __name__ == "__main__":
    main()
