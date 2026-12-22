"""Dos cámaras con el mismo nombre de archivo (DSC0001.ARW y DSC0001.NEF): son dos fotos y ninguna pisa a la otra."""
import tests._qt_env  # noqa: F401
import datetime as dt
import json
import os
import shutil
import tempfile
import unittest
import zipfile
from unittest import mock

import numpy as np

import engine as E
from tests import live_camera as C

SONY = dict(make="SONY", model="ILCE-6700")
NIKON = dict(make="NIKON CORPORATION", model="NIKON Z 6")
LATER = C.T0 + dt.timedelta(hours=1)


def jpg_name(p):
    return os.path.splitext(os.path.basename(p))[0]


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        a, b = C.scene(1, 480, 320), C.scene(2, 480, 320)
        cls.arw, cls.arw_j = C.raw(a, **SONY), C.jpeg(a, **SONY)
        cls.nef, cls.nef_j = C.raw(b, when=LATER, **NIKON), C.jpeg(b, when=LATER, **NIKON)
        E.prepare_detectors(1)

    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.out = os.path.join(self.d, "Editadas")
        self.work = os.path.join(self.out, ".phootflow")
        self.st = E.Settings(sizes=["1080", "max"], ratios=["1:1"], workers=1, cache_dir=os.path.join(self.work, "p"))

    def put(self, **files):
        """put(DSC0001_ARW=datos) escribe DSC0001.ARW"""
        for k, v in files.items():
            C.write(os.path.join(self.d, ".".join(k.rsplit("_", 1))), v)

    def names(self):
        return {os.path.basename(p.path): (p.name, [os.path.basename(x) for x in p.extras])
                for p in E.list_photos(self.d)}

    def session(self):
        ps = E.list_photos(self.d)
        E.load_session(ps, self.st, self.work)
        E.analyze_many(ps, self.st, 1)
        for p in ps:
            self.assertEqual(p.error, "")
            p.keep = True
        E.save_session(ps, self.st, self.work)
        return ps

    def color(self):
        try:
            return sorted(os.listdir(os.path.join(self.out, "Entrega", "Color")))
        except OSError:
            return []


class Listing(Base):
    def test_two_raws_are_two_photos_and_each_jpg_goes_with_its_own(self):
        self.put(DSC0001_ARW=self.arw, DSC0001_NEF=self.nef, DSC0001_JPG=self.nef_j)
        self.assertEqual(self.names(), {"DSC0001.ARW": ("DSC0001_ARW", []),
                                        "DSC0001.NEF": ("DSC0001_NEF", ["DSC0001.JPG"])})

    def test_jpg_of_unknown_camera_is_not_guessed(self):
        self.put(DSC0001_ARW=self.arw, DSC0001_NEF=self.nef,
                 DSC0001_JPG=C.jpeg(C.scene(1, 480, 320), make="Canon", model="EOS R6"))
        self.assertEqual(sorted(n for n, _ in self.names().values()), ["DSC0001_ARW", "DSC0001_JPG", "DSC0001_NEF"])

    def test_raw_without_exif_is_still_another_photo(self):
        self.put(DSC0001_ARW=self.arw, DSC0001_NEF=b"II*\0sin exif" * 50)
        self.assertEqual(len(self.names()), 2)

    def test_nef_and_the_dng_made_from_it_are_one(self):
        self.put(DSC0001_NEF=self.nef, DSC0001_DNG=self.nef, DSC0001_JPG=self.nef_j)
        self.assertEqual(self.names(), {"DSC0001.DNG": ("DSC0001", ["DSC0001.NEF", "DSC0001.JPG"])})

    def test_images_without_raw_do_not_share_the_output(self):
        self.put(A_jpg=self.arw_j, A_png=b"x", B_jpg=self.arw_j)
        self.assertEqual(self.names(), {"A.jpg": ("A_JPG", []), "A.png": ("A_PNG", []), "B.jpg": ("B", [])})

    def test_new_name_may_be_taken_whatever_the_case_and_the_order(self):
        files = {"dsc0001_arw.jpg": self.arw_j, "DSC0001.ARW": self.arw, "DSC0001.NEF": self.nef}
        want = {"dsc0001_arw.jpg": "dsc0001_arw", "DSC0001.ARW": "DSC0001_ARW-2", "DSC0001.NEF": "DSC0001_NEF"}
        for order in (list(files), list(files)[::-1]):
            d = tempfile.mkdtemp()
            for n in order:
                C.write(os.path.join(d, n), files[n])
            with mock.patch.object(E.os, "listdir", side_effect=lambda p, o=order: [n for n in o]
                                   if p == d else (_ for _ in ()).throw(OSError())):
                got = {os.path.basename(p.path): p.name for p in E.list_photos(d)}
            self.assertEqual(got, want)

    def test_discarded_one_still_counts(self):
        self.put(DSC0001_ARW=self.arw, DSC0001_NEF=self.nef)
        ps = E.list_photos(self.d)
        ps[0].keep = False
        E.move_discards(ps, self.d)
        self.assertEqual(self.names(), {"DSC0001.NEF": ("DSC0001_NEF", [])})

    def test_normal_folders_do_not_open_any_file_and_are_as_before(self):
        import importlib.util
        self.put(DSC0001_ARW=self.arw, DSC0001_JPG=self.arw_j, DSC0002_NEF=self.nef, DSC0003_jpg=self.arw_j,
                 DSC0003_4x5_max_jpg=self.arw_j)
        with mock.patch.object(E, "read_meta", side_effect=AssertionError("no hace falta abrirlos")):
            ps = E.list_photos(self.d)
        self.assertEqual([(p.name, os.path.basename(p.path), len(p.extras), p.same_name) for p in ps],
                         [("DSC0001", "DSC0001.ARW", 1, False), ("DSC0002", "DSC0002.NEF", 0, False),
                          ("DSC0003", "DSC0003.jpg", 0, False)])
        self.assertEqual(E.xmp_files(ps[0]), [os.path.join(self.d, "DSC0001.xmp")])


