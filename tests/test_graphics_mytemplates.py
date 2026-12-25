"""Plantillas propias de GRAPHICS (D-433, pieza 4: el motor). Diseños inventados."""
import os
import tempfile
import unittest

import tests._qt_env  # noqa: F401
from PySide6.QtWidgets import QApplication

import graphics_engine as G
import graphics_mytemplates as GT
import graphics_versions as GV
from tests.test_graphics_versions import _el, _poster

APP = QApplication.instance() or QApplication([])


def _read(p):
    with open(p, encoding="utf-8") as f:
        return f.read()


def poster():
    d = _poster()
    crest = G.base_el("image", 40, 40, 120, 133, name="el escudo", path="escudo.png", src="escudo.png")
    person = _el(d, "la persona")
    person.update(type="image", path="alero_07.png", src="alero_07.png")
    d["elements"].append(crest)
    G.sync_page(d)
    return d


class TestMyTemplates(unittest.TestCase):
    def setUp(self):
        self.cfg = tempfile.mkdtemp()

    def test_make_without_photos(self):
        d = poster()
        GV.add(d, "Historia", 1080, 1920)
        t = GT.make(d, "Torneo del club", "Club Ribera")
        keys = [f["key"] for f in t["fields"]]
        self.assertEqual(keys, ["title", "info", "photo", "colors", "crest", "style"])
        self.assertEqual([f["key"] for f in t["fields"] if f["locked"]], ["crest", "style"])   # de partida
        p = _el(t["design"], "la persona")
        self.assertNotIn("path", p)                                               # la foto no se guarda dentro
        self.assertEqual(p["slot"], "photo")
        self.assertEqual(_el(t["design"], "el título")["text"], "TORNEO DE INVIERNO")   # el texto, de ejemplo
        self.assertEqual(len(t["design"]["versions"]), 1)                          # con sus versiones
        self.assertEqual(len(GT.make(d, "x", with_versions=False)["design"].get("versions") or []), 0)
        self.assertEqual(t["palette"][0], "#5B2A86")
        self.assertEqual(_el(d, "la persona")["path"], "alero_07.png")             # el diseño no cambia

    def test_folders_and_library(self):
        d = poster()
        a = GT.make(d, "Torneo del club", "Club Ribera")
        b = GT.make(d, "Gracias por venir", "")
        GT.save(self.cfg, a)
        GT.save(self.cfg, b)
        GT.new_folder(self.cfg, "Bodas")
        self.assertEqual(GT.folders(self.cfg), [("Bodas", 0), ("Club Ribera", 1), ("", 1)])
        self.assertEqual([t["name"] for t in GT.all_templates(self.cfg, "Club Ribera")], ["Torneo del club"])
        c = GT.duplicate(self.cfg, a["id"])
        GT.move(self.cfg, c["id"], "Bodas")
        GT.rename(self.cfg, c["id"], "Boda")
        self.assertEqual([t["name"] for t in GT.all_templates(self.cfg, "Bodas")], ["Boda"])
        GT.remove(self.cfg, c["id"])
        self.assertEqual(len(GT.all_templates(self.cfg)), 2)

    def test_use(self):
        t = GT.make(poster(), "Torneo del club", "Club Ribera")
        d = GT.fill(t, {"title": "TORNEO DE PRIMAVERA", "info": ["SÁBADO 20 · 17:00"], "photo": "alero_19.png",
                        "colors": ["#1F7A4C", "#F4C430"], "sponsor": ""})
        self.assertNotEqual(d["id"], t["design"]["id"])
        self.assertEqual(_el(d, "el título")["text"], "TORNEO DE PRIMAVERA")
        self.assertEqual(_el(d, "la fecha")["text"], "SÁBADO 20 · 17:00")
        self.assertEqual(_el(d, "la persona")["path"], "alero_19.png")
        self.assertEqual(_el(d, "el fondo")["fill"], "#1F7A4C")                  # los colores del club
        self.assertTrue(_el(d, "el escudo")["locked"])                            # el escudo, bloqueado
        self.assertEqual(_el(t["design"], "el título")["text"], "TORNEO DE INVIERNO")   # la plantilla no cambia
        self.assertTrue(GT.fits(t, "title", "TORNEO DE PRIMAVERA"))
        self.assertFalse(GT.fits(t, "title", "UN TÍTULO MUCHÍSIMO MÁS LARGO " * 6))

    def test_change_without_touching_what_is_made(self):
        import json
        t = GT.make(poster(), "Torneo del club", "Club Ribera")
        G_dir = G.designs_dir(self.cfg)
        made = []
        for n, title in enumerate(("TORNEO DE PRIMAVERA", "TORNEO DE INVIERNO", "TORNEO DE VETERANOS")):
            d = GT.fill(t, {"title": title})
            if n == 1:
                GT.mark_delivered(d)
            if n == 2:
                GT.unlock(d)
            p = G.save(d, G_dir)
            GT.note_made(t, d, p)
            made.append(p)
        GT.save(self.cfg, t)
        new = GV.stored(t["design"])
        sponsor = G.base_el("image", 820, 1270, 140, 90, name="el patrocinador")
        new["elements"].append(sponsor)
        G.sync_page(new)
        old = GT.revise(t, new)
        self.assertEqual(GT.changes(old["design"], t["design"]), ["Entra el patrocinador, abajo a la derecha."])
        st = {os.path.basename(m["path"]): m["state"] for m in GT.made_states(self.cfg, t)}
        self.assertEqual(sorted(st.values()), ["delivered", "free", "update"])
        before = [_read(p) for p in made]
        self.assertEqual([_read(p) for p in made], before)   # cambiar no toca nada
        undo = GT.update_made(self.cfg, t, made)                                  # solo el que se puede
        self.assertEqual(len(undo), 1)
        up = G.load(made[0])
        self.assertEqual(_el(up, "el título")["text"], "TORNEO DE PRIMAVERA")    # lo rellenado se queda
        self.assertIn("el patrocinador", [e.get("name") for e in up["elements"]])
        self.assertEqual(_read(made[1]), before[1])       # el entregado, igual
        self.assertEqual(_read(made[2]), before[2])       # el suelto, igual
        GT.undo_made(undo)
        undo2 = GT.update_made(self.cfg, t, made[:2], chosen=True)                # el exportado, si se elige
        self.assertEqual(len(undo2), 2)
        GT.undo_made(undo2)
        self.assertEqual(json.loads(_read(made[0])), json.loads(before[0]))

    def test_export_import(self):
        t = GT.make(poster(), "Torneo del club", "Club Ribera")
        d = GT.fill(t, {"title": "X"})
        GT.note_made(t, d, "algo.json")
        GT.save(self.cfg, t)
        out = GT.export(t, os.path.join(self.cfg, "llevar"))
        self.assertTrue(out.endswith(GT.EXT))
        raw = _read(out)
        for word in ("alero_07", "escudo.png", "TORNEO DE INVIERNO", "algo.json"):
            self.assertNotIn(word, raw)                                           # ni fotos ni datos dentro
        a = GT.import_file(self.cfg, out)
        b = GT.import_file(self.cfg, out)
        self.assertNotEqual(a["id"], b["id"])                                     # nunca pisa
        self.assertEqual(a["folder"], "Importadas")
        self.assertEqual(_el(a["design"], "el título")["text"], "Título")


