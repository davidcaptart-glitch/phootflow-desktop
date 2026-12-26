"""PORTRAIT STUDIO, fase 7: retirar permisos, borrar copias y lo sensible fuera de Library. Drive simulado."""
import json
import os
import shutil
import unittest

import tests._qt_env  # noqa: F401
from tests.test_portrait_delivery import Base

from PIL import Image

import portrait.delivery as DV
import portrait.model as RM
import portrait.privacy as PV
import portrait.store as RS


def _delivery(self, profiles=("full", "linkedin")):
    e = DV.record(self.doc, DV.export(self.doc, self.rows(), list(profiles), faces=lambda _a: None))
    return e


class SharedTest(Base):
    def test_withdrawal_knows_what_went_out_with_it(self):
        RM.set_consent(self.doc, {"social": True, "portfolio": True})
        e = _delivery(self, ("linkedin", "web"))
        DV.publish_delivery(self.drive, self.cfg, self.doc, e)
        DV.publish_gallery(self.drive, self.cfg, self.doc, self.rows())
        self.assertEqual(len(PV.shared(self.cfg, self.doc)), 2)
        RM.set_consent(self.doc, {"social": False})
        aff = PV.affected(self.cfg, self.doc, "social")
        self.assertEqual([r["kind"] for r in aff["links"]], ["Entrega"])    # la galería para elegir no es ese uso
        self.assertEqual(len(aff["files"]), 2)
        self.assertEqual(aff["more"], ["Portfolio del fotógrafo"])
        self.assertTrue(self.shared())                                # avisar no quita nada
        self.assertEqual(PV.revoke(self.cfg, self.doc, aff["links"], self.drive, "prueba"), (1, []))
        self.assertEqual([r["kind"] for r in PV.shared(self.cfg, self.doc)], ["Galería de revisión"])
        self.assertEqual(PV.affected(self.cfg, self.doc, "casting")["links"], [])

    def test_shared_from_another_module_is_seen(self):
        from collab.transport import module_share as MS
        MS.publish(self.drive, self.cfg, "studio", self.a, "Suelta", [MS.Item(self.a, "a.jpg", source=self.a)])
        other = os.path.join(self.dir, "otra.jpg")
        Image.new("RGB", (90, 60), (1, 2, 3)).save(other)
        MS.publish(self.drive, self.cfg, "studio", other, "Ajena", [MS.Item(other, "otra.jpg", source=other)])
        rows = PV.shared(self.cfg, self.doc)
        self.assertEqual([(r["title"], r["own"]) for r in rows], [("Suelta", False)])
        self.drive.unshare = lambda _f: (_ for _ in ()).throw(OSError("sin red"))
        n, bad = PV.revoke(self.cfg, self.doc, rows, self.drive, "prueba")
        self.assertEqual((n, len(bad)), (0, 1))
        self.assertEqual(PV.shared(self.cfg, self.doc)[0]["status"]["state"], "pending")   # sigue saliendo


class CopiesTest(Base):
    def test_exact_list_never_an_original(self):
        import engine as E
        RM.set_consent(self.doc, {"social": True})
        e = _delivery(self)
        out = os.path.join(self.folder, "Editadas")
        ent = E.delivery_path(out, "a", "max", False, ["max"])
        os.makedirs(os.path.dirname(ent), exist_ok=True)
        Image.new("RGB", (30, 20)).save(ent)
        mine = os.path.join(os.path.dirname(ent), "una foto mía.jpg")   # no la hizo Events: no está en la lista
        zipf = os.path.join(out, "Originales.zip")
        for p in (mine, zipf):
            with open(p, "wb") as f:
                f.write(b"x")
        changed = e["files"][0]["path"]
        with open(changed, "ab") as f:
            f.write(b"retocada a mano")
        fake = dict(e["files"][1], path=self.b, source=self.a)         # un registro dañado que apunta a un original
        st = os.stat(self.b)
        fake.update(size=st.st_size, mtime=st.st_mtime)
        e["files"].append(fake)
        items = PV.copies(self.cfg, self.doc)
        by = {os.path.normcase(i["path"]): i for i in items}
        self.assertFalse(by[os.path.normcase(changed)]["ok"])
        self.assertEqual(by[os.path.normcase(self.b)]["why"], "es una foto original")
        self.assertTrue(by[os.path.normcase(ent)]["ok"])
        self.assertNotIn(os.path.normcase(mine), by)
        self.assertNotIn(os.path.normcase(zipf), by)
        sent = []

        def bin_(paths):
            sent.extend(paths)
            for p in paths:
                os.remove(p)
        res = PV.trash(self.cfg, self.doc, [i["path"] for i in items] + [self.a, zipf], bin_)
        for p in (self.a, self.b, self.c, zipf, mine, changed):
            self.assertTrue(os.path.isfile(p), p)
            self.assertNotIn(p, sent)
        self.assertFalse(os.path.exists(ent))
        self.assertEqual(len(res["kept"]), 4)
        self.assertEqual([f["path"] for d in self.doc["deliveries"] for f in d["files"]], [changed, self.b])
        self.assertEqual(self.doc["privacy"]["log"][-1]["action"], "copies_deleted")

    def test_a_bin_that_fails_is_told(self):
        _delivery(self, ("full",))
        paths = [i["path"] for i in PV.copies(self.cfg, self.doc)]
        res = PV.trash(self.cfg, self.doc, paths, lambda _p: (_ for _ in ()).throw(OSError("no cabe")))
        self.assertEqual((res["done"], res["kept"][0][1]), ([], "no cabe"))
        self.assertEqual(len(self.doc["deliveries"][0]["files"]), 2)

    def test_faces_of_this_session_only(self):
        import people as P
        lib = os.path.join(self.dir, "conocidas.json")
        out = os.path.join(self.folder, "Editadas")
        k = P.Known(lib)
        k.people = {"Ana": {P.session_key(out): "AA==", "otra": "AA=="}, "Luis": {P.session_key(out): "AA=="}}
        k.save()
        aj = os.path.join(out, ".phootflow", "analisis.json")
        with open(aj, encoding="utf-8") as f:
            rows = json.load(f)
        next(iter(rows.values()))["data"]["people"] = {"emb": "x"}
        with open(aj, "w", encoding="utf-8") as f:
            json.dump(rows, f)
        self.assertEqual(PV.forget_faces(self.doc, lib), 2)
        self.assertEqual(P.Known(lib).people, {"Ana": {"otra": "AA=="}})
        with open(aj, encoding="utf-8") as f:
            self.assertFalse(any(r["data"].get("people") for r in json.load(f).values()))


