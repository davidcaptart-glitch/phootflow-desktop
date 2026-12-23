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
import tests._qt_env  # noqa: E402,F401  (offscreen + fuentes de Windows)

from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication, QScrollArea  # noqa: E402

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
        self.assertEqual(steps["photos"], "todo")              # fase 2: ya existe
        self.assertEqual(steps["selection"], "todo")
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
        v.show_section("delivery")                      # bloqueada: se queda donde está
        self.assertEqual(v.frame.current(), "panel")
        v._set_doc(boda(self.cfg))
        v.show_section("timeline")
        self.assertEqual(v.frame.current(), "timeline")
        # los pasos del panel con los nombres del tema; los que existen llevan a su sección
        steps = {v.steps_row.itemAt(i).widget().text(): v.steps_row.itemAt(i).widget()
                 for i in range(v.steps_row.count() - 1)}
        self.assertTrue(all(w.objectName() in ("step", "stepDone", "stepNext") for w in steps.values()))
        self.assertFalse(steps["Entrega"].isEnabled())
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


# ------------------------------------------------------------------ fase 2: fuentes de fotos
def fake_session(root, name, photos, review=None):
    """Una sesión de Events analizada, sin fotos de verdad: la carpeta y su caché (`Editadas/.phootflow`).
    `photos` = [(nombre, «AAAA-MM-DDTHH:MM:SS», marca, modelo)]."""
    folder = os.path.join(root, name)
    work = os.path.join(folder, "Editadas", ".phootflow")
    os.makedirs(work)
    rows = {n: {"sig": "x", "data": {"when": w, "meta": {"make": mk, "model": md}, "sharp": 1.0, "faces": 1,
                                     "keep": True}} for n, w, mk, md in photos}
    with open(os.path.join(work, "analisis.json"), "w", encoding="utf-8") as f:
        json.dump(rows, f)
    if review:
        with open(os.path.join(work, "revision.json"), "w", encoding="utf-8") as f:
            json.dump(review, f)
    return folder


class Sesiones(Tmp):
    """Una boda con cronología y dos sesiones de Events falsas (cámara A bien de hora, B atrasada)."""

    def setUp(self):
        super().setUp()
        import celebration.photos as PH
        self.PH = PH
        self.doc = CM.new_project("Boda", "boda", "2027-06-12")
        d = self.doc
        self.cer = CM.add(d, "moments", name="Ceremonia", kind="ceremonia", start="12:30", end="13:15")
        self.rings = CM.add(d, "moments", name="Anillos", kind="anillos", start="12:55", end="13:00")
        self.cock = CM.add(d, "moments", name="Cóctel", kind="coctel", start="14:00")
        self.party = CM.add(d, "moments", name="Fiesta", kind="fiesta", start="23:00")
        self.late = CM.add(d, "moments", name="Recena", kind="otro", start="01:30")
        self.ana = CM.add(d, "participants", name="Ana", role="pareja")
        self.leo = CM.add(d, "participants", name="Leo", role="familia")
        CM.update(d, "moments", self.rings["id"], people=[self.ana["id"]])
        self.luis = CM.add(d, "team", name="Luis", role="principal")
        # cámara A (bien de hora) y cámara B (va 1 h y 2 s atrasada) en otra carpeta
        self.fa = fake_session(self.dir, "A", [
            ("A1.ARW", "2027-06-12T12:40:00.500000", "SONY", "ILCE-6700"),
            ("A2.ARW", "2027-06-12T12:57:00", "SONY", "ILCE-6700"),
            ("A3.ARW", "2027-06-12T14:30:00", "SONY", "ILCE-6700"),
            ("A4.ARW", "2027-06-13T01:45:00", "SONY", "ILCE-6700"),
            ("A5.ARW", "2027-06-12T10:00:00", "SONY", "ILCE-6700")],
            review={"A2.ARW": {"keep": True, "fav": True, "reviewed": True}, "A3.ARW": {"keep": False}})
        self.fb = fake_session(self.dir, "B", [
            ("B1.NEF", "2027-06-12T11:39:58", "NIKON CORPORATION", "NIKON Z 6_2")])



