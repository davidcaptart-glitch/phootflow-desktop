"""SCULPT: guardar, versiones, historial por acciones, exportar, llevar a RENDER y sus acciones (sin tarjeta gráfica)."""
import os
import time
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import tests._qt_env  # noqa: E402,F401  (las fuentes de Windows: sin ellas, sola, la letra de reserva es el doble de ancha)
import numpy as np  # noqa: E402

import history.live as HL  # noqa: E402
import history.store as HS  # noqa: E402
import sculpt_actions as SA  # noqa: E402
from actions import bind as AB  # noqa: E402
from actions import registry as R  # noqa: E402
from sculpt import brush as B  # noqa: E402
from sculpt import store as ST  # noqa: E402
from sculpt_view import SculptView, said  # noqa: E402
from tests.test_sculpt_view import APP, Base  # noqa: E402


class Con(Base):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.cfg = cls.w.cfg
        cls.hs = HS.HistoryStore(cls.cfg)
        HL.install(cls.hs, envs=("sculpt",), background=False)

    @classmethod
    def tearDownClass(cls):
        HL.uninstall()
        cls.hs.close()
        super().tearDownClass()

    def setUp(self):
        self.said.clear()
        self.bring()

    def poke(self, name="Nariz", kind="inflate", k=3):
        """Un trazo, sin ratón."""
        w, pid = self.w, self.id[name]
        s = w.viewer._sculptor(pid)
        i = int(np.argmax(s.pos[:, 2]))
        st = s.stroke(B.Brush(kind, 6, 1.0), s.pos[i].copy(), s.nrm[i].copy(), None)
        for _ in range(k):
            st.dab(st.last, st.normal)
        w._stroked(st.end())
        w._seat.stop()
        return w.model.mesh(pid)

    def save(self):
        self.w.save_now(wait=True)

    def labels(self):
        return [r["label"] for r in self.steps()]

    def steps(self):
        """Las acciones de la rama en la que se está, de la primera a la última."""
        fid, _t = HL.tracker("sculpt").current()
        cur = self.hs.active(fid)["cursor"] if fid else None
        return [self.hs.action(a) for a in sorted(self.hs.chain(cur))] if cur is not None else []


class TestGuardar(Con):
    def test_guardar_abrir_y_seguir(self):
        w = self.w
        m = self.poke()
        pos, pid = m["pos"].copy(), w.model.doc["id"]
        self.save()
        w.new_doc()
        self.assertEqual(w.model.doc["parts"], [])
        self.assertTrue(w.open_id(pid))
        self.wait()
        np.testing.assert_allclose(w.model.mesh(self.id["Nariz"])["pos"], pos, atol=1e-5)
        self.assertEqual(self.said, [])
        self.assertFalse(w.step)

    def test_se_guarda_mientras_se_esculpe(self):
        """El guardado va en otro hilo sobre una copia: un trazo a la vez no se cuela en lo guardado."""
        w = self.w
        m = self.poke()
        pos = m["pos"].copy()
        w.save_now()
        self.poke(k=5)
        self.wait(1500)
        other = ST.open(self.cfg, w.model.doc["id"])[0]
        np.testing.assert_allclose(other.mesh(self.id["Nariz"])["pos"], pos, atol=1e-5)
        w._save.stop()

    def test_un_fallo_al_guardar_se_dice(self):
        self.poke()
        with mock.patch.object(ST, "save", side_effect=OSError("disco lleno")):
            self.save()
        self.assertIn("disco lleno", self.said[0])

    def test_version_y_volver(self):
        w = self.w
        m = self.poke()
        pos = m["pos"].copy()
        w.save_now(True, wait=True)
        self.assertEqual(len(w.versions()), 1)
        self.poke(k=6)
        w.restore(w.versions()[0]["path"])
        self.wait()
        np.testing.assert_allclose(w.model.mesh(self.id["Nariz"])["pos"], pos, atol=1e-5)
        self.assertEqual(len(w.versions()), 2)               # la de antes de volver no se pierde

    def test_duplicar_y_nombre(self):
        w = self.w
        self.save()
        old = w.model.doc["id"]
        w._name = lambda *_a: "Brote dos"
        w.rename()
        w.duplicate()
        self.wait()
        self.assertNotEqual(w.model.doc["id"], old)
        self.assertEqual({r["id"] for r in ST.listing(self.cfg)} & {old, w.model.doc["id"]}, {old, w.model.doc["id"]})

    def test_sin_parar_tambien_se_guarda(self):
        w = self.w
        w._save.stop()
        w._touched("a")
        w._since = time.monotonic() - 61
        w._save.start(10)
        w._touched("b")                                      # no lo retrasa más
        self.assertLessEqual(w._save.remainingTime(), 10)
        w._save.stop()


class TestHistorial(Con):
    def test_apunta_al_guardar_y_vuelve(self):
        w = self.w
        self.save()
        antes = w.model.mesh(self.id["Nariz"])["pos"].copy()
        self.poke()
        self.poke()
        self.save()
        self.assertEqual(self.labels()[-1], "Inflar ×2")
        first = self.steps()[-2]["id"]
        self.assertTrue(HL.tracker("sculpt").goto(first))
        self.wait()
        np.testing.assert_allclose(w.model.mesh(self.id["Nariz"])["pos"], antes, atol=1e-5)

    def test_ctrl_z_tras_reabrir(self):
        w = self.w
        self.save()
        antes = w.model.mesh(self.id["Nariz"])["pos"].copy()
        self.poke()
        self.save()
        w.open_id(w.model.doc["id"])
        self.wait()
        self.assertEqual(w.history.done, [])
        w.undo()
        self.wait()
        np.testing.assert_allclose(w.model.mesh(self.id["Nariz"])["pos"], antes, atol=1e-5)

    def test_elegir_un_pincel_no_es_un_paso(self):
        self.save()
        n = len(self.labels())
        AB.run("sculpt.brush.grab", external=False)
        AB.run("sculpt.view.style_clay", external=False)
        self.assertEqual(self.w.kind, "grab")
        self.assertEqual(len(self.labels()), n)

    def test_como_se_llama(self):
        self.assertEqual(said(["Inflar"]), "Inflar")
        self.assertEqual(said(["Inflar", "Inflar", "Suavizar"]), "Suavizar y 2 más")


