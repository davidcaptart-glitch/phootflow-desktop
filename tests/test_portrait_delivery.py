"""PORTRAIT STUDIO, fase 6: galería para elegir y entrega final. Drive simulado y fotos sintéticas: nada sale."""
import os
import unittest

import tests._qt_env  # noqa: F401
from tests.test_portrait import SelTmp
from tests.test_proposals import CommentDrive

from PIL import Image

import portrait.delivery as DV
import portrait.model as RM
import portrait.profiles as RP
import ratings as RT


class LinkDrive(CommentDrive):
    """El Drive de las pruebas del portal, además con enlace abierto y subida sin etiqueta."""

    def upload(self, path, parent, progress=None):
        return self.upload_tagged(path, parent, {})

    def share_link(self, fid, role="reader"):
        if not any(p["type"] == "anyone" for p in self.perms.get(fid, [])):
            self.add_anyone(fid, role)
        return f"https://drive.google.com/drive/folders/{fid}"

    def unshare(self, fid):
        n = len([p for p in self.perms.get(fid, []) if p["type"] == "anyone"])
        self.perms[fid] = [p for p in self.perms.get(fid, []) if p["type"] != "anyone"]
        return n


class Base(SelTmp):
    def setUp(self):
        super().setUp()
        self.doc, self.s = self.make_session()
        self.doc["client"].update(name="Ana Pérez", email="ana@example.com")
        self.a, self.b, self.c = (os.path.join(self.folder, n) for n in ("a.jpg", "b.jpg", "c.jpg"))
        for p, col in ((self.a, (200, 150, 120)), (self.b, (60, 90, 160))):
            Image.new("RGB", (2600, 1800), col).save(p)
            RT.write(p, flag=1)
        self.drive = LinkDrive()

    def rows(self, scope="picked"):
        return DV.chosen(self.doc, scope)

    def shared(self, email=None):
        """Archivos que ve alguien con el enlace (o una persona concreta)."""
        return {self.drive.files[k]["name"] for k in self.drive.visible_to(email or "cualquiera@example.com")}