class TestFuentes(Sesiones):
    def test_enlazar_y_sanear(self):
        d = self.doc
        a = CM.link_source(d, self.fa, team=self.luis["id"])
        self.assertEqual((a["photographer"], a["team"], a["offsets"]), ("Luis", self.luis["id"], {}))
        self.assertIs(CM.link_source(d, self.fa), a)                  # la misma carpeta no se repite
        with self.assertRaises(ValueError):
            CM.link_source(d, os.path.join(self.dir, "no"))
        CM.set_offset(d, a["id"], "SONY ILCE-6700", 90)
        CM.set_offset(d, a["id"], "otra", 0)
        self.assertEqual(a["offsets"], {"SONY ILCE-6700": 90})
        raw = dict(d, sources=d["sources"] + [{"folder": ""}, dict(a)],
                   photo_moments={f"{a['id']}/A1.ARW": self.cock["id"], "x/A1": self.cock["id"],
                                  f"{a['id']}/A2.ARW": "no-existe", "sin-barra": ""})
        n = CM.normalize(raw)
        self.assertEqual(len(n["sources"]), 1)                        # sin carpeta y repetida, fuera
        self.assertEqual(n["photo_moments"], {f"{a['id']}/A1.ARW": self.cock["id"]})
        CM.remove(d, "team", self.luis["id"])
        self.assertEqual(a["team"], "")
        d["photo_moments"][f"{a['id']}/A1.ARW"] = ""
        CM.remove_source(d, a["id"])
        self.assertEqual((d["sources"], d["photo_moments"]), ([], {}))
        self.assertTrue(os.path.isdir(self.fa))                       # quitar la fuente no toca nada

    def test_madrugada_despues_de_la_noche(self):
        names = [m["name"] for m in self.doc["moments"]]
        self.assertEqual(names, ["Ceremonia", "Anillos", "Cóctel", "Fiesta", "Recena"])
        self.assertEqual(CM.clock(self.doc, "01:30"), 25 * 60 + 30)
        solo = CM.new_project("Desayuno", "otra")
        CM.add(solo, "moments", name="Desayuno", start="05:00")
        self.assertEqual(CM.clock(solo, "05:00"), 300)                # sin tarde no hay madrugada

    def test_fotos_por_momento(self):
        PH, d = self.PH, self.doc
        a = CM.link_source(d, self.fa)
        CM.link_source(d, self.fb)
        photos = PH.collect(d)
        self.assertEqual(len(photos), 6)
        p = {x["name"]: x for x in photos}
        self.assertEqual(p["A1.ARW"]["camera"], "SONY ILCE-6700")
        self.assertEqual(p["B1.NEF"]["camera"], "NIKON Z 6_2")
        self.assertEqual((p["A2.ARW"]["fav"], p["A3.ARW"]["keep"]), (True, False))   # de revision.json
        got = PH.assign(d, photos)
        self.assertEqual(got[p["A1.ARW"]["key"]], self.cer["id"])
        self.assertEqual(got[p["A2.ARW"]["key"]], self.rings["id"])   # dentro de la ceremonia: el más concreto
        self.assertEqual(got[p["A3.ARW"]["key"]], self.cock["id"])    # sin fin: hasta el siguiente
        self.assertEqual(got[p["A4.ARW"]["key"]], self.late["id"])    # 01:45 del día siguiente
        self.assertEqual(got[p["A5.ARW"]["key"]], PH.NO_MOMENT)       # antes de todo
        self.assertEqual(got[p["B1.NEF"]["key"]], PH.NO_MOMENT)       # reloj atrasado: cae a las 11:39
        self.assertTrue(PH.clock_warnings(d, photos) == [] or "NIKON" in PH.clock_warnings(d, photos)[0])
        # sincronizar: B1 y A1 son el mismo instante
        secs = PH.sync_offset(d, p["A1.ARW"], p["B1.NEF"])
        self.assertEqual(secs, 3602)                                  # 12:40:00,5 − 11:39:58, redondeado
        photos = PH.collect(d)
        p = {x["name"]: x for x in photos}
        self.assertEqual(PH.assign(d, photos)[p["B1.NEF"]["key"]], self.cer["id"])
        with self.assertRaises(ValueError):
            PH.sync_offset(d, p["A1.ARW"], p["A2.ARW"])               # misma cámara
        # a mano: a otro momento, a ninguno y vuelta a la hora
        CM.assign_photos(d, [p["A1.ARW"]["key"]], self.cock["id"])
        CM.assign_photos(d, [p["A3.ARW"]["key"]], "")
        got = PH.assign(d, photos)
        self.assertEqual((got[p["A1.ARW"]["key"]], got[p["A3.ARW"]["key"]]), (self.cock["id"], PH.NO_MOMENT))
        CM.assign_photos(d, [p["A1.ARW"]["key"]], None)
        self.assertEqual(PH.assign(d, photos)[p["A1.ARW"]["key"]], self.cer["id"])
        with self.assertRaises(KeyError):
            CM.assign_photos(d, ["x"], "no-existe")
        # un momento omitido no recibe fotos
        CM.update(d, "moments", self.rings["id"], status="omitido")
        self.assertEqual(PH.assign(d, photos)[p["A2.ARW"]["key"]], self.cer["id"])
        counts = PH.moment_counts(d, photos)
        self.assertEqual(counts[self.cer["id"]][0], 3)                # A1 (a la hora otra vez), A2, B1
        s = PH.summary(d, photos)
        self.assertEqual((s["photos"], s["cameras"], s["manual"]), (6, 2, 1))
        self.assertEqual(a["offsets"], {})

    def test_filtros_y_personas(self):
        PH, d = self.PH, self.doc
        CM.link_source(d, self.fa)
        photos = PH.collect(d)
        got = PH.assign(d, photos)
        names = lambda ps: sorted(x["name"] for x in ps)  # noqa: E731
        self.assertEqual(names(PH.select(d, photos, got, person=self.ana["id"])), ["A2.ARW"])
        self.assertEqual(PH.select(d, photos, got, person=self.leo["id"]), [])
        CM.add(d, "group_shots", title="Con Leo", members=[self.leo["id"]], moment=self.cock["id"])
        self.assertEqual(names(PH.select(d, photos, got, person=self.leo["id"])), ["A3.ARW"])
        self.assertEqual(names(PH.select(d, photos, got, kept=True, moment=self.cock["id"])), [])
        self.assertEqual(names(PH.select(d, photos, got, fav=True)), ["A2.ARW"])
        self.assertEqual(names(PH.select(d, photos, got, moment=PH.NO_MOMENT)), ["A5.ARW"])
        groups = PH.by_moment(d, photos, got)
        self.assertIsNone(groups[-1][0])
        self.assertEqual([m["name"] for m, _ in groups[:-1]], [m["name"] for m in d["moments"]])

    def test_sin_fecha_el_dia_de_las_fotos(self):
        d = self.doc
        d["date"] = ""
        CM.link_source(d, self.fa)
        photos = self.PH.collect(d)
        self.assertEqual(self.PH.base_date(d, photos), dt.date(2027, 6, 12))   # 01:45 cuenta en el día anterior

    def test_sin_analizar(self):
        empty = os.path.join(self.dir, "vacia")
        os.makedirs(empty)
        CM.link_source(self.doc, empty)
        self.assertEqual(self.PH.collect(self.doc), [])
        self.assertEqual(self.PH.camera_name({}), "Cámara desconocida")
        self.assertEqual(self.PH.camera_name({"make": "Canon", "model": "EOS R6"}), "Canon EOS R6")

    def test_duplicar_no_lleva_las_fotos(self):
        CM.link_source(self.doc, self.fa)
        self.doc["photo_moments"]["x/y"] = ""
        CS.save(self.cfg, self.doc)
        dup = CS.duplicate(self.cfg, self.doc, "Plantilla")
        self.assertEqual((dup["sources"], dup["photo_moments"]), ([], {}))


