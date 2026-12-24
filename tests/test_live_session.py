"""Carpeta en directo: la sesión (`live/session.py`). Fotos sintéticas pequeñas; reloj a mano salvo en los hilos."""
import tests._qt_env  # noqa: F401
import dataclasses
import json
import os
import shutil
import tempfile
import time
import unittest
from collections import namedtuple
from unittest import mock

import engine as E
import styles as S
from live import develop as D
from live import integrity as I
from live import session as L
from live import store as ST
from tests import live_camera as C

NAME = "Cumpleaños / fiesta"
Disk = namedtuple("Disk", "total used free")


def settings(**kw):
    d = dict(style_name=NAME, style=dict(S.PRESETS[NAME]), cull_dupes=False, cull_focus=False, workers=1)
    return E.Settings(**dict(d, **kw))


class Clock:
    t = 100.0

    def __call__(self):
        return self.t


class Base(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, True)
        self.folder = os.path.join(self.root, "sesion")
        os.makedirs(self.folder)
        self.clock = Clock()
        self.cam = C.Camera(self.folder, size=(240, 160))
        C.share_develops(self)
        self.open_ones = []
        self.addCleanup(lambda: [s.close() for s in self.open_ones])

    def session(self, **kw):
        kw = dict(dict(st=settings(), long_side=200, clock=self.clock, min_free=0, workers=1), **kw)
        s = L.LiveSession(self.folder, **kw).open()
        self.open_ones.append(s)
        return s

    def crash(self, s):
        """El programa muere: nada de cerrar bien; solo se suelta el bloqueo, como hace el sistema."""
        self.open_ones.remove(s)
        s.store._drop_lock()

    def look(self, s, n=2):
        for _ in range(n):
            self.clock.t += 2
            while s.tick():
                pass

    def run_all(self, s):
        for _ in range(3):
            self.look(s)
            while s.work_one():
                pass

    def out(self, s):
        return sorted(os.listdir(s.dir)) if os.path.isdir(s.dir) else []

    def kinds(self, s):
        return [n["kind"] for n in s.notices]

    def states(self, s):
        return {k: r["state"] for k, r in s.rec.items()}


