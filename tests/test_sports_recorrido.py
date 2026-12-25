"""SPORTS de punta a punta, con la ventana real, un club y menores inventados y dos cámaras con los mismos nombres de archivo:
plantilla, partido, clasificar, permisos, copiar a las familias, y lo que pasa después: repetir la copia, exportar otra vez,
cerrar y abrir, mover la carpeta, retirar un permiso, volver a una versión y un archivo dañado. Fotos sintéticas analizadas con
Events de verdad; la Papelera, simulada. SPORTS no comparte nada en Drive."""
import datetime as dt
import json
import os
import shutil
import tempfile
import time
import unittest
from unittest import mock

import tests._qt_env  # noqa: F401
from tests.test_celebration_recorrido import analyze

from PIL import Image, ImageDraw
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication, QInputDialog

import sports.assign as SA
import sports.copies as CP
import sports.finder as F
import sports.model as SM
import sports.view as V

app = QApplication.instance() or QApplication([])
RED, BLUE = (200, 16, 46), (20, 40, 160)
PLANTILLA = ("Nombre;Apellidos;Dorsal;Equipo;Fecha de nacimiento;Tutor\n"
             "Lucía;García;4;Infantil A;01/02/2014;Ana Ruiz\nLucía;García;9;Cadete;01/02/2011;Eva García\n"
             "Leo;Prueba;2;Infantil A;03/03/2014;Tutor Dos\nNora;Prueba;3;Infantil A;04/04/2014;Tutor Tres\n")


def camera(folder: str, n: int, make: str, model: str) -> None:
    """Dos jugadores por foto, uno de cada equipo; el análisis de Events y las dos personas que vería el detector."""
    os.makedirs(folder)
    for i in range(n):
        im = Image.new("RGB", (480, 320), (70 + i * 9, 120, 90 + i * 5))
        d = ImageDraw.Draw(im)
        d.rectangle((90, 60, 170, 300), fill=RED)
        d.rectangle((300, 60, 380, 300), fill=BLUE)
        ex = im.getexif()
        ex.get_ifd(0x8769)[0x9003] = (dt.datetime(2026, 11, 14, 11) + dt.timedelta(minutes=i * 5)).strftime("%Y:%m:%d %H:%M:%S")
        ex[0x10F], ex[0x110] = make, model
        im.save(os.path.join(folder, f"DSC{i:04d}.jpg"), quality=88, exif=ex)
    analyze(folder)
    p = os.path.join(folder, "Editadas", ".phootflow", "analisis.json")
    with open(p, encoding="utf-8") as f:
        rows = json.load(f)
    for r in rows.values():
        r["data"]["objects"] = [["persona", .9, 90 / 480, 40 / 320, 170 / 480, 310 / 320],
                                ["persona", .9, 300 / 480, 40 / 320, 380 / 480, 310 / 320]]
    with open(p, "w", encoding="utf-8") as f:
        json.dump(rows, f)


def deliver(folder: str) -> None:
    """Lo que deja EVENTS al exportar."""
    ent = os.path.join(folder, "Editadas", "Entrega", "Color")
    os.makedirs(ent, exist_ok=True)
    for f in os.listdir(folder):
        if f.endswith(".jpg"):
            shutil.copy2(os.path.join(folder, f), ent)


