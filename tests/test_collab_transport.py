"""COLLABORATION C2: enlaces de Drive con caducidad, entrega de Events y Flow (Drive simulado, sin red)."""
import copy
import os
import shutil
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np                                   # noqa: E402
from PIL import Image                                # noqa: E402

import flow_share as FS                              # noqa: E402
from collab.transport import drive as LD             # noqa: E402
from collab.transport import events as EV            # noqa: E402
from collab.transport import flow_compat as SH       # noqa: E402
from collab.transport import protection_prefs as PPF  # noqa: E402
from tests.test_flow_share import FakeDrive          # noqa: E402


def _jpg(path, w=1200, h=800, seed=0):
    rng = np.random.default_rng(seed)
    Image.fromarray(rng.integers(0, 255, (h, w, 3), dtype=np.uint8)).save(path, "JPEG", quality=90)
    return path


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.cfg = os.path.join(self.tmp, "cfg")
        self.drive = FakeDrive()
        self.drive.cfg = self.cfg
        SH.cfg_dir = self.cfg
        self._days = dict(LD.EXPIRY_DAYS)

    def tearDown(self):
        SH.cfg_dir = None
        LD.EXPIRY_DAYS.clear()
        LD.EXPIRY_DAYS.update(self._days)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def links(self):
        ln = LD.Links.for_cfg(self.cfg)
        self.addCleanup(ln.close)
        return ln


class LinksTest(Base):
    def test_defaults_approved_and_changeable(self):
        self.assertEqual(LD.EXPIRY_DAYS, {"delivery": 90, "gallery": 30, "review": 30,   # David, 17/12/2026
                                          "proposal": 30,                           # propuestas (H4), 22/12
                                          "private": 30})     # galería por correo de PORTRAIT: como la galería
        self.assertEqual(LD.WARN_DAYS, 7)
        ln = self.links()
        rec = ln.record("events", "x", "delivery", "Boda", "f1", "https://l", now=0.0)
        self.assertAlmostEqual(rec["expires"], 90 * LD.DAY)
        self.assertEqual(ln.set_defaults({"review": 15, "delivery": None})["review"], 15)   # ⚙
        ln2 = self.links()                                            # se guarda en colab.db
        self.assertEqual(ln2.defaults(), {"delivery": None, "gallery": 30, "review": 15, "proposal": 30,
                                          "private": 30})
        self.assertIsNone(ln2.record("events", "y", "delivery", "B", "f2", "u", now=0.0)["expires"])
        self.assertAlmostEqual(ln2.record("flow", "s", "review", "R", "f3", "u", now=0.0)["expires"], 15 * LD.DAY)
        self.assertAlmostEqual(ln2.get(rec["id"])["expires"], 90 * LD.DAY)   # los ya creados no cambian
        with self.assertRaises(ValueError):
            ln2.set_defaults({"otro": 3})

    def test_warning_status_and_manual_revoke(self):
        ln = self.links()
        a = ln.record("flow", "a", "review", "A", "fa", "u", now=0.0)          # caduca el día 30
        b = ln.record("events", "b", "delivery", "B", "fb", "u", now=0.0)      # el día 90
        ln.extend(ln.record("flow", "c", "gallery", "C", "fc", "u", now=0.0)["id"], None)
        now = 24 * LD.DAY
        self.assertEqual([x["id"] for x in ln.expiring(now=now)], [a["id"]])
        self.assertEqual(LD.status(ln.get(a["id"]), now), {"state": "expiring", "label": "Caduca pronto",
                                                          "days_left": 6, "expires": 30 * LD.DAY})
        self.assertEqual(LD.status(ln.get(b["id"]), now)["state"], "ok")
        self.assertEqual(LD.status(ln.find("flow", "c"), now)["state"], "none")
        self.assertEqual(LD.status(ln.get(a["id"]), 31 * LD.DAY)["state"], "expired")
        self.drive.perms["fb"] = ["reader"]
        ln.revoke(b["id"], self.drive)
        self.assertNotIn("fb", self.drive.perms)
        self.assertEqual(LD.status(ln.get(b["id"]), now)["state"], "revoked")

    def test_expiry_parameter_extend_and_enforce(self):
        ln = self.links()
        now = 1_000_000.0
        rec = ln.record("flow", "s1", "review", "Rev", "f9", "https://l", now=now, days={"review": 30})
        self.assertAlmostEqual(rec["expires"], now + 30 * LD.DAY)
        self.drive.perms["f9"] = ["commenter"]
        self.assertEqual(LD.enforce_expiry(drive=self.drive, now=now + 10 * LD.DAY, links=ln), 0)
        ln.extend(rec["id"], now + 40 * LD.DAY)                      # prórroga
        self.assertEqual(LD.enforce_expiry(drive=self.drive, now=now + 35 * LD.DAY, links=ln), 0)
        self.assertEqual(LD.enforce_expiry(drive=self.drive, now=now + 41 * LD.DAY, links=ln), 1)
        self.assertNotIn("f9", self.drive.perms)                     # enlace quitado, nada borrado
        self.assertEqual(ln.get(rec["id"])["revoked_why"], "caducado")
        again = ln.record("flow", "s1", "review", "Rev", "f9", "https://l2", now=now + 50 * LD.DAY,
                          days={"review": 30})
        self.assertIsNone(again["revoked_at"])                       # volver a publicar = otra caducidad
        self.assertAlmostEqual(again["expires"], now + 80 * LD.DAY)

    def test_republish_keeps_expiry_and_logs(self):
        ln = self.links()
        a = ln.record("flow", "s1", "gallery", "G", "f", "u", now=100.0, days={"gallery": 1})
        b = ln.record("flow", "s1", "gallery", "G", "f", "u", now=200.0, days={"gallery": 1})
        self.assertEqual((a["id"], a["expires"]), (b["id"], b["expires"]))
        acts = [x["action"] for x in ln.st.activity()]
        self.assertIn("link.create", acts)

    def test_enforce_never_raises(self):
        class Broken(FakeDrive):
            def unshare(self, fid):
                raise OSError("sin red")
        ln = self.links()
        ln.record("flow", "s1", "review", "R", "f", "u", now=0.0, days={"review": 1})
        self.assertEqual(LD.enforce_expiry(drive=Broken(), now=10 * LD.DAY, links=ln), 0)
        self.assertEqual(len(ln.expired(10 * LD.DAY)), 1)            # se reintenta la próxima vez
        self.assertEqual(LD.enforce_expiry(os.path.join(self.tmp, "otro")), 0)   # sin nada, sin Drive
        LD.enforce_in_background(os.path.join(self.tmp, "otro2")).join(5)
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "otro2")))   # nada compartido: nada creado


