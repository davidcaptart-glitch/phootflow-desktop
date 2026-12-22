"""Carpeta en directo: la entrega a tamaño completo tras cerrar (`live/deliver.py`) y comparar los dos aspectos."""
import tests._qt_env  # noqa: F401
import glob
import os
from unittest import mock

import numpy as np
from PIL import Image

import engine as E
import studio_engine as SE
from live import closing as K
from live import deliver as DL
from live import session as L
from tests import test_live_session as TS
from tests.test_live_session import settings


class Deliver(TS.Base):
    def closed(self, n=5, aspect=K.SESSION, **st):
        st = settings(**dict(dict(sizes=["max"], ratios=[], write_xmp=False, bw=False), **st))
        s = self.session(st=st)
        for i in range(n):
            self.cam.take(jpg_file=False)
        self.run_all(s)
        p = K.plan(s, st)
        K.accept(p, aspect)
        DL.start(s)
        return s, p

    def jpgs(self, s):
        return sorted(os.path.basename(f) for f in glob.glob(os.path.join(s.out, "Entrega", "Color", "*.jpg")))

    def test_every_photo_at_full_size_and_the_quick_ones_never(self):
        s, p = self.closed()
        s2 = p.photos[1]
        self.assertEqual((DL.state(s), DL.left(s)), (DL.PENDING, 5))
        steps = []
        r = DL.run(s, p.photos, p.st, lambda k, n: steps.append((k, n)))
        self.assertEqual((r["done"], r["total"], r["errors"], r["stopped"]), (5, 5, {}, ""))
        self.assertEqual((steps[0], steps[-1]), ((0, 5), (5, 5)))
        self.assertEqual(self.jpgs(s), [f"{x.name}.jpg" for x in p.photos])
        for x in p.photos:
            x0, y0, x1, y1 = x.crops[x.best]
            with Image.open(os.path.join(s.out, "Entrega", "Color", x.name + ".jpg")) as im:
                self.assertAlmostEqual(im.width, 240 * (x1 - x0), delta=4)          # la del directo es de 200
        self.assertEqual((DL.state(s), DL.left(s)), (DL.DONE, 0))
        self.assertTrue(os.path.exists(s2.path))
        self.assertFalse(os.path.exists(os.path.join(self.folder, "Descartadas")))
        self.assertFalse(glob.glob(os.path.join(self.folder, "**", "*.zip"), recursive=True))

    def test_it_stops_and_goes_on_another_day_without_repeating(self):
        s, p = self.closed(5)
        n = []
        r = DL.run(s, p.photos, p.st, lambda k, _n: n.append(k), lambda: bool(n) and n[-1] >= 2)
        self.assertEqual(r["stopped"], "user")
        self.assertEqual(DL.state(s), DL.PENDING)
        first = {f: os.stat(f).st_mtime_ns for f in glob.glob(os.path.join(s.out, "Entrega", "Color", "*.jpg"))}
        self.assertEqual(DL.left(s), 5 - len(first))
        self.assertTrue(0 < len(first) < 5)
        s.close()
        self.open_ones.remove(s)
        s = self.session(st=settings(sizes=["max"], ratios=[], write_xmp=False, bw=False))
        self.assertEqual((DL.state(s), DL.left(s)), (DL.PENDING, 5 - len(first)))
        p = K.plan(s)
        self.assertEqual((p.changes, p.redo), ([], []))                             # seguir no es volver a decidir
        r = DL.run(s, p.photos, p.st)
        self.assertEqual((r["done"], DL.state(s), len(self.jpgs(s))), (5, DL.DONE, 5))
        self.assertEqual({f: os.stat(f).st_mtime_ns for f in first}, first)

    def test_discarded_by_hand_is_not_delivered_and_one_that_fails_can_be_tried_again(self):
        s, p = self.closed(4)
        gone = os.path.basename(p.photos[0].path)
        s.decide(gone, keep=False)
        self.assertEqual(DL.changed_since(s), 1)
        p = K.plan(s)
        K.accept(p)
        DL.start(s)
        self.assertEqual(DL.changed_since(s), 0)
        bad, real = p.photos[2].path, E.export

        def export(ph, *a, **kw):
            if ph.path == bad:
                raise OSError("no se lee")
            return real(ph, *a, **kw)
        with mock.patch.object(E, "export", export):
            r = DL.run(s, p.photos, p.st)
        self.assertEqual((r["done"], r["total"], list(r["errors"])), (2, 3, [os.path.basename(bad)]))
        self.assertEqual((DL.state(s), DL.left(s)), (DL.PENDING, 1))
        r = DL.run(s, p.photos, p.st)
        self.assertEqual((r["done"], r["errors"], DL.state(s)), (3, {}, DL.DONE))
        self.assertNotIn(os.path.splitext(gone)[0] + ".jpg", self.jpgs(s))
        self.assertTrue(os.path.exists(os.path.join(self.folder, gone)))

    def test_retouched_in_studio_goes_with_its_retouch_and_once(self):
        s, p = self.closed(3)
        path = p.photos[1].path
        SE.save(self.folder, path, dict(SE.DEFAULTS, bw=True, _events_override=True))
        p = K.plan(s)
        K.accept(p)
        DL.start(s)
        real, calls = SE.export_events, []
        with mock.patch.object(SE, "export_events", lambda *a, **k: (calls.append(1), real(*a, **k))[1]):
            r = DL.run(s, p.photos, p.st)
            self.assertEqual((r["done"], r["errors"], len(calls)), (3, {}, 1))
            DL.run(s, p.photos, p.st)
        self.assertEqual(len(calls), 1)
        self.assertTrue(glob.glob(os.path.join(s.out, "Entrega", "Blanco y negro", p.photos[1].name + "*.jpg")))

    def test_little_disk_stops_and_says_so(self):
        s, p = self.closed(2)
        s.min_free = 1 << 62
        r = DL.run(s, p.photos, p.st)
        self.assertEqual((r["stopped"], r["done"], DL.state(s)), ("disk", 0, DL.PENDING))