class Arrive(Base):
    def test_a_photo_arrives_and_comes_out_developed(self):
        s = self.session()
        a, _ = self.cam.take()
        before = I.check(a).sha
        self.run_all(s)
        self.assertEqual(self.out(s), ["DSC00001.jpg"])
        self.assertEqual(self.states(s), {"DSC00001.ARW": L.DONE})
        self.assertTrue(I.good_jpeg(os.path.join(s.dir, "DSC00001.jpg")))
        self.assertEqual(I.check(a).sha, before)
        self.assertFalse(os.path.isdir(os.path.join(s.out, E.DELIVERY_DIR)))
        self.assertFalse(os.path.exists(E._done_file(s.out)))   # no consta como exportada
        self.assertTrue(s.idle())

    def test_jpg_first_then_its_raw_keeps_the_decision(self):
        s = self.session()
        shot = self.cam.shoot()
        raw, jpg = self.cam.paths(shot)
        C.write(jpg, shot["jpg"])
        self.run_all(s)
        self.assertEqual(list(s.photos), ["DSC00001.JPG"])
        first = I.check(os.path.join(s.dir, "DSC00001.jpg")).sha
        s.decide("DSC00001.JPG", keep=True, fav=True)
        C.write(raw, shot["raw"])
        self.run_all(s)
        self.assertEqual(list(s.photos), ["DSC00001.ARW"])
        ph = s.photos["DSC00001.ARW"]
        self.assertTrue(ph.fav and ph.reviewed and ph.keep)
        self.assertEqual(self.out(s), ["DSC00001.jpg"])
        self.assertNotEqual(I.check(os.path.join(s.dir, "DSC00001.jpg")).sha, first)
        self.assertIn("redone", self.kinds(s))

    def test_raw_first_then_its_jpg_is_not_done_twice(self):
        s = self.session()
        shot = self.cam.shoot()
        raw, jpg = self.cam.paths(shot)
        C.write(raw, shot["raw"])
        self.run_all(s)
        at = s.rec["DSC00001.ARW"]["at"], os.stat(os.path.join(s.dir, "DSC00001.jpg")).st_mtime_ns
        C.write(jpg, shot["jpg"])
        self.run_all(s)
        self.assertEqual(list(s.photos), ["DSC00001.ARW"])
        self.assertEqual([os.path.basename(p) for p in s.photos["DSC00001.ARW"].extras], ["DSC00001.JPG"])
        self.assertEqual((s.rec["DSC00001.ARW"]["at"], os.stat(os.path.join(s.dir, "DSC00001.jpg")).st_mtime_ns), at)

    def test_half_written_waits_and_a_broken_one_does_not_stop_the_rest(self):
        s = self.session()
        bad, good = self.cam.shoot(jpg_file=False), self.cam.shoot(jpg_file=False)
        C.write(self.cam.paths(bad)[0], bad["raw"], stop_at=0.6)
        self.cam.save(good)
        self.run_all(s)
        self.assertEqual(self.out(s), ["DSC00002.jpg"])
        self.assertEqual(s.status()["arriving"], 1)
        self.clock.t += 100
        self.run_all(s)
        self.assertEqual(s.status()["damaged"], 1)
        self.assertIn("DSC00001.ARW", s.alert()["text"])
        self.cam.save(bad)                                      # al final llega entera
        self.run_all(s)
        self.assertEqual(self.out(s), ["DSC00001.jpg", "DSC00002.jpg"])

    def test_two_cameras_with_the_same_name(self):
        s = self.session()
        self.cam.take(jpg_file=False)
        self.run_all(s)
        self.assertEqual(self.out(s), ["DSC00001.jpg"])
        C.Camera(self.folder, "NIKON CORPORATION", "NIKON Z 6", ".NEF", size=(240, 160), seed=50).take(jpg_file=False)
        self.run_all(s)
        self.assertEqual(self.out(s), ["DSC00001_ARW.jpg", "DSC00001_NEF.jpg"])
        self.assertIn("same_name", self.kinds(s))
        self.assertEqual({p.name for p in s.photos.values()}, {p.name for p in E.list_photos(self.folder)})

    def test_replaced_by_another_photo_does_not_inherit_the_decision(self):
        s = self.session()
        self.cam.take(jpg_file=False)
        self.run_all(s)
        s.decide("DSC00001.ARW", keep=False)
        self.cam.n = 1
        self.cam.take(jpg_file=False)
        self.run_all(s)
        ph = s.photos["DSC00001.ARW"]
        self.assertTrue(ph.keep and not ph.reviewed)
        self.assertIn("replaced", self.kinds(s))
        with open(os.path.join(s.wd, "revision.json"), encoding="utf-8") as f:
            self.assertNotIn("DSC00001.ARW", json.load(f))

    def test_replaced_while_closed(self):
        s = self.session()
        self.cam.take(jpg_file=False)
        self.run_all(s)
        s.decide("DSC00001.ARW", keep=False)
        s.close()
        self.cam.n = 1
        self.cam.take(jpg_file=False)
        s = self.session()
        self.run_all(s)
        self.assertTrue(s.photos["DSC00001.ARW"].keep)
        self.assertIn("replaced", self.kinds(s))

    def test_renamed_file_keeps_its_decision(self):
        s = self.session()
        a, = self.cam.take(jpg_file=False)
        self.run_all(s)
        s.decide("DSC00001.ARW", fav=True)
        os.rename(a, os.path.join(self.folder, "boda-1.ARW"))
        self.run_all(s)
        self.assertEqual(list(s.photos), ["boda-1.ARW"])
        self.assertTrue(s.photos["boda-1.ARW"].fav)
        self.assertEqual(self.out(s), ["boda-1.jpg"])

    def test_a_foreign_file_in_directo_is_not_overwritten(self):
        s = self.session()
        os.makedirs(s.dir)
        p = os.path.join(s.dir, "DSC00001.jpg")
        with open(p, "wb") as f:
            f.write(b"mio")
        self.cam.take(jpg_file=False)
        self.run_all(s)
        with open(p, "rb") as f:
            self.assertEqual(f.read(), b"mio")
        self.assertEqual(self.out(s), ["DSC00001-2.jpg", "DSC00001.jpg"])

    def test_from_a_card(self):
        s = self.session()
        card = os.path.join(self.root, "tarjeta")
        os.makedirs(card)
        cam = C.Camera(card, size=(240, 160))
        cam.take()
        s.add_source(card)
        self.run_all(s)
        self.assertEqual(self.out(s), ["DSC00001.jpg"])
        self.assertEqual(len(os.listdir(card)), 2)