if __name__ == "__main__":
    unittest.main()


class TestCatalog(unittest.TestCase):
    """El catálogo (D-434/D-435): un archivo de datos con muchas, por oficio, buscable y de solo lectura."""

    def setUp(self):
        import json
        self.cfg = tempfile.mkdtemp()
        self.cat = tempfile.mkdtemp()
        self.old = list(GT.CATALOG_DIRS)
        GT.CATALOG_DIRS[:] = [self.cat]
        self.addCleanup(lambda: GT.CATALOG_DIRS.__setitem__(slice(None), self.old))
        with open(os.path.join(self.cat, "cartel.json"), "w", encoding="utf-8") as f:
            json.dump(poster(), f)
        entries = [{"id": f"club-{n:03d}", "name": f"Partido {n}", "design_file": "cartel.json",
                    "trade": "Clubes deportivos" if n % 2 else "Bodas", "tags": ["jornada", "fútbol"] if n % 2 else
                    ["boda", "invitación"], "locked": ["crest", "style"], "palette": ["#5B2A86", "#FF7A1A"],
                    "examples": {"photo": "ejemplo.png"}} for n in range(1, 41)]
        entries.append({"name": "sin id", "design_file": "cartel.json"})           # mal escrita: se salta
        with open(os.path.join(self.cat, "catalogo.json"), "w", encoding="utf-8") as f:
            json.dump({"format": GT.CATALOG_FORMAT, "version": 1, "templates": entries}, f)

    def test_load_trades_search(self):
        cat = GT.catalog()
        self.assertEqual(len(cat), 40)
        self.assertEqual(GT.trades(), [("Bodas", 20), ("Clubes deportivos", 20)])
        self.assertEqual(len(GT.search(self.cfg, "futbol", cat=True)), 20)          # sin tildes
        self.assertEqual(len(GT.search(self.cfg, "boda invitacion")), 20)
        self.assertEqual(GT.search(self.cfg, "", trade="Bodas", mine=False)[0]["trade"], "Bodas")
        t = GT.get(self.cfg, "club-001")
        self.assertTrue(GT.is_catalog(t))
        self.assertEqual([f["key"] for f in t["fields"] if f["locked"]], ["crest", "style"])
        self.assertEqual(t["examples"]["photo"], os.path.join(self.cat, "ejemplo.png"))
        d = GT.fill(t, {"title": "FINAL"})
        self.assertEqual(d["from_template"]["id"], "club-001")
        with self.assertRaises(OSError):
            GT.remove(self.cfg, "club-001")                                        # no se borran
        mine = GT.to_mine(self.cfg, "club-001")
        self.assertFalse(GT.is_catalog(mine))
        self.assertEqual(mine["folder"], "Clubes deportivos")
        self.assertTrue(GT.thumb_file(self.cfg, mine).endswith(".png"))

    def test_library_lazy_thumbs(self):
        import graphics
        import graphics_mytemplates_ui as GTU
        v = graphics.GraphicsView(self.cfg)
        self.addCleanup(v.shutdown)
        lib = GTU.LibraryDialog(v)
        rows = [lib.folders.item(i).text() for i in range(lib.folders.count())]
        self.assertIn("CATÁLOGO", rows)
        self.assertIn("Bodas  20", rows)
        lib.folders.setCurrentRow(rows.index("Bodas  20"))
        self.assertEqual(lib.grid.count(), 20)
        lib.resize(900, 600)
        lib.show()
        APP.processEvents()
        lib.thumbs_now()
        self.assertLess(len(lib._todo), 20)                                        # solo las que se ven
        cached = os.listdir(os.path.join(GT.folder_of(self.cfg), ".miniaturas"))
        self.assertTrue(cached)
        lib.search.setText("zzz")
        self.assertTrue(lib._typing.isActive())                                    # espera a que pares
        lib.fill()
        self.assertEqual(lib.grid.count(), 0)
        lib.hide()