class TestVistaFotos(Sesiones):
    """La sección «Fotos» de la ventana, con las mismas sesiones falsas."""

    def setUp(self):
        super().setUp()
        import celebration.photos_view as PV
        import celebration.view as V
        self.PV, self.V = PV, V
        self.msgs, self.opened = [], []
        self.v = V.CelebrationView(self.cfg, host=type("H", (), {"open_session_file": self.opened.append})())
        self.v.qs = QSettings(os.path.join(self.dir, "c.ini"), QSettings.IniFormat)
        self.v._info = self.msgs.append
        self.v._ask = lambda text: True
        CS.save(self.cfg, self.doc)
        self.v._set_doc(self.doc)
        self.v.show_section("photos")

    def tearDown(self):
        self.v.deleteLater()
        super().tearDown()

    def test_desfases_texto(self):
        PV = self.PV
        for secs in (0, 2, -30, 3602, -86400 - 61):
            self.assertEqual(PV.parse_offset(PV.format_offset(secs)), secs)
        self.assertEqual(PV.parse_offset("-0:30"), -30)
        self.assertEqual(PV.parse_offset("+1:00:02"), 3602)
        for bad in ("hola", "1:99", "+-3"):
            with self.assertRaises(ValueError):
                PV.parse_offset(bad)

    def test_fuentes_y_rejilla(self):
        v, ph = self.v, self.v.photos
        self.assertEqual(v.frame.current(), "photos")
        self.assertTrue(ph.empty.isVisible() or not v.isVisible())
        a = ph.link_session(self.fa, team=self.luis["id"])
        b = ph.link_session(self.fb, team="")
        self.assertEqual(ph.t.rowCount(), 2)
        self.assertEqual(len(ph.photos), 6)
        self.assertEqual(ph.grid.count(), 6)
        self.assertEqual(ph.warn.text(), "")                    # B va 1 h atrasada: aún cae cerca de la boda
        # sincronizar: B1 y A1 son el mismo instante
        secs = ph.sync(f"{a['id']}/A1.ARW", f"{b['id']}/B1.NEF")
        self.assertEqual(secs, 3602)
        self.assertEqual(self.doc["sources"][1]["offsets"], {"NIKON Z 6_2": 3602})
        self.assertIn("+1:00:02", ph.t.item(1, 6).text())
        # filtrar por momento: Anillos tiene A2
        ph.f_moment.setCurrentIndex(ph.f_moment.findData(self.rings["id"]))
        ph.fill_grid()
        self.assertEqual([it.data(0x0100) for it in (ph.grid.item(i) for i in range(ph.grid.count()))],
                         [f"{a['id']}/A2.ARW"])
        # pasar a mano A2 al cóctel y deshacer
        ph.assign([f"{a['id']}/A2.ARW"], self.cock["id"])
        self.assertEqual(ph.grid.count(), 0)
        self.assertEqual(self.doc["photo_moments"], {f"{a['id']}/A2.ARW": self.cock["id"]})
        v.undo()
        self.assertEqual(v.doc["photo_moments"], {})
        # solo ★ en todos los momentos
        ph.f_moment.setCurrentIndex(0)
        ph.f_fav.setChecked(True)
        self.assertEqual(ph.grid.count(), 1)
        ph.f_fav.setChecked(False)
        # abrir en Events pasa por el anfitrión; quitar no toca la carpeta
        ph.t.selectRow(0)
        ph.open_in_events()
        self.assertEqual(len(self.opened), 1)
        ph.remove_source()
        self.assertEqual(len(v.doc["sources"]), 1)
        self.assertTrue(os.path.isdir(self.fa))

    def test_panel_lleva_a_fotos(self):
        self.v.show_section("panel")
        steps = {st["key"]: st for st in CM.pipeline(self.v.doc)}
        self.assertEqual(steps["photos"]["state"], "todo")
        self.v.show_section(self.V.STEP_SECTION["photos"])
        self.assertEqual(self.v.frame.current(), "photos")


