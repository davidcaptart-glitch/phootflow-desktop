"""Carpeta en directo: cerrar el evento (`live/closing.py`)."""
import tests._qt_env  # noqa: F401
import copy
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
from tests import live_camera as C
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

    def as_events(self, st, after=None):
        """La misma carpeta, copiada y abierta de cero con el «Analizar» de verdad de la ventana. `after`: la sesión ya
        cerrada, de la que se copia lo decidido."""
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
        for f in ("revision.json", E.LIVE_LOOKS) if after else ():
            shutil.copy2(os.path.join(after.wd, f), wd)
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
                photos, st2 = self.as_events(st, s)
                self.assertEqual(seen(p.photos), seen(photos))
                # sin lo decidido, solo cambia que Events descarta y el cierre lo propone
                alone, _ = self.as_events(st)
                off = {os.path.basename(x.path): x.reason for x in alone if not x.keep}
                self.assertEqual({k: v for k, v in off.items() if k in p.proposed}, p.proposed)
                self.assertTrue(all(off[k].startswith(("Sub", "Sobre")) for k in set(off) - set(p.proposed)))
                a, b = ({k: dict(v, keep=0, reason=0) for k, v in seen(x).items()} for x in (p.photos, alone))
                self.assertEqual(a, b)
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
        self.assertFalse({"DSC00005.ARW", "DSC00002.ARW"} & ({c["key"] for c in p.changes} | set(p.proposed)))
        K.accept(p)
        photos, _ = self.as_events(st, s)
        self.assertEqual(seen(p.photos), seen(photos))

    def test_accepting_does_not_fix_the_look_but_an_adjustment_does(self):
        st = self.full()
        s = self.session(st=st)
        self.event(s)
        ok, cut, tone = "DSC00001.ARW", "DSC00002.ARW", "DSC00003.ARW"
        with s._lk:
            for k in (ok, cut, tone):
                s.rec[k]["ev"] = s.photos[k].ev = s.photos[k].ev + 0.5
        other = next(b for b in s.photos[cut].crops if b != s.photos[cut].best)
        s.decide(ok, keep=True, fav=True)
        s.decide(cut, best=other)
        s.decide(cut, keep=True)
        s.decide(tone, look="Natural")
        shown = {k: s.photos[k].ev for k in (cut, tone)}
        p = K.plan(s, st)
        self.assertEqual(p.locked, {cut, tone})
        self.assertIn(ok, {c["key"] for c in p.changes})
        with self.assertRaises(ValueError):
            K.accept(p, per={cut: K.SESSION})
        self.assertFalse(s.closed())
        K.accept(p)
        final = {os.path.basename(x.path): x for x in p.photos}
        self.assertTrue(final[ok].keep and final[ok].reviewed and final[ok].fav)
        self.assertEqual(final[ok].live_style, {})              # aceptada y, aun así, igualada
        self.assertAlmostEqual(final[ok].ev, p.after[ok]["ev"], 3)
        for k in (cut, tone):
            self.assertAlmostEqual(final[k].ev, shown[k], 3)
            self.assertEqual(final[k].live_style, s.st.style)
        self.assertEqual(final[cut].best, other)
        photos, _ = self.as_events(st, s)
        self.assertEqual(seen(p.photos), seen(photos))
        E.save_review(photos, s.wd)                             # Events lo vuelve a guardar todo: sigue igual
        s._sync_rows()
        again = K.plan(s, st)
        self.assertEqual((again.locked, again.changes), ({cut, tone}, []))
        # y se puede pedir «como se vio» para una aceptada
        K.accept(p, per={ok: K.LIVE})
        self.assertEqual(final[ok].live_style, s.st.style)

    def test_proposed_discards_are_delivered_until_someone_discards_them(self):
        st = self.full()
        s = self.session(st=st)
        self.event(s)
        p = K.plan(s, st)
        self.assertIn("DSC00005.ARW", p.proposed)               # la movida
        n = p.counts()
        self.assertEqual((n["total"], n["deliver"], n["unseen"], n["aside"], n["discarded"]), (16, 15, 15, 1, 0))
        s.decide("DSC00005.ARW", keep=False)                    # mientras se mira el resumen
        K.accept(p)
        final = {x.name: x.keep for x in p.photos}
        self.assertEqual([k for k, v in final.items() if not v], ["DSC00005", "DSC00008"])
        self.assertEqual(p.counts()["discarded"], 1)
        photos, _ = self.as_events(st, s)                       # Events tampoco las quita al abrir la carpeta
        self.assertEqual({x.name: x.keep for x in photos}, final)
        s.decide(sorted(p.proposed)[0], keep=False)             # y se pueden descartar después
        photos, _ = self.as_events(st, s)
        self.assertEqual(sum(not x.keep for x in photos), 3)

    def test_as_seen_live_or_even_with_the_session(self):
        import app
        from live import develop as D
        st = self.full()
        s = self.session(st=st)
        self.event(s)
        with s._lk:                                             # como si el directo las hubiera visto más claras
            for k in ("DSC00001.ARW", "DSC00002.ARW", "DSC00003.ARW"):
                s.rec[k]["ev"] = s.photos[k].ev = s.photos[k].ev + 0.5
        shown = {k: copy.copy(x) for k, x in s.photos.items()}
        style = dict(s.st.style)
        p = K.plan(s, st)
        what = {c["key"]: c for c in p.changes}
        self.assertIn(K.LIGHT, what["DSC00001.ARW"]["what"])
        K.accept(p, aspect=K.LIVE, per={"DSC00002.ARW": K.SESSION})
        final = {os.path.basename(x.path): x for x in p.photos}
        a, b = final["DSC00001.ARW"], final["DSC00002.ARW"]
        self.assertAlmostEqual(a.ev, shown["DSC00001.ARW"].ev, 3)
        self.assertEqual((a.live_style, b.live_style), (style, {}))
        self.assertAlmostEqual(b.ev, what["DSC00002.ARW"]["after"]["ev"], 3)
        # el mismo revelado que se enseñó, hecho otra vez entero desde el original
        x = D.develop(a, p.st, s.folder, 200)
        y = D.develop(shown["DSC00001.ARW"], dataclasses.replace(st, style=style), s.folder, 200)
        self.assertLess(np.abs(x - y).max(), 0.01)
        photos, st2 = self.as_events(st, s)
        self.assertEqual(seen(p.photos), seen(photos))
        other = next(x for x in photos if x.name == "DSC00001")
        self.assertLess(np.abs(E.develop(a, p.st) - E.develop(other, st2)).max(), 2e-3)
        plain = copy.copy(other)
        plain.live_style = {}
        self.assertTrue(np.array_equal(app.render_preview(other, dict(st2.style, look="Natural")),      # la vista también
                                       app.render_preview(plain, dict(style, look="Natural"))))
        E.calibrate_session(photos, st2)                        # cambiar el LUT en Events no le mueve el brillo
        self.assertAlmostEqual(other.ev, a.ev, 3)
        again = K.plan(s, st)
        self.assertEqual(again.changes, [])
        K.accept(again, per={"DSC00001.ARW": K.SESSION})        # y se puede cambiar de idea
        a = next(x for x in again.photos if x.name == "DSC00001")
        self.assertEqual((a.live_style, round(a.ev, 2)), ({}, round(what["DSC00001.ARW"]["after"]["ev"], 2)))

    def test_everything_is_delivered_at_full_size(self):
        """También la retocada en Studio y la decidida a mano: nunca el JPG rápido del directo."""
        import app
        import review
        import studio_engine as SE
        from PIL import Image
        st = self.full(cull_focus=False, cull_dupes=False, sizes=["max"], ratios=[], write_xmp=False, resume=False,
                       archive_originals=False, smart_crop=False)
        s = self.session(st=st, long_side=60)
        for _ in range(3):
            self.cam.take(jpg_file=False)
        self.run_all(s)
        one = SE.load(self.folder, "DSC00001.ARW") or dict(SE.DEFAULTS)
        SE.save(self.folder, "DSC00001.ARW", dict(one, exposure=0.3, _events_override=True))
        s.decide("DSC00002.ARW", keep=True)
        p = K.plan(s, st)
        self.assertEqual(p.locked, {"DSC00001.ARW"})
        self.assertNotIn("DSC00001.ARW", {c["key"] for c in p.changes})
        K.accept(p, aspect=K.LIVE)
        w = app.Worker("export", p.photos, p.st, self.folder, s.out)
        w.overrides = review.pending_studio_paths(self.folder)
        w.export()
        for x in p.photos:
            with Image.open(E.delivery_path(s.out, x.name, "max", False, ["max"])) as im:
                full = E.full_size(x.path)
                self.assertGreater(max(im.size), 0.9 * max(full), x.name)
        with Image.open(os.path.join(s.dir, "DSC00001.jpg")) as im:
            self.assertEqual(max(im.size), 60)

    def test_damaged_are_counted_and_never_delivered(self):
        st = self.full()
        s = self.session(st=st, give_up=1)
        self.cam.take(jpg_file=False)
        bad = self.cam.shoot()
        raw, jpg = self.cam.paths(bad)
        C.write(jpg, bad["jpg"])
        C.write(raw, bad["raw"], stop_at=0.5)                   # el RAW llegó a medias, pero su JPG está bien
        half = self.cam.shoot()
        C.write(self.cam.paths(half)[1], half["jpg"], stop_at=0.6)
        for _ in range(4):
            self.run_all(s)
        p = K.plan(s, st)
        self.assertEqual(p.damaged, ["DSC00002.ARW", "DSC00003.JPG"])
        self.assertEqual([os.path.basename(x.path) for x in p.photos], ["DSC00001.ARW", "DSC00002.JPG"])
        self.assertEqual(p.counts()["damaged"], 2)

    def test_closing_twice(self):
        st = self.full()
        s = self.session(st=st)
        self.event(s)
        K.accept(K.plan(s, st))
        again = K.plan(s, st)
        self.assertEqual((again.changes, again.redo, again.look_changed), ([], [], False))
        rows = json.dumps(s.rows, sort_keys=True)
        K.accept(again)
        self.assertEqual(json.dumps(s.rows, sort_keys=True), rows)

    def test_a_late_photo_waits_until_accepted(self):
        st = self.full()
        s = self.session(st=st)
        self.event(s)
        K.accept(K.plan(s, st))
        t0 = s.now()
        self.cam.take(jpg_file=False)
        self.cam.take(jpg_file=False)
        self.run_all(s)
        late = ["DSC00017.ARW", "DSC00018.ARW"]
        self.assertEqual(sorted(s.late()), late)
        self.assertEqual((s.alert()["kind"], s.alert()["data"]["count"]), ("late", 2))
        self.assertNotIn("DSC00017.jpg", self.out(s))           # ni revelada ni analizada
        self.assertFalse(s.photos["DSC00017.ARW"].thumb)
        self.assertNotIn("DSC00017", [w["name"] for w in s.wall("all")])
        p = K.plan(s, st)
        self.assertEqual((len(p.photos), sorted(p.late)), (16, late))
        photos, _ = self.as_events(st, s)                       # Events las ve, pero no las entrega
        self.assertEqual({x.name for x in photos if not x.keep} & {"DSC00017", "DSC00018"}, {"DSC00017", "DSC00018"})
        mine = {k: v for k, v in seen(photos).items() if k not in late}
        self.assertEqual(mine, seen(p.photos))                  # ni cambian a las demás
        src = os.path.dirname(photos[0].path)
        for x in photos:
            x.keep = x.keep or bool(x.live.get("keep"))
        E.move_discards(photos, src)
        self.assertTrue(os.path.exists(os.path.join(src, "DSC00017.ARW")))      # ni las aparta
        s.close()
        s = self.session(st=st)                                 # se cierra y se abre el programa
        self.run_all(s)
        self.assertEqual(sorted(s.late()), late)
        s.leave_out(["DSC00018.ARW"])
        self.assertEqual(s.add_late(["DSC00017.ARW"]), 1)
        self.assertIsNone(s.alert())
        self.run_all(s)
        self.assertIn("DSC00017.jpg", self.out(s))
        self.assertEqual((s.late(), s.status()["to_deliver"]), ([], 1))
        p = K.plan(s, st)
        self.assertEqual(len(p.photos), 17)
        K.accept(p)
        self.assertEqual(s.status()["to_deliver"], 0)
        photos, _ = self.as_events(st, s)
        got = seen(photos)
        self.assertFalse(got.pop("DSC00018.ARW")["keep"])
        self.assertEqual(got, seen(p.photos))
        s.now = lambda: t0 + 3 * 3600                           # pasado el rato ya no se mira la carpeta
        self.cam.take(jpg_file=False)
        self.run_all(s)
        self.assertEqual((s.watching(), s.late(), len(s.photos)), (False, [], 18))
        s.reopen()                                              # «Seguir en directo»
        self.run_all(s)
        self.assertIn("DSC00019.jpg", self.out(s))

    def test_late_options_and_accepting_in_events(self):
        st = self.full()
        s = self.session(st=st)
        self.cam.take(jpg_file=False)
        self.run_all(s)
        K.accept(K.plan(s, st), late=L.STOP)
        self.cam.take(jpg_file=False)
        self.run_all(s)
        self.assertEqual((s.watching(), len(s.photos)), (False, 1))
        K.accept(K.plan(s, st), late=L.ADD)
        self.run_all(s)
        self.assertIn("DSC00002.jpg", self.out(s))
        K.accept(K.plan(s, st))
        shot = self.cam.shoot()
        raw, jpg = self.cam.paths(shot)
        C.write(jpg, shot["jpg"])
        self.run_all(s)
        C.write(raw, shot["raw"])                               # el RAW de una tardía también lo es
        self.run_all(s)
        self.assertEqual(s.late(), ["DSC00003.ARW"])
        photos, _ = self.as_events(st, s)
        x = next(x for x in photos if x.name == "DSC00003")
        x.keep, x.reviewed = True, True                         # se acepta en la revisión de Events
        E.save_review(photos, s.wd)
        self.run_all(s)
        self.assertIn("DSC00003.jpg", self.out(s))
        self.assertEqual(s.late(), [])

    def test_the_raw_of_a_closed_jpg_is_not_late(self):
        st = self.full()
        s = self.session(st=st)
        shot = self.cam.shoot()
        raw, jpg = self.cam.paths(shot)
        C.write(jpg, shot["jpg"])
        self.run_all(s)
        K.accept(K.plan(s, st))
        C.write(raw, shot["raw"])
        self.run_all(s)
        self.assertEqual((s.late(), list(s.photos), s.rec["DSC00001.ARW"]["state"]),
                         ([], ["DSC00001.ARW"], L.DONE))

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
