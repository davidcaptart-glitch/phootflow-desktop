"""Impresión 3D de punta a punta: traer de FORMS, SCULPT, JOYERÍA y archivo; arreglar, preparar y sacar; disco lleno, carpeta movida y archivos dañados."""
import errno
import glob
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import numpy as np
from PySide6.QtWidgets import QLabel

from forms import export as FE
from print3d import bring as BR
from print3d import job as J
from print3d import piece as P
from print3d import save as SV
from print3d import view as V
from sculpt import mesh as M
from tests import forms_parts as FP
from tests.test_print3d_view import GREY, HILO, RESIN, Case, box


def full(*_a, **_k):
    raise OSError(errno.ENOSPC, "No space left on device")


def size(p):
    return np.sort(np.ptp(p, axis=0))


class Trip(Case):
    def setUp(self):
        super().setUp()
        self.told, self.asked, self.yes = [], [], True
        self.v._info = self.told.append
        self.v._yes = lambda t: self.asked.append(t) or self.yes
        os.makedirs(self.v.cfg, exist_ok=True)

    def path(self):
        return J.STORE.path_of(self.v.cfg, self.v.doc["id"])

    # ------------------------------------------------------------ traer
    @unittest.skipUnless(FP.HAS, FP.WHY)
    def test_a_forms_part_cut_in_two_comes_as_two_and_tells_when_it_changes(self):
        from forms import gestures as G
        from forms.store import STORE
        from render3d import link as LK
        from tests.test_forms_split import block
        from forms import doc as D
        part, _ = block()
        G.split(part, "YZ", 20)
        d = D.new_form("Bloque", part)
        STORE.save(self.v.cfg, d)
        self.v.add_linked(LK.pieces(self.v.cfg)[0])
        self.idle()
        xs = self.v.doc["pieces"]
        self.assertEqual(len(xs), 2, self.warned)
        self.assertAlmostEqual(sum(x["mm3"] for x in xs), 60 * 400, delta=1)
        self.v._look_sources()
        self.idle()
        self.assertEqual(self.v.stale, set())
        D.set_param(D.first(d), "ancho", 100)
        STORE.save(self.v.cfg, d)
        self.v._look_sources()
        self.idle()
        self.assertEqual(self.v.stale, {x["id"] for x in xs})
        self.assertAlmostEqual(sum(x["mm3"] for x in self.v.doc["pieces"]), 60 * 400, delta=1)      # la de aquí no cambia sola

    def test_a_sculpt_figure(self):
        from render3d import link as LK
        from sculpt import store as ST
        from tests import sculpt_drawing as SD
        ST.save(self.v.cfg, SD.model(self.d, 6.0)[0])
        self.v.add_linked(LK.figures(self.v.cfg)[0])
        self.idle()
        self.assertEqual(self.warned, [])
        self.assertTrue(self.v.doc["pieces"])
        for x in self.v.doc["pieces"]:
            self.assertTrue(M.closed(J.mesh(self.v.cfg, self.v.doc, x)[1]))
            self.assertGreater(min(x["size"]), 0)

    @unittest.skipUnless(FP.HAS, FP.WHY)
    def test_the_wax_of_a_jewel_is_known_and_never_hollowed(self):
        from forms import engine as E
        from jewelry import make as MK
        from jewelry import project as PJ
        from tests.test_jewelry_make import SOL, full as shop
        doc, e = PJ.new("Anillo", SOL), E.Engine()
        try:
            got = MK.Job(e, doc, shop(1.7, "cut")).write_print(os.path.join(self.d, "otro nombre.stl"))
        finally:
            e.close()
        PJ.note(doc, "print", got["path"])
        PJ.STORE.save(self.v.cfg, doc)
        self.machine()
        self.v._pick = lambda *a: self.fail("un STL de Joyería está en mm: no hay que preguntar")
        self.v.add_files([got["path"]])
        self.idle()
        x = self.v.doc["pieces"][0]
        self.assertEqual(x["no_hollow"], BR.WAX)
        np.testing.assert_allclose(size(J.mesh(self.v.cfg, self.v.doc, x)[0]), np.sort(got["bbox"]), atol=0.01)
        self.assertFalse(BR.wax(self.v.cfg, self.file("Caja", *box(5, 5, 5))))

    def test_files_that_are_not_what_they_say(self):
        good = self.file("Buena", *box(10, 10, 10))
        with open(good, "rb") as f:
            data = f.read()
        bad = {"cortado.3mf": data[:len(data) // 2], "vacio.stl": b"", "texto.stl": b"hola", "nada.obj": b"# nada\n", "raro.glb": b"glTF" + bytes(30), "raro.ply": b"ply\nformat ascii 1.0\n",
               "foto.3mf": b"\x89PNG\r\n\x1a\n" + bytes(50)}
        for name, b in bad.items():
            with open(os.path.join(self.d, name), "wb") as f:
                f.write(b)
            self.warned.clear()
            self.v.add_files([os.path.join(self.d, name)])
            self.idle()
            self.assertEqual(len(self.warned), 1, name)
            self.assertIn(name, self.warned[0])
            for w in ("Error", "error", "expect", "Expect", "File", "not ", "invalid", "buffer", "PhootFlow ("):
                self.assertNotIn(w, self.warned[0])
        self.assertEqual(self.v.doc["pieces"], [])
        self.v.add_files([good])
        self.idle()
        self.assertEqual(len(self.v.doc["pieces"]), 1)

    # ------------------------------------------------------------ de punta a punta
    def test_from_open_box_to_the_printer(self):
        for pr, mt in ((RESIN, GREY), (HILO, None)):
            self.v.new_project("Punta a punta")
            self.machine(pr, mt)
            p, t = box(30, 20, 40)
            stl = os.path.join(self.d, "abierta.stl")
            FE.write_stl(stl, p, t[:-1])                                    # le falta una cara
            self.v._pick = lambda _t, _items, now=0: now
            self.v.add_files([stl])
            self.idle()
            x = self.v.piece()
            self.v.frame.go("review")
            self.idle()
            if not M.closed(J.mesh(self.v.cfg, self.v.doc, x)[1]):
                self.v.review.repair(False)
                self.idle()
            p2, t2 = J.mesh(self.v.cfg, self.v.doc, self.v.piece())
            self.assertTrue(M.closed(t2))
            self.assertAlmostEqual(M.volume(p2, t2), 24000, places=3)                # con su cara y sin rehacerla: mide lo mismo
            self.v.set_qty(4)
            self.v.frame.go("tray")
            self.idle()
            self.assertEqual(J.unplaced(self.v.doc), [])
            for ext in (".3mf", ".stl"):
                out = os.path.join(self.d, f"fuera-{pr['kind']}{ext}")
                self.v.export(out)
                self.idle()
                self.assertTrue(os.path.isfile(out), self.warned)
                back, _n = P.from_file(P.read(out), units="mm", up="Z")
                want = SV.meshes(J.output(self.v.cfg, self.v.doc, self.v.tray))
                got = np.concatenate([b["pos"] for b in back])
                np.testing.assert_allclose(size(got), size(np.concatenate([q for q, _t in want])), atol=0.01, err_msg=ext)
                self.assertAlmostEqual(sum(M.volume(b["pos"], b["tri"]) for b in back), sum(M.volume(q, u) for q, u in want), delta=2)
            self.assertEqual(self.warned, [])

    def test_nothing_is_sent_with_the_disk_full(self):
        self.machine()
        self.bring("Caja")
        self.v.frame.go("tray")
        self.idle()
        with mock.patch("print3d.view.os.makedirs", full):
            self.v.open_in_program()
        self.assertEqual(len(self.warned), 1)
        out = os.path.join(self.d, "x.3mf")
        with mock.patch("print3d.save._write_3mf", full):
            self.v.export(out)
            self.idle()
        self.assertEqual(len(self.warned), 2)
        self.assertTrue(all("espacio" in w or "lleno" in w for w in self.warned), self.warned)
        self.assertEqual((self.opened, os.path.exists(out), glob.glob(self.d + "/*.part*")), ([], False, []))

    def test_closed_and_opened_it_prints_the_same_in_a_program_that_reads_it(self):
        self.machine(HILO, None)
        self.bring("Caja", "Tapa")
        x = self.v.piece()
        self.v.edit(x, "Girar", lambda y: J.set_turn(self.v.cfg, self.v.doc, y, [[1, 0, 0], [0, 0, -1], [0, 1, 0]], "De lado"), "Girando")
        self.idle()
        self.v.set_qty(3)
        self.v.frame.go("tray")
        self.idle()

        def program(path):                                                  # el de la impresora: otro proceso, que solo tiene el archivo
            code = "import sys,json; from library import models3d as L; m,_s=L.read(sys.argv[1],want_scene=True); print(json.dumps([m['units'],m['tris'],m['size']]))"
            got = subprocess.run([sys.executable, "-c", code, path], capture_output=True, text=True, cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
            self.opened.append(json.loads(got.stdout.strip().splitlines()[-1]))
        self.v._start = program
        self.v.open_in_program()
        self.idle()
        pid = self.v.doc["id"]
        self.v.shutdown()
        self.v.deleteLater()
        self.v = V.Print3DView(self.v.cfg, None, ask=False, settings=self.qs)
        self.v._warn, self.v._start = self.warned.append, program
        self.v.open_project(pid)
        self.v.frame.go("tray")
        self.idle()
        self.v.open_in_program()
        self.idle()
        self.assertEqual(self.warned, [])
        self.assertEqual(len(self.opened), 2)
        self.assertEqual(self.opened[0], self.opened[1])
        self.assertEqual(self.opened[0][:2], ["mm", 48])

    def test_too_big_for_the_bed_says_what_to_do(self):
        self.machine()
        self.bring("Viga", size=(300, 20, 20))
        self.v.frame.go("tray")
        self.idle()
        text = " ".join(w.text() for w in self.v.plate.side.findChildren(QLabel))
        self.assertIn("tráela en trozos", text)
        self.v.export(os.path.join(self.d, "v.3mf"))
        self.idle()
        self.assertFalse(os.path.exists(os.path.join(self.d, "v.3mf")))

    # ------------------------------------------------------------ guardar
    def test_full_disk_asks_before_changing_job_and_keeps_trying(self):
        self.bring("Caja")
        self.v.new_project("Otro")
        other = self.v.doc["id"]
        self.bring("Tapa")
        self.v.save_now()
        self.v.set_qty(7)
        mine, self.yes = self.v.doc["id"], False
        self.assertEqual(mine, other)
        first = next(r["id"] for r in J.STORE.list_projects(self.v.cfg) if r["id"] != mine)
        with mock.patch.object(J.STORE, "save", full):
            for go in (self.v.new_project, lambda: self.v.open_project(first), self.v.duplicate, self.v.save_version):
                go()
                self.assertEqual((self.v.doc["id"], self.v.piece()["qty"]), (mine, 7))
            self.assertEqual(len(self.asked), 4)
            self.v._unsaved = ""
            self.v.save_now()
            self.v.save_now()
            self.assertEqual(len(self.warned), 1)                           # una vez, no a cada intento
            self.assertTrue(self.v.retry.isActive())
        self.v.save_now()
        self.assertFalse(self.v.retry.isActive())
        self.assertEqual(J.STORE.load(self.v.cfg, mine)["pieces"][0]["qty"], 7)

    def test_opening_the_one_that_is_open_keeps_the_last_change(self):
        self.bring("Caja")
        self.v.save_now()
        self.v.set_qty(5)
        self.v.open_project(self.v.doc["id"])
        self.assertEqual(self.v.piece()["qty"], 5)

    def test_a_folder_that_goes_away_is_not_made_again_empty(self):
        self.bring("Caja")
        self.v.save_now()
        home = J.folder(self.v.cfg, self.v.doc)
        shutil.move(home, home + "x")
        self.v.set_qty(3)
        self.assertFalse(self.v.save_now())
        self.assertFalse(os.path.exists(home))
        self.assertIn("ya no está en su sitio", self.warned[0])
        shutil.move(home + "x", home)
        self.assertTrue(self.v.save_now())
        self.assertEqual(J.STORE.load(self.v.cfg, self.v.doc["id"])["pieces"][0]["qty"], 3)

    # ------------------------------------------------------------ archivos dañados y de otro equipo
    def test_a_damaged_job_is_listed_and_opens_with_the_last_good(self):
        self.bring("Caja")
        self.v.save_now()
        J.STORE.snapshot(self.v.cfg, self.v.doc, "buena")
        pid, path = self.v.doc["id"], self.path()
        self.v.new_project("Otro")
        with open(path, "w") as f:
            f.write('{"format": "phoot')
        self.v.frame.go("panel")
        self.v._refresh_panel()
        self.assertTrue(any("dañado" in self.v.list.item(i).text() for i in range(self.v.list.count())))
        self.assertTrue(self.v.open_path(path))
        self.assertEqual((self.v.doc["id"], len(self.v.doc["pieces"])), (pid, 1))
        self.assertIn("dañado", self.told[-1])
        self.assertTrue(glob.glob(path + ".*dañado"))

    def test_a_damaged_job_without_copies_says_so(self):
        self.v.new_project("Solo")
        path = self.path()
        self.v.new_project("Otro")
        shutil.rmtree(J.STORE.versions_dir(self.v.cfg, os.path.basename(os.path.dirname(path))), ignore_errors=True)
        with open(path, "w") as f:
            f.write("{")
        now = self.v.doc["id"]
        self.assertFalse(self.v.open_path(path))
        self.assertEqual(self.v.doc["id"], now)
        self.assertIn("No hay ninguna versión guardada", self.warned[-1])

    def test_a_whole_folder_from_another_pc_brings_its_pieces(self):
        self.bring("Caja", "Tapa")
        self.v.save_now()
        away = os.path.join(self.d, "memoria", "trabajo")
        shutil.copytree(J.folder(self.v.cfg, self.v.doc), away)
        self.v.shutdown()
        self.v.deleteLater()
        self.v = V.Print3DView(os.path.join(self.d, "otro"), None, ask=False, settings=self.qs)
        self.v._warn, self.v._info = self.warned.append, self.told.append
        path = glob.glob(away + "/*" + J.EXT)[0]
        self.assertTrue(self.v.open_path(path))
        self.idle()
        self.assertEqual((self.v.lost, self.told, self.warned), ({}, [], []))
        self.assertEqual(len(self.v.doc["pieces"]), 2)
        alone = os.path.join(self.d, "suelto" + J.EXT)                      # solo el archivo: se dice lo que falta
        shutil.copy(path, alone)
        shutil.rmtree(os.path.join(J.folder(self.v.cfg, self.v.doc), "mallas"))
        self.assertTrue(self.v.open_path(alone))
        self.idle()
        self.assertIn("«Caja»", self.told[-1])
        self.assertEqual(len(self.v.lost), 1)                               # las dos cajas son iguales: una sola malla

    def test_a_damaged_mesh_is_said_and_bringing_it_again_heals_it(self):
        self.machine()
        self.bring("Caja")
        self.v.save_now()
        mesh = glob.glob(os.path.join(J.folder(self.v.cfg, self.v.doc), "mallas", "*.npz"))[0]
        with open(mesh, "r+b") as f:
            f.truncate(100)
        self.v._meshes.clear()
        self.v.open_project(self.v.doc["id"])
        self.idle()
        self.assertIn("dañada", list(self.v.lost.values())[0])
        self.v.frame.go("pieces")
        self.assertIn("Quitar la pieza", self.buttons(self.v.pieces))
        self.v.export(os.path.join(self.d, "no.3mf"))
        self.idle()
        self.assertFalse(os.path.exists(os.path.join(self.d, "no.3mf")))
        self.v.remove()
        self.v.add_files([os.path.join(self.d, "Caja.3mf")])
        self.idle()
        self.assertEqual(self.v.lost, {})
        J.load(mesh)

    def test_the_trip_through_its_versions(self):
        self.bring("Caja")
        self.v._text = lambda *_a: "Uno"
        self.v.ask = True
        self.v.save_version()
        self.v.ask = False
        self.v.set_qty(9)
        self.v._pick = lambda _t, items, now=0: next(i for i, s in enumerate(items) if "Uno" in s)
        self.v.versions()
        self.assertEqual(self.v.piece()["qty"], 1)
        self.v.undo()
        self.assertEqual(self.v.piece()["qty"], 9)


del Case
if __name__ == "__main__":
    tempfile.tempdir = tempfile.gettempdir()
    unittest.main()
