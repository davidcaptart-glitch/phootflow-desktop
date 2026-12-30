"""La ventana de Impresión 3D: del archivo a la bandeja, sin tarjeta gráfica y sin abrir ningún programa."""
import os
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import aislar  # noqa: E402

aislar.activate(temp=True)
import tests._qt_env  # noqa: E402,F401
import numpy as np  # noqa: E402
from PySide6.QtCore import QCoreApplication, QEvent, QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication, QLabel, QPushButton  # noqa: E402

from print3d import cards_ui as CU  # noqa: E402
from print3d import job as J  # noqa: E402
from print3d import plate as PL  # noqa: E402
from print3d import save as SV  # noqa: E402
from print3d import stage as S  # noqa: E402
from print3d import ui_kit as U  # noqa: E402
from print3d import view as V  # noqa: E402

APP = QApplication.instance() or QApplication([])
RESIN = {"name": "Cuba", "kind": "resin", "x_mm": 130, "y_mm": 80, "z_mm": 160, "margin_mm": 2, "layer_mm": 0.05, "lift_s": 6}
GREY = {"name": "Resina gris", "kind": "resin", "density": 1.1, "price": 40, "per": "l", "min_wall_mm": 1.5, "exposure_s": 2.5, "bottom_exposure_s": 30, "bottom_layers": 5}
HILO = {"name": "De hilo", "kind": "filament", "x_mm": 200, "y_mm": 200, "z_mm": 180, "layer_mm": 0.2, "overhang_deg": 45, "nozzle_mm": 0.4}


def box(a, b, c):
    p = np.array([[x, y, z] for x in (0, a) for y in (0, b) for z in (0, c)], float)
    t = np.array([[0, 1, 3], [0, 3, 2], [4, 6, 7], [4, 7, 5], [0, 4, 5], [0, 5, 1], [2, 3, 7], [2, 7, 6], [0, 2, 6], [0, 6, 4], [1, 5, 7], [1, 7, 3]])
    return p, t