class Rules(Base):
    def test_burnt_and_black_are_set_aside_and_can_be_rescued(self):
        s = self.session()
        self.cam.take(jpg_file=False)
        self.cam.take(jpg_file=False, dark=0.0)
        self.run_all(s)
        self.assertEqual(self.states(s)["DSC00002.ARW"], L.ASIDE)
        self.assertIn("Subexpuesta", s.rec["DSC00002.ARW"]["reason"])
        self.assertEqual(self.out(s), ["DSC00001.jpg"])
        s.decide("DSC00002.ARW", keep=True)
        self.run_all(s)
        self.assertEqual(self.out(s), ["DSC00001.jpg", "DSC00002.jpg"])

    def test_blurry_is_only_proposed(self):
        s = self.session(st=settings(cull_focus=True))
        for i in range(7):
            self.cam.take(jpg_file=False, blur=6.0 if i == 5 else 0.0)
        self.run_all(s)
        self.assertEqual(len(self.out(s)), 7)
        self.assertEqual(s.proposals, {"DSC00006.ARW": "Desenfocada o movida"})
        self.assertTrue(s.photos["DSC00006.ARW"].keep)
        s.decide("DSC00006.ARW", keep=True)                     # ya decidida: deja de proponerse
        self.assertEqual(s.proposals, {})

    def test_decision_before_the_analysis(self):
        s = self.session()
        self.cam.take(jpg_file=False)
        self.look(s)
        s.decide("DSC00001.ARW", keep=False)
        self.run_all(s)
        self.assertEqual(self.states(s)["DSC00001.ARW"], L.ASIDE)
        self.assertEqual(self.out(s), [])

    def test_crop_by_hand_is_developed_again_and_lands_in_events_review(self):
        s = self.session()
        self.cam.take(jpg_file=False)
        self.run_all(s)
        s.decide("DSC00001.ARW", crop=(0.0, 0.0, 0.5, 1.0))
        self.run_all(s)
        from PIL import Image
        with Image.open(os.path.join(s.dir, "DSC00001.jpg")) as im:
            self.assertGreater(im.height, im.width)
        ph, = E.list_photos(self.folder)
        ph.thumb, ph.crops = b"x", {}
        E.load_review([ph], s.wd)
        self.assertEqual((ph.best, ph.crops[ph.best]), (E.CUSTOM_CROP, (0.0, 0.0, 0.5, 1.0)))

    def test_a_decision_saved_by_events_is_picked_up_and_not_lost(self):
        s = self.session()
        for _ in range(2):
            self.cam.take(jpg_file=False)
        self.run_all(s)
        phs = E.list_photos(self.folder)
        E.load_session(phs, s.st, s.wd)
        phs[0].keep, phs[0].reviewed = False, True
        E.save_review(phs, s.wd)
        s.decide("DSC00002.ARW", fav=True)
        self.look(s)
        self.assertFalse(s.photos["DSC00001.ARW"].keep)
        with open(os.path.join(s.wd, "revision.json"), encoding="utf-8") as f:
            d = json.load(f)
        self.assertTrue(d["DSC00002.ARW"]["fav"])
        self.assertTrue(d["DSC00001.ARW"]["reviewed"])

    def test_session_look_is_fixed_with_the_first_twelve(self):
        s = self.session()
        for _ in range(L.CAL_N + 2):
            self.cam.take(jpg_file=False)
        self.run_all(s)
        fixed = json.dumps(s.st.style, sort_keys=True)
        sig = s.rec["DSC00001.ARW"]["sig"]
        for _ in range(3):
            self.cam.take(jpg_file=False, dark=0.5)
        self.run_all(s)
        self.assertEqual(json.dumps(s.st.style, sort_keys=True), fixed)
        self.assertEqual(s.rec["DSC00001.ARW"]["sig"], sig)
        self.assertEqual({r["sig"] == s._sig(s.photos[k]) for k, r in s.rec.items()}, {True})

    def test_automatic_style_says_what_it_looks_like_without_changing(self):
        s = self.session(st=settings(style_name=S.AUTO, style={}))
        for _ in range(L.CAL_N):
            self.cam.take(jpg_file=False)
        self.run_all(s)
        self.assertIn(s.suggested, S.PRESETS)
        self.assertIn("scene", self.kinds(s))
        self.assertEqual(s.st.style["warmth"], S.BASE["warmth"])

    def test_retouched_in_studio_comes_out_with_the_retouch(self):
        import studio_engine as SE
        s = self.session()
        a, = self.cam.take(jpg_file=False)
        self.run_all(s)
        before = I.check(os.path.join(s.dir, "DSC00001.jpg")).sha
        SE.save(self.folder, a, dict(SE.DEFAULTS, bw=True, _events_override=True))
        self.clock.t += 5
        self.run_all(s)
        self.assertNotEqual(I.check(os.path.join(s.dir, "DSC00001.jpg")).sha, before)

    def test_same_look_as_events_at_that_size(self):
        """El JPG del directo es el revelado de Events, no otro."""
        import cv2
        import numpy as np
        cam = C.Camera(self.folder, size=(960, 640))
        a, = cam.take(jpg_file=False)
        ph = E.Photo(path=a, name="x")
        st = settings()
        E.analyze(ph, st)
        ph.crops, ph.best = {"Original": (0, 0, 1, 1)}, "Original"
        full = cv2.resize(E.develop(ph, st), (480, 320), interpolation=cv2.INTER_AREA)
        fast = cv2.resize(D.develop(ph, st, self.folder, 480), (480, 320))
        self.assertLess(float(np.abs(full - fast).mean()), 0.02)


