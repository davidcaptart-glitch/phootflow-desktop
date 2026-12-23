"""NIGHTLIFE: descarte nocturno, entrega por destinatario y retirada. Imágenes sintéticas y Drive simulado."""
import datetime as dt
import json
import os
import shutil
import tempfile
import unittest

import tests._qt_env  # noqa: F401
from tests.test_portrait_delivery import LinkDrive

import cv2
import numpy as np
from PIL import Image

import nightlife.cull as NC
import nightlife.delivery as ND
import nightlife.model as NM
import nightlife.photos as NP
import nightlife.privacy as NV

RNG = np.random.default_rng(3)


def blobs(w=360, h=240):
    """Una escena nocturna: fondo negro y unas luces."""
    a = np.full((h, w), 12, np.float32)
    for x, y, r in ((60, 60, 9), (180, 90, 14), (290, 50, 7), (120, 170, 11), (250, 180, 16)):
        cv2.circle(a, (x, y), r, 235, -1)
    return a + RNG.normal(0, 2, a.shape)


def drag(a, n=45):
    k = np.zeros((n, n), np.float32)
    k[n // 2] = 1 / n
    return cv2.filter2D(a, -1, k)


def row(name, when, **kw):
    d = {"when": when.isoformat(), "sharp": 0.05, "face_sharp": 0.0, "clipped": 0.01, "ev_raw": 1.0, "eyes_open": 1.0,
         "dhash": int(RNG.integers(1, 2 ** 62)), "faces": 0, "face_boxes": [], "objects": [], "meta": {"make": "Sony", "model": "A7"}}
    d.update(kw)
    return {"data": d}


class Night(unittest.TestCase):
    """Una noche con una sesión ya analizada por Events. `add` pone una foto con su miniatura."""

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.cfg = os.path.join(self.dir, "cfg")
        self.folder = os.path.join(self.dir, "sesion")
        self.work = os.path.join(self.folder, "Editadas", ".phootflow")
        os.makedirs(self.work)
        self.rows, self.rev = {}, {}
        self.t0 = dt.datetime(2026, 11, 15, 0, 10)
        d = self.doc = NM.new_event("Neón", "club", "2026-11-14")
        d["venue"]["name"], d["promoter"], d["photographers"] = "Sala Prisma", "Lunar Events", ["Ana Foto"]
        self.vera = NM.add_artist(d, "Vera Lux", "dj", "00:00", "01:30")
        self.nico = NM.add_artist(d, "Nico Sanz", "dj", "01:30", "03:00")

    def add(self, name, img=None, minutes=0, fav=False, size=None, **kw):
        a = np.clip(blobs() if img is None else img, 0, 255).astype(np.uint8)
        Image.fromarray(a).convert("RGB").resize(size or (a.shape[1], a.shape[0])).save(os.path.join(self.folder, name))
        cv2.imencode(".jpg", a)[1].tofile(os.path.join(self.work, name + ".thumb.jpg"))
        self.rows[name] = row(name, self.t0 + dt.timedelta(minutes=minutes), **kw)
        if fav:
            self.rev[name] = {"fav": True}

    def ready(self):
        with open(os.path.join(self.work, "analisis.json"), "w", encoding="utf-8") as f:
            json.dump(self.rows, f)
        if self.rev:
            with open(os.path.join(self.work, "revision.json"), "w", encoding="utf-8") as f:
                json.dump(self.rev, f)
        if not self.doc["sessions"]:
            NM.link_session(self.doc, self.folder)
        self.photos = NP.collect(self.doc)
        self.by = {p["name"]: p for p in self.photos}
        return self.photos

    def review(self):
        with open(os.path.join(self.work, "revision.json"), encoding="utf-8") as f:
            return json.load(f)


class CullTest(Night):
    def setUp(self):
        super().setUp()
        for i in range(12):
            self.add(f"ok{i:02d}.jpg", minutes=i, faces=1, face_sharp=0.05)
        soft = cv2.GaussianBlur(blobs(), (0, 0), 14)
        self.add("arrastre.jpg", drag(blobs()), 20, sharp=0.002, faces=1, face_sharp=0.004,
                 meta={"exposure": ["1/8"]})
        self.add("borrosa.jpg", soft, 21, sharp=0.002, meta={"exposure": ["1/200"]})
        self.add("pulso.jpg", drag(blobs()), 22, sharp=0.002, meta={"exposure": ["1/200"]})
        self.add("flash.jpg", None, 23, clipped=0.4, faces=2, face_sharp=0.05)
        self.add("blanca.jpg", np.full((240, 360), 252.0), 24, clipped=0.95)
        self.add("silueta.jpg", None, 25, ev_raw=8.5)
        self.add("negra.jpg", np.full((240, 360), 6.0) + RNG.normal(0, 2, (240, 360)), 26, ev_raw=9.0)
        self.add("ojos.jpg", None, 27, faces=1, face_sharp=0.05, eyes_open=0.1)
        self.ready()

    def run_it(self, **st):
        return NC.propose(self.photos, NC.measure(self.photos), dict(self.doc["cull"], **st))

    def test_night_on_purpose_stays_and_empty_goes(self):
        res = {k.split("/")[1]: r for k, r in self.run_it().items()}
        self.assertEqual({n: (r["state"], r["code"]) for n, r in res.items() if not n.startswith("ok")}, {
            "arrastre.jpg": ("why", "motion"), "borrosa.jpg": ("out", "soft"), "pulso.jpg": ("doubt", "motion"),
            "flash.jpg": ("why", "flash"), "blanca.jpg": ("out", "burnt"), "silueta.jpg": ("why", "dark"),
            "negra.jpg": ("out", "black"), "ojos.jpg": ("out", "eyes")})
        self.assertTrue(all(r["state"] == "stay" for n, r in res.items() if n.startswith("ok")))
        self.assertEqual(res["arrastre.jpg"]["events"], "Desenfocada o movida")
        s = NC.summary(self.run_it())
        self.assertEqual((s["total"], s["out"], s["doubt"], s["stay"]), (20, 4, 1, 16))

    def test_kinds_and_switches(self):
        g = lambda r, n: r[self.by[n]["key"]]  # noqa: E731
        self.assertEqual(g(self.run_it(kind="press"), "arrastre.jpg")["state"], "out")
        self.assertEqual(g(self.run_it(kind="concert"), "ojos.jpg")["state"], "doubt")
        self.assertEqual(g(self.run_it(flash=False), "flash.jpg")["state"], "out")
        self.assertEqual(g(self.run_it(dark=False), "silueta.jpg")["state"], "out")

    def test_burst_keeps_the_best_and_never_drops_a_dragged_one(self):
        for i, sh in enumerate((0.03, 0.09, 0.04)):
            self.add(f"raf{i}.jpg", minutes=40 + i / 200, sharp=sh, dhash=77)
        self.ready()
        res = self.run_it()
        self.assertEqual([res[self.by[f"raf{i}.jpg"]["key"]]["code"] for i in range(3)], ["burst", "", "burst"])

    def test_nothing_changes_until_accepted_and_hand_review_wins(self):
        self.rev = {"negra.jpg": {"keep": True, "reviewed": True, "reason": "", "look": "Vivo"}, "borrosa.jpg": {"look": "Mate"}}
        self.ready()
        res = self.run_it()
        self.assertEqual(res[self.by["negra.jpg"]["key"]]["state"], "hand")
        self.assertEqual(self.review(), self.rev)                       # mirar no escribe la revisión
        st = dict(self.doc["cull"], mine={self.by["blanca.jpg"]["key"]: True, self.by["ok01.jpg"]["key"]: False})
        res = NC.propose(self.photos, NC.measure(self.photos), st)
        NC.accept(NC.changes(self.photos, res))
        r = self.review()
        self.assertFalse(r["borrosa.jpg"]["keep"])
        self.assertEqual(r["borrosa.jpg"]["look"], "Mate")               # lo demás de la revisión, intacto
        self.assertTrue(r["arrastre.jpg"]["keep"] and r["arrastre.jpg"]["reviewed"])      # Events ya no la quita
        self.assertTrue(r["blanca.jpg"]["keep"])
        self.assertFalse(r["ok01.jpg"]["keep"])
        self.assertNotIn("ok02.jpg", r)                                  # lo que nadie discute sigue sin decidir
        self.assertEqual(r["negra.jpg"], self.rev["negra.jpg"])
        import engine as E
        phs = E.list_photos(self.folder)
        E.load_review(phs, self.work)
        self.assertEqual({p.name: p.keep for p in phs if p.name in ("borrosa", "arrastre")}, {"borrosa": False, "arrastre": True})
        self.assertTrue(NC.can_undo(self.doc["sessions"]))
        r["ojos.jpg"].update(keep=True)                                  # cambiada después en Events: se respeta
        with open(os.path.join(self.work, "revision.json"), "w", encoding="utf-8") as f:
            json.dump(r, f)
        NC.undo_accept(self.doc["sessions"])
        r = self.review()
        self.assertFalse(r["arrastre.jpg"]["reviewed"])
        self.assertEqual(r["borrosa.jpg"]["look"], "Mate")
        self.assertTrue(r["ojos.jpg"]["keep"] and r["ojos.jpg"]["reviewed"])
        self.assertTrue(all(os.path.isfile(p["path"]) for p in self.photos))


class Sent(Night):
    def setUp(self):
        super().setUp()
        self.add("a.jpg", minutes=0, fav=True, size=(1500, 1000))                                       # Vera, 00:10
        self.add("b.jpg", minutes=5, faces=2, face_boxes=[[0, 0, .2, .3, 0], [.4, 0, .6, .3, 0]])        # público de cerca
        self.add("c.jpg", minutes=100, fav=True, size=(1500, 1000))                                     # Nico, 01:50
        self.add("d.jpg", minutes=-120)                                                                 # antes de nadie
        self.add("e.jpg", minutes=6)
        self.rev["e.jpg"] = {"keep": False, "reviewed": True}
        self.ready()
        self.drive = LinkDrive()
        self.r = {x["id"]: x for x in ND.recipients(self.doc, self.photos)}
        self.v, self.n = self.r[self.vera["id"]], self.r[self.nico["id"]]

    def names(self, ps):
        return [p["name"] for p in ps]

    def mine(self, r):
        return ND.photos_for(self.doc, self.photos, r)

    def seen(self, who="cualquiera@example.com"):
        return sorted(self.drive.files[k]["name"] for k in self.drive.visible_to(who))

    def send(self, r, way="link", people=None):
        out = ND.publish(self.drive, self.cfg, self.doc, r, self.mine(r), way, people)
        ND.record_gallery(self.doc, out["entry"])
        return out


class DeliveryTest(Sent):
    def test_each_one_gets_theirs_by_the_hour(self):
        self.assertEqual([x["name"] for x in self.r.values()], ["Lunar Events", "Sala Prisma", "Vera Lux", "Nico Sanz"])
        self.assertEqual(self.v["note"], "Su actuación · 00:00 a 01:30")
        self.assertEqual(self.names(self.mine(self.v)), ["a.jpg", "b.jpg"])             # e está descartada
        self.assertEqual(self.names(self.mine(self.n)), ["c.jpg"])
        self.assertEqual(self.names(self.mine(self.r["promoter"])), ["a.jpg", "c.jpg"])
        self.assertEqual(self.names(self.mine(self.r["venue"])), ["d.jpg", "a.jpg", "c.jpg"])
        self.doc["date"] = "2025-11-14"
        self.assertIn("la hora de la cámara", NP.clock_note(self.doc, self.photos, NP.night(self.doc, self.photos)))

    def test_missing_end_uses_the_next_and_midday_starts_the_night(self):
        self.vera["end"] = ""
        self.assertEqual(NP.window(self.doc, self.vera), (1440, 1530))
        self.nico.update(start="23:00", end="")
        self.assertEqual(NP.window(self.doc, self.nico), (1380, 1440))

    def test_close_group_waits_for_you(self):
        p = ND.plan(self.cfg, self.doc, self.v, self.mine(self.v))
        self.assertEqual(self.names(p["doubt"]), ["b.jpg"])
        with self.assertRaises(ND.NotAllowed):
            self.send(self.v)
        self.assertEqual(self.drive.files.get("x"), None)
        ND.answer(self.doc, self.v["id"], [self.by["b.jpg"]["key"]], False)
        self.send(self.v)
        self.assertEqual([n for n in self.seen() if n.endswith(".jpg")], ["a.jpg"])
        self.assertIsNone(ND.shared_now(self.cfg, self.doc, self.n["id"]))

    def test_private_only_by_mail(self):
        self.doc["privacy"]["private"] = True
        with self.assertRaises(ND.NotAllowed):
            self.send(self.n)
        self.send(self.n, "mail", ND.people_from("nico@example.com", "Nico"))
        self.assertTrue([n for n in self.seen("nico@example.com") if n.endswith(".jpg")])
        self.assertEqual(self.seen(), [])
        res = ND.export(self.cfg, self.doc, self.n, self.mine(self.n), ["full"], faces=None)
        e = ND.record_delivery(self.doc, self.n, res)
        with self.assertRaises(ND.NotAllowed):
            ND.publish_delivery(self.drive, self.cfg, self.doc, self.n, e, self.photos)

    def test_minors_need_a_signature(self):
        k = self.by["c.jpg"]["key"]
        self.doc["privacy"]["minors"] = True
        self.assertIn("Hay menores", " ".join(ND.plan(self.cfg, self.doc, self.n, self.mine(self.n))["notes"]))
        NV.mark_minors(self.cfg, self.doc, [k], "")
        self.assertEqual(ND.plan(self.cfg, self.doc, self.n, self.mine(self.n))["ok"], [])
        NV.mark_minors(self.cfg, self.doc, [k], "Su madre")
        self.assertEqual(len(ND.plan(self.cfg, self.doc, self.n, self.mine(self.n))["ok"]), 1)

    def test_only_what_that_person_chose(self):
        pr = self.r["promoter"]
        self.send(pr)
        self.send(self.n)
        fid = next(k for k, f in self.drive.files.items() if f["name"] == "a.jpg")
        self.drive.say(fid, "Me encanta, esta sí")
        from collab.transport import drive_inbox as DI
        from workspaces import photo_delivery as FD
        DI.collect(self.drive, self.cfg)
        found = ND.answers(self.cfg, self.doc, "promoter")
        self.assertEqual(FD.confirm_chosen(self.cfg, found), 1)
        self.assertEqual(self.names(ND.scope_rows(self.cfg, self.doc, pr, self.mine(pr), "client")), ["a.jpg"])
        self.assertEqual(ND.scope_rows(self.cfg, self.doc, self.n, self.mine(self.n), "client"), [])

    def test_sizes_credit_and_never_over_another_file(self):
        pr = self.r["promoter"]
        res = ND.export(self.cfg, self.doc, pr, self.mine(pr), ["full", "instagram", "story", "press"], faces=None)
        self.assertEqual((len(res["files"]), res["errors"]), (8, []))
        size = {}
        for f in res["files"]:
            with Image.open(f["path"]) as im:
                size.setdefault(f["profile"], im.size)
                if f["profile"] == "press":
                    self.assertEqual(im.getexif()[0x013B], "Ana Foto")
                    self.assertIn(b"photoshop:Credit=\"Ana Foto\"", im.info["xmp"])
                else:
                    self.assertFalse(dict(im.getexif()))
        self.assertAlmostEqual(size["instagram"][0] / size["instagram"][1], 0.8, 2)
        self.assertAlmostEqual(size["story"][0] / size["story"][1], 9 / 16, 2)
        e = ND.record_delivery(self.doc, pr, res)
        with open(e["files"][0]["path"], "ab") as f:
            f.write(b"tocada")
        res = ND.export(self.cfg, self.doc, pr, self.mine(pr), ["full"], faces=None)
        self.assertTrue(any(f["path"].endswith("-2.jpg") for f in res["files"]))
        self.doc["photographers"] = []
        with self.assertRaises(ND.NotAllowed):
            ND.export(self.cfg, self.doc, pr, self.mine(pr), ["press"], faces=None)


class WithdrawTest(Sent):
    def setUp(self):
        super().setUp()
        ND.answer(self.doc, self.v["id"], [self.by["b.jpg"]["key"]], True)
        self.pr = self.r["promoter"]
        self.send(self.pr)
        self.send(self.v, "mail", ND.people_from("vera@example.com", "Vera"))
        self.entry = ND.record_delivery(self.doc, self.pr, ND.export(self.cfg, self.doc, self.pr, self.mine(self.pr),
                                                                     ["full", "web"], faces=None))
        self.gone = [self.by["a.jpg"]]

    def trash(self, paths):
        for p in paths:
            os.remove(p)

    def jpgs(self, who=""):
        """Lo que ve cualquiera con el enlace; con `who`, lo que ve solo esa persona, además."""
        out = {k for k in self.drive.visible_to(who or "cualquiera@example.com")}
        if who:
            out -= set(self.drive.visible_to("cualquiera@example.com"))
        return sorted(n for k in out if (n := self.drive.files[k]["name"]).endswith(".jpg"))

    def test_everywhere_at_once_and_it_stays_out(self):
        w = NV.where(self.cfg, self.doc, self.gone)
        self.assertEqual((len(w["links"]), w["copies"], w["other"]), (2, [("Lunar Events", 2)], []))
        self.assertEqual(self.jpgs(), ["a.jpg", "c.jpg"])
        res = NV.retire(self.cfg, self.doc, self.gone, "Persona de la chaqueta roja", self.drive, self.trash)
        self.assertEqual((len(res["links"]), res["done"], res["pending"], res["kept"]), (2, 2, [], []))
        self.assertEqual(self.jpgs(), ["c.jpg"])
        self.assertEqual(self.jpgs("vera@example.com"), ["b.jpg"])
        self.assertTrue(os.path.isfile(self.by["a.jpg"]["path"]))
        self.assertEqual(self.names(self.mine(self.pr)), ["c.jpg"])
        self.send(self.pr)                                                # volver a enviar no la devuelve
        self.assertEqual(self.jpgs(), ["c.jpg"])
        self.assertEqual({f["source"] for d in self.doc["deliveries"] for f in d["files"]}, {self.by["c.jpg"]["path"]})
        self.assertIn("bórrala", NV.message(self.doc, res))
        lines = NV.read_log(self.cfg, self.doc)
        self.assertEqual((lines[0]["kind"], lines[0]["what"]), ("withdraw", "1 fotos de «Persona de la chaqueta roja»"))
        NV.give_back(self.cfg, self.doc, [self.gone[0]["key"]])
        self.assertEqual(self.names(self.mine(self.pr)), ["a.jpg", "c.jpg"])
        self.assertEqual(self.jpgs(), ["c.jpg"])                         # devolver no reenvía
        self.assertEqual(len(NV.read_log(self.cfg, self.doc)), 2)
        self.assertGreater(os.path.getsize(NV.log_pdf(self.cfg, self.doc, os.path.join(self.dir, "r.pdf"))), 800)

    def test_without_connection_it_waits_and_says_so(self):
        res = NV.retire(self.cfg, self.doc, self.gone, "", None, self.trash)
        self.assertEqual((len(res["pending"]), res["done"]), (2, 2))
        self.assertEqual(self.jpgs(), ["a.jpg", "c.jpg"])
        self.doc = NM.normalize(self.doc)                                 # pasa por disco
        self.assertEqual(NV.retry(self.cfg, self.doc, None), (0, 2))
        self.assertEqual(NV.retry(self.cfg, self.doc, self.drive), (2, 0))
        self.assertEqual((self.jpgs(), self.doc["pending"]), (["c.jpg"], []))

    def test_last_photo_closes_the_link_and_changed_copies_stay(self):
        with open(self.entry["files"][0]["path"], "ab") as f:
            f.write(b"x")
        res = NV.retire(self.cfg, self.doc, [self.by["a.jpg"], self.by["c.jpg"]], "x", self.drive, self.trash)
        self.assertEqual((len(res["kept"]), res["done"]), (1, 3))
        self.assertIsNone(ND.shared_now(self.cfg, self.doc, "promoter"))
        self.assertEqual(self.jpgs(), [])

    def test_turning_private_closes_what_was_open(self):
        self.doc["privacy"]["private"] = True
        left = NV.open_links(self.cfg, self.doc)
        self.assertEqual([x["title"] for x in left], ["Neón · Lunar Events"])        # la de correo puede seguir
        self.assertEqual(NV.close_open(self.cfg, self.doc, self.drive), (1, []))
        self.assertEqual((self.jpgs(), NV.open_links(self.cfg, self.doc)), ([], []))
        self.assertEqual(self.jpgs("vera@example.com"), ["a.jpg", "b.jpg"])

    def test_events_delivery_is_told_not_touched(self):
        from collab.transport import drive as LD
        from collab.transport import drive_inbox as DI
        ln = LD.Links.for_cfg(self.cfg)
        out = os.path.join(self.folder, "Editadas")
        rec = ln.record("events", out, "delivery", "Entrega de la noche", "fx", "u")
        DI.record_files(ln.st, rec["id"], [("ff", os.path.join(out, "Entrega", "Color", "a.jpg"))])
        ln.close()
        self.assertEqual(NV.where(self.cfg, self.doc, self.gone)["other"], [("Entrega de la noche", 1)])


class ViewTest(Sent):
    """Las páginas de verdad, con el Drive simulado y sin ventanas."""

    def setUp(self):
        super().setUp()
        from PySide6.QtCore import QSettings

        import nightlife.view as V
        ini = os.path.join(self.dir, "n.ini")
        real, V.QSettings = V.QSettings, lambda *a: QSettings(ini, QSettings.IniFormat)
        try:
            self.w = V.NightlifeView(self.cfg)
        finally:
            V.QSettings = real
        self.addCleanup(self.w.deleteLater)
        self.addCleanup(self.w.shutdown)
        h = self.h = self.w.hub
        h.sync, h.drive_factory, h.trash = True, lambda: self.drive, lambda ps: [os.remove(p) for p in ps]
        h.share_dialog = lambda d: {"name": d["name"]}
        self.said, self.asked = [], []
        self.w._info = self.said.append
        self.w._ask = lambda t: self.asked.append(t) or True
        self.w.resize(1300, 850)
        self.w._set_doc(self.doc)

    def go(self, key):
        self.w.show_section(key)
        self.assertEqual(self.w.frame.current(), key)

    def test_cull_page_reviews_accepts_and_undoes(self):
        self.rows["d.jpg"]["data"].update(clipped=0.95)
        self.rows["c.jpg"]["data"].update(clipped=0.4, faces=1)
        self.ready()
        self.go("cull")
        c = self.w.cull
        self.assertEqual(c.b_go.text(), "Revisar la 1")
        self.assertEqual(c.nums[2][2].text(), "propuestas para descartar · EVENTS diría 2")
        self.assertIn("1 se quedan", c.whys["flash"][3].text())
        c.whys["flash"][1].click()
        self.assertEqual(c.b_go.text(), "Revisar las 2")
        self.w.undo()
        self.assertEqual(c.b_go.text(), "Revisar la 1")
        c.b_go.click()
        self.assertEqual(c.page.currentIndex(), 1)
        self.assertIn("1 de 1", c.r_title.text())
        c.decide(True)
        self.assertFalse(c.b_go.isEnabled())
        c.decide(False)
        c.back()
        c.accept()
        r = self.review()
        self.assertEqual((r["d.jpg"]["keep"], r["c.jpg"]["keep"], r["c.jpg"]["reviewed"]), (False, True, True))
        self.assertTrue(r["c.jpg"]["fav"])
        c.undo_accept()
        self.assertFalse(self.review()["d.jpg"]["reviewed"])

    def test_open_events_session_is_not_overwritten(self):
        import types

        import engine as E
        self.rows["d.jpg"]["data"].update(clipped=0.95)
        self.ready()
        phs = E.list_photos(self.folder)
        ev = types.SimpleNamespace(photos=phs, out_dir=lambda: os.path.join(self.folder, "Editadas"), dirty=False, worker=None,
                                   save_review=lambda force: E.save_review(phs, self.work), settings=E.Settings,
                                   apply_filter=lambda: None, refresh_counts=lambda: None)
        self.w.host = types.SimpleNamespace(events=ev)
        self.go("cull")
        self.w.cull.accept()
        ph = next(p for p in phs if p.name == "d")
        self.assertEqual((ph.keep, ph.reviewed), (False, True))
        ev.dirty = True
        self.w.cull.undo_accept()
        self.assertIn("sin guardar", self.said[-1])
        self.assertTrue(self.review()["d.jpg"]["reviewed"])

    def test_gallery_delivery_and_withdrawal_from_the_screens(self):
        self.go("gallery")
        s = self.w.share
        s.pick(self.v["id"])
        self.assertFalse(s.b_send.isEnabled())
        self.assertFalse(s.c_doubt.isHidden())
        s.answer(None, True)
        s.send()
        self.assertIn("con un enlace", self.asked[-1])
        self.assertEqual([n for n in self.seen() if n.endswith(".jpg")], ["a.jpg", "b.jpg"])
        self.assertEqual(s.b_send.text(), "Poner al día la galería…")
        self.go("delivery")
        s.pick("promoter")
        s.uses["web"].setChecked(True)
        s.make()
        self.assertEqual(len(ND.delivery_for(self.w.doc, "promoter")["files"]), 4)
        self.go("privacy")
        p = self.w.priv
        p.toggle(self.by["a.jpg"]["key"])
        self.assertEqual(p.c_from.title.text(), "SE QUITARÁ 1 FOTO DE")
        p.who.setText("Persona de la chaqueta roja")
        p.apply()
        self.assertEqual(p.done_t.text(), "1 foto retirada")
        self.assertEqual([n for n in self.seen() if n.endswith(".jpg")], ["b.jpg"])
        self.assertEqual(len(ND.delivery_for(self.w.doc, "promoter")["files"]), 2)
        self.assertFalse(p.c_msg.isHidden())
        self.assertEqual([p.log.item(i, 1).text() for i in range(3)], ["Retirada", "Entrega", "Galería enviada"])
        self.w.undo()                                                    # deshacer no la devuelve
        self.assertIn(self.by["a.jpg"]["key"], self.w.doc["withdrawn"])
        from nightlife.store import STORE
        self.w.save_now()
        self.assertIn(self.by["a.jpg"]["key"], STORE.load(self.cfg, self.doc["id"])["withdrawn"])
        self.w.duplicate_event()
        self.assertEqual((self.w.doc["withdrawn"], NV.read_log(self.cfg, self.w.doc)), ({}, []))
        self.w.show_section("cull")

    def test_offline_withdrawal_retries_by_itself(self):
        self.send(self.n)
        self.h.drive_factory = lambda: None
        self.go("privacy")
        p = self.w.priv
        p.toggle(self.by["c.jpg"]["key"])
        p.apply()
        self.assertFalse(p.c_pend.isHidden())
        self.assertIn("Sin quitar todavía", p.pend.text())
        self.h.drive_factory = lambda: self.drive
        self.h.reload()
        self.assertTrue(p.c_pend.isHidden())
        self.assertEqual([n for n in self.seen() if n.endswith(".jpg")], [])

    def test_private_asks_to_close_and_blocks_links(self):
        self.send(self.n)
        self.go("privacy")
        self.w.priv.set_private(True)
        self.assertIn("cualquiera con el enlace", self.asked[-1])
        self.assertEqual(self.seen(), [])
        self.go("gallery")
        self.assertFalse(self.w.share.way["link"].isEnabled())
        self.assertEqual(self.w.share.cur_way(), "mail")

    def test_minors_from_the_screen(self):
        self.go("privacy")
        p = self.w.priv
        p.sw_minors.click()
        p.set_mode("minors")
        p.toggle(self.by["c.jpg"]["key"])
        p.apply()
        self.assertEqual(self.w.doc["minor_photos"], {self.by["c.jpg"]["key"]: ""})
        self.w.share.pick(self.nico["id"])
        self.assertFalse(self.w.share.b_send.isEnabled())


if __name__ == "__main__":
    unittest.main()
