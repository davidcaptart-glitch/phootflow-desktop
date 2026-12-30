"""SIGNAGE STUDIO · las seis pantallas de la lámina SignageProduccion (D-340), con el rótulo inventado de `tests/signage_norte.py`.
Sin red, sin diálogos y sin los ajustes del equipo. Lo que necesita OpenGL se comprueba con ventana (`QT_QPA_PLATFORM=windows`)."""
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401

from PySide6.QtCore import QPoint, QSettings, Qt  # noqa: E402
from PySide6.QtGui import QImage  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])

from signage import catalog as SC  # noqa: E402
from signage import client as CL  # noqa: E402
from signage import handover as HO  # noqa: E402
from signage import panels as PN  # noqa: E402
from signage import produce as PD  # noqa: E402
from signage import measuring as ME  # noqa: E402
from signage import measure_page as MS  # noqa: E402
from signage import survey as SV  # noqa: E402
from signage import model as SM  # noqa: E402
from signage import placing as PL  # noqa: E402
from signage import sheet as SH  # noqa: E402
from signage import stage3d as S3  # noqa: E402
from signage import store as SS  # noqa: E402
from signage import vehicle3d as V3  # noqa: E402
from signage.view import SignageView  # noqa: E402
from tests import signage_norte as N  # noqa: E402

GL = app.platformName() != "offscreen"


def differ(a: QImage, b: QImage) -> float:
    """Cuánto cambian dos imágenes (media por canal, 0…255)."""
    import numpy as np
    import export_formats as EF
    x, y = (EF.qimage_to_array(i.convertToFormat(QImage.Format_RGB888))[..., :3].astype(float) for i in (a, b))
    return float(np.abs(x - y).mean())


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.src = tempfile.mkdtemp()
        cls.pid = N.project(cls.src)["id"]

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.src, ignore_errors=True)

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.cfg = os.path.join(self.dir, "cfg")
        shutil.copytree(self.src, self.cfg)
        self.v = SignageView(self.cfg, ask=False, settings=QSettings(os.path.join(self.dir, "s.ini"), QSettings.IniFormat))
        self.v.resize(1291, 700)
        self.v.show()
        self.v.open_project(self.pid)
        app.processEvents()

    def tearDown(self):
        self.v.shutdown()
        self.v.hide()
        self.v.deleteLater()
        app.processEvents()
        shutil.rmtree(self.dir, ignore_errors=True)

    @property
    def doc(self):
        return self.v.doc

    def go(self, key):
        self.v.show_section(key)
        app.processEvents()
        return self.v.current_page()


