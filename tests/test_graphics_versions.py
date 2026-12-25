"""Versiones dentro del mismo diseño (D-433, pieza 1: motor sin Qt). Diseños inventados."""
import copy
import json
import os
import tempfile
import unittest

import tests._qt_env  # noqa: F401
from PySide6.QtWidgets import QApplication

import graphics_engine as G
import graphics_versions as GV

APP = QApplication.instance() or QApplication([])


def _poster():
    d = G.new_design(1000, 1400, "px", name="Torneo de invierno")
    title = G.text_el(d, "TORNEO DE INVIERNO", "title", name="el título")
    date = G.text_el(d, "SÁBADO 16 · 10:00", "body", name="la fecha")
    date["y"] = 1200
    bg = G.base_el("shape", 0, 0, 1000, 1400, name="el fondo", fill="#5B2A86")
    person = G.base_el("shape", 300, 500, 400, 850, name="la persona", fill="#FF7A1A")
    d["elements"] = [bg, title, person, date]
    G.sync_page(d)
    return d


def _el(d, name):
    return next(e for e in GV._elements(d) if e.get("name") == name)


class TestVersions(unittest.TestCase):
    def test_add_and_view(self):
        d = _poster()
        v = GV.add(d, "Historia", 1080, 1920)
        self.assertEqual(GV.status(d, v["id"])["state"], "ok")
        vw = GV.view(d, v["id"])
        self.assertEqual((vw["w"], vw["h"]), (1080, 1920))
        self.assertEqual(len(vw["elements"]), 4)
        self.assertNotIn("versions", vw)
        self.assertEqual(_el(vw, "el título")["text"], "TORNEO DE INVIERNO")     # el contenido, común
        self.assertEqual((d["w"], d["h"]), (1000, 1400))                         # la principal no cambia
        self.assertEqual(GV.only_geometry(GV.view(d, GV.MAIN), vw), [])          # D-426: solo sitio y tamaño

    def test_capture_content_is_common_place_is_own(self):
        d = _poster()
        v = GV.add(d, "Cuadrado", 1080, 1080)
        w = GV.add(d, "A3", 2970, 4200)
        vw = GV.view(d, v["id"])
        _el(vw, "la persona")["x"] += 200                                         # sitio: solo aquí
        _el(vw, "el título")["text"] = "TORNEO DE PRIMAVERA"                     # texto: en todas
        _el(vw, "el fondo")["fill"] = "#1F7A4C"                                   # color: en todas
        ch = GV.capture(d, v["id"], vw)
        self.assertIn(_el(d, "la persona")["id"], ch["place"])
        self.assertEqual(_el(d, "el título")["text"], "TORNEO DE PRIMAVERA")
        self.assertEqual(_el(d, "el fondo")["fill"], "#1F7A4C")
        self.assertEqual(_el(d, "la persona")["x"], 300)                          # la principal, en su sitio
        a3 = GV.view(d, w["id"])
        self.assertEqual(_el(a3, "el título")["text"], "TORNEO DE PRIMAVERA")
        self.assertEqual(_el(GV.view(d, v["id"]), "la persona")["x"], _el(vw, "la persona")["x"])

    def test_own_text(self):
        d = _poster()
        v = GV.add(d, "Historia", 1080, 1920)
        tid = _el(d, "el título")["id"]
        GV.set_own_text(d, v["id"], tid, True)
        vw = GV.view(d, v["id"])
        _el(vw, "el título")["text"] = "TORNEO"
        GV.capture(d, v["id"], vw)
        self.assertEqual(_el(d, "el título")["text"], "TORNEO DE INVIERNO")      # las demás, igual
        self.assertEqual(_el(GV.view(d, v["id"]), "el título")["text"], "TORNEO")
        self.assertEqual(GV.own_texts(d, v["id"]), [tid])                         # marcado
        _el(d, "el título")["text"] = "COPA"                                      # cambiar en la principal
        self.assertEqual(_el(GV.view(d, v["id"]), "el título")["text"], "TORNEO")
        GV.set_own_text(d, v["id"], tid, False)                                   # vuelve a ser el de todas
        self.assertEqual(_el(GV.view(d, v["id"]), "el título")["text"], "COPA")

    def test_behind_and_update(self):
        d = _poster()
        v = GV.add(d, "Historia", 1080, 1920)
        vw = GV.view(d, v["id"])
        _el(vw, "la persona")["x"] = 40                                           # movida a mano
        GV.capture(d, v["id"], vw)
        sponsor = G.base_el("image", 800, 1250, 150, 100, name="el patrocinador")
        d["elements"].append(sponsor)
        G.sync_page(d)
        GV.note_added(d, [sponsor["id"]], when=1766661000.0)
        st = GV.status(d, v["id"])
        self.assertEqual(st["state"], "behind")
        self.assertEqual([m["label"] for m in st["missing"]], ["el patrocinador"])
        self.assertIn("Falta el patrocinador: lo añadiste al diseño a las", GV.reason(st["missing"][0]))
        self.assertNotIn(sponsor["id"], [e["id"] for e in GV.view(d, v["id"])["elements"]])
        self.assertEqual(GV.behind(d), [v])
        before = GV.view(d, v["id"])
        self.assertEqual(GV.update(d, v["id"]), [sponsor["id"]])
        after = GV.view(d, v["id"])
        self.assertEqual(_el(after, "la persona")["x"], 40)                       # lo tuyo, donde lo pusiste
        self.assertIn(sponsor["id"], [e["id"] for e in after["elements"]])
        self.assertEqual(GV.status(d, v["id"])["state"], "ok")
        self.assertEqual([x for x in GV.only_geometry(before, after) if not x.get("keys") == ["añadido"]], [])

    def test_added_in_a_version_and_removed_here(self):
        d = _poster()
        v = GV.add(d, "Historia", 1080, 1920)
        w = GV.add(d, "Cuadrado", 1080, 1080)
        vw = GV.view(d, v["id"])
        extra = G.text_el(vw, "¡Te esperamos!", "body", name="el lema")
        vw["elements"].append(extra)
        vw["elements"] = [e for e in vw["elements"] if e.get("name") != "la fecha"]
        G.sync_page(vw)
        ch = GV.capture(d, v["id"], vw)
        self.assertEqual(ch["added"], [extra["id"]])
        self.assertIn(extra["id"], [e["id"] for e in GV._elements(d)])            # entra en el diseño común
        self.assertEqual(GV.status(d, w["id"])["state"], "behind")                # y las demás lo notan
        self.assertEqual(GV.status(d, v["id"])["state"], "ok")
        self.assertNotIn("la fecha", [e.get("name") for e in GV.view(d, v["id"])["elements"]
                                      if not e.get("hidden")])
        self.assertIn("la fecha", [e.get("name") for e in GV._elements(d)])       # solo deja de verse aquí

    def test_deleted_and_old_designs(self):
        d = _poster()
        old = copy.deepcopy(d)
        self.assertEqual(GV.view(old, GV.MAIN)["w"], 1000)                        # sin versiones, igual
        v = GV.add(d, "Historia", 1080, 1920)
        folder = tempfile.mkdtemp()
        path = G.save(d, folder)
        # una versión antigua de PhootFlow: no conoce la clave, la guarda tal cual y borra la fecha
        with open(path, encoding="utf-8") as f:
            raw = json.load(f)
        raw["pages"][0]["elements"] = [e for e in raw["pages"][0]["elements"] if e.get("name") != "la fecha"]
        raw["elements"] = raw["pages"][0]["elements"]
        with open(path, "w", encoding="utf-8") as f:
            json.dump(raw, f)
        d2 = G.load(path)
        self.assertEqual(len(d2["versions"]), 1)
        gone = GV.clean(d2)
        self.assertEqual(len(gone), 1)
        self.assertEqual(GV.status(d2, v["id"])["state"], "ok")
        self.assertEqual(len(GV.view(d2, v["id"])["elements"]), 3)
        GV.remove(d2, v["id"])
        self.assertNotIn("versions", d2)                                          # vuelve a ser como antes

    def test_only_geometry_flags_content(self):
        d = _poster()
        a = GV.view(d, GV.MAIN)
        b = copy.deepcopy(a)
        _el(b, "el título")["color"] = "#FF0000"
        _el(b, "la persona")["x"] = 0
        bad = GV.only_geometry(a, b)
        self.assertEqual([(x["label"], x["keys"]) for x in bad], [("el título", ["color"])])

    def test_multipage(self):
        d = _poster()
        G.add_page(d, duplicate_current=True)
        v = GV.add(d, "Historia", 1080, 1920)
        vw = GV.view(d, v["id"])
        self.assertEqual([len(p["elements"]) for p in vw["pages"]], [4, 4])
        self.assertEqual(GV.status(d, v["id"])["state"], "ok")


