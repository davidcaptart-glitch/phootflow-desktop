"""D-343: la entrega privada al cliente desde EVENTS avisa antes de subir de las fotos que no se pueden publicar
(«Quitarlas» / «Entregarlas igual»), nunca sube un menor sin quién firma ni lo retirado a petición, no sube nada si un
espacio no se puede leer y en «procesar todo» aparta sin esperar. Lo exportado al disco no cambia. Drive simulado y
fotos sintéticas: nada sale del equipo."""
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401
from PySide6.QtWidgets import QApplication  # noqa: E402
from PIL import Image  # noqa: E402

APP = QApplication.instance() or QApplication([])


def _jpg(path, tone=0):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    Image.new("RGB", (320, 240), (40 + tone, 110, 180)).save(path)
    return path


class DeliveryPrivacy(unittest.TestCase):
    def setUp(self):
        import app
        import engine as E
        from library import catalog as C
        self.app, self.E = app, E
        self.tmp = tempfile.mkdtemp()
        self.cfg = os.path.join(self.tmp, "cfg")
        os.makedirs(self.cfg)
        self.old_cfg, app.CFG_DIR = app.CFG_DIR, self.cfg
        self.src = os.path.join(self.tmp, "Boda")
        self.out = os.path.join(self.src, "Editadas")
        self.orig = {n: _jpg(os.path.join(self.src, f"{n}.jpg"), i * 30) for i, n in enumerate("abc")}
        self.files = {n: _jpg(os.path.join(self.out, "Entrega", "Color", f"{n}.jpg")) for n in "abc"}
        self.photos = [E.Photo(path=p, name=n) for n, p in self.orig.items()]
        os.makedirs(os.path.join(self.out, ".phootflow"))
        with open(os.path.join(self.out, ".phootflow", "analisis.json"), "w", encoding="utf-8") as f:
            f.write('{"a.jpg": {"data": {}}, "b.jpg": {"data": {}}, "c.jpg": {"data": {}}}')
        cat = C.Catalog.for_cfg(self.cfg, with_adapters=False)
        try:
            tia = cat.create_entity("person", "Tía Carmen")                          # sin permiso para publicar
            kid = cat.create_entity("person", "Niño", data={"minor": True})          # menor sin quién firma
            cat.relate(cat.add_asset(self.orig["a"])["ref"], "depicts", tia["ref"])
            cat.relate(cat.add_asset(self.orig["b"])["ref"], "depicts", kid["ref"])
        finally:
            cat.close()
        self.asked = []
        self.answer = "remove"

    def tearDown(self):
        self.app.CFG_DIR = self.old_cfg
        self.app.DELIVERY_ASK = None
        shutil.rmtree(self.tmp, True)

    def worker(self, mode="export"):
        w = self.app.Worker(mode, self.photos, None, self.src, self.out, {"kind": 1, "folder": ""})

        def ask(c):
            self.asked.append(c)
            w.answer = self.answer
            w.answered.set()
        w.ask_delivery.connect(ask)
        return w

    def tree(self):
        return [(os.path.dirname(p), os.path.basename(p)) for p in self.files.values()]

    def names(self, tree):
        return sorted(f for _r, f in tree)

    def activity(self, action):
        from collab.store import Store
        st = Store.for_cfg(self.cfg)
        try:
            return st.q("select * from activity where action = ?", (action,))
        finally:
            st.close()

    def test_avisa_y_quitarlas(self):
        from collab.transport import events as CTE
        w = self.worker()
        got = w.delivery_privacy(self.tree())
        self.assertEqual(self.names(got), ["c.jpg"])
        c = self.asked[0]
        self.assertEqual([r["name"] for r in c["warn"]], ["a.jpg"])
        self.assertEqual([r["name"] for r in c["hard"]], ["b.jpg"])
        text = CTE.question(c)
        self.assertIn("Tía Carmen", text)
        self.assertIn("menor sin quién firma", text)
        self.assertIn("Apartadas", w.held_note)
        self.assertEqual(len(self.activity(CTE.HELD)), 1)
        self.assertTrue(all(os.path.isfile(p) for p in self.files.values()))   # el disco no cambia

    def test_entregarlas_igual_queda_apuntado_y_el_menor_nunca(self):
        from collab.transport import events as CTE
        self.answer = "anyway"
        got = self.worker().delivery_privacy(self.tree())
        self.assertEqual(self.names(got), ["a.jpg", "c.jpg"])
        rows = self.activity(CTE.ANYWAY)
        self.assertEqual(len(rows), 1)
        self.assertIn("a.jpg", rows[0]["detail"])
        self.assertEqual(CTE.delivered_anyway(self.cfg, CTE.ref_of(self.out)),
                         {os.path.normcase(os.path.abspath(self.orig["a"]))})

    def test_desatendido_no_espera_aparta_y_lo_dice(self):
        w = self.worker("auto")
        got = w.delivery_privacy(self.tree())
        self.assertEqual(self.asked, [])
        self.assertEqual(self.names(got), ["c.jpg"])
        self.assertIn("a.jpg", w.held_note)
        self.assertIn("b.jpg", w.held_note)

    def test_un_espacio_que_no_se_lee_no_sube_nada(self):
        import nightlife.model as NM
        import nightlife.store as NS
        doc = NM.new_event("Fiesta")
        NS.STORE.save(self.cfg, doc)
        with open(os.path.join(NS.STORE.root(self.cfg), "proyectos", doc["id"], NS.STORE.project_file), "w") as f:
            f.write("{ roto")
        w = self.worker("auto")
        self.assertIsNone(w.delivery_privacy(self.tree()))
        self.assertIn("No se ha subido", w.held_note)
        self.assertIn("NIGHTLIFE", w.held_note)

    def test_volver_a_subir_y_el_aviso_de_los_enlaces(self):
        from collab import exposure as EX
        from tests.test_module_share import FakeDrive
        drive = FakeDrive()
        self.app.gdrive.Drive, real = (lambda cfg: drive), self.app.gdrive.Drive
        try:
            self.answer = "anyway"
            self.worker().upload(None)                        # la primera: Tía Carmen va, el niño no
            up = sorted(f["name"] for f in drive.files.values() if f["name"].endswith(".jpg"))
            self.assertEqual(up, ["a.jpg", "c.jpg"])
            self.assertEqual(EX.scan(self.cfg), [])           # entregada igual: no se insiste
            self.answer = "remove"
            n = len(self.asked)
            self.worker().upload(None)                        # volver a subir también avisa
            self.assertEqual(len(self.asked), n + 1)
        finally:
            self.app.gdrive.Drive = real


if __name__ == "__main__":
    unittest.main()