class Sitio(unittest.TestCase):
    """Medidas, juntas y copias, sin ventana."""

    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp()
        cls.doc = N.project(cls.dir, False)
        cls.veh = SC.Catalog(cls.dir).get(N.VAN)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)

    def face(self, f):
        return SH.load_face(self.dir, self.doc["id"], self.doc["active_variant"], f)

    def el(self, d, name):
        return next(e for e in SH.art_elements(d) if PL.name(e) == name)

    def test_la_junta_se_mide_con_las_letras_y_no_con_su_hueco(self):
        left, right = self.face("left"), self.face("right")
        self.assertEqual(PL.crosses(left, self.veh, "left"), [])
        got = PL.crosses(right, self.veh, "right")
        self.assertEqual({PL.name(e) for e, _g in got}, {"Logotipo", "Climatización", "Teléfono"})
        self.assertTrue(all(g["opens"] and g["name"] == "la junta de la puerta corredera" for _e, g in got))
        e = self.el(left, "Logotipo")                          # el hueco del texto es más ancho que lo escrito
        e["w"] += 3000
        self.assertEqual(PL.crosses(left, self.veh, "left"), [])

    def test_las_franjas_y_los_fondos_no_avisan(self):
        d = self.face("right")
        self.assertFalse(any(PL.matters(e, d) for e in SH.art_elements(d) if e["type"] not in ("text", "image", "qr")
                             and SH._el_box(e)[2] - SH._el_box(e)[0] > 0.6 * d["w"]))

    def test_apartar_mueve_lo_justo_y_dice_lo_que_no_cabe(self):
        d = self.face("right")
        y = {PL.name(e): e["y"] for e in PL.movable(d)}
        left = PL.apart(d, self.veh, "right")
        self.assertEqual(left, [PL.said(e) for e, _g in PL.crosses(d, self.veh, "right")])
        self.assertNotIn("NORTE", left)
        self.assertEqual(self.el(d, "Logotipo")["y"], y["Logotipo"])
        self.assertEqual(PL.hits(d, self.veh, "right"), [])    # apartarse de una junta no lo pone sobre un cristal

    def test_pisar_la_manilla_se_dice_con_sus_dm2(self):
        h = PL.hits(self.face("rear"), self.veh, "rear")[0]
        self.assertEqual((PL.said(h["el"]), h["what"]), ("NORTE", "la manilla"))
        self.assertAlmostEqual(h["dm2"], 1.3, delta=0.1)

    def test_en_el_otro_lado_a_la_misma_distancia_del_morro_y_sin_invertir(self):
        a, b = self.face("left"), self.face("right")
        e = self.el(a, "Logotipo")
        self.assertTrue(PL.take_off(e, b))
        self.assertIsNone(PL.twin(e, b))
        n = PL.copy_to(e, a, "left", b, "right")
        self.assertNotEqual(n["id"], e["id"])
        self.assertEqual(n["text"], e["text"])
        self.assertFalse(n.get("flip_x"))
        for (k1, v1), (k2, v2) in zip(PL.measures(e, a, "left"), PL.measures(n, b, "right")):
            self.assertEqual(k1, k2)
            self.assertAlmostEqual(float("".join(c for c in v1 if c.isdigit())), float("".join(c for c in v2 if c.isdigit())), delta=1)
        self.assertLess([x["id"] for x in b["elements"]].index(n["id"]),
                        next(i for i, x in enumerate(b["elements"]) if SH.is_template(x)))

    def test_escalar_deja_quieta_la_esquina_contraria(self):
        d = self.face("left")
        e = self.el(d, "Logotipo")
        a, cap = PL.ink(e), PL.cap_mm(e)
        PL.scale(e, 1.5, (0, 0))
        b = PL.ink(e)
        self.assertAlmostEqual(a[0], b[0], delta=0.5)
        self.assertAlmostEqual(a[1], b[1], delta=0.5)
        self.assertAlmostEqual((b[2] - b[0]) / (a[2] - a[0]), 1.5, delta=0.02)
        self.assertAlmostEqual(PL.cap_mm(e), cap * 1.5, delta=0.5)


