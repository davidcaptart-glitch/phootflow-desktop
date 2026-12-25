"""PhootFlow en directo: «Con tu nube» (`live/cloud.py`), con un Drive de mentira. Fotos sintéticas; nada sale a internet."""
import tests._qt_env  # noqa: F401
import io
import os
import time
import unittest
from unittest import mock

import numpy as np
from PIL import Image

import event_presets as EP
from collab import exposure
from collab.transport import drive as LD
from live import cloud as N
from tests import test_live_session as TS
from tests.fake_drive import FakeDrive


class Base(TS.Base):
    def setUp(self):
        super().setUp()
        self.cfg = os.path.join(self.root, "cfg")
        os.makedirs(self.cfg)
        self.d = FakeDrive()
        self.s = self.session()

    def shoot(self, n=1, keep=True):
        old = set(self.s.photos)
        for _ in range(n):
            self.cam.take(jpg_file=False)
        self.run_all(self.s)
        new = sorted(set(self.s.photos) - old)
        for k in new if keep else ():
            self.s.decide(k, keep=True)
        return new

    def cloud(self, sync=True, **kw):
        c = N.Cloud(self.cfg, self.s, drive=self.d)
        c.open(kw.pop("title", "Boda de prueba"), **dict(dict(studio="Estudio Luz"), **kw))
        if sync:
            c.sync()
            self.assertEqual((c.offline, c.error, c.full), (False, "", False), c.detail)
        return c

    def again(self, c):
        c._checked = c._asked = -1e9
        c.sync()

    def image(self, name):
        fid = next(i for i, f in self.d.files.items() if f["name"] == name and not f.get("trashed"))
        with Image.open(io.BytesIO(self.d.data[fid])) as im:
            return im.size, dict(im.getexif()), np.asarray(im.convert("RGB")).astype(float)

    def rec(self):
        ln = LD.Links.for_cfg(self.cfg)
        try:
            return ln.find(N.ORIGIN, os.path.normcase(os.path.abspath(self.s.out)))
        finally:
            ln.close()


class Publish(Base):
    def test_only_what_you_keep_in_one_shared_folder(self):
        a, b, _c = self.shoot(3, keep=False)
        self.s.decide(a, keep=True)
        self.s.decide(b, keep=False)
        c = self.cloud()
        self.assertEqual(self.d.sees(), ["DSC00001.jpg"])
        self.assertIn(c._get("folder"), c.link())
        names = [self.d.files[c._get("folder")]["name"]]
        up = self.d.files[c._get("folder")]["parents"][0]
        names.append(self.d.files[up]["name"])
        self.assertEqual(names, ["Boda de prueba", "Invitados"])
        self.assertFalse(self.d.perms.get(up))                  # solo se comparte la del evento
        self.assertEqual(self.image("DSC00001.jpg")[1], {})     # sin metadatos
        st = c.state()
        self.assertEqual((st["uploaded"], st["waiting"], st["left"]), (1, 0, 30))
        self.assertEqual(self.rec()["role"], "reader")
        n = len(self.d.calls)
        self.assertFalse(c.sync())
        self.assertEqual(len([x for x in self.d.calls[n:] if x[0] == "upload"]), 0)
        self.assertFalse(os.path.exists(c.tmp))

    def test_favourites_only(self):
        a, _b = self.shoot(2)
        self.s.decide(a, fav=True)
        self.cloud(which=N.FAV)
        self.assertEqual(self.d.sees(), ["DSC00001.jpg"])

    def test_another_event_with_the_same_name_is_not_mixed(self):
        other = self.d.ensure_folder("Boda de prueba", self.d.ensure_folder("Invitados", self.d.ensure_folder("PhootFlow", "root")))
        self.d._new("de otra boda.jpg", other, "image/jpeg", b"x")
        c = self.cloud()
        self.assertNotEqual(c._get("folder"), other)
        self.assertEqual(self.d.files[c._get("folder")]["name"], "Boda de prueba (2)")

    def test_needs_a_name_to_sign(self):
        c = N.Cloud(self.cfg, self.s, drive=self.d)
        for kw in (dict(title=" "), dict(title="Boda", studio="")):
            with self.assertRaises(N.Trouble):
                c.open(**kw)
        c.open("Boda", mark=N.CLEAN)
        self.assertTrue(c.is_open())

    def test_not_connected(self):
        self.shoot()
        c = N.Cloud(self.cfg, self.s)
        c.open("Boda", studio="Yo")
        c.sync()
        self.assertEqual(c.state()["error"], "auth")


