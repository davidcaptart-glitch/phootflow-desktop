"""«Entrégame 120» en la ventana real de Events, con una sesión dibujada (tests/pick_session.py)."""
import os
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: F401,E402
from PySide6.QtCore import QCoreApplication, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

import tests.pick_session as S  # noqa: E402


def pump(s=0.05):
    t = time.time()
    while True:
        QCoreApplication.processEvents()
        if time.time() - t >= s:
            return
        time.sleep(0.005)


def wait(fn, s=60):
    t = time.time()
    while not fn() and time.time() - t < s:
        pump(0.05)
    return fn()


class PickWindow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import app as A
        import engine as E
        import entitlements as EN
        import eyes
        import history_shell as HSH
        cls.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.A, cls.old_cfg = A, A.CFG_DIR
        A.CFG_DIR = os.path.join(cls.tmp.name, "cfg")
        HSH.stop()
        cls.pt = [mock.patch.object(A.Main, "load_models", lambda self: None),
                  mock.patch.object(A.Main, "check_update", lambda self, manual: None),
                  mock.patch.object(E, "faces_raw_shared", S.fake_detector),
                  mock.patch.object(eyes, "face_expressions", S.fake_expressions),
                  mock.patch.object(E, "faces_enabled", lambda: True), mock.patch.dict(E.EYES, {"ready": True})]
        for p in cls.pt:
            p.start()
        A.make_app()
        A.Shell.remember_start = False
        cls.sh = A.Shell()
        cls.sh._ent = EN.Entitlements(None)
        cls.sh.apply_rights()
        cls.sh.resize(1440, 900)
        cls.sh.show()
        cls.sh.switch("events", quiet=True)
        pump()

    @classmethod
    def tearDownClass(cls):
        import history_shell as HSH
        cls.sh.events.dirty = False
        cls.sh.close()
        cls.sh.deleteLater()
        pump()
        HSH.stop()
        cls.A.CFG_DIR = cls.old_cfg
        for p in reversed(cls.pt):
            p.stop()
        cls.tmp.cleanup()

    def setUp(self):
        import events_pick_ui as EPK
        self.EPK, self.m = EPK, self.sh.events
        self.folder = os.path.join(self.tmp.name, self._testMethodName)
        self.data = S.open_in(self.m, self.folder, 160)
        self.assertTrue(EPK.open_pick(self.m))
        self.v = self.m.pick_view
        self.addCleanup(EPK.close_pick, self.m)

    def ask(self, n=40, person=1, team=5):
        self.v._set_n(n)
        self.v._ask(person=person, team=team, team_auto=False)
        self.v.propose()
        return self.v.pick

    def test_ask_and_propose(self):
        v = self.v
        self.assertFalse(self.m._ev_page.isVisible())
        self.assertEqual(v.page, "ask")
        v._set_n(50)
        self.assertEqual((v.b_go.text(), v.h1.text()), ("Proponer 50", "Entrégame 50"))
        self.assertIn("50 justas", v.total.text())
        v._set_n(30)
        mid = v.pick.moments[0]["id"]
        v.m_rows[mid][0].box.setValue(4)                        # a mano: los demás se ajustan
        self.assertEqual((v.pick.request["spread"], v.seg_spread.value()), ("hand", "hand"))
        self.assertEqual(sum(x[0].value() for x in v.m_rows.values()), 30)
        v._set_spread("auto")
        p = self.ask()
        self.assertEqual((v.page, v.lw.count(), len(p.sel)), ("grid", 40, 40))
        for i in range(v.lw.count()):
            self.assertTrue(v.lw.item(i).data(Qt.UserRole + 1))  # cada foto dice por qué
        self.assertIn("40", v.counter.text())

    def test_nothing_is_marked_and_comes_back(self):
        import engine as E
        before = [E.review_row(x) for x in self.m.photos]
        p = self.ask()
        self.v.swap_now(p.sel[3])
        sel = list(p.sel)
        self.v.close_view()
        self.assertTrue(self.m._ev_page.isVisible())
        self.assertTrue(self.EPK.open_pick(self.m))
        self.assertEqual((self.v.page, self.v.pick.sel), ("grid", sel))   # sigue donde se quedó
        self.assertEqual([E.review_row(x) for x in self.m.photos], before)

    def test_keys(self):
        v, p = self.v, self.ask()
        v.lw.setCurrentRow(2)
        k = v.cur
        v.lw.setFocus()
        keep = [x.keep for x in self.m.photos]
        QTest.keyClick(v.lw, Qt.Key_X)
        self.assertNotIn(k, p.sel)
        self.assertEqual((len(p.sel), [x.keep for x in self.m.photos]), (40, keep))    # la X de Events no actúa
        QTest.keyClick(v.lw, Qt.Key_Z, Qt.ControlModifier)
        self.assertIn(k, p.sel)
        QTest.keyClick(v.lw, Qt.Key_F)
        self.assertEqual(p.hand.get(v.cur), "in")
        QTest.keyClick(v.lw, Qt.Key_C)
        self.assertEqual(v.page, "swap")
        QTest.keyClick(v, Qt.Key_Escape)
        self.assertEqual(v.page, "grid")

    def test_faces_burst_and_group(self):
        v, p = self.v, self.ask()
        k = max((x for x in p.sel if p.by_key[x]["faces"] < 3), key=lambda x: len(p.burst(x)))
        v.show_faces(k)
        self.assertEqual(v.view_mode, "burst")
        self.assertTrue(wait(lambda: all(x in v._faces for x in v.strip)))
        self.assertEqual(len(v._faces[k]), p.by_key[k]["faces"])
        other = next(x for x in v.strip if x != k)
        v._choose(other)
        v.take_chosen()
        self.assertIn(other, p.sel)
        self.assertNotIn(k, p.sel)
        self.assertEqual(len(p.sel), 40)
        g = max(p.by_key, key=lambda x: (p.by_key[x]["keep"], p.by_key[x]["faces"]))
        p.add(g)
        v.show_faces(g)
        self.assertEqual(v.view_mode, "group")
        self.assertTrue(wait(lambda: all(x in v._faces for x in v.strip)))
        self.assertEqual(len(v._faces[g]), 9)
        self.assertTrue(v.who_is(g, v._faces[g][0]))             # con nombre, por la caja del análisis

    def test_people(self):
        v, p = self.v, self.ask(person=3)
        v.go("people")
        self.assertEqual(p.names[v.person], "Hugo")              # quien menos sale, primero
        n = p.count(("p", "p1"))
        extra = [k for k in p.photos_with("p1")]
        self.assertTrue(extra)
        v._add(extra[0])
        self.assertEqual((p.count(("p", "p1")), len(p.sel)), (n + 1, 40))
        v._skip("p1", True)
        self.assertNotIn(("p", "p1"), p.reqs())

    def test_conflict_and_missing(self):
        v = self.v
        p = self.ask(20, person=6)
        self.assertEqual(v.page, "conflict")
        i = next(i for i, o in enumerate(v.opts) if o["id"] == "more")
        n = v.opts[i]["n"]
        v.opt_group.button(i).setChecked(True)
        v._apply_option()
        self.assertEqual((v.page, len(p.sel)), ("grid", n))
        v.after_proposal(p.set_request(n=150, person=0, team=0, team_auto=False))
        self.assertEqual(v.page, "missing")
        have = len(p.sel)
        for k in list(v.checks)[:3]:
            v.checks[k].setChecked(True)
        self.assertEqual(v.b_more.text(), f"Seguir con {have + 3}")
        v.b_more.click()
        self.assertEqual((v.page, len(p.sel), p.result.exact), ("grid", have + 3, True))

    def test_accept_undo_and_another(self):
        import events_pick as P
        v, p = self.v, self.ask()
        v.go("accept")
        v.c_export.setChecked(False)
        v.e_name.setText("Club")
        v.accept()
        self.assertEqual([x["name"] for x in P.load(v.wd)["deliveries"]], ["Club"])
        self.assertEqual((v.page, v.done_list.count()), ("done", 40))
        self.assertEqual((v.b_export.isVisibleTo(v), v.b_folder.isVisibleTo(v)), (True, False))
        QTest.keyClick(v, Qt.Key_Z, Qt.ControlModifier)
        self.assertEqual((P.load(v.wd)["deliveries"], v.page, len(p.sel)), ([], "accept", 40))
        v.c_export.setChecked(False)
        v.accept()
        v.another()
        self.assertEqual((v.page, v.pick.sel), ("ask", []))
        self.assertEqual(len(P.load(v.wd)["deliveries"]), 1)

    def test_export_only_those(self):
        v, p = self.v, self.ask(5, person=0, team=0)
        n = len(p.sel)
        v.go("accept")
        v.c_export.setChecked(False)
        v.accept()                                               # se guarda, y se exporta después desde la página final
        v.done_item["by_person"] = {n: [k for k in v.done_item["keys"] if q in p.people.get(k, ())] for q, n in v.named.items()}
        got = []
        real = v._exported
        with mock.patch.object(v, "_exported", lambda *a: (got.append(threading.current_thread()), real(*a))):
            v.b_export.click()
            self.assertFalse(v.b_export.isVisibleTo(v))
            self.assertTrue(wait(lambda: bool(v.done_item.get("path")), 240), v.export_note)
        self.assertIs(got[0], threading.main_thread())
        base = os.path.join(self.m.out_dir(), "Entregas", "Entrega de " + str(n))
        self.assertEqual(v.done_item["path"], base)
        self.assertEqual((v.b_export.isVisibleTo(v), v.b_folder.isVisibleTo(v)), (False, True))
        names = sorted(f for f in os.listdir(base) if f.endswith(".jpg"))
        self.assertEqual(names, sorted(self_k[:-4] + ".jpg" for self_k in v.done_item["keys"]))
        self.assertTrue(os.listdir(os.path.join(base, "Por persona")))
        # una foto cambiada después: se ofrece poner la carpeta al día, y solo se rehace esa
        ph = v.photos[v.done_item["keys"][0]]
        was = {f: os.stat(os.path.join(base, f)).st_mtime_ns for f in names}
        look, ph.look = ph.look, "Vintage"
        try:
            v._done_buttons()
            self.assertEqual((v.b_export.isVisibleTo(v), v.b_export.text(), v._stale()), (True, "Poner al día", 1))
            v.b_export.click()
            self.assertTrue(wait(lambda: not v._exporting and not v.b_export.isVisibleTo(v), 240), v.export_note)
            self.assertEqual([f for f in names if os.stat(os.path.join(base, f)).st_mtime_ns != was[f]], [ph.name + ".jpg"])
        finally:
            ph.look = look
        self.assertEqual(len(os.listdir(self.folder)), 161)      # las 160 originales y Editadas
        self.assertIsNone(self.m.worker)

    def test_the_mascot_never_covers_photos_or_buttons(self):
        import assistant_ui as AU
        a = self.sh.assistant
        a.setVisible(True)
        self.ask()
        pump(0.1)
        a._place()
        self.assertTrue(a.small)
        r = a.geometry()
        v = self.v
        self.assertFalse(r.intersects(v.rect().translated(v.mapTo(self.sh, v.rect().topLeft()))), (r, AU.DOCK))

    def test_without_faces(self):
        import engine as E
        with mock.patch.object(E, "faces_enabled", lambda: False):
            self.v.start()
            self.assertEqual(self.v.pick.names, {})
            p = self.ask()
            self.assertEqual((self.v.page, len(p.sel)), ("grid", 40))

    def test_another_folder_closes_it(self):
        self.ask()
        self.m.src.setText(self.tmp.name)
        self.assertFalse(self.v.isVisible())
        self.assertTrue(self.m._ev_page.isVisible())

    def test_late_faces_do_not_touch_another_page(self):
        """Las caras que terminan de leerse cuando ya se ha vuelto a la rejilla no cambian el pie de la rejilla."""
        v, p = self.v, self.ask()
        v.show_faces(p.sel[0])
        v.go("grid")
        foot = v.b_accept
        v._got_faces(p.sel[0], [])
        pump(.1)
        self.assertIs(v.b_accept, foot)
        v._accept_text()


if __name__ == "__main__":
    unittest.main()
