"""Salir de PhootFlow con Edits trabajando: el proceso acaba con código 0 y lo último editado queda guardado.

Caía (0xC0000005) si se salía mientras un hilo cargaba MediaPipe, que arrancaba el audio de Windows con `sounddevice`. Cada
caso va en un proceso aparte: lo que se mira es su código de salida, que dentro de la propia prueba no se ve."""
import tests._qt_env  # noqa: F401
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HEAD = """
import tests._qt_env, os, sys, threading, time, json
import net
def _no(*a, **k): raise OSError("sin red")
net.urlopen = _no
"""
EDITS = HEAD + """
import cv2, numpy as np
from PySide6.QtWidgets import QApplication
qa = QApplication.instance() or QApplication([])
import edits, edits_engine as EE
d = sys.argv[1]
os.makedirs(d + "/fotos", exist_ok=True)
for n in "abcdef":
    cv2.imwrite(d + f"/fotos/{n}.jpg", (np.random.default_rng(0).random((300, 400, 3)) * 255).astype(np.uint8))
v = edits.EditsView(d + "/cfg")
v.resize(1200, 800)
v.show()
def until(ok, s=40):
    t = time.time()
    while not ok() and time.time() - t < s:
        qa.processEvents()
        time.sleep(.002)
    assert ok()
def opened():
    v.open_folder(d + "/fotos")
    until(lambda: v.base is not None and v._shown > 0)
def alive():
    return [t.name for t in threading.enumerate() if t is not threading.main_thread()]
"""


def start(code: str, *args):
    return subprocess.Popen([sys.executable, "-c", code, *args], cwd=ROOT, stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace")


class Exit(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(t.cleanup)
        self.d = t.name

    def ends(self, p, sec: int = 120) -> dict:
        out, err = p.communicate(timeout=sec)
        self.assertEqual(p.returncode, 0, f"{p.returncode & 0xffffffff:#x} {err[-1500:]}")
        return json.loads(out.strip().splitlines()[-1])

    @unittest.skipUnless(importlib.util.find_spec("mediapipe"), "sin MediaPipe")
    def test_mediapipe_never_starts_the_audio(self):
        with open(os.path.join(self.d, "sounddevice.py"), "w", encoding="utf-8") as f:     # aunque esté instalado de verdad
            f.write("print('AUDIO ARRANCADO', flush=True)\n")
        r = self.ends(start(HEAD + textwrap.dedent("""
            sys.path.insert(0, sys.argv[1])
            import eyes
            ok = eyes._mediapipe()[2].FaceLandmarker is not None
            left = "sounddevice" in sys.modules         # que quien lo quiera después pueda importarlo
            print(json.dumps([ok, left]))
        """), self.d))
        self.assertEqual(r, [True, False])
        p = start("import sys; sys.path.insert(0, sys.argv[1]); import eyes; eyes._mediapipe()", self.d)
        self.assertNotIn("AUDIO", p.communicate(timeout=120)[0])

    def test_leaving_as_soon_as_a_photo_opens(self):
        """Varios a la vez: con el equipo cargado caían 8 de cada 10."""
        ps = [start(EDITS + "opened()\nv.close()\nprint(json.dumps(alive()))", os.path.join(self.d, str(i))) for i in range(6)]
        for p in ps:
            self.assertEqual(self.ends(p), [])

    def test_leaving_studio_as_soon_as_a_photo_opens(self):
        """Lo mismo en Studio: se cierra y se destruye la vista con las miniaturas, la foto y el revelado en marcha."""
        code = EDITS.replace("import edits, edits_engine as EE", "import studio").replace("edits.EditsView", "studio.StudioView") + textwrap.dedent("""
            from PySide6.QtCore import QEvent
            v.open_folder(d + "/fotos")
            until(lambda: v.cur is not None)
            v._set("exposure", 0.5, True)
            v.close()
            left = alive()
            v.deleteLater()
            qa.sendPostedEvents(None, QEvent.DeferredDelete)
            import studio_engine as SE
            print(json.dumps([left, SE.load(d + "/fotos", d + "/fotos/a.jpg").get("exposure")]))
        """)
        ps = [start(code, os.path.join(self.d, "s" + str(i))) for i in range(4)]
        for p in ps:
            self.assertEqual(self.ends(p), [[], 0.5])

    def test_shutdown_waits_for_work_and_the_last_edit_is_saved(self):
        for how in ("close", "shutdown"):
            r = self.ends(start(EDITS + textwrap.dedent(f"""
                done = []
                EE.retouch_hints = lambda *a: (time.sleep(.6), done.append(1), {{"texts": []}})[-1]
                opened()
                until(lambda: v._hint_q is not None and v._hint_q.empty())
                EE.add_layer(v.doc, "text", text="Lo último")
                v.{how}()
                v.{how}()                               # dos veces no estorba
                saved = EE.load(v.folder, v.cur.path)
                print(json.dumps([done, alive(), [l["kind"] for l in saved["layers"]]]))
            """), os.path.join(self.d, how)))
            self.assertEqual(r, [[1], [], ["text"]], how)

    def test_a_stuck_thread_does_not_hang_the_exit(self):
        r = self.ends(start(EDITS + textwrap.dedent("""
            EE.retouch_hints = lambda *a: time.sleep(600)
            v.stop_threads.__func__.__defaults__ = (.5,)
            opened()
            until(lambda: v._hint_q is not None and v._hint_q.empty())
            t = time.monotonic()
            v.close()
            print(json.dumps(time.monotonic() - t))
        """), self.d), 60)
        self.assertTrue(.4 < r < 5, r)


if __name__ == "__main__":
    unittest.main()