class Remove(Base):
    """Quitar una foto: que deje de verse de verdad."""

    def test_trash_alone_would_still_be_visible(self):
        self.shoot()
        self.cloud()
        fid = next(i for i, f in self.d.files.items() if f["name"] == "DSC00001.jpg")
        self.d.trash(fid)
        self.assertEqual(self.d.sees(), ["DSC00001.jpg"])

    def test_it_is_taken_out_checked_and_then_trashed(self):
        a, b = self.shoot(2)
        c = self.cloud()
        self.s.decide(a, keep=False)
        c.sync()
        self.assertEqual(self.d.sees(), ["DSC00002.jpg"])
        self.assertTrue(next(f for f in self.d.files.values() if f["name"] == "DSC00001.jpg")["trashed"])
        c.hide([b])
        c.sync()
        self.assertEqual((self.d.sees(), c.state()["uploaded"], c.state()["stuck"]), ([], 0, {}))
        c.hide([b], False)
        c.sync()
        self.assertEqual(self.d.sees(), ["DSC00002.jpg"])

    def test_if_drive_still_shows_it_we_say_so_and_retry(self):
        a, = self.shoot()
        c = self.cloud()
        with mock.patch.object(self.d, "move", lambda *x, **k: {}):         # Drive dice que sí, pero no la mueve
            c.hide([a])
            c.sync()
            self.assertIn(a, c.state()["stuck"])
            self.assertEqual(c.listing()[0]["state"], "stuck")
            self.assertFalse(any(f.get("trashed") for f in self.d.files.values()))
        c.sync()
        self.assertEqual((self.d.sees(), c.state()["stuck"]), ([], {}))

    def test_cut_between_moving_and_checking(self):
        a, = self.shoot()
        c = self.cloud()
        real = self.d.move

        def move(*x, **k):
            real(*x, **k)
            self.d.offline = True
        with mock.patch.object(self.d, "move", move):
            c.hide([a])
            c.sync()
        self.assertTrue(c.offline)
        self.d.offline = False
        c.sync()
        self.assertEqual((self.d.sees(), c.state()["stuck"], c.state()["uploaded"]), ([], {}, 0))

    def test_a_no_after_uploading(self):
        a, b = self.shoot(2)
        c = self.cloud()
        from library import catalog as C
        cat = C.Catalog.for_sharing(self.cfg)
        x = cat.add_asset(self.s.photos[a].path, module="events")
        cat.update_asset(x["id"], perms={"share": False})
        cat.close()
        self.assertEqual([f["name"] for f in exposure.scan(self.cfg)], [os.path.basename(self.s.photos[a].path)])
        self.again(c)
        self.assertEqual(self.d.sees(), ["DSC00002.jpg"])
        self.assertIn(a, c.state()["blocked"])
        self.assertEqual(exposure.scan(self.cfg), [])

    def test_the_private_folder_must_be_private(self):
        a, = self.shoot()
        c = self.cloud()
        from collab.transport import module_share as MS
        self.d.share_link(self.d.ensure_folder(MS.RETIRED, "root"))
        c.hide([a])
        c.sync()
        self.assertEqual(c.state()["error"], "box")
        self.assertFalse(any(f.get("trashed") for f in self.d.files.values()))


