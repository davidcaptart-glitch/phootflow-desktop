"""COMIDA: la carta completa (food/menu.py), del Excel al documento de FLOW y al PDF. Platos inventados."""
import os
import shutil
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tests._qt_env  # noqa: E402,F401

import flow_store as FLS  # noqa: E402
import food.menu as M  # noqa: E402
import food.model as FM  # noqa: E402
from tests.test_food import _Base  # noqa: E402

LIST = ("Sección;Plato;Descripción;Precio;Alérgenos;Foto\nEntrantes;Croquetas;De jamón;8,5;gluten, leche;\n"
        ";Ensalada;;9;;\nPrincipales;Hamburguesa;Con queso;12.50 €;gluten, leche;Hamburguesa.jpg\n")


class TestMenu(_Base):
    def setUp(self):
        super().setUp()
        self.cfg = os.path.join(self.tmp, "cfg")
        self.doc = FM.new_project("Carta de otoño")
        FM.add_photos(self.doc, [self.photo])
        self.csv = os.path.join(self.tmp, "carta.csv")
        self.write(LIST)

    def write(self, text):
        with open(self.csv, "w", encoding="utf-8-sig") as f:
            f.write(text)

    def test_list_in_and_out(self):
        self.assertEqual(M.read_list(self.doc, self.csv)["new"], 3)
        d = self.doc["dishes"]
        self.assertEqual([x["price"] for x in d], ["8,50 €", "9,00 €", "12,50 €"])
        self.assertEqual(d[1]["section"], "Entrantes")
        self.assertEqual(d[2]["photo"], self.doc["photos"][0]["id"])
        self.assertEqual(M.price_text("s/m"), "s/m")
        self.assertEqual(M.price_text("1.200"), "1.200")
        rep = M.read_list(self.doc, M.write_list(self.doc, os.path.join(self.tmp, "sale.csv")))
        self.assertEqual((rep["new"], rep["changed"], rep["same"]), (0, 0, 3))
        self.assertIn("Un plato no tiene los alérgenos apuntados: «Ensalada».", M.issues(self.doc))
        self.assertEqual(M.add_from_photos(self.doc), 0)

    def test_mount_update_and_pdf(self):
        M.read_list(self.doc, self.csv)
        path = M.mount(self.cfg, self.doc)
        self.assertEqual(M.state(self.doc), "current")
        texts = [e.get("text") for p in FLS.read(path)["pages"] for e in p["elements"]]
        for t in ("Carta de otoño", "Entrantes", "Croquetas", "12,50 €", "Alérgenos: gluten, leche"):
            self.assertIn(t, texts)
        # nadie la ha tocado: se rehace entera, con el plato nuevo
        self.doc["dishes"].append(FM.dish({"section": "Postres", "name": "Flan", "price": "4,00 €"}))
        self.assertEqual(M.state(self.doc), "outdated")
        self.assertTrue(M.update(self.cfg, self.doc)["rebuilt"])
        # tocada en FLOW: lo hecho a mano se queda
        fl = FLS.read(path)
        el = next(e for p in fl["pages"] for e in p["elements"] if e.get("text") == "Croquetas")
        el["text"] = "Croquetas de la abuela"
        FLS.save(self.cfg, fl, path)
        self.doc["dishes"][0].update(name="Croquetas caseras", price="9,00 €")
        self.doc["dishes"].append(FM.dish({"name": "Café"}))
        rep = M.update(self.cfg, self.doc)
        self.assertEqual((rep["rebuilt"], rep["changed"], rep["by_hand"], rep["new"]),
                         (False, 1, ["Croquetas caseras"], ["Café"]))
        out = M.write_pdf(self.doc, os.path.join(self.tmp, "carta.pdf"))
        self.assertGreater(os.path.getsize(out), 1000)
        self.assertEqual([i for i in M.check_pdf(self.doc) if i["level"] == "error" and i["code"] != "dpi"], [])
        os.remove(path)
        self.assertEqual(M.state(self.doc), "missing")

    def test_long_menu_fits_the_pages(self):
        self.doc["dishes"] = [FM.dish({"section": f"Sección {i // 20}", "name": f"Plato {i}", "price": "10,00 €",
                                       "desc": "Lo que lleva este plato, con detalle. " * 3}) for i in range(120)]
        for size in M.SIZES:
            fl = M.build(self.doc, size)
            self.assertGreater(len(fl["pages"]), 1)
            bottom = fl["h"] - fl["layout"]["margins"][2] + 1
            self.assertTrue(all(e["y"] + e["h"] <= bottom for p in fl["pages"] for e in p["elements"]))
            names = [e["text"] for p in fl["pages"] for e in p["elements"] if (e.get("food") or {}).get("field") == "name"]
            self.assertEqual(names, [d["name"] for d in self.doc["dishes"]])

    def test_moved_photos(self):
        new = os.path.join(self.tmp, "Otra")
        os.makedirs(new)
        shutil.move(self.photo, new)
        self.assertEqual(len(FM.missing(self.doc)), 1)
        self.assertEqual(FM.relink(self.doc, self.tmp), 1)
        self.assertEqual(FM.missing(self.doc), [])


if __name__ == "__main__":
    unittest.main()