class EventsDeliveryTest(Base):
    def test_delivery_is_final_untouched_and_recorded(self):
        out = os.path.join(self.tmp, "Editadas")
        color = os.path.join(out, "Entrega", "Color")
        os.makedirs(color)
        src = _jpg(os.path.join(color, "a.jpg"))
        z = _jpg(os.path.join(self.tmp, "Originales.zip"), 10, 10)
        tree = [(r, f) for r, _, fs in os.walk(out) for f in fs]
        msgs = []
        link = EV.publish_session(self.drive, "Boda Ana", out, tree, z, True, lambda *a: msgs.append(a), "CarpetaRaiz01")
        self.assertTrue(link.startswith("https://drive.google.com/"))
        names = {f["name"]: f for f in self.drive.files.values()}
        self.assertEqual({"Boda Ana", "Editadas", "Entrega", "Color", "a.jpg", "Originales", "Originales.zip"},
                         set(names))
        with open(src, "rb") as f:
            self.assertEqual(names["a.jpg"]["data"], f.read())       # entrega final: los mismos bytes
        edited = next(k for k, f in self.drive.files.items() if f["name"] == "Editadas")
        self.assertEqual(self.drive.perms[edited], ["commenter"])        # nueva: ver, descargar y comentar (D-247)
        orig = next(k for k, f in self.drive.files.items() if f["name"] == "Originales")
        self.assertNotIn(orig, self.drive.perms)                         # «Originales» no se comparte
        rec = self.links().find("events", os.path.normcase(os.path.abspath(out)))
        self.assertEqual((rec["kind"], rec["protection"], rec["url"], rec["role"]),
                         ("delivery", "delivery", link, "commenter"))
        self.assertTrue(msgs)

    def _out(self, name="E2"):
        out = os.path.join(self.tmp, name)
        os.makedirs(out, exist_ok=True)
        _jpg(os.path.join(out, "c.jpg"))
        return out

    def _publish(self, out):
        return EV.publish_session(self.drive, "S", out, [(out, "c.jpg")], folder_link="CarpetaRaiz01",
                                  cfg_dir=self.cfg)

    def _edited(self):
        return next(k for k, f in self.drive.files.items() if f["name"] == "Editadas")

    def test_view_only_choice(self):
        out = self._out()
        EV.set_next_role(self.cfg, out, False)                           # «Solo ver» en la ventana
        self._publish(out)
        self.assertEqual(self.drive.perms[self._edited()], ["reader"])
        self.assertEqual(EV.current_role(self.cfg, out), "reader")

    def test_old_view_only_delivery_keeps_its_permission(self):
        out = self._out()
        links = self.links()
        links.record("events", EV.ref_of(out), "delivery", "S", "old", "https://drive.google.com/x", "reader",
                     "delivery")                                         # compartida antes de D-247: solo ver
        links.close()
        self._publish(out)                                               # se vuelve a subir sin elegir nada
        self.assertEqual(self.drive.perms[self._edited()], ["reader"])   # no se amplía sola
        self.assertEqual(EV.current_role(self.cfg, out), "reader")
        EV.set_next_role(self.cfg, out, True)                            # si se pide en la ventana, sí
        self._publish(out)
        self.assertEqual(self.drive.perms[self._edited()], ["reader", "commenter"])
        self.assertEqual(EV.current_role(self.cfg, out), "commenter")
        self._publish(out)                                               # y la siguiente subida lo conserva
        self.assertEqual(self.drive.perms[self._edited()][-1], "commenter")

    def test_current_role_reads_without_creating_the_db(self):
        cfg = os.path.join(self.tmp, "vacio")
        self.assertIsNone(EV.current_role(cfg, self._out()))
        self.assertFalse(os.path.exists(os.path.join(cfg, "colaboracion", "colab.db")))

    def test_ledger_failure_never_breaks_delivery(self):
        out = os.path.join(self.tmp, "E")
        os.makedirs(out)
        _jpg(os.path.join(out, "b.jpg"))
        bad = os.path.join(self.tmp, "fichero")
        open(bad, "w").close()
        self.drive.cfg = os.path.join(bad, "cfg")                    # no se puede crear la base
        link = EV.publish_session(self.drive, "S", out, [(out, "b.jpg")], folder_link="CarpetaRaiz01")
        self.assertTrue(link)


