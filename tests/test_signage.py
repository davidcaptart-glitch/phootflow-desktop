"""SIGNAGE STUDIO fases 1 y 2: derecho y fila del catálogo, registro y puerta, catálogo de vehículos, generador
paramétrico (caras, paneles, zonas y juntas), dibujo y plantilla SVG, proyecto, almacenamiento y la vista.
Sin fotos reales ni red."""
import json
import os
import shutil
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401  (offscreen + fuentes de Windows)

from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication, QGraphicsItem  # noqa: E402

app = QApplication.instance() or QApplication([])

from PIL import Image  # noqa: E402

import derechos as D  # noqa: E402
import entitlements as EN  # noqa: E402
import workspaces.registry as R  # noqa: E402
from signage import catalog as C  # noqa: E402
from signage import drawing as SD  # noqa: E402
from signage import parametric as P  # noqa: E402
from signage import model as SM  # noqa: E402
import graphics_engine as G  # noqa: E402
from signage import sheet as SH  # noqa: E402
from signage import store as SS  # noqa: E402

DES = {D.GRAPHICS: None, D.VECTOR: None}
MIGRATION = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "servidor_licencias",
                         "migraciones", "003_catalogo.sql")


def ficha(vid="furgo_test", **kw):
    v = {"format": C.FORMAT, "schema": 1, "id": vid, "name": "Furgoneta de prueba", "category": "van",
         "subcategory": "medium", "origin": "imported", "geometry": "modelo.glb"}
    v.update(kw)
    return v


def write_vehicle(base, v):
    d = os.path.join(base, v["id"])
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, C.FICHA), "w", encoding="utf-8") as f:
        json.dump(v, f)
    return d


class Tmp(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.cfg = os.path.join(self.dir, "cfg")
        self.builtin = os.path.join(self.dir, "incluidos")
        os.makedirs(self.cfg)

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)


class Derechos(unittest.TestCase):
    def test_fila_y_oferta(self):
        cat = D.catalog_v1()
        p = cat["productos"]["WS-SIGNAGE"]
        self.assertEqual(p["categoria"], D.WORKSPACE)
        self.assertFalse(p["vendible"])
        self.assertEqual(p["requiere"], [D.GRAPHICS, D.VECTOR])
        oferta = D.workspace_offer(cat, "WS-SIGNAGE")
        self.assertEqual(oferta, {"PF-DES": "opcional", "PF-ALL": "incluido"})
        self.assertIn(D.WS_SIGNAGE_ACCESS, {g for g, _, _ in D.GRANTS})
        self.assertNotIn("signage", D.ENVIRONMENTS)

    def test_migracion_siembra_lo_mismo(self):
        with open(MIGRATION, encoding="utf-8") as f:
            sql = f.read()
        for s in ("('workspace.signage.access', 'workspace'", "('WS-SIGNAGE', 'SIGNAGE STUDIO', 'workspace', false, 150",
                  "('WS-SIGNAGE', 1, array['workspace.signage.access']", "('WS-SIGNAGE', 'PF-DES')"):
            self.assertIn(s, sql)
        pf_all = sql[sql.index("('PF-ALL', 1, array["):]
        self.assertIn("'workspace.signage.access'", pf_all[:pf_all.index("catálogo v1")])


class Registro(unittest.TestCase):
    def setUp(self):
        R.load_builtin()
        self.ws = R.get("signage")

    def test_registrado_y_funcional(self):
        self.assertEqual(R.load_errors(), {})
        self.assertIsNotNone(self.ws)
        self.assertEqual(self.ws.status, R.DEVELOPMENT)
        self.assertTrue(self.ws.functional)
        self.assertEqual(self.ws.grant, D.WS_SIGNAGE_ACCESS)
        self.assertEqual(self.ws.file_ext, SM.EXT)
        self.assertIn(self.ws, R.all_workspaces())
        # lo que el paquete no declara viene de su entrada planificada
        self.assertTrue(self.ws.description)
        self.assertEqual(self.ws.category, "design_production")
        self.assertEqual(self.ws.view_class().__name__, "SignageView")

    def test_puerta(self):
        self.assertTrue(R.access(self.ws, EN.Entitlements(None)).ok)            # token v1 = todo
        self.assertTrue(R.access(self.ws, EN.Entitlements(dict(DES, **{D.WS_SIGNAGE_ACCESS: None}))).ok)
        acc = R.access(self.ws, EN.Entitlements(DES))
        self.assertFalse(acc.ok)
        self.assertIn("SIGNAGE STUDIO no está en tu licencia", acc.message)
        self.assertIn("Todavía no está a la venta", acc.message)
        acc = R.access(self.ws, EN.Entitlements({D.WS_SIGNAGE_ACCESS: None, D.GRAPHICS: None}))
        self.assertFalse(acc.ok)
        self.assertIn("VECTOR", acc.message)