class ThumbsTest(unittest.TestCase):
    def test_only_what_is_seen_is_loaded(self):
        """2.000 fotos: llenar la lista no abre 2.000 miniaturas (eran 15 s)."""
        import tempfile
        from PySide6.QtCore import QSize
        from PySide6.QtWidgets import QApplication, QListWidget
        import portrait.thumbs as TH
        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "a.jpg")
            Image.new("RGB", (40, 60), (200, 10, 10)).save(p)
            asked = []

            class T(TH.Thumbs):
                def icon(self, row):
                    asked.append(row["n"])
                    return super().icon(row)
            t, w = T(), QListWidget()
            w.setViewMode(QListWidget.IconMode)
            w.setIconSize(QSize(100, 100))
            w.setGridSize(QSize(120, 140))
            w.setResizeMode(QListWidget.Adjust)
            w.setUniformItemSizes(True)
            w.resize(500, 400)
            for n in range(2000):
                w.addItem(TH.ThumbItem(t, {"n": n, "thumb": p}, str(n)))
            w.show()
            app.processEvents()
            self.assertIn(0, asked)
            self.assertLess(len(set(asked)), 60)
            old = t.icon({"n": 0, "thumb": p}).cacheKey()
            self.assertEqual(t.icon({"n": 0, "thumb": p}).cacheKey(), old)
            os.utime(p, ns=(1, 1))                                     # reanalizada en Events: se vuelve a leer
            self.assertNotEqual(t.icon({"n": 0, "thumb": p}).cacheKey(), old)
            self.assertFalse(t.icon({"n": 0, "thumb": ""}).isNull())
            w.close()


class PrivateTest(Base):
    """Lo sensible no sale de su espacio: ni Library, ni Recientes, ni Referencias de otros proyectos."""

    def names(self, cat):
        return {os.path.basename(a["path"]) for a in cat.find()}

    def test_hidden_from_library_and_back(self):
        from library import catalog as C
        from library import modules as LM
        LM.add_session(self.cfg, self.folder)
        RS.STORE.save(self.cfg, self.doc)
        cat = C.Catalog.for_cfg(self.cfg)
        try:
            cat.refresh()
            self.assertIn("a.jpg", self.names(cat))
            self.assertTrue(cat.entity(f"portrait:{self.doc['id']}"))
            aid = cat.by_path(self.a)["id"]
            cat.update_asset(aid, perms={"share": False})
            self.doc["privacy"]["sensitive"] = True
            RS.STORE.save(self.cfg, self.doc)
            self.assertNotIn("a.jpg", self.names(cat))                 # al momento, sin volver a leer
            self.assertEqual(cat.find(text="a.jpg"), [])
            cat.refresh()
            self.assertIsNone(cat.entity(f"portrait:{self.doc['id']}"))
            self.assertEqual([e for e in cat.entities() if e["type"] == "session"], [])
            self.assertFalse(cat.by_path(self.a)["perms"]["share"])    # lo que impide compartirla sigue mandando
            import recent_works as RW
            self.assertEqual([r.name for r in RW.collect(self.cfg, self.a) if r.kind == "session" or r.target == "ws:portrait"], [])
            self.doc["privacy"]["sensitive"] = False
            RS.STORE.save(self.cfg, self.doc)
            cat.refresh()
            self.assertIn("a.jpg", self.names(cat))                    # no se había borrado nada
        finally:
            cat.close()

    def test_boudoir_is_private_from_the_start(self):
        import portrait.profiles as RP
        from library import private as LP
        d = RM.new_project("B", profile=RP.builtin()["boudoir"])
        RM.link_session(d, self.folder)
        RS.STORE.save(self.cfg, d)
        self.assertTrue(LP.is_private(self.a, self.cfg))
        self.assertTrue(LP.is_private(self.folder, self.cfg))
        self.assertFalse(LP.is_private(self.folder + " 2", self.cfg))
        gone = RS.STORE.delete(self.cfg, d["id"])                      # en la papelera sigue siendo privada
        self.assertTrue(LP.is_private(self.a, self.cfg))
        RS.STORE.restore_deleted(self.cfg, gone)
        path = RS.STORE.path_of(self.cfg, d["id"])
        with open(path, "w", encoding="utf-8") as f:                   # un fallo al leer no destapa nada
            f.write("{roto")
        self.assertTrue(LP.is_private(self.a, self.cfg))

    def test_moodboard_not_offered_elsewhere(self):
        from references import model as REF
        import portrait.moodboard as MB
        ref = os.path.join(self.dir, "ref.jpg")
        Image.new("RGB", (60, 60), (9, 99, 9)).save(ref)
        RM.add_reference(self.doc, ref)
        RS.STORE.save(self.cfg, self.doc)
        MB.sync(self.doc, self.cfg)
        self.assertEqual(len(REF.search_all(self.cfg)), 1)
        self.doc["privacy"]["sensitive"] = True
        RS.STORE.save(self.cfg, self.doc)
        self.assertEqual(REF.search_all(self.cfg), [])


