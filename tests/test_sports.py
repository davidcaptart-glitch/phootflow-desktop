"""SPORTS STUDIO fase 2: catálogo de deportes, club (un archivo por club), plantillas CSV/XLSX, consentimientos,
eventos con sesiones de Events, almacén y vista. Sin fotos reales: carpetas vacías y hojas escritas aquí."""
import datetime as dt
import json
import os
import shutil
import tempfile
import unittest

import tests._qt_env  # noqa: E402,F401  (offscreen + fuentes de Windows)

from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtWidgets import QWidget  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])

import sports.catalog as SC  # noqa: E402
import sports.model as SM  # noqa: E402
import sports.roster as RO  # noqa: E402
import sports.store as SS  # noqa: E402

TODAY = dt.date(2026, 12, 15)


class Tmp(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.cfg = os.path.join(self.dir, "cfg")

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def club(self):
        d = SM.new_club("CD Prueba", sports=["futbol"], today=TODAY)
        self.inf = SM.add(d, "teams", name="Infantil A", sport="futbol", category="infantil")
        return d


class Catalogo(Tmp):
    def test_incluidas_y_propias(self):
        ds = SC.disciplines()
        self.assertIn("futbol", ds)
        self.assertTrue(ds["futbol"]["team"] and ds["futbol"]["ball"])
        self.assertEqual(list(SC.names())[-1], "otro")
        SC.save_user(self.cfg, {"id": "futbol", "name": "Fútbol 7", "team": True, "extra": 1})
        mine = SC.disciplines(self.cfg)["futbol"]
        self.assertEqual((mine["name"], mine["origin"], mine["extra"]), ("Fútbol 7", "propia", 1))
        with self.assertRaises(ValueError):
            SC.save_user(self.cfg, {"id": "No vale"})
        self.assertIn("infantil", SC.categories())


class Modelo(Tmp):
    def test_club_nuevo_con_temporada_en_curso(self):
        d = SM.new_club("X", today=TODAY)
        self.assertEqual(d["seasons"][0]["name"], "2026/27")
        self.assertEqual(d["current"], d["seasons"][0]["id"])
        self.assertTrue(d["privacy"]["face_recognition"])            # encendido de fábrica (D-348)
        self.assertEqual(SM.default_season(dt.date(2027, 3, 1))["name"], "2026/27")

    def test_normalize_conserva_lo_desconocido_y_rechaza_lo_ajeno(self):
        d = self.club()
        d["futuro"] = {"a": 1}
        self.assertEqual(SM.normalize(d)["futuro"], {"a": 1})
        with self.assertRaises(ValueError):
            SM.normalize({"format": "otra-cosa"})
        with self.assertRaises(ValueError):
            SM.normalize(dict(d, version=99))

    def test_referencias_al_quitar(self):
        d = self.club()
        a = SM.add(d, "athletes", name="Ana", teams=[self.inf["id"]])
        e = SM.add(d, "events", teams=[self.inf["id"]], rival="CF Rival")
        self.assertEqual(e["season"], d["current"])
        SM.remove(d, "teams", self.inf["id"])
        self.assertEqual((a["teams"], e["teams"]), ([], []))
        SM.remove(d, "seasons", d["current"])
        self.assertEqual((e["season"], d["current"]), ("", ""))
        self.assertEqual(SM.events_in(d, ""), [e])

    def test_titulo_proximos_y_dorsales(self):
        d = self.club()
        e = SM.add(d, "events", teams=[self.inf["id"]], rival="CF Rival", home=False, date="2026-12-20", time="9:30")
        self.assertEqual(SM.event_title(d, e), "CF Rival – Infantil A")
        self.assertEqual(e["time"], "09:30")
        SM.add(d, "events", date="2026-12-01")
        self.assertEqual(SM.next_events(d, TODAY), [e])
        SM.add(d, "athletes", name="Ana", number="10", teams=[self.inf["id"]])
        SM.add(d, "athletes", name="Bea", number="10", teams=[self.inf["id"]])
        SM.add(d, "athletes", name="Cris", number="10", teams=[self.inf["id"]], active=False)
        (t, n, xs), = SM.number_clashes(d)
        self.assertEqual((t["name"], n, len(xs)), ("Infantil A", "10", 2))
        self.assertEqual([a["name"] for a in SM.find_athletes(d, "10")], ["Ana", "Bea", "Cris"])
        self.assertEqual([a["name"] for a in SM.find_athletes(d, "bea")], ["Bea"])

    def test_consentimiento_de_menores_y_registro(self):
        d = self.club()
        a = SM.add(d, "athletes", name="Leo", minor=True)
        self.assertEqual(SM.consent_state(a), "pending")
        SM.update(d, "athletes", a["id"], consent={"image": "si", "publish": "si"})
        self.assertEqual(SM.consent_state(a), "tutor")          # menor sin quién firma: no cuenta
        self.assertIn(a, SM.publish_blockers(d))
        SM.update(d, "athletes", a["id"], consent={"by": "Marta (madre)"})
        self.assertEqual(SM.consent_state(a), "ok")
        self.assertFalse(a["consent"]["ai"])                    # entrenar IA: nunca por defecto
        self.assertEqual([x["action"] for x in d["log"]], ["consentimiento", "consentimiento"])
        self.assertIn("imagen sí", d["log"][0]["detail"])

    def test_caras_persona_por_persona(self):
        """D-348: no hace falta el permiso de nadie; apuntarlo es opcional y «No reconocer» manda."""
        d = self.club()
        season = d["seasons"][0]
        season["end"] = "2099-08-31"                                      # que la prueba no caduque con el calendario
        a = SM.add(d, "athletes", name="Ana")
        b = SM.add(d, "athletes", name="Leo", minor=True, guardian="Marta")
        SM.update(d, "athletes", a["id"], consent={"faces": True, "by": "Ana"})   # el sí antiguo
        self.assertEqual(SM.face_auth_ok(d, a)[0], False)
        self.assertEqual([SM.can_recognize(d, x) for x in (a, b)], [(True, "")] * 2)      # también el menor
        SM.update(d, "athletes", a["id"], face_auth={"granted": True})          # ni a mano por update
        self.assertFalse(a["face_auth"]["granted"])
        with self.assertRaises(ValueError):
            SM.grant_faces(d, b["id"], "Leo", "2026-12-01")      # un menor no firma por sí mismo
        with self.assertRaises(ValueError):
            SM.grant_faces(d, a["id"], "Ana", "2026-12-01", text="otro")
        SM.grant_faces(d, b["id"], "Marta (madre)", "2026-12-01", relation="mother")
        self.assertEqual(SM.face_auth_ok(d, b), (True, ""))
        self.assertFalse(SM.face_auth_ok(d, a)[0])
        b2 = dict(b, face_auth=dict(b["face_auth"], sha="otra"))
        self.assertIn("otro texto", SM.face_auth_ok(d, b2)[1])  # texto cambiado: se vuelve a pedir
        season["end"] = "2027-08-31"
        self.assertIn("acabado", SM.face_auth_ok(d, b, dt.date(2027, 9, 2))[1])
        self.assertTrue(SM.face_auth_ok(d, b, dt.date(2027, 8, 31))[0])
        season["end"] = "2099-08-31"
        SM.revoke_faces(d, b["id"])
        self.assertIn("Retiró", SM.face_auth_ok(d, b)[1])
        self.assertIn("No reconocer", SM.can_recognize(d, b)[1])      # quien retira su permiso ha dicho que no
        self.assertTrue(d["privacy"]["face_recognition"])       # a los demás se les sigue reconociendo
        before = SM.normalize(d)
        SM.set_no_faces(d, a["id"], True)
        self.assertEqual(SM.keep_faces_privacy(before, d)["privacy"]["no_faces"], [b["id"], a["id"]])   # Ctrl+Z no lo quita
        SM.set_no_faces(d, a["id"], False)
        self.assertTrue(SM.can_recognize(d, a)[0])
        self.assertNotIn("Marta", " ".join(x["detail"] for x in d["log"] if "retirada" in x["detail"]))

    def test_club_de_antes(self):
        """Uno guardado antes de D-348: encendido, salvo que alguien lo apagara a mano; quien retiró el permiso, no."""
        d = self.club()
        a = SM.add(d, "athletes", name="Ana")
        SM.grant_faces(d, a["id"], "Ana", "2026-12-01")
        SM.revoke_faces(d, a["id"])
        old = json.loads(json.dumps(d))
        del old["privacy"]["no_faces"]
        old["privacy"]["face_recognition"] = False
        old["log"].append({"t": 1, "action": "caras", "detail":
                           "Reconocimiento de caras apagado: nadie tiene ya la autorización vigente"})
        new = SM.normalize(old)
        self.assertTrue(new["privacy"]["face_recognition"])               # se apagó solo, no a mano
        self.assertEqual(new["privacy"]["no_faces"], [a["id"]])
        old["log"].append({"t": 2, "action": "caras", "detail": "Reconocimiento de caras apagado"})
        off = SM.normalize(old)
        self.assertFalse(off["privacy"]["face_recognition"])
        self.assertFalse(SM.normalize(off)["privacy"]["face_recognition"])  # y así se queda

    def test_sesiones_una_carpeta_un_evento(self):
        d = self.club()
        e1, e2 = SM.add(d, "events", rival="A"), SM.add(d, "events", rival="B")
        folder = os.path.join(self.dir, "partido")
        os.makedirs(folder)
        s = SM.link_session(d, e1["id"], folder, photographer="David")
        self.assertIs(SM.link_session(d, e1["id"], folder), s)
        with self.assertRaises(ValueError):
            SM.link_session(d, e2["id"], folder)
        SM.update(d, "events", e1["id"], sessions=[], score="2-1")       # update no toca las sesiones
        self.assertEqual((len(e1["sessions"]), e1["score"]), (1, "2-1"))
        self.assertEqual(SM.event_of_folder(d, folder), e1)
        st = SM.pipeline(d, [SM.session_stats(s)])
        self.assertEqual({x["key"]: x["state"] for x in st}["galleries"], "unavailable")
        self.assertEqual({x["key"]: x["state"] for x in st}["classify"], "todo")
        self.assertTrue(SM.unlink_session(d, e1["id"], s["id"]))
        self.assertTrue(os.path.isdir(folder))                    # quitar el enlace no toca la carpeta
        self.assertEqual([x["action"] for x in d["log"]], ["sesion", "sesion"])
        self.assertNotIn(":", SM.import_folder_name(d, dict(e1, name="a:b")))


class Plantillas(Tmp):
    ROWS = [{"Nombre": "Ana", "Apellidos": "López", "Dorsal": "10.0", "Equipo": "Infantil A", "Año": "2013",
             "Licencia": "L1"},
            {"Nombre": "Leo", "Apellidos": "Ruiz", "Dorsal": "7", "Equipo": "Cadete B", "Año": "2007"},
            {"Nombre": "", "Apellidos": "", "Dorsal": "3", "Equipo": "", "Año": ""}]

    def test_mapeo(self):
        m = RO.guess_mapping(["Nº", "Jugador", "Fecha de nacimiento", "Tutor", "Posición"])
        self.assertEqual(m, {"name": "Jugador", "number": "Nº", "birth": "Fecha de nacimiento",
                             "guardian": "Tutor", "position": "Posición"})
        self.assertEqual(RO.guess_mapping(["Nombre", "Dorsal"])["name"], "Nombre")
        self.assertEqual(RO.guess_mapping(["Nombre", "Apellidos"]), {"first": "Nombre", "last": "Apellidos"})

    def test_menores_por_nacimiento(self):
        m = {"name": "N", "birth": "B", "minor": "M"}
        rv = lambda b, mi="": RO.row_values({"N": "x", "B": b, "M": mi}, m, TODAY)   # noqa: E731
        self.assertTrue(rv("16/12/2008")["minor"])        # cumple 18 mañana
        self.assertFalse(rv("15/12/2008")["minor"])
        self.assertTrue(rv("2008")["minor"])              # solo el año: puede no haberlos cumplido
        self.assertFalse(rv("2007")["minor"])
        self.assertTrue(rv("1990", "sí")["minor"])        # la columna «Menor» suma
        self.assertNotIn("minor", rv(""))

    def test_plan_y_aplicar(self):
        d = self.club()
        m = RO.guess_mapping(list(self.ROWS[0]))
        p = RO.plan(d, self.ROWS, m, today=TODAY)
        self.assertEqual((p["counts"], p["new_teams"], p["skipped"]),
                         ({"new": 2, "update": 0, "same": 0}, ["Cadete B"], 1))
        self.assertEqual(len(d["athletes"]), 0)           # el plan no cambia nada
        res = RO.apply(d, p, source="plantilla.csv")
        self.assertEqual(res, {"new": 2, "update": 0, "inactive": 0, "teams": 1})
        ana = SM.find_athletes(d, "ana")[0]
        self.assertEqual((ana["name"], ana["number"], ana["minor"], ana["external_id"]),
                         ("Ana López", "10", True, "L1"))
        self.assertEqual(ana["consent"]["image"], "pendiente")
        self.assertEqual(d["log"][-1]["action"], "plantilla")
        # segunda vez: la misma hoja no cambia nada; una celda nueva sí; una vacía no borra
        rows = [dict(self.ROWS[0], Posición="Delantera", Dorsal=""), self.ROWS[1]]
        p = RO.plan(d, rows, RO.guess_mapping(list(rows[0])), today=TODAY)
        self.assertEqual(p["counts"], {"new": 0, "update": 1, "same": 1})
        RO.apply(d, p)
        self.assertEqual((ana["position"], ana["number"]), ("Delantera", "10"))

    def test_reconoce_por_licencia_y_bajas(self):
        d = self.club()
        a = SM.add(d, "athletes", name="Ana López", external_id="L1", teams=[self.inf["id"]])
        b = SM.add(d, "athletes", name="Bea", teams=[self.inf["id"]])
        SM.update(d, "athletes", b["id"], consent={"image": "si"})
        rows = [{"Jugador": "Ana López Pérez", "Licencia": "L1"}]
        p = RO.plan(d, rows, RO.guess_mapping(["Jugador", "Licencia"]), team=self.inf["id"], today=TODAY)
        self.assertEqual(p["changes"][0]["diff"]["name"], ("Ana López", "Ana López Pérez"))
        self.assertEqual(p["missing"], [b["id"]])
        RO.apply(d, p, deactivate_missing=True)
        self.assertEqual((a["name"], b["active"], b["consent"]["image"]), ("Ana López Pérez", False, "si"))
        self.assertIn(b, d["athletes"])                   # una baja nunca borra la ficha
        with self.assertRaises(ValueError):
            RO.plan(d, rows, {"number": "Dorsal"})

    def test_lee_csv_y_xlsx(self):
        path = os.path.join(self.dir, "p.csv")
        with open(path, "w", encoding="utf-8") as f:
            f.write("Nombre;Dorsal\nAna;10\n")
        self.assertEqual(RO.read(path), (["Nombre", "Dorsal"], [{"Nombre": "Ana", "Dorsal": "10"}]))
        try:
            import openpyxl
        except ImportError:
            return
        wb = openpyxl.Workbook()
        wb.active.append(["Jugador", "Dorsal"])
        wb.active.append(["Leo", 7])
        x = os.path.join(self.dir, "p.xlsx")
        wb.save(x)
        cols, rows = RO.read(x)
        self.assertEqual(RO.row_values(rows[0], RO.guess_mapping(cols))["number"], "7")


class Almacen(Tmp):
    def test_guardar_copia_para_otro_pc_y_duplicar(self):
        d = self.club()
        SM.add(d, "athletes", name="Ana")
        SS.STORE.save(self.cfg, d)
        self.assertEqual(SS.STORE.list_projects(self.cfg)[0]["athletes"], 1)
        out = SS.export_copy(d, os.path.join(self.dir, "fuera", "club"))
        self.assertTrue(out.endswith(".pfsports") and os.path.isfile(out))
        other = os.path.join(self.dir, "otro_pc")
        imp = SS.STORE.import_file(other, out)
        self.assertEqual((imp["name"], len(imp["athletes"])), ("CD Prueba", 1))
        again = SS.STORE.import_file(self.cfg, out)       # mismo id en la biblioteca: entra con otro, no pisa
        self.assertNotEqual(again["id"], d["id"])
        dup = SS.duplicate(self.cfg, d)
        self.assertEqual((dup["athletes"], dup["log"], len(dup["teams"])), ([], [], 1))


class Vista(Tmp):
    def setUp(self):
        super().setUp()
        import sports.view as V
        self.V = V
        self.msgs = []
        self.v = V.SportsView(self.cfg)
        self.v.qs = QSettings(os.path.join(self.dir, "s.ini"), QSettings.IniFormat)
        self.v._info = self.msgs.append
        self.v._ask = lambda text: True

    def tearDown(self):
        self.v.deleteLater()
        super().tearDown()

    def test_flujo(self):
        v = self.v
        v.create_club("CD Vista", "club", ["futbol"])
        for i in range(v.nav.count()):
            v.nav.setCurrentRow(i)
        v.fields["city"].setText("Sevilla")
        v.fields["city"].editingFinished.emit()
        self.assertEqual(v.doc["city"], "Sevilla")
        SM.add(v.doc, "teams", name="Infantil A", sport="futbol")
        v._changed("Equipo")
        v._refresh_all()
        csv = os.path.join(self.dir, "p.csv")
        with open(csv, "w", encoding="utf-8") as f:
            f.write("Nombre;Apellidos;Dorsal;Equipo;Año\nAna;López;10;Infantil A;2013\nLeo;Ruiz;10;Infantil A;2012\n")
        v._run_import_dialog = lambda dlg: dlg.plan is not None
        v.import_roster(csv)
        self.assertEqual(v.tables["athletes"].t.rowCount(), 2)
        self.assertIn("dorsal 10 repetido", v.p_warn.text())
        self.assertIn("consentimiento pendiente", v.p_warn.text())
        v.undo()
        self.assertEqual(v.doc["athletes"], [])
        v.redo()
        self.assertEqual(len(v.doc["athletes"]), 2)
        # evento y sesión
        e = SM.add(v.doc, "events", rival="CF Rival", teams=[v.doc["teams"][0]["id"]])
        v._changed("Evento")
        v._refresh_all(select={"events": e["id"]})
        folder = os.path.join(self.dir, "sesion")
        os.makedirs(folder)
        v.link_session(folder, who="David")
        self.assertEqual(v.t_sess.rowCount(), 1)
        # caras: encendidas de fábrica, sin pedir nada
        self.assertTrue(v.c_faces.isChecked())
        self.assertTrue(v.doc["privacy"]["face_recognition"])
        # temporada nueva: lo de la anterior no se ve
        SM.add(v.doc, "seasons", name="2027/28")
        v._refresh_all()
        v.season.setCurrentIndex(1)
        self.assertEqual((v.tables["teams"].t.rowCount(), v.tables["events"].t.rowCount()), (0, 0))
        v.save_now()
        self.assertEqual(SS.STORE.load(self.cfg, v.doc["id"])["city"], "Sevilla")


    def test_kit_comun(self):
        v = self.v
        self.assertEqual(v.frame.keys()[0], "panel")
        self.assertFalse(v.frame.is_locked("classify"))
        self.assertFalse(v.frame.is_locked("finder"))
        for k in ("galleries", "sales"):
            self.assertTrue(v.frame.is_locked(k), k)
        self.assertEqual(v.styleSheet(), "")
        self.assertFalse([w for w in v.findChildren(QWidget) if w.objectName().startswith("sp")])
        v.show_section("teams")          # sin club: las páginas están apagadas y se queda en el Panel
        self.assertEqual(v.frame.current(), "panel")
        v.create_club("CD Kit", "club", ["futbol"])
        v.show_section("teams")
        self.assertEqual(v.frame.current(), "teams")


class Registro(unittest.TestCase):
    def test_workspace_funcional(self):
        import workspaces.registry as R
        R.load_builtin()
        ws = R.get("sports")
        st = R.state(ws)
        self.assertEqual((st["status"], st["functional"], st["sellable"]), ("development", True, False))
        self.assertEqual((ws.product, ws.requires, ws.file_ext), ("WS-SPORTS", ("events",), ".pfsports"))
        self.assertEqual(ws.view_class().__name__, "SportsView")


if __name__ == "__main__":
    unittest.main()