class Catalogo(Tmp):
    def test_vacio_y_sin_carpetas(self):
        cat = C.Catalog(self.cfg, builtin=self.builtin)
        self.assertEqual(cat.all(), [])
        self.assertEqual(cat.errors, [])

    def test_normaliza_sin_inventar(self):
        v = C.normalize(ficha(dims_mm={"length": 4950, "width": "x", "height": -3}))
        self.assertEqual(v["dims_mm"], {"length": 4950.0, "width": None, "height": None, "wheelbase": None})
        self.assertEqual(v["precision"]["vehicle"], "illustrative")
        self.assertFalse(C.production_ready(v["precision"]["vehicle"]))

    def test_generico_no_es_comercial(self):
        v = C.normalize(ficha(origin="parametric", maker="Marca", precision={"vehicle": "oem", "faces": {"left": "oem",
                                                                                     "right": "measured"}}))
        self.assertIsNone(v["maker"])
        self.assertEqual(v["precision"]["vehicle"], "illustrative")
        self.assertEqual(C.face_precision(v, "right"), "illustrative")          # «medida» sin las medidas no vale
        self.assertEqual(C.face_precision(v, "left"), "illustrative")

    def test_rechaza_lo_que_no_identifica(self):
        for bad in (ficha(id="Mal Id"), ficha(name=""), ficha(category="nave"), {"format": "otro"}):
            with self.assertRaises(ValueError):
                C.normalize(bad)

    def test_avisos(self):
        v = C.normalize(ficha(origin="oem", maker="", geometry=None, dims_mm={"length": 5000}))
        p = C.problems(v)
        self.assertTrue(any("fabricante" in x for x in p))
        self.assertTrue(any("geometría" in x for x in p))
        self.assertTrue(any("de dónde" in x for x in p))
        self.assertEqual(C.problems(C.normalize(ficha())), [])

    def test_usuario_manda_y_danadas_aparte(self):
        write_vehicle(self.builtin, ficha(name="Incluida"))
        write_vehicle(self.builtin, ficha("otra", name="Otra", category="car", subcategory="suv"))
        write_vehicle(C.user_dir(self.cfg), ficha(name="Mía"))
        bad = os.path.join(C.user_dir(self.cfg), "rota")
        os.makedirs(bad)
        with open(os.path.join(bad, C.FICHA), "w") as f:
            f.write("{no es json")
        cat = C.Catalog(self.cfg, builtin=self.builtin)
        self.assertEqual(cat.get("furgo_test")["name"], "Mía")
        self.assertTrue(cat.is_user("furgo_test"))
        self.assertFalse(cat.is_user("otra"))
        self.assertEqual([v["id"] for v in cat.all()], ["furgo_test", "otra"])   # furgonetas antes que coches
        self.assertEqual(list(cat.by_category()), ["van", "car"])
        self.assertEqual(len(cat.errors), 1)
        self.assertTrue(cat.get("otra")["sha256"])

    def test_huella_de_geometria_y_check_ref(self):
        d = write_vehicle(self.builtin, ficha())
        with open(os.path.join(d, "modelo.glb"), "wb") as f:
            f.write(b"glb1")
        cat = C.Catalog(None, builtin=self.builtin)
        v = cat.get("furgo_test")
        ref = C.ref_of(v)
        self.assertEqual(C.check_ref(ref, cat), "")
        with open(os.path.join(d, "modelo.glb"), "wb") as f:
            f.write(b"glb2")
        cat.reload()
        self.assertIn("ha cambiado", C.check_ref(ref, cat))
        self.assertIn("ya no está", C.check_ref(dict(ref, id="nada"), cat))
        self.assertEqual(C.check_ref(None, cat), "")


VAN = dict(template="van", length=5000, width=1950, height=1950, wheelbase=3100, front_overhang=950,
           ground_clearance=200, wheel_radius=330, nose_height=750, hood_length=650, hood_height=1050,
           windscreen_run=800, roof_width=1750, bumper_height=400, front_door_width=1000, sliding_door="right",
           sliding_door_width=1050, rear_doors="barn", side_windows=False, rear_windows=True)