class Presets(Base):
    """El preset de los invitados sustituye al de la sesión; nunca los dos."""

    def setUp(self):
        super().setUp()
        self.lib = EP.Library(self.cfg)
        self.warm = self.lib.get("look:Dorado").look(80)

    def tone(self, name="DSC00001.jpg"):
        return self.image(name)[2].mean((0, 1))

    def expected(self, look):
        import copy
        import dataclasses
        from live import develop as D
        ph = copy.copy(self.s.photos["DSC00001.ARW"])
        ph.look = look
        return D.develop(ph, dataclasses.replace(self.s.st), self.folder, 2048).mean((0, 1)) * 255

    def test_as_the_session_leaves_them(self):
        self.shoot()
        with mock.patch.object(N.Cloud, "_redevelop", side_effect=AssertionError):
            self.cloud(mark=N.CLEAN)
        with Image.open(os.path.join(self.s.dir, "DSC00001.jpg")) as im:
            np.testing.assert_allclose(self.tone(), np.asarray(im).astype(float).mean((0, 1)), atol=1)

    def test_it_replaces_the_session_preset(self):
        self.s.close()
        self.open_ones.remove(self.s)
        self.s = self.session(st=TS.settings(look=self.warm))
        self.shoot()
        with mock.patch.object(N.Cloud, "_redevelop", side_effect=AssertionError):
            c = self.cloud(look=self.warm, mark=N.CLEAN)        # el mismo que ya llevan: no se vuelve a poner
        with Image.open(os.path.join(self.s.dir, "DSC00001.jpg")) as im:
            np.testing.assert_allclose(self.tone(), np.asarray(im).astype(float).mean((0, 1)), atol=1)
        blue = self.lib.get("look:Noche azul").look(80)
        c.configure(look=blue)
        c.sync()
        self.assertEqual((c.error, len(c.failed)), ("", 0))
        np.testing.assert_allclose(self.tone(), self.expected(blue), atol=1.5)
        self.assertGreater(abs(self.expected(blue) - self.expected(self.warm)).max(), 4)
        self.assertEqual(self.d.sees(), ["DSC00001.jpg"])       # la misma foto, no otra

    def test_what_you_did_by_hand_stays(self):
        a, = self.shoot()
        self.s.photos[a].look = "Noche azul"
        with mock.patch.object(N.Cloud, "_redevelop", side_effect=AssertionError):
            c = self.cloud(look=self.warm)
        self.assertEqual(c.state()["failed"], {})
        self.s.photos[a].look = ""
        with mock.patch("live.develop.retouched", return_value=True):
            self.assertFalse(c._again(self.s.photos[a]))

    def test_the_preset_survives_being_deleted(self):
        self.shoot()
        c = self.cloud(look=self.warm, sync=False)
        with mock.patch.dict(EP._SPECS, clear=True):
            c2 = N.Cloud(self.cfg, self.s, drive=self.d)
            c2.sync()
            self.assertEqual((c2.error, c2.state()["failed"], c2.state()["uploaded"]), ("", {}, 1))
        self.assertTrue(c.is_open())


class Queue(Base):
    def test_offline_waits_and_goes_on_alone(self):
        self.shoot(2)
        self.d.offline = True
        c = self.cloud(sync=False)
        c.sync()
        self.assertTrue(c.offline)
        self.assertEqual((c.link(), c.state()["waiting"]), ("", 2))
        self.d.offline = False
        c.sync()
        self.assertEqual((c.state()["uploaded"], c.offline), (2, False))

    def test_a_cut_does_not_repeat_it(self):
        self.shoot()
        self.d.cut_after_upload = True
        c = self.cloud(sync=False)
        c.sync()
        self.assertTrue(c.offline)
        N.Cloud(self.cfg, self.s, drive=self.d).sync()          # se cerró y se abrió otra vez
        self.assertEqual(self.d.sees(), ["DSC00001.jpg"])
        self.assertEqual(c.state()["uploaded"], 1)

    def test_cut_while_uploading_and_then_removed(self):
        a, = self.shoot()
        self.d.cut_after_upload = True
        c = self.cloud(sync=False)
        c.sync()
        c.hide([a])
        c.sync()
        self.assertEqual(self.d.sees(), [])

    def test_permission_gone(self):
        self.shoot()
        c = self.cloud()
        self.shoot()
        self.d.dead = True
        self.again(c)
        self.assertEqual((c.state()["error"], c.state()["waiting"]), ("auth", 1))
        self.assertTrue(c.link())                               # la carpeta sigue abierta
        self.d.dead = False
        c.retry()
        c.sync()
        self.assertEqual(c.state()["uploaded"], 2)

    def test_it_does_not_fit(self):
        self.shoot()
        c = self.cloud()
        self.shoot(2)
        self.d.used = self.d.limit - N.RESERVE
        c._asked = -1e9
        with mock.patch.object(c, "_copy", side_effect=AssertionError):     # ni siquiera se prepara
            c.sync()
        st = c.state()
        self.assertEqual((st["full"], st["uploaded"], st["waiting"], st["error"]), (True, 1, 2, ""))
        self.assertGreater(st["space"]["missing"], 0)
        c.smaller()
        self.assertEqual(c.state()["px"], N.SMALL)
        self.d.used = 0
        c.retry()
        c.sync()
        self.assertEqual((c.state()["full"], c.state()["uploaded"]), (False, 3))
        self.assertEqual(len([x for x in self.d.calls if x[0] == "update_content"]), 0)   # la ya subida no se repite

    def test_space_before_opening(self):
        c = N.Cloud(self.cfg, self.s, drive=self.d)
        r = c.space()
        self.assertEqual((r["photos"], r["need"], r["fits"], r["free"]), (1000, 900_000_000, True, 7 * 10 ** 9))
        self.assertTrue(N.room({"usage": "5"}, 10 ** 12)["fits"])           # cuenta sin límite

    def test_pause_stops_uploads_but_not_removals(self):
        a, = self.shoot()
        c = self.cloud()
        c.pause()
        self.shoot()
        c.hide([a])
        c.sync()
        self.assertEqual(self.d.sees(), [])
        c.pause(False)
        c.sync()
        self.assertEqual(self.d.sees(), ["DSC00002.jpg"])

    def test_deleted_by_hand_in_drive(self):
        self.shoot()
        c = self.cloud()
        self.d.trash(c._get("folder"))
        self.again(c)
        self.assertEqual(c.state()["error"], "folder")

    def test_removed_while_it_was_being_prepared(self):
        a, = self.shoot()
        c = self.cloud(sync=False)
        real = c._copy

        def copy(k, w):
            p = real(k, w)
            self.s.decide(a, keep=False)
            return p
        with mock.patch.object(c, "_copy", copy):
            c.sync()
        self.assertEqual(self.d.sees(), [])

    def test_threaded(self):
        self.shoot()
        c = self.cloud(sync=False)
        c.start()
        t = time.time()
        while not c.state()["uploaded"] and time.time() - t < 20:
            time.sleep(.05)
        c.stop()
        self.assertEqual(self.d.sees(), ["DSC00001.jpg"])


