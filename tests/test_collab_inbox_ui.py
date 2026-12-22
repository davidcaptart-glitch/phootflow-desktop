"""Bandeja de Colaboración (Colab1, D-256): por decidir, confirmadas con Deshacer, descartadas, varias a la vez,
selecciones y tareas, y los estados vacío y sin Drive. Drive simulado; nada sale a la red."""
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401
from PySide6.QtWidgets import QApplication  # noqa: E402

APP = QApplication.instance() or QApplication([])


class NoDrive:
    def connected(self):
        return False


class FakeDrive:
    """Lo justo para `collect`: sin entregas de Events con enlace, no pide nada."""
    calls = 0

    def connected(self):
        return True


def seed(cfg, tmp):
    from collab import inbox as IB
    from collab.transport import drive as LD
    photos = []
    for n in range(4):
        p = os.path.join(tmp, f"DSC0{n}.jpg")
        with open(p, "wb") as f:
            f.write(b"x" * (10 + n))
        photos.append(p)
    ln = LD.Links.for_cfg(cfg)
    try:
        ln.record("flow", "gal1", "gallery", "Galería Laura y Pablo", "F1", "https://drive.google.com/x", "commenter",
                  "medium")
        ib = IB.Inbox(ln.st)
        ib.propose("flow", "f0", "c0", "Esta me encanta", link_id="gal1", path=photos[0], author="Laura", now=100)
        ib.propose("flow", "f1", "c1", "Más clara, por favor", link_id="gal1", path=photos[1], author="Pablo", now=200)
        ib.propose("flow", "f2", "c2", "Me encanta, pero un poco más clara", link_id="gal1", path=photos[2],
                   author="Laura", now=300)
        ib.propose("flow", "f3", "c3", "Qué bonito día salió", link_id="gal1", path=photos[3], author="Ana", now=400)
    finally:
        ln.close()
    return photos


class InboxTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.cfg = os.path.join(self.tmp, "cfg")
        os.makedirs(self.cfg)
        self.photos = seed(self.cfg, self.tmp)
        import collab_screen as CS
        self.scr = CS.CollabScreen(self.cfg, drive_factory=FakeDrive)
        self.page = self.scr.inbox
        self.page.sync = True
        self.scr.go("inbox")

    def tearDown(self):
        shutil.rmtree(self.tmp, True)

    def ids(self):
        return {os.path.basename(r["path"]): r["id"] for r in self.page.items()}

    def test_open_items_and_counts(self):
        rows = self.page.items()
        self.assertEqual(len(rows), 4)
        self.assertTrue(self.page.tabs["open"].text().endswith("4"))
        self.assertEqual(self.scr.nav_n["inbox"].text(), "4")
        mixed = next(r for r in rows if "pero" in r["text"])
        from collab import inbox as IB
        self.assertEqual(mixed["hint"], IB.MIXED)                       # dice las dos cosas: sin principal

    def test_confirm_with_purpose_and_undo(self):
        import ratings as RT
        i = self.ids()["DSC00.jpg"]
        self.page.purpose[i] = "print"
        self.page.confirm(i)
        self.assertTrue(RT.read(self.photos[0])["client"])
        self.page.set_tab("confirmed")
        row = next(r for r in self.page.items() if r["id"] == i)
        self.assertEqual(row["action"], "select")
        self.assertEqual(self.page._purpose_of(row["effect"]["selection"]), "Impresión")
        self.page.undo(i)
        self.assertFalse(RT.read(self.photos[0])["client"])
        self.assertEqual(self.page.items(), [])

    def test_bulk_skips_the_mixed_one(self):
        for i in self.ids().values():
            self.page.pick(i, True)
        self.assertIn("1 sin sugerencia, decídela tú", self.page.bulk_lb.text())
        self.assertEqual(self.page.bulk_ok.text(), "Confirmar las 3 con sugerencia")
        self.page.confirm_picked()
        left = self.page.items()
        self.assertEqual([os.path.basename(r["path"]) for r in left], ["DSC02.jpg"])   # la dudosa sigue ahí
        box = self.page._box()
        try:
            self.assertEqual(len(box.tasks()), 1)                       # «pide cambios» = tarea «Retocar»
        finally:
            box.close()

    def test_tasks_and_selections_on_the_side(self):
        i = self.ids()["DSC01.jpg"]
        self.page.confirm(i)
        box = self.page._box()
        try:
            t = box.tasks()[0]
        finally:
            box.close()
        self.page.finish_task(t["id"], "done")
        box = self.page._box()
        try:
            self.assertEqual(box.tasks(), [])
        finally:
            box.close()
        self.page.confirm(self.ids()["DSC00.jpg"])
        texts = [self.page.sel_box.itemAt(k).widget().text() for k in range(self.page.sel_box.count())
                 if hasattr(self.page.sel_box.itemAt(k).widget(), "text")]
        self.assertIn("Galería Laura y Pablo", texts)
        self.assertIn("Favoritas · 1 foto", texts)

    def test_dismiss_and_back(self):
        i = self.ids()["DSC03.jpg"]
        self.page.dismiss(i)
        self.page.set_tab("dismissed")
        self.assertEqual([r["id"] for r in self.page.items()], [i])
        self.page.undo(i)
        self.page.set_tab("open")
        self.assertIn(i, {r["id"] for r in self.page.items()})

    def test_empty_and_filter(self):
        self.page.focus_on("flow", "otra")
        self.assertEqual(self.page.items(), [])
        self.assertEqual(self.page.empty_text, "No hay nada del cliente por decidir")
        self.page.focus_on("flow", "gal1")
        self.assertEqual(len(self.page.items()), 4)

    def test_check_now_with_simulated_drive(self):
        self.page.check(force=True)
        self.assertFalse(self.page.busy)
        self.assertIn("Comprobado", self.page.checked_lb.text())

    def test_without_drive_says_so(self):
        import collab_screen as CS
        s = CS.CollabScreen(self.cfg, drive_factory=NoDrive)
        s.inbox.sync = True
        s.inbox.refresh()
        self.assertFalse(s.inbox.check_btn.isEnabled())
        from collab.transport import drive_inbox as DI
        notes = [w.text() for w in s.inbox.findChildren(type(s.inbox.checked_lb))]
        self.assertIn(DI.NO_DRIVE_NOTE, notes)


if __name__ == "__main__":
    unittest.main()
