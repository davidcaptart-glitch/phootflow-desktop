"""Capturas de MOTION dentro del programa, con el marco nuevo y un rótulo dibujado.

    python tools/captura_motion.py <carpeta>"""
import os
import sys
import time
from fractions import Fraction as F

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(HERE), HERE]
os.environ["PHOOTFLOW_VIDEO"] = "1"


def main(out: str) -> None:
    import tests._qt_env  # noqa: F401
    from PySide6.QtWidgets import QApplication

    import medir_motion as MM
    import motion.ops as O
    from tests.shell_frame_case import FrameCase

    def wait(ms):
        end = time.time() + ms / 1000
        while time.time() < end:
            QApplication.processEvents()
            time.sleep(.004)

    def shot(name):
        wait(250)
        sh.grab().save(os.path.join(out, name + ".png"))
    FrameCase.setUpClass()
    sh, f = FrameCase.sh, FrameCase.f
    sh.switch("motion")
    v = sh.made("motion")
    v.open_doc(MM.scene())
    f.set_on(True)
    f.set_environment("PF-VID")
    sh.switch("motion")
    sh.resize(1920, 1080)
    wait(200)
    logo = next(c for c in v.doc["layers"] if c["kind"] == "group")["id"]
    v.tl.choose([logo])
    v.player.seek(F(4, 5))
    v.mc.press("move")
    shot("2_movimiento")

    def points(d):
        O.add_key(d, logo, "pos", F(6, 5))
        O.set_value(d, logo, "pos", F(3), [1500, 300])
        O.set_value(d, logo, "pos", F(11, 5), [950, 250])
    v.act("Puntos", points)
    v.tl.choose_key(logo, "pos", F(6, 5))
    v.player.seek(F(11, 5))
    v.mc.press("ease")
    shot("2_puntos_y_curva")
    sh.resize(1366, 768)
    wait(200)
    v.mc.press("move")
    shot("2_portatil")
    brought(sh, v, wait, shot)
    f.set_on(False)
    sh.s.remove("shell")
    sys.stdout.flush()
    os._exit(0)          # solo es una captura: sin cerrar el programa entero


def brought(sh, v, wait, shot) -> None:
    """Un logo de Vector y un cartel de Graphics, enlazados; el logo cambia en Vector."""
    import tempfile

    import graphics_engine as G
    import shell_open as SO
    import vector_model as VM
    from tests.test_motion_link import logo, poster

    def rest():
        wait(100)
        while v.work is not None or v.jobs or v.reading is not None:
            wait(20)
    home = tempfile.mkdtemp()
    art = logo()
    path = VM.save(art, os.path.join(home, "Logo.pfvector"))
    v.new_doc()
    v.bring([G.save(poster(), home), path])
    rest()
    v.show_page("move")
    sh.resize(1920, 1080)
    wait(300)
    v.player.seek(F(2))
    art["root"]["children"][0]["children"][1]["children"][0]["style"]["fill"] = "#FF7A5C"
    VM.save(art, path)
    v.look()
    rest()
    shot("3_traido")
    sh.resize(1366, 768)
    wait(200)
    shot("3_traido_portatil")
    key = next(k for k in v.side.cards if k[0].endswith(".pfvector"))
    v.edit_link(key)
    wait(400)
    print("en Vector:", sh.env, "· vuelta:", (SO.trip(sh) or {}).get("label"))
    shot("3_en_vector")
    SO.go_back(sh)
    wait(300)
    print("de vuelta:", sh.env)


if __name__ == "__main__":
    main(sys.argv[1])