# ------------------------------------------------------------------ fase 3: curaduría (solo el motor)
class Curaduria(Tmp):
    """Una boda corta: ceremonia (con una ráfaga y una descartada) y cóctel."""

    def setUp(self):
        super().setUp()
        import celebration.curation as CU
        import celebration.photos as PH
        self.CU, self.PH = CU, PH
        d = self.doc = CM.new_project("Boda", "boda", "2027-06-12")
        self.cer = CM.add(d, "moments", name="Ceremonia", kind="ceremonia", start="12:30", end="13:15",
                          priority="baja")
        self.cock = CM.add(d, "moments", name="Cóctel", kind="coctel", start="14:00", priority="baja")
        folder = fake_session(self.dir, "A", [
            ("C1.ARW", "2027-06-12T12:40:00", "SONY", "ILCE-6700"),
            ("C2.ARW", "2027-06-12T12:40:01", "SONY", "ILCE-6700"),   # misma secuencia que C1
            ("C3.ARW", "2027-06-12T12:50:00", "SONY", "ILCE-6700"),
            ("C4.ARW", "2027-06-12T12:55:00", "SONY", "ILCE-6700"),
            ("C5.ARW", "2027-06-12T13:05:00", "SONY", "ILCE-6700"),
            ("K1.ARW", "2027-06-12T14:30:00", "SONY", "ILCE-6700")],
            review={"C5.ARW": {"keep": False}})
        path = os.path.join(folder, "Editadas", ".phootflow", "analisis.json")
        with open(path, encoding="utf-8") as fh:
            rows = json.load(fh)
        for n, sharp, dh in (("C1.ARW", 9, 1), ("C2.ARW", 8, 3), ("C3.ARW", 5, 1 << 40), ("C4.ARW", 1, 1 << 50),
                             ("C5.ARW", 10, 1 << 30)):
            rows[n]["data"].update(sharp=sharp, dhash=dh)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(rows, fh)
        src = CM.link_source(d, folder)
        self.photos = PH.collect(d)
        self.assigned = PH.assign(d, self.photos)
        self.k = {p["name"]: p["key"] for p in self.photos}
        self.assertEqual(src["id"], self.k["C1.ARW"].split("/", 1)[0])