class FlowCompatTest(Base):
    def gallery_items(self, n=2):
        items = []
        for i in range(n):
            p = _jpg(os.path.join(self.tmp, f"f{i}.jpg"), seed=i)
            items.append({"key": f"k{i}", "name": f"f{i}.jpg", "src": p})
        return items

    def test_same_api(self):
        public = {n for n in dir(FS) if not n.startswith("_")}
        self.assertLessEqual(public, set(dir(SH)))

    def test_new_gallery_and_review_are_protected(self):
        doc = {"pages": [{"id": 1}], "shares": []}
        g = SH.new_share(doc, "gallery", "Galería")
        r = SH.new_share(doc, "review", "Rev")
        self.assertEqual((g["protection"], r["protection"]), ("medium", "medium"))   # David, 17/12/2026
        page = _jpg(os.path.join(self.tmp, "pag.jpg"), seed=7)
        SH.publish(self.drive, r, [{"key": "p1", "name": "001.jpg", "page": 1}], lambda it: page)
        with open(page, "rb") as f:
            self.assertNotEqual(self.drive.files[r["items"][0]["file_id"]]["data"], f.read())
        self.assertEqual(self.links().find("flow", r["id"])["protection"], "medium")
        items = self.gallery_items()
        SH.publish(self.drive, g, items, lambda it: it["src"])
        for it in g["items"]:
            data = self.drive.files[it["file_id"]]["data"]
            with open(next(x["src"] for x in items if x["key"] == it["key"]), "rb") as f:
                self.assertNotEqual(data, f.read())                  # vista protegida, no la foto
        rec = self.links().find("flow", g["id"])
        self.assertEqual((rec["kind"], rec["protection"], rec["role"]), ("gallery", "medium", "commenter"))
        from collab.transport import drive_inbox as DI          # qué foto es cada archivo: para sacarla si pasa a «no»
        got = {f["file_id"]: os.path.normcase(f["path"]) for f in DI.files_of(self.links().st, rec["id"])}
        self.assertEqual(got, {it["file_id"]: os.path.normcase(os.path.abspath(it["src"])) for it in g["items"]})

    def test_existing_shares_keep_working(self):
        """Una compartición de antes (sin `protection`) sube lo mismo, con el mismo enlace y comentarios."""
        doc = {"pages": [], "shares": []}
        old = FS.new_share(doc, "gallery", "Antigua")
        items = self.gallery_items()
        FS.publish(self.drive, old, items, lambda it: it["src"])     # publicada con la versión anterior
        fid = old["items"][0]["file_id"]
        self.drive.client_comment(fid, "Me encanta", "2026-12-01T10:00:00Z")
        FS.sync(self.drive, old)
        before = copy.deepcopy(old)
        st = SH.publish(self.drive, old, items, lambda it: it["src"])
        self.assertEqual(st["unchanged"], 2)                         # sin marca: nada cambia en Drive
        self.assertEqual((old["link"], old["folder_id"]), (before["link"], before["folder_id"]))
        SH.sync(self.drive, old)
        self.assertEqual(old["comments"][fid][0]["text"], "Me encanta")
        self.assertEqual(SH.item_status(old, old["items"][0]), "approved")
        self.assertEqual(self.links().find("flow", old["id"])["protection"], "delivery")
        # el usuario le pone un perfil: al publicar se sustituye cada archivo en su sitio, con sus comentarios
        SH.set_protection(old, "medium", self.drive)
        st = SH.publish(self.drive, old, items, lambda it: it["src"])
        self.assertEqual((st["updated"], st["uploaded"]), (2, 0))
        self.assertEqual(old["items"][0]["file_id"], fid)
        self.assertEqual(old["link"], before["link"])
        SH.sync(self.drive, old)
        self.assertEqual(old["comments"][fid][0]["text"], "Me encanta")
        with self.assertRaises(Exception):
            SH.set_protection(old, "no-existe", self.drive)

    def test_existing_review_stays_unmarked(self):
        doc = {"pages": [{"id": 1}], "shares": []}
        old = FS.new_share(doc, "review", "Rev antigua")
        page = _jpg(os.path.join(self.tmp, "pag.jpg"), seed=3)
        it = [{"key": "p1", "name": "001.jpg", "page": 1}]
        FS.publish(self.drive, old, it, lambda x: page)
        self.assertEqual(SH.publish(self.drive, old, it, lambda x: page)["unchanged"], 1)

    def test_expired_link_reflected_and_stop(self):
        LD.EXPIRY_DAYS["review"] = 1
        doc = {"pages": [{"id": 1}], "shares": []}
        s = SH.new_share(doc, "review", "Rev")
        p = _jpg(os.path.join(self.tmp, "p.jpg"))
        SH.publish(self.drive, s, [{"key": "p1", "name": "001.jpg", "page": 1}], lambda it: p)
        self.assertTrue(s["shared"])
        n = LD.enforce_expiry(drive=self.drive, now=time.time() + 2 * LD.DAY, links=self.links())
        self.assertEqual(n, 1)
        SH.sync(self.drive, s)
        self.assertEqual((s["shared"], s["link"]), (False, ""))
        SH.publish(self.drive, s, [{"key": "p1", "name": "001.jpg", "page": 1}], lambda it: p)
        self.assertTrue(s["shared"] and s["link"])                   # volver a publicar lo comparte
        SH.stop(self.drive, s)
        self.assertEqual(self.links().find("flow", s["id"])["revoked_why"], "dejar de compartir")


