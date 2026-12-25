"""FLOW: STORY (maquetar con fotos), plantillas de documento e informe de revisión en PDF. Sin fotos reales."""
import os
import shutil
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))

from PIL import Image
from PySide6.QtWidgets import QApplication

import flow_assets as FA
import flow_model as FM
import flow_review as RV
import flow_share as SH
import flow_story as ST
import flow_templates as TP
import graphics_engine as G

app = QApplication.instance() or QApplication([])


def _photos(folder, n, t0=1_700_000_000, step=240, pause_after=None, pause=5000):
    recs = []
    for k in range(n):
        w, h = (90, 60) if k % 3 else (60, 90)
        p = os.path.join(folder, f"f{k:02d}.jpg")
        Image.new("RGB", (w, h), (k * 9 % 255, 90, 140)).save(p)
        t = t0 + k * step + (pause if pause_after is not None and k >= pause_after else 0)
        os.utime(p, (t, t))
        r = FA.asset_record(p, "events")
        r["meta"]["score"] = 0.3
        recs.append(r)
    return recs


def _size(path):
    with Image.open(path) as im:
        return im.size


class StoryTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_layout_prefers_least_crop(self):
        tall = [{"aspect": 2 / 3}, {"aspect": 2 / 3}]
        wide = [{"aspect": 1.5}, {"aspect": 1.5}]
        self.assertEqual(ST.best_layout(tall, 1.0)[0], "Dos en columna")
        self.assertEqual(ST.best_layout(wide, 1.0)[0], "Dos en fila")

    def test_chapters_split_on_pause(self):
        info = ST.sort_photos(ST.photo_info(_photos(self.dir, 10, pause_after=6), _size))
        chs = ST.chapters(info, gap_min=40)
        self.assertEqual([len(c["photos"]) for c in chs], [6, 4])
        self.assertTrue(all(c["name"] for c in chs))
        self.assertEqual(len(ST.chapters(info, gap_min=40, names=["Ceremonia", ""])[0]["name"]), len("Ceremonia"))

    def test_plan_uses_every_photo_once_and_heroes_alone(self):
        info = ST.photo_info(_photos(self.dir, 17), _size)
        info[5]["score"] = 5.0
        pages = ST.plan(info, 1.0, "normal", heroes=0.05)
        used = [p["id"] for pg in pages for p in pg["photos"]]
        self.assertEqual(used, [p["id"] for p in info])
        hero = next(pg for pg in pages if info[5] in pg["photos"])
        self.assertEqual(len(hero["photos"]), 1)
        self.assertTrue(all(1 <= len(pg["photos"]) <= 4 for pg in pages))

    def test_without_given_chapters_nothing_changes(self):
        import itertools
        from unittest import mock
        from tests.data import flow_story_old as OLD
        recs = _photos(self.dir, 23, pause_after=9)
        recs[4]["meta"]["score"] = 2.0

        def run(build, **kw):
            n = itertools.count()
            with mock.patch.object(FM, "new_id", lambda p="": f"{p}{next(n)}"), \
                    mock.patch.object(G, "new_id", lambda: f"e{next(n)}"), mock.patch("time.time", lambda: 1.0):
                doc = FM.new_document("Álbum", FM.MULTIPAGE, "Álbum 30×30 cm", pages=2)
                FM.add_frame(doc, 1, 100, 100, 500, 400)
                return build(doc, recs, size_of=_size, **kw), doc
        def new(**kw):
            res, doc = run(ST.build, reuse_blank=False, **kw)
            return {k: v for k, v in res.items() if k not in ("reused", "blank_left")}, doc
        for kw in ({}, {"at": 0}, {"at": 1, "density": "dense", "fill": False}, {"by": "list", "heroes": 0},
                   {"chapter_pages": False, "names": ["Uno"]}, {"gap_min": 1}):
            self.assertEqual(new(**kw), run(OLD.build, **kw), kw)

    def test_fit_fills_the_blank_pages(self):
        recs = _photos(self.dir, 60)
        doc = FM.new_document("Álbum", FM.MULTIPAGE, "Álbum 30×30 cm", pages=40)
        self.assertEqual(ST.blank_after(doc, 0), 39)
        r = ST.build(doc, recs, at=0, density="fit", size_of=_size)
        self.assertEqual(len(doc["pages"]), 40)
        self.assertLessEqual(r["blank_left"], 6)               # casi todas llenas, ninguna añadida
        used = sum(1 for pg in doc["pages"] for e in pg["elements"] if e.get("type") == "image")
        self.assertEqual(used, 60)
        doc = FM.new_document("Álbum", FM.MULTIPAGE, "Álbum 30×30 cm", pages=5)   # no caben: las más llenas
        r = ST.build(doc, recs, at=0, density="fit", size_of=_size)
        self.assertEqual(r["blank_left"], 0)
        self.assertGreater(len(doc["pages"]), 5)

    def test_blank_pages_are_used_first(self):
        recs = _photos(self.dir, 12)
        doc = FM.new_document("Álbum", FM.MULTIPAGE, "Álbum 30×30 cm", pages=40)
        r = ST.build(doc, recs, at=0, size_of=_size)
        self.assertEqual(len(doc["pages"]), 40)                # no añade: usa las que había en blanco
        self.assertEqual(r["reused"], len(r["pages"]))
        self.assertEqual(r["blank_left"], 39 - r["reused"])
        self.assertFalse(doc["pages"][0]["elements"])          # la de `at` no se toca
        self.assertTrue(all(doc["pages"][i]["elements"] for i in r["pages"]))
        doc = FM.new_document("Álbum", FM.MULTIPAGE, "Álbum 30×30 cm", pages=3)
        r = ST.build(doc, recs, at=0, size_of=_size)
        self.assertEqual(r["reused"], 2)                        # usa las 2 y añade el resto
        self.assertEqual(len(doc["pages"]), 1 + len(r["pages"]))

    def test_given_chapters_keep_their_order_and_names(self):
        recs = _photos(self.dir, 9)
        doc = FM.new_document("Álbum", FM.MULTIPAGE, "Álbum 30×30 cm", pages=1)
        given = [{"name": "Fiesta", "recs": recs[8:4:-1]}, {"name": "Ceremonia", "recs": recs[:5]}]
        r = ST.build(doc, [], given=given, size_of=_size)
        used = [e["asset"] for pg in doc["pages"] for e in pg["elements"] if e["type"] == "image"]
        self.assertEqual(used, [x["id"] for c in given for x in c["recs"]])       # ni por hora ni por pausas
        self.assertEqual([pg["section"] for pg in doc["pages"] if pg["id"] in r["chapter_of"]],
                         [given[n]["name"] for n in r["chapter_of"].values()])
        self.assertEqual((r["chapters"], r["photos"]), (2, 9))
        seen = []
        one = FM.new_document("Álbum", FM.MULTIPAGE, "Álbum 30×30 cm", pages=1)
        ST.build(one, [], given=given[:1], size_of=_size, chapter_page=lambda d, i, c: seen.append((i, c["name"])))
        self.assertEqual(seen, [(1, "Fiesta")])                                   # abre aunque sea el único
        self.assertEqual(one["pages"][1]["elements"], [])

    def test_build_adds_chapter_pages_inside_margins(self):
        doc = FM.new_document("Álbum", FM.MULTIPAGE, "Álbum 30×30 cm", pages=1)
        info = ST.build(doc, _photos(self.dir, 12, pause_after=7), at=0, size_of=_size)
        self.assertEqual(info["chapters"], 2)
        self.assertEqual(info["photos"], 12)
        titles = [i for i in info["pages"] if not any(e["type"] == "image" for e in doc["pages"][i]["elements"])]
        self.assertEqual(len(titles), 2)
        frames = [(i, e) for i in info["pages"] for e in doc["pages"][i]["elements"] if e["type"] == "image"]
        self.assertEqual(len(frames), 12)
        for i, e in frames:
            x, y, w, h = ST.area(doc, i)
            self.assertGreaterEqual(e["x"], x - 0.01)
            self.assertLessEqual(e["x"] + e["w"], x + w + 0.01)
            self.assertIn(e["asset"], doc["assets"])
        self.assertEqual(len({doc["pages"][i]["section"] for i in info["pages"]}), 2)

    def test_fill_template_frames_first(self):
        doc = TP.create("album_boda")
        empty = len(ST.empty_frames(doc))
        self.assertGreater(empty, 10)
        n0 = len(doc["pages"])
        info = ST.build(doc, _photos(self.dir, empty + 3), at=0, size_of=_size)
        self.assertEqual(info["filled"], empty)
        self.assertEqual(ST.empty_frames(doc), [])
        self.assertEqual(info["photos"], empty + 3)
        self.assertGreater(len(doc["pages"]), n0)