if __name__ == "__main__":
    unittest.main()


class TestRelayout(unittest.TestCase):
    """D-433, pieza 2: recolocar por formato (persona, título, logo, fondo) y solo sitio y tamaño (D-426)."""

    def poster(self):
        import graphics_relayout as GR  # noqa: F401
        d = _poster()
        crest = G.base_el("image", 40, 40, 120, 133, name="el escudo")
        place = G.text_el(d, "Pabellón Municipal", "body", name="el lugar")
        place["y"] = 1300
        d["elements"] += [crest, place]
        G.sync_page(d)
        return d

    def test_roles(self):
        import graphics_relayout as GR
        d = self.poster()
        rl = {_el(d, n)["id"]: r for n, r in (("el fondo", "bg"), ("el título", "title"), ("la persona", "person"),
                                              ("la fecha", "info"), ("el lugar", "info"), ("el escudo", "logo"))}
        self.assertEqual(GR.roles(d), rl)
        _el(d, "el lugar")["role"] = "sponsor"                                    # lo escrito manda
        self.assertEqual(GR.roles(d)[_el(d, "el lugar")["id"]], "sponsor")

    def test_tall_story_rules(self):
        import graphics_relayout as GR
        d = self.poster()
        v = GV.add(d, "Historia", 1080, 1920, placer=GR.placer())
        vw = GV.view(d, v["id"])
        crest, title, person = _el(vw, "el escudo"), _el(vw, "el título"), _el(vw, "la persona")
        self.assertAlmostEqual(crest["x"], 55, delta=1)
        self.assertAlmostEqual(GR._ink(title)[1], 415, delta=2)                  # el título, a la altura aprobada
        self.assertAlmostEqual(person["y"] + person["h"], 1920 - 205, delta=1)   # en el suelo
        self.assertGreaterEqual(person["y"], GR._ink(title)[3])                  # sin tapar el título
        bg = _el(vw, "el fondo")
        self.assertEqual((bg["w"], bg["h"]), (1080, 1920))                        # el fondo llena
        for e in vw["elements"]:
            x0, y0, x1, y1 = GR._ink(e)
            self.assertTrue(-1 <= x0 and x1 <= 1081 and -1 <= y0 and y1 <= 1921, e.get("name"))

    def test_wide_person_right_or_center(self):
        import graphics_relayout as GR
        d = self.poster()
        right = GV.view(d, GV.add(d, "Cartel", 1600, 1200, placer=GR.placer())["id"])
        p = _el(right, "la persona")
        self.assertGreater(p["x"], 800)                                           # a la derecha
        self.assertLess(GR._ink(_el(right, "el título"))[2], p["x"] + 1)
        mid = GV.view(d, GV.add(d, "Centrada", 1600, 1200, placer=GR.placer("center"))["id"])
        p = _el(mid, "la persona")
        self.assertAlmostEqual(p["x"] + p["w"] / 2, 800, delta=2)
        self.assertEqual(GR.describe(d, 1600, 1200)[0], ("La persona", "a la derecha y más grande"))

    def test_only_position_and_size(self):
        import graphics_relayout as GR
        d = self.poster()
        for w, h, lay in ((1080, 1920, "auto"), (1080, 1080, "auto"), (1080, 1350, "right"), (2970, 4200, "auto"),
                          (1600, 1200, "auto"), (1920, 1080, "center")):
            self.assertEqual(GR.check(d, w, h, lay), [], (w, h, lay))
        self.assertEqual(_el(d, "la persona")["x"], 300)                          # el diseño no cambia

    def test_update_with_placer_keeps_hand_moves(self):
        import graphics_relayout as GR
        d = self.poster()
        v = GV.add(d, "Historia", 1080, 1920, placer=GR.placer())
        vw = GV.view(d, v["id"])
        _el(vw, "la persona")["x"] = 33
        GV.capture(d, v["id"], vw)
        sponsor = G.base_el("image", 820, 1270, 140, 90, name="el patrocinador")
        d["elements"].append(sponsor)
        G.sync_page(d)
        self.assertEqual(GV.update(d, v["id"], placer=GR.placer()), [sponsor["id"]])
        vw = GV.view(d, v["id"])
        self.assertEqual(_el(vw, "la persona")["x"], 33)
        s = _el(vw, "el patrocinador")
        self.assertGreater(s["x"], 540)                                           # en la esquina de abajo
        self.assertGreater(s["y"], 1500)