class Mover(Base):
    def drag(self, w, a, dx, dy):
        QTest.mousePress(w, Qt.LeftButton, Qt.NoModifier, a)
        for i in range(1, 5):
            QTest.mouseMove(w, a + QPoint(dx * i // 4, dy * i // 4))
        QTest.mouseRelease(w, Qt.LeftButton, Qt.NoModifier, a + QPoint(dx, dy))
        app.processEvents()

    def saved(self, face="left"):
        d = SH.load_face(self.cfg, self.pid, self.doc["active_variant"], face)
        return PL.ink(next(e for e in d["elements"] if PL.name(e) == "Logotipo"))

    def middle(self, p):
        b = PL.ink(p.el)
        return p.canvas.px((b[0] + b[2]) / 2, (b[1] + b[3]) / 2).toPoint()

    def test_the_page_is_laid_out_before_the_3d(self):
        """Lo recién puesto ocupa su sitio al momento: montar la vista 3D tarda y dejaba ese rato las tarjetas encima del vehículo."""
        self.v.resize(1244, 592)
        p = self.go("move3d")
        self.v.cars.want = lambda _vid: None                   # sin 3D: solo lo que se coloca
        p.refresh()                                            # y se mira sin dar ni una vuelta más
        self.assertTrue(p.said)
        for n in p.said:
            self.assertGreaterEqual(n.height(), n.minimumSizeHint().height(), n.title)
        self.assertGreaterEqual(p.widget().height(), p.widget().minimumSizeHint().height())
        self.assertGreaterEqual(p.c_meas.y(), p.canvas.geometry().bottom())

    def test_arrastrar_en_la_lamina_guarda_y_se_deshace(self):
        p = self.go("move3d")
        self.assertEqual(self.v.frame.current(), "look3d")     # la barra sigue en «Vista 3D»
        self.assertEqual(PL.name(p.el), "Logotipo")
        a, k = self.saved(), p.canvas.geom()[0]
        self.drag(p.canvas, self.middle(p), 40, 12)
        b = self.saved()
        self.assertAlmostEqual(b[0] - a[0], 40 / k, delta=1)
        self.assertAlmostEqual(b[1] - a[1], 12 / k, delta=1)
        self.v.undo()
        self.assertEqual(self.saved(), a)
        self.v.redo()
        self.assertEqual(self.saved(), b)

    def test_las_flechas_son_un_solo_paso(self):
        p = self.go("move3d")
        a = self.saved()
        for _ in range(3):
            QTest.keyClick(p.canvas, Qt.Key_Right)
        QTest.keyClick(p.canvas, Qt.Key_Down, Qt.ShiftModifier)
        p._keys_done()
        self.assertAlmostEqual(self.saved()[0] - a[0], 3, delta=0.01)
        self.assertAlmostEqual(self.saved()[1] - a[1], 10, delta=0.01)
        self.assertEqual(len(p.past), 1)

    def test_avisa_de_la_junta_y_la_aparta(self):
        p = self.go("move3d")
        right = next(n for n in p.said if n.title.startswith("En el lado derecho"))
        self.assertEqual(right.title, "En el lado derecho, el teléfono cruza la junta de la puerta corredera")
        self.assertIn("Lado izquierdo: ningún texto", " ".join(x.title for x in p.said if x.kind == "ok"))
        p.apart("right")
        self.assertEqual(p.face, "right")
        self.assertNotIn("NORTE", [PL.said(e) for e, _g in p.problems()["right"]["cross"]])

    def test_ponerlo_y_quitarlo_de_otro_lado(self):
        p = self.go("move3d")
        p.other["rear"].setChecked(False)
        self.assertIsNone(PL.twin(p.el, SH.load_face(self.cfg, self.pid, p.vid, "rear")))
        p.other["rear"].setChecked(True)
        self.assertIsNotNone(PL.twin(p.el, SH.load_face(self.cfg, self.pid, p.vid, "rear")))

    def test_lo_aprobado_no_se_mueve(self):
        SM.set_status(self.doc, "approved")
        p = self.go("move3d")
        a = self.saved()
        self.drag(p.canvas, self.middle(p), 40, 0)
        QTest.keyClick(p.canvas, Qt.Key_Right)
        p._keys_done()
        self.assertEqual(self.saved(), a)
        self.assertFalse(any(c.isEnabled() for c in p.other.values()))
        self.assertIn("aprobada", p.said[-1].title)

    @unittest.skipUnless(GL, "sin OpenGL en offscreen")
    def test_mover_en_el_3d_mueve_la_lamina(self):
        p = self.go("move3d")
        a = self.saved()
        b = PL.ink(p.el)
        c = p.view.to_px((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)
        got = p.view.mm(c)                                     # ida y vuelta por la chapa
        self.assertEqual(got[0], "left")
        self.assertAlmostEqual(got[1], (b[0] + b[2]) / 2, delta=3)
        self.assertAlmostEqual(got[2], (b[1] + b[3]) / 2, delta=3)
        self.drag(p.view, c.toPoint(), 50, 0)
        self.assertGreater(self.saved()[0] - a[0], 200)
        self.assertAlmostEqual(self.saved()[1], a[1], delta=60)


class Cliente(Base):
    """Proponer por el camino común, con un Drive simulado."""

    def setUp(self):
        super().setUp()
        from tests.test_proposals_ui import SimDrive
        self.drive = SimDrive()
        self.p = self.go("client")
        self.p.drive_factory = lambda: self.drive
        self.said = []
        self.v._warn = self.said.append

    def send(self):
        self.assertTrue(self.p.prepare())
        sh = self.p.sheet
        sh.sync = True
        sh._confirm = lambda title, text, ok: self.said.append(text) or True
        sh._info = self.said.append
        sh.people_rows = [{"name": "Ana", "email": "ana@example.com", "chooses": True}]
        sh._fill_people()
        sh.update_send()
        self.assertTrue(sh.send(), self.said)
        return sh

    def test_la_hoja_no_se_queda_encima_de_otra_seccion_y_no_habla_de_ramas(self):
        from PySide6.QtWidgets import QLabel
        self.assertTrue(self.p.prepare())
        sh = self.p.sheet
        self.assertFalse(sh.isHidden())
        self.assertFalse([x.text() for x in sh.findChildren(QLabel) if "rama" in x.text().lower()])
        self.go("production")
        self.assertTrue(sh.isHidden())
        self.go("client")
        self.assertIs(self.p.sheet, sh)                          # con lo que llevaba escrito
        self.assertFalse(sh.isHidden())

    def test_se_envia_por_el_camino_comun_y_la_elegida_queda_bloqueada(self):
        self.assertEqual(self.v.frame.current(), "look3d")
        a, b = self.doc["variants"]
        sh = self.send()
        self.assertEqual([x["name"] for x in sh.branches()], [a["name"], b["name"]])
        pr = sh.props().get(sh.rid)
        self.assertEqual([it["label"] for it in pr["items"]], ["Propuesta 1", "Propuesta 2"])
        img = QImage(pr["items"][0]["image"])
        self.assertEqual(img.width(), CL.W)
        self.assertNotIn(a["name"], self.said[0].replace("Propuesta 1", ""))
        self.assertEqual(self.doc["active_variant"], a["id"])
        self.assertFalse(SM.is_locked(b))
        r = sh.mark_chosen(pr["items"][1]["branch"])                       # el cliente quiere la segunda, aunque se trabaje en la primera
        self.assertTrue(r["ok"], r)
        a, b = self.doc["variants"]
        self.assertTrue(SM.is_locked(b))
        self.assertFalse(SM.is_locked(a))
        self.assertEqual((self.doc["active_variant"], self.doc["status"]), (b["id"], "approved"))
        self.assertTrue(SM.is_locked(SM.variant(SS.STORE.load(self.cfg, self.pid), b["id"])))
        self.p._closed()
        self.assertEqual(self.p.live["applied"]["branch"], pr["items"][1]["branch"])

    def test_si_la_lamina_cambia_despues_no_se_aprueba(self):
        sh = self.send()
        pr = sh.props().get(sh.rid)
        vid = self.doc["variants"][0]["id"]
        d = SH.load_face(self.cfg, self.pid, vid, "left")
        PL.movable(d)[-1]["x"] += 50
        SH.save_face(self.cfg, self.pid, vid, d)
        r = sh.mark_chosen(pr["items"][0]["branch"])
        self.assertFalse(r["ok"])
        self.assertIn("ha cambiado desde que se propuso", r["why"])
        self.assertFalse(any(SM.is_locked(v) for v in self.doc["variants"]))

    def test_sin_diseno_ni_se_ensena_ni_se_aprueba(self):
        self.p.another(False)                                              # en blanco
        new = SM.active_variant(self.doc)
        self.assertFalse(self.p.cards[new["id"]].show_box.isEnabled())
        self.v.set_status("approved")
        self.assertFalse(SM.is_locked(new))
        self.assertIn("ningún diseño", self.said[-1])
        self.assertNotIn(new["id"], [v["id"] for v in CL.ready(self.cfg, self.doc)])

    def _strip(self):
        """Todas las propuestas, solo con la plantilla del vehículo."""
        for x in self.doc["variants"]:
            for f, d in CL.sheets(self.cfg, self.doc, x).items():
                d["elements"] = [e for e in d["elements"] if SH.is_template(e)]
                SH.save_face(self.cfg, self.pid, x["id"], d)

    def test_el_boton_dice_lo_que_falta_y_lleva_a_diseno(self):
        self.go("project")
        self.assertEqual(self.v.b_approve.text(), "Aprobar")
        self._strip()
        self.go("project")
        self.assertEqual(self.v.b_approve.text(), "Falta el diseño ›")
        self.v.b_approve.click()
        self.assertEqual(self.v.frame.current(), "design")
        self.assertFalse(SM.is_locked(SM.active_variant(self.doc)))
        self.go("client")
        self.assertEqual(self.p.b_send.text(), "Falta el diseño ›")
        self.p.b_send.click()
        self.assertEqual(self.v.frame.current(), "design")
        self.assertIsNone(self.p.sheet)

    def test_la_aprobada_de_antes_sin_diseno_se_abre_y_avisa(self):
        SM.set_status(self.doc, "approved")
        self._strip()
        self.v._changed("Aprobada")
        self.v.save_now()
        self.v.open_project(self.pid)
        self.go("project")
        self.assertTrue(SM.is_locked(SM.active_variant(self.v.doc)))
        self.assertIn("sin ningún diseño", self.v.v_lock.text())
        self.assertFalse(self.v.b_approve.isVisibleTo(self.v))

    def test_por_enlace_hacen_falta_dos(self):
        self.p.cards[self.doc["variants"][1]["id"]].show_box.setChecked(False)
        self.assertFalse(self.p.prepare())
        self.assertIn("dos o más", self.said[-1])
        self.p.set_how("pdf")
        out = self.p.save_pdf(os.path.join(self.dir, "cliente"))
        self.assertTrue(out.endswith(".pdf"))
        with open(out, "rb") as f:
            self.assertEqual(f.read(5), b"%PDF-")
        self.assertFalse(os.path.exists(out + ".part"))

    def test_siempre_recibe_algo_y_sin_medir_el_aviso_no_se_quita(self):
        self.assertFalse(self.p.takes["notice"].isEnabled())
        self.p.takes["views"].setChecked(False)
        self.p.takes["flats"].setChecked(False)
        self.assertTrue(self.doc["proposal"]["views"])
        n = SM.normalize(self.doc)["proposal"]
        self.assertEqual((n["views"], n["flats"], n["how"]), (True, False, "link"))

    def test_las_fotos_de_la_lamina_se_comprueban(self):
        from collab import proposal_render as PR
        st = {"sheets": {"left": {"elements": [{"type": "image", "path": "x.jpg"}]}}}
        self.assertEqual(PR.photos_in({"module": "signage"}, st), ["x.jpg"])


class Medir(Base):
    def fill(self, p, k=1.0, main_only=False):
        for key, r in list(p.rows.items()):
            if r.r["main"] or not main_only:
                r.edit.setText(MS.shown(round(r.r["mm"] * k, 1)))
                r.done()

    def test_las_cinco_de_la_lamina_y_lo_que_no_cuadra(self):
        p = self.go("measure")
        self.assertEqual(self.v.frame.current(), "vehicle")
        self.assertEqual([(r["name"], round(r["mm"])) for r in p.rs if r["main"]],
                         [("Largo total", 5000), ("Alto", 1950), ("Entre ruedas", 3100), ("De la puerta al final", 3350), ("Ancho de la puerta", 1000)])
        for key, t in (("len", "4 963"), ("height", "1.971"), ("wheels", "3098"), ("door_end", "3331")):
            p.rows[key].edit.setText(t)
            p.rows[key].done()
        self.assertIn("4 de 5 medidas", p.sub.text())
        self.assertEqual(p.warned[0].title, "El alto y el largo no cuadran con el modelo")
        self.assertEqual(self.doc["measurements"]["left"]["mm"]["height"], 1971)
        p.rows["door"].edit.setText("ancha")
        p.rows["door"].done()
        self.assertNotIn("door", self.doc["measurements"]["left"]["mm"])

    def test_estira_la_plantilla_y_el_rotulo_se_queda_pero_no_da_nada_por_bueno(self):
        p = self.go("measure")
        said = []
        self.v._warn = said.append
        self.fill(p, 1.01, main_only=True)
        self.assertFalse(p.use())
        self.assertIn("quién", said[0])                                     # sin quién, no
        p.by.setText("Ana")
        p._signed()
        before = SH.load_face(self.cfg, self.pid, self.doc["active_variant"], "left")
        u = lambda d: d["signage"]["origin"][0] + PL.movable(d)[-1]["x"]  # noqa: E731 — dónde está en el vehículo
        self.assertTrue(p.use(), said)
        v = self.v._project_vehicle()
        self.assertEqual(v["origin"], "measured")
        out = [q[0] for q in v["faces"]["left"]["outline_mm"]]
        self.assertAlmostEqual(max(out) - min(out), 5050, delta=2)
        after = SH.load_face(self.cfg, self.pid, self.doc["active_variant"], "left")
        self.assertAlmostEqual(u(before), u(after), delta=0.1)
        self.assertFalse(SV.ready(v, "left"))
        self.assertFalse(SC.production_ready(SC.face_precision(v, "left")))
        self.assertIn("largo", " ".join(ME.far(p.rs, p.n["mm"])))

    def test_con_todas_y_firmadas_se_puede_fabricar(self):
        p = self.go("measure")
        p.by.setText("Ana")
        asked = []
        self.v._confirm = lambda t: asked.append(t) or True
        self.fill(p)
        self.assertTrue(p.use())
        self.assertEqual(asked, [])                                         # sin lo que acepta el taller no hay nada que firmar
        p.show_more(True)
        p.tol.setText("5")
        p._set_tol()
        self.assertTrue(p.use())
        self.assertIn("¿Confirmas que las has tomado", asked[0])
        v = self.v._project_vehicle()
        self.assertTrue(SV.complete(v, "left"), SV.todo(v, "left"))
        self.assertTrue(SC.production_ready(SC.face_precision(v, "left")))
        self.assertFalse(SC.production_ready(SC.face_precision(v, "right")))
        self.assertFalse(SH.is_stale(SH.load_face(self.cfg, self.pid, self.doc["active_variant"], "left"), v))
        p.rows["len"].edit.setText("5100")                                  # una medida cambia: lo firmado ya no vale
        p.rows["len"].done()
        self.v._confirm = lambda t: False
        self.assertTrue(p.use())
        self.assertFalse(SV.complete(self.v._project_vehicle(), "left"))

    def test_la_hoja_para_medir(self):
        p = self.go("measure")
        out = p.print_sheet(os.path.join(self.dir, "medir"))
        with open(out, "rb") as f:
            self.assertEqual(f.read(5), b"%PDF-")
        self.assertEqual(MS.number("4 963"), 4963)
        self.assertEqual(MS.number("4963,5 mm"), 4963.5)
        self.assertIsNone(MS.number("-3"))


class Panos(Base):
    def put(self, p, **kw):
        for k, x in kw.items():
            p.fields[k].setText(x)
            p.fields[k].editingFinished.emit()

    def test_sin_el_rollo_no_se_parte_nada(self):
        p = self.go("production")
        self.assertEqual([e.text() for e in p.fields.values()], ["", "", ""])
        self.assertFalse(any(r["plan"]["ok"] for r in p.got.values()))
        self.assertEqual(p.said[0].title, "Falta el ancho útil del rollo")
        self.put(p, roll_mm="ancho")
        self.assertIsNone(self.doc["production"]["tiling"]["roll_mm"])
        self.put(p, roll_mm="1350")
        self.assertEqual(p.said[0].title, "Falta el solape entre paños")

    def test_los_numeros_de_la_lamina(self):
        p = self.go("production")
        self.put(p, roll_mm="1350", overlap_mm="15 mm", excess_mm="20")
        p.set_way("h")
        pl = p.got["left"]["plan"]
        self.assertEqual((pl["count"], round(pl["panels"][0]["w"]), int(pl["panels"][0]["h"]), PN.meters(pl)), (2, 5040, 1022, "10,1"))
        self.assertEqual(PN.count_text(p.got["rear"]["plan"]), "2 paños de pie")           # el sentido es de cada cara
        self.assertEqual(p.said[0].kind, "ok")
        self.assertIn("del suelo", p.said[0].title)
        self.assertEqual(p.said[1].title, "De pie saldrían 4 paños")
        p.set_way("v")
        self.assertEqual(p.said[0].kind, "warn")
        self.assertEqual(self.doc["production"]["tiling"]["faces"], {"left": "v"})
        st = PD.settings(self.doc, self.v.profiles.get("generico"), "rear")
        self.assertNotEqual(st["direction"], "v")
        self.v.undo()
        self.assertEqual(self.v.doc["production"]["tiling"]["faces"], {"left": "h"})

    def test_el_perfil_del_taller_manda_sobre_lo_escrito(self):
        shop = self.v.profiles.save({"name": "Taller de prueba", "panels": {"roll_mm": 1520, "overlap_mm": 10}})
        p = self.go("production")
        self.put(p, roll_mm="1000", excess_mm="5")
        self.v._set_profile(shop["id"])
        p.fill_page()
        self.assertEqual(p.fields["roll_mm"].text(), "1520 mm")
        self.assertEqual(p.fields["excess_mm"].text(), "5 mm")
        self.assertEqual(self.v.profiles.get(shop["id"])["panels"]["roll_mm"], 1520)


class Revision(Base):
    def ready(self, faces=("left", "right")):
        """Medido y firmado, con los paños puestos y sin rótulo en lo que no se ha medido."""
        SM.set_tiling(self.doc, roll_mm=1350, overlap_mm=15, excess_mm=20)
        self.doc["production"]["tol_mm"] = 5
        self.v._confirm = lambda _t: True
        m = self.go("measure")
        for f in faces:
            m.set_face(f)
            m.by.setText("Ana")
            for r in m.rows.values():
                r.edit.setText(MS.shown(round(r.r["mm"], 1)))
                r.done()
        m._signed()
        self.assertTrue(m.use())
        for f in ("front", "rear"):
            d = SH.load_face(self.cfg, self.pid, self.doc["active_variant"], f)
            d["elements"] = [e for e in d["elements"] if SH.is_template(e)]
            SH.save_face(self.cfg, self.pid, self.doc["active_variant"], d)

    def test_las_tarjetas_de_la_lamina(self):
        SM.set_tiling(self.doc, roll_mm=1350, overlap_mm=15, excess_mm=20)
        p = self.go("review")
        by = {c["title"]: c for c in p.cards}
        self.assertEqual(p.cards[0]["title"], "Las medidas del vehículo no están comprobadas")
        for t, kind, more in (("En la trasera, «NORTE» cae sobre la manilla", "bad", "1,3 dm²"), ("En el lado derecho, tres textos cruzan una junta", "warn", "La de la puerta corredera."),
                              ("Falta el perfil de color de la imprenta", "warn", "Los colores"), ("La web de la trasera solo se lee hasta unos 6 m", "warn", "50 mm")):
            self.assertEqual(by[t]["kind"], kind)
            self.assertIn(more, by[t]["more"])
        self.assertIn("impiden fabricar", p.sub.text())
        self.assertFalse(p.b_make.isEnabled())
        self.assertFalse(p.make(self.dir))
        self.assertEqual([w.state for w in p.files], ["Falta medir"] * 3)
        self.assertEqual([w.state for w in p.shows], ["Listas", "Lista"])
        p.said[0].buttons[0].click()
        self.assertIs(self.v.current_page(), self.v.measure)

    def test_ver_lleva_a_lo_que_falla(self):
        p = self.go("review")
        self.assertTrue(any(c["go"][0] == "panels" for c in p.cards))           # aún no se ha dicho el rollo
        c = next(c for c in p.cards if "tres textos" in c["title"])
        p.go(*c["go"])
        self.assertIs(self.v.current_page(), self.v.move3d)
        self.assertEqual((self.v.move3d.face, self.v.move3d.el["id"]), ("right", c["go"][2]))

    def test_medido_y_corregido_se_guarda_todo(self):
        self.ready()
        p = self.go("review")
        self.assertFalse([c for c in p.cards if c["kind"] == "bad"], p.cards)
        self.assertTrue(p.make(self.dir))
        rec = self.v.doc["exports"][-1]
        names = os.listdir(rec["folder"])
        self.assertTrue(rec["ready"])
        for n in ("Lateral izquierdo_paños.pdf", "Lateral izquierdo_vinilo.pdf", "Lateral izquierdo_vinilo.svg", "Lateral izquierdo_vinilo.dxf", "Para colocar.pdf"):
            self.assertIn(n, names)
        self.assertFalse([n for n in names if n.startswith("PRUEBA")])
        self.assertIn("Sigue siendo", p.last_text.text())
        d = SH.load_face(self.cfg, self.pid, self.doc["active_variant"], "left")
        PL.movable(d)[-1]["x"] += 5
        SH.save_face(self.cfg, self.pid, self.doc["active_variant"], d)
        p.refresh()
        self.assertIn("han cambiado", p.last_text.text())

    def test_el_vinilo_y_la_hoja_de_colocar(self):
        import export_formats as EF
        import graphics_engine as G
        v = self.v._project_vehicle()
        d = SH.load_face(self.cfg, self.pid, self.doc["active_variant"], "left")
        d["elements"].insert(0, G.base_el("image", 100, 100, 200, 200, path="x.png", name="Foto"))
        vec, left = HO.vinyl(d, v, "left")
        self.assertEqual(left, ["Foto"])
        self.assertGreater(len(vec["paths"]), 4)
        xs = [x for q in vec["paths"] for poly in EF.polygons(q["d"]) for x in poly[:, 0]]
        self.assertGreaterEqual(min(xs), -0.5)                               # nada fuera de la chapa
        self.assertLessEqual(max(xs), d["w"] + 0.5)
        st = {"roll_mm": 1350, "overlap_mm": 15, "excess_mm": 20, "direction": "h"}
        a, b = HO.mounting_lines(d, v, "left", PN.plan(d, st))
        self.assertIn("a 1970 mm del suelo", a[0])
        self.assertTrue(any("«NORTE»" in t and "de la junta de la puerta delantera, hacia atrás" in t for t in b), b)

    def test_un_perfil_que_no_es_de_imprenta_no_entra(self):
        p = self.go("review")
        said = []
        self.v._warn = said.append
        bad = os.path.join(self.dir, "x.icc")
        with open(bad, "wb") as f:
            f.write(b"no")
        self.assertFalse(p.pick_icc(bad))
        self.assertEqual((len(said), self.doc["production"]["icc"]), (1, ""))


class Plato(unittest.TestCase):
    """El plató, sin ventana: fondo, cámaras, marcas y acabado."""

    @classmethod
    def setUpClass(cls):
        cls.cfg = tempfile.mkdtemp()
        cls.doc = N.project(cls.cfg, two=False)
        cls.car = V3.open_car(cls.cfg, cls.doc["id"], cls.doc["active_variant"])
        S3.dress(cls.car)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.cfg, ignore_errors=True)

    def test_fondo_y_camaras(self):
        n = len(self.car.scene["nodes"])
        S3.dress(self.car)
        self.assertEqual(len(self.car.scene["nodes"]), n)                       # una vez
        lo, hi = S3.box(self.car)
        self.assertAlmostEqual(float(hi[2] - lo[2]), 5000, delta=5)             # el fondo no cuenta
        for key, *_ in S3.VIEWS:
            c = S3.camera(self.car, key)
            self.assertGreater(c.eye()[1], 0)

    def test_esconder(self):
        a, b = S3.hidden(self.car, ["left"]), S3.hidden(self.car, [], extras=False)
        self.assertEqual(len(a), 1)
        self.assertEqual(len(b), 10)                                            # 2 retrovisores y 4 ruedas con su llanta
        self.assertFalse(a & b)

    def test_marcas_sin_tocar_el_rotulo(self):
        before = dict(self.car.scene["textures"])
        sc = S3.shown(self.car, joints=True, zones=True)
        self.assertEqual(self.car.scene["textures"], before)
        self.assertIsNot(sc, self.car.scene)
        self.assertGreater(len(sc["textures"]), len(before))
        self.assertIs(S3.shown(self.car), self.car.scene)

    def test_acabado(self):
        from render3d import link as L
        doc = SS.STORE.load(self.cfg, self.doc["id"])
        SM.set_variant(doc, doc["active_variant"], finish="matte")
        SS.STORE.save(self.cfg, doc)
        got = self.car.refresh()
        self.assertEqual((got["faces"], got["vehicle"], got["finish"]), ([], False, True))
        paint = next(m for m in self.car.scene["materials"].values() if m["name"] == "Pintura")
        self.assertEqual((paint["roughness"], paint["clearcoat"]), L.FINISH["matte"])
        SM.set_variant(doc, doc["active_variant"], finish="nada")
        self.assertEqual(SM.active_variant(doc)["finish"], "gloss")


class Vista3D(Base):
    def test_la_pagina(self):
        p = self.go("look3d")
        self.assertEqual([p.pick.itemText(i) for i in range(p.pick.count())], ["Propuesta A", "Propuesta B"])
        self.assertEqual(set(p.eyes), {"left", "right", "rear", "front", "top"})
        self.assertIn("5,00 × 1,95 × 1,95 m", p.foot.text())
        self.assertEqual(self.v.frame._locked, {"real_photo"})
        p.set_finish("satin")
        self.assertEqual(SM.active_variant(self.doc)["finish"], "satin")
        self.v.undo()
        self.assertEqual(SM.active_variant(self.doc)["finish"], "gloss")
        self.v.activate_variant(self.doc["variants"][1]["id"])
        self.assertEqual(p.pick.currentText(), "Propuesta B")
        self.v.set_status("approved")                                           # bloqueada: el acabado también
        p.set_finish("matte")
        self.assertEqual(SM.active_variant(self.doc)["finish"], "gloss")
        self.assertFalse(p.fins["matte"].isEnabled())

    def test_que_falta(self):
        self.v.new_project("Vacío")
        p = self.go("look3d")
        self.assertIn("no tiene vehículo", p.lack_text.text())
        self.assertFalse(p.body.isVisibleTo(p))
        p.lack_go.click()
        self.assertEqual(self.v.frame.current(), "vehicle")

    @unittest.skipUnless(GL, "necesita OpenGL: QT_QPA_PLATFORM=windows")
    def test_en_3d(self):
        p = self.go("look3d")
        app.processEvents()
        self.assertTrue(p.view.r.ok)
        one = p.view.grab_image(1)
        p.c_zones.setChecked(True)
        two = p.view.grab_image(1)
        self.assertGreater(differ(one, two), 0.5)
        p.c_zones.setChecked(False)
        p.toggle("left", False)
        self.assertGreater(differ(one, p.view.grab_image(1)), 1)
        p.toggle("left", True)
        self.assertLess(differ(one, p.view.grab_image(1)), 0.2)
        p.look("rear")
        self.assertTrue(p.shots["rear"].isChecked())
        p._minis()
        self.assertFalse(p.shots["left"].pix.isNull())
        # cambiar la lámina se ve aquí al volver
        d = SH.load_face(self.cfg, self.pid, self.doc["active_variant"], "rear")
        d["bg"] = "#C02020"                                       # sin el diseño encima, para que el rojo se vea:
        d["elements"] = [e for e in d["elements"] if e.get("guide")]   # quitar solo el logotipo cambia muy poco
        SH.save_face(self.cfg, self.pid, self.doc["active_variant"], d)
        was = p.view.grab_image(1)
        self.go("design")
        self.go("look3d")
        self.assertGreater(differ(was, p.view.grab_image(1)), 0.5)
        path = p.save_image(os.path.join(self.dir, "foto"), size=(480, 300), samples=4)
        self.assertTrue(path.endswith("foto.jpg") and os.path.getsize(path) > 3000)
        self.assertEqual({s["key"]: s["state"] for s in SM.pipeline(self.doc)}["preview"], "done")


if __name__ == "__main__":
    unittest.main()
