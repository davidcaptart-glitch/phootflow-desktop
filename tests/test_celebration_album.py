"""CELEBRATION STUDIO, álbum desde la Selección (D-328, D-330). Fotos sintéticas y carpeta de datos temporal."""
import json
import os
import unittest

import tests._qt_env  # noqa: F401
from tests.test_celebration import Tmp, fake_session

from PIL import Image

import celebration.album as CA
import celebration.curation as CU
import celebration.delivery as CD
import celebration.model as CM
import celebration.photos as PH
import flow_model as FM
import flow_store as FS
import production as PR
import ratings as RT


class Base(Tmp):
    N = {"cer": 7, "cock": 5, "baile": 4}

    def setUp(self):
        super().setUp()
        d = self.doc = CM.new_project("Marta y Javier", "boda", "2027-06-12")
        self.m = {k: CM.add(d, "moments", name=n, kind=kd, start=s, end=e) for k, n, kd, s, e in (
            ("cer", "Ceremonia", "ceremonia", "12:00", "12:59"), ("cock", "Cóctel", "coctel", "14:00", "14:59"),
            ("baile", "Primer baile", "baile", "20:00", "20:59"))}
        hour = {"cer": 12, "cock": 14, "baile": 20}
        ph = [(f"{k}{i}.jpg", f"2027-06-12T{hour[k]}:{10 + i}:00", "SONY", "ILCE-6700")
              for k, n in self.N.items() for i in range(n)]
        self.folder = fake_session(self.dir, "A", ph)
        ent = os.path.join(self.folder, "Editadas", "Entrega", "Color")
        os.makedirs(ent)
        for i, (n, *_x) in enumerate(ph):                        # todas entregadas desde Events menos una
            size = (400, 600) if i % 4 == 3 else (600, 400)
            Image.new("RGB", size, (i * 14 % 255, 120, 90)).save(os.path.join(self.folder, n))
            if n != "cer0.jpg":
                Image.new("RGB", size, (i * 14 % 255, 90, 120)).save(os.path.join(ent, n))
        self.ent = ent
        CM.link_source(d, self.folder)
        self.photos = PH.collect(d)
        self.k = {p["name"][:-4]: p["key"] for p in self.photos}
        CM.set_pick(d, [k for n, k in self.k.items() if n not in ("cer6", "cock4")], "in")
        self.before = self._bytes()

    def tearDown(self):
        now = self._bytes()
        self.assertEqual({k: now.get(k) for k in self.before}, self.before)        # originales y Events, intactos
        super().tearDown()

    def _bytes(self):
        out = {}
        for b, _d, fs in os.walk(self.folder):
            for f in fs:
                with open(os.path.join(b, f), "rb") as h:
                    out[os.path.join(b, f)] = h.read()
        return out

    def rows(self):
        return CD.rows(self.doc, self.photos, PH.assign(self.doc, self.photos))

    def all(self):
        return {r["key"]: r for r in CD.rows(dict(self.doc, selection={k: "in" for k in self.k.values()}), self.photos,
                                             PH.assign(self.doc, self.photos))}

    def scores(self):
        return CA.score_of(self.photos, CU.score(self.doc, self.photos, PH.assign(self.doc, self.photos)))

    def files(self, keys=None):
        rs = self.all()
        return CA.prepare_all(self.cfg, self.doc, [rs[k] for k in keys] if keys else self.rows())

    def make(self, **kw):
        a, e = CA.create(self.cfg, self.doc, self.rows(), self.files(), self.scores(), **kw)
        self.doc["albums"] = [e]
        return a

    def inside(self, a):
        return [a.key(e) for i in range(len(a.d["pages"])) if a.kind(i) == "photos" for e in a.frames(i)]

    def kinds(self, a):
        return [c["kind"] for c in a.changes(self.doc, self.rows(), self.all())]