class Outputs(Base):
    def test_nothing_overwrites_anything(self):
        self.put(DSC0001_ARW=self.arw, DSC0001_NEF=self.nef)
        self.st.write_xmp = True
        ps = self.session()
        E.export_many(ps, self.st, self.out)
        self.assertEqual(self.color(), ["DSC0001_ARW.jpg", "DSC0001_NEF.jpg"])
        self.assertEqual(E.exported_names(self.out), {"DSC0001.ARW", "DSC0001.NEF"})
        every = [f for r, _, fs in os.walk(self.out) for f in fs if f.endswith(".jpg") and ".phootflow" not in r]
        self.assertTrue(all("_ARW" in f or "_NEF" in f for f in every), every)
        self.assertEqual(sorted(f for f in os.listdir(self.d) if f.endswith(".xmp")),
                         ["DSC0001.ARW.xmp", "DSC0001.NEF.xmp"])
        self.assertIn("Lightroom puede no leer el XMP", E.same_name_text(ps, self.st, self.out))
        E.save_review(ps, self.work)
        with open(os.path.join(self.work, "revision.json"), encoding="utf-8") as f:
            self.assertEqual(set(json.load(f)), {"_meta", "DSC0001.ARW", "DSC0001.NEF"})
        again = E.list_photos(self.d)
        self.assertEqual(E.load_session(again, self.st, self.work), 2)
        with mock.patch.object(E, "export", side_effect=AssertionError("ya estaban")):
            E.export_many(again, self.st, self.out)

    def test_the_repeated_one_arrives_after_the_first_was_exported(self):
        for first, second in (("ARW", "NEF"), ("NEF", "ARW")):
            with self.subTest(first=first):
                self.setUp()
                data = {"ARW": self.arw, "NEF": self.nef}
                self.put(**{f"DSC0001_{first}": data[first]})
                E.export_many(self.session(), self.st, self.out)
                self.assertEqual(self.color(), ["DSC0001.jpg"])
                old = os.path.join(self.out, "Entrega", "Color", "DSC0001.jpg")
                with open(old, "rb") as f:
                    before = f.read()
                self.put(**{f"DSC0001_{second}": data[second]})
                ps = self.session()
                E.export_many(ps, self.st, self.out)
                self.assertEqual(self.color(), ["DSC0001.jpg", "DSC0001_ARW.jpg", "DSC0001_NEF.jpg"])
                with open(old, "rb") as f:
                    self.assertEqual(f.read(), before)              # no se borra ni se toca
                stale = E.stale_outputs(ps, self.out)
                self.assertIn(old, stale)
                self.assertFalse([p for p in stale if "_ARW" in p or "_NEF" in p], stale)
                self.assertTrue(any("Formatos" in p for p in stale))
                self.assertIn(os.path.join("Entrega", "Color", "DSC0001.jpg"), E.same_name_text(ps, self.st, self.out))
                # y si luego una desaparece, la otra sigue llamándose igual y no se exporta otra vez
                os.remove(os.path.join(self.d, f"DSC0001.{second}"))
                p, = self.session()
                self.assertEqual((p.name, p.same_name), (f"DSC0001_{first}", True))
                with mock.patch.object(E, "export", side_effect=AssertionError("ya estaba")):
                    E.export_many([p], self.st, self.out)

    def test_old_jpg_is_not_uploaded(self):
        import app
        self.put(DSC0001_ARW=self.arw)
        E.export_many(self.session(), self.st, self.out)
        self.put(DSC0001_NEF=self.nef)
        ps = self.session()
        E.export_many(ps, self.st, self.out)
        cloud = tempfile.mkdtemp()
        w = app.Worker("export", ps, self.st, self.d, self.out, {"kind": 2, "folder": cloud})
        w.upload(None)
        up = sorted(f for _, _, fs in os.walk(cloud) for f in fs)
        self.assertIn("DSC0001_ARW.jpg", up)
        self.assertFalse([f for f in up if not f.startswith(("DSC0001_ARW", "DSC0001_NEF"))], up)
        with mock.patch("collab.transport.events.publish_session", return_value="enlace") as pub:
            w.cloud = {"kind": 1, "folder": ""}
            w.upload(None)
        self.assertNotIn("DSC0001.jpg", [f for _, f in pub.call_args[0][3]])

    def test_sessions_without_repeated_names_keep_the_same_cache(self):
        """La caché se escribe igual que antes (sin claves nuevas) y vale."""
        self.put(DSC0001_ARW=self.arw, DSC0001_JPG=self.arw_j)
        ps = self.session()
        with open(os.path.join(self.work, "analisis.json"), encoding="utf-8") as f:
            row = json.load(f)["DSC0001.ARW"]
        self.assertNotIn("same_name", row["data"])
        self.assertEqual(row["data"]["name"], "DSC0001")
        q = E.list_photos(self.d)
        self.assertEqual(E.load_session(q, self.st, self.work), 1)
        for k in ("path", "name", "extras", "ev", "crops", "best", "when"):
            self.assertEqual(getattr(q[0], k), getattr(ps[0], k), k)

    def test_warns_when_the_jpg_is_from_another_camera(self):
        self.put(DSC0001_ARW=self.arw, DSC0001_JPG=self.nef_j)
        self.assertIn("es de otra cámara", self.session()[0].warn)
        self.put(DSC0001_JPG=self.arw_j)
        shutil.rmtree(self.work)
        self.assertNotIn("otra cámara", self.session()[0].warn)


