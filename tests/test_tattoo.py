"""TATTOO STUDIO fase 2: registro de workspaces y su puerta de derechos, proyecto, almacenamiento, estilos,
miniaturas y la vista. Sin fotos reales ni red."""
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401  (offscreen + fuentes de Windows)

from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])

from PIL import Image  # noqa: E402

import derechos as D  # noqa: E402
import entitlements as EN  # noqa: E402
import tattoo.model as TM  # noqa: E402
import tattoo.store as TS  # noqa: E402
import tattoo.styles as ST  # noqa: E402
import tattoo.thumbs as TT  # noqa: E402
import vector_model as VM  # noqa: E402
import workspaces as W  # noqa: E402
from workspaces.registry import Workspace  # noqa: E402

ALL_DES = {D.GRAPHICS: None, D.VECTOR: None}


class Tmp(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.cfg = os.path.join(self.dir, "cfg")

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def png(self, name="ref.png", size=(60, 40), color=(200, 30, 30)):
        p = os.path.join(self.dir, name)
        Image.new("RGB", size, color).save(p)
        return p


class TestRegistry(unittest.TestCase):
    def setUp(self):
        self.ws = W.get("tattoo")

    def test_registered(self):
        self.assertIsNotNone(self.ws)
        self.assertIs(W.get("ws:tattoo"), self.ws)
        self.assertEqual(self.ws.env, "ws:tattoo")
        self.assertEqual(self.ws.grant, D.WS_TATTOO_ACCESS)
        self.assertEqual(set(self.ws.requires), {"graphics", "vector"})
        self.assertIn(self.ws, W.all_workspaces())
        self.assertEqual(self.ws.view_class().__name__, "TattooView")

    def test_register_validates(self):
        with self.assertRaises(ValueError):
            W.register(Workspace("Malo!", "X", "pen", "", D.WS_TATTOO_ACCESS, "WS-TATTOO"))
        with self.assertRaises(ValueError):
            W.register(Workspace("x", "X", "pen", "", "workspace.inventado.access", "WS-X"))
        with self.assertRaises(ValueError):
            W.register(Workspace("x", "X", "pen", "", D.WS_TATTOO_ACCESS, "WS-X", requires=("photoshop",)))

    def test_legacy_token_opens(self):
        self.assertTrue(W.access(self.ws, EN.Entitlements(None)).ok)

    def test_full_rights_open(self):
        self.assertTrue(W.access(self.ws, EN.Entitlements(dict(ALL_DES, **{D.WS_TATTOO_ACCESS: None}))).ok)

    def test_without_workspace_grant(self):
        acc = W.access(self.ws, EN.Entitlements(ALL_DES))
        self.assertFalse(acc.ok)
        self.assertEqual(acc.missing, [D.WS_TATTOO_ACCESS])
        self.assertEqual(acc.offer, {"PF-DES": "opcional", "PF-ALL": "incluido"})
        self.assertIn("PHOOTFLOW DESIGN", acc.message)
        self.assertIn("PHOOTFLOW COMPLETE", acc.message)
        self.assertIn("a la venta", acc.message)   # WS-TATTOO todavía con vendible = false

    def test_needs_its_environments(self):
        acc = W.access(self.ws, EN.Entitlements({D.WS_TATTOO_ACCESS: None, D.GRAPHICS: None}))
        self.assertFalse(acc.ok)
        self.assertEqual(acc.missing, [D.VECTOR])
        self.assertIn("VECTOR", acc.message)

    def test_expired_grant_closes(self):
        now = time.time()
        ent = EN.Entitlements(dict(ALL_DES, **{D.WS_TATTOO_ACCESS: now - 10}))
        self.assertFalse(W.access(self.ws, ent, ahora=now).ok)
        self.assertTrue(W.access(self.ws, ent, ahora=now - 100).ok)

    def test_no_license_closes(self):
        self.assertFalse(W.access(self.ws, EN.Entitlements({})).ok)


class TestModel(Tmp):
    def test_new_and_normalize(self):
        d = TM.new_project("Manga")
        self.assertEqual(d["format"], TM.FORMAT)
        self.assertEqual(d["designs"], [])
        self.assertEqual(d["privacy"], {"body_photos": [], "consent": None, "ai_allowed": False})
        self.assertEqual(TM.normalize(json.loads(json.dumps(d))), d)

    def test_normalize_rejects(self):
        with self.assertRaises(ValueError):
            TM.normalize({"format": "phootflow-flow"})
        with self.assertRaises(ValueError):
            TM.normalize({"format": TM.FORMAT, "version": TM.VERSION + 1})
        with self.assertRaises(ValueError):
            TM.normalize([])

    def test_normalize_cleans(self):
        d = TM.normalize({"name": "x" * 500, "client": {"alias": 3, "telefono": "600"},
                          "designs": [{"asset": "falta", "name": "huérfano"}, "basura"], "id": "../../etc"})
        self.assertEqual(len(d["name"]), 120)
        self.assertEqual(d["client"], {"alias": "3", "notes": ""})   # nada de campos que no son del modelo
        self.assertEqual(d["designs"], [])                           # sin ficha de recurso no hay diseño
        self.assertNotIn("/", d["id"])

    def test_add_design_by_reference(self):
        p = self.png()
        before = open(p, "rb").read()
        doc = TM.new_project()
        d = TM.add_design(doc, p, zone="forearm", size_mm=[50, 70])
        self.assertEqual(open(p, "rb").read(), before)   # no se toca ni se copia
        self.assertEqual(TM.design_asset(doc, d)["path"], os.path.abspath(p))
        self.assertEqual(d["zone"], "forearm")
        self.assertEqual(d["style"], doc["style"])
        self.assertIs(TM.add_design(doc, p), d)          # el mismo archivo no se añade dos veces
        self.assertEqual(len(doc["designs"]), 1)

    def test_add_design_rejects(self):
        doc = TM.new_project()
        txt = os.path.join(self.dir, "a.txt")
        open(txt, "w").write("x")
        with self.assertRaises(ValueError):
            TM.add_design(doc, txt)
        with self.assertRaises(ValueError):
            TM.add_design(doc, os.path.join(self.dir, "no.png"))

    def test_set_design_validates(self):
        doc = TM.new_project()
        d = TM.add_design(doc, self.png())
        TM.set_design(doc, d["id"], size_mm=[99999, -3], status="raro", zone="luna", name="Rosa")
        self.assertIsNone(d["size_mm"])                  # un alto de -3 mm no es un tamaño
        self.assertEqual((d["status"], d["zone"], d["name"]), ("idea", "", "Rosa"))
        TM.set_design(doc, d["id"], size_mm=[5000, 20])
        self.assertEqual(d["size_mm"], [TM.MAX_SIZE_MM, 20.0])
        with self.assertRaises(KeyError):
            TM.set_design(doc, "nada", name="x")

    def test_remove_keeps_file(self):
        p = self.png()
        doc = TM.new_project()
        d = TM.add_design(doc, p)
        self.assertTrue(TM.remove_design(doc, d["id"]))
        self.assertTrue(os.path.exists(p))
        self.assertEqual(doc["assets"], {})
        self.assertFalse(TM.remove_design(doc, d["id"]))

    def test_remove_keeps_asset_used_by_stencil(self):
        doc = TM.new_project()
        d = TM.add_design(doc, self.png())
        doc["stencils"].append({"source": d["asset"]})
        TM.remove_design(doc, d["id"])
        self.assertIn(d["asset"], doc["assets"])

    def test_links(self):
        p = self.png()
        doc = TM.new_project()
        d = TM.add_design(doc, p)
        self.assertEqual(TM.links(doc), {d["id"]: "ok"})
        time.sleep(0.05)
        Image.new("RGB", (90, 40)).save(p)
        os.utime(p, (time.time() + 5, time.time() + 5))
        self.assertEqual(TM.links(doc)[d["id"]], "modified")
        TM.accept_change(doc, d["id"])
        self.assertEqual(TM.links(doc)[d["id"]], "ok")
        moved = os.path.join(self.dir, "movida.png")
        os.replace(p, moved)
        self.assertEqual(TM.links(doc)[d["id"]], "missing")
        TM.relink(doc, d["id"], moved)
        self.assertEqual(TM.links(doc)[d["id"]], "ok")
        with self.assertRaises(ValueError):
            TM.relink(doc, d["id"], os.path.join(self.dir, "no.png"))

    def test_new_vector_design_real_size(self):
        doc = TM.new_project()
        d = TM.new_vector_design(doc, os.path.join(self.dir, "disenos"), "Rosa", 80, 120)
        rec = TM.design_asset(doc, d)
        vd = VM.load(rec["path"])
        ab = vd["artboards"][0]
        self.assertAlmostEqual(ab["w"], 80 * 96 / 25.4, 3)
        self.assertAlmostEqual(ab["h"], 120 * 96 / 25.4, 3)
        self.assertEqual(d["size_mm"], [80.0, 120.0])
        self.assertEqual((rec["kind"], rec["module"], d["origin"]["kind"]), ("vector", "vector", "manual"))
        d2 = TM.new_vector_design(doc, os.path.join(self.dir, "disenos"), "Rosa", 10, 10)
        self.assertNotEqual(TM.design_asset(doc, d2)["path"], rec["path"])   # no pisa el anterior
        with self.assertRaises(ValueError):
            TM.new_vector_design(doc, self.dir, "x", 0, 10)

    def test_pipeline(self):
        doc = TM.new_project()
        steps = {s["key"]: s["state"] for s in TM.pipeline(doc)}
        self.assertEqual(steps["design"], "next")
        self.assertEqual(steps["composition"], "unavailable")
        d = TM.add_design(doc, self.png())
        self.assertEqual(TM.pipeline(doc)[0]["state"], "done")
        TM.set_design(doc, d["id"], status="descartado")   # un diseño descartado no cuenta
        self.assertEqual(TM.pipeline(doc)[0]["state"], "next")
        self.assertEqual(TM.summary(doc)["by_status"]["descartado"], 1)


class TestStore(Tmp):
    def test_roundtrip_and_list(self):
        a = TM.new_project("A")
        b = TM.new_project("B")
        TS.save(self.cfg, a)
        time.sleep(0.02)
        TS.save(self.cfg, b)
        self.assertEqual(TS.load(self.cfg, a["id"])["name"], "A")
        self.assertEqual([p["name"] for p in TS.list_projects(self.cfg)], ["B", "A"])
        open(os.path.join(TS.projects_dir(self.cfg), "roto.txt"), "w").close()
        os.makedirs(os.path.join(TS.projects_dir(self.cfg), "vacio"))
        self.assertEqual(len(TS.list_projects(self.cfg)), 2)

    def test_recovery(self):
        d = TM.new_project("A")
        TS.save(self.cfg, d)
        self.assertIsNone(TS.recovery(self.cfg, d["id"]))
        time.sleep(0.02)
        TS.autosave(self.cfg, dict(d, name="Sin guardar"))
        rec = TS.recovery(self.cfg, d["id"])
        self.assertEqual(rec["name"], "Sin guardar")
        self.assertNotIn("autosaved", rec)
        TS.discard_recovery(self.cfg, d["id"])
        self.assertIsNone(TS.recovery(self.cfg, d["id"]))
        self.assertEqual(TS.load(self.cfg, d["id"])["name"], "A")

    def test_versions(self):
        d = TM.new_project("A")
        TS.save(self.cfg, d)
        TS.save(self.cfg, dict(d, name="B"))   # menos de VERSION_EVERY: no deja otra versión
        self.assertEqual(len(TS.versions(self.cfg, d["id"])), 1)
        TS.snapshot(self.cfg, dict(d, name="C"), "boceto aprobado")
        vs = TS.versions(self.cfg, d["id"])
        self.assertEqual(vs[0]["label"], "boceto aprobado")
        back = TS.restore_version(vs[0]["path"])
        self.assertEqual(back["name"], "C")
        self.assertNotIn("version_label", back)

    def test_duplicate(self):
        d = TM.new_project("A")
        inner = TM.new_vector_design(d, TS.designs_dir(self.cfg, d["id"]), "Rosa", 40, 40)
        outer = TM.add_design(d, self.png())
        d["privacy"]["consent"] = {"when": 1}
        TS.save(self.cfg, d)
        c = TS.duplicate(self.cfg, d)
        self.assertNotEqual(c["id"], d["id"])
        pin = TM.design_asset(c, TM.design(c, inner["id"]))["path"]
        self.assertIn(c["id"], pin)                                  # el diseño de dentro apunta a la copia
        self.assertTrue(os.path.isfile(pin))
        self.assertEqual(TM.design_asset(c, TM.design(c, outer["id"]))["path"],
                         TM.design_asset(d, outer)["path"])          # el de fuera sigue en su sitio
        self.assertIsNone(c["privacy"]["consent"])                   # el consentimiento no se copia

    def test_delete_and_restore(self):
        d = TM.new_project("A")
        TS.save(self.cfg, d)
        TS.delete(self.cfg, d["id"])
        self.assertEqual(TS.list_projects(self.cfg), [])
        gone = TS.deleted_projects(self.cfg)
        self.assertEqual(gone[0]["name"], "A")
        TS.restore_deleted(self.cfg, gone[0]["folder"])
        self.assertEqual(TS.list_projects(self.cfg)[0]["id"], d["id"])
        TS.save(self.cfg, d)
        TS.delete(self.cfg, d["id"])
        TS.save(self.cfg, d)   # otro con el mismo id ocupa su sitio: no se pisa al recuperar
        with self.assertRaises(ValueError):
            TS.restore_deleted(self.cfg, TS.deleted_projects(self.cfg)[0]["folder"])


class TestStyles(Tmp):
    def test_builtins(self):
        self.assertEqual(len(ST.BUILTIN), 14)
        for b in ST.BUILTIN:
            n = ST.normalize(b, b)
            self.assertEqual(n, b, b["id"])            # los predefinidos ya son válidos
            lo, hi = b["tools"]["stroke_range_mm"]
            self.assertTrue(lo <= b["tools"]["stroke_mm"] <= hi)
        self.assertEqual([s["id"] for s in ST.all_styles(self.cfg)], ST.BUILTIN_IDS)

    def test_normalize_clamps(self):
        s = ST.normalize({"name": "Mío", "tools": {"stroke_mm": 99, "stroke_range_mm": [3, 1], "color_mode": "bw",
                                                    "palette": ["#ff0000", "rojo"]},
                          "vectorize_profile": "inventado", "stencil": {"min_line_mm": -1, "gray": "?"}})
        t = s["tools"]
        self.assertEqual(t["stroke_range_mm"], [1.0, 3.0])
        self.assertEqual(t["stroke_mm"], 3.0)
        self.assertEqual(t["palette"], ["#000000"])            # B/N: solo negro
        self.assertEqual(s["vectorize_profile"], ST.BUILTIN[0]["vectorize_profile"])
        self.assertEqual(s["stencil"]["min_line_mm"], 0.05)
        self.assertEqual(s["id"], "mio")

    def test_override_and_reset(self):
        b = ST.get(self.cfg, "blackwork")
        ST.save_style(self.cfg, dict(b, tools=dict(b["tools"], stroke_mm=2.0)))
        s = ST.get(self.cfg, "blackwork")
        self.assertEqual(s["tools"]["stroke_mm"], 2.0)
        self.assertTrue(s["builtin"] and s["custom"])
        self.assertEqual(len(ST.all_styles(self.cfg)), 14)    # sustituye, no añade
        self.assertTrue(ST.delete_style(self.cfg, "blackwork"))
        self.assertEqual(ST.get(self.cfg, "blackwork")["tools"]["stroke_mm"], 1.2)

    def test_duplicate_and_bad_files(self):
        s = ST.duplicate(self.cfg, "fine_line", "Fine Line")
        self.assertEqual(s["id"], "fine_line_2")
        self.assertFalse(ST.get(self.cfg, "fine_line_2")["builtin"])
        open(os.path.join(ST.styles_dir(self.cfg), "roto.json"), "w").write("{no es json")
        self.assertEqual(len(ST.all_styles(self.cfg)), 15)
        self.assertFalse(ST.delete_style(self.cfg, "no_existe"))


class TestThumbs(Tmp):
    def test_vector_and_image(self):
        doc = TM.new_project()
        d = TM.new_vector_design(doc, self.dir, "Rosa", 40, 60)
        t = TT.thumbnail(self.cfg, TM.design_asset(doc, d))
        self.assertTrue(t and os.path.exists(t))
        self.assertEqual(max(Image.open(t).size), TT.SIDE)
        d2 = TM.add_design(doc, self.png(size=(400, 100)))
        t2 = TT.thumbnail(self.cfg, TM.design_asset(doc, d2))
        self.assertEqual(Image.open(t2).size, (TT.SIDE, 45))

    def test_svg_is_sanitized(self):
        p = os.path.join(self.dir, "a.svg")
        open(p, "w", encoding="utf-8").write(
            '<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="100" '
            'height="50"><script>alert(1)</script><image xlink:href="http://example.com/x.png" width="10" '
            'height="10"/><rect width="100" height="50" fill="#f00"/></svg>')
        doc = TM.new_project()
        t = TT.thumbnail(self.cfg, TM.design_asset(doc, TM.add_design(doc, p)))
        self.assertTrue(t)
        self.assertEqual(Image.open(t).size, (TT.SIDE, 90))

    def test_broken_and_missing(self):
        p = os.path.join(self.dir, "roto.svg")
        open(p, "w").write("<svg><<<")
        self.assertIsNone(TT.thumbnail(self.cfg, {"id": "x", "path": p, "kind": "vector"}))
        self.assertIsNone(TT.thumbnail(self.cfg, {"id": "y", "path": os.path.join(self.dir, "no.png"),
                                                   "kind": "image"}))

    def test_cache_follows_changes(self):
        p = self.png()
        rec = {"id": "img", "path": p, "kind": "image"}
        t1 = TT.thumbnail(self.cfg, rec)
        os.utime(p, (time.time() + 10, time.time() + 10))
        t2 = TT.thumbnail(self.cfg, rec)
        self.assertNotEqual(t1, t2)
        self.assertFalse(os.path.exists(t1))


class TestView(Tmp):
    def setUp(self):
        super().setUp()
        from PySide6.QtCore import QSettings
        import tattoo.view as TV
        self.TV = TV
        self.opened = []

        class Host:
            def open_from_flow(host, env, path):
                self.opened.append((env, path))

        self.v = TV.TattooView(self.cfg, Host())
        self.v.qs = QSettings(os.path.join(self.dir, "t.ini"), QSettings.IniFormat)

    def tearDown(self):
        self.v.close()
        self.v.deleteLater()
        super().tearDown()

    def test_empty_state(self):
        self.assertIsNone(self.v.doc)
        self.assertFalse(self.v.b_new_design.isEnabled())
        self.assertEqual(self.v.s_list.count(), 14)

    def test_styles_answer(self):
        """«Guardar» y «Usar en este proyecto» dicen lo que han hecho; sin proyecto, el segundo no se puede pulsar."""
        self.assertFalse(self.v.b_s_use.isEnabled())
        doc = TM.new_project("Manga")
        TS.save(self.cfg, doc)
        self.v.open_project(doc["id"])
        self.assertTrue(self.v.b_s_use.isEnabled())
        self.v.s_list.setCurrentRow(1)
        self.v.b_s_use.click()
        self.assertIn("usa ahora", self.v.saved_lbl.text())
        self.assertEqual(self.v.doc["style"], self.v.s_list.currentItem().data(256))
        self.v.b_s_use.click()
        self.assertIn("ya usa", self.v.saved_lbl.text())
        self.v.b_s_save.click()
        self.assertIn("guardado", self.v.saved_lbl.text())

    def test_damaged_files_in_plain_words(self):
        bad, svg = os.path.join(self.dir, "malo.pftattoo"), os.path.join(self.dir, "malo.svg")
        for p, t in ((bad, "{no"), (svg, "<svg")):
            with open(p, "w") as f:
                f.write(t)
        said = []
        with mock.patch.object(self.TV.QMessageBox, "warning", lambda *a: said.append(a[2])):
            self.assertFalse(self.v.open_path(bad))
            doc = TM.new_project("Manga")
            TS.save(self.cfg, doc)
            self.v.open_project(doc["id"])
            with mock.patch.object(self.TV.QFileDialog, "getOpenFileNames", lambda *a: ([svg], "")):
                self.v.add_files()
        self.assertIn("El archivo está dañado", said[0])
        self.assertIn("malo.svg: el SVG está dañado", said[1])
        self.assertEqual(self.v.doc["designs"], [])

    def test_counts_read_well(self):
        self.assertEqual([TM.count(n, "exportación", "exportaciones") for n in (1, 2)], ["1 exportación", "2 exportaciones"])
        self.assertEqual([TM.count(n, "diseño") for n in (0, 1)], ["0 diseños", "1 diseño"])

    def test_project_designs_undo_save(self):
        doc = TM.new_project("Manga")
        TS.save(self.cfg, doc)
        self.v.open_project(doc["id"])
        self.assertEqual(self.v.name.text(), "Manga")
        TM.new_vector_design(self.v.doc, TS.designs_dir(self.cfg, doc["id"]), "Koi", 100, 200)
        self.v._changed("Nuevo diseño")
        self.v._refresh_designs()
        self.assertEqual(self.v.d_list.count(), 1)
        self.v._set_design(zone="calf", status="aprobado")
        self.v.save_now()
        saved = TS.load(self.cfg, doc["id"])
        self.assertEqual((saved["designs"][0]["zone"], saved["designs"][0]["status"]), ("calf", "aprobado"))
        self.v.open_design()
        self.assertEqual(self.opened[0][0], "vector")
        self.v.undo()
        self.assertEqual(self.v.doc["designs"][0]["status"], "idea")
        self.v.undo()
        self.assertEqual(self.v.doc["designs"], [])
        self.v.redo()
        self.assertEqual(self.v.d_list.count(), 1)

    def test_pipeline_buttons(self):
        doc = TM.new_project("A")
        TS.save(self.cfg, doc)
        self.v.open_project(doc["id"])
        btns = [self.v.steps_row.itemAt(i).widget() for i in range(self.v.steps_row.count())]
        btns = [b for b in btns if b is not None and b.metaObject().className() == "QPushButton"]
        self.assertEqual(len(btns), len(TM.STEPS))
        self.assertEqual(btns[0].objectName(), "stepNext")
        self.assertTrue(btns[3].isEnabled())      # Stencil: ya existe


if __name__ == "__main__":
    unittest.main()
