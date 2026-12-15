"""CELEBRATION STUDIO fase 1: registro y puerta de derechos, catálogo, modelo del evento (ficha, cronología,
personas, grupos, fotos de grupo, consentimientos), perfiles, almacén y la vista. Sin fotos reales ni red."""
import datetime as dt
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])

import celebration.model as CM  # noqa: E402
import celebration.profiles as CP  # noqa: E402
import celebration.store as CS  # noqa: E402
import derechos as D  # noqa: E402
import entitlements as EN  # noqa: E402
import workspaces as W  # noqa: E402
from workspaces import registry as R  # noqa: E402


def boda(cfg=None):
    return CM.new_project("Boda de Ana y Luis", "boda", "2027-06-12", CP.for_type(CP.all_profiles(cfg), "boda"))


class Tmp(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.cfg = os.path.join(self.dir, "cfg")

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)


class TestRegistro(unittest.TestCase):
    def test_registrado_y_funcional(self):
        ws = W.get("celebration")
        self.assertIsNotNone(ws)
        self.assertIs(W.get("ws:celebration"), ws)
        self.assertEqual(ws.grant, D.WS_CELEBRATION_ACCESS)
        self.assertEqual(ws.product, "WS-CELEBRATION")
        self.assertEqual(ws.requires, ("events",))
        self.assertTrue(ws.functional)
        self.assertIn(ws, W.all_workspaces())
        self.assertEqual(ws.view_class().__name__, "CelebrationView")
        self.assertEqual(ws.file_ext, CM.EXT)

    def test_puerta(self):
        ws = W.get("celebration")
        self.assertTrue(R.access(ws, EN.Entitlements(None)).ok)                     # token v1: todo
        self.assertTrue(R.access(ws, EN.Entitlements({D.EVENTS: None, D.WS_CELEBRATION_ACCESS: None})).ok)
        no = R.access(ws, EN.Entitlements({D.EVENTS: None}))
        self.assertFalse(no.ok)
        self.assertIn("PHOTOGRAPHY", no.message)
        self.assertIn("COMPLETE", no.message)
        sin_events = R.access(ws, EN.Entitlements({D.WS_CELEBRATION_ACCESS: None}))
        self.assertFalse(sin_events.ok)
        self.assertIn("EVENTS", sin_events.message)

    def test_derechos_efectivos(self):
        cat = D.catalog_v1()

        def contrato(p):
            return {"id": p, "producto": p, "composicion_id": f"{p}@1", "estado": "activa", "inicio": None,
                    "fin_periodo": None, "gracia_hasta": None}

        r = D.resolve({"estado": "activa"}, [contrato("PF-PHO"), contrato("WS-CELEBRATION")], [], cat, 1.8e9)
        self.assertIn(D.WS_CELEBRATION_ACCESS, r["derechos"])
        r = D.resolve({"estado": "activa"}, [contrato("PF-DES"), contrato("WS-CELEBRATION")], [], cat, 1.8e9)
        self.assertNotIn(D.WS_CELEBRATION_ACCESS, r["derechos"])      # DESIGN no es compatible: latente
        r = D.resolve({"estado": "activa"}, [contrato("PF-ALL")], [], cat, 1.8e9)
        self.assertIn(D.WS_CELEBRATION_ACCESS, r["derechos"])