class TestAlbum(Base):
    def test_crear(self):
        a = self.make()
        self.assertEqual(self.inside(a), [r["key"] for r in self.rows()])           # todas, una vez, en su orden
        self.assertEqual([c["name"] for c in a.index()], ["Ceremonia", "Cóctel", "Primer baile"])
        self.assertEqual((a.kind(0), a.title(0), a.title(0, "subtitle")), ("cover", "Marta y Javier", "12 de junio de 2027"))
        self.assertTrue(all(a.key(a.frames(c["opener"])[0]) in self.inside(a) for c in a.index()))   # sigue dentro
        self.assertFalse(any(a.touched(i) for i in range(len(a.d["pages"]))))
        self.assertEqual(self.kinds(a), [])
        b = CA.Album.open(self.cfg, CA.entry_of(CM.normalize(json.loads(json.dumps(self.doc)))))
        self.assertEqual(self.inside(b), self.inside(a))
        bad = [x for x in a.check(PR.generic_profile()) if x["code"] in ("no_bleed", "safe_area", "outside", "link_missing",
                                                                         "font_missing")]
        self.assertEqual(bad, [])

    def test_lo_calculado_es_lo_que_sale(self):
        rs, sc = self.rows(), self.scores()
        asp = {}
        for r in rs:
            w, h = CA.img_size(r["path"])
            asp[r["key"]] = w / h
        for size in (*CA.SIZES, "250x300mm"):
            for den in CA.STYLES:
                e = CA.estimate(self.doc, rs, sc, size, den, asp)
                a = self.make(size=size, density=den)
                self.assertEqual(e["pages"], len(a.d["pages"]), (size, den))
        self.assertEqual(CA.size_name("250x300mm"), "25 × 30 cm")
        self.assertEqual([round(v) for v in PR.trim_mm(self.make(size="20x20").d)], [200, 200])
        with self.assertRaises(CA.AlbumError):
            CA.size_mm("50x300mm")

    def test_sustituir(self):
        a, rs = self.make(), self.all()
        n = len(a.d["pages"])
        i = a.places()[self.k["cer1"]]
        el = next(e for e in a.frames(i) if a.key(e) == self.k["cer1"])
        j = a.replace(i, el["id"], rs[self.k["baile2"]], self.files([self.k["baile2"]]))     # ya está: se cambian
        self.assertEqual(sorted(self.inside(a)), sorted(r["key"] for r in self.rows()))
        self.assertEqual((a.places()[self.k["cer1"]], a.places()[self.k["baile2"]]), (j, i))
        self.assertIsNone(a.replace(i, el["id"], rs[self.k["cer6"]], self.files([self.k["cer6"]])))  # una que no estaba
        self.assertNotIn(self.k["baile2"], self.inside(a))
        op = a.index()[0]["opener"]
        a.replace(op, a.frames(op)[0]["id"], rs[self.k["cer3"]], self.files([self.k["cer3"]]))
        self.assertIn(self.k["cer3"], self.inside(a))                                # la apertura no la quita de dentro
        self.assertEqual(a.key(a.frames(op)[0]), self.k["cer3"])
        for _ in range(3):
            self.assertTrue(a.undo())
        self.assertFalse(a.undo())
        self.assertEqual((self.inside(a), len(a.d["pages"])), ([r["key"] for r in self.rows()], n))

    def test_rehacer_una_pagina(self):
        a = self.make()
        i = next(i for i in range(len(a.d["pages"])) if len(a.forms(i)) > 1)
        n, ks = a.form(i), [a.key(e) for e in a.frames(i)]
        self.assertGreaterEqual(n, 0)
        rest = json.dumps(a.d["pages"][:i] + a.d["pages"][i + 1:])
        a.redo_page(i, (n + 1) % len(a.forms(i)))
        self.assertEqual((a.form(i), [a.key(e) for e in a.frames(i)]), ((n + 1) % len(a.forms(i)), ks))
        self.assertEqual(json.dumps(a.d["pages"][:i] + a.d["pages"][i + 1:]), rest)
        self.assertFalse(a.touched(i))
        d = FS.read(a.path)                                          # retocada en FLOW
        next(e for e in d["pages"][i]["elements"] if e["type"] == "image")["x"] += 40
        FM.add_text(d, i, "Escrito en FLOW")
        FS.save(self.cfg, d)
        self.assertTrue(a.reload())
        self.assertTrue(a.touched(i))
        a.redo_page(i, n)
        self.assertIn("Antes de rehacer una página", [v["label"] for v in FS.versions(self.cfg, d["id"])])
        self.assertIn("Escrito en FLOW", [e.get("text") for e in a.d["pages"][i]["elements"]])

    def test_a_medias_en_flow_solo_se_mira(self):
        a = self.make()
        d = FS.read(a.path)
        d["name"] = "a medias"
        p = FS.autosave(self.cfg, d)
        os.utime(p, (os.path.getmtime(a.path) + 5,) * 2)
        saved = FS.read(a.path)
        for fn in (lambda: a.redo_page(2, 0), lambda: a.set_title(0, "x"), lambda: a.add_blank(1)):
            with self.assertRaises(CA.Busy):
                fn()
        self.assertFalse(a.undo())
        self.assertEqual(FS.read(a.path), saved)

    def test_otro_tamano_y_estilo(self):
        a = self.make()
        op = a.index()[1]["opener"]
        a.set_title(op, "Brindis en el jardín")
        a.replace(op, a.frames(op)[0]["id"], self.all()[self.k["cock3"]], self.files([self.k["cock3"]]))
        ks, pid = self.inside(a), a.d["id"]
        a.restyle("30x20", "airy", self.all(), CA.prepare_all(self.cfg, self.doc, [self.all()[k] for k in a.used()]),
                  self.scores())
        self.assertEqual((self.inside(a), a.d["id"]), (ks, pid))
        self.assertEqual([c["name"] for c in a.index()], ["Ceremonia", "Brindis en el jardín", "Primer baile"])
        self.assertEqual(a.key(a.frames(a.index()[1]["opener"])[0]), self.k["cock3"])
        self.assertGreater(a.d["w"], a.d["h"])
        self.assertTrue(a.undo())
        self.assertEqual(a.d["w"], a.d["h"])