class Screen(Base):
    """Lo que enseña la pantalla: cifras, un solo aviso, deshacer y la lista de la pantalla del evento."""

    def test_numbers(self):
        s = self.session()
        self.assertIsNone(s.status()["last_age"])
        for _ in range(3):
            self.cam.take()
        self.look(s)
        st = s.status()
        self.assertEqual((st["photos"], st[L.QUEUED], st["to_review"]), (3, 3, 0))
        self.assertLess(st["last_age"], 60)
        self.run_all(s)
        s.decide("DSC00001.ARW", keep=True)
        s.decide("DSC00002.ARW", fav=True)                      # favorita no es revisada
        st = s.status()
        self.assertEqual((st[L.DONE], st["to_review"], st["favourites"]), (3, 2, 1))
        s.min_free = 0
        s._free = 10 * 2 ** 30
        self.assertGreater(s.status()["room_for"], 1000)
        s.min_free = 10 * 2 ** 30
        self.assertEqual(s.status()["room_for"], 0)

    def test_one_alert_the_worst_with_code_and_data(self):
        s = self.session(give_up=1)
        s.pause()
        self.assertEqual((s.alert()["kind"], s.alert()["data"]), ("paused", {"waiting": 0}))
        bad = self.cam.shoot(jpg_file=False)
        C.write(self.cam.paths(bad)[0], bad["raw"], stop_at=0.5)
        self.look(s, 4)
        a = s.alert()
        self.assertEqual((a["kind"], a["data"]["file"]), ("damaged", "DSC00001.ARW"))
        s.min_free = 1000
        with mock.patch.object(L.shutil, "disk_usage", return_value=Disk(1, 1, 10)):
            self.look(s)
            a = s.alert()
            self.assertEqual((a["kind"], a["data"]), ("disk", {"free": 10, "need": 1000}))
            s.ack(a["id"])
            self.assertEqual(s.alert()["kind"], "disk")         # verlo no lo arregla
        self.look(s)
        self.assertEqual(s.alert()["kind"], "damaged")
        s.ack(s.alert()["id"])
        self.assertEqual(s.alert()["kind"], "paused")
        s.resume()
        self.assertIsNone(s.alert())

    def test_undo(self):
        s = self.session()
        self.cam.take()
        self.cam.take(dark=0.0)
        self.run_all(s)
        k, black = "DSC00001.ARW", "DSC00002.ARW"
        best, sig = s.photos[k].best, s.rec[k]["sig"]
        s.decide(k, fav=True)
        s.decide(k, keep=False)
        s.decide(k, crop=(0, 0, 0.5, 1))
        s.decide(black, keep=True)
        self.run_all(s)
        self.assertEqual(s.undo(), black)
        self.assertEqual((s.photos[black].keep, s.photos[black].reviewed), (False, False))
        self.assertEqual(s.undo(), k)
        self.assertNotIn(E.CUSTOM_CROP, s.photos[k].crops)
        self.assertFalse(s.photos[k].keep)
        self.assertEqual(s.undo(), k)
        self.assertTrue(s.photos[k].keep and s.photos[k].fav and not s.photos[k].reviewed)
        self.assertEqual(s.undo(), k)
        self.assertFalse(s.photos[k].fav)
        self.assertEqual((s.undo(), s.can_undo()), (None, False))
        with open(os.path.join(s.wd, "revision.json"), encoding="utf-8") as f:
            self.assertEqual(set(json.load(f)), {"_meta"})
        self.run_all(s)
        self.assertEqual((s.photos[k].best, s.rec[k]["sig"]), (best, sig))

    def test_undo_does_not_step_on_events(self):
        s = self.session()
        self.cam.take(jpg_file=False)
        self.run_all(s)
        s.decide("DSC00001.ARW", keep=False)
        ph = s.photos["DSC00001.ARW"]
        ph.keep, ph.reason, ph.look = True, "", "Natural"
        E.save_review([ph], s.wd)                               # decidido después en la revisión
        self.assertIsNone(s.undo())
        self.assertTrue(s.photos["DSC00001.ARW"].keep)

    def test_undo_after_the_raw_arrives(self):
        s = self.session()
        shot = self.cam.shoot()
        raw, jpg = self.cam.paths(shot)
        C.write(jpg, shot["jpg"])
        self.run_all(s)
        s.decide("DSC00001.JPG", keep=False)
        C.write(raw, shot["raw"])
        self.run_all(s)
        self.assertFalse(s.photos["DSC00001.ARW"].keep)
        self.assertEqual(s.undo(), "DSC00001.ARW")
        self.assertTrue(s.photos["DSC00001.ARW"].keep)

    def test_wall(self):
        s = self.session()
        for _ in range(4):
            self.cam.take(jpg_file=False)
        self.run_all(s)
        s.decide("DSC00001.ARW", keep=True)
        s.decide("DSC00002.ARW", fav=True)
        s.decide("DSC00003.ARW", keep=False)
        names = {w: [p["name"][-1] for p in s.wall(w)] for w in ("kept", "fav", "all")}
        self.assertEqual(names, {"kept": ["1", "2"], "fav": ["2"], "all": ["1", "2", "4"]})
        self.assertTrue(all(os.path.exists(p["path"]) for p in s.wall("all")))
        s.proposals["DSC00004.ARW"] = "Ojos cerrados"                      # propuesta sin decidir: ni con «todas»
        s.wall_hide("DSC00001.ARW")
        self.assertEqual([p["name"][-1] for p in s.wall("all")], ["2"])
        self.assertTrue(s.photos["DSC00001.ARW"].keep)                      # quitarla de la sala no es descartarla
        s.decide("DSC00004.ARW", keep=True)
        s.wall_hide("DSC00001.ARW", False)
        self.assertEqual(([p["name"][-1] for p in s.wall()], s.wall_hidden()), (["1", "2", "4"], []))

    def test_closed_eyes_are_proposed(self):
        s = self.session()
        self.cam.take(jpg_file=False)
        self.run_all(s)
        ph = s.photos["DSC00001.ARW"]
        ph.eyes_open = 0.0
        s._propose(ph)
        self.assertTrue(ph.keep)
        self.assertEqual(s.listing()[0]["proposal_code"], "eyes")

    def test_a_hundred_photos_do_not_flood_the_window(self):
        calls = []
        s = self.session(on_change=lambda: calls.append(1))
        for _ in range(100):
            s._touch()
            s._tell()
        self.assertEqual(len(calls), 1)
        self.clock.t += 1
        s._tell()                                               # el último cambio también llega
        self.assertEqual(len(calls), 2)


