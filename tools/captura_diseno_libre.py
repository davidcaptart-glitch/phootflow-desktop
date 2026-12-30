"""«Diseño libre» de Joyería (D-539), con la ventana y el motor de verdad y joyas inventadas: añadir, una piedra, en fila, en círculo, una zona y cuatro vistas.

    python tools/captura_diseno_libre.py <carpeta> [1920x1080] [noche|dia] [viejo]

`viejo` = sin el marco nuevo. Los datos van a una carpeta de usar y tirar."""
import os
import shutil
import sys
import tempfile
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
DEST = os.path.abspath(sys.argv[1])
OLD = "viejo" in sys.argv
sys.argv = [a for a in sys.argv if a != "viejo"] + ["gl"]
import capturas_espacios as CE  # noqa: E402  — deja puesta la pantalla y el aspecto
import numpy as np  # noqa: E402
from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

pump = CE.pump
SOL = {"size": 54.0, "metal": "gold750y", "band": {"width": 2.6, "thick": 1.9}, "stone": {"w": 6.0}, "setting": {"type": "prongs", "count": 6, "prong": 0.8}}
WIDE = {"size": 54.0, "metal": "gold750y", "band": {"width": 6.5, "thick": 2.0, "type": "flat"}, "stone": None, "setting": None}


def wait(f, s: float = 200.0) -> None:
    end = time.time() + s
    pump(.3)
    while time.time() < end and (f.busy or f.jw and f.jw["spot"] and not f.jewel_ready() and not f.jw_left):
        pump(.05)
    pump(.6)


def tap(f, p) -> bool:
    """Un clic de verdad en ese punto de la pieza (mm), en la vista activa."""
    from forms_canvas import GZ, UP
    c = f.v
    i = c.layout3d.active
    x, y, w, h = c.layout3d.rects(c.width(), c.height())[i]
    q, ok = GZ.project(c.layout3d.cams[i], w, h, (np.array(p, float) @ UP.T).reshape(1, 3))
    at = QPoint(round(q[0][0] + x), round(q[0][1] + y))
    QTest.mouseClick(c, Qt.LeftButton, Qt.NoModifier, at)
    pump(.1)
    return bool(f.jw and f.jw["spot"])


def on_ring(f, deg: float, y: float = 0.0) -> list[float]:
    """Un punto del lomo del aro, a esos grados de lo más alto."""
    a = np.radians(deg)
    b = f.v.shown.faces
    r = max(fc["round"][2] if len(fc.get("round") or ()) > 2 else 0 for fc in b) or RO[0]
    return [r * np.sin(a), y, r * np.cos(a)]


RO = [10.0]


def main() -> None:
    import app as A
    import entitlements as EN
    import settings_link as SL
    from jewelry import rings as R
    os.makedirs(DEST, exist_ok=True)
    tmp = tempfile.mkdtemp(prefix="PhootFlow-", dir=os.environ.get("PUBLIC") or tempfile.gettempdir())
    try:
        SL.notices = lambda *a, **k: []
        A.CFG_DIR = os.path.join(tmp, "PhootFlow")
        A.Main.load_models = lambda self: None
        A.Main.check_update = lambda self, manual: None
        A.Shell.remember_start = False
        A.make_app()
        shots = CE.Shots(DEST, "jewelry", "Joyería")
        shots.n = 60
        CE.install(shots)
        sh = shots.sh = A.Shell()
        sh._ent = EN.Entitlements(None)
        sh.apply_rights()
        sh.setAttribute(Qt.WA_DontShowOnScreen, True)
        sh.resize(CE.W, CE.H)
        sh.show()
        sh.frame_c.set_on(not OLD)
        sh.switch("ws:jewelry")
        pump(1)
        j = next(x for k, x in sh._ws_views().items() if "jewelry" in k)

        def open_ring(ring, name):
            sh.switch("ws:jewelry")
            j.new_project(R.clean(ring))
            j.doc["name"] = name
            j.commit("Nombre")
            j.save_now()
            end = time.time() + 90
            pump(.5)
            while time.time() < end and (j.busy() or not j.solid_ok()):
                pump(.05)
            RO[0] = R.values(j.ring)["aro_fuera"]
            j.trips.to_forms()
            pump(1)
            f = sh.made("forms")
            wait(f)
            return f
        STEPS(open_ring, shots, j, sh)
    except Exception:
        traceback.print_exc()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
        sys.stdout.flush()
        import aislar
        aislar._finish()
        os._exit(0)


def STEPS(open_ring, shots, j, sh) -> None:
    only = os.environ.get("PASOS", "").split(",")
    go = lambda k: only == [""] or k in only  # noqa: E731
    f = open_ring(SOL, "Solitario Alba")
    if go("elegir"):
        shots.save("diseño libre elegir", "La joya en FORMS, con su metal y su piedra")
    if go("anadir"):
        f.set_tool("jadd")
        pump(1)
        tap(f, on_ring(f, 38))
        wait(f)
        f.use_jewel(count=3, both=True, shrink=0.8)
        wait(f)
        shots.save("diseño libre añadir", "Formas pegadas al aro, a los dos lados")
        f.jewel_done()
        wait(f)
    if go("fila"):
        f.set_tool("jstone")
        f.use_jewel(many="row")
        tap(f, on_ring(f, 66))                           # pasadas las bolas: encima de ellas no caben
        wait(f)
        shots.save("diseño libre fila", "Una fila de piedras que sigue el aro")
        f.set_tool("select")
        wait(f)
    if go("circulo"):
        f = open_ring(SOL, "Halo Alba")
        f.set_tool("jstone")
        f.use_jewel(many="round")
        wait(f)
        f.ui.set_mode("quad")
        pump(1)
        shots.save("diseño libre círculo cuatro vistas", "Un círculo alrededor de la piedra central")
        f.ui.set_mode("single")
        f.set_tool("select")
        wait(f)
    if go("zona"):
        f = open_ring(WIDE, "Alianza Lucía")
        shots.save("diseño libre alianza", "La alianza, antes de tocarla")
        f.set_tool("jstone")
        f.use_jewel(many="zone")
        tap(f, on_ring(f, 10))
        t = time.time()
        wait(f)
        print('zona', round(time.time() - t, 1), 's', f.trial_bad() if f.trial else '')
        shots.save("diseño libre zona", "Una zona del aro cubierta de piedras")
    if go("curva"):
        f = open_ring({**WIDE, "band": {"width": 6.5, "thick": 2.2, "type": "half_round"}}, "Alianza curva")
        f.set_tool("jstone")
        f.use_jewel(many="zone")
        tap(f, on_ring(f, 10))
        t = time.time()
        wait(f)
        print('curva', round(time.time() - t, 1), 's', f.trial_bad() if f.trial else '')
        shots.save("diseño libre zona curva", "Lo mismo en un aro de media caña")


if __name__ == "__main__":
    main()