class TestCambios(Base):
    def note(self, a, kind):
        return next(n for n in a.changes(self.doc, self.rows(), self.all()) if n["kind"] == kind)

    def leave(self, a, kind):
        a.leave(self.note(a, kind), self.doc, self.rows(), self.all())
        self.assertNotIn(kind, self.kinds(a))

    def test_seleccion(self):
        a = self.make()
        saved = json.dumps(a.d["pages"])
        CM.set_pick(self.doc, [self.k["cock4"], self.k["cer6"]], "in")
        CM.set_pick(self.doc, [self.k["cer2"]], None)
        self.assertEqual(self.kinds(a), ["new", "gone"])
        self.assertEqual(json.dumps(a.d["pages"]), saved)                              # avisar no cambia nada
        self.assertEqual(self.note(a, "new")["chapters"], [self.m["cer"]["id"], self.m["cock"]["id"]])
        pages = a.add([self.k["cock4"], self.k["cer6"]], self.doc, self.rows(), self.files(), self.scores())
        self.assertEqual(len(pages), 2)
        self.assertEqual([c["name"] for c in a.index()], ["Ceremonia", "Cóctel", "Primer baile"])
        self.assertEqual(self.kinds(a), ["gone"])
        self.leave(a, "gone")
        self.assertIn(self.k["cer2"], self.inside(a))

    def test_capitulo_nuevo_en_su_sitio(self):
        CM.set_pick(self.doc, [k for n, k in self.k.items() if n.startswith("cock")], None)
        a = self.make()
        CM.set_pick(self.doc, [self.k["cock1"], self.k["cock2"]], "in")
        a.add([self.k["cock1"], self.k["cock2"]], self.doc, self.rows(), self.files(), self.scores())
        self.assertEqual([(c["name"], c["photos"]) for c in a.index()],
                         [("Ceremonia", 6), ("Cóctel", 2), ("Primer baile", 4)])

    def test_edicion_mas_nueva(self):
        a = self.make()
        RT.write(self.all()[self.k["cer0"]]["path"], client=True, rating=5)            # ♥ y estrellas: no es edición
        self.assertEqual(self.kinds(a), [])
        with open(RT.settings_path(self.all()[self.k["cer0"]]["path"]), "w", encoding="utf-8") as f:
            json.dump({"client": True, "exposure": 1.0}, f)
        self.assertEqual(self.note(a, "edited")["keys"], [self.k["cer0"]])
        geo, old = [CA._geo(p) for p in a.d["pages"]], a.d["assets"][CA.asset_of(self.k["cer0"])]["path"]
        a.update_photos([self.k["cer0"]], self.files([self.k["cer0"]]))
        self.assertNotEqual(a.d["assets"][CA.asset_of(self.k["cer0"])]["path"], old)
        self.assertEqual([CA._geo(p) for p in a.d["pages"]], geo)
        self.assertEqual(self.kinds(a), [])

    def test_orden_y_nombres(self):
        a = self.make()
        CM.set_story(self.doc, [self.m[k]["id"] for k in ("baile", "cer", "cock")])
        CM.set_story_order(self.doc, "own")
        CM.update(self.doc, "moments", self.m["cock"]["id"], name="Aperitivo")
        self.assertEqual(self.kinds(a), ["order"])
        a.follow_story(self.doc, self.rows())
        self.assertEqual([c["name"] for c in a.index()], ["Primer baile", "Ceremonia", "Aperitivo"])
        self.assertEqual((a.kind(0), self.kinds(a)), ("cover", []))
        self.assertTrue(a.undo())                                                      # un solo paso
        self.assertEqual([c["name"] for c in a.index()], ["Ceremonia", "Cóctel", "Primer baile"])
        self.leave(a, "order")

    def test_sin_permiso_avisa_y_no_bloquea(self):
        p = CM.add(self.doc, "participants", name="Carmen Ruiz")
        p["consent"]["image"] = "no"
        self.m["baile"]["people"].append(p["id"])
        a = self.make()                                                                # se hace igual
        n = self.note(a, "person")
        self.assertEqual((n["name"], len(n["keys"]), n["sure"]), ("Carmen Ruiz", 4, False))
        CD.answer(self.doc, [self.k["baile0"]], p["id"], False)
        self.assertEqual(len(self.note(a, "person")["keys"]), 3)
        self.leave(a, "person")
        CM.update(self.doc, "participants", p["id"], consent={"image": "si"})          # lo devuelve y lo vuelve a retirar:
        CM.update(self.doc, "participants", p["id"], consent={"image": "no"})
        self.assertEqual(self.note(a, "person")["name"], "Carmen Ruiz")                # se avisa otra vez
        self.leave(a, "person")