class Queue(Base):
    def test_newest_first_without_forgetting_the_oldest(self):
        s = self.session()
        for _ in range(8):
            self.cam.take(jpg_file=False)
            self.look(s)
        done = []
        real = s._do
        s._do = lambda key, *a: (done.append(int(key[5:8])), real(key, *a))
        while s.work_one():
            pass
        self.assertEqual(done[:4], [8, 7, 6, 1])

    def test_pause_cancel_retry_and_first(self):
        s = self.session()
        for _ in range(4):
            self.cam.take(jpg_file=False)
        s.pause()
        self.look(s)
        self.assertFalse(s.work_one())
        self.assertEqual(s.status()[L.QUEUED], 4)
        s.resume()
        s.first("DSC00002.ARW")
        self.assertTrue(s.work_one())
        self.assertEqual(self.out(s), ["DSC00002.jpg"])
        self.assertEqual(s.cancel_pending(), 3)
        self.assertFalse(s.work_one())
        s.close()
        s = self.session()
        self.look(s)
        self.assertEqual(s.status()[L.SKIPPED], 3)
        self.assertEqual(s.retry(), 3)
        self.run_all(s)
        self.assertEqual(len(self.out(s)), 4)

    def test_one_that_fails_does_not_stop_the_rest(self):
        s = self.session()
        for _ in range(3):
            self.cam.take(jpg_file=False)
        real = D.develop

        def dev(ph, *a, **k):
            if ph.name == "DSC00002":
                raise ValueError("raro")
            return real(ph, *a, **k)
        with mock.patch.object(D, "develop", dev):
            self.run_all(s)
        self.assertEqual(self.states(s)["DSC00002.ARW"], L.FAILED)
        self.assertEqual(self.out(s), ["DSC00001.jpg", "DSC00003.jpg"])
        self.assertEqual(s.retry(), 1)
        self.run_all(s)
        self.assertEqual(len(self.out(s)), 3)

    def test_unreadable_raw_is_set_aside(self):
        s = self.session()
        self.cam.take(jpg_file=False)
        with mock.patch.object(E, "load_linear", side_effect=RuntimeError("no se lee")):
            self.run_all(s)
        self.assertEqual(self.states(s)["DSC00001.ARW"], L.ASIDE)
        self.assertEqual(s.rec["DSC00001.ARW"]["reason"], L.UNREADABLE)
        s.close()
        s = self.session()
        self.look(s)
        self.assertEqual(self.states(s)["DSC00001.ARW"], L.ASIDE)
        self.assertEqual(s.retry(["DSC00001.ARW"]), 1)
        self.run_all(s)
        self.assertEqual(self.states(s)["DSC00001.ARW"], L.DONE)