class ExportTest(Base):
    def test_only_with_live_consent_and_says_why(self):
        ok, why = DV.profile_state(self.doc, "linkedin")
        self.assertFalse(ok)
        self.assertIn("Falta el permiso", why)
        res = DV.export(self.doc, self.rows(), ["linkedin", "full"], faces=lambda _a: None)
        self.assertEqual({f["profile"] for f in res["files"]}, {"full"})
        self.assertIn("Redes sociales", res["out"][0][1])
        RM.set_consent(self.doc, {"social": True}, date="2026-01-01", until="2026-06-30")
        self.assertEqual(DV.profile_state(self.doc, "linkedin", "2026-06-30"), (True, ""))
        self.assertIn("caducó el 30/06/2026", DV.profile_state(self.doc, "linkedin", "2026-07-01")[1])
        self.assertIn("empieza", DV.profile_state(self.doc, "linkedin", "2025-12-31")[1])
        RM.set_consent(self.doc, {"social": False})
        self.assertIn("se retiró", DV.profile_state(self.doc, "linkedin")[1])
        self.assertTrue(any(e["action"] == "consent_withdrawn" for e in self.doc["privacy"]["log"]))
        self.assertEqual(RM.normalize(self.doc)["privacy"]["consent"]["withdrawn"].keys(), {"social"})

    def test_sizes_names_and_never_over_another_file(self):
        RM.set_consent(self.doc, {"social": True, "corporate": True, "portfolio": True})
        res = DV.export(self.doc, self.rows(), ["linkedin", "corporate_web", "web", "print_20x30"],
                        faces=lambda _a: (1200, 300, 300, 400))
        self.assertEqual(res["errors"], [])
        by = {(f["profile"], os.path.basename(f["source"])): f["path"] for f in res["files"]}
        def size(p):
            with Image.open(p) as im:
                return im.size
        self.assertEqual(os.path.basename(by["linkedin", "a.jpg"]), "Ana Pérez - LinkedIn 01.jpg")
        self.assertEqual(size(by["corporate_web", "a.jpg"]), (800, 1000))
        self.assertEqual(max(size(by["web", "a.jpg"])), 2048)
        w, h = size(by["linkedin", "a.jpg"])
        self.assertEqual(w, h)
        self.assertLess(w, 1200)                                      # no se amplía, y se dice
        self.assertTrue(any("LinkedIn" in n and "no da" in n for n in res["notes"]))
        self.assertGreater(*size(by["print_20x30", "a.jpg"]))          # apaisada: la copia también
        DV.record(self.doc, res)
        again = DV.export(self.doc, self.rows(), ["web"])              # rehacer sustituye lo suyo…
        self.assertEqual({f["path"] for f in again["files"]}, {by["web", "a.jpg"], by["web", "b.jpg"]})
        DV.record(self.doc, again)
        with open(by["web", "a.jpg"], "wb") as f:
            f.write(b"lo cambio el cliente")
        third = DV.export(self.doc, self.rows(), ["web"])              # …pero no lo que alguien cambió
        self.assertIn("-2.jpg", " ".join(f["path"] for f in third["files"]))
        with open(by["web", "a.jpg"], "rb") as f:
            self.assertEqual(f.read(), b"lo cambio el cliente")
        paths = [f["path"] for d in self.doc["deliveries"] for f in d["files"]]
        self.assertEqual(len(paths), len(set(paths)))

    def test_crop_keeps_face_inside(self):
        for face in ((0, 0, 200, 260), (2400, 1500, 200, 260), (1200, 700, 900, 1000)):
            for ratio, head in (((1, 1), 0.42), ((4, 5), 0.36), ((2, 3), 0)):
                x0, y0, x1, y1 = DV.crop_box(2600, 1800, ratio, face, head)
                self.assertTrue(0 <= x0 < x1 <= 2600 and 0 <= y0 < y1 <= 1800)
                self.assertAlmostEqual((x1 - x0) / (y1 - y0), ratio[0] / ratio[1], delta=0.01)
                self.assertTrue(x0 <= face[0] + 1 and x1 >= face[0] + face[2] - 1)
                self.assertTrue(y0 <= face[1] + 1 and y1 >= face[1] + face[3] - 1)

    def test_finish_prefers_the_real_edit(self):
        import edits_engine as EE
        import engine as E
        import studio_engine as SE
        r = self.rows()[0]
        self.assertEqual(DV.finished(r)[0], "base")                  # el archivo de Studio solo trae la valoración
        ent = E.delivery_path(os.path.join(self.folder, "Editadas"), "a", "max", False, ["max"])
        os.makedirs(os.path.dirname(ent))
        Image.new("RGB", (900, 600), (9, 9, 9)).save(ent)
        self.assertEqual(DV.finished(r), ("events", ent))
        RT.write(self.a, rating=4)                                    # valorar después no la deja vieja
        self.assertEqual(DV.finished(r)[0], "events")
        st = SE.load(self.folder, self.a)
        SE.save(self.folder, self.a, dict(st, exposure=0.5) if "exposure" in st else dict(st, contrast=20))
        self.assertEqual(DV.finished(r)[0], "studio")
        doc = EE.new_doc()
        import portrait.retouch as RTC
        RTC.apply_to_doc(doc, "natural")
        EE.save(self.folder, self.a, doc)
        self.assertEqual(DV.finished(r)[0], "edits")