class TestActiveVersion(unittest.TestCase):
    """La ventana edita la versión en el mismo diseño: un historial, un deshacer; en el disco, siempre la principal."""

    def test_activate_edit_deactivate(self):
        d = _poster()
        v = GV.add(d, "Historia", 1080, 1920)
        GV.activate(d, v["id"])
        self.assertEqual(GV.active(d), v["id"])
        self.assertEqual((d["w"], d["h"]), (1080, 1920))
        _el(d, "la persona")["x"] = 12                                            # sitio: de esta versión
        _el(d, "el fondo")["fill"] = "#123456"                                    # color: de todas
        tid = _el(d, "el título")["id"]
        GV.set_own_text_active(d, tid, True)
        _el(d, "el título")["text"] = "TORNEO"                                    # solo en esta
        disk = GV.stored(d)
        self.assertEqual((disk["w"], disk["h"]), (1000, 1400))                    # en el disco, la principal
        self.assertNotIn("version_active", disk)
        self.assertEqual(_el(disk, "el título")["text"], "TORNEO DE INVIERNO")
        self.assertEqual(_el(disk, "la persona")["x"], 300)
        GV.deactivate(d)
        self.assertEqual((d["w"], d["h"]), (1000, 1400))
        self.assertEqual(_el(d, "la persona")["x"], 300)
        self.assertEqual(_el(d, "el fondo")["fill"], "#123456")
        self.assertEqual(_el(d, "el título")["text"], "TORNEO DE INVIERNO")
        vw = GV.view(d, v["id"])
        self.assertEqual(_el(vw, "la persona")["x"], 12)
        self.assertEqual(_el(vw, "el título")["text"], "TORNEO")
        GV.activate(d, v["id"])                                                   # y de nuevo, igual
        self.assertEqual(_el(d, "el título")["text"], "TORNEO")
        GV.set_own_text_active(d, tid, False)
        self.assertEqual(_el(d, "el título")["text"], "TORNEO DE INVIERNO")

    def test_behind_is_hidden_while_editing_and_update(self):
        d = _poster()
        v = GV.add(d, "Historia", 1080, 1920)
        s = G.base_el("image", 820, 1270, 140, 90, name="el patrocinador")
        d["elements"].append(s)
        G.sync_page(d)
        GV.activate(d, v["id"])
        self.assertTrue(_el(d, "el patrocinador")["hidden"])                      # no se inventa dónde va
        self.assertEqual(GV.status(d, v["id"])["state"], "behind")
        GV.update(d, v["id"])
        self.assertEqual(GV.active(d), v["id"])
        self.assertFalse(_el(d, "el patrocinador")["hidden"])
        GV.deactivate(d)
        self.assertFalse(_el(d, "el patrocinador").get("hidden"))                # en la principal se ve

    def test_added_while_editing_goes_to_main_scaled(self):
        d = _poster()
        v = GV.add(d, "Cuadrado", 500, 700)
        w = GV.add(d, "Historia", 1080, 1920)
        GV.activate(d, v["id"])
        lema = G.base_el("shape", 100, 100, 50, 50, name="el lema")
        d["elements"].append(lema)
        G.sync_page(d)
        GV.deactivate(d)
        e = _el(d, "el lema")
        self.assertAlmostEqual(e["w"], 100, delta=0.5)                            # a la escala de la principal
        self.assertEqual(GV.status(d, v["id"])["state"], "ok")
        self.assertEqual(GV.status(d, w["id"])["state"], "behind")