class PrivacyViewTest(Base):
    def setUp(self):
        super().setUp()
        from PySide6.QtCore import QSettings
        import portrait.view as VW
        self.v = VW.PortraitView(self.cfg, None, QSettings(os.path.join(self.dir, "p.ini"), QSettings.IniFormat))
        self.v.ask = False
        self.v.drive_factory = lambda: self.drive
        self.v.create_project("Ana", "corporate", client="Ana Pérez")
        self.v.link_folder(self.folder)
        self.v._set_consent("social", True)
        self.v.show_section("delivery")
        self.v.d_checks["linkedin"][0].setChecked(True)
        self.assertTrue(self.v.send_delivery())
        self.v.show_section("privacy")

    def tearDown(self):
        self.v.close()
        self.v.deleteLater()
        super().tearDown()

    def test_withdraw_and_delete_from_the_page(self):
        v = self.v
        self.assertEqual(v.pv_shared.count(), 1)
        self.assertIn("Redes sociales", v.pv_shared.item(0).text())
        seen = []
        v.choose_links = lambda aff: seen.append(aff) or aff["links"]
        v._set_consent("social", False)
        self.assertEqual(len(seen), 1)
        self.assertEqual(self.shared(), set())
        self.assertIn("ningún enlace", v.pv_shared_note.text())
        v.undo()                                                       # deshacer no reabre nada y queda escrito
        self.assertEqual(self.shared(), set())
        items = []
        v.choose_copies = lambda x: items.extend(x) or [i["path"] for i in x if i["ok"]]
        v.trash_fn = lambda ps: [shutil.move(p, self.dir) for p in ps]
        self.assertEqual(v.delete_copies(), len(items))
        self.assertTrue(os.path.isfile(self.a))
        tree = v._copies_tree(items)
        self.assertEqual(tree.topLevelItemCount(), 1)

    def test_deleting_the_project_forgets_its_faces_and_warns(self):
        import people as P
        v = self.v
        v.faces_path = os.path.join(self.dir, "conocidas.json")
        k = P.Known(v.faces_path)
        k.people = {"Ana": {P.session_key(os.path.join(self.folder, "Editadas")): "AA==", "otra": "AA=="}}
        k.save()
        said = []
        v._confirm = lambda t: said.append(t) or False
        v.delete_project()
        self.assertIsNotNone(v.doc)
        self.assertEqual(len(P.Known(v.faces_path).people["Ana"]), 2)  # cancelar no toca nada
        v._confirm = lambda t: True
        v.delete_project()
        self.assertIn("1 enlace con sus fotos sigue abierto", said[0])
        self.assertEqual(P.Known(v.faces_path).people, {"Ana": {"otra": "AA=="}})

    def test_until_and_sensitive_warning(self):
        v = self.v
        v.pv_until.setText("2020-01-01")
        v._consent_meta()
        self.assertIn("caducó", DV.profile_state(v.doc, "linkedin")[1])
        said = []
        v._warn = said.append
        v._set_sensitive(True)
        self.assertIn("sigue abierto", said[0])
        with open(RS.STORE.path_of(self.cfg, v.doc["id"]), encoding="utf-8") as f:
            self.assertTrue(json.load(f)["privacy"]["sensitive"])      # guardado ya: Library lo lee de ahí


if __name__ == "__main__":
    unittest.main()
