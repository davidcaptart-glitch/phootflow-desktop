"""PORTRAIT de punta a punta, con la ventana real y una sesión inventada: planificar, fotos, selección, asistente, retoque, luz y
fondo, galería, respuesta del cliente, entrega y comp card, y lo que pasa después: cerrar y abrir, repetir la entrega, cambiar una
foto, retirar un permiso y mover la carpeta. Fotos sintéticas analizadas con Events de verdad y Drive simulado. El recorrido
cortando la luz a mitad está en `tests/recorrido_espacios.py`."""
import json
import os
import shutil
import tempfile
import time
import unittest
from unittest import mock

import tests._qt_env  # noqa: F401
from tests.test_celebration_recorrido import analyze, camera
from tests.test_portrait_delivery import LinkDrive

from PySide6.QtCore import QSettings, Qt
from PySide6.QtWidgets import QApplication

import portrait.compcard as CC
import portrait.delivery as DV
import portrait.lighting as LT
import portrait.model as RM
import portrait.privacy as PP
import portrait.retouch as RTC
import portrait.store as RS
import portrait.view as V
import ratings as RT

app = QApplication.instance() or QApplication([])


class Recorrido(unittest.TestCase):
    N = 12

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.cfg = os.path.join(self.dir, "cfg")
        self.folder = os.path.join(self.dir, "Ana")
        camera(self.folder, self.N, "SONY", "ILCE-6700", 0, 1)
        self.drive, self.bin, self.said, self.asked = LinkDrive(), [], [], []
        self.before = self.originals()
        self.v = None

    def tearDown(self):
        self.close()

    def originals(self) -> dict:
        out = {}
        for e in os.scandir(self.folder):
            if e.is_file() and e.name.endswith(".jpg"):
                with open(e.path, "rb") as f:
                    out[e.name] = f.read()
        return out

    # -------------------------------------------------------------- la ventana
    def open(self):
        v = self.v = V.PortraitView(self.cfg, None, QSettings(os.path.join(self.dir, "p.ini"), QSettings.IniFormat))
        v._info = v._warn = self.said.append
        v._confirm = lambda t: self.asked.append(t) or True
        v.drive_factory = lambda: self.drive
        v.share_dialog = lambda i: {"name": i["name"], "profile": "", "days": "default", "mark_scope": "", "comments": True}
        v.trash_fn = lambda ps: [self.bin.append(p) or os.remove(p) for p in ps]
        v.resize(1290, 700)
        v.show()
        end = time.time() + 20
        while time.time() < end and v.doc is None and RS.STORE.list_projects(self.cfg):
            app.processEvents()
        return v

    def close(self):
        if self.v is not None:
            self.v.shutdown()
            self.v.close()
            self.v.deleteLater()
            self.v = None
            app.processEvents()

    def reopen(self):
        self.close()
        return self.open()

    def go(self, key):
        self.v.show_section(key)
        self.assertEqual(self.v.frame.current(), key)
        app.processEvents()

    def pick(self, lst, *names):
        lst.clearSelection()
        for i in range(lst.count()):
            if lst.item(i).data(Qt.UserRole) in names:
                lst.item(i).setSelected(True)

    def path(self, name):
        return os.path.join(self.folder, name)

    def out(self):
        root = os.path.join(self.folder, "Editadas", DV.OUT_DIR)
        return {os.path.relpath(os.path.join(b, f), root).replace("\\", "/"): os.stat(os.path.join(b, f)).st_mtime_ns
                for b, _d, fs in os.walk(root) for f in fs}

    def up(self):
        return [f["name"] for f in self.drive.files.values() if not f.get("folder") and not f.get("trashed")]

    # -------------------------------------------------------------- hasta la entrega
    def full(self):
        v = self.open()
        v.create_project("Ana, actriz", "actor_model", "2027-03-02", "Ana Pérez")
        self.assertIn("Fotos", v.p_next.text())                      # la planificación ya viene hecha con el tipo
        self.go("plan")
        RM.update(v.doc, "shots", v.doc["shots"][0]["id"], status="done")
        v._changed("Toma hecha")
        analyze(self.folder)
        self.go("photos")
        v.link_folder(self.folder)
        self.assertIn(f"{self.N} fotos en 1 carpeta", v.ph_total.text())
        self.go("selection")
        self.assertEqual(v.s_grid.count(), self.N)
        self.sel = [f"DSC{i:04d}.jpg" for i in (1, 4, 7, 9)]
        self.pick(v.s_grid, *self.sel)
        self.assertEqual(v.apply_marks(flag=1, rating=4), 4)
        v = self.reopen()                                            # se cierra con la selección recién hecha
        self.assertEqual((v.doc["name"], v._picked, v.doc["shots"][0]["status"]), ("Ana, actriz", 4, "done"))
        self.go("assistant")
        self.assertTrue(v.review_assistant(wait=True))
        self.assertEqual(v._a_measured, self.N)
        self.go("retouch")
        self.assertEqual(v.r_list.count(), 4)
        self.assertEqual(v.apply_retouch(wait=True), 4)              # sin elegir ninguna: a todas
        self.pick(v.r_list, self.sel[0])
        self.assertEqual(v.remove_retouch(), 1)                      # con una elegida: solo esa
        self.assertIn(self.sel[0], self.asked[-1])
        self.assertEqual([bool(RTC.photo_level(self.path(n))) for n in self.sel], [False, True, True, True])
        self.go("light")
        self.pick(v.l_list, self.sel[1])
        self.assertEqual(v.apply_light("backdrop", wait=True), 1)
        self.assertEqual([bool(LT.photo_marks(self.path(n))) for n in self.sel], [False, True, False, False])
        self.go("privacy")
        for use in ("portfolio", "casting"):
            v.pv_uses[use].setChecked(True)
        v = self.reopen()                                            # y con el retoque y los permisos puestos
        self.go("delivery")
        self.assertTrue(v.send_gallery(wait=True))
        self.assertEqual({os.path.basename(p) for p in v.doc["galleries"][0]["photos"]}, set(self.sel))
        self.assertEqual(len(self.up()), 4)
        self.assertFalse(v.d_old.isVisible())
        self.comment(self.sel[1], "Me encanta, la elijo")
        self.assertTrue(v.collect_answers(wait=True))
        self.assertEqual(v.accept_answers(), 1)
        self.assertTrue(RT.read(self.path(self.sel[1]))["client"])
        self.assertFalse(v.d_old.isVisible())                        # el ♥ no es una edición
        for k in ("full", "web"):
            v.d_checks[k][0].setChecked(True)
        self.assertTrue(v.send_delivery(wait=True))
        self.assertEqual(len(self.up()), 12)
        self.assertTrue(v.make_comp_card(wait=True))
        self.assertTrue(os.path.isfile(CC.last(v.doc)["design"]))
        self.assertTrue(v.comp_card_pdf().endswith(".pdf"))
        self.assertEqual(self.originals(), self.before)
        v = self.reopen()
        self.go("panel")
        self.assertIn("Todo hecho", v.p_next.text())
        self.assertFalse(v.p_warn.isVisible())
        self.go("delivery")
        return v

    def comment(self, name, text):
        fid = next(k for k, f in self.drive.files.items() if not f.get("folder") and os.path.splitext(name)[0] in f["name"])
        self.drive.say(fid, text)

    # -------------------------------------------------------------- pruebas
    def test_recorrido(self):
        v = self.full()

        # repetir la entrega sin cambios: ni nombres nuevos ni copias de más
        was = self.out()
        self.assertTrue(v.make_delivery(wait=True))
        self.assertEqual(set(self.out()), set(was))

        # una foto menos y otra más: cada una conserva su número y la que sobra se ofrece quitarla
        RT.write(self.path(self.sel[0]), flag=-1)
        RT.write(self.path("DSC0011.jpg"), flag=1)
        self.go("panel")
        self.go("delivery")
        self.assertIn(f"1 foto que has rechazado todavía está ahí: {self.sel[0]}", v.d_old.text())
        num = {os.path.basename(f["source"]): os.path.basename(f["path"]) for f in v._d_last()["files"] if f["profile"] == "full"}
        self.assertTrue(v.make_delivery(wait=True))
        now = {os.path.basename(f["source"]): os.path.basename(f["path"]) for f in v._d_last()["files"] if f["profile"] == "full"}
        self.assertEqual({k: now[k] for k in self.sel[1:]}, {k: num[k] for k in self.sel[1:]})
        self.assertEqual(now["DSC0011.jpg"], "Ana Pérez - 05.jpg")
        self.assertIn("de una entrega anterior que ya no", self.asked[-1])
        self.assertNotIn("Entrega completa/" + num[self.sel[0]], self.out())
        self.assertTrue(all(p.startswith(os.path.join(self.folder, "Editadas", DV.OUT_DIR)) for p in self.bin))

        # una foto cambia después de enviarla
        p = RT.settings_path(self.path(self.sel[2]))
        with open(p, encoding="utf-8") as f:
            s = json.load(f)
        with open(p, "w", encoding="utf-8") as f:
            json.dump(dict(s, exposure=0.8), f)
        self.go("panel")
        self.go("delivery")
        for w in (v.d_old, v.d_fold):
            self.assertIn("Has editado 1 foto después de", w.text())
            self.assertIn(self.sel[2], w.text())
        self.assertTrue(v.send_gallery(wait=True))
        self.assertFalse(v.d_old.isVisible())
        self.assertTrue(v.send_delivery(wait=True))
        self.assertFalse(v.d_fold.isVisible())
        self.assertEqual(len(self.up()), 12)

        # el cliente retira el permiso y se deja el enlace abierto: se sigue diciendo
        self.go("privacy")
        v.choose_links = lambda aff: []
        v.pv_uses["portfolio"].setChecked(False)
        self.go("panel")
        self.assertIn("sigue abierto en Drive", v.p_warn.text())
        self.go("delivery")
        self.assertIn("se retiró", v.d_fold.text())
        self.assertFalse(v.d_checks["web"][0].isEnabled())
        self.go("privacy")
        v.pv_uses["portfolio"].setChecked(True)
        v.choose_links = lambda aff: aff["links"]
        v.pv_uses["portfolio"].setChecked(False)
        self.until(lambda: v._job is None)
        self.assertEqual(DV.exposed(self.cfg, v.doc), [])

        # volver a una versión de antes no olvida lo entregado ni devuelve un permiso retirado
        old = json.loads(json.dumps(v.doc))
        old.update(galleries=[], deliveries=[])
        old["privacy"]["consent"]["uses"]["portfolio"] = True
        with mock.patch.object(V.QInputDialog, "getItem", side_effect=lambda *a: (a[3][0], True)), \
                mock.patch.object(RS.STORE, "restore_version", lambda _p: old):
            RS.STORE.snapshot(self.cfg, v.doc, "Una")
            v.open_versions()
        self.assertTrue(v.doc["galleries"] and v.doc["deliveries"])
        self.assertFalse(v.doc["privacy"]["consent"]["uses"]["portfolio"])
        self.assertEqual(self.originals(), self.before)

    def until(self, ok, secs=60):
        end = time.time() + secs
        while time.time() < end:
            app.processEvents()
            if ok():
                return
            time.sleep(.005)
        self.fail("no acaba")

    def test_carpeta_movida(self):
        v = self.full()
        was, shared = self.out(), sorted(self.up())
        self.comment(self.sel[2], "Esta también me encanta")
        self.assertTrue(v.collect_answers(wait=True))                # contesta antes de moverla; se confirma después
        old = self.folder
        new = os.path.join(self.dir, "Otro disco", "Ana")
        self.go("panel")
        os.makedirs(os.path.dirname(new))
        os.rename(old, new)

        # mientras falta: se dice en todas partes y nada se quita
        v = self.reopen()
        self.go("panel")
        self.assertIn("No encuentro las fotos de «Ana»", v.p_warn.text())
        for key, w in (("selection", "s_count"), ("retouch", "r_count"), ("light", "l_count"), ("assistant", "a_count")):
            self.go(key)
            self.assertIn("No encuentro las fotos", getattr(v, w).text(), key)
        self.go("delivery")
        self.assertFalse(v.d_send.isEnabled() or v.d_make.isEnabled() or v.d_up.isEnabled())
        with self.assertRaises(DV.NotAllowed):
            DV.publish_gallery(self.drive, self.cfg, v.doc, [{"path": "x"}])
        with self.assertRaises(DV.NotAllowed):
            DV.export(v.doc, [{"path": "x"}], ["full"])
        self.assertEqual(sorted(self.up()), shared)

        # decir dónde está
        self.go("photos")
        v.t_sess.selectRow(0)
        self.assertTrue(v.b_find.isVisible())
        other = os.path.join(self.dir, "Otra")
        camera(other, 2, "SONY", "ILCE-6700", 0, 9)
        os.rename(os.path.join(other, "DSC0001.jpg"), os.path.join(other, "OTRA.jpg"))
        self.assertFalse(v.find_session(other))
        self.assertIn("solo están 0 de las 4", self.said[-1])
        v.link_folder(new)                                           # enlazarla como nueva también vale
        self.assertIn("parece la misma", self.asked[-1])
        self.folder = new
        self.assertEqual([s["folder"] for s in v.doc["sessions"]], [new])
        self.assertFalse(v.b_find.isVisible())
        self.assertEqual(v._picked, 4)
        self.assertFalse(os.path.exists(old))

        # y todo sigue: lo entregado, lo enviado, lo que contestó y la comp card
        v = self.reopen()
        self.go("delivery")
        self.assertFalse(v.d_old.isVisible() or v.d_fold.isVisible())
        self.assertEqual(v.accept_answers(), 1)
        self.assertTrue(RT.read(self.path(self.sel[2]))["client"])
        self.assertFalse(os.path.exists(old))                        # nada se ha escrito en el sitio de antes
        ids = {k for k, f in self.drive.files.items() if not f.get("folder") and not f.get("trashed")}
        self.assertTrue(v.send_gallery(wait=True))
        self.assertTrue(v.make_delivery(wait=True))
        self.assertEqual(set(self.out()), set(was))
        self.assertEqual({k for k, f in self.drive.files.items() if not f.get("folder") and not f.get("trashed")}, ids)
        with open(CC.last(v.doc)["design"], encoding="utf-8") as f:
            d = json.load(f)
        ps = [e["path"] for pg in d["pages"] for e in pg["elements"] if e.get("path")]
        self.assertTrue(ps and all(os.path.isfile(p) for p in ps))
        self.assertTrue(PP.copies(self.cfg, v.doc))
        self.assertEqual(self.originals(), self.before)

        # deshacer no devuelve la carpeta a donde ya no está
        while v.hist.can_undo():
            v.undo()
        self.assertTrue(all(s["folder"] == new for s in v.doc["sessions"]))

    def test_sensible_y_movida(self):
        """Una sesión íntima: solo por correo. Al mover la carpeta sigue siendo la misma galería, sin fotos repetidas."""
        v = self.open()
        v.create_project("Boudoir de Ana", "boudoir", "2027-03-02", "Ana")
        v.doc["client"]["email"] = "ana@example.com"
        self.assertTrue(v.doc["privacy"]["sensitive"])
        analyze(self.folder)
        v.link_folder(self.folder)
        for n in ("DSC0001.jpg", "DSC0004.jpg"):
            RT.write(self.path(n), flag=1)
        self.go("retouch")
        self.assertEqual(v.apply_retouch(wait=True), 0)              # sin permiso para la IA no se toca
        self.assertIn("Privacidad", self.said[-1])
        self.go("delivery")
        self.assertTrue(v.send_gallery(wait=True))
        self.assertEqual([len(self.up()), v.doc["galleries"][0]["kind"]], [2, "private"])
        self.assertFalse(v.send_delivery(wait=True))                 # la entrega final, solo a una carpeta
        self.assertTrue(v.make_delivery(wait=True))
        self.comment("Foto 01", "Me encanta")
        self.close()
        new = os.path.join(self.dir, "Otro", "Ana")
        os.makedirs(os.path.dirname(new))
        os.rename(self.folder, new)
        v = self.open()
        self.assertTrue(v.find_session(new))
        old, self.folder = self.folder, new
        self.go("delivery")
        self.assertTrue(v.collect_answers(wait=True))
        self.assertEqual(v.accept_answers(), 1)
        self.assertTrue(RT.read(self.path("DSC0001.jpg"))["client"])
        self.assertTrue(v.send_gallery(wait=True))
        self.assertEqual(len(self.up()), 2)
        self.assertFalse(os.path.exists(old))
        self.assertEqual(self.originals(), self.before)


if __name__ == "__main__":
    unittest.main()