class Parametrico(Tmp):
    def test_furgoneta_de_punta_a_punta(self):
        g = P.build(VAN)
        self.assertEqual(set(g["faces"]), set(C.FACES))
        self.assertEqual(g["dims_mm"], {"length": 5000, "width": 1950, "height": 1950, "wheelbase": 3100})
        # los paneles de cada cara cubren su contorno (sin huecos ni solapes) y van en sentido antihorario
        for f, face in g["faces"].items():
            ps = [p for p in g["panels"].values() if p["face"] == f]
            self.assertTrue(ps)
            self.assertTrue(all(P.area(p["poly_mm"]) > 0 for p in ps))
            if f != "top":                                         # en el techo, el parabrisas no es panel
                self.assertAlmostEqual(sum(P.area(p["poly_mm"]) for p in ps), P.area(face["outline_mm"]),
                                       delta=P.area(face["outline_mm"]) * 1e-3)
            self.assertEqual(face["rect_mm"][1], 0.0 if f != "top" else face["rect_mm"][1])
        # corredera solo a la derecha; puertas traseras de dos hojas
        self.assertIn("sliding_door_r", g["panels"])
        self.assertNotIn("sliding_door_l", g["panels"])
        self.assertEqual(g["panels"]["door_front_l"]["name"], "Puerta delantera izquierda")
        self.assertIn("rear_door_l", g["panels"])
        # zonas dentro de su cara y sobre su panel
        for z in g["zones"]:
            self.assertIn(z["face"], g["faces"])
            if z.get("panel"):
                self.assertEqual(g["panels"][z["panel"]]["face"], z["face"])
            if z["kind"] in ("glass", "no_print"):
                cx = sum(x for x, _ in z["poly_mm"]) / len(z["poly_mm"])
                cy = sum(y for _, y in z["poly_mm"]) / len(z["poly_mm"])
                self.assertTrue(P.point_in(g["faces"][z["face"]]["outline_mm"], cx, cy), z["id"])
        kinds = {z["kind"] for z in g["zones"]}
        self.assertEqual(kinds, {"glass", "no_print", "obstacle"})
        # juntas entre paneles vecinos
        between = {tuple(x["between"]) for x in g["gaps"]}
        self.assertIn(("door_front_r", "sliding_door_r"), between)
        self.assertIn(("rear_door_l", "rear_door_r"), between)
        # el lateral derecho es el espejo del izquierdo: el morro a la derecha de quien mira
        self.assertGreater(g["panels"]["fender_front_r"]["bbox_mm"][0], 0)
        self.assertLess(g["panels"]["fender_front_l"]["bbox_mm"][2], 0)

    def test_opciones(self):
        g = P.build(dict(VAN, sliding_door="both", rear_doors="tailgate", side_windows=True, rear_windows=False))
        self.assertIn("sliding_door_l", g["panels"])
        self.assertIn("tailgate", g["panels"])
        self.assertNotIn("rear_door_l", g["panels"])
        self.assertTrue(any(z["id"] == "glass_sliding_l" for z in g["zones"]))
        self.assertFalse(any(z["id"].startswith("glass_tailgate") for z in g["zones"]))
        g = P.build(dict(VAN, sliding_door="none"))
        self.assertIn("side_panel_r", g["panels"])

    def test_sin_valores_por_defecto_ni_incoherencias(self):
        bad = dict(VAN)
        del bad["wheelbase"]
        with self.assertRaisesRegex(ValueError, "distancia entre ejes"):
            P.build(bad)
        with self.assertRaisesRegex(ValueError, "fuera de lo posible"):
            P.build(dict(VAN, length=50))
        with self.assertRaisesRegex(ValueError, "no caben"):
            P.build(dict(VAN, wheelbase=4500))
        with self.assertRaisesRegex(ValueError, "valor no válido"):
            P.build(dict(VAN, rear_doors="persiana"))
        with self.assertRaisesRegex(ValueError, "desconocida"):
            P.build(dict(VAN, template="cohete"))

    def test_en_el_catalogo(self):
        write_vehicle(self.builtin, ficha("mi_furgo", origin="parametric", params=VAN, maker="Marca",
                                          dims_mm={"length": 1}))
        write_vehicle(self.builtin, ficha("rota", origin="parametric", params=dict(VAN, length=50)))
        cat = C.Catalog(None, builtin=self.builtin)
        v = cat.get("mi_furgo")
        self.assertIsNone(v["maker"])
        self.assertEqual(v["dims_mm"]["length"], 5000)            # las medidas salen de los parámetros
        self.assertEqual(v["precision"], {"vehicle": "illustrative", "faces": {}})
        self.assertIn("door_front_l", v["panels"])
        self.assertEqual(C.check_catalog(cat), [("rota", cat.errors[0][1])])
        self.assertGreater(C.printable_area(v), C.printable_area(v, "left") > 0)
        # la huella cambia con los parámetros y con la versión del generador
        h = v["sha256"]
        self.assertEqual(h, C.fingerprint(v))
        old = P.GENERATORS["van"]
        try:
            P.GENERATORS["van"] = (old[0] + 1,) + old[1:]
            self.assertNotEqual(C.fingerprint(v), h)
        finally:
            P.GENERATORS["van"] = old
        self.assertNotEqual(C.fingerprint(dict(v, params=dict(VAN, length=5100))), h)

    def test_incluidos(self):
        cat = C.Catalog(None)
        ids = [v["id"] for v in cat.all()]
        self.assertEqual(ids, ["van_compact_generic", "van_medium_generic", "van_large_high_roof_generic",
                               "car_compact_generic", "car_sedan_generic", "car_suv_generic", "truck_rigid_generic",
                               "truck_box_generic", "minibus_generic", "bus_city_generic"])
        self.assertEqual(C.check_catalog(cat), [])
        self.assertEqual(list(cat.by_category()), ["van", "car", "industrial", "transport"])
        for v in cat.all():
            self.assertEqual(v["origin"], "parametric")
            self.assertIsNone(v["maker"])
            self.assertIn("genéric", v["name"])
            self.assertFalse(C.production_ready(v["precision"]["vehicle"]))
            self.assertEqual(set(v["faces"]), set(C.FACES), v["id"])
            # en laterales, frontal y trasera los paneles cubren el contorno sin huecos ni solapes
            for f, face in v["faces"].items():
                ps = [p for p in v["panels"].values() if p["face"] == f]
                self.assertTrue(ps, (v["id"], f))
                self.assertTrue(all(P.area(p["poly_mm"]) > 0 for p in ps), (v["id"], f))
                if f != "top":
                    self.assertAlmostEqual(sum(P.area(p["poly_mm"]) for p in ps), P.area(face["outline_mm"]),
                                           delta=P.area(face["outline_mm"]) * 1e-3, msg=(v["id"], f))
            for z in v["zones"]:
                if z.get("panel"):
                    self.assertEqual(v["panels"][z["panel"]]["face"], z["face"], (v["id"], z["id"]))
            for gp in v["gaps"]:
                self.assertTrue(all(x in v["panels"] for x in gp["between"]), (v["id"], gp))

    def test_turismo(self):
        car = dict(template="car", length=4700, width=1820, height=1450, wheelbase=2800, front_overhang=900,
                   ground_clearance=140, wheel_radius=320, bumper_height=400, nose_height=650, hood_length=1400,
                   hood_height=930, windscreen_run=850, roof_length=1300, rear_window_run=600, deck_height=1020,
                   roof_width=1400, doors=2, front_door_width=1050, rear_door_width=850, rear_style="trunk")
        g = P.build(car)
        self.assertIn("door_rear_l", g["panels"])
        self.assertEqual(g["panels"]["quarter_r"]["name"], "Aleta trasera derecha")
        self.assertIn("trunk_lid", g["panels"])
        g = P.build(dict(car, doors=1, rear_style="hatch"))
        self.assertNotIn("door_rear_l", g["panels"])
        self.assertIn("tailgate", g["panels"])
        self.assertTrue(any(z["id"] == "glass_rear_l" and z["panel"] == "quarter_l" for z in g["zones"]))
        with self.assertRaisesRegex(ValueError, "rueda trasera"):
            P.build(dict(car, rear_door_width=1200))
        with self.assertRaisesRegex(ValueError, "encima de la rueda delantera"):
            P.build(dict(car, hood_length=800))

    def test_camion(self):
        truck = dict(template="box_truck", length=7200, width=2450, height=3300, wheelbase=4000,
                     front_overhang=1250, ground_clearance=350, wheel_radius=450, bumper_height=400,
                     cab_length=1700, cab_height=2500, cab_width=2100, windscreen_bottom=1500, box_floor=1150,
                     box_gap=100, roof_width=1950, rear_doors="shutter")
        g = P.build(truck)
        self.assertFalse(g["panels"]["chassis_l"]["printable"])    # el bastidor no se rotula
        self.assertAlmostEqual(g["panels"]["box_side_l"]["area_m2"], 5.4 * 2.15, places=2)   # caja de 5,4 × 2,15 m
        self.assertIn("box_front_edge_l", g["panels"])             # la caja es más ancha que la cabina
        self.assertTrue(any(z["kind"] == "restricted" and z["panel"] == "shutter" for z in g["zones"]))
        g = P.build(dict(truck, rear_doors="barn", cab_width=2450, width=2450, roof_width=2300))
        self.assertIn("rear_door_r", g["panels"])
        self.assertNotIn("box_front_edge_l", g["panels"])
        with self.assertRaisesRegex(ValueError, "más ancha que la caja"):
            P.build(dict(truck, cab_width=2550))
        with self.assertRaisesRegex(ValueError, "más alta que la caja"):
            P.build(dict(truck, cab_height=3300, windscreen_bottom=1500))

    def test_autobus(self):
        bus = dict(template="bus", length=12000, width=2550, height=3200, wheelbase=5900, front_overhang=2700,
                   ground_clearance=300, wheel_radius=500, bumper_height=500, windscreen_bottom=900, front_rake=150,
                   window_bottom=1250, window_top=2750, roof_width=2500, door_start=300, door_width=1200, doors=2,
                   rear_window=True)
        g = P.build(bus)
        self.assertIn("entry_door_r", g["panels"])
        self.assertIn("mid_door_r", g["panels"])
        self.assertNotIn("entry_door_l", g["panels"])              # las puertas, solo a la derecha
        self.assertTrue(any(z["id"] == "destination_sign" for z in g["zones"]))
        self.assertTrue(all(z.get("panel") for z in g["zones"] if z["id"].startswith("windows_")))
        g = P.build(dict(bus, doors=1, rear_window=False))
        self.assertNotIn("mid_door_r", g["panels"])
        self.assertFalse(any(z["id"] == "rear_window" for z in g["zones"]))
        with self.assertRaisesRegex(ValueError, "paso de rueda"):
            P.build(dict(bus, door_start=2500))

    def test_problemas_de_geometria(self):
        v = C.normalize(ficha(faces={"left": {"rect_mm": [0, 0, 100, 100]}},
                              panels={"p": {"face": "left", "poly_mm": [[0, 0], [500, 0], [0, 50]]},
                                      "q": {"face": "top", "poly_mm": [[0, 0], [1, 0], [0, 1]]}},
                              zones=[{"id": "z", "face": "left", "panel": "nada", "poly_mm": []}]))
        p = " ".join(C.problems(v))
        self.assertIn("se sale de su cara", p)
        self.assertIn("su cara 'top' no existe", p)
        self.assertIn("su panel 'nada' no existe", p)