class TwoLooks(TS.Base):
    def test_each_view_is_what_would_be_delivered(self):
        st = settings(sizes=["max"], ratios=[], write_xmp=False, bw=False, uniform=True)
        s = self.session(st=st, long_side=400)
        for i in range(14):
            self.cam.take(jpg_file=False, dark=0.6 if i < 5 else 1.0)
        self.run_all(s)
        p = K.plan(s, st)
        light = [c for c in p.changes if K.LIGHT in c["what"]]
        self.assertTrue(light)
        key = light[0]["key"]
        views = {a: K.render(p, key, a, 400) for a in (K.LIVE, K.SESSION)}
        self.assertGreater(float(np.abs(views[K.LIVE].mean() - views[K.SESSION].mean())), 0.003)
        for a in views:                                                             # y mirar no decide nada
            K.accept(p, per={key: a})
            ph = next(x for x in p.photos if os.path.basename(x.path) == key)
            out = E.export(ph, p.st, os.path.join(self.root, a))
            with Image.open(out[0]) as im:
                full = np.asarray(im.convert("RGB"), np.float32) / 255
            self.assertAlmostEqual(float(full.mean()), float(views[a].mean()), delta=0.01)
            p = K.plan(s, st)

    def test_what_is_decided_after_the_summary_counts_without_doing_it_again(self):
        st = settings()
        s = self.session(st=st)
        for _ in range(4):
            self.cam.take(jpg_file=False)
        self.run_all(s)
        p = K.plan(s, st)
        keys = [os.path.basename(x.path) for x in p.photos]
        s.decide(keys[0], keep=False)
        s.decide(keys[1], crop=(.1, .1, .8, .8))
        per = K.refresh(p, {keys[1]: K.SESSION, keys[2]: K.LIVE})
        self.assertEqual(per, {keys[2]: K.LIVE})
        c = p.counts()
        self.assertEqual((c["deliver"], c["discarded"], c["locked"]), (3, 1, 1))
        self.cam.take(jpg_file=False)
        self.run_all(s)
        self.assertEqual(len(K.arrived_since(p)), 1)
        K.accept(p, per=per)
        self.assertEqual(len(s.late()), 1)
        self.assertEqual([r["key"] for r in s.listing() if r["state"] == L.LATE], K.arrived_since(p) or s.late())
