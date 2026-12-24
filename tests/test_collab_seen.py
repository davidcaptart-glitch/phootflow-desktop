"""Qué ha visto cada persona (collab.seen, D-233): el número y el punto de «Colaboración ▴»."""
import os
import shutil
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from collab import inbox as IB  # noqa: E402
from collab import review as RV  # noqa: E402
from collab import seen as SN  # noqa: E402
from collab.transport import drive as LD  # noqa: E402

DAY = 86400.0


class SeenTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.cfg = os.path.join(self.tmp, "cfg")

    def fill(self):
        self.photo = os.path.join(self.tmp, "foto.jpg")
        with open(self.photo, "wb") as f:
            f.write(b"x")
        rv = RV.Reviews.for_cfg(self.cfg)
        r = rv.create("Boda", items=[{"path": self.photo}], approvers=["Ana"], reviewers=["Luis"])
        rv.submit(r["id"])
        key = rv.items(r["id"])[0]["key"]
        rv.comment(r["id"], "Ana", "Más luz aquí", key=key)
        rv.comment(r["id"], "Luis", "@Tú mira esto", key=key)
        rv.comment(r["id"], RV.OWNER, "Lo mío no cuenta", key=key)
        box = IB.Inbox(rv.st)
        box.propose("flow", "f1", "c1", "Me quedo con esta", path=self.photo, title="foto", author="Ana")
        box.propose("flow", "f1", "c2", "Y esta otra más clara", path=os.path.join(self.tmp, "otra.jpg"))
        ln = LD.Links(rv.st)
        now = time.time()
        soon = ln.record("flow", "g1", "gallery", "Galería", "fold1", "", now=now - 25 * DAY)
        self.assertLess(soon["expires"] - now, 7 * DAY)
        late = ln.record("flow", "g2", "gallery", "Otra", "fold2", "", now=now)
        ln.mark_pending(late["id"], "manual: sin red")
        rv.close()

    def test_no_db_creates_nothing(self):
        out = SN.summary(self.cfg)
        self.assertEqual((out["count"], out["dot"], out["text"]), (0, False, ""))
        self.assertEqual(SN.mark(self.cfg), 0)
        self.assertFalse(os.path.exists(SN.db_path(self.cfg)))

    def test_counts_and_rules(self):
        self.fill()
        s = SN.summary(self.cfg, me=RV.OWNER)
        self.assertEqual(s["parts"], {"reply": 2, "comment": 1, "mention": 1, "expiring": 1, "pending": 1})
        self.assertEqual(s["count"], 6)
        self.assertTrue(s["dot"])
        self.assertEqual(s["text"], "2 respuestas · 1 comentario · 1 mención · 1 enlace caduca · "
                                    "1 acceso pendiente de quitar")
        # abrir el archivo: lo suyo queda visto (la respuesta y los dos comentarios de esa foto)
        self.assertEqual(SN.mark(self.cfg, self.photo), 3)
        s = SN.summary(self.cfg)
        self.assertEqual(s["parts"], {"reply": 1, "comment": 0, "mention": 0, "expiring": 1, "pending": 1})
        # abrir el panel: todo visto; lo que espera decisión sigue como punto
        SN.mark(self.cfg)
        s = SN.summary(self.cfg)
        self.assertEqual((s["count"], s["dot"], s["decide"]), (0, True, 3))
        # decidir lo quita del punto
        box = IB.Inbox.for_cfg(self.cfg)
        for it in box.items():
            box.dismiss(it["id"])
        box.close()
        ln = LD.Links.for_cfg(self.cfg)
        for r in ln.pending():
            ln.mark_revoked(r["id"], "manual")
        ln.close()
        self.assertFalse(SN.summary(self.cfg)["dot"])
        # algo nuevo vuelve a sumar
        rv = RV.Reviews.for_cfg(self.cfg)
        r = rv.all()[0]
        rv.comment(r["id"], "Ana", "Una cosa más", key=rv.items(r["id"])[0]["key"])
        rv.close()
        self.assertEqual(SN.summary(self.cfg)["parts"]["comment"], 1)

    def test_per_person_and_async(self):
        self.fill()
        SN.mark(self.cfg, me="Luis")                                        # lo que ve Luis no es lo tuyo
        self.assertEqual(SN.summary(self.cfg)["count"], 6)
        s = SN.summary(self.cfg, me="Luis")
        self.assertEqual(s["count"], 0)                                     # su comentario nunca le contó
        got = []
        t = SN.summary_async(self.cfg, got.append)
        t.join(5)
        self.assertEqual(got[0]["count"], 6)

    def test_fast(self):
        self.fill()
        rv = RV.Reviews.for_cfg(self.cfg)
        r = rv.all()[0]
        key = rv.items(r["id"])[0]["key"]
        for i in range(500):
            rv.comment(r["id"], "Ana", f"Comentario {i}", key=key)
        rv.close()
        t0 = time.thread_time()                       # lo que gasta esto, no el reloj: con el PC cargado no vale
        s = SN.summary(self.cfg)
        self.assertEqual(s["parts"]["comment"], 501)
        self.assertLess(time.thread_time() - t0, 0.5)


if __name__ == "__main__":
    unittest.main()
