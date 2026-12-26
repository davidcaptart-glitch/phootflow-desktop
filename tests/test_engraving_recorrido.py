"""GRABADO después de trabajar: duplicar, mover la carpeta de datos, abrir el trabajo en otro equipo, y un dibujo o un trabajo
dañados. Vista real de GRABADO con un VECTOR de mentira; sin máquina ni red."""
import os
import shutil
import unittest
from unittest import mock

import tests._qt_env  # noqa: F401
import tests.test_engraving as TE

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QFileDialog, QMessageBox

import engraving.imageprep as IP
import engraving.model as EM
import engraving.store as ES


class Recorrido(TE.TestView):
    def setUp(self):
        super().setUp()
        self.said = []
        for k, r in (("question", QMessageBox.Yes), ("warning", QMessageBox.Ok), ("information", QMessageBox.Ok)):
            p = mock.patch.object(QMessageBox, k, side_effect=lambda *a, r=r, **kw: (self.said.append(a[2]), r)[1])
            p.start()
            self.addCleanup(p.stop)
        self.v.open_project(self.project()["id"])
        self.v.create_design()
        self.v.close_designer()
        src = TE._photo(os.path.join(self.dir, "f.png"))
        with mock.patch.object(QFileDialog, "getOpenFileName", return_value=(src, "")):
            self.v.import_file()
        self.out = os.path.join(self.dir, "placa.svg")
        EM.export_svg(self.v.doc, self.out)
        self.v._changed("Exportar")
        self.v.save_now()
        self.id = self.v.doc["id"]

    def photos(self, doc):
        return [n["href"] for n in IP.image_nodes(EM.load_design(doc))]

    def other(self, cfg):
        """La vista en otra carpeta de datos."""
        from engraving import view as EV
        v = EV.EngravingView(cfg, self.host)
        v.qs = QSettings(os.path.join(self.dir, "otra.ini"), QSettings.IniFormat)
        self.addCleanup(v.deleteLater)
        return v

    def test_la_copia_no_esta_exportada(self):
        self.v.duplicate_project()
        self.assertNotEqual(self.v.doc["id"], self.id)
        self.assertEqual(self.v.doc["exports"], [])
        self.assertEqual(len(ES.load(self.cfg, self.id)["exports"]), 1)

    def test_carpeta_de_datos_movida(self):
        new = os.path.join(self.dir, "otro sitio")
        shutil.copytree(self.cfg, new)
        os.rename(self.cfg, self.cfg + "_ya no")
        v = self.other(new)
        v.open_project(self.id)
        self.assertEqual(EM.design_status(v.doc), "ok")
        self.assertTrue(EM.design_path(v.doc).startswith(new))
        self.assertTrue(self.photos(v.doc)[0].startswith(new) and os.path.isfile(self.photos(v.doc)[0]))
        os.rename(self.cfg + "_ya no", self.cfg)

    def test_una_copia_no_escribe_en_el_trabajo_de_partida(self):
        """Con las dos carpetas en el disco, cada una usa lo suyo."""
        new = os.path.join(self.dir, "copia")
        shutil.copytree(self.cfg, new)
        v = self.other(new)
        v.open_project(self.id)
        self.assertTrue(EM.design_path(v.doc).startswith(new))
        self.assertTrue(self.photos(v.doc)[0].startswith(new))
        self.assertTrue(self.photos(ES.load(self.cfg, self.id))[0].startswith(self.cfg))

    def test_abrir_un_trabajo_de_otro_equipo_trae_su_dibujo(self):
        usb = os.path.join(self.dir, "usb")
        shutil.copytree(self.pdir(self.v.doc), usb)
        os.rename(self.cfg, self.cfg + "_lejos")
        cfg2 = os.path.join(self.dir, "pc2")
        v = self.other(cfg2)
        self.assertTrue(v.open_path(os.path.join(usb, ES.STORE.project_file)))
        self.assertEqual(EM.design_status(v.doc), "ok")
        self.assertTrue(EM.design_path(v.doc).startswith(cfg2))
        self.assertTrue(self.photos(v.doc)[0].startswith(cfg2))
        os.rename(self.cfg + "_lejos", self.cfg)

    def test_dibujo_danado_con_el_programa_cerrado(self):
        p = EM.design_path(self.v.doc)
        for how in ("dañado", "perdido"):
            with self.subTest(how):
                self.v._set_doc(None)
                if how == "dañado":
                    with open(p, "wb") as f:
                        f.write(b"{roto")
                else:
                    os.remove(p)
                self.said.clear()
                self.v.open_project(self.id)
                self.assertEqual(len(self.said), 1)
                self.assertEqual(len(self.photos(self.v.doc)), 1)
                self.assertEqual(EM.design_status(self.v.doc), "ok")
        self.assertEqual(len([n for n in os.listdir(os.path.dirname(p)) if n.endswith(".dañado")]), 1)

    def test_decir_que_no_conserva_la_copia_buena(self):
        p = EM.design_path(self.v.doc)
        self.v._set_doc(None)
        with open(p, "wb") as f:
            f.write(b"{roto")
        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.No):
            self.v.open_project(self.id)
        self.assertIn("dañado", self.v.d_link.text())
        self.assertFalse(self.v.b_export.isEnabled())
        self.v.doc["notes"] = "otra cosa"
        self.v._changed("Notas")
        self.v.save_now()
        self.v.open_project(self.id)                              # la segunda vez dice que sí
        self.assertEqual(len(self.photos(self.v.doc)), 1)

    def test_trabajo_danado(self):
        ES.snapshot(self.cfg, self.v.doc, "buena")
        self.v._set_doc(None)
        with open(ES.path_of(self.cfg, self.id), "w") as f:
            f.write("{roto")
        self.v._fill_projects()
        texts = [self.v.proj_list.item(i).text() for i in range(self.v.proj_list.count())]
        self.assertTrue(any(t.startswith("⚠ Llavero") for t in texts), texts)
        self.v.open_project(self.id)
        self.assertEqual(self.v.doc["name"], "Llavero")
        self.assertEqual(len(self.photos(self.v.doc)), 1)
        self.assertFalse(any("⚠" in self.v.proj_list.item(i).text() for i in range(self.v.proj_list.count())))

    def test_trabajo_danado_con_una_version_de_antes_del_dibujo(self):
        for x in ES.versions(self.cfg, self.id):
            os.remove(x["path"])
        ES.snapshot(self.cfg, dict(self.v.doc, design=None, assets={}), "sin dibujo")
        self.v._set_doc(None)
        with open(ES.path_of(self.cfg, self.id), "w") as f:
            f.write("{roto")
        self.v.open_project(self.id)
        self.assertEqual(len(self.photos(self.v.doc)), 1)


for _n in dir(TE.TestView):                                       # las pruebas de la vista no se repiten aquí
    if _n.startswith("test_"):
        setattr(Recorrido, _n, None)

if __name__ == "__main__":
    unittest.main()