class TestPerfiles(Tmp):
    def test_incluidos(self):
        ps = CP.all_profiles()
        self.assertEqual(set(ps), {"boda", "bautizo", "comunion", "cumpleanos", "quinceanera", "general"})
        for p in ps.values():
            self.assertTrue(p["moments"], p["id"])
            self.assertTrue(p["services"], p["id"])
            self.assertTrue(all(k in CM.MOMENT_KINDS for k in p["story"]), p["id"])
        # cada tipo tiene perfil y la boda solo se propone para bodas
        for t in CM.TYPES:
            self.assertIn(CP.for_type(ps, t)["id"], ps)
        self.assertEqual(CP.for_type(ps, "cumple_infantil")["id"], "cumpleanos")
        self.assertEqual(CP.for_type(ps, "graduacion")["id"], "general")
        self.assertEqual(ps["boda"]["types"], ["boda"])

    def test_propio_sustituye_y_al_borrarlo_vuelve(self):
        doc = boda()
        CM.add(doc, "moments", name="Primer look", kind="especial", start="11:45")
        CP.save_user(self.cfg, CP.from_project(doc, "boda", "Mi boda"))
        ps = CP.all_profiles(self.cfg)
        self.assertEqual(ps["boda"]["name"], "Mi boda")
        self.assertTrue(ps["boda"]["overrides"])
        self.assertIn("Primer look", [m["name"] for m in ps["boda"]["moments"]])
        self.assertTrue(CP.delete_user(self.cfg, "boda"))
        self.assertEqual(CP.all_profiles(self.cfg)["boda"]["name"], "Boda")

    def test_perfil_danado_no_rompe(self):
        os.makedirs(CP.user_dir(self.cfg))
        with open(os.path.join(CP.user_dir(self.cfg), "malo.json"), "w", encoding="utf-8") as f:
            f.write("{no es json")
        with open(os.path.join(CP.user_dir(self.cfg), "raro.json"), "w", encoding="utf-8") as f:
            json.dump({"id": "raro", "name": "Raro", "types": ["marciano"], "roles": ["alien"],
                       "moments": [{"name": "X", "kind": "no-existe", "start": "25:99"}]}, f)
        ps = CP.all_profiles(self.cfg)
        self.assertNotIn("malo", ps)
        self.assertEqual(ps["raro"]["types"], [])
        self.assertEqual(ps["raro"]["moments"][0]["kind"], "otro")
        self.assertEqual(ps["raro"]["moments"][0]["start"], "")


