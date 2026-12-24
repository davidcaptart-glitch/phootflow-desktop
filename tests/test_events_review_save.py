"""Events: lo decidido en la ficha de la ventana (X/conservar, look, B/N, intensidad del LUT, recorte) se guarda en
revision.json y vuelve al abrir la sesión; la acción del registro guarda una sola vez y apunta una sola entrada en el
historial; los cambios en ráfaga se guardan una vez al parar y nunca se pierden al cerrar."""
import json
import os
import re
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: F401,E402
from PySide6.QtCore import QCoreApplication  # noqa: E402


def _pump(n: int = 5) -> None:
    for _ in range(n):
        QCoreApplication.processEvents()


class ReviewSave(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import app as A
        import entitlements as EN
        import history_shell as HSH
        cls.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.A = A
        cls.old_cfg = A.CFG_DIR
        A.CFG_DIR = os.path.join(cls.tmp.name, "cfg")          # el historial de la prueba, no el del usuario
        HSH.stop()
        cls.saved = (A.Main.load_models, A.Main.check_update)  # sin red
        A.Main.load_models = lambda self: None
        A.Main.check_update = lambda self, manual: None
        A.make_app()
        A.Shell.remember_start = False
        cls.sh = A.Shell()
        cls.sh._ent = EN.Entitlements(None)
        cls.sh.apply_rights()
        cls.sh.resize(1400, 900)
        cls.sh.show()
        _pump()

    @classmethod
    def tearDownClass(cls):
        import history_shell as HSH
        cls.sh.events.dirty = False
        cls.sh.close()
        cls.sh.deleteLater()
        _pump()
        HSH.stop()
        cls.A.CFG_DIR = cls.old_cfg
        cls.A.Main.load_models, cls.A.Main.check_update = cls.saved
        cls.tmp.cleanup()

    def _session(self, name: str, n: int = 3):
        import engine as E
        m = self.sh.events
        sesion = os.path.join(self.tmp.name, name)
        os.makedirs(sesion)
        m.src.setText(sesion)
        m.out.setText(os.path.join(sesion, "Editadas"))
        m.autosave = True
        m.photos = [E.Photo(os.path.join(sesion, f"IMG_{i:04d}.jpg"), thumb=b"x") for i in range(n)]
        m.fill_grid()
        self.sh.switch("events", quiet=True)
        _pump()
        m.save_review(force=True)
        m.grid.setCurrentRow(1)
        _pump()
        self.assertIs(m.cur, m.photos[1])
        return m, os.path.join(m.out_dir(), ".phootflow")

    def _reloaded(self, m, wd):
        """Las fotos como al volver a abrir la sesión: nuevas, con lo guardado en el disco."""
        import engine as E
        ps = [E.Photo(p.path, thumb=b"x") for p in m.photos]
        E.load_review(ps, wd)
        return ps

    def _actions(self) -> int:
        from history import live as HL
        HL.tracker("events").flush()
        host = self.sh.history_host
        host.refresh()
        hit = re.search(r"(\d+) acci", host.bar.sum.text())
        return int(hit.group(1)) if hit else 0

    def test_x_in_window_survives_reopening(self):
        m, wd = self._session("Ventana")
        m.set_keep(False)                                       # la X de la ficha, con el ratón
        with open(os.path.join(wd, "revision.json"), encoding="utf-8") as f:
            row = json.load(f)[os.path.basename(m.photos[1].path)]
        self.assertFalse(row["keep"])
        self.assertTrue(row["reviewed"])
        self.assertFalse(self._reloaded(m, wd)[1].keep)         # vuelve descartada al abrirla otra vez
        m.set_keep(True)
        self.assertTrue(self._reloaded(m, wd)[1].keep)

    def test_registry_action_saves_once_and_notes_once(self):
        import engine as E
        from actions import bind as AB
        m, wd = self._session("Accion")
        before = self._actions()
        real = E.save_review
        with mock.patch.object(E, "save_review", side_effect=real) as sv:
            self.assertTrue(AB.run("events.photo.reject"))
        self.assertEqual(sv.call_count, 1)                      # un solo guardado
        self.assertEqual(self._actions(), before + 1)           # una sola entrada en el historial
        self.assertFalse(self._reloaded(m, wd)[1].keep)

    def test_look_bw_and_burst_are_saved(self):
        import engine as E
        m, wd = self._session("Ficha")
        m.on_photo_look("Cálido")
        m.on_photo_bw("Alto contraste")
        ps = self._reloaded(m, wd)
        self.assertEqual((ps[1].look, ps[1].bw_style), ("Cálido", "Alto contraste"))
        m.p_lut.setEnabled(True)
        real = E.save_review
        with mock.patch.object(E, "save_review", side_effect=real) as sv:
            for v in (10, 20, 30, 40):                          # flechas o rueda: en ráfaga
                m.p_lut.setValue(v)
            self.assertEqual(sv.call_count, 0)                  # aún no: espera a que pare
            self.assertTrue(m._rev_timer.isActive())
            m.ask_save()                                        # cerrar o cambiar de sesión antes de que llegue
            self.assertEqual(sv.call_count, 1)
        self.assertAlmostEqual(self._reloaded(m, wd)[1].lut_strength, 0.4)
        m.p_lut.setValue(55)
        deadline = time.time() + 30
        while m._rev_timer.isActive() and time.time() < deadline:
            _pump()
            time.sleep(0.02)
        self.assertAlmostEqual(self._reloaded(m, wd)[1].lut_strength, 0.55)   # y solo, al parar

    def test_autosave_off_keeps_it_pending(self):
        m, wd = self._session("SinAutoguardado")
        m.autosave = False
        m.set_keep(False)
        self.assertTrue(m.dirty)                                # «Guardar» o la pregunta al cerrar
        self.assertTrue(self._reloaded(m, wd)[1].keep)          # aún no está en el disco
        m.save_review(force=True)
        self.assertFalse(self._reloaded(m, wd)[1].keep)
        m.autosave = True

    def test_click_with_2000_photos_is_quick(self):
        m, wd = self._session("Grande", 2000)
        times = []
        for i in range(10):
            m.grid.setCurrentRow(i)
            _pump(1)
            t = time.perf_counter()
            m.set_keep(i % 2 == 0)
            times.append(time.perf_counter() - t)
        times.sort()
        print(f"\n  set_keep con 2000 fotos: mediana {times[5] * 1000:.0f} ms, peor {times[-1] * 1000:.0f} ms",
              file=sys.stderr)
        self.assertLess(times[5], 0.5)


if __name__ == "__main__":
    unittest.main()
