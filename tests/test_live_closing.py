"""Carpeta en directo: cerrar el evento (`live/closing.py`)."""
import tests._qt_env  # noqa: F401
import dataclasses
import json
import os
import shutil
import tempfile
import zipfile

import numpy as np

import engine as E
import styles as S
from live import closing as K
from live import session as L
from tests import test_live_session as TS
from tests.test_live_session import settings

FIELDS = ("name", "keep", "reason", "reviewed", "fav", "best", "crops", "ev", "angle", "warn", "fix", "error")


def seen(photos):
    return {os.path.basename(p.path): {f: getattr(p, f) for f in FIELDS} for p in photos}


class Closing(TS.Base):
    def event(self, s, n=16):
        """Una sesión con de todo, que llega poco a poco."""
        odd = {4: dict(blur=6.0), 7: dict(dark=0.0), 9: dict(same=True, gap=0.3), 12: dict(dark=0.35)}
        for i in range(n):
            self.cam.take(**dict(dict(jpg_file=i % 3 == 0), **odd.get(i, {})))
            if i % 4 == 3:
                self.run_all(s)
        self.run_all(s)

    def as_events(self, st, with_review=""):
        """La misma carpeta, copiada y abierta de cero con el «Analizar» de verdad de la ventana."""
        import app
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        folder = os.path.join(d, "sesion")
        os.makedirs(folder)
        for f in os.listdir(self.folder):
            if os.path.isfile(os.path.join(self.folder, f)):
                shutil.copy2(os.path.join(self.folder, f), folder)
        out = os.path.join(folder, "Editadas")
        wd = os.path.join(out, ".phootflow")
        os.makedirs(wd)
        if with_review:
            shutil.copy2(with_review, wd)
        st = dataclasses.replace(st, style=dict(st.style), cache_dir=os.path.join(wd, "previas"))
        w = app.Worker("analyze", E.list_photos(folder), st, folder, out)
        w.analyze()
        return w.photos, w.st

    def full(self, **kw):
        return settings(**dict(dict(cull_focus=True, cull_dupes=True, workers=2), **kw))

    def test_same_result_as_opening_the_whole_folder_in_events(self):
        for style in ({}, dict(style_name=S.AUTO, style={})):
            with self.subTest(style=style):
                shutil.rmtree(os.path.join(self.folder, "Editadas"), True)
                st = self.full(**style)
                s = self.session(st=st)
                if not style:
                    self.event(s)
                else:
                    self.run_all(s)
                p = K.plan(s, st)
                K.accept(p)
                photos, st2 = self.as_events(st)
                self.assertEqual(seen(p.photos), seen(photos))
                self.assertEqual((p.st.style, p.st.style_name), (st2.style, st2.style_name))
                a, b = p.photos[0], photos[0]
                self.assertTrue(np.array_equal(E.develop(a, p.st), E.develop(b, st2)))
                s.close()

    def test_nothing_is_applied_until_accepted_and_hand_decisions_stay(self):
        st = self.full()
        s = self.session(st=st)
        self.event(s)
        s.decide("DSC00005.ARW", keep=True)                     # la movida: se queda porque lo digo yo
        s.decide("DSC00002.ARW", keep=False)
        rows = json.dumps(s.rows, sort_keys=True)
        keep = {k: p.keep for k, p in s.photos.items()}
        p = K.plan(s, st)
        self.assertEqual(json.dumps(s.rows, sort_keys=True), rows)
        self.assertEqual({k: x.keep for k, x in s.photos.items()}, keep)
        final = {os.path.basename(x.path): x for x in p.photos}
        self.assertTrue(final["DSC00005.ARW"].keep)
        self.assertFalse(final["DSC00002.ARW"].keep)
        self.assertFalse({"DSC00005.ARW", "DSC00002.ARW"} & {c["key"] for c in p.changes if K.DISCARD in c["what"]})
        K.accept(p)
        photos, _ = self.as_events(st, os.path.join(s.wd, "revision.json"))
        self.assertEqual(seen(p.photos), seen(photos))

    def test_rejecting_a_discard_keeps_the_photo(self):
        st = self.full()
        s = self.session(st=st)
        self.event(s)
        p = K.plan(s, st)
        gone = [c["key"] for c in p.changes if K.DISCARD in c["what"]]
        self.assertIn("DSC00005.ARW", gone)
        self.assertIn("se descartarían", p.text())
        K.accept(p, reject={"DSC00005.ARW"})
        self.assertTrue(next(x for x in p.photos if x.name == "DSC00005").keep)
        photos, _ = self.as_events(st, os.path.join(s.wd, "revision.json"))
        self.assertEqual(seen(p.photos), seen(photos))

    def test_closing_twice_and_a_late_photo(self):
        st = self.full()
        s = self.session(st=st)
        self.event(s)
        self.assertEqual(K.late(s), [])
        K.accept(K.plan(s, st))
        again = K.plan(s, st)
        self.assertEqual((again.changes, again.redo, again.look_changed), ([], [], False))
        self.assertEqual(again.text(), "No cambia nada")
        s.close()
        s = self.session(st=st)
        self.cam.take(jpg_file=False)                           # llega una después de cerrar
        self.run_all(s)
        self.assertEqual(K.late(s), ["DSC00017.ARW"])
        self.assertIn("DSC00017.jpg", self.out(s))
        p = K.plan(s, st)
        self.assertEqual(len(p.photos), 17)
        K.accept(p)
        self.assertEqual(K.late(s), [])
        photos, _ = self.as_events(st)
        self.assertEqual(seen(p.photos), seen(photos))

    def test_exported_ones_that_change_are_exported_again(self):
        st = self.full(cull_focus=False, cull_dupes=False, sizes=["1080"], ratios=[], export_original_ratio=False)
        s = self.session(st=st)
        for _ in range(4):
            self.cam.take(jpg_file=False)
        self.run_all(s)
        p = K.plan(s, st)
        K.accept(p)
        done = E._done_file(s.out)
        with open(done, "w", encoding="utf-8") as f:
            f.write("".join(f"DSC0000{i}.ARW\n" for i in (1, 2, 3)))
        s.store.put("closed", "DSC00002.ARW", dict(s.store.get("closed", "DSC00002.ARW"), ev=9.0))
        p = K.plan(s, st)
        self.assertEqual(p.redo, ["DSC00002.ARW"])
        self.assertEqual(E.exported_names(s.out), {f"DSC0000{i}.ARW" for i in (1, 2, 3)})
        K.accept(p)
        self.assertEqual(E.exported_names(s.out), {"DSC00001.ARW", "DSC00003.ARW"})

    def test_directo_is_not_delivery(self):
        """Ni en el ZIP de originales, ni en lo que se sube, ni como entrega en LIBRARY, ni como foto de la sesión."""
        from library import modules as M
        st = self.full(cull_focus=False, cull_dupes=False)
        s = self.session(st=st)
        for _ in range(3):
            self.cam.take()
        self.run_all(s)
        self.assertEqual(len(self.out(s)), 3)
        self.assertNotIn(L.DIR, E.OUTPUT_DIRS)
        p = K.plan(s, st)
        K.accept(p)
        z = E.archive_originals(p.photos, s.out, src_dir=self.folder)
        with zipfile.ZipFile(z) as f:
            self.assertFalse([n for n in f.namelist() if n.lower().endswith(".jpg") and L.DIR in n])
            self.assertEqual(len(f.namelist()), 6)
        self.assertEqual(len(E.list_photos(self.folder)), 3)
        cfg = os.path.join(self.root, "cfg")
        os.makedirs(cfg)
        M.add_session(cfg, self.folder)
        seen_by_library = json.dumps(M.EventsAdapter(cfg).read(self.folder), default=str)
        self.assertIn("DSC00001.ARW", seen_by_library)
        self.assertNotIn(L.DIR + "\\\\", seen_by_library)

    def test_with_photos_still_arriving_it_says_so(self):
        st = self.full()
        s = self.session(st=st)
        self.cam.take(jpg_file=False)
        self.run_all(s)
        self.cam.take(jpg_file=False)
        self.look(s)
        self.assertEqual(K.plan(s, st).unfinished, 1)


if __name__ == "__main__":
    import unittest
    unittest.main()