class TestManyTemplates(unittest.TestCase):
    """La meta de David, 1.100: se leen una vez y la lista solo pinta lo que se ve."""

    def test_1100(self):
        import json
        import time
        import graphics
        import graphics_mytemplates_ui as GTU
        cfg, cat = tempfile.mkdtemp(), tempfile.mkdtemp()
        old = list(GT.CATALOG_DIRS)
        GT.CATALOG_DIRS[:] = [cat]
        self.addCleanup(lambda: GT.CATALOG_DIRS.__setitem__(slice(None), old))
        with open(os.path.join(cat, "cartel.json"), "w", encoding="utf-8") as f:
            json.dump(poster(), f)
        ents = [{"id": f"t-{n:04d}", "name": f"Plantilla {n}", "design_file": "cartel.json",
                 "trade": f"Oficio {n % 8}"} for n in range(1100)]
        with open(os.path.join(cat, "catalogo.json"), "w", encoding="utf-8") as f:
            json.dump({"format": GT.CATALOG_FORMAT, "version": 1, "templates": ents}, f)
        t = time.perf_counter()
        self.assertEqual(len(GT.catalog()), 1100)
        self.assertLess(time.perf_counter() - t, 10)
        t = time.perf_counter()
        GT.catalog()
        self.assertLess(time.perf_counter() - t, 0.05)                              # la segunda, de la caché
        v = graphics.GraphicsView(cfg)
        self.addCleanup(v.shutdown)
        lib = GTU.LibraryDialog(v)
        self.assertEqual(lib.grid.count(), 1100)
        lib.resize(1060, 640)
        lib.show()
        APP.processEvents()
        lib.thumbs_now()
        self.assertLess(1100 - len(lib._todo), 60)                                  # solo las que se ven
        lib.hide()
