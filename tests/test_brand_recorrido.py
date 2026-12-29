"""BRAND de principio a fin con la ventana real: marca, submarca que hereda, logotipo, color, manual en FLOW, aplicaciones, maquetas,
coherencia, portal con un Drive simulado, cerrar y volver a abrir, cambiar la marca y poner al día lo que se queda atrás."""
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import aislar  # noqa: E402

aislar.activate()
import tests._qt_env  # noqa: E402,F401

from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtGui import QColor, QPixmap  # noqa: E402
from PySide6.QtWidgets import QApplication, QColorDialog, QFileDialog, QInputDialog, QMessageBox  # noqa: E402

APP = QApplication.instance() or QApplication([])

import brand_studio.view as BV  # noqa: E402
import flow  # noqa: E402
import graphics as GV  # noqa: E402
import graphics_engine as G  # noqa: E402
from brand_core import applications as BA  # noqa: E402
from brand_core import guidelines as GL  # noqa: E402
from brand_core import mockups as MK  # noqa: E402
from brand_core import package as PK  # noqa: E402
from brand_core import refs as RF  # noqa: E402
from brand_core import store as BS  # noqa: E402
from tests.test_brand_family import FakeDrive  # noqa: E402


class Drive(FakeDrive):
    """Como el de verdad: `ensure_folder` da la que ya hay con ese nombre. `gate` para la subida a mitad; `fail` la corta."""

    def __init__(self):
        super().__init__()
        self.gate, self.fail = threading.Event(), False
        self.gate.set()

    def connected(self):
        return True

    def upload(self, path, parent, progress=None):
        self.gate.wait(30)
        if self.fail:
            raise OSError("sin conexión")
        return super().upload(path, parent, progress)


class Host:
    def __init__(self):
        self.opened, self.graphics, self.flow = [], None, None

    def open_from_flow(self, env, path):
        self.opened.append((env, path))
        return True


class RecorridoTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.cfg = os.path.join(self.dir, "cfg")
        os.makedirs(self.cfg)
        self.host, self.drive, self.said = Host(), Drive(), []
        self.old = [(QMessageBox, n, getattr(QMessageBox, n)) for n in ("question", "information", "warning")]
        self.old += [(QInputDialog, "getText", QInputDialog.getText), (QInputDialog, "getItem", QInputDialog.getItem),
                     (QColorDialog, "getColor", QColorDialog.getColor),
                     (QFileDialog, "getOpenFileName", QFileDialog.getOpenFileName),
                     (QFileDialog, "getOpenFileNames", QFileDialog.getOpenFileNames),
                     (QFileDialog, "getSaveFileName", QFileDialog.getSaveFileName)]
        for n, out in (("question", QMessageBox.Yes), ("information", QMessageBox.Ok), ("warning", QMessageBox.Ok)):
            setattr(QMessageBox, n, staticmethod(lambda _p, _t, m, *_a, out=out, **_k: (self.said.append(m), out)[1]))
        self.v = None

    def tearDown(self):
        self.close()
        for w in (self.host.graphics, self.host.flow):
            if w is not None:
                w.close()
                w.deleteLater()
        APP.processEvents()
        for o, n, f in self.old:
            setattr(o, n, staticmethod(f))
        shutil.rmtree(self.dir, ignore_errors=True)

    def open(self):
        self.v = BV.BrandStudioView(self.cfg, self.host, QSettings(os.path.join(self.dir, "b.ini"), QSettings.IniFormat))
        self.v._drive_obj = self.drive
        self.v.mockups.render = lambda *_a, **_k: None
        self.v.mockups.render.ok, self.v.mockups.render.err = (lambda: False), "prueba"
        self.v.resize(1500, 900)
        self.v.show()
        APP.processEvents()
        return self.v

    def close(self):
        if self.v is not None:
            self.v.shutdown()
            self.v.close()
            self.v.deleteLater()
            self.v = None
            APP.processEvents()

    def wait(self, done, s=40):
        end = time.monotonic() + s
        while not done() and time.monotonic() < end:
            APP.processEvents()
            time.sleep(0.01)
        self.assertTrue(done())

    def png(self, name, color):
        pm = QPixmap(400, 160)
        pm.fill(QColor(color))
        path = os.path.join(self.dir, name)
        pm.save(path)
        return path

    def color(self, hex_):
        QColorDialog.getColor = staticmethod(lambda *_a, **_k: QColor(hex_))
        self.v.add_color()

    def test_cada_logotipo_se_ve_sobre_su_fondo(self):
        """Uno oscuro no se lee sobre el programa de noche, ni uno en negativo de día."""
        v = self.open()
        QInputDialog.getText = staticmethod(lambda *_a, **_k: ("Mirlo", True))
        v.new_brand()
        self.assertEqual(v.doc["name"], "Mirlo")                  # el nombre que enseña la barra de arriba
        path = self.png("blanco.png", "#FFFFFF")
        QFileDialog.getOpenFileNames = staticmethod(lambda *_a, **_k: ([path], ""))
        v.add_logo_files()

        def corner():
            img = v.l_list.item(0).icon().pixmap(120, 80).toImage()
            return img.pixelColor(img.width() // 2, 3).name().upper()
        v._logo_set("background", "light")
        self.assertEqual(corner(), "#FFFFFF")
        v._logo_set("background", "dark")
        self.assertEqual(corner(), "#14161B")

    def recolor(self, hex_):
        self.v.frame.go("colors")
        self.v.c_list.setCurrentRow(0)
        self.v.c_hex.setText(hex_)
        self.v._color_hex()
        self.v.save_now()

    def test_todo(self):
        v = self.open()
        # marca nueva, con logotipo, colores y letras
        QInputDialog.getText = staticmethod(lambda *_a, **_k: ("Café Faro", True))
        v.new_brand()
        logo, neg = self.png("logo faro.png", "#1F4D3A"), self.png("negativo.png", "#F4EFE6")
        QFileDialog.getOpenFileNames = staticmethod(lambda *_a, **_k: ([logo, neg], ""))
        v.add_logo_files()
        for c in ("#1F4D3A", "#D9623B", "#F4EFE6"):
            self.color(c)
        v.add_family()
        v.add_family()
        v.i_fields["tagline"].textEdited.emit("El primer café")
        v._contact_set("web", "faro.example")
        v.save_now()
        self.assertEqual(sum("licencia" in w for w in v.warnings()), 1, "la misma letra dos veces, un aviso")
        mother = v.b["id"]

        # manual en FLOW y aplicaciones en GRAPHICS
        v.create_manual()
        for k in ("business_card", "poster", "social_square"):
            v.create_app(k)
        # paquete: nada queda «desfasado» por prepararlo ni por compartirlo
        pkg = v.build_package()
        self.assertFalse(PK.outdated(v.b, PK.packages(v.b)[0]))
        self.assertEqual(GL.state(GL.entries(v.b)[0], v.b), "current")
        self.assertIn("Manual", {f.split("/")[0] for f in pkg["files"]})

        # compartir: mientras sube se sigue trabajando, y el enlace no se pierde
        v.frame.go("portal")
        v.pt_expires.setText("2020-01-01")
        v.share_pkg()
        self.assertIn("ya ha pasado", self.said[-1])
        v.pt_expires.clear()
        self.drive.gate.clear()
        v.share_pkg()
        v._ident("mission")
        v.i_fields["mission"].setPlainText("Que el barrio desayune bien")
        v.save_now()
        v.share_pkg()
        self.assertIn("Espera a que acabe", self.said[-1])
        self.drive.gate.set()
        self.wait(lambda: v._drive_job is None)
        self.assertEqual(v.b["identity"]["mission"], "Que el barrio desayune bien")
        self.assertEqual(len(PK.shares(v.b)), 1)
        v.share_pkg()
        self.wait(lambda: v._drive_job is None)
        a, b = PK.shares(v.b)
        self.assertNotEqual(a["folder_id"], b["folder_id"], "dos enlaces del mismo día, dos carpetas")
        self.assertEqual(len(self.drive.perms), 2)
        # si se corta, no queda nada a medias
        self.drive.fail = True
        v.share_pkg()
        self.wait(lambda: v._drive_job is None)
        self.drive.fail = False
        self.assertIn("sin conexión", self.said[-1])
        self.assertEqual((len(PK.shares(v.b)), len(self.drive.perms)), (2, 2))

        # Ctrl+Z cambia la marca, no lo hecho con ella
        self.recolor("#445566")
        for _ in range(4):
            v.undo()
        self.assertEqual((len(PK.shares(v.b)), len(GL.entries(v.b)), len(BA.entries(v.b))), (2, 1, 3))
        for _ in range(4):
            v.redo()
        self.assertEqual(v.b["colors"][0]["hex"], "#445566")
        v.ap_list.setCurrentRow(2)
        v.remove_app()
        self.assertEqual(len(BA.entries(v.b)), 2)
        v.undo()
        self.assertEqual(len(BA.entries(v.b)), 3, "quitar de la lista sí se deshace")

        # submarca: hereda, sigue a la madre y lo suyo es suyo
        QInputDialog.getItem = staticmethod(lambda _p, _t, _l, items, *_a, **_k: (items[0], True))
        QInputDialog.getText = staticmethod(lambda *_a, **_k: ("Faro Eventos", True))
        v.new_child()
        child = v.b["id"]
        self.assertEqual(v.b["colors"][0]["hex"], "#445566")
        self.assertEqual(PK.shares(v.b), [])
        v.create_manual()
        m = BS.load(self.cfg, mother)            # la madre cambia por otro lado («Mi marca», otro panel)
        m["colors"][0]["hex"] = "#23395B"
        BS.save(self.cfg, m)
        v.hide()
        v.show()
        APP.processEvents()
        self.assertEqual(v.b["colors"][0]["hex"], "#23395B", "al volver, la hija sigue a la madre")
        self.assertEqual(GL.state(GL.entries(v.b)[0], v.b), "outdated")
        self.recolor("#8A2BE2")
        self.assertNotIn("colors", v.b["inherit"])
        self.assertEqual(BS.load(self.cfg, mother)["colors"][0]["hex"], "#23395B")

        # cerrar y abrir: sigue en la misma, y se vuelve a la madre
        self.close()
        v = self.open()
        self.assertEqual(v.b["id"], child)
        v._fill_pick(mother)
        v._open_selected()

        # lo que se ha quedado atrás, con un cartel abierto en GRAPHICS y el manual abierto en FLOW
        apps = {g["kind"]: g for g in BA.entries(v.b)}
        self.assertEqual(len(v._old_apps()), 3)
        self.wait(lambda: "Se han quedado atrás" in v.d_used.text())
        gr = self.host.graphics = GV.GraphicsView(self.cfg)
        path = apps["poster"]["target"]["path"]
        gr.load_design(G.load(path))
        gr._disk = G.disk_stamp(path)
        t = G.text_el(gr.d, "Escrito a mano y sin guardar", "title")
        gr.d["pages"][0]["elements"].append(t)
        gr.rebuild()
        gr.commit()
        fl = self.host.flow = flow.FlowView(self.cfg)
        fl.open_path(GL.entries(v.b)[0]["doc"])
        n = next(i for i in range(v.ap_list.count()) if "Tarjeta" in v.ap_list.item(i).text())
        v.ap_list.setCurrentRow(n)
        v.ap_status.setCurrentIndex(v.ap_status.findData("approved"))
        v._app_set_status()
        self.assertEqual(v.update_all_apps(), 3)
        self.assertEqual(v._old_apps(), [])
        self.assertEqual(len(BA.entries(v.b)), 4, "la aprobada se queda y tiene su copia")
        self.assertEqual(v.update_all_apps(), 0, "y no pide otra copia cada vez")
        self.assertNotIn("Tarjeta", RF.summary(self.cfg, v.b).split("Se han quedado atrás")[-1])
        gr.save_now()
        disk = json.dumps(G.load(path), ensure_ascii=False)
        self.assertIn("Escrito a mano y sin guardar", disk)
        self.assertIn("#23395B", disk.upper())
        self.assertEqual(gr.d["id"], G.load(path)["id"], "sin copia «cambió fuera»")
        self.assertEqual(BA.state(BA.entry(v.b, apps["poster"]["id"]), v.b)[0], "current")
        v._ident("tagline")                      # con algo sin guardar en la marca, el manual también queda apuntado
        v.i_fields["story"].setPlainText("Abrió en 1950")
        v.frame.go("guidelines")
        v.update_manual()
        self.assertNotIn("(s)", self.said[-1])
        self.assertEqual(GL.state(GL.entries(v.b)[0], v.b), "current")
        fl.save_now()
        self.assertIn("Abrió en 1950", json.dumps(GL.load_manual(GL.entries(v.b)[0]), ensure_ascii=False))

        # coherencia y maquetas
        v.run_check()
        self.assertNotIn("0 ", v.ck_info.text())
        v.frame.go("mockups")
        self.assertTrue(MK.ensure_defaults(self.cfg, v.b))

        # logotipos movidos: se dice dónde está uno y aparecen los dos, sin dejar atrás los diseños
        new = os.path.join(self.dir, "Marca")
        os.makedirs(new)
        for p in (logo, neg):
            shutil.move(p, new)
        v._fill_logos()
        self.assertFalse(v.l_find.isHidden())
        QFileDialog.getOpenFileName = staticmethod(lambda *_a, **_k: (os.path.join(new, "logo faro.png"), ""))
        self.assertEqual(v.find_file(v.b["logos"][0]), 2)
        self.assertTrue(v.l_find.isHidden())
        self.assertEqual(v._old_apps(), [])

        # la copia para otros no lleva enlaces; duplicar tampoco
        out = os.path.join(self.dir, "faro.pfbrand")
        QFileDialog.getSaveFileName = staticmethod(lambda *_a, **_k: (out, ""))
        v.export_brand()
        with open(out, encoding="utf-8") as f:
            self.assertNotIn("drive.example", f.read())
        shares = len(PK.shares(v.b))
        v.show_versions()                        # y volver a una versión no los pierde
        self.assertEqual(len(PK.shares(v.b)), shares)
        v.duplicate()
        self.assertEqual(PK.shares(v.b), [])

        # al cerrar a mitad de una subida, el enlace queda apuntado
        v._fill_pick(mother)
        v._open_selected()
        v.frame.go("portal")
        v.share_pkg()
        self.close()
        v = self.open()
        v._fill_pick(mother)
        v._open_selected()
        self.assertEqual(len(PK.shares(v.b)), shares + 1)
        self.assertEqual(len(self.drive.perms), shares + 1)


if __name__ == "__main__":
    unittest.main()
