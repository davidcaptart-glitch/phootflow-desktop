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

    def tearDown(self):
        SH.cfg_dir = None
        LD.EXPIRY_DAYS.update({"delivery": None, "gallery": None, "review": None})
        shutil.rmtree(self.tmp, ignore_errors=True)

    def links(self):
        ln = LD.Links.for_cfg(self.cfg)
        self.addCleanup(ln.close)
        return ln


class LinksTest(Base):
    def test_default_no_expiry_until_david_decides(self):
        self.assertEqual(LD.EXPIRY_DAYS, {"delivery": None, "gallery": None, "review": None})
        rec = self.links().record("events", "x", "delivery", "Boda", "f1", "https://l")
        self.assertIsNone(rec["expires"])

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
        self.assertEqual(self.drive.perms[edited], ["reader"])
        rec = self.links().find("events", os.path.normcase(os.path.abspath(out)))
        self.assertEqual((rec["kind"], rec["protection"], rec["url"]), ("delivery", "delivery", link))
        self.assertTrue(msgs)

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

    def test_new_gallery_is_protected_review_untouched(self):
        doc = {"pages": [{"id": 1}], "shares": []}
        g = SH.new_share(doc, "gallery", "Galería")
        r = SH.new_share(doc, "review", "Rev")
        self.assertEqual(g["protection"], "medium")
        self.assertNotIn("protection", r)
        items = self.gallery_items()
        SH.publish(self.drive, g, items, lambda it: it["src"])
        for it in g["items"]:
            data = self.drive.files[it["file_id"]]["data"]
            with open(next(x["src"] for x in items if x["key"] == it["key"]), "rb") as f:
                self.assertNotEqual(data, f.read())                  # vista protegida, no la foto
        rec = self.links().find("flow", g["id"])
        self.assertEqual((rec["kind"], rec["protection"], rec["role"]), ("gallery", "medium", "commenter"))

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


if __name__ == "__main__":
    unittest.main()