class TestModelo(unittest.TestCase):
    def test_nuevo_con_perfil(self):
        doc = boda()
        self.assertEqual(doc["type"], "boda")
        self.assertEqual(doc["profile"], "boda")
        self.assertGreaterEqual(len(doc["moments"]), 10)
        starts = [m["start"] for m in doc["moments"] if m["start"]]
        self.assertEqual(starts, sorted(starts))                     # cronología por hora
        self.assertFalse(doc["moments"][-1]["start"])                 # sin hora, al final
        self.assertTrue(doc["group_shots"])
        self.assertFalse(doc["privacy"]["face_recognition"])         # biometría apagada siempre al empezar

    def test_cualquier_tipo_sin_boda(self):
        ps = CP.all_profiles()
        doc = CM.new_project("Cumple de Leo", "cumple_infantil", "", CP.for_type(ps, "cumple_infantil"))
        kinds = {m["kind"] for m in doc["moments"]}
        self.assertIn("tarta", kinds)
        self.assertNotIn("anillos", kinds)
        vacio = CM.new_project("Fiesta", "fiesta_privada")
        self.assertEqual(vacio["moments"], [])                       # sin perfil: estructura vacía, no una boda

    def test_aplicar_perfil_no_duplica_y_sustituye(self):
        doc = boda()
        n = len(doc["moments"])
        CM.apply_profile(doc, CP.all_profiles()["boda"])
        self.assertEqual(len(doc["moments"]), n)
        p = CM.add(doc, "participants", name="Ana", role="pareja")
        CM.apply_profile(doc, CP.all_profiles()["general"], replace=True)
        self.assertEqual(doc["profile"], "general")
        self.assertEqual(len(doc["moments"]), len(CP.all_profiles()["general"]["moments"]))
        self.assertIs(CM.item(doc, "participants", p["id"]), p)     # las personas no se tocan

    def test_referencias_se_limpian(self):
        doc = CM.new_project("X", "boda")
        lugar = CM.add(doc, "places", name="Iglesia")
        foto = CM.add(doc, "team", name="David")
        ana = CM.add(doc, "participants", name="Ana", role="pareja")
        leo = CM.add(doc, "participants", name="Leo", role="nino", minor=True)
        fam = CM.add(doc, "groups", name="Familia de Ana", kind="familia", members=[ana["id"], leo["id"], "nadie"])
        self.assertEqual(fam["members"], [ana["id"], leo["id"]])
        m = CM.add(doc, "moments", name="Ceremonia", kind="ceremonia", start="12:30", place=lugar["id"],
                   assignee=foto["id"], people=[ana["id"]], groups=[fam["id"]])
        f = CM.add(doc, "group_shots", title="Con la familia", groups=[fam["id"]], moment=m["id"])
        self.assertEqual({p["name"] for p in CM.moments_of(doc, leo["id"]) and CM.shot_people(doc, f)},
                         {"Ana", "Leo"})
        self.assertEqual(CM.moments_of(doc, leo["id"]), [m])         # está por su grupo
        CM.remove(doc, "participants", leo["id"])
        self.assertEqual(fam["members"], [ana["id"]])
        CM.remove(doc, "groups", fam["id"])
        self.assertEqual(m["groups"], [])
        self.assertEqual(f["groups"], [])
        CM.remove(doc, "places", lugar["id"])
        CM.remove(doc, "team", foto["id"])
        self.assertEqual((m["place"], m["assignee"]), ("", ""))
        CM.remove(doc, "moments", m["id"])
        self.assertEqual(f["moment"], "")

    def test_saneado_de_archivo_tocado_a_mano(self):
        raw = {"format": CM.FORMAT, "id": "cp_x1", "name": "", "type": "inventado", "date": "2027-02-30",
               "status": "raro", "participants": [{"id": "p001", "name": "Ana", "role": "reina",
                                                   "consent": {"image": "quizá"}}, "basura"],
               "moments": [{"id": "m001", "start": "9:05", "end": "99:00", "people": ["p001", "p009"], "kind": "baile"},
                           {"id": "m001", "name": "repetido"}]}
        doc = CM.normalize(raw)
        self.assertEqual(doc["type"], "otra")
        self.assertEqual(doc["date"], "")
        self.assertEqual(doc["status"], "consulta")
        self.assertEqual(doc["participants"][0]["role"], "invitados")
        self.assertEqual(doc["participants"][0]["consent"]["image"], "pendiente")
        self.assertEqual(len(doc["moments"]), 1)
        self.assertEqual((doc["moments"][0]["start"], doc["moments"][0]["end"]), ("09:05", ""))
        self.assertEqual(doc["moments"][0]["people"], ["p001"])
        self.assertEqual(doc["moments"][0]["name"], "Baile")
        with self.assertRaises(ValueError):
            CM.normalize({"format": "otra-cosa"})
        with self.assertRaises(ValueError):
            CM.normalize({"format": CM.FORMAT, "version": CM.VERSION + 1})

    def test_buscar_personas(self):
        doc = CM.new_project("X", "comunion")
        a = CM.add(doc, "participants", name="Lucía Gómez", role="nino", minor=True)
        b = CM.add(doc, "participants", name="Mario", role="padrinos", notes="tío de Lucía")
        CM.add(doc, "participants", name="Eva", role="invitados")
        g = CM.add(doc, "groups", name="Padrinos", members=[b["id"]])
        self.assertEqual(CM.find_people(doc, "lucia"), [a, b])       # sin tildes, también en las notas
        self.assertEqual(CM.find_people(doc, role="padrinos"), [b])
        self.assertEqual(CM.find_people(doc, group=g["id"]), [b])

    def test_solapes_y_lo_siguiente(self):
        doc = CM.new_project("X", "boda", dt.date.today().isoformat())
        e = CM.add(doc, "team", name="David")
        a = CM.add(doc, "moments", name="A", start="12:00", end="13:00", assignee=e["id"])
        b = CM.add(doc, "moments", name="B", start="12:30", assignee=e["id"])
        CM.add(doc, "moments", name="C", start="13:00", assignee=e["id"])  # empieza cuando acaba A
        self.assertEqual(CM.overlaps(doc), [(a, b)])
        CM.update(doc, "moments", b["id"], status="omitido")
        self.assertEqual(CM.overlaps(doc), [])
        now = dt.datetime.combine(dt.date.today(), dt.time(12, 45))
        self.assertEqual([m["name"] for m in CM.next_moments(doc, now)], ["C"])

    def test_mover(self):
        doc = CM.new_project("X", "boda")
        s1, s2 = CM.add(doc, "services", name="Uno"), CM.add(doc, "services", name="Dos")
        self.assertTrue(CM.move(doc, "services", s2["id"], -1))
        self.assertEqual([s["name"] for s in doc["services"]], ["Dos", "Uno"])
        self.assertFalse(CM.move(doc, "services", s2["id"], -1))
        m1 = CM.add(doc, "moments", name="Tarde", start="18:00")
        m2 = CM.add(doc, "moments", name="Mañana", start="10:00")
        CM.move(doc, "moments", m2["id"], 1)                          # la hora manda
        self.assertEqual(doc["moments"], [m2, m1])


