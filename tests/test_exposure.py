"""Una foto que pasa a «no» y sigue en enlaces abiertos: se avisa con cuáles, se quita solo con el botón y comprobado,
y lo que no se puede se dice. Drive simulado; nada sale del equipo."""
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

from tests.test_module_share import FakeDrive  # noqa: E402

APP = QApplication.instance() or QApplication([])


class ExposureTest(unittest.TestCase):
    def setUp(self):
        from PIL import Image
        import exposure_ui as EXU
        from collab.transport import module_share as MS
        self.tmp = tempfile.mkdtemp()
        self.cfg = os.path.join(self.tmp, "cfg")
        os.makedirs(self.cfg)
        self.src = []
        for n in range(3):
            p = os.path.join(self.tmp, f"foto{n}.png")
            Image.new("RGB", (800, 600), (40 * n, 120, 200)).save(p)
            self.src.append(p)
        self.drive = FakeDrive()
        items = [MS.Item(p, f"Foto {n}", key=str(n), source=p) for n, p in enumerate(self.src)]
        self.out = MS.publish(self.drive, self.cfg, "graphics", "cartel", "Cartel", items)
        self.other = MS.publish(self.drive, self.cfg, "studio", "suelta", "Suelta", items[:1])
        self.asked, self.answers = [], []
        EXU.ask = lambda t, x, b: (self.asked.append((t, x, b)), self.answers.pop(0) if self.answers else 0)[1]
        EXU.drive_factory = lambda: self.drive
        EXU.sync = True
        self.EXU = EXU
        self.host = QWidget()
        self.watch = EXU.Watch(self.host, self.cfg)

    def tearDown(self):
        self.EXU.ask = self.EXU.drive_factory = None
        self.EXU.sync = False
        self.host.deleteLater()
        APP.processEvents()
        shutil.rmtree(self.tmp, True)

    def say_no(self, path):
        from library import catalog as C
        cat = C.Catalog.for_cfg(self.cfg, with_adapters=False)
        try:
            kid = cat.create_entity("person", "Niño", data={"minor": True})
            cat.relate((cat.by_path(path) or cat.add_asset(path))["ref"], "depicts", kid["ref"])
        finally:
            cat.close()

    def test_a_no_is_noticed_says_which_links_and_waits_for_the_button(self):
        from collab import exposure as EX
        self.assertEqual(EX.scan(self.cfg), [])
        self.say_no(self.src[0])
        self.assertTrue(self.watch.wait.isActive())                 # marcar el «no» pone a mirar
        found = EX.scan(self.cfg)
        self.assertEqual(sorted(x["title"] for x in found), ["Cartel", "Suelta"])
        self.answers = [1]                                          # «Ahora no»
        self.watch.check()
        title, text, buttons = self.asked[-1]
        self.assertEqual(buttons, ["Quitarla de los enlaces", "Ahora no"])
        self.assertIn("foto0.png", text)
        self.assertIn("«Cartel»", text)
        self.assertIn("«Suelta»", text)
        self.assertEqual(len(self.drive.visible(self.out["folder_id"])), 3)      # nada se quita sin el botón
        n = len(self.asked)
        self.watch.check()
        self.assertEqual(len(self.asked), n)                        # lo mismo no se vuelve a preguntar
        self.say_no(self.src[1])                                    # algo nuevo: se pregunta otra vez
        self.answers = [0]
        self.watch.check()
        self.assertIn("comprobado", self.asked[-1][1])
        self.assertEqual(self.drive.visible(self.out["folder_id"]), ["Foto 2.jpg"])
        self.assertEqual(self.drive.visible(self.other["folder_id"]), [])
        self.assertEqual(EX.scan(self.cfg), [])

    def test_removing_runs_in_a_thread_with_progress(self):
        import threading
        from collab import exposure as EX
        self.say_no(self.src[0])
        self.say_no(self.src[1])
        self.EXU.sync = False
        seen = []
        real = EX.withdraw

        def slow(*a, **k):
            seen.append(threading.current_thread() is threading.main_thread())
            return real(*a, **k)
        EX.withdraw = slow
        try:
            self.answers = [0, 0]
            self.watch.check()
            for _ in range(400):                       # mirar y sacar, cada uno en su hilo
                APP.processEvents()
                if len(self.asked) >= 2:
                    break
                threading.Event().wait(0.01)
        finally:
            EX.withdraw = real
        self.assertEqual(seen, [False])                 # nunca en el hilo de la ventana
        self.assertIn("comprobado", self.asked[-1][1])
        totals = {t for _d, t, _n in self.watch.steps}
        self.assertEqual(totals, {3})                   # foto0 y foto1 en «Cartel», foto0 en «Suelta»
        self.assertEqual(self.watch.steps[-1][:2], (3, 3))
        self.assertIsNone(self.watch.progress)
        self.assertFalse(self.watch.busy)

    def test_what_cannot_be_removed_is_said_and_still_counts(self):
        from collab import exposure as EX
        self.say_no(self.src[0])
        self.drive.offline = True
        self.answers = [0]
        self.watch.check()
        self.assertIn("sigue a la vista", self.asked[-1][1])
        self.assertEqual(len(EX.scan(self.cfg)), 2)                 # sigue apuntada
        self.assertEqual(len(self.drive.visible(self.out["folder_id"])), 3)
        self.drive.offline = False
        self.answers = [0]
        self.watch.check()                                          # se vuelve a avisar
        self.assertIn("comprobado", self.asked[-1][1])
        self.assertEqual(EX.scan(self.cfg), [])

    def test_no_share_and_deliveries(self):
        from collab import exposure as EX
        from collab.transport import drive as LD
        from collab.transport import drive_inbox as DI
        from library import catalog as C
        links = LD.Links.for_cfg(self.cfg)
        try:
            rec = links.record("events", self.tmp, "delivery", "Entrega", "fd", "https://x", "commenter", "delivery")
            DI.record_files(links.st, rec["id"], [("fx", self.src[2])])
        finally:
            links.close()
        cat = C.Catalog.for_cfg(self.cfg, with_adapters=False)
        try:
            cat.update_asset(cat.add_asset(self.src[2])["id"], perms={"share": False})
        finally:
            cat.close()
        self.assertTrue(self.watch.wait.isActive())
        found = EX.scan(self.cfg)
        self.assertEqual(sorted((x["title"], x["soft"]) for x in found), [("Cartel", False), ("Entrega", True)])
        EX.keep_anyway(self.cfg, found)          # «Dejarla en la entrega» (D-343): no se insiste
        self.assertEqual([x["title"] for x in EX.scan(self.cfg)], ["Cartel"])


if __name__ == "__main__":
    unittest.main()