class Recorrido(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.cfg = os.path.join(self.dir, "cfg")
        self.a, self.b = os.path.join(self.dir, "Sabado A"), os.path.join(self.dir, "Sabado B")
        camera(self.a, 8, "SONY", "ILCE-6700")
        camera(self.b, 5, "NIKON CORPORATION", "NIKON Z 6_2")
        for f in (self.a, self.b):
            deliver(f)
        self.before = self.originals(self.a, self.b)
        self.msgs, self.asked, self.bin, self.yes = [], [], [], True
        p = mock.patch.object(CP, "trash", lambda ps: [self.bin.append(x) or os.remove(x) for x in ps])
        p.start()
        self.addCleanup(p.stop)
        self.out = os.path.join(self.dir, "Para las familias")
        self.v = None
        self.addCleanup(self.close)
        self.open()

    @staticmethod
    def originals(*folders):
        out = {}
        for d in folders:
            for e in os.scandir(d):
                if e.name.endswith(".jpg"):
                    with open(e.path, "rb") as f:
                        out[os.path.basename(d).replace(" movida", ""), e.name] = f.read()
        return out

    def open(self):
        v = self.v = V.SportsView(self.cfg)
        v.qs = QSettings(os.path.join(self.dir, "s.ini"), QSettings.IniFormat)
        v._info = self.msgs.append
        v._ask = lambda t: self.asked.append(t) or self.yes
        v._run_import_dialog = lambda dlg: True
        v.resize(1290, 700)
        v.show()
        app.processEvents()
        return v

    def close(self):
        if self.v is not None:
            self.v.shutdown()
            self.v.close()
            self.v.deleteLater()
            self.v = None
            app.processEvents()

    def club(self):
        """Club, plantilla con dos Lucía García, partido con dos cámaras, clasificado y con los permisos."""
        v = self.v
        v.create_club("C.D. Ribera")
        p = os.path.join(self.dir, "plantilla.csv")
        with open(p, "w", encoding="utf-8-sig") as f:
            f.write(PLANTILLA)
        v.import_roster(p)
        self.assertIn("4 nuevos", self.msgs[-1])
        d = v.doc
        team = next(t for t in d["teams"] if t["name"] == "Infantil A")
        SM.update(d, "teams", team["id"], colors="rojo", sport="futbol")
        self.e = SM.add(d, "events", date="2026-11-14", teams=[team["id"]], rival="Villar Norte", rival_colors="azul",
                        sport="futbol")
        v._changed("Partido")
        v.show_section("events")
        v._refresh_all(select={"events": self.e["id"]})
        v.link_session(self.a, "Ana")
        v.link_session(self.b, "Leo")
        self.sa, self.sb = self.e["sessions"]
        v.show_section("classify")
        v.classify_event(wait=True)
        self.assertIn("Clasificadas 2 de 2 sesiones", v.cl_sum.text())
        self.assertEqual({a["state"] for a in self.data(self.sa)["assign"]}, {"suggested"})      # nada se confirma solo
        self.lu, self.lu2, self.leo, self.nora = (a["id"] for a in d["athletes"])
        for a in d["athletes"]:
            SM.update(d, "athletes", a["id"], consent={"image": "si", "publish": "si", "by": a["guardian"]})
        for i in range(5):                                             # mismos nombres en las dos cámaras
            for s in (self.sa, self.sb):
                F.assign_photo(d, s["id"], f"DSC{i:04d}.jpg", "athlete", self.lu)
        F.assign_photo(d, self.sa["id"], "DSC0004.jpg", "athlete", self.leo)
        F.assign_photo(d, self.sa["id"], "DSC0006.jpg", "athlete", self.lu2)
        v._changed("Quién sale")
        v.save_now()

    def data(self, s):
        import workspaces.photo_sessions as PS
        return SA.load(PS.out_dir(s), self.v.doc["id"], self.e["id"])

    def pick(self, aid):
        self.v.show_section("finder")
        fd = self.v.finder
        fd.fill_athletes()
        for r in range(fd.list.count()):
            if str(fd.list.item(r).data(256)).endswith(aid):
                fd.list.setCurrentRow(r)
        app.processEvents()
        return fd

    def copy(self, aid):
        fd = self.pick(aid)
        fd.copy_dialog(self.out, ("athlete", "event"), run=True)
        return fd.done_note.text()

    def tree(self):
        return sorted(os.path.relpath(os.path.join(a, f), self.out) for a, _d, fs in os.walk(self.out) for f in fs)

    def test_copias(self):
        """Copiar, repetir, exportar otra vez, un permiso que falta y dos menores que se llaman igual."""
        self.club()
        SM.update(self.v.doc, "athletes", self.leo, consent={"image": "no"})
        note = self.copy(self.lu)
        self.assertIn("9 fotos copiadas", note)
        self.assertIn("también sale Leo Prueba, sin permiso", note)              # la foto con Leo no va a otra familia
        first = self.tree()
        self.assertEqual(len(first), 9)
        for _ in range(2):
            self.assertIn("9 ya estaban", self.copy(self.lu))
            self.assertEqual(self.tree(), first)                                 # repetir no duplica
        self.copy(self.lu2)
        self.assertEqual(len({x.split(os.sep)[0] for x in self.tree()}), 2)      # cada Lucía García, su carpeta
        p = os.path.join(self.a, "Editadas", "Entrega", "Color", "DSC0000.jpg")  # exportada otra vez en EVENTS
        Image.new("RGB", (480, 320), (9, 9, 9)).save(p)
        os.utime(p, (time.time() + 5, time.time() + 5))
        self.assertIn("1 cambiada", self.copy(self.lu))
        self.assertEqual(len(self.tree()), 10)
        hit = next(h for h in self.v.finder.hits if h.photo == "DSC0001.jpg" and h.session["id"] == self.sa["id"])
        F.decide(self.v.doc, hit, "rejected", athlete=self.lu)                   # no era ella
        self.v.finder.load_hits()
        self.assertIn("1 copia que ya no va", self.copy(self.lu))
        self.assertEqual(len(self.bin), 2)                                       # la antigua y la que sobraba
        self.assertEqual(self.originals(self.a, self.b), self.before)

    def test_permiso_retirado(self):
        """Una familia retira su permiso después de copiar: se dice en todas partes y las copias se pueden quitar."""
        self.club()
        self.copy(self.lu)
        n = len(self.tree())
        V.STORE.snapshot(self.cfg, self.v.doc, "Con permiso")
        SM.update(self.v.doc, "athletes", self.lu, consent={"image": "no", "publish": "no"})
        self.v._changed("Permiso")
        self.v.show_section("panel")
        self.v._refresh_panel()
        self.assertIn(f"{n} fotos copiadas que hoy no irían", self.v.p_warn.text())
        fd = self.pick(self.lu)
        self.assertFalse(fd.out_row.isHidden())
        changed = os.path.join(self.out, self.tree()[0])                         # la familia retocó una: no es nuestra
        with open(changed, "ab") as f:
            f.write(b"x")
        fd.b_drop.click()
        self.assertEqual(len(self.bin), n - 1)
        self.assertEqual(len(self.tree()), 1)
        self.assertIn("alguien las ha cambiado", self.msgs[-1])
        # volver a una versión de antes no le devuelve el permiso
        with mock.patch.object(QInputDialog, "getItem", lambda *a, **k: (next(x for x in a[3] if "Con permiso" in x), True)):
            self.v.open_versions()
        self.assertIn("Vuelta a una versión", str(self.v.doc["log"]))
        self.assertEqual(SM.item(self.v.doc, "athletes", self.lu)["consent"]["image"], "no")

    def test_carpeta_movida(self):
        """La carpeta se mueve, se cierra PhootFlow y se vuelve a abrir: se dice, se señala y no se pierde nada."""
        self.club()
        self.copy(self.lu)
        cid, eid = self.v.doc["id"], self.e["id"]
        done = self.data(self.sa)["assign"]
        new = self.a + " movida"
        os.rename(self.a, new)
        self.close()
        v = self.open()
        v.open_club(cid)
        self.e = SM.item(v.doc, "events", eid)
        self.sa, self.sb = self.e["sessions"]
        v.show_section("panel")
        v._refresh_panel()
        self.assertIn("No encuentro la carpeta de «Sabado A»", v.p_warn.text())
        v.show_section("events")
        v._refresh_all(select={"events": eid})
        v._refresh_sessions()
        v.t_sess.selectRow(0)
        self.assertFalse(v.b_find.isHidden())
        self.assertFalse(v.find_session(self.b))                                 # la de la otra cámara, no
        self.assertIn("ya está en", self.msgs[-1])
        n = len(SM.all_sessions(v.doc))
        self.assertTrue(v.find_session(new))
        self.assertEqual(len(SM.all_sessions(v.doc)), n)
        self.assertEqual(self.data(self.sa)["assign"], done)
        self.assertTrue(v.b_find.isHidden())
        self.assertIn("10 ya estaban", self.copy(self.lu))                       # y la copia no se repite
        self.assertEqual(self.originals(new, self.b), self.before)

    def test_movida_mientras_se_trabaja_y_archivo_danado(self):
        """Mover la carpeta con la ventana abierta no crea otra vacía; un sports.json dañado se aparta."""
        self.club()
        fd = self.pick(self.lu)
        hit = next(h for h in fd.hits if h.session["id"] == self.sa["id"])
        new = self.a + " movida"
        os.rename(self.a, new)
        fd.decide(hit, "rejected")
        self.assertFalse(os.path.exists(self.a))
        self.assertTrue(any("No se ha guardado" in m for m in self.msgs))
        os.rename(new, self.a)
        p = SA.path_of(os.path.join(self.a, "Editadas"))
        with open(p, "w", encoding="utf-8") as f:
            f.write("{roto")
        F.assign_photo(self.v.doc, self.sa["id"], "DSC0007.jpg", "athlete", self.nora)
        self.assertEqual(len(self.data(self.sa)["assign"]), 1)
        self.assertTrue([x for x in os.listdir(os.path.dirname(p)) if x.startswith("sports.dañado")])


if __name__ == "__main__":
    unittest.main()