class TestCuraduria(Curaduria):
    """Propuesta revisable por momento: nada se marca solo y lo decidido a mano manda."""

    def test_propuesta_sin_tocar_nada(self):
        CU, k = self.CU, self.k
        seqs = CU.sequences(self.photos)
        self.assertEqual(seqs[k["C1.ARW"]], seqs[k["C2.ARW"]])
        self.assertNotIn(k["C3.ARW"], seqs)
        prop = CU.propose(self.doc, self.photos, self.assigned)
        # 3 por momento de prioridad baja; una por secuencia; nunca la descartada en Events
        self.assertEqual(prop[self.cer["id"]], [k["C1.ARW"], k["C3.ARW"], k["C4.ARW"]])
        self.assertEqual(prop[self.cock["id"]], [k["K1.ARW"]])
        self.assertEqual(self.doc["selection"], {})                  # proponer no decide nada
        self.assertEqual(CM.pipeline(self.doc)[5]["state"], "todo")

    def test_lo_decidido_manda(self):
        CU, k, d = self.CU, self.k, self.doc
        CM.set_pick(d, [k["C1.ARW"]], "out")
        CM.set_pick(d, [k["C4.ARW"]], "in")
        prop = CU.propose(d, self.photos, self.assigned)
        self.assertEqual(prop[self.cer["id"]], [k["C4.ARW"], k["C2.ARW"], k["C3.ARW"]])
        self.assertEqual(CU.accept(d, prop, self.cer["id"]), 2)        # C4 ya estaba decidida
        self.assertEqual(d["selection"][k["C1.ARW"]], "out")
        CM.set_pick(d, [k["C2.ARW"]], None)
        self.assertNotIn(k["C2.ARW"], d["selection"])
        with self.assertRaises(ValueError):
            CM.set_pick(d, [k["C2.ARW"]], "quizá")
        self.assertEqual(CM.normalize(dict(d, selection={**d["selection"], "x/y": "in", "z": "in"}))["selection"],
                         {kk: v for kk, v in d["selection"].items()})   # de una fuente que no existe, fuera

    def test_narrativa(self):
        CU, d = self.CU, self.doc
        CM.set_pick(d, [self.k["C3.ARW"], self.k["K1.ARW"]], "in")
        order = [m["name"] for m, _ps in CU.narrative(d, self.photos, self.assigned, ["coctel", "ceremonia"])]
        self.assertEqual(order, ["Cóctel", "Ceremonia"])
        CM.set_story(d, [self.cer["id"], "no-existe"])
        got = [(m["name"], [p["name"] for p in ps]) for m, ps in CU.narrative(d, self.photos, self.assigned)]
        self.assertEqual(got, [("Ceremonia", ["C3.ARW"]), ("Cóctel", ["K1.ARW"])])
        self.assertEqual(d["story"], [self.cer["id"]])
        CM.set_story(d, [self.cock["id"], self.cer["id"]])
        CM.set_story_order(d, "time")                                  # por la hora, sin perder el propio
        names = lambda: [m["name"] for m in CU.story_moments(d, ["coctel", "ceremonia"])]  # noqa: E731
        self.assertEqual(names(), ["Ceremonia", "Cóctel"])
        CM.set_story_order(CM.normalize(d), "own")
        CM.set_story_order(d, "own")
        self.assertEqual(names(), ["Cóctel", "Ceremonia"])
        self.assertEqual(CM.normalize({**d, "story_order": "raro"})["story_order"], "own")
        with self.assertRaises(ValueError):
            CM.set_story_order(d, "raro")

    def test_dejar_fuera_trae_otra(self):
        CU, k, d = self.CU, self.k, self.doc
        self.assertEqual(CU.leave_out(d, self.photos, self.assigned, k["C1.ARW"]), k["C2.ARW"])   # otra de su ráfaga
        prop = CU.propose(d, self.photos, self.assigned)[self.cer["id"]]
        self.assertNotIn(k["C1.ARW"], prop)
        self.assertEqual(len(prop), 3)
        self.assertIsNone(CU.leave_out(d, self.photos, self.assigned, k["C2.ARW"]))    # no queda otra
        self.assertEqual({v for v in d["selection"].values()}, {"out"})                # nada elegido solo

    def test_rafagas_y_motivos(self):
        CU, k = self.CU, self.k
        sc, sq = CU.score(self.doc, self.photos, self.assigned), CU.sequences(self.photos)
        cer = [p for p in self.photos if self.assigned[p["key"]] == self.cer["id"]]
        self.assertEqual([p["name"] for p in CU.one_per_seq(cer, sc, sq)], ["C1.ARW", "C3.ARW", "C4.ARW", "C5.ARW"])
        self.assertEqual([p["name"] for p in CU.one_per_seq(cer[1:], sc, sq, [k["C1.ARW"]])],
                         ["C3.ARW", "C4.ARW", "C5.ARW"])
        self.assertIn("Es la mejor de una ráfaga de 2", CU.explain(cer[0], sc, sq)[0])

    def test_lo_que_falta(self):
        CU, d = self.CU, self.doc
        baile = CM.add(d, "moments", name="Primer baile", kind="baile", start="13:45", end="13:50", priority="alta")
        fiesta = CM.add(d, "moments", name="Fiesta", kind="fiesta", start="20:00")
        CM.assign_photos(d, [self.k["C5.ARW"]], fiesta["id"])
        CM.assign_photos(d, [self.k["C4.ARW"]], "")
        a = self.PH.assign(d, self.photos)
        miss = CU.missing(d, self.photos, a)
        self.assertEqual([(m["name"], [(o["name"], n) for o, n in e]) for m, e in miss["empty"]],
                         [("Primer baile", [("Fiesta", 1), ("Cóctel", 1)])])
        self.assertEqual((miss["no_moment"], miss["discarded"]), (1, 1))
        CU.skip_moment(d, baile["id"])                                 # «No hubo primer baile»
        self.assertEqual(CU.missing(d, self.photos, a)["empty"], [])
        self.assertNotIn("Primer baile", [m["name"] for m in CU.story_moments(d)])
        CU.skip_moment(d, baile["id"], False)
        self.assertEqual(len(CU.missing(d, self.photos, a)["empty"]), 1)
        CM.set_pick(d, [self.k["C4.ARW"]], "in")
        self.assertEqual([p["name"] for p in CU.loose(d, self.photos, a)], ["C4.ARW"])