class Trouble(Base):
    def test_low_disk_waits_and_goes_on_by_itself(self):
        s = self.session(min_free=1000)
        self.cam.take(jpg_file=False)
        with mock.patch.object(L.shutil, "disk_usage", return_value=Disk(1, 1, 10)):
            self.run_all(s)
            self.assertEqual(self.out(s), [])
            self.assertEqual(s.alert()["kind"], "disk")
            s.decide("DSC00001.ARW", fav=True)                  # decidir sigue funcionando
        self.run_all(s)
        self.assertEqual(self.out(s), ["DSC00001.jpg"])
        self.assertIsNone(s.alert())
        self.assertEqual(s.hold, "")

    def test_disk_full_in_the_middle_of_writing(self):
        s = self.session()
        self.cam.take(jpg_file=False)
        with mock.patch.object(D, "save", side_effect=OSError(28, "No space left on device")):
            self.look(s)
            s.work_one()
        self.assertTrue(s.hold)
        self.assertEqual(self.states(s)["DSC00001.ARW"], L.QUEUED)
        self.run_all(s)
        self.assertEqual(self.out(s), ["DSC00001.jpg"])

    def test_folder_goes_away_and_comes_back(self):
        s = self.session(out_dir=os.path.join(self.root, "salida"))
        for _ in range(2):
            self.cam.take(jpg_file=False)
        self.look(s)
        s.work_one()
        away = self.folder + "-fuera"
        os.rename(self.folder, away)
        self.run_all(s)
        self.assertEqual(s.alert()["kind"], "folder_lost")
        self.assertEqual(len(self.out(s)), 1)
        os.rename(away, self.folder)
        self.run_all(s)
        self.assertEqual(len(self.out(s)), 2)
        self.assertIsNone(s.alert())
        self.assertEqual(s.status()["missing"], 0)

    def test_original_deleted_keeps_what_was_done(self):
        s = self.session()
        a, = self.cam.take(jpg_file=False)
        self.run_all(s)
        s.decide("DSC00001.ARW", fav=True)
        os.remove(a)
        self.look(s, 3)
        self.assertEqual(s.status()["missing"], 1)
        self.assertEqual(self.out(s), ["DSC00001.jpg"])
        self.assertTrue(s.rows["DSC00001.ARW"]["fav"])

    def test_only_one_window_per_folder(self):
        self.session()
        with self.assertRaises(ST.InUse):
            L.LiveSession(self.folder, st=settings()).open()