class TestConsentimientos(unittest.TestCase):
    def test_estados(self):
        doc = CM.new_project("X", "comunion")
        adulto = CM.add(doc, "participants", name="Eva", role="padres")
        nino = CM.add(doc, "participants", name="Leo", role="nino", minor=True)
        self.assertEqual(CM.consent_state(adulto), "pending")
        CM.update(doc, "participants", adulto["id"], consent={"image": "si", "publish": "si"})
        self.assertEqual(CM.consent_state(adulto), "ok")
        CM.update(doc, "participants", nino["id"], consent={"image": "si", "publish": "si"})
        self.assertEqual(CM.consent_state(nino), "tutor")             # menor sin quién firma: no cuenta
        self.assertFalse(CM.consent_ok(nino, "publish"))
        CM.update(doc, "participants", nino["id"], consent={"by": "Eva (madre)"})
        self.assertEqual(CM.consent_state(nino), "ok")
        self.assertEqual(nino["consent"]["image"], "si")              # mezcla: lo de antes se conserva
        CM.update(doc, "participants", nino["id"], consent={"publish": "no"})
        self.assertEqual(CM.consent_state(nino), "private")
        self.assertEqual(CM.publish_blockers(doc), [nino])
        CM.update(doc, "participants", adulto["id"], consent={"image": "no"})
        self.assertEqual(CM.consent_state(adulto), "no")
        self.assertFalse(adulto["consent"]["ai"])                     # entrenar IA: nunca por defecto

    def test_reconocimiento_de_caras_solo_con_todos(self):
        doc = CM.new_project("X", "boda")
        with self.assertRaises(ValueError):
            CM.set_face_recognition(doc, True)                        # sin personas no hay a quién preguntar
        a = CM.add(doc, "participants", name="Ana")
        n = CM.add(doc, "participants", name="Leo", minor=True)
        CM.update(doc, "participants", a["id"], consent={"faces": True})
        CM.update(doc, "participants", n["id"], consent={"faces": True})
        ok, missing = CM.can_enable_faces(doc)
        self.assertFalse(ok)
        self.assertEqual(missing, [n])                                # el menor necesita quién firma
        CM.update(doc, "participants", n["id"], consent={"by": "Ana"})
        CM.set_face_recognition(doc, True)
        self.assertTrue(doc["privacy"]["face_recognition"])
        CM.set_face_recognition(doc, False)
        self.assertFalse(doc["privacy"]["face_recognition"])

    def test_flujo(self):
        doc = CM.new_project("X", "boda")
        steps = {s["key"]: s["state"] for s in CM.pipeline(doc)}
        self.assertEqual(steps["event"], "next")
        self.assertEqual(steps["photos"], "unavailable")
        CM.add(doc, "places", name="Finca")
        doc["date"] = "2027-06-12"
        p = CM.add(doc, "participants", name="Ana")
        CM.add(doc, "moments", name="Ceremonia")
        steps = {s["key"]: s["state"] for s in CM.pipeline(doc)}
        self.assertEqual((steps["event"], steps["timeline"], steps["people"], steps["consent"]),
                         ("done", "done", "done", "next"))
        CM.update(doc, "participants", p["id"], consent={"image": "si", "publish": "no"})
        self.assertEqual({s["key"]: s["state"] for s in CM.pipeline(doc)}["consent"], "done")