class TestImprenta(Base):
    N = {"cer": 3, "cock": 2, "baile": 1}

    def test_pdf(self):
        a = self.make(size="20x20")
        prof = dict(PR.generic_profile(), page_multiple=2)
        n = a.missing_pages(prof)
        self.assertEqual((len(a.d["pages"]) + n) % 2, 0)
        self.assertEqual(a.missing_pages(PR.generic_profile()), 0)                     # sin pedirlo, no se impone
        if n:
            self.assertIn("pages", [x["code"] for x in a.check(prof)])
            a.add_blank(n)
        self.assertNotIn("pages", [x["code"] for x in a.check(prof)])
        out = os.path.join(self.dir, "album.pdf")
        self.assertIsNone(a.export_pdf(out, prof, progress=lambda i, t: i < 1))        # cancelar no deja nada
        self.assertEqual([f for f in os.listdir(self.dir) if f.startswith("album")], [])
        rep = a.export_pdf(out, prof)
        self.assertTrue(rep["ok"])
        self.assertEqual(rep["pages"], len(a.d["pages"]))
        self.assertTrue(all(rep["trim_pt"]))

    def test_puertas(self):
        import derechos as D
        import entitlements as EN
        import free_export as FE

        def ent(*envs):
            g = {D.env_grant(e): {} for e in envs}
            e = EN.Entitlements(g, {})
            e.allowed = lambda k, ahora=None: k in g
            return e
        self.assertEqual(CA.flow_reason(ent("events", "studio", "edits", "flow")), "")
        self.assertIn("FLOW", CA.flow_reason(ent("events", "studio", "edits")).upper())
        self.addCleanup(FE.set_source, None)
        FE.set_source(lambda: EN.Entitlements({D.env_grant(e): None for e in ("events", "studio", "edits")}, {},
                                              D.uso({"derechos": {D.env_grant(e): 1 for e in ("events", "studio", "edits")}})))
        self.assertTrue(FE.blocked("flow", FE.PRINT))                                  # FLOW, limitado…
        self.assertEqual(CA.pdf_blocked(), "")                                         # …y el PDF del álbum sale igual