class Resume(Base):
    def test_reopening_does_not_repeat_anything(self):
        s = self.session()
        for _ in range(3):
            self.cam.take()
        self.run_all(s)
        s.close()
        with mock.patch.object(E, "analyze", side_effect=AssertionError), \
                mock.patch.object(D, "develop", side_effect=AssertionError):
            s = self.session()
            self.look(s)
            self.assertFalse(s.work_one())
        self.assertEqual(set(self.states(s).values()), {L.DONE})

    def test_power_cut_at_every_step(self):
        """Se corta en cada escritura del trabajo; al volver, las tres fotos salen y lo decidido sigue."""
        for _ in range(3):
            self.cam.take(jpg_file=False)

        class Cut(BaseException):
            pass

        real_replace, real_flush = os.replace, ST.Store.flush
        cut = 1
        while True:
            shutil.rmtree(os.path.join(self.folder, "Editadas"), True)
            s = self.session()
            self.look(s)
            s.decide("DSC00002.ARW", fav=True)
            n = [0]

            def tick():
                n[0] += 1
                if n[0] == cut:
                    raise Cut

            def rep(a, b):
                tick()
                real_replace(a, b)

            def flush(st):
                tick()
                real_flush(st)
            try:
                with mock.patch.object(os, "replace", rep), mock.patch.object(ST.Store, "flush", flush):
                    while s.work_one():
                        pass
                break
            except Cut:
                pass
            self.crash(s)
            s = self.session()
            self.run_all(s)
            self.assertEqual(self.out(s), [f"DSC0000{i}.jpg" for i in (1, 2, 3)], f"corte {cut}")
            self.assertEqual(set(self.states(s).values()), {L.DONE}, f"corte {cut}")
            self.assertTrue(s.photos["DSC00002.ARW"].fav)
            s.close()
            self.open_ones.remove(s)
            cut += 1
        self.assertGreater(cut, 9)

    def test_zeroed_files_after_a_power_cut_are_done_again(self):
        s = self.session()
        for _ in range(3):
            self.cam.take(jpg_file=False)
        self.run_all(s)
        s.close()
        for p in (os.path.join(s.dir, "DSC00001.jpg"), os.path.join(s.wd, "DSC00002.ARW.thumb.jpg")):
            n = os.path.getsize(p)
            with open(p, "wb") as f:
                f.write(b"\0" * n)
        s = self.session()
        self.assertEqual(s.status()[L.QUEUED], 2)
        self.run_all(s)
        self.assertTrue(I.good_jpeg(os.path.join(s.dir, "DSC00001.jpg")))
        self.assertTrue(L._whole_jpeg(s.photos["DSC00002.ARW"].thumb))

    def test_a_folder_already_analysed_in_events_is_not_analysed_again(self):
        self.cam.take(jpg_file=False)
        st = settings(cache_dir=os.path.join(self.folder, "Editadas", ".phootflow", "previas"))
        phs = E.list_photos(self.folder)
        E.analyze_many(phs, st, 1)
        E.save_session(phs, st, os.path.dirname(st.cache_dir))
        with mock.patch.object(E, "analyze", side_effect=AssertionError):
            s = self.session()
            self.run_all(s)
        self.assertEqual(self.out(s), ["DSC00001.jpg"])

    def test_other_style_redoes_everything_and_keeps_decisions(self):
        s = self.session()
        for _ in range(2):
            self.cam.take(jpg_file=False)
        self.run_all(s)
        s.decide("DSC00001.ARW", fav=True)
        sig = s.rec["DSC00001.ARW"]["sig"]
        s.set_settings(dataclasses.replace(settings(), style_name="Boda", style=dict(S.PRESETS["Boda"])))
        self.run_all(s)
        self.assertNotEqual(s.rec["DSC00001.ARW"]["sig"], sig)
        self.assertTrue(s.photos["DSC00001.ARW"].fav)


class Threads(Base):
    def test_burst_with_threads(self):
        changes = []
        s = L.LiveSession(self.folder, st=settings(), long_side=200, workers=2, poll=0.05, settle=0.1, min_free=0,
                          on_change=lambda: changes.append(1)).open()
        self.open_ones.append(s)
        s.start()
        for _ in range(12):
            self.cam.save(self.cam.shoot(), chunks=3)
        t0 = time.monotonic()
        while time.monotonic() - t0 < 60 and not (len(self.out(s)) == 12 and s.idle()):
            time.sleep(0.05)
        s.close()
        self.assertEqual(len(self.out(s)), 12)
        self.assertTrue(changes)
        self.assertEqual([k for k in self.kinds(s) if k in ("internal", "failed")], [])


if __name__ == "__main__":
    unittest.main()