class TestSacar(Con):
    def test_exportar(self):
        w = self.w
        for ext in (".glb", ".obj", ".stl"):
            p = os.path.join(self.tmp.name, "fuera" + ext)
            with mock.patch("export_visible.note_exports") as note:
                w.export(p)
                self.wait()
            self.assertGreater(os.path.getsize(p), 10_000)
            self.assertEqual(note.call_args.args[0], [p])
        self.said.clear()                                    # los avisos del STL
        w.export(os.path.join(self.tmp.name, "mal.xyz"))
        self.wait()
        self.assertEqual(len(self.said), 1)

    def test_cancelar_al_exportar_no_escribe_nada(self):
        from sculpt import export as X
        from sculpt import progress as PG
        for at in (0.05, 0.65, 0.98):
            p = os.path.join(self.tmp.name, "no.glb")

            def stop(v, _n, at=at):
                if v >= at:
                    raise PG.Cancelled
            with PG.watching(stop), self.assertRaises(PG.Cancelled):
                X.export(self.w.model, p)
            self.assertEqual([f for f in os.listdir(self.tmp.name) if f.startswith(("no.", ".sculpt-"))], [])

    def test_a_render(self):
        w = self.w
        self.assertFalse(w.to_render())
        self.assertIn("RENDER", w.ui.toast.text())
        w.shell = mock.Mock()
        w.shell.render.doc = {"models": {}}
        try:
            self.assertTrue(w.to_render())
            for _ in range(1000):
                if w.shell.render.bring_item.called:
                    break
                self.wait(10)
            self.assertEqual(w.shell.open_in.call_args.args, ("render", None, "sculpt", True))
            self.assertEqual(w.shell.render.bring_item.call_args.args, ("figure", w.path(), w.model.doc["id"]))
        finally:
            w.shell = None
        self.assertTrue(os.path.isfile(w.path()))


class TestAcciones(Con):
    def test_todas_enlazadas_y_sin_teclas_repetidas(self):
        acts = [a for a in R.actions("sculpt")]
        self.assertEqual({a.id for a in acts}, set(SA.handlers(self.w)))
        self.assertEqual([c for c in R.conflicts({}) if "sculpt" in str(c)], [])
        self.assertGreater(len(acts), 35)

    def test_sin_figura_o_sin_parte_se_dice_que_falta(self):
        w, told = self.w, []
        say, w.ui.say = w.ui.say, lambda t, *a: told.append(t)
        self.addCleanup(setattr, w.ui, "say", say)
        h = SA.handlers(w)
        parts, w.model.doc["parts"] = w.model.doc["parts"], []
        self.addCleanup(w.model.doc.__setitem__, "parts", parts)
        for k in ("part.depth", "part.propose", "part.unsculpt", "mask.clear", "mask.invert", "mesh.reduce", "mesh.remesh", "color.clear",
                  "view.isolate", "file.refresh", "file.save_version", "file.duplicate"):
            told.clear()
            h["sculpt." + k]()
            self.assertEqual(told, ["Aún no hay figura: trae un dibujo, una imagen o un modelo 3D"], k)

    def test_menus_y_ayuda(self):
        from PySide6.QtWidgets import QMenu
        m = QMenu()
        SA.fill_photo_menu(self.w, m)
        self.assertIn("Enviar la figura a RENDER", [a.text().split("\t")[0] for a in m.actions()])
        self.assertTrue(SA.fill_window_menu(self.w, m))
        self.w.ui.fill_file(m)
        SA.show_help(self.w)
        APP.processEvents()
        for b in self.w.findChildren(__import__("PySide6.QtWidgets", fromlist=["QMessageBox"]).QMessageBox):
            self.assertIn("Mayús", b.text() + b.informativeText())
            b.close()

    def test_abajo_los_estilos_no_se_cortan(self):
        ui = self.w.ui
        ui.foot.resize(790, 50)
        ui.fit_foot()
        self.assertLessEqual(ui.foot.layout().minimumSize().width(), 790)
        self.assertTrue(ui.count.isHidden())
        self.assertIn("triángulos", ui.style_btn["matte"].parentWidget().toolTip())
        ui.foot.resize(1600, 50)
        ui.fit_foot()
        self.assertFalse(ui.count.isHidden())

    def test_tamano_y_simetria(self):
        px = self.w.viewer.px
        AB.run("sculpt.brush.bigger", external=False)
        self.assertGreater(self.w.viewer.px, px)
        self.w.set_symmetry(True)
        AB.run("sculpt.brush.symmetry", external=False)
        self.assertIsNone(self.w.viewer.symmetry)

    def test_cerrar_guarda(self):
        w = SculptView(self.cfg)
        w._warn = w._info = self.said.append
        w.import_drawing(self.path)
        t = time.time()
        while w.busy and time.time() - t < 60:
            APP.processEvents()
            time.sleep(0.002)
        pid = w.model.doc["id"]
        w.shutdown()
        w.deleteLater()
        self.assertIn(pid, [r["id"] for r in ST.listing(self.cfg)])
        SA.attach(self.w)


if __name__ == "__main__":
    unittest.main()