class Case(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.qs = QSettings(os.path.join(self.d, "a.ini"), QSettings.IniFormat)
        self.v = V.Print3DView(os.path.join(self.d, "cfg"), None, ask=False, settings=self.qs)
        self.warned, self.opened = [], []
        self.v._warn, self.v._start = self.warned.append, self.opened.append
        self.v.resize(1280, 690)

    def tearDown(self):
        self.v.shutdown()
        self.v.deleteLater()
        self.v = None
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        APP.processEvents()

    def idle(self, most=60):
        end = time.time() + most
        calm = 0
        while time.time() < end and calm < 5:
            APP.processEvents()
            calm = 0 if self.v.run.busy() else calm + 1
            time.sleep(0.005)
        self.assertEqual(calm, 5, "sigue calculando")

    def file(self, name, p, t):
        path = os.path.join(self.d, name + ".3mf")
        SV.save(path, [{"name": name, "pos": p, "tri": t}])
        return path

    def machine(self, pr=RESIN, mt=GREY):
        self.v.use_card("printer", self.v.printers.save(pr))
        if mt:
            self.v.use_card("material", self.v.materials.save(mt))

    def bring(self, *names, size=(30, 20, 40)):
        self.v.add_files([self.file(n, *box(*size)) for n in names])
        self.idle()

    def buttons(self, page):
        return {b.text(): b for b in page.side.findChildren(QPushButton)}


class Pieces(Case):
    def test_bring_review_and_undo(self):
        self.machine()
        self.bring("Caja")
        x = self.v.piece()
        self.assertEqual(x["name"], "Caja")
        np.testing.assert_allclose(x["size"], [30, 20, 40], atol=1e-4)
        self.assertIsNotNone(self.v.review_of(x))
        self.assertEqual(self.v.frame.current(), "pieces")
        self.v.set_qty(3)
        self.v.undo()
        self.assertEqual(self.v.piece()["qty"], 1)
        self.v.undo()
        self.assertEqual(self.v.doc["pieces"], [])
        self.v.redo()
        self.assertEqual(len(self.v.doc["pieces"]), 1)

    def test_what_was_saved_comes_back(self):
        self.machine()
        self.bring("Caja")
        self.v.save_now()
        pid = self.v.doc["id"]
        other = V.Print3DView(self.v.cfg, None, ask=False, settings=self.qs)
        try:
            self.assertTrue(other.open_project(pid))
            self.assertEqual([x["name"] for x in other.doc["pieces"]], ["Caja"])
            self.assertEqual(other.printer()["name"], "Cuba")
        finally:
            other.shutdown()

    def test_a_broken_file_says_so_and_nothing_enters(self):
        self.v.new_project()
        bad = os.path.join(self.d, "malo.stl")
        with open(bad, "wb") as f:
            f.write(b"esto no es una pieza")
        self.v.add_files([bad])
        self.idle()
        self.assertEqual(len(self.warned), 1)
        self.assertIn("malo.stl", self.warned[0])
        self.assertEqual(self.v.doc["pieces"], [])

    def test_no_page_is_a_promise(self):
        self.assertFalse(any(self.v.frame.is_locked(k) for k in ("pieces", "review", "save", "tray", "result")))


class Review(Case):
    def test_a_warning_can_be_let_go_and_brought_back(self):
        self.machine(mt={**GREY, "min_wall_mm": 3})
        self.v.add_files([self.file("Placa", *box(30, 20, 1))])
        self.idle()
        self.assertEqual([i["key"] for i in self.v.warns(self.v.piece())], ["thin"])
        self.v.frame.go("review")
        self.v.review.let_go("thin")
        self.assertEqual(self.v.warns(self.v.piece()), [])
        self.v.review._recall()
        self.assertEqual(len(self.v.warns(self.v.piece())), 1)

    def test_use_a_posture(self):
        self.machine()
        self.bring("Caja")
        self.v.frame.go("review")
        self.v.review.mode("pose")
        self.idle()
        got = self.v.review.poses[self.v.review._key(self.v.piece())]
        low = next(i for i, (q, _p) in enumerate(got) if "más rápida" in q["why"])
        self.v.review.choose(low)
        self.v.review.use()
        self.idle()
        self.assertAlmostEqual(self.v.piece()["size"][2], 20, places=3)
        self.v.undo()
        self.assertAlmostEqual(self.v.piece()["size"][2], 40, places=3)

    def test_by_hand_and_the_good_face(self):
        self.machine()
        self.bring("Caja")
        self.v.frame.go("review")
        self.v.review.mode("hand")
        self.v.stage.faced.emit(np.array([1.0, 0, 0]), np.zeros(3))       # la cara de 20 × 40, al suelo
        self.idle()
        self.assertAlmostEqual(self.v.piece()["size"][2], 30, places=3)
        self.v.review.tip(0, 1)
        self.idle()
        self.assertAlmostEqual(self.v.piece()["size"][2], 20, places=3)
        self.v.review.mode("show")
        self.v.stage.faced.emit(np.array([0, 0, 1.0]), np.zeros(3))
        self.assertEqual(self.v.review.at, "pose")
        self.assertAlmostEqual(float(np.linalg.norm(self.v.piece()["show"])), 1, places=5)
        self.idle()
        self.assertTrue(any("mejor cara a la vista" in q["why"] for q, _p in self.v.review.poses[self.v.review._key(self.v.piece())]))

    def test_an_open_piece_is_repaired_and_cannot_be_saved_before(self):
        self.machine()
        p, t = box(30, 20, 10)
        self.v.new_project()
        self.machine()
        self.v.cur = J.add(self.v.cfg, self.v.doc, "abierta", p, t[:-1])["id"]
        self.v.commit("Añadir")
        self.idle()
        self.assertEqual(self.v.warns(self.v.piece())[0]["level"], "stop")
        self.v.frame.go("tray")
        self.idle()
        self.assertFalse(self.buttons(self.v.plate)["Abrir en mi programa ›"].isEnabled())
        self.v.export(os.path.join(self.d, "no.3mf"))
        self.idle()
        self.assertFalse(os.path.exists(os.path.join(self.d, "no.3mf")))
        self.assertIn("abierta", self.warned[-1])
        src = self.v.piece()["src"]
        self.v.review.repair(False)
        self.idle()
        self.assertEqual(self.v.piece()["src"], src)                       # la que llegó no cambia
        self.assertEqual([w for w in self.v.warns(self.v.piece()) if w["level"] == "stop"], [])


class Saving(Case):
    def test_hollow_and_undo(self):
        self.machine()
        self.bring("Caja")
        self.v.frame.go("save")
        self.idle()
        solid = self.v.piece()["mm3"]
        self.v.saving.use()
        self.idle()
        x = self.v.piece()
        self.assertIsNotNone(x["hollow"])
        self.assertLess(x["mm3"], solid * 0.7)
        self.v.saving.clear()
        self.idle()
        self.assertAlmostEqual(self.v.piece()["mm3"], solid, places=3)

    def test_trapped_resin_cannot_be_used(self):
        self.machine()
        self.bring("Caja")
        self.v.frame.go("save")
        self.idle()
        sv, x = self.v.saving, self.v.piece()
        g = sv.got[sv._key(x, 1)]
        g["made"] = {**g["made"], "ok": False, "trapped": [{"mm3": 900.0, "at": [15, 10, 20]}]}
        sv.refresh()
        b = self.buttons(sv)
        self.assertFalse(b["Falta 1 cosa ›"].isEnabled())
        self.assertNotIn("Usar este", b)
        sv.use()                                                         # ni a la fuerza
        self.idle()
        self.assertIsNone(self.v.piece()["hollow"])
        b["Dejarlo macizo"].click()
        self.assertEqual(sv.recipe(x)["solid"], [[15.0, 10.0, 20.0]])
        sv.ask_hole()
        self.v.stage.faced.emit(np.array([0, -1.0, 0]), np.array([15.0, 0, 5]))
        self.assertEqual(sv.recipe(x)["extra"][0]["at"], [15.0, 0.0, 5.0])

    def test_what_is_to_be_cast_is_not_hollowed(self):
        self.machine()
        self.v.add_files([self.file("Anillo", *box(20, 5, 20))], no_hollow="Es para fundir")
        self.idle()
        self.v.frame.go("save")
        self.idle()
        self.assertTrue(self.v.saving.stack.isHidden())
        self.assertNotIn("Usar este", self.buttons(self.v.saving))

    def test_filament_saves_with_walls_and_infill(self):
        self.machine(HILO, {"name": "PLA", "kind": "filament", "density": 1.24, "price": 20, "per": "kg"})
        self.bring("Caja")
        self.v.frame.go("save")
        self.idle()
        self.assertTrue(self.v.saving.on_stage() and self.v.saving.fills)      # la pieza, grande, y su tabla debajo
        self.v.saving.set_fill({"walls": 2, "infill": 0.05})
        self.idle()
        self.assertEqual(self.v.piece()["fill"], {"walls": 2, "infill": 0.05})
        self.assertLess(self.v.plastic_of(self.v.piece()), self.v.piece()["mm3"])


class Tray(Case):
    def test_without_pieces_there_is_nothing_left_of_the_old_ones(self):
        self.machine(HILO)
        self.bring("Caja")
        for key in ("review", "save", "tray", "result"):
            self.v.frame.go(key)
            self.idle()
            self.v.remove()
            self.idle()
            self.assertEqual(self.v.frame.current(), "pieces", key)
            self.assertFalse(self.v.stage.isVisibleTo(self.v), key)
            self.v.undo()
            self.idle()
            self.assertEqual(len(self.v.doc["pieces"]), 1, key)

    def test_place_move_lock_and_open(self):
        self.machine()
        self.bring("Caja", "Tapa", size=(20, 15, 10))
        self.v.set_qty(3)
        self.v.frame.go("tray")
        self.idle()
        d = self.v.doc
        self.assertEqual(J.unplaced(d), [])
        o = d["trays"][0][0]
        node, was = f"{o['id']}:{o['copy']}", o["x"]
        self.v.plate.move(node, 7.0, 0)
        self.assertAlmostEqual(self.v.doc["trays"][0][0]["x"], was + 7, places=2)
        self.v.plate._change("No mover", locked=True)
        self.v.plate.move(node, 7.0, 0)
        self.assertAlmostEqual(self.v.doc["trays"][0][0]["x"], was + 7, places=2)
        self.v.plate.place()
        self.assertTrue(any(o["locked"] and abs(o["x"] - was - 7) < 0.01 for o in self.v.doc["trays"][0]))
        texts, menu = [], V.QMenu
        V.QMenu = type("Menu", (menu,), {"exec": lambda m, *_a: texts.extend(a.text() for a in m.actions())})
        try:
            self.v.export_current()                                      # «Exportar» del marco
        finally:
            V.QMenu = menu
        self.assertEqual(texts[0], "Abrir en mi programa…")
        self.assertTrue(any("3MF" in t for t in texts) and any("STL" in t for t in texts), texts)
        self.v.open_in_program()
        self.idle()
        self.v.open_in_program()                                         # otra vez: nunca encima de la de antes
        self.idle()
        self.assertEqual(len(set(self.opened)), 2)
        for p in self.opened:
            self.assertTrue(os.path.isfile(p))
            self.assertTrue(p.endswith(".3mf"))

    def test_without_a_program_for_3mf_it_says_where_the_file_is(self):
        self.machine()
        self.bring("Caja")
        self.v.frame.go("tray")
        self.idle()
        said = []

        def none(_p):
            raise OSError(1155, "sin programa")
        self.v._start, self.v._info = none, said.append
        self.v.open_in_program()
        self.idle()
        self.assertIn("no tiene ningún programa", said[0])

    def test_off_the_bed_is_not_saved(self):
        self.machine()
        self.bring("Caja")
        self.v.frame.go("tray")
        self.idle()
        o = self.v.doc["trays"][0][0]
        self.v.plate.move(f"{o['id']}:{o['copy']}", 500, 0)
        self.assertFalse(self.buttons(self.v.plate)["Abrir en mi programa ›"].isEnabled())

    def test_two_that_overlap_are_saved_but_not_sent_to_print(self):
        self.machine()
        self.bring("Caja", "Tapa", size=(20, 15, 10))
        self.v.frame.go("tray")
        self.idle()
        d = self.v.doc
        self.assertEqual(self.v.found_of(0), {"clash": [], "close": [], "stuck": []})
        a, b = d["trays"][0]
        self.v.plate.move(f"{a['id']}:0", b["x"] - a["x"] + 3, b["y"] - a["y"] + 3)
        self.v.export(os.path.join(self.d, "mal.3mf"))                    # sin esperar a que la página lo sepa
        self.idle()
        self.assertFalse(os.path.exists(os.path.join(self.d, "mal.3mf")))
        self.assertIn("Caja y Tapa", self.warned[-1])
        self.assertIn("sí está guardado", self.warned[-1])
        self.assertFalse(self.buttons(self.v.plate)["Abrir en mi programa ›"].isEnabled())
        self.v.save_now()
        kept = J.STORE.load(self.v.cfg, d["id"])["trays"][0]
        self.assertAlmostEqual(kept[0]["x"], b["x"] + 3, places=2)
        self.v.undo()
        self.idle()
        self.assertTrue(self.buttons(self.v.plate)["Abrir en mi programa ›"].isEnabled())

    def test_without_measures_it_asks_for_them(self):
        self.machine({"name": "Sin datos", "kind": "resin"}, None)
        self.bring("Caja")
        self.v.frame.go("tray")
        self.assertIn("Completar la ficha…", self.buttons(self.v.plate))
        self.assertEqual(self.warned, [])


class Height(Case):
    def tray(self, *names, size=(30, 20, 10), pr=RESIN, qty=1):
        self.machine(pr, GREY if pr["kind"] == "resin" else {"name": "PLA", "kind": "filament", "density": 1.24, "price": 20, "per": "kg", "min_wall_mm": 0.8})
        self.bring(*names, size=size)
        for x in self.v.doc["pieces"]:
            self.v.cur = x["id"]
            self.v.set_qty(qty)
        self.v.frame.go("tray")
        self.idle()
        return self.v.plate

    def item(self):
        return self.v.doc["trays"][0][0]

    def test_turn_with_a_ring_and_back(self):
        pg = self.tray("Caja")
        pg.set_mode("turn")
        g = self.v.stage.grip
        self.assertEqual((g["deg"], g["rings"]), ([0, 0, 0], (0, 1, 2)))
        self.v.stage.turned.emit(pg.node, [90.0, 0.0, 30.0])
        self.idle()
        o = self.item()
        np.testing.assert_allclose(S.angles(J.rotation(o)), [90, 0, 30], atol=1e-6)
        self.assertAlmostEqual(PL.extent(o, [30, 20, 10])[2], 20, places=3)
        self.assertEqual([b.n for b in pg.angle_boxes], [90, 0, 30])
        self.buttons(pg)["De pie"].click()
        self.idle()
        np.testing.assert_allclose(S.angles(J.rotation(self.item())), [0, 0, 30], atol=1e-6)
        self.v.undo()
        if "rot" in self.item():                                         # dos giros muy seguidos son un solo paso
            self.v.undo()
        self.assertNotIn("rot", self.item())

    def test_the_ring_follows_the_mouse(self):
        from render3d import scene as SC
        pg = self.tray("Caja")
        pg.set_mode("turn")
        st, seen = self.v.stage, []
        st.resize(700, 500)
        st.look()
        st.grabbed.connect(seen.append)
        path = st._ring(2)
        st._hold = st._grip_at(*path[40])
        st._hold = {**st._hold, "ring": 2, "at": 40, "path": path, "deg": [0, 0, 0.0], "from": [0, 0, 0.0], "sum": 0.0}
        for k in range(45, 104, 5):
            st._pull(*path[k])
        self.assertAlmostEqual(seen[-1][2], 60, delta=2)
        m = np.array(SC.node(st.sc, pg.node)["matrix"])
        np.testing.assert_allclose(m[:3, :3], S.UP @ S.rotation(seen[-1]) @ S.UP.T, atol=1e-9)
        st._hold = None

    def test_raise_and_lower(self):
        pg = self.tray("Caja")
        pg.set_mode("up")
        self.v.stage.raised.emit(pg.node, 12.0)
        self.assertEqual(self.item()["z"], 12)
        pg.lift(9999)
        self.assertEqual(self.item()["z"], 150)                          # no pasa de la máquina
        self.buttons(pg)["Bajar hasta la base"].click()
        self.assertNotIn("z", self.item())

    def test_what_is_locked_does_not_turn(self):
        pg = self.tray("Caja")
        pg._change("No mover", locked=True)
        pg.set_mode("turn")
        self.assertIsNone(self.v.stage.grip)
        pg.turn_to([90, 0, 0])
        self.idle()
        self.assertNotIn("rot", self.item())

    def test_separate_moves_only_what_is_needed(self):
        pg = self.tray("Caja", "Tapa", size=(20, 15, 10))
        a, b = self.v.doc["trays"][0]
        pg.move(f"{a['id']}:0", b["x"] - a["x"] + 3, b["y"] - a["y"] + 3)
        self.idle()
        self.assertTrue(self.v.stage.dots)
        self.assertFalse(self.buttons(pg)["Abrir en mi programa ›"].isEnabled())
        self.buttons(pg)["Separar todas"].click()
        self.idle()
        self.assertEqual(self.v.found_of(0), {"clash": [], "close": [], "stuck": []})
        self.assertTrue(self.buttons(pg)["Abrir en mi programa ›"].isEnabled())
        self.v.undo()
        self.idle()
        self.assertEqual(len(self.v.found_of(0)["clash"]), 1)

    def test_place_in_height_is_a_proposal(self):
        pg = self.tray("Caja", size=(60, 38, 20), qty=9)
        was = [len(t) for t in self.v.doc["trays"]]
        pg.ask_place()
        self.idle()
        self.assertEqual([len(t) for t in self.v.doc["trays"]], was)     # nada cambia hasta aceptar
        flat, high = pg.cards
        self.assertEqual((flat.rows[0][1], high.rows[0][1]), ("2", "9"))
        self.assertIsNotNone(high.pix)
        self.buttons(pg)["Usar esta"].click()
        self.idle()
        self.assertEqual([len(t) for t in self.v.doc["trays"]], [9])
        self.assertEqual(pg.mode, "move")
        got = self.v.found_of(0)
        self.assertEqual((got["clash"], got["stuck"]), ([], []))
        self.v.undo()
        self.assertEqual([len(t) for t in self.v.doc["trays"]], was)

    def test_flat_is_the_one_marked_when_height_saves_nothing(self):
        pg = self.tray("Caja", qty=2)
        pg.ask_place()
        self.idle()
        self.assertEqual([c.isChecked() for c in pg.cards], [True, False])
        pg.cards[1].click()
        self.assertEqual([c.isChecked() for c in pg.cards], [False, True])

    def test_towers(self):
        pg = self.tray("Tapa", size=(40, 30, 4), pr=HILO, qty=6)
        pg.set_mode("stack")
        self.assertFalse(self.buttons(pg)["Poner las torres"].isEnabled())
        pg._per(self.v.cur, 3)
        self.idle()
        self.buttons(pg)["Poner las torres"].click()
        self.idle()
        t = self.v.doc["trays"][0]
        self.assertEqual(sorted(round(o.get("z", 0), 1) for o in t), [0, 0, 4.2, 4.2, 8.4, 8.4])
        self.assertEqual(self.v.found_of(0), {"clash": [], "close": [], "stuck": []})
        o = next(o for o in t if o.get("z"))
        pg.move(f"{o['id']}:{o['copy']}", 3, 0)                          # la torre se mueve entera
        self.idle()
        self.assertEqual(self.v.found_of(0)["clash"], [])

    def test_nothing_fits_inside_a_solid_box(self):
        pg = self.tray("Caja", "Otra")
        pg.set_mode("nest")
        self.idle()
        self.assertNotIn("Dejarlas dentro", self.buttons(pg))
        self.buttons(pg)["Volver a la bandeja"].click()
        self.assertEqual(pg.mode, "move")

    def test_inside_a_cup(self):
        from tests.test_print3d_check import cup
        pg = self.tray("Dado", size=(9, 9, 9), pr=HILO)
        p, t = cup()
        self.v.add_files([self.file("Vaso", p - p.min(axis=0), t)])
        self.idle()
        self.v.doc["gap_mm"] = 1.0
        pg.arrive()
        self.v.commit("Separación")
        pg.set_mode("nest")
        self.idle()
        self.buttons(pg)["Dejarlas dentro"].click()
        self.idle()
        o = next(o for o in self.v.doc["trays"][0] if o.get("z"))
        self.assertAlmostEqual(o["z"], 3, delta=0.05)
        self.assertEqual(self.v.found_of(0), {"clash": [], "close": [], "stuck": []})


class Assist(Case):
    """Lo que puede hacer la IA (D-381), por su motor de siempre: proponer sin guardar, con quién lo dijo, y usar con tu clic."""

    def setUp(self):
        super().setUp()
        from ai_system import tools as T
        self.eng = T.ToolEngine()
        self.task = self.eng.task("hybrid", origin="agent")

    def ai(self, tool, ok=True, **params):
        import approval as AP
        r = self.eng.call(self.task, "print3d." + tool, params)
        if r.approval_id:
            self.eng.answer(AP.response(AP.from_dict(r.approval), "approve"))
            r = self.eng.call(self.task, "print3d." + tool, params, approval_id=r.approval_id)
        self.assertEqual(r.ok, ok, r.message)
        return r.value if ok else r.message

    def test_a_printer_is_proposed_not_saved(self):
        self.v.new_project("Uno")
        got = self.ai("printer.propose", name="La nueva", kind="filament", x_mm=220, y_mm=220, z_mm=250, who="maker", source="https://ejemplo.test/ficha")
        self.assertFalse(got["saved"])
        self.assertIn("la altura de capa", got["missing"])                # no se la inventa
        self.assertEqual(self.v.printers.all(), [])
        pg = self.v.cards
        self.assertEqual((self.v.frame.current(), pg.edits["x_mm"].text(), pg.edits["layer_mm"].text()), ("cards", "220", ""))
        self.assertTrue(any("Propuesto por la IA" in w.text() for w in pg.findChildren(QLabel)))
        self.ai("printer.propose", kind="filament", layer_mm=0.2, who="me")              # completa la misma propuesta
        self.assertTrue(pg.save())
        m = self.v.printers.all()[0]
        self.assertEqual((m["x_mm"], m["layer_mm"], m["said"], m["source"]), (220, 0.2, {"size": "maker", "layer": "me"}, "https://ejemplo.test/ficha"))
        self.assertNotIn("proposed", m)
        self.assertEqual(self.ai("printer.list")["printers"][0]["name"], "La nueva")
        self.assertEqual(self.ai("printer.read", card=m["id"])["said_by"], {"Medidas": "El fabricante", "Altura de capa": "Tú"})

    def test_leaving_does_not_offer_to_save_what_nobody_looked_at(self):
        self.machine()
        asked = []
        self.v._yes = lambda t: asked.append(t) or True
        n = len(self.v.printers.all())
        self.ai("printer.propose", name="Otra", kind="resin", x_mm=100, who="me")
        self.v.cards_back()
        self.assertEqual((asked, len(self.v.printers.all())), ([], n))
        self.v.edit_card("printer")                                      # sigue ahí, sin guardar
        self.assertEqual(self.v.cards.edits["x_mm"].text(), "100")

    def test_without_a_source_nothing_is_written(self):
        self.assertIn("https://", self.ai("printer.propose", ok=False, kind="resin", x_mm=100, who="maker"))
        self.ai("printer.propose", ok=False, kind="resin", x_mm=1, who="me")             # fuera de lo posible
        self.ai("printer.propose", ok=False, kind="resin", x_mm=100)                     # sin decir quién
        self.assertEqual(self.v.cards.drafts, {})

    def test_what_the_person_is_typing_is_not_touched(self):
        self.machine()
        pg, m = self.v.cards, self.v.printer()
        self.v.edit_card("printer", m)
        pg.edits["watts"].setText("60")
        pg._typed("watts")
        self.assertIn("sin guardar", self.ai("printer.propose", ok=False, card=m["id"], watts=90, who="me"))
        self.assertEqual(pg.edits["watts"].text(), "60")

    def test_using_a_printer_can_be_undone(self):
        self.machine()
        was, other = self.v.printer()["id"], self.v.printers.save({**HILO, "name": "Otra"})
        self.ai("printer.use", card=other["id"])
        self.assertEqual(self.v.printer()["id"], other["id"])
        self.assertTrue(all(ok for _e, ok in self.eng.undo(self.task)))
        self.assertEqual(self.v.printer()["id"], was)
        self.ai("printer.use", ok=False, card="noexiste")

    def test_a_material_is_proposed_and_used(self):
        self.machine()
        had = len(self.v.materials.all())
        got = self.ai("material.propose", name="Resina nueva", kind="resin", price=32, per="l", who="me")
        self.assertIn("la densidad", got["missing"])
        self.assertIn("los segundos de luz por capa", got["missing"])
        self.assertEqual(len(self.v.materials.all()), had)
        self.assertEqual((self.v.cards.what, self.v.cards.edits["price"].text(), self.v.cards.edits["density"].text()), ("material", "32", ""))
        self.assertTrue(self.v.cards.save())
        new = next(m for m in self.v.materials.all() if m["name"] == "Resina nueva")
        self.assertEqual((new["per"], new["said"]), ("l", {"price": "me"}))
        self.ai("material.use", card=new["id"])
        self.assertEqual(self.v.material()["id"], new["id"])
        self.assertIn("this_tray", self.ai("material.read", card=new["id"]))
        pla = self.v.materials.save({"name": "PLA", "kind": "filament"})
        self.assertIn("otro tipo", self.ai("material.use", ok=False, card=pla["id"]))

    def test_starters_say_where_they_come_from(self):
        rows = self.ai("material.starters")["materials"]
        self.assertTrue(rows and all(m["density"] and m["source"] for m in rows))
        self.assertFalse(any("price" in m for m in rows))
        self.assertIn("de dónde", self.ai("material.propose", ok=False, kind="filament", density=1.24, who="table"))
        self.ai("material.propose", name=rows[0]["name"], kind="filament", density=rows[0]["density"], who="table", source=rows[0]["source"])
        self.assertEqual(self.v.cards.values()["said"], {"density": "table"})

    def test_the_result_with_resin(self):
        self.assertIn("piezas", self.ai("result.read", ok=False))
        self.machine({**RESIN, "px_x": 650, "px_y": 400, "layer_mm": 0.5})
        self.bring("Caja", "Tapa", size=(20, 15, 10))
        self.v.frame.go("result")
        self.idle()
        got = self.ai("result.read")
        self.assertTrue(got["ready"])
        self.assertEqual((got["calculated"]["layers"], got["pieces"], got["stops"]), (20, 2, []))
        self.assertAlmostEqual(got["calculated"]["cm3"], 6, delta=0.05)
        self.assertGreater(got["calculated"]["hours"], 0)
        self.assertFalse(got["calculated"]["cost_complete"])              # no ha dado el precio de la luz ni el suyo
        self.assertEqual(self.ai("result.layer", layer=5), {"layer": 5, "of": 20, "height_mm": 2.5})
        self.idle()
        self.assertEqual(self.v.result.shown["layer"], 4)
        self.assertIn("20 capas", self.ai("result.layer", ok=False, layer=21))
        self.assertIn("filamento", self.ai("result.propose", ok=False, hours=3))
        self.ai("result.tray", ok=False, tray=9)
        self.ai("result.tray", tray=1)

    def test_what_the_program_said_is_written_not_saved(self):
        self.machine(HILO, {"name": "PLA", "kind": "filament", "density": 1.24, "price": 20, "per": "kg", "min_wall_mm": 0.8})
        self.bring("Caja")
        self.v.frame.go("result")
        self.idle()
        self.assertNotIn("hours", self.ai("result.read")["calculated"])   # con filamento no se calcula
        self.assertFalse(self.ai("result.propose", hours=2.5, grams=31)["saved"])
        pg = self.v.result
        self.assertEqual(([b.text() for b in pg.boxes], self.v.doc["results"]), (["2,5", "31"], []))
        self.assertTrue(any("Escrito por la IA" in w.text() for w in pg.side.findChildren(QLabel)))
        pg._typed(1, "3")
        self.assertIn("escribiendo", self.ai("result.propose", ok=False, hours=9))
        pg.keep_result()
        self.idle()
        self.assertEqual(self.ai("result.read")["said_by_program"], {"hours": 3, "grams": 31})
        self.assertFalse(any("Escrito por la IA" in w.text() for w in pg.side.findChildren(QLabel) if w.isVisibleTo(pg.side)))

    def test_saving_the_layers_says_why_not(self):
        from actions import bind as AB
        said = []
        self.v._info = said.append
        self.machine()
        AB.run("print3d.result.save_layers")
        self.assertIn("coloca las piezas", said[-1])
        self.bring("Caja")
        self.v.frame.go("result")
        self.idle()
        AB.run("print3d.result.save_layers")
        self.assertIn("puntos", said[-1])

    def test_nothing_that_prints_or_writes_is_open(self):
        from actions import registry as R
        for a in R.actions("ws:print3d"):
            if a.ai:
                self.assertIn(a.effect, ("none", "view", "document"), a.id)
                self.assertFalse(a.external, a.id)


class Cards(Case):
    def test_nothing_is_invented(self):
        pg = self.v.cards
        self.v.edit_card("printer")
        self.assertEqual(self.v.frame.current(), "cards")
        self.assertEqual([e.text() for e in pg.edits.values()], [""] * len(pg.edits))
        self.assertFalse(pg.save())                                      # sin nombre
        pg.name.setText("La mía")
        pg.edits["x_mm"].setText("130,5")
        pg.edits["y_mm"].setText("mucho")
        self.assertFalse(pg.save())
        self.assertIn("Fondo", pg.warn.text())
        pg.edits["y_mm"].setText("")
        self.assertTrue(pg.save())
        got = self.v.printer()                                           # el trabajo no tenía: usa esta
        self.assertEqual((got["x_mm"], got["y_mm"], got["said"]), (130.5, None, {"size": "me"}))

    def test_who_said_each_thing(self):
        self.machine()
        self.v.edit_card("material", self.v.material())
        pg = self.v.cards
        pg._who("density", "maker")
        pg._who("light", "test")
        self.assertTrue(pg.dirty())
        self.assertTrue(pg.save())
        self.assertFalse(pg.dirty())
        said = self.v.material()["said"]
        self.assertEqual((said["density"], said["light"], said["price"]), ("maker", "test", "me"))
        pg.edits["density"].setText("1,3")
        pg._typed("density")                                             # al cambiarlo a mano, ya no lo dice el bote
        pg.save()
        self.assertEqual((self.v.material()["density"], self.v.material()["said"]["density"]), (1.3, "me"))

    def test_what_was_typed_is_not_lost(self):
        self.machine()
        pg = self.v.cards
        self.v.edit_card("printer", self.v.printer())
        pg.edits["watts"].setText("60")
        pg._typed("watts")
        self.v._yes = lambda _t: False
        self.v.cards_back()
        self.assertIsNone(self.v.printer()["watts"])
        self.v.edit_card("printer", self.v.printer())
        self.assertEqual(pg.edits["watts"].text(), "60")
        self.v._yes = lambda _t: True
        self.v.cards_back()
        self.assertEqual(self.v.printer()["watts"], 60)

    def test_duplicate_find_and_remove(self):
        self.machine(HILO, None)
        pg, first = self.v.cards, self.v.printer()
        self.v.edit_card("printer", first)
        pg.duplicate()
        self.v._pick = lambda _t, rows, now=0: 0
        pg.find()
        self.assertTrue(pg.save())
        rows = self.v.printers.all()
        self.assertEqual(len(rows), 2)
        new = next(r for r in rows if r["id"] != first["id"])
        self.assertEqual((new["z_mm"], new["said"]["size"], new["source"][:8], new["nozzle_mm"]), (250, "maker", "https://", 0.4))
        self.assertEqual(self.v.printer()["id"], first["id"])            # guardar otra no cambia la del trabajo
        pg.drop()
        self.assertEqual([r["id"] for r in self.v.printers.all()], [first["id"]])

    def test_resin_safety_comes_once(self):
        seen = []
        self.v.safety = lambda: (seen.append(1), self.qs.setValue("print3d/resin_seen", True))
        self.machine(HILO, None)
        self.assertEqual(seen, [])
        self.machine()
        self.machine()
        self.assertEqual(len(seen), 1)

    def test_the_safety_sheet_is_linked_not_copied(self):
        m = self.v.materials.save(GREY)
        pdf = os.path.join(self.d, "ficha.pdf")
        open(pdf, "wb").close()
        dlg = CU.SafetyDialog(self.v.cfg, m, "#B7EE6A")
        opened = []
        dlg._choose, dlg._open = (lambda: pdf), opened.append
        dlg.sheet()
        self.assertEqual(self.v.materials.get(m["id"])["sds"], pdf)
        dlg.sheet()
        self.assertEqual(opened, [pdf])


class Result(Case):
    LITTLE = {**RESIN, "px_x": 650, "px_y": 400, "layer_mm": 0.5, "mirror": True}

    def test_layer_by_layer(self):
        self.machine(self.LITTLE)
        self.bring("Caja", "Tapa", size=(20, 15, 10))
        self.v.frame.go("result")
        self.idle()
        pg = self.v.result
        self.assertEqual((pg.got.count, pg.slider.maximum()), (20, 19))
        pg.slider.setValue(4)
        self.idle()
        self.assertEqual(pg.shown["layer"], 4)
        top = max(float((S.down(q["pos"]) @ np.asarray(i.get("rot", np.eye(3))).T + i.get("at", (0, 0, 0)))[:, 2].max()) for i in pg.shown["items"] for q in i["prims"])
        self.assertAlmostEqual(top, 2.5)
        lit = (pg.shown["img"] > 0).sum() / pg.shown["img"].size * 130 * 80
        self.assertAlmostEqual(lit, 600, delta=12)
        self.v.undo()

    def test_the_layers_are_saved_and_read_again(self):
        self.machine(self.LITTLE)
        self.bring("Caja", size=(20, 15, 10))
        self.v.frame.go("result")
        self.idle()
        out = os.path.join(self.d, "capas.zip")
        self.v._save_path = lambda *_a: out
        self.buttons(self.v.result)["Guardar las capas como imágenes"].click()
        self.idle()
        self.assertEqual(self.warned, [])
        self.assertTrue(os.path.isfile(out))
        self.assertIn("20 capas", self.v.result.said)
        self.assertIn("coincide", self.v.result.said)
        self.assertFalse(os.path.exists(out + ".nuevo"))

    def test_nothing_leaves_when_it_does_not_fit(self):
        self.machine(self.LITTLE)
        self.bring("Caja", size=(20, 15, 10))
        self.v.frame.go("tray")
        self.idle()
        o = self.v.doc["trays"][0][0]
        self.v.plate.move(f"{o['id']}:0", 500, 0)
        out = os.path.join(self.d, "capas.zip")
        self.v.write_layers(out)
        self.idle()
        self.assertFalse(os.path.exists(out) or os.path.exists(out + ".nuevo"))
        self.assertIn("se sale", self.warned[-1].lower())
        self.v.frame.go("result")
        self.idle()
        self.assertFalse(self.buttons(self.v.result)["Guardar las capas como imágenes"].isEnabled())

    def test_without_the_dots_it_says_so(self):
        self.machine()
        self.bring("Caja")
        self.v.frame.go("result")
        self.idle()
        self.assertFalse(self.buttons(self.v.result)["Guardar las capas como imágenes"].isEnabled())
        self.assertTrue(self.buttons(self.v.result)["Abrir en mi programa ›"].isEnabled())

    def test_filament_keeps_what_the_program_said(self):
        self.machine(HILO, {"name": "PLA", "kind": "filament", "density": 1.24, "price": 20, "per": "kg", "min_wall_mm": 0.8})
        self.bring("Caja")
        self.v.frame.go("result")
        self.idle()
        pg = self.v.result
        self.assertIsNone(J.result(self.v.doc, 0))
        self.buttons(pg)["Abrir en mi programa ›"].click()
        self.idle()
        self.assertEqual(len(self.opened), 1)
        for e, t in zip(pg.boxes, ("9,5", "182")):
            e.setText(t)
            e.textEdited.emit(t)
        self.buttons(pg)["Guardar el resultado"].click()
        self.idle()
        got = J.bill(self.v.doc, 0, self.v.printer(), self.v.material())
        self.assertEqual((got["told"]["hours"], round(got["total"], 2)), (9.5, 3.64))
        self.assertIn("tu precio por hora", got["lack"])
        self.assertEqual(J.normalize(self.v.doc)["results"], self.v.doc["results"])
        o = self.v.doc["trays"][0][0]
        self.v.plate.move(f"{o['id']}:0", 4, 0)
        self.assertIsNone(J.result(self.v.doc, 0))                       # la bandeja ya es otra
        self.v.undo()
        self.assertIsNotNone(J.result(self.v.doc, 0))

    def test_the_letter_of_the_mirror_test(self):
        from print3d import piece as P
        from print3d import raster as RA
        from sculpt import mesh as M
        p, t = P.letter()
        self.assertTrue(M.closed(t))
        self.assertAlmostEqual(float(M.volume(p, t)), 8 * 25 * 3)
        img = RA.Stack((p, t), {"x_mm": 15, "y_mm": 25, "z_mm": 10, "layer_mm": 1}, px=(3, 5)).image(0) > 0
        self.assertEqual(["".join("#" if v else "." for v in r) for r in img], ["###", "#..", "##.", "#..", "#.."])
        self.v.printers.save(self.LITTLE)
        self.v.mirror_test(self.v.printers.all()[0])
        self.idle()
        self.assertEqual((self.v.frame.current(), len(self.v.doc["trays"][0])), ("result", 1))
        self.assertIsNotNone(self.v.result.got)


class Kit(unittest.TestCase):
    def test_the_jobs_fill_the_width(self):
        """La barra de desplazamiento no le quita el sitio a la última columna."""
        from PySide6.QtWidgets import QApplication

        from print3d.home import Jobs
        w = Jobs("#C8F050")
        self.addCleanup(w.deleteLater)
        for n in range(1, 14):
            w.clear()
            w.addItems([f"Trabajo {i}" for i in range(n)])
            for size in ((1440, 800), (900, 480), (600, 420)):
                w.resize(*size)
                w.show()
                QApplication.processEvents()
                w.doItemsLayout()
                cols = len({w.visualItemRect(w.item(i)).x() for i in range(n)})
                self.assertEqual(cols, min(n, w.viewport().width() // w.gridSize().width()), (n, size))
                self.assertLess(w.viewport().width() - w.gridSize().width() * (w.viewport().width() // w.gridSize().width()), 40, (n, size))

    def test_a_cut_piece_ends_where_the_layer_does(self):
        p, t = box(30, 20, 10)
        for rot in (np.eye(3), PL.QUARTER, np.array([[1.0, 0, 0], [0, 0, -1], [0, 1, 0]])):
            q = p @ rot.T
            low = q.min(axis=0)
            got = S.cut(S.shown(p, t), rot, 4 + low[2])
            z = np.concatenate([(S.down(g["pos"]) @ rot.T)[:, 2] for g in got])
            self.assertAlmostEqual(float(z.max() - low[2]), 4)
            self.assertAlmostEqual(float(z.min()), float(low[2]))
        self.assertEqual(S.cut(S.shown(p, t), np.eye(3), -1), [])

    def test_stage_goes_and_comes(self):
        p = np.random.default_rng(1).normal(size=(5, 3))
        np.testing.assert_allclose(S.down(S.up(p)), p)

    def test_a_turned_copy_is_drawn_where_it_is_saved(self):
        p, t = box(30, 20, 10)
        tilt = np.linalg.qr(np.random.default_rng(2).normal(size=(3, 3)))[0]
        tilt *= np.sign(np.linalg.det(tilt))
        for o in ({"x": 5.0, "y": 7.0, "turned": True}, {"x": 5.0, "y": 7.0, "z": 4.0, **PL.turned_box(p, tilt)}):
            r, d = PL.pose(o, [30, 20, 10])
            self.assertAlmostEqual(float((p @ r.T + d)[:, 0].min()), 5.0)
            m = S.up(p) @ (S.UP @ r @ S.UP.T).T + S.up(d)
            np.testing.assert_allclose(S.down(m), p @ r.T + d, atol=1e-9)

    def test_edges_stay_sharp(self):
        p, t = box(30, 20, 10)
        got = S.shown(p, t)
        self.assertEqual(sum(len(q["tri"]) for q in got), 12)
        self.assertTrue(np.allclose(np.abs(got[0]["nrm"]).max(axis=1), 1))

    def test_angles_come_and_go(self):
        rng = np.random.default_rng(3)
        for _ in range(20):
            d = rng.uniform((-179, -89, -179), (179, 89, 179))
            np.testing.assert_allclose(S.angles(S.rotation(d)), d, atol=1e-6)
        for d in ([40, 90, 10], [40, -90, 10]):
            np.testing.assert_allclose(S.rotation(S.angles(S.rotation(d))), S.rotation(d), atol=1e-9)
        for i in range(3):                                                # cada aro gira alrededor de su eje
            a, b = [20.0, 30, 40], [20.0, 30, 40]
            b[i] += 10
            r = S.rotation(b) @ S.rotation(a).T
            np.testing.assert_allclose(r @ S.ring_axes(a)[i], S.ring_axes(a)[i], atol=1e-9)

    def test_day_and_night(self):
        """Al ir de noche a día y volver, las piezas siguen de su color y las cifras del pie vuelven a los suyos (D-536)."""
        import theme as T
        import theme_live as TL
        from print3d import tray_ui as TU
        was, now = (S.GREY, S.FAIL, S.HANG, S.RINGS, TU.TINTS), T.THEME["id"]
        w = U.cell("Coste", "2 €", "sin soportes")
        first = w.short, w.long
        c = U.Choice(TU.TINTS[0])
        c.big = "2 €"
        c.setChecked(True)
        c.grab()
        try:
            TL.switch("dia" if now != "dia" else "noche")
            self.assertEqual((S.GREY, S.FAIL, S.HANG, S.RINGS, TU.TINTS), was)
            self.assertEqual(T.moved(c.color, now), c.color)                    # el color del espacio no es de ningún tema
            self.assertIn(T.TEXT_STRONG, w.long)
            self.assertIn(T.TEXT_STRONG, w.short)
        finally:
            TL.switch(now)
        self.assertEqual((w.short, w.long, (S.GREY, S.FAIL, S.HANG, S.RINGS, TU.TINTS)), (*first, was))

    def test_numbers(self):
        self.assertEqual((U.num(1234.5), U.cm3(390), U.clock(4260), U.money(1.5)), ("1 234,5", "0,39 cm³", "1 h 11 min", "1,50 €"))


if __name__ == "__main__":
    unittest.main()