class Until(Base):
    def test_extend_and_expire(self):
        self.shoot()
        c = self.cloud(days=7)
        self.assertEqual(c.state()["left"], 7)
        c.extend(30)
        self.assertEqual(c.state()["left"], 37)
        self.assertAlmostEqual(self.rec()["expires"], c.state()["until"], places=0)
        ln = LD.Links.for_cfg(self.cfg)
        ln.extend(self.rec()["id"], time.time() - 5)            # desde «Enlaces compartidos»
        ln.close()
        c.sync()
        self.assertEqual((c.is_open(), c.state()["why"], c.link(), self.d.sees()), (False, "caducado", "", []))
        self.assertFalse(any(f.get("trashed") for f in self.d.files.values()))          # las fotos siguen en su Drive

    def test_expires_when_phootflow_opens(self):
        self.shoot()
        c = self.cloud(days=7)
        self.assertEqual(LD.enforce_expiry(self.cfg, self.d, now=time.time() + 8 * 86400), 1)
        self.assertEqual(self.d.sees(), [])
        c.sync()
        self.assertFalse(c.is_open())

    def test_no_expiry_from_the_links_screen(self):
        self.shoot()
        c = self.cloud()
        ln = LD.Links.for_cfg(self.cfg)
        ln.extend(self.rec()["id"], None)
        ln.close()
        c.sync()
        self.assertTrue(c.is_open())
        self.assertIsNone(c.state()["until"])

    def test_remove_access_offline_stays_pending(self):
        self.shoot()
        c = self.cloud()
        self.d.offline = True
        c.close()
        c.sync()
        self.assertTrue(c.state()["closing"] and c.offline)
        self.assertEqual((c.link(), LD.status(self.rec())["state"]), ("", "pending"))
        self.assertEqual(self.d.sees(), ["DSC00001.jpg"])
        self.d.offline = False
        c.sync()
        self.assertEqual((c.is_open(), self.d.sees(), LD.status(self.rec())["state"]), (False, [], "revoked"))

    def test_still_open_through_a_folder_above(self):
        self.shoot()
        c = self.cloud()
        self.d.share_link(self.d.files[c._get("folder")]["parents"][0])
        c.close()
        c.sync()
        self.assertEqual((c.state()["error"], c.state()["closing"]), ("shared", True))
        self.assertEqual(LD.status(self.rec())["state"], "pending")

    def test_open_again_has_another_link(self):
        self.shoot()
        c = self.cloud()
        old = c.link()
        c.close()
        c.sync()
        c.open("Boda de prueba", studio="Estudio Luz")
        c.sync()
        self.assertNotIn(c.link(), ("", old))
        self.assertEqual(self.d.sees(), ["DSC00001.jpg"])
        self.assertEqual(c.state()["left"], 30)


if __name__ == "__main__":
    unittest.main()