class MarkOffTest(Base):
    """David, 17/12/2026: quien comparte puede quitar la marca, solo esta vez o siempre, y cambiarlo en ⚙."""

    def items(self):
        p = _jpg(os.path.join(self.tmp, "g.jpg"), 3000, 2000, seed=5)
        return [{"key": "k", "name": "g.jpg", "src": p}], p

    def uploaded(self, s):
        return Image.open(__import__("io").BytesIO(self.drive.files[s["items"][0]["file_id"]]["data"]))

    def test_once_keeps_size_reduction_and_survives_republish(self):
        doc = {"pages": [], "shares": []}
        s = SH.new_share(doc, "gallery", "G")
        it, src = self.items()
        SH.publish(self.drive, s, it, lambda x: src)
        marked = self.drive.files[s["items"][0]["file_id"]]["data"]
        st = SH.turn_off_mark(s, "once", "Ana")
        self.assertEqual((st["scope"], st["by"], st["from"]), ("once", "Ana", "medium"))
        self.assertEqual(SH.publish(self.drive, s, it, lambda x: src)["updated"], 1)   # en su sitio
        self.assertNotEqual(self.drive.files[s["items"][0]["file_id"]]["data"], marked)
        self.assertEqual(max(self.uploaded(s).size), 2048)                            # sigue reducida
        self.assertEqual(SH.publish(self.drive, s, it, lambda x: src)["unchanged"], 1)  # republicar: sin marca
        self.assertEqual(PPF.defaults(self.cfg), {"gallery": "medium", "review": "medium"})   # solo esta vez
        self.assertEqual(SH.new_share(doc, "gallery", "Otra")["protection"], "medium")
        acts = self.links().st.activity()
        off = [a for a in acts if a["action"] == "protection.mark_off"]
        self.assertEqual((off[0]["principal_id"], off[0]["target"]), ("Ana", s["id"]))
        self.assertIn("Solo esta vez", off[0]["detail"])
        self.assertEqual(SH.restore_mark(s, "Ana"), "medium")
        self.assertNotIn("mark_off", s)
        self.assertIn("protection.mark_on", [a["action"] for a in self.links().st.activity()])

    def test_always_changes_default_of_that_kind_only(self):
        doc = {"pages": [{"id": 1}], "shares": []}
        r = SH.new_share(doc, "review", "R")
        SH.turn_off_mark(r, "always", "Luis")
        self.assertEqual(PPF.defaults(self.cfg), {"gallery": "medium", "review": "clean"})
        self.assertEqual(SH.new_share(doc, "review", "R2")["protection"], "clean")
        self.assertEqual(SH.new_share(doc, "gallery", "G")["protection"], "medium")
        acts = [a["action"] for a in self.links().st.activity()]
        self.assertIn("protection.default", acts)
        self.assertIn("protection.mark_off", acts)

    def test_settings_choices_and_limits(self):
        ids = {c["id"]: c for c in PPF.choices(self.cfg)}
        self.assertEqual(set(ids) >= {"basic", "medium", "high", "maximum", "delivery", "clean"}, True)
        self.assertFalse(ids["clean"]["marked"])
        self.assertEqual(ids["clean"]["max_px"], 2048)
        self.assertEqual(ids["delivery"]["max_px"], 0)
        self.assertTrue(ids["maximum"]["per_guest"])
        PPF.set_default(self.cfg, "gallery", "delivery")            # entregar a tamaño completo, a propósito
        self.assertEqual(PPF.default_for("gallery", self.cfg), "delivery")
        with self.assertRaises(ValueError):
            PPF.set_default(self.cfg, "delivery", "clean")           # la entrega de Events no se configura aquí
        with self.assertRaises(ValueError):
            PPF.set_default(self.cfg, "gallery", "no-existe")
        doc = {"pages": [], "shares": []}
        s = SH.new_share(doc, "gallery", "G")
        SH.set_protection(s, "maximum", self.drive)
        with self.assertRaises(ValueError):
            SH.turn_off_mark(s, "once")                              # «Máxima» no cambia
        self.assertEqual(s["protection"], "maximum")
        self.assertEqual(PPF.can_turn_off("clean", self.cfg)[0], False)
        self.assertEqual(PPF.can_turn_off("medium", self.cfg), (True, ""))

    def test_reading_defaults_creates_nothing(self):
        other = os.path.join(self.tmp, "vacio")
        self.assertEqual(PPF.defaults(other), PPF.BUILTIN_DEFAULTS)
        self.assertFalse(os.path.exists(other))


if __name__ == "__main__":
    unittest.main()