class Dibujo(unittest.TestCase):
    def test_imagen_y_plantilla(self):
        v = C.Catalog(None).get("van_medium_generic")
        im = SD.face_image(v, "left", 400)
        self.assertEqual(im.shape[1], 400)
        self.assertEqual(im.shape[2], 4)
        self.assertGreater(im[..., 3].mean(), 50)                 # hay vehículo, no está vacía
        self.assertEqual(im[0, 0, 3], 0)                           # fondo transparente
        sel = SD.face_image(v, "left", 400, selected="side_panel_l")
        self.assertFalse((sel == im).all())
        self.assertEqual(SD.thumbnail(v, 200).shape[1], 200)
        svg = SD.face_svg(v, "left")
        self.assertIn('width="5100.0mm"', svg)                     # 5000 mm + 50 mm de margen a cada lado
        self.assertIn("NO APTA PARA PRODUCCIÓN", svg)
        for layer in ("contorno", "paneles", "juntas", "zonas", "aviso"):
            self.assertIn(f'<g id="{layer}">', svg)
        self.assertIn('id="panel-door_front_l"', svg)
        import xml.dom.minidom
        xml.dom.minidom.parseString(svg.encode("utf-8"))           # XML bien formado
        ready = dict(v, precision={"vehicle": "measured", "faces": {}})
        self.assertNotIn("NO APTA", SD.face_svg(ready, "left"))