class TestAlmacen(Tmp):
    def test_guardar_listar_versiones_papelera(self):
        doc = boda()
        doc["client"]["name"] = "Ana"
        CS.save(self.cfg, doc)
        lst = CS.list_projects(self.cfg)
        self.assertEqual([(r["name"], r["type"], r["date"], r["client"]) for r in lst],
                         [(doc["name"], "boda", "2027-06-12", "Ana")])
        self.assertEqual(CS.load(self.cfg, doc["id"]), CM.normalize(doc))
        CS.snapshot(self.cfg, doc, "Antes de la reunión")
        self.assertEqual(CS.versions(self.cfg, doc["id"])[0]["label"], "Antes de la reunión")
        CS.autosave(self.cfg, dict(doc, name="Sin guardar"))
        os.utime(CS.path_of(self.cfg, doc["id"]), (1, 1))
        self.assertEqual(CS.recovery(self.cfg, doc["id"])["name"], "Sin guardar")
        folder = CS.delete(self.cfg, doc["id"])
        self.assertEqual(CS.list_projects(self.cfg), [])
        self.assertEqual(CS.deleted_projects(self.cfg)[0]["id"], doc["id"])
        CS.restore_deleted(self.cfg, folder)
        self.assertEqual(CS.list_projects(self.cfg)[0]["id"], doc["id"])

    def test_duplicar_sin_consentimientos(self):
        doc = boda()
        p = CM.add(doc, "participants", name="Ana", consent={"image": "si", "faces": True, "by": "Ana"})
        CM.set_face_recognition(doc, True)
        os.makedirs(os.path.join(CS.project_dir(self.cfg, doc["id"]), "privado"))
        CS.save(self.cfg, doc)
        new = CS.duplicate(self.cfg, doc)
        self.assertNotEqual(new["id"], doc["id"])
        self.assertEqual(CM.item(new, "participants", p["id"])["consent"]["image"], "pendiente")
        self.assertFalse(new["privacy"]["face_recognition"])
        self.assertFalse(os.path.exists(os.path.join(CS.project_dir(self.cfg, new["id"]), "privado")))

    def test_importar_no_pisa(self):
        doc = boda()
        CS.save(self.cfg, doc)
        fuera = os.path.join(self.dir, "boda" + CM.EXT)
        with open(fuera, "w", encoding="utf-8") as f:
            json.dump(dict(doc, name="Otra copia"), f)
        nuevo = CS.import_file(self.cfg, fuera)
        self.assertNotEqual(nuevo["id"], doc["id"])
        self.assertEqual(len(CS.list_projects(self.cfg)), 2)


