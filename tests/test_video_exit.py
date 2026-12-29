"""Cerrar PhootFlow con VIDEO encendido: el programa entero en otro proceso, y se mira con qué código sale. Un hilo de VIDEO vivo al
salir lo tumbaba («QThread: Destroyed while thread is still running», 0xC0000409). «reproduciendo» mira además que darle a reproducir
con el sonido aún preparándose no lo congele (`video.sound_qt.ready`)."""
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

CHILD = textwrap.dedent(r'''
    import faulthandler, os, sys, tempfile, time
    sys.path.insert(0, os.getcwd())
    faulthandler.enable()
    faulthandler.dump_traceback_later(100, exit=True)       # si no se cierra, dice dónde está y no deja el proceso suelto
    import aislar
    aislar.activate(temp=True)
    how = sys.argv.pop(1)
    import app as A
    import entitlements as EN
    import video.model as M
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication, QMessageBox
    from tests import video_media as V
    from video.store import STORE
    A.LIC.ensure, A.LIC.watch = lambda *a, **k: True, lambda sh: QTimer.singleShot(300, lambda: go(sh))      # lo último antes de `exec`
    A.Main.load_models, A.Main.check_update = lambda s: None, lambda s, m: None
    A.Shell.remember_start, A.Shell._entitlements = False, lambda s: EN.Entitlements(None)
    QMessageBox.question = lambda *a, **k: QMessageBox.Yes
    d, got = tempfile.mkdtemp(), {}

    def until(ok, s=30):
        end = time.time() + s
        while not ok():
            assert time.time() < end, "no llega"
            QApplication.processEvents()
            time.sleep(.005)

    def go(sh):
        try:
            assert sh.switch("video")
            v = sh.video
            if how != "vacio":
                v.add_files([V.video(os.path.join(d, "a.mp4"), 100), V.photo(os.path.join(d, "b.jpg")), V.video(os.path.join(d, "c.mp4"), 100, size=(1920, 1080))])
                got["id"] = v.doc["id"]
            if how in ("reproduciendo", "cambiar"):
                os.environ.pop("QT_QPA_PLATFORM")            # con el altavoz de verdad (el material es mudo)
                v.player.play()
                until(lambda: v.player.t > 0)
            if how == "cambiar":
                assert sh.switch("studio") and not v.player.playing and sh.switch("video") and sh.switch("events")
            if how == "exportando":
                v.export_to(os.path.join(d, "sale.mp4"))
                assert v.job is not None
            if how == "sin-cerrar":
                return QApplication.exit(0)
            assert sh.close()
        except BaseException:
            import traceback
            traceback.print_exc()
            QApplication.exit(9)
    code = 8
    try:
        A.main()
    except SystemExit as e:
        code = e.code
    if got:
        print("GUARDADO", len(M.main_track(STORE.load(A.CFG_DIR, got["id"]))["clips"]), flush=True)
    sys.exit(code)
''')


class Exit(unittest.TestCase):
    def run_it(self, args, **env):
        e = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "PYTHONIOENCODING": "utf-8", "PHOOTFLOW_VIDEO": "1", "PHOOTFLOW_MARCO_C": "0", **env}
        with tempfile.TemporaryFile() as f:                       # a un archivo: con tuberías, un nieto vivo dejaría colgada la prueba
            p = subprocess.Popen([sys.executable, *args], cwd=ROOT, env=e, stdout=f, stderr=f)
            try:
                code = p.wait(180)
            except subprocess.TimeoutExpired:
                p.kill()
                code = "colgado"
            f.seek(0)
            return code, f.read().decode("utf-8", "replace")

    def test_closing_the_window(self):
        for how in ("vacio", "parado", "reproduciendo", "cambiar", "exportando", "sin-cerrar"):
            with self.subTest(how):
                code, text = self.run_it(["-c", CHILD, how], PHOOTFLOW_MARCO_C="1" if how == "parado" else "0")
                self.assertEqual(code, 0, text[-3000:])
                if how != "vacio":
                    self.assertIn("GUARDADO 3", text)

    def test_selftest(self):
        """Crea todas las vistas y sale sin cerrar la ventana."""
        code, text = self.run_it(["app.py", "--selftest"])
        self.assertEqual(code, 0, text[-3000:])


if __name__ == "__main__":
    unittest.main()