class Proyecto(Tmp):
    def test_nuevo_y_normalizar(self):
        doc = SM.new_project("Flota", "Empresa")
        self.assertEqual(doc["status"], "draft")
        self.assertEqual(len(doc["variants"]), 1)
        self.assertEqual(doc["active_variant"], doc["variants"][0]["id"])
        self.assertIsNone(doc["vehicle"])
        self.assertEqual(doc["production"]["tiling"], {"roll_mm": None, "overlap_mm": None, "excess_mm": None,
                                                       "direction": None, "faces": {}})
        self.assertEqual(SM.normalize(json.loads(json.dumps(doc))), doc)
        with self.assertRaises(ValueError):
            SM.normalize({"format": "phootflow-tattoo"})
        with self.assertRaises(ValueError):
            SM.normalize(dict(doc, version=99))

    def test_aprobar_bloquea(self):
        doc = SM.new_project()
        v = SM.active_variant(doc)
        cat_v = C.normalize(ficha())
        SM.set_vehicle(doc, cat_v)
        self.assertTrue(SM.set_status(doc, "approved"))
        self.assertTrue(SM.is_locked(v))
        self.assertEqual(doc["log"][-1]["to"], "approved")
        for fn in (lambda: SM.set_variant(doc, v["id"], notes="x"), lambda: SM.remove_variant(doc, v["id"]),
                   lambda: SM.set_vehicle(doc, cat_v), lambda: SM.clear_vehicle(doc)):
            with self.assertRaises(ValueError):
                fn()
        copia = SM.duplicate_variant(doc, v["id"])
        self.assertFalse(SM.is_locked(copia))
        SM.set_variant(doc, copia["id"], notes="libre")
        SM.unlock_variant(doc, v["id"])
        self.assertFalse(SM.is_locked(v))
        self.assertIn("Desbloqueada", doc["log"][-1]["note"])
        self.assertFalse(SM.set_status(doc, "approved"))   # ya lo estaba: no se repite
        with self.assertRaises(ValueError):
            SM.set_status(doc, "inventado")

    def test_variantes(self):
        doc = SM.new_project()
        a = doc["variants"][0]
        b = SM.add_variant(doc)
        self.assertEqual(b["name"], "Propuesta B")
        self.assertEqual(doc["active_variant"], b["id"])
        SM.rename_variant(doc, b["id"], a["name"])
        self.assertNotEqual(b["name"], a["name"])           # nombres únicos
        SM.remove_variant(doc, b["id"])
        self.assertEqual(doc["active_variant"], a["id"])
        with self.assertRaises(ValueError):
            SM.remove_variant(doc, a["id"])                  # al menos una

    def test_fotos_por_referencia(self):
        p = os.path.join(self.dir, "furgo.jpg")
        Image.new("RGB", (40, 30), (200, 0, 0)).save(p)
        txt = os.path.join(self.dir, "nota.txt")
        with open(txt, "w") as f:
            f.write("x")
        doc = SM.new_project()
        aid = SM.add_reference(doc, p)
        self.assertEqual(SM.add_reference(doc, p), aid)
        self.assertEqual(doc["references"], [aid])
        self.assertEqual(SM.links(doc), {aid: "ok"})
        with self.assertRaises(ValueError):
            SM.add_reference(doc, txt)
        os.remove(p)
        self.assertEqual(SM.links(doc), {aid: "missing"})
        self.assertEqual(SM.summary(doc)["broken_links"], 1)
        SM.remove_reference(doc, aid)
        self.assertEqual(doc["references"], [])

    def test_panelado_sin_valores_inventados(self):
        doc = SM.new_project()
        SM.set_tiling(doc, roll_mm=1370, overlap_mm=0, excess_mm=-5, direction="v")
        t = doc["production"]["tiling"]
        self.assertEqual((t["roll_mm"], t["overlap_mm"], t["excess_mm"], t["direction"]), (1370, 0, None, "v"))
        SM.set_tiling(doc, roll_mm=None)
        self.assertIsNone(doc["production"]["tiling"]["roll_mm"])

    def test_pasos(self):
        doc = SM.new_project()
        st = {s["key"]: s["state"] for s in SM.pipeline(doc)}
        self.assertEqual(st["project"], "done")
        self.assertEqual(st["vehicle"], "next")
        self.assertEqual(st["design"], "todo")          # fase 2b: ya se puede
        self.assertEqual(st["preview"], "todo")
        self.assertEqual((st["layout"], st["production"]), ("todo", "todo"))
        SM.set_vehicle(doc, C.normalize(ficha()))
        self.assertEqual({s["key"]: s["state"] for s in SM.pipeline(doc)}["vehicle"], "done")