class TestVista(Base):
    def setUp(self):
        super().setUp()
        import celebration.view as V
        self.v = V.CelebrationView(self.cfg)
        self.msgs, self.asked, self.yes = [], [], True
        self.v._info = self.msgs.append
        self.v._ask = lambda t, *a: self.asked.append(t) or self.yes
        self.s = self.v.album
        self.s.sync = self.v.selection.sync = True
        self.v.resize(1300, 800)
        self.v._set_doc(self.doc)
        self.doc = self.v.doc
        self.v.show_section("album")

    def tearDown(self):
        self.v.shutdown()
        self.v.deleteLater()
        super().tearDown()

    def now(self):
        return next(k for k in self.s.screens if self.s.at(k))

    def test_crear_y_volver(self):
        s = self.s
        self.assertEqual(self.now(), "create")
        self.assertIn("14 fotos · 3 capítulos", s.sum.text())
        self.assertIn("se recorta de media", s.loss.text())
        s.set_size("20x20")
        s.set_style("dense")
        pages = int(s.sum.text().split(" · ")[2].split()[0])
        s.create()
        self.assertEqual((self.now(), len(s.a.d["pages"]), s.a.info["size"]), ("album", pages, "20x20"))
        self.assertEqual(len(self.doc["albums"]), 1)
        self.assertEqual(s.list.count(), 4)
        self.assertFalse(s.c_warn.isVisibleTo(s.page))
        s.set_size("")                                                              # otro tamaño: pregunta antes
        self.yes = False
        s.create()
        self.assertEqual(s.a.info["size"], "20x20")
        self.yes = True
        s.create()
        self.assertEqual((s.a.info["size"], len(self.asked)), ("250x250mm", 2))
        s.undo()
        self.assertEqual(s.a.info["size"], "20x20")

    def test_sin_fotos(self):
        CM.set_pick(self.doc, list(self.k.values()), None)
        self.s.reload()
        self.assertTrue(self.s.c_none.isVisibleTo(self.s.page))
        self.assertFalse(self.s.c_sum.isVisibleTo(self.s.page))
        self.s.create()
        self.assertEqual(self.doc["albums"], [])

    def test_pagina_y_apertura(self):
        s = self.s
        s.create()
        i = next(i for i in range(len(s.a.d["pages"])) if len(s.a.forms(i)) > 1)
        s.open_page(i)
        self.assertEqual(self.now(), "page")
        s.redo((s.a.form(i) + 1) % len(s.a.forms(i)))
        self.assertTrue(s.a.back)
        el = s.a.frames(i)[0]
        s.pick(i, el["id"])
        other = next(t.key for t in s.swap.tiles if t.key not in [s.a.key(e) for e in s.a.frames(i)])
        s.replace(other)
        self.assertIn(other, [s.a.key(e) for e in s.a.frames(i)])
        s.go_chapter(self.m["cock"]["id"])
        self.assertEqual(self.now(), "opener")
        s.replace(self.k["cock2"])
        s.e_title.setText("Aperitivo")
        s.e_title.editingFinished.emit()
        self.assertEqual((s.a.key(s.a.frames(s.op)[0]), s.a.index()[1]["name"]), (self.k["cock2"], "Aperitivo"))
        s.spreads.grab()                                                            # se pinta sin fallos

    def test_avisos(self):
        s = self.s
        s.create()
        CM.set_pick(self.doc, [self.k["cer6"]], "in")
        s.reload()
        self.assertTrue(s.c_warn.isVisibleTo(s.page))
        s.show("notes")
        s.add_new(s.notes[0])
        self.assertEqual((self.now(), s.notes), ("album", []))
        self.assertIn(self.k["cer6"], s.a.used())

    def test_solo_las_que_pide_el_cliente(self):
        s = self.s
        self.assertFalse(s.who.isVisibleTo(s.page))                                   # sin galería ni ♥, no se ofrece
        self.doc["galleries"].append({"id": "g1", "ref": "x", "photos": []})
        for n in ("cer1", "cer2", "baile0"):
            RT.write(os.path.join(self.folder, n + ".jpg"), client=True)
        s.reload()
        self.assertTrue(s.who.isVisibleTo(s.page))
        self.assertIn("14 fotos", s.sum.text())
        s.who_b["client"].click()
        self.assertIn("3 fotos · 2 capítulos", s.sum.text())
        s.create()
        self.assertEqual(set(self.inside(s.a)), {self.k[n] for n in ("cer1", "cer2", "baile0")})
        self.assertEqual(s.notes, [])                                                 # las demás elegidas no son «nuevas»
        i = s.a.places()[self.k["cer1"]]
        s.open_page(i, next(e["id"] for e in s.a.frames(i) if s.a.key(e) == self.k["cer1"]))
        s.replace(self.k["cer4"])                                                     # elegida, sin ♥: vale y no avisa
        self.assertNotIn("gone", [n["kind"] for n in s.notes])
        s.reload()
        self.assertEqual(s.scope_k, "client")

    def test_retocada_en_flow(self):
        s = self.s
        s.create()
        i = next(i for i in range(len(s.a.d["pages"])) if len(s.a.forms(i)) > 1)
        d = FS.read(s.a.path)
        next(e for e in d["pages"][i]["elements"] if e["type"] == "image")["x"] += 30
        FS.save(self.cfg, d)
        s.reload()
        s.open_page(i)
        s.redo(0)
        self.assertTrue(s.a.touched(i) and s.c_touch.isVisibleTo(s.page))             # no la pisa sin preguntar
        s._redo_anyway()
        self.assertFalse(s.a.touched(i))

    def test_pdf(self):
        s = self.s
        s.create()
        s.open_pdf()
        self.assertTrue(any(x["code"] == "dpi" for x in s.issues))                    # fotos de prueba, pequeñas
        s.set_even(True)
        self.assertEqual(s.prof.currentText(), "Mi imprenta")
        n = s.a.missing_pages(s.profile())
        self.assertEqual((len(s.a.d["pages"]) + n) % 2, 0)
        out = os.path.join(self.dir, "a.pdf")
        s._ask_path = lambda: out
        self.yes = False
        s.save_pdf()
        self.assertFalse(os.path.exists(out))
        self.yes = True
        s.save_pdf()
        self.assertTrue(os.path.getsize(out) > 5000)
        self.assertIn("PDF guardado", self.msgs[-1])

    def test_retocar_en_flow_con_su_motivo(self):
        import derechos as D
        import entitlements as EN
        s, opened = self.s, []
        s.create()

        class Host:
            ent = EN.Entitlements({D.env_grant(e): None for e in ("events", "studio", "edits")}, {})

            def _entitlements(self):
                return self.ent

            def open_in(self, *a):
                opened.append(a)
        self.v.host = Host()
        s.open_pdf()
        self.assertFalse(s.b_flow.isEnabled())
        self.assertIn("los haces igual desde aquí", s.fl_n.text())
        self.assertTrue(s.b_save.isEnabled())
        Host.ent = EN.Entitlements({D.env_grant(e): None for e in ("events", "studio", "edits", "flow")}, {})
        s.show("pdf")
        s.b_flow.click()
        self.assertEqual(opened, [("flow", s.a.path, "ws:celebration", True)])


if __name__ == "__main__":
    unittest.main()
