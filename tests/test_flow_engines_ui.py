"""Flow: los motores sin ventana enganchados en la pestaña Elementos (flow_extras), con la distribución FlowMezcla."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401

os.environ["APPDATA"] = tempfile.mkdtemp()   # la vista no toca los documentos de verdad

import cv2  # noqa: E402
import numpy as np  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402


class TestFlowEnginesUI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qa = QApplication.instance() or QApplication([])
        import flow
        import flow_extras as FX
        import flow_layout as FLL
        cls.FX, cls.FLL = FX, FLL
        cls._info, FX._info = FX._info, lambda v, t: None      # sin ventanas modales en las pruebas
        cls.v = flow.FlowView(tempfile.mkdtemp())
        FLL.install(cls.v)
        cls.v.resize(1440, 860)

    @classmethod
    def tearDownClass(cls):
        cls.FX._info = cls._info

    def setUp(self):
        import flow_model as FM
        import flow_store as FS
        self.FM = FM
        doc = FM.new_document("Revista", FM.MULTIPAGE, preset_name="Álbum 30×30 cm", pages=4)
        self.v.load_doc(doc, FS.doc_path(self.v.cfg_dir, doc["id"]))

    def _photo(self, w, h):
        import flow_assets as FA
        p = os.path.join(tempfile.mkdtemp(), f"foto_{w}x{h}.jpg")
        cv2.imwrite(p, np.full((h, w, 3), 120, np.uint8))
        self.v.place_asset(self.v.lib.add(FA.asset_record(p)))

    def test_sections_in_elements(self):
        titles = [t for t, _ in self.v.fl_sections]
        for t in self.FX.GROUPS:
            self.assertIn(t, titles)

    def test_toc(self):
        v, doc = self.v, self.v.doc
        self.assertIsNone(self.FX.toc_dialog(v, ask=False))       # sin secciones no hay entradas
        for k, name in ((1, "Ceremonia"), (2, "Banquete"), (3, "Fiesta")):
            doc["pages"][k]["section"] = name
        v.set_page(0)
        r = self.FX.toc_dialog(v, levels=("section",), title="Índice", ask=False)
        self.assertEqual(r["entries"], 3)
        import flow_toc as FTOC
        self.assertEqual([e["text"] for e in FTOC.entries(doc, ("section",))], ["Ceremonia", "Banquete", "Fiesta"])
        self.assertTrue(any(e.get("toc") for e in doc["pages"][0]["elements"]))
        self.assertEqual(v.fx_toc_lbl.text(), "Índice al día.")
        self.FM.move_page(doc, 3, 1)
        v.commit("Mover página")
        self.assertIn("no está al día", v.fx_toc_lbl.text())
        self.FX.update_toc(v, ask=False)
        self.assertEqual(v.fx_toc_lbl.text(), "Índice al día.")
        v.undo()
        self.assertIn("no está al día", v.fx_toc_lbl.text())

    def test_table(self):
        import flow_table as FTB
        v = self.v
        t = self.FX.table_dialog(v, rows=3, cols=2)
        tid = t["id"]
        self.assertEqual(self.FX.selected_table(v), tid)
        self.FX.set_table(v, tid, [["Hora", "Qué", "Dónde"], ["12:00", "Ceremonia", "Iglesia"]], header=True)
        self.assertEqual(FTB.to_rows(v.doc, tid)[1], ["12:00", "Ceremonia", "Iglesia"])
        self.assertEqual(len(FTB.tables(v.doc)[tid]["widths"]), 3)
        cells = [e for e in FTB.elements(v.doc, tid) if e.get("type") == "text"]
        self.assertEqual(len(cells), 6)
        # escribir en una celda del lienzo pasa a la tabla al guardar el paso
        cell = next(e for e in cells if e["cell"] == [1, 1])
        cell["text"] = "Misa"
        v.commit("Editar texto")
        self.assertEqual(FTB.to_rows(v.doc, tid)[1][1], "Misa")
        # borrar todos sus elementos olvida la tabla; deshacer la devuelve
        pg = v.doc["pages"][v.page]
        pg["elements"] = [e for e in pg["elements"] if e.get("table") != tid]
        v.commit("Borrar")
        self.assertNotIn(tid, FTB.tables(v.doc))
        v.undo()
        self.assertIn(tid, FTB.tables(v.doc))

    def test_table_from_sheet(self):
        import flow_table as FTB
        p = os.path.join(tempfile.mkdtemp(), "menu.csv")
        with open(p, "w", encoding="utf-8") as f:
            f.write("Plato,Precio\nSopa,5\nPescado,12\n")
        t = self.FX.table_dialog(self.v, path=p)
        self.assertEqual(FTB.to_rows(self.v.doc, t["id"]), [["Plato", "Precio"], ["Sopa", "5"], ["Pescado", "12"]])

    def test_suggestions(self):
        v = self.v
        v.set_page(1)
        self.assertEqual(self.FX.suggestions(v), [])
        self._photo(600, 400)
        self._photo(400, 600)
        out = self.FX.suggestions(v)
        self.assertTrue(out)
        before = len(v.hist._undo) if hasattr(v.hist, "_undo") else None
        n = self.FX.apply_suggestion(v, out[0])
        self.assertEqual(n, 2)
        self.assertTrue(v.hist.can_undo())
        if before is not None:
            self.assertGreater(len(v.hist._undo), before)
        icon = self.FX._preview(v, v.page, out[0])
        self.assertFalse(icon.isNull())

    def test_baseline(self):
        import flow_baseline as FBL
        from PySide6.QtGui import QImage, QPainter
        v = self.v
        self.assertFalse(v.fx_bl_on.isChecked())
        g = self.FX.set_baseline(v, True, size=18)
        self.assertEqual(g["size"], 18.0)
        self.assertTrue(v.fx_bl_on.isChecked())
        self.assertEqual(v.fx_bl_size.value(), 18.0)
        v.add_text("body")
        el = v.doc["pages"][v.page]["elements"][-1]
        el["y"] += 3.3
        self.assertGreaterEqual(self.FX.snap_page(v), 1)
        self.assertTrue(FBL.on_grid(v.doc, v.page, el))
        img = QImage(200, 200, QImage.Format_ARGB32)
        p = QPainter(img)
        self.FX.paint_baseline(v.canvas, p, v.page, 3000)
        p.end()
        self.FX.set_baseline(v, False)
        self.assertIsNone(FBL.grid(v.doc))
        v.undo()
        self.assertIsNotNone(FBL.grid(v.doc))
        self.assertTrue(v.fx_bl_on.isChecked())

    def test_epub(self):
        import zipfile
        self._photo(400, 300)
        p = os.path.join(tempfile.mkdtemp(), "libro.epub")
        r = self.FX.export_epub(self.v, [0, 1], path=p)
        self.assertEqual(r["pages"], 2)
        self.assertIn("mimetype", zipfile.ZipFile(p).namelist())
        self.assertTrue(self.v.doc.get("epub_id"))

    def test_comments(self):
        import flow_notify as FNO
        v = self.v
        self.assertFalse(self.FX.check_comments(v))          # sin compartir no se mira Drive
        s = {"id": "s1", "name": "Revisión", "items": [{"file_id": "f1", "name": "p1.jpg"}],
             "comments": {"f1": [{"id": "c1", "author": "Ana", "text": "Más luz", "time": "2026-12-17T10:00",
                                  "replies": [], "resolved": False, "verdict": "change"}]}, "seen": {}}
        v.doc["shares"] = [s]
        self.assertEqual(FNO.unread_count(v.doc), 1)
        self.assertEqual(self.FX.mark_seen(v, s, "f1"), 1)
        self.assertEqual(FNO.unread_count(v.doc), 0)

    def _recs(self, n=8):
        import flow_assets as FA
        d = tempfile.mkdtemp()
        recs = []
        for k in range(n):
            p = os.path.join(d, f"IMG_{k:03d}.jpg")
            cv2.imwrite(p, np.full((200, 300, 3), 40 + 20 * k, np.uint8))
            r = self.v.lib.add(FA.asset_record(p, "events", "photo"))
            r["mtime"] = 1765000000 + (k if k < 4 else 180 + k) * 60      # dos momentos: pausa de 3 h
            recs.append(r)
        return recs

    def test_timeline(self):
        import flow_timeline as FTL
        v = self.v
        recs = self._recs()
        v.refresh_library()
        n0 = len(v.doc["pages"])
        r = self.FX.build_timeline(v, recs, per_page=4, title="Boda")
        self.assertEqual(r["moments"], 2)
        self.assertEqual(len(v.doc["pages"]), n0 + 1)
        self.assertEqual(v.page, r["pages"][0])
        self.assertTrue(FTL.elements(v.doc, r["id"]))
        self.assertGreater(self.FX.remove_timeline(v), 0)
        self.assertEqual(len(v.doc["pages"]), n0)
        v.undo()
        self.assertEqual(len(v.doc["pages"]), n0 + 1)

    def test_moments_in_thread(self):
        class FakeAI:
            def embed(self, rgb):
                return np.array([float(rgb.mean()), 1.0, 0.5], np.float32)

            def scores_from_embed(self, emb):
                return {"ceremonia": 0.9} if emb[0] > emb[1] * 0.3 else {"fiesta": 0.9}
        info = self.FX.analyze_moments(self.v, self._recs(4), ai=FakeAI())
        self.assertEqual(len(info), 4)
        self.assertTrue(all("emb" in x and "p" in x for x in info.values()))

    def test_story_dialog_has_ai(self):
        import flow_story_ui as SU
        dlg = SU.StoryDialog(self.v, self._recs(2))
        self.assertEqual(dlg.ai.text(), "Capítulos por momento (IA)")
        self.assertEqual(dlg.ai.isEnabled(), self.FX.moments_ready())
        dlg.order.setCurrentIndex(2)
        self.assertFalse(dlg.ai.isEnabled())

    def _video(self):
        import flow_assets as FA
        p = os.path.join(tempfile.mkdtemp(), "clip.mp4")
        w = cv2.VideoWriter(p, cv2.VideoWriter_fourcc(*"mp4v"), 10, (160, 90))
        for k in range(30):
            w.write(np.full((90, 160, 3), 8 * k, np.uint8))
        w.release()
        return self.v.lib.add(FA.asset_record(p))

    def test_video(self):
        import flow_media as FMD
        from PySide6.QtCore import QPointF
        v = self.v
        el = self.FX.place_video(v, self._video())
        self.assertTrue(FMD.is_video(el))
        self.assertIs(self.FX.selected_video(v), el)
        old = el["path"]
        self.assertTrue(self.FX.set_video(v, el, 2.0, loop=True, muted=False))
        self.assertNotEqual(el["path"], old)
        self.assertTrue(el["video"]["loop"])
        self.assertFalse(el["video"]["muted"])
        v.undo()
        el = next(e for e in v.doc["pages"][v.page]["elements"] if FMD.is_video(e))
        self.assertEqual(el["path"], old)
        codes = {i["code"] for i in self.FX.extra_issues(v.doc, "pdf")}
        self.assertIn("video_poster", codes)

        class P:                     # lo que mira video_at de la presentación
            doc, i = v.doc, v.page

            def width(self):
                return 1000

            def height(self):
                return 1000
        pw, _ = self.FM.page_size(v.doc, v.doc["pages"][v.page])
        s = 1000 / pw
        cx, cy = (el["x"] + el["w"] / 2) * s, (el["y"] + el["h"] / 2) * s
        self.assertIs(self.FX.video_at(P(), QPointF(cx, cy)), el)
        self.assertIsNone(self.FX.video_at(P(), QPointF(2, 2)))

    @unittest.skipUnless(os.path.isfile(os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts", "arial.ttf")),
                         "sin arial.ttf")
    def test_fonts_and_package(self):
        import shutil
        import zipfile
        import flow_assets as FA
        v = self.v
        ttf = os.path.join(tempfile.mkdtemp(), "mia.ttf")
        shutil.copy2(os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts", "arial.ttf"), ttf)
        rec = v.lib.add(FA.asset_record(ttf, "file"))
        got = self.FX.add_fonts(v, [rec])
        self.assertIn("Arial", got)
        self.assertIn("Arial", v.doc["fonts"])
        self.assertIn("Arial", self.FX.fonts_available(v.doc))
        v.add_text("body")
        v.doc["pages"][v.page]["elements"][-1]["font"] = "Arial"
        v.commit("Fuente")
        self.assertIn("Arial", self.FX.fonts_report(v, show=False))
        folder = os.path.join(tempfile.mkdtemp(), "pack")
        os.makedirs(folder)
        zp = os.path.join(os.path.dirname(folder), "pack.zip")
        with zipfile.ZipFile(zp, "w") as z:
            z.writestr("informe.txt", "x")
        out = self.FX.package_fonts(v, {"zip": zp, "files": []}, folder)
        self.assertEqual([os.path.basename(p) for p in out], ["mia.ttf"])
        self.assertIn("Fuentes/mia.ttf", zipfile.ZipFile(zp).namelist())
        self.assertEqual(self.FX.on_open(v), [])

    def _story(self, text="Primera frase del artículo. Segunda frase con más texto para la nota."):
        v = self.v
        v.add_story_frame()
        el = v.doc["pages"][v.page]["elements"][-1]
        import flow_text as FT
        st = FT.story_of(v.doc, el)
        FT.set_story_text(v.doc, st, text)
        v.canvas.sel = [el["id"]]
        v.commit("Texto")
        return el, st

    def test_footnotes_editor(self):
        import flow as F
        import flow_notes as FN
        from PySide6.QtGui import QTextCursor
        v = self.v
        el, st = self._story()
        dlg = F.StoryEditor(v, st)
        c = dlg.ed.textCursor()
        c.setPosition(len("Primera frase del artículo."))
        dlg.ed.setTextCursor(c)
        n2 = self.FX.insert_note(dlg, "Fuente: archivo municipal.")
        c.movePosition(QTextCursor.Start)
        c.setPosition(len("Primera"))
        dlg.ed.setTextCursor(c)
        n1 = self.FX.insert_note(dlg, "Nota primera.")
        self.assertEqual(dlg.notes_list.count(), 2)
        self.assertTrue(dlg.notes_list.item(0).text().startswith("1. Nota primera"))
        # lo que se escribe justo detrás de una llamada no entra en ella
        c = dlg.ed.textCursor()
        c.insertText("X")
        text, runs = dlg.result_text()
        calls = [r for r in runs if r.get("fn")]
        self.assertEqual([(r["t"], r["fn"], r["sup"]) for r in calls], [("1", n1, True), ("2", n2, True)])
        self.assertIn("X", text)
        FT = __import__("flow_text")
        FT.set_story_text(v.doc, st, text, runs)
        self.FX.store_notes(v.doc, st, dlg.notes)
        v.commit("Editar artículo")
        self.assertEqual([n for n, _, _ in FN.notes_list(st)], [1, 2])
        self.assertTrue(any(e.get("fn_of") for e in v.doc["pages"][v.page]["elements"]))
        # al reabrir el editor, las llamadas siguen siendo llamadas
        dlg2 = F.StoryEditor(v, st)
        self.assertEqual([r.get("fn") for r in dlg2.result_text()[1] if r.get("fn")], [n1, n2])
        self.FX.remove_note_editor(dlg2, n1)
        self.assertNotIn(n1, dlg2.notes)
        self.assertEqual([r["t"] for r in dlg2.result_text()[1] if r.get("fn")], ["1"])

    def test_footnotes_panel_and_preflight(self):
        import flow_notes as FN
        v = self.v
        el, st = self._story()
        nid = FN.add_note(v.doc, st["id"], 7, "Una nota")
        v.commit("Nota")
        self.FX.set_note(v, st, nid, "Otra nota")
        self.assertEqual(st["notes"][nid]["text"], "Otra nota")
        self.assertFalse([i for i in self.FX.extra_issues(v.doc) if i["code"] == "footnotes"])
        st["runs"] = [r for r in st["runs"] if not r.get("fn")]
        st["text"] = "".join(r["t"] for r in st["runs"])
        self.assertTrue([i for i in self.FX.extra_issues(v.doc) if i["code"] == "footnotes"])
        self.FX.remove_note(v, st, nid)
        self.assertFalse(st.get("notes"))
        v.undo()
        self.assertIn(nid, st["notes"] if st.get("notes") else v.doc["stories"][st["id"]]["notes"])

    def _wait(self, cond, secs=30.0):
        import time
        end = time.time() + secs
        while not cond() and time.time() < end:
            self.qa.processEvents()
            time.sleep(0.02)

    def _presenter_with_video(self, autoplay):
        import flow as F
        v = self.v
        el = self.FX.place_video(v, self._video())
        el["video"]["autoplay"] = autoplay
        v.commit("Vídeo")
        pr = F.Presenter(v, v.page)
        pr.resize(800, 800)
        self.qa.processEvents()
        return pr, el

    @unittest.skipUnless(__import__("flow_extras").multimedia(), "sin PySide6-Addons (QtMultimedia)")
    def test_presenter_plays_video(self):
        from PySide6.QtMultimedia import QMediaPlayer
        pr, el = self._presenter_with_video(autoplay=True)
        clip = pr._clips[el["id"]]
        self._wait(lambda: clip["player"].playbackState() == QMediaPlayer.PlayingState)
        self.assertEqual(clip["player"].playbackState(), QMediaPlayer.PlayingState)
        self.assertEqual(clip["widget"].geometry(), self.FX._screen_rect(pr, el))
        self.assertTrue(clip["audio"].isMuted())
        self.FX.play_video(pr, el)                      # clic = pausa
        self.assertEqual(clip["player"].playbackState(), QMediaPlayer.PausedState)
        pr.black = True
        self.FX.place_videos(pr)
        self.assertTrue(clip["widget"].isHidden())
        pr.go(pr.i + 1 if pr.i + 1 < len(pr.doc["pages"]) else pr.i - 1)   # otra página: se para
        self.assertFalse(getattr(pr, "_clips", {}))
        pr.close()

    @unittest.skipUnless(__import__("flow_extras").multimedia(), "sin PySide6-Addons (QtMultimedia)")
    def test_presenter_click_starts_video(self):
        pr, el = self._presenter_with_video(autoplay=False)
        self.assertFalse(getattr(pr, "_clips", {}))
        self.assertTrue(self.FX.play_video(pr, el))
        self.assertIn(el["id"], pr._clips)
        pr.close()
        self.assertFalse(getattr(pr, "_clips", {}))

    @unittest.skipUnless(__import__("flow_extras").multimedia(), "sin PySide6-Addons (QtMultimedia)")
    def test_presenter_page_to_page_videos(self):
        """De una página con vídeo a otra con vídeo, sin esperar: uno se borra mientras el otro empieza."""
        import flow as F
        from PySide6.QtMultimedia import QMediaPlayer
        v = self.v
        ids = []
        for k in (0, 1):
            v.set_page(k)
            el = self.FX.place_video(v, self._video())
            el["video"]["autoplay"] = True
            ids.append(el["id"])
        v.commit("Vídeos")
        pr = F.Presenter(v, 0)
        pr.resize(800, 800)
        self.qa.processEvents()
        for _ in range(3):
            pr.go(1)
            pr.go(0)
        pr.go(1)
        clip = pr._clips[ids[1]]
        self._wait(lambda: clip["player"].playbackState() == QMediaPlayer.PlayingState)
        self.assertEqual(list(pr._clips), [ids[1]])
        pr.close()
        pr2 = F.Presenter(v, 0)
        pr2.resize(800, 800)
        self.qa.processEvents()
        self.assertIn(ids[0], pr2._clips)
        pr2.close()

    def test_exports_counted_in_library(self):
        """P6: lo exportado se cuenta a LIBRARY derivado del .pfflow (EPUB con un exportar falso)."""
        import export_visible as EV
        import flow_epub as FEP
        calls = []
        old_note, old_exp = EV.note_exports, FEP.export
        EV.note_exports = lambda files, src=None, module="": calls.append((list(files), src, module))
        FEP.export = lambda doc, path, cache, pages=None, progress=None: {"path": path}
        try:
            out = os.path.join(tempfile.mkdtemp(), "libro.epub")
            self.FX.export_epub(self.v, [0], out)
            self.FX.note_exports(self.v, [None, out])
        finally:
            EV.note_exports, FEP.export = old_note, old_exp
        self.assertEqual(calls[0], ([out], self.v.path or None, "flow"))
        self.assertEqual(calls[1][0], [out])

    def test_video_without_multimedia(self):
        pr = type("P", (), {"doc": self.v.doc, "i": 0})()
        old = self.FX.multimedia
        self.FX.multimedia = lambda: False
        try:
            self.assertFalse(self.FX.play_video(pr, {"type": "image", "asset": "nada", "video": {}}))
        finally:
            self.FX.multimedia = old


if __name__ == "__main__":
    unittest.main()