class TestSeleccion(Curaduria):
    """La sección «Selección»: nada se elige solo, todo se deshace y Events no cambia."""

    def setUp(self):
        super().setUp()
        import celebration.view as V
        self.v = V.CelebrationView(self.cfg)
        self.v.qs = QSettings(os.path.join(self.dir, "c.ini"), QSettings.IniFormat)
        self.msgs = []
        self.v._info = self.msgs.append
        self.s = self.v.selection
        self.s.sync = True
        self.v.resize(1300, 800)
        self.work = os.path.join(self.doc["sources"][0]["folder"], "Editadas", ".phootflow")
        self.before = self._files()
        CS.save(self.cfg, self.doc)
        self.v._set_doc(self.doc)
        self.v.show_section("selection")

    def tearDown(self):
        self.assertEqual(self._files(), self.before)        # ni un archivo de Events cambia, pase lo que pase
        self.v.selection.stop()
        self.v.deleteLater()
        super().tearDown()

    def _files(self):
        out = {}
        for base, _d, names in os.walk(self.doc["sources"][0]["folder"]):
            for n in names:
                with open(os.path.join(base, n), "rb") as f:
                    out[os.path.join(base, n)] = f.read()
        return out

    def states(self, grid):
        return {t.key.split("/")[1]: t.state for t in grid.tiles}

    def test_activa_en_el_catalogo(self):
        self.assertIn("selection", self.v.frame.keys())
        self.assertNotIn("curation", self.v.frame.keys())                       # ya no es «Próximamente»
        self.assertTrue(self.v.frame.is_locked("delivery") and not self.v.frame.is_locked("album"))

    def test_por_momentos(self):
        s, d, k = self.s, self.doc, self.k
        self.assertEqual(s.moment, self.cer["id"])
        self.assertEqual(self.states(s.g_top), dict.fromkeys(("C1.ARW", "C3.ARW", "C4.ARW"), "proposed"))
        self.assertEqual(d["selection"], {})
        self.assertEqual(self.states(s.g_rest), {"C5.ARW": "other"})            # C2 es de la ráfaga de C1
        s.f_rest.setCurrentIndex(s.f_rest.findData("all"))
        self.assertEqual(len(s.g_rest.tiles), 2)
        s.leave(k["C1.ARW"])
        self.assertEqual(s.last_out, (k["C1.ARW"], k["C2.ARW"]))
        self.assertGreater(s.out_m.count(), 0)
        self.assertEqual(self.states(s.g_top), dict.fromkeys(("C2.ARW", "C3.ARW", "C4.ARW"), "proposed"))
        self.v.undo()
        self.assertEqual(d["selection"], {})
        self.assertEqual(s.out_m.count(), 0)
        s.accept()
        self.assertEqual(sorted(d["selection"].values()), ["in"] * 3)
        self.assertTrue(s.b_accept.isHidden())
        s.g_rest.opened.emit(k["C5.ARW"])                                       # una descartada, elegida a mano
        self.assertEqual(d["selection"][k["C5.ARW"]], "in")
        s.open_moment(self.cock["id"])
        s.accept()
        self.assertEqual(s.mode, "done")                                        # no queda ninguna propuesta
        self.assertEqual(CM.pipeline(d)[5]["state"], "done")
        for _ in range(3):
            self.v.undo()
        self.assertEqual(d["selection"], {})

    def test_una_a_una_y_rafaga(self):
        s, d, k = self.s, self.doc, self.k
        s.open_photo(k["C1.ARW"])
        self.assertEqual((s.mode, s.d_pos.text()), ("photo", "1 de 3"))
        s.choose(k["C1.ARW"])
        self.assertEqual(s.cur, k["C3.ARW"])                                    # pasa a la siguiente
        s.open_burst(k["C2.ARW"])
        self.assertEqual((s.mode, len(s.bursts())), ("burst", 1))
        s.choose(k["C2.ARW"])                                                   # más de una de la misma ráfaga
        self.assertEqual({d["selection"][k[n]] for n in ("C1.ARW", "C2.ARW")}, {"in"})
        s.undecide(k["C2.ARW"])
        self.assertNotIn(k["C2.ARW"], d["selection"])

    def test_historia(self):
        s, d = self.s, self.doc
        for m in (self.cer, self.cock):
            s.open_moment(m["id"])
            s.accept()
        s.set_mode("story")
        self.assertEqual([s.story.item(i).data(s_role()) for i in range(2)], [self.cer["id"], self.cock["id"]])
        s.set_story([self.cock["id"], self.cer["id"]])
        self.assertEqual((d["story_order"], s.order["own"].isChecked()), ("own", True))
        self.assertEqual([n for n, _p in s.story_photos()], ["Cóctel"] + ["Ceremonia"] * 3)
        s.set_order("time")
        self.assertEqual(s.story_photos()[0][0], "Ceremonia")
        self.v.undo()
        self.assertEqual(d["story_order"], "own")

    def test_lo_que_falta_en_la_vista(self):
        s, d, k = self.s, self.doc, self.k
        baile = CM.add(d, "moments", name="Primer baile", kind="baile", start="13:20", end="13:21", priority="alta")
        self.v._changed("x")
        s.reload()
        s.set_mode("missing")
        self.assertIn("1", s.b_miss.text())
        s.skip(baile["id"])
        self.assertEqual(CM.item(d, "moments", baile["id"])["status"], "omitido")
        self.v.undo()
        self.assertEqual(CM.item(d, "moments", baile["id"])["status"], "pendiente")
        s.move([k["K1.ARW"]], baile["id"])
        self.assertEqual(s.assigned[k["K1.ARW"]], baile["id"])
        s.move([k["K1.ARW"]], "")
        s.open_moment("·sin")
        s.g_rest.opened.emit(k["K1.ARW"])
        self.assertEqual(s.marked, {k["K1.ARW"]})                               # marcar no es elegir
        self.assertEqual(d["selection"], {})

    def test_vacios(self):
        s = self.s
        self.v._set_doc(CM.new_project("Vacía", "boda"))
        self.v.show_section("selection")
        self.assertFalse(s.side.isVisibleTo(s.page))
        self.assertEqual(s.stack.currentWidget(), s.p_info)

    def test_solo_lo_visible(self):
        import celebration.thumbs as CT
        g = CT.PhotoGrid(self.s.thumbs, "#ff00aa")
        g.resize(800, 100)
        g.set_tiles([CT.Tile(str(i), "", "other") for i in range(10000)])
        area = QScrollArea()
        area.setWidget(g)
        area.resize(840, 500)
        area.grab()
        self.assertLess(g.painted, 40)


def s_role():
    from celebration.selection_view import ROLE
    return ROLE


if __name__ == "__main__":
    unittest.main()