class Originals(Base):
    """ZIP → quitar o borrar originales → recuperar. El XMP que comparten las dos no se pierde."""

    def setUp(self):
        super().setUp()
        self.put(DSC0001_ARW=self.arw, DSC0001_NEF=self.nef)
        self.xmp = os.path.join(self.d, "DSC0001.xmp")

    def shared(self, owner=""):
        extra = f' photoshop:SidecarForExtension="{owner}"' if owner else ""
        with open(self.xmp, "w", encoding="utf-8") as f:
            f.write(f"<x:xmpmeta><rdf:Description{extra}/></x:xmpmeta>")

    def zipped(self):
        with zipfile.ZipFile(os.path.join(self.d, E.ZIP_NAME)) as z:
            self.assertIsNone(z.testzip())
            return sorted(z.namelist())

    def files(self):
        return sorted(f for f in os.listdir(self.d) if f.startswith("DSC"))

    def contents(self):
        out = {}
        for n in self.files():
            with open(os.path.join(self.d, n), "rb") as f:
                out[n] = f.read()
        return out

    def test_both_kept_zip_trash_and_restore(self):
        self.shared()
        before = self.contents()
        ps = E.list_photos(self.d)
        z = E.archive_originals(ps, self.out, src_dir=self.d)
        self.assertEqual(self.zipped(), ["DSC0001.ARW", "DSC0001.NEF", "DSC0001.xmp"])
        gone = []
        E.trash_archived_originals(ps, z, trash=lambda paths: (gone.extend(paths), [os.remove(p) for p in paths]))
        self.assertEqual((len(gone), self.files()), (3, []))
        self.assertEqual(E.restore_originals(self.d, self.out), 3)
        self.assertEqual(self.contents(), before)

    def test_one_discarded_and_deleted_for_ever(self):
        """Se borran las descartadas: el XMP de las dos se queda porque la otra se conserva."""
        self.shared()
        for drop in (0, 1):
            ps = E.list_photos(self.d)
            ps[drop].keep = False
            self.assertNotIn(self.xmp, E.discard_files(ps, self.d))
        ps = E.list_photos(self.d)
        ps[1].keep = False                                                  # fuera la NEF
        z = E.archive_originals(ps, self.out, src_dir=self.d)
        self.assertEqual(self.zipped(), ["DSC0001.ARW", "DSC0001.xmp"])
        E.delete_discards(ps, self.d)
        self.assertEqual(self.files(), ["DSC0001.ARW", "DSC0001.xmp"])
        E.trash_archived_originals(ps[:1], z, trash=lambda paths: [os.remove(p) for p in paths])
        self.assertEqual(E.restore_originals(self.d, self.out), 2)
        self.assertTrue(os.path.exists(self.xmp))

    def test_xmp_already_only_in_the_zip_is_kept_in_the_next_one(self):
        self.shared()
        ps = E.list_photos(self.d)
        E.archive_originals(ps, self.out, src_dir=self.d)
        os.remove(self.xmp)
        ps[0].keep = False
        E.archive_originals(ps, self.out, src_dir=self.d)
        self.assertEqual(self.zipped(), ["DSC0001.NEF", "DSC0001.xmp"])

    def test_xmp_that_says_whose_it_is(self):
        self.shared("NEF")
        arw, nef = E.list_photos(self.d)
        self.assertNotIn(self.xmp, E.original_files(arw))
        self.assertIn(self.xmp, E.original_files(nef))
        nef.keep = False
        self.assertIn(self.xmp, E.discard_files([arw, nef], self.d))
        with open(self.xmp, "w", encoding="utf-8") as f:
            f.write("<crs:RawFileName>DSC0001.ARW</crs:RawFileName>")
        self.assertIn(self.xmp, E.original_files(arw))
        self.assertNotIn(self.xmp, E.original_files(nef))

    def test_sidecar_never_overwrites(self):
        ps = E.list_photos(self.d)
        for p in ps:
            p.crops = {"Original": (0, 0, 1, 1)}
        self.shared("ARW")
        self.assertEqual([os.path.basename(E.xmp_sidecar(p, self.st)) for p in ps], ["", "DSC0001.NEF.xmp"])
        self.assertEqual([E.xmp_sidecar(p, self.st) for p in ps], ["", ""])