class GalleryTest(Base):
    def test_open_gallery_favorites_reach_the_rating(self):
        from collab.transport import drive_inbox as DI
        out = DV.publish_gallery(self.drive, self.cfg, self.doc, self.rows(), "Ana · elige tus fotos", days=7)
        self.assertTrue(out["url"])
        self.assertEqual(self.shared(), {"a.jpg", "b.jpg"})
        fid = next(k for k, f in self.drive.files.items() if f["name"] == "a.jpg")
        import io
        self.assertLessEqual(max(Image.open(io.BytesIO(self.drive.files[fid]["data"])).size), 2048)
        rec = DV.links(self.cfg, self.doc)[0]
        self.assertEqual((rec["kind"], rec["origin"], rec["role"]), ("gallery", "portrait", "commenter"))
        self.assertLessEqual(rec["status"]["days_left"], 7)
        self.drive.say(fid, "Me encanta esta")
        fb = next(k for k, f in self.drive.files.items() if f["name"] == "b.jpg")
        self.drive.say(fb, "¿Puede ser más clara?")
        self.assertEqual(DI.collect(self.drive, self.cfg)["new"], 2)
        self.assertFalse(RT.read(self.a)["client"])                   # solo propuesta (D-20)
        self.assertEqual(len(DV.answers(self.cfg, self.doc)), 2)
        self.assertEqual(DV.confirm_chosen(self.cfg, self.doc), 1)
        self.assertTrue(RT.read(self.a)["client"])
        self.assertFalse(RT.read(self.b)["client"])
        self.assertEqual([r["name"] for r in self.rows("client")], ["a.jpg"])

    def test_what_no_longer_goes_is_taken_out(self):
        DV.publish_gallery(self.drive, self.cfg, self.doc, self.rows())
        RT.write(self.b, flag=-1)
        out = DV.publish_gallery(self.drive, self.cfg, self.doc, self.rows())
        self.assertEqual((out["removed"], self.shared()), (1, {"a.jpg"}))
        self.assertEqual(len(self.doc["galleries"]), 1)
        RT.write(self.b, flag=1)
        RT.write(self.a, flag=-1)
        n = len(self.drive.files)
        self.drive.fail_on = "move"                                   # no se puede quitar: no se sube nada
        with self.assertRaises(Exception):
            DV.publish_gallery(self.drive, self.cfg, self.doc, self.rows())
        self.assertFalse([k for k in list(self.drive.files)[n:] if not self.drive.files[k].get("folder")])

    def test_library_no_stays_out(self):
        from library import catalog as C
        cat = C.Catalog.for_cfg(self.cfg)
        try:
            a = cat.add_asset(self.b, "photo") if hasattr(cat, "add_asset") else cat.register(self.b)
            cat.update_asset(a["id"], perms={"share": False})
        finally:
            cat.close()
        plan = DV.plan_gallery(self.cfg, self.doc, self.rows())
        self.assertEqual([r["name"] for r in plan["rows"]], ["a.jpg"])
        self.assertIn("no compartirse", plan["out"][0][1])