class TemplatesTest(unittest.TestCase):
    def test_every_template_builds_and_renders(self):
        cache = G.ImageCache()
        for tid, name, group, hint, _ in TP.TEMPLATES:
            with self.subTest(tid):
                self.assertIn(group, TP.GROUPS)
                doc = TP.create(tid, "Prueba")
                self.assertEqual(doc["name"], "Prueba")
                FM.normalize(doc)
                img = __import__("flow_render").render_page(doc, 0, cache, 0.05, opaque=True)
                self.assertFalse(img.isNull())
                for s in doc.get("stories", {}).values():
                    self.assertFalse(s.get("overflow"), f"{tid}: el texto de ejemplo no cabe")

    def test_merge_templates_have_fields(self):
        import flow_merge as MG
        for tid in ("credenciales", "diploma"):
            doc = TP.create(tid)
            texts, images = MG.fields_in(doc)
            self.assertIn(MG._key("Nombre"), texts)
        self.assertEqual(MG.fields_in(TP.create("credenciales"))[1], {MG._key("Foto")})


class ReviewPdfTest(unittest.TestCase):
    def _share(self):
        doc = TP.create("propuesta")
        s = SH.new_share(doc, "review", "Propuesta")
        s["items"] = SH.review_items(doc)
        for k, it in enumerate(s["items"]):
            it["file_id"] = f"f{k}"
        s["comments"] = {
            "f0": [{"id": "a", "author": "Ana", "text": "Perfecto", "time": "2026-12-14T18:03:00Z",
                    "resolved": False, "verdict": "approve", "replies": []}],
            "f2": [{"id": "b", "author": "Luis", "text": "Cambia el precio " * 80, "time": "2026-12-14T19:10:00.000Z",
                    "resolved": False, "verdict": "change",
                    "replies": [{"author": "", "me": True, "text": "Hecho"}]}]}
        return doc, s

    def test_entries_and_filter(self):
        doc, s = self._share()
        self.assertEqual([e["status"] for e in RV.entries(doc, s)], ["approved", "pending", "changes", "pending"])
        self.assertEqual(len(RV.entries(doc, s, ("changes",))), 1)
        self.assertTrue(RV._when("2026-12-14T18:03:00Z").startswith("14/12/2026"))

    def test_pdf_and_preview(self):
        doc, s = self._share()
        d = tempfile.mkdtemp()
        try:
            path = os.path.join(d, "r.pdf")
            self.assertEqual(RV.export_pdf(doc, s, path, G.ImageCache()), 4)
            with open(path, "rb") as f:
                self.assertEqual(f.read(5), b"%PDF-")
            pages = RV.preview_pages(doc, s, G.ImageCache(), width=300)
            self.assertGreaterEqual(len(pages), 5)       # portada + 4 (el comentario largo puede añadir otra)
            self.assertEqual(len(RV.preview_pages(doc, s, G.ImageCache(), ("changes",), 300)), 2)
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_gallery_photo_missing_does_not_fail(self):
        doc, _ = self._share()
        s = SH.new_share(doc, "gallery", "Galería")
        s["items"] = [{"key": "x", "name": "x.jpg", "src": "no/existe.jpg", "file_id": "z"}]
        self.assertEqual(len(RV.preview_pages(doc, s, G.ImageCache(), width=300)), 2)


if __name__ == "__main__":
    unittest.main()