class Library(Base):
    def test_each_delivery_points_to_its_original(self):
        from library import catalog as LC
        from library import modules as LM
        self.put(DSC0001_ARW=self.arw, DSC0001_NEF=self.nef)
        E.export_many(self.session(), self.st, self.out)
        ad = LM.EventsAdapter(tempfile.mkdtemp())
        res = ad.read(self.d)
        ref = lambda *p: LC.asset_ref(LC.asset_id(os.path.join(self.d, *p)))  # noqa: E731
        got = {(a, b) for a, k, b in res["relations"] if k == "derived_from"}
        color = ("Editadas", "Entrega", "Color")
        self.assertEqual(got, {(ref(*color, "DSC0001_ARW.jpg"), ref("DSC0001.ARW")),
                               (ref(*color, "DSC0001_NEF.jpg"), ref("DSC0001.NEF"))})

    def test_graphics_picks_the_edited_one_of_each(self):
        import graphics_magic as M
        self.put(DSC0001_ARW=self.arw, DSC0001_NEF=self.nef)
        E.export_many(self.session(), self.st, self.out)
        self.assertEqual({(r["name"], jpg_name(r["path"])) for r in M.session_photos(self.d)},
                         {("DSC0001.ARW", "DSC0001_ARW"), ("DSC0001.NEF", "DSC0001_NEF")})


if __name__ == "__main__":
    unittest.main()