class TestDoubtsAndOldApp(unittest.TestCase):
    """D-433: los papeles dudosos se dicen y se cambian; un PhootFlow anterior abre y guarda sin perder versiones."""

    def test_doubts(self):
        import graphics_relayout as GR
        d = _poster()
        self.assertEqual(GR.doubts(d), [])                     # «la persona» por su nombre: no hay duda
        _el(d, "la persona")["name"] = ""
        star = G.base_el("shape", 500, 700, 60, 60, name="la estrella")
        d["elements"].append(star)
        G.sync_page(d)
        got = {x["label"]: x["role"] for x in GR.doubts(d)}
        self.assertEqual(got.get("la estrella"), "free")
        self.assertIn("person", got.values())                  # por tamaño: se avisa
        GR.set_role(d, star["id"], "badge")
        self.assertEqual(GR.roles(d)[star["id"]], "badge")     # lo elegido manda
        self.assertNotIn("la estrella", {x["label"] for x in GR.doubts(d)})

    def test_old_app_keeps_versions(self):
        import json
        import tempfile
        d = _poster()
        GV.add(d, "Historia", 1080, 1920)
        folder = tempfile.mkdtemp()
        p = G.save(GV.stored(d), folder)
        old = G.load(p)                                         # lo que hace una versión anterior: cargar,
        old["elements"][0]["fill"] = "#112233"                  # cambiar algo y guardar el diseño entero
        G.save(old, folder)
        with open(p, encoding="utf-8") as f:
            back = json.load(f)
        self.assertEqual(len(back["versions"]), 1)              # las versiones siguen ahí
        self.assertNotIn("version_active", back)               # la abierta nunca va al disco
