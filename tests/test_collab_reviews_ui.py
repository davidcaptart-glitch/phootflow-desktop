"""Revisiones de Colaboración (Colab2, D-256): lista, revisión abierta, visor, hilos y «Cerrar como final».
Lo que llega de Drive solo cuenta cuando lo confirmas. Sin red."""
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401
from PySide6.QtWidgets import QApplication  # noqa: E402

APP = QApplication.instance() or QApplication([])


class ReviewsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.cfg = os.path.join(self.tmp, "cfg")
        os.makedirs(self.cfg)
        from collab import inbox as IB
        from collab import review as RV
        self.photos = []
        for n in range(2):
            p = os.path.join(self.tmp, f"pag{n}.png")
            from PIL import Image
            Image.new("RGB", (60, 40), (40 * n, 90, 120)).save(p)
            self.photos.append(p)
        rv = RV.Reviews.for_cfg(self.cfg)
        try:
            r = rv.create("Álbum Laura y Pablo", [{"key": "p1", "path": self.photos[0], "title": "Pág. 1"},
                                                  {"key": "p2", "path": self.photos[1], "title": "Pág. 2"}],
                          approvers=["Laura"], origin="flow", link_id="sh1")
            self.rid = r["id"]
            rv.submit(self.rid)
            rv.comment(self.rid, "Laura", "Perfecto", key="p1", source="drive", external_id="c:c1")
            IB.Inbox(rv.st).propose("flow", "f1", "c1", "Perfecto", link_id="sh1", path=self.photos[0],
                                    author="Laura", title="Pág. 1")
            self.draft = rv.create("Cartel", [{"key": "c", "path": self.photos[1], "title": "Cartel"}])["id"]
        finally:
            rv.close()
        import collab_screen as CS
        self.scr = CS.CollabScreen(self.cfg)
        self.page = self.scr.reviews
        self.page._ask = lambda *_a: True
        self.scr.go("reviews", review=self.rid)

    def tearDown(self):
        shutil.rmtree(self.tmp, True)

    def status(self, key):
        from collab import review as RV
        rv = RV.Reviews.for_cfg(self.cfg)
        try:
            return {i["key"]: i["status"] for i in rv.items(self.rid)}[key]
        finally:
            rv.close()

    def test_list_and_filters(self):
        titles = [r["title"] for r in self.page.reviews() if self.page._matches(r["status"])]
        self.assertEqual(set(titles), {"Álbum Laura y Pablo", "Cartel"})   # abiertas: también el borrador
        self.page.set_filter("final")
        self.assertEqual([r for r in self.page.reviews() if self.page._matches(r["status"])], [])

    def test_drive_text_waits_for_you(self):
        self.assertEqual(self.status("p1"), "in_review")                     # «Perfecto» en Drive no aprueba
        self.assertEqual(len(self.page.current["pending"]), 1)
        self.assertFalse(self.page.b_final.isEnabled())
        self.page.confirm_proposal(self.page.current["pending"][0]["id"])
        self.assertEqual(self.status("p1"), "approved")                      # lo confirmaste tú
        self.assertEqual(self.page.current["pending"], [])

    def test_viewer_decide_comment_and_final(self):
        self.page.open_item("p2")
        self.assertEqual(self.page.right.currentIndex(), 1)
        self.page.note.setText("Más clara")
        self.page.decide("changes")
        self.assertEqual(self.status("p2"), "changes_requested")
        self.page.add_comment("Hecho. @Laura ¿te vale?")
        from collab import review as RV
        rv = RV.Reviews.for_cfg(self.cfg)
        try:
            c = rv.comments(self.rid, "p2")[0]
            self.assertEqual(c["mentions"], ["Laura"])
        finally:
            rv.close()
        self.page.resolve(c["id"])
        self.page.decide("approved")                                         # tu decisión a mano manda
        self.page.open_item("p1")
        self.page.decide("approved")
        self.page.open_review(self.rid)
        self.assertTrue(self.page.b_final.isEnabled())
        self.page.finalize()
        self.assertEqual(self.page.reviews()[0]["status"], "final")
        self.assertFalse(self.page.b_reject.isEnabled())

    def test_submit_only_from_draft_and_pdf(self):
        self.page.open_review(self.draft)
        self.assertTrue(self.page.b_submit.isEnabled())
        self.page.submit()
        self.assertIn("Falta quién apruebe", self.page.last_note)           # sin aprobador no se pide
        self.page.open_review(self.rid)
        self.assertFalse(self.page.b_submit.isEnabled())
        out = self.page.export_pdf(os.path.join(self.tmp, "informe.pdf"))
        self.assertTrue(os.path.getsize(out) > 500)

    def test_each_round_keeps_what_was_shown(self):
        from PIL import Image
        from collab import review as RV
        from collab import review_views as RVW
        rv = RV.Reviews.for_cfg(self.cfg)
        try:
            first = RVW.view_of(rv, self.rid, "p2", rv.item(self.rid, "p2")["version"])
            self.assertTrue(first)                                           # al pedirla, la vista de lo enseñado
            Image.new("RGB", (60, 40), (250, 10, 10)).save(self.photos[1])
            self.assertEqual(rv.refresh(self.rid), ["p2"])                   # reenviada: otra ronda, otra vista
            vers = [x["version"] for x in rv.versions(self.rid, "p2")]
            second = RVW.view_of(rv, self.rid, "p2", vers[-1])
            self.assertTrue(second and second != first and os.path.isfile(first))
        finally:
            rv.close()
        self.page.open_item("p2")
        self.assertEqual(self.page.views[vers[0]], first)                    # el visor compara las dos rondas
        self.assertIn(os.path.normcase(os.path.abspath(first)), RVW.pinned(self.cfg))
        RVW.prune(self.cfg, 0, keep_newer_than=0)                            # abierta: la limpieza no la toca
        self.assertTrue(os.path.isfile(first))
        rv = RV.Reviews.for_cfg(self.cfg)
        try:
            rv.reject(self.rid)
        finally:
            rv.close()
        RVW.prune(self.cfg, 0, keep_newer_than=0)                            # rechazada: ya se puede limpiar
        self.assertFalse(os.path.isfile(first))

    def test_older_reviews_say_the_view_is_missing(self):
        from collab import review as RV
        rv = RV.Reviews.for_cfg(self.cfg)
        try:
            with rv.st.tx() as db:                                           # como una revisión de antes
                db.execute("delete from review_view")
        finally:
            rv.close()
        self.page.open_item("p1")
        self.assertEqual(set(self.page.views.values()), {""})

    def test_list_row_elides_and_tells_all_on_hover(self):
        import collab_reviews_ui as CRU
        self.scr.resize(1440, 900)
        self.scr.show()
        APP.processEvents()
        row = next(b for b in self.page.findChildren(CRU.RowButton) if "Álbum" in b.toolTip())
        row.resize(140, row.sizeHint().height())
        APP.processEvents()
        self.assertIn("…", row.text())                                 # no se corta: puntos suspensivos
        self.assertIn("Álbum Laura y Pablo", row.toolTip())            # y entero al pasar el ratón
        self.assertIn("aprobados", row.toolTip())
        row.resize(900, row.height())
        APP.processEvents()
        self.assertNotIn("…", row.text())

    def test_overview_card_leads_here(self):
        card = next(c for c in self.scr.data["mine"] if c.action == "¿Es una aprobación?")
        self.scr.go("summary")
        self.scr.act(card)
        self.assertEqual(self.scr.section, "reviews")
        self.assertEqual(self.page.rid, self.rid)


if __name__ == "__main__":
    unittest.main()