class Lamina(Tmp):
    """Fase 2b: la lámina por cara (signage.sheet) y lo que Graphics aporta (guías que no se imprimen)."""

    def setUp(self):
        super().setUp()
        self.v = C.Catalog(self.cfg).get("van_medium_generic")
        self.doc = SM.new_project("Flota")
        SM.set_vehicle(self.doc, self.v)
        self.var = SM.active_variant(self.doc)

    def face(self, f="left"):
        return SH.load_face(self.cfg, self.doc["id"], self.var["id"], f)

    def test_crear_sin_pisar(self):
        made = SH.create(self.cfg, self.doc, self.var, self.v)
        self.assertEqual(made, ["left", "right", "front", "rear", "top"])
        self.assertEqual(self.var["sheet"], self.var["id"])
        d = self.face()
        u0, v0, u1, v1 = self.v["faces"]["left"]["rect_mm"]
        self.assertEqual((d["w"], d["h"], d["dpi"], d["unit"]), (u1 - u0, v1 - v0, SH.SHEET_DPI, "mm"))
        self.assertEqual(G.size_label(d), f"{u1 - u0:.0f} × {v1 - v0:.0f} mm")    # 1 px = 1 mm
        tpl = [e for e in d["elements"] if SH.is_template(e)]
        self.assertEqual({e["sg_template"] for e in tpl}, {"outline", "panels", "gaps", "glass", "no_print",
                                                           "obstacle"})
        self.assertTrue(all(e["guide"] and e["locked"] for e in tpl))
        self.assertEqual(d["signage"]["sha256"], self.v["sha256"])
        # una cara con arte no se pisa al volver a crear
        d["elements"].insert(0, G.base_el("shape", 10, 10, 100, 100, shape="rect", fill="#112233"))
        SH.save_face(self.cfg, self.doc["id"], self.var["id"], d)
        self.assertEqual(SH.create(self.cfg, self.doc, self.var, self.v), [])
        self.assertEqual(len(SH.art_elements(self.face())), 1)
        # aprobada: no
        other = SM.add_variant(self.doc)
        other["approved"] = {"when": time.time()}
        with self.assertRaises(ValueError):
            SH.create(self.cfg, self.doc, other, self.v)

    def test_resincronizar_conserva_el_arte_en_el_vehiculo(self):
        SH.create(self.cfg, self.doc, self.var, self.v)
        d = self.face()
        d["elements"].insert(0, G.base_el("text", 1200, 500, 900, 200, text="Reparto"))
        d["signage"]["origin"] = [d["signage"]["origin"][0] - 150, d["signage"]["origin"][1] + 40]
        d["signage"]["sha256"] = "viejo"
        self.assertTrue(SH.is_stale(d, self.v))
        self.assertTrue(SH.sync(d, self.v, "left"))
        art = SH.art_elements(d)
        self.assertEqual((art[0]["x"], art[0]["y"]), (1050, 460))   # mismo (u, v) en el vehículo
        self.assertFalse(SH.is_stale(d, self.v))
        self.assertTrue(SH.is_template(d["elements"][-1]))                  # la plantilla queda encima
        self.assertEqual(sum(1 for e in d["elements"] if SH.is_template(e)), 6)  # no se duplica
        self.assertFalse(SH.sync(d, self.v, "left"))

    def test_avisos_de_zonas(self):
        SH.create(self.cfg, self.doc, self.var, self.v)
        d = self.face()
        u0, _, _, v1 = self.v["faces"]["left"]["rect_mm"]
        glass = next(z for z in self.v["zones"] if z["face"] == "left" and z["kind"] == "glass")
        cx = sum(q[0] for q in glass["poly_mm"]) / len(glass["poly_mm"]) - u0
        cy = v1 - sum(q[1] for q in glass["poly_mm"]) / len(glass["poly_mm"])
        d["elements"].insert(0, G.base_el("shape", cx - 50, cy - 50, 100, 100, shape="rect", name="Logo"))
        d["elements"].insert(0, G.base_el("shape", 2600, 700, 900, 400, shape="rect", name="Lejos"))
        hits = SH.zone_hits(d, self.v, "left")
        self.assertEqual([(h["name"], h["zone"]) for h in hits], [("Logo", "glass")])
        self.assertIn("«Logo» cae sobre un cristal", SH.hits_text(hits))
        d["elements"][1]["hidden"] = True                                    # oculto: no cuenta
        self.assertEqual(SH.zone_hits(d, self.v, "left"), [])

    def test_estado_y_duplicar(self):
        rows = SH.state(self.cfg, self.doc["id"], self.var, self.v)
        self.assertEqual([r["exists"] for r in rows], [False] * 5)
        SH.create(self.cfg, self.doc, self.var, self.v)
        self.assertTrue(all(r["exists"] and not r["stale"] for r in
                            SH.state(self.cfg, self.doc["id"], self.var, self.v)))
        new = SM.duplicate_variant(self.doc, self.var["id"])
        self.assertIsNone(new["sheet"])
        self.assertTrue(SH.duplicate(self.cfg, self.doc["id"], self.var, new))
        d = SH.load_face(self.cfg, self.doc["id"], new["id"], "front")
        self.assertEqual(d["signage"]["variant"], new["id"])
        self.assertTrue(d["name"].startswith(new["name"]))
        self.assertFalse(SH.duplicate(self.cfg, self.doc["id"], self.var, new))  # ya existe: nunca pisa
        with self.assertRaises(ValueError):
            SH.face_path(self.cfg, self.doc["id"], self.var["id"], "../fuera")

    def test_guias_no_se_imprimen_y_pruebas(self):
        from PySide6.QtGui import QImage, QPainter
        SH.create(self.cfg, self.doc, self.var, self.v)
        d = self.face()
        guide = next(e for e in d["elements"] if e.get("sg_template") == "outline")
        img = QImage(50, 50, QImage.Format_ARGB32)
        for editing, painted in ((False, False), (True, True)):
            img.fill(0)
            p = QPainter(img)
            p.scale(50 / guide["w"], 50 / guide["h"])
            G.paint_element(p, guide, G.ImageCache(), editing=editing)
            p.end()
            self.assertEqual(any(img.pixel(x, y) >> 24 for x in range(50) for y in range(50)), painted)
        # el render del diseño (exportar de Graphics) no lleva la plantilla
        plain = G.render_frame(dict(d, elements=SH.art_elements(d)), G.ImageCache(), 0.05, 0.0)
        full = G.render_frame(d, G.ImageCache(), 0.05, 0.0)
        self.assertEqual(plain, full)
        pdf = os.path.join(self.dir, "prueba.pdf")
        pages = [(SH.load_face(self.cfg, self.doc["id"], self.var["id"], f), f) for f in SH.faces_of(self.v)]
        SH.export_proof_pdf(pages, self.v, pdf, 10, "Flota · Propuesta A")
        with open(pdf, "rb") as fh:
            raw = fh.read()
        self.assertTrue(raw.startswith(b"%PDF"))
        self.assertEqual(raw.count(b"/Type /Page\n") + raw.count(b"/Type /Page\r") + raw.count(b"/Type /Page "),
                         5)
        png = SH.export_face_png(d, self.v, "left", os.path.join(self.dir, "l.png"), 0.1)
        im = Image.open(png)
        self.assertEqual(im.size, (round(d["w"] * 0.1), round(d["h"] * 0.1)))
        self.assertEqual(im.getpixel((0, 0))[3], 0)                          # fuera del contorno: transparente