class TestVista(Tmp):
    def setUp(self):
        super().setUp()
        import celebration.view as V
        self.V = V
        self.msgs = []
        self.v = V.CelebrationView(self.cfg)
        self.v.qs = QSettings(os.path.join(self.dir, "c.ini"), QSettings.IniFormat)
        self.v._info = self.msgs.append
        self.v._ask = lambda text: True

    def tearDown(self):
        self.v.deleteLater()
        super().tearDown()

    def test_flujo_completo(self):
        v = self.v
        doc = boda(self.cfg)
        CS.save(self.cfg, doc)
        v._set_doc(doc)
        self.assertEqual(v.tables["moments"][0].t.rowCount(), len(doc["moments"]))
        for i in range(v.nav.count()):
            v.nav.setCurrentRow(i)
        # ficha: tipo, sin fecha, cliente
        v.e_client.setText("Ana")
        v.e_client.editingFinished.emit()
        v.e_nodate.setChecked(True)
        self.assertEqual((v.doc["client"]["name"], v.doc["date"]), ("Ana", ""))
        # personas y filtros
        a = CM.add(v.doc, "participants", name="Ana", role="pareja")
        CM.add(v.doc, "participants", name="Leo", role="nino", minor=True)
        v._changed("personas")
        v._refresh_all()
        t = v.tables["participants"][0]
        self.assertEqual(t.t.rowCount(), 2)
        v.f_role.setCurrentIndex(v.f_role.findData("nino"))
        self.assertEqual(t.t.rowCount(), 1)
        v.f_role.setCurrentIndex(0)
        t.t.selectRow(0)
        self.assertIn("Ana", v.person_info.text())
        # caras: no se puede sin consentimiento; se avisa y queda apagado
        v._toggle_faces(True)
        self.assertFalse(v.doc["privacy"]["face_recognition"])
        self.assertTrue(self.msgs)
        # quitar y deshacer; guardar
        v.remove_record("participants", a["id"])
        self.assertEqual(len(v.doc["participants"]), 1)
        v.undo()
        self.assertEqual(len(v.doc["participants"]), 2)
        v.save_now()
        saved = CS.load(self.cfg, doc["id"])
        self.assertEqual(len(saved["participants"]), 2)
        self.assertEqual(saved["client"]["name"], "Ana")
        steps = [v.steps_row.itemAt(i).widget().text() for i in range(v.steps_row.count() - 1)]
        self.assertEqual(steps[:4], ["Ficha", "Cronología", "Personas", "Consentimientos"])

    def test_dialogo_de_ficha(self):
        doc = boda()
        p = CM.add(doc, "participants", name="Ana")
        dlg = self.V.RecordDialog(None, "Momento", self.V.SPEC["moments"], {"name": "Tarta", "people": [p["id"]]},
                                  doc)
        vals = dlg.values()
        self.assertEqual(vals["name"], "Tarta")
        self.assertEqual(vals["people"], [p["id"]])
        CM.update(doc, "participants", p["id"], minor=True)
        dlg = self.V.RecordDialog(None, "Consentimiento", self.V.SPEC["consent"], p, doc)
        dlg.w["consent.image"][1].setCurrentIndex(dlg.w["consent.image"][1].findData("si"))
        self.assertEqual(dlg.values()["consent"]["image"], "si")

    def test_vacio(self):
        self.assertIsNone(self.v.doc)
        self.assertTrue(self.v.p_empty.isVisibleTo(self.v))
        self.assertFalse(self.v.nav.item(2).flags() & self.V.Qt.ItemIsEnabled)

    def test_hecha_con_el_kit_comun(self):
        """Kit de los workspaces (docs/estilo_comun.md §2): Panel primero, lo planificado con candado."""
        import workspaces.view_kit as VK
        v = self.v
        self.assertIsInstance(v.frame, VK.WorkspaceFrame)
        self.assertEqual(v.frame.keys()[:6], ["panel", "event", "timeline", "people", "groups", "privacy"])
        planned = [w for w, _, s in R.get("celebration").workflows if s == "planned"]
        self.assertTrue(planned and all(v.frame.is_locked(k) for k in planned))
        self.assertEqual(v.frame.current(), "panel")
        self.assertEqual(v.name.objectName(), "wsTitle")
        v.show_section("album")                      # bloqueada: se queda donde está
        self.assertEqual(v.frame.current(), "panel")
        v._set_doc(boda(self.cfg))
        v.show_section("timeline")
        self.assertEqual(v.frame.current(), "timeline")
        # los pasos del panel con los nombres del tema; los que existen llevan a su sección
        steps = {v.steps_row.itemAt(i).widget().text(): v.steps_row.itemAt(i).widget()
                 for i in range(v.steps_row.count() - 1)}
        self.assertTrue(all(w.objectName() in ("step", "stepDone", "stepNext") for w in steps.values()))
        self.assertFalse(steps["Álbum"].isEnabled())
        steps["Consentimientos"].click()
        self.assertEqual(v.frame.current(), "privacy")

    def test_sin_estilos_propios(self):
        """Ni QSS ni colores sueltos en la vista (docs/estilo_comun.md §1): todo sale de theme.py."""
        import re
        with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "celebration", "view.py"), encoding="utf-8") as fh:
            src = fh.read()
        self.assertNotIn("setStyleSheet", src)
        self.assertIsNone(re.search(r"[\"']#[0-9A-Fa-f]{6}", src))
        self.assertNotRegex(src, r"\bcel(Bar|Nav|Name|Title|Warn|Empty|Step)\b")


if __name__ == "__main__":
    unittest.main()