class SensitiveTest(Base):
    def setUp(self):
        super().setUp()
        self.doc["privacy"]["sensitive"] = True

    def test_only_by_mail_and_marked(self):
        from collab.transport import drive as LD
        from collab.transport import person_share as PSH
        self.doc["client"]["email"] = ""
        with self.assertRaises(DV.NotAllowed):
            DV.publish_gallery(self.drive, self.cfg, self.doc, self.rows())
        self.assertEqual(list(self.drive.files), ["root"])            # ni una carpeta
        self.doc["client"]["email"] = "ana@example.com"
        for bad in ("clean", "delivery"):
            with self.assertRaises(PSH.NoMark):
                DV.publish_gallery(self.drive, self.cfg, self.doc, self.rows(), profile=bad)
        out = DV.publish_gallery(self.drive, self.cfg, self.doc, self.rows())
        self.assertNotIn("url", out)
        self.assertEqual(self.shared(), set())                        # nadie con un enlace
        self.assertEqual(self.shared("ana@example.com"), {"Foto 01.jpg", "Foto 02.jpg"})   # sin el nombre del archivo
        import io
        import numpy as np
        k = next(iter(self.drive.visible_to("ana@example.com")))
        im = np.asarray(Image.open(io.BytesIO(self.drive.files[k]["data"])))
        self.assertGreater(im.std(axis=(0, 1)).max(), 3)              # foto lisa: lo que cambia es la marca
        self.assertFalse(os.path.isdir(os.path.join(self.cfg, "proteccion", "vistas")))    # nada suyo se queda aquí
        rec = DV.links(self.cfg, self.doc)[0]
        self.assertEqual((rec["kind"], rec["url"]), ("private", ""))
        ln = LD.Links.for_cfg(self.cfg)
        try:
            self.assertEqual(ln.take_down(rec, self.drive, "manual"), 1)
        finally:
            ln.close()
        self.assertEqual(self.shared("ana@example.com"), set())
        self.assertEqual(DV.links(self.cfg, self.doc)[0]["status"]["state"], "revoked")

    def test_comments_come_back_and_expiry_takes_access(self):
        from collab.transport import drive as LD
        from collab.transport import drive_inbox as DI
        DV.publish_gallery(self.drive, self.cfg, self.doc, self.rows())
        k = next(f for f in self.drive.visible_to("ana@example.com") if self.drive.files[f]["name"] == "Foto 01.jpg")
        self.drive.say(k, "Esta me encanta")
        self.assertEqual(DI.collect(self.drive, self.cfg)["new"], 1)
        DV.confirm_chosen(self.cfg, self.doc)
        self.assertTrue(RT.read(self.a)["client"])
        import time
        self.assertEqual(LD.enforce_expiry(self.cfg, self.drive, now=time.time() + 31 * LD.DAY), 1)
        self.assertEqual(self.shared("ana@example.com"), set())

    def test_turning_sensitive_closes_the_open_link(self):
        self.doc["privacy"]["sensitive"] = False
        DV.publish_gallery(self.drive, self.cfg, self.doc, self.rows())
        self.assertTrue(self.shared())
        self.doc["privacy"]["sensitive"] = True
        DV.publish_gallery(self.drive, self.cfg, self.doc, self.rows())
        self.assertEqual(self.shared(), set())

    def test_final_delivery_never_goes_to_drive(self):
        e = DV.record(self.doc, DV.export(self.doc, self.rows(), ["full"]))
        with self.assertRaises(DV.NotAllowed):
            DV.publish_delivery(self.drive, self.cfg, self.doc, e)
        self.assertEqual(list(self.drive.files), ["root"])


class FinalTest(Base):
    def test_final_goes_as_is_and_rechecks_consent(self):
        RM.set_consent(self.doc, {"social": True})
        res = DV.export(self.doc, self.rows(), ["full", "linkedin"], faces=lambda _a: None)
        e = DV.record(self.doc, res)
        out = DV.publish_delivery(self.drive, self.cfg, self.doc, e)
        self.assertEqual((out["uploaded"], self.doc["status"]), (4, "delivered"))
        with open(e["files"][0]["path"], "rb") as f:                 # tal cual: ni marca ni otra compresión
            data = f.read()
        self.assertIn(data, [x.get("data") for x in self.drive.files.values()])
        self.assertEqual(DV.links(self.cfg, self.doc)[0]["kind"], "delivery")
        RM.set_consent(self.doc, {"social": False})
        with self.assertRaises(DV.NotAllowed) as c:
            DV.publish_delivery(self.drive, self.cfg, self.doc, e)
        self.assertIn("se retiró", str(c.exception))
        e2 = DV.record(self.doc, DV.export(self.doc, self.rows(), ["full"]))
        DV.publish_delivery(self.drive, self.cfg, self.doc, e2)
        self.assertFalse([n for n in self.shared() if "LinkedIn" in n])     # lo de antes sale del enlace

    def test_profiles_are_data(self):
        ps = DV.profiles_for(self.doc, RP.builtin()["corporate"])
        self.assertEqual([p["id"] for p in ps][:4], ["full", "linkedin", "web", "corporate_web"])
        self.assertTrue(all(p["ok"] or p["why"] for p in ps))
        for spec in RP.EXPORTS.values():
            self.assertTrue(spec["use"] in ("", *RM.CONSENT_USES))
            self.assertIn("{cliente}", spec["file"])


if __name__ == "__main__":
    unittest.main()