class Almacen(Tmp):
    def test_guardar_listar_duplicar_papelera(self):
        doc = SM.new_project("Uno", "Cliente")
        path = SS.STORE.save(self.cfg, doc)
        self.assertTrue(path.endswith("proyecto" + SM.EXT))
        rows = SS.STORE.list_projects(self.cfg)
        self.assertEqual(rows[0]["client"], "Cliente")
        copia = SS.STORE.duplicate(self.cfg, doc)
        self.assertNotEqual(copia["id"], doc["id"])
        self.assertEqual(len(SS.STORE.list_projects(self.cfg)), 2)
        SS.STORE.delete(self.cfg, doc["id"])
        self.assertEqual(len(SS.STORE.list_projects(self.cfg)), 1)
        trash = SS.STORE.deleted_projects(self.cfg)
        SS.STORE.restore_deleted(self.cfg, trash[0]["folder"])
        self.assertEqual(len(SS.STORE.list_projects(self.cfg)), 2)

    def test_importar_archivo_de_fuera(self):
        doc = SM.new_project("Fuera")
        out = os.path.join(self.dir, "fuera" + SM.EXT)
        with open(out, "w", encoding="utf-8") as f:
            json.dump(doc, f)
        SS.STORE.save(self.cfg, doc)
        again = SS.STORE.import_file(self.cfg, out)
        self.assertNotEqual(again["id"], doc["id"])           # nunca pisa otro proyecto


class Vista(Tmp):
    def setUp(self):
        super().setUp()
        from signage.view import SignageView
        write_vehicle(C.user_dir(self.cfg), ficha(dims_mm={"length": 4950}, dims_source="cinta métrica"))
        # ajustes en un .ini temporal: nunca QSettings("PhootFlow", "PhootFlow"), que son los del equipo
        self.qs = QSettings(os.path.join(self.dir, "signage.ini"), QSettings.IniFormat)
        self.v = SignageView(self.cfg, ask=False, settings=self.qs)

    def test_as_a_new_user(self):
        """Botones que daban error (clicked manda un False), exportar sin nada y exportar donde no se puede."""
        from unittest import mock

        from PySide6.QtWidgets import QPushButton
        v = self.v

        def btn(text, page="project"):
            return next(b for b in v.frame.page(page).findChildren(QPushButton) if b.text().strip() == text)
        v.export()
        self.assertIn("proyecto", v.saved_lbl.text())
        with mock.patch("signage.view.QInputDialog.getText", return_value=("Furgo", True)):
            btn("Nuevo proyecto", "panel").click()
            self.assertEqual(v.doc["name"], "Furgo")
            btn("Renombrar").click()
        self.assertEqual(v.doc["variants"][0]["name"], "Furgo")
        btn("Nueva").click()
        self.assertEqual(len(v.doc["variants"]), 2)
        self.assertFalse(btn("Quitar").isEnabled())
        v.export()
        self.assertIn("nada que exportar", v.saved_lbl.text())
        top = v.cat_tree.topLevelItem(0)
        v.cat_tree.setCurrentItem(top.child(0))
        had = v._selected_vehicle()["id"]
        v.reload_catalog()
        self.assertEqual(v._selected_vehicle()["id"], had)          # releer no pierde el elegido
        if v.v_face.count():
            self.assertIsNone(v.export_template(os.path.join(self.dir, "no", "existe.svg")))
            self.assertIn("No se pudo", v.saved_lbl.text())

    def select(self, view, vid):
        for i in range(view.cat_tree.topLevelItemCount()):
            top = view.cat_tree.topLevelItem(i)
            for j in range(top.childCount()):
                if top.child(j).data(0, 0x0100) == vid:
                    view.cat_tree.setCurrentItem(top.child(j))
                    return
        self.fail(f"{vid} no está en el catálogo")

    def tearDown(self):
        self.v.save_timer.stop()
        self.v.deleteLater()
        super().tearDown()

    def test_flujo_basico(self):
        v = self.v
        self.assertIsNone(v.doc)
        doc = v.new_project("Flota azul")
        self.assertEqual(v.p_title.text(), "Flota azul")
        # vehículo desde el catálogo
        self.select(v, "furgo_test")
        self.assertIn("4.950 mm", v.v_info.text())
        self.assertIn("orientativo", v.v_warn.text())
        v.use_vehicle()
        self.assertEqual(doc["vehicle"]["id"], "furgo_test")
        # variantes y aprobación
        v.add_variant()
        self.assertEqual(len(doc["variants"]), 2)
        v.set_status("approved")                                             # sin diseño no se aprueba (D-344)
        self.assertFalse(SM.is_locked(SM.active_variant(doc)))
        from signage import client as CL
        real, CL.has_design = CL.has_design, lambda *_a: True                # esta ficha de prueba no tiene caras
        self.addCleanup(setattr, CL, "has_design", real)
        v.set_status("approved")
        self.assertTrue(SM.is_locked(SM.active_variant(doc)))
        self.assertTrue(v.b_unlock.isVisibleTo(v))
        labels = [x["label"] for x in SS.STORE.versions(self.cfg, doc["id"])]
        self.assertTrue(any(lab.startswith("Aprobada:") for lab in labels))
        # deshacer vuelve atrás la aprobación
        v.undo()
        self.assertEqual(v.doc["status"], "draft")
        self.assertFalse(SM.is_locked(SM.active_variant(v.doc)))
        # panelado
        v.panels.fields["roll_mm"].setText("1370")
        v.panels.fields["roll_mm"].editingFinished.emit()
        self.assertEqual(v.doc["production"]["tiling"]["roll_mm"], 1370)
        v.save_now()
        self.assertEqual(SS.STORE.load(self.cfg, doc["id"])["production"]["tiling"]["roll_mm"], 1370)

    def test_lamina_con_graphics_prestado(self):
        import graphics
        g = graphics.GraphicsView(os.path.join(self.dir, "gcfg"))
        own = g.d

        class Shell:
            def __init__(self):
                self.lent = None

            def borrow_view(self, env, holder):
                self.assertEnv = env
                self.lent = holder
                return g

            def return_views(self):
                h, self.lent = self.lent, None
                if h:
                    h.release_view("graphics", g)

        from signage.view import SignageView
        sh = Shell()
        v = SignageView(self.cfg, host=sh, ask=False, settings=self.qs)
        try:
            doc = v.new_project("Flota azul")
            self.assertFalse(v.open_face("left"))                         # sin vehículo, nada
            self.select(v, "van_medium_generic")
            v.use_vehicle()
            self.assertEqual(v.d_faces.count(), 5)
            self.assertIn("aún no tiene lámina", v.d_empty.text())
            made = v.create_sheet()
            self.assertEqual(len(made), 5)
            self.assertEqual({s["key"]: s["state"] for s in SM.pipeline(v.doc)}["design"], "done")
            self.assertFalse(v.b_sheet.isEnabled())
            self.assertFalse(v.d_img.pixmap().isNull())
            # editar en Graphics: guarda en la lámina, no en «Mis diseños»
            self.assertTrue(v.open_face("left"))
            self.assertEqual(sh.assertEnv, "graphics")
            self.assertEqual(v.frame.current(), "graphics")
            self.assertIs(v.gband.view, g)
            self.assertEqual(os.path.normcase(g.ddir), os.path.normcase(
                SH.sheet_dir(self.cfg, doc["id"], SM.active_variant(doc)["id"])))
            guide = next(it for it in g.items.values() if it.el.get("guide"))
            self.assertFalse(guide.flags() & QGraphicsItem.ItemIsSelectable)
            g.d["elements"].insert(0, G.base_el("shape", 1000, 500, 600, 300, shape="rect", name="Franja"))
            g.commit()
            v.open_face("right")                                          # cambiar de cara guarda la anterior
            self.assertEqual(v.g_face.currentData(), "right")
            v.close_face()
            self.assertIsNone(v.gband.view)
            self.assertIs(g.d, own)                                       # Graphics recupera lo suyo
            self.assertEqual(os.path.normcase(g.ddir), os.path.normcase(G.designs_dir(os.path.join(self.dir, "gcfg"))))
            self.assertFalse(any(f.startswith(("left", "right")) for f in os.listdir(g.ddir)))
            left = SH.load_face(self.cfg, doc["id"], SM.active_variant(doc)["id"], "left")
            self.assertEqual([e["name"] for e in SH.art_elements(left)], ["Franja"])
            self.assertEqual(v.frame.current(), "design")
            # prueba en PDF; duplicar la variante copia la lámina; la aprobada no se edita
            self.assertTrue(os.path.exists(v.export_proof(os.path.join(self.dir, "p.pdf"))))
            v.variants.setCurrentRow(0)
            v.duplicate_variant()
            self.assertTrue(SM.active_variant(v.doc)["sheet"])
            v.set_status("approved")
            self.assertFalse(v.open_face("left"))
            self.assertFalse(v.b_edit.isEnabled())
        finally:
            v.shutdown()
            v.deleteLater()
            g.save_timer.stop()
            g.deleteLater()

    def test_kit_comun_sin_estilos_propios(self):
        import re
        import workspaces.view_kit as VK
        v = self.v
        self.assertIsInstance(v.frame, VK.WorkspaceFrame)
        keys = v.frame.keys()
        self.assertEqual(keys[:6], ["panel", "project", "vehicle", "design", "look3d", "production"])
        self.assertFalse(v.frame.is_locked("design"))
        planned = [w for w, _, st in R.get("signage").workflows if st == "planned"]
        self.assertTrue(planned and all(v.frame.is_locked(w) for w in planned))
        self.assertEqual(v.frame.current(), "panel")
        v.show_section("vehicle")
        self.assertEqual(v.frame.current(), "vehicle")
        v.show_section("design")
        self.assertEqual(v.frame.current(), "design")
        v.show_section("graphics")                                # oculta: solo al editar una cara
        self.assertEqual(v.frame.current(), "panel")
        src_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "signage", "view.py")
        with open(src_path, encoding="utf-8") as fh:
            src = fh.read()
        self.assertNotIn("setStyleSheet", src)
        code = "\n".join(line.split("#", 1)[0] for line in src.splitlines())
        self.assertIsNone(re.search(r"[\"']#[0-9A-Fa-f]{6}", code))
        self.assertNotRegex(src, r"\bsg(Bar|Nav|Name|Title|Warn|Empty|Lock)\b")

    def test_genericos_incluidos_y_plantilla(self):
        v = self.v
        self.select(v, "van_medium_generic")
        self.assertEqual([v.v_face.itemData(i) for i in range(v.v_face.count())], list(C.FACES))
        self.assertFalse(v.v_img.pixmap().isNull())
        self.assertIn("m² rotulables", v.v_panels.text())
        self.assertIn("orientativo", v.v_warn.text())
        v.v_face.setCurrentIndex(v.v_face.findData("rear"))
        self.assertIn("Puerta trasera izquierda", v.v_panels.text())
        self.assertIsNone(v.export_template())                  # sin diálogos y sin ruta: nada
        out = v.export_template(os.path.join(self.dir, "trasera.svg"))
        with open(out, encoding="utf-8") as f:
            self.assertIn('data-pf-face="rear"', f.read())
        self.select(v, "furgo_test")                               # importado sin geometría por caras
        self.assertEqual(v.v_face.count(), 0)
        self.assertIn("todavía no tiene geometría", v.v_panels.text())
        self.assertFalse(v.b_svg.isEnabled())

    def test_reabre_el_ultimo_y_avisa_si_el_vehiculo_cambia(self):
        doc = self.v.new_project("Reabrir")
        self.select(self.v, "furgo_test")
        self.v.use_vehicle()
        self.v.save_now()
        write_vehicle(C.user_dir(self.cfg), ficha(dims_mm={"length": 4950}, model_version=2))
        from signage.view import SignageView
        w = SignageView(self.cfg, ask=False, settings=self.qs)
        w._open_last()
        self.assertEqual(w.doc["id"], doc["id"])
        self.assertIn("ha cambiado", w.p_warn.text())
        w.save_timer.stop()
        w.deleteLater()


if __name__ == "__main__":
    unittest.main()
