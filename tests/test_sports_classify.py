"""SPORTS STUDIO fase 3: asignaciones, color de equipación, dorsales (con un lector falso), disciplina y secuencias.
Sin fotos reales: imágenes sintéticas con «personas» de camiseta roja o azul y un análisis de Events escrito aquí."""
import datetime as dt
import json
import os
import shutil
import tempfile
import unittest
import unittest.mock

import cv2
import numpy as np

import ai_core.ocr as OCR
import sports.assign as SA
import sports.bibs as SB
import sports.classify as SCL
import sports.kits as SK
import sports.model as SM

TODAY = dt.date(2026, 12, 15)
RED, BLUE = (200, 16, 46), (31, 79, 180)


def person_img(colors, path):
    """Imagen 600×400 con una persona por color: caja (x0, y0, x1, y1) y torso del color."""
    img = np.full((400, 600, 3), (60, 140, 60), np.uint8)       # césped
    objs = []
    for i, c in enumerate(colors):
        x0, x1 = 60 + i * 260, 220 + i * 260
        y0, y1 = 40, 380
        img[y0:y1, x0:x1] = (40, 40, 40)                         # pantalón y piernas
        img[y0 + 60:y0 + 200, x0:x1] = c                         # camiseta
        img[y0:y0 + 50, x0 + 50:x1 - 50] = (220, 180, 150)       # cabeza
        objs.append(["persona", 0.9, x0 / 600, y0 / 400, x1 / 600, y1 / 400])
    cv2.imencode(".jpg", cv2.cvtColor(img, cv2.COLOR_RGB2BGR))[1].tofile(path)
    return objs


class FakeReader:
    id, name, local = "falso", "Falso", True

    def available(self):
        return True, ""

    def read(self, rgb):
        r, g, b = rgb[rgb.shape[0] // 3, rgb.shape[1] // 2]
        return [("10", 0.9, (0, 0, 1, 1))] if r > b else [("7", 0.4, (0, 0, 1, 1))]


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.folder = os.path.join(self.dir, "Partido")
        os.makedirs(self.folder)
        d = SM.new_club("CD Prueba", sports=["futbol"], today=TODAY)
        self.inf = SM.add(d, "teams", name="Infantil A", sport="futbol", colors="Rojo y negro")
        self.ana = SM.add(d, "athletes", name="Ana", number="10", teams=[self.inf["id"]])
        self.bea = SM.add(d, "athletes", name="Bea", number="7", teams=[self.inf["id"]])
        self.ev = SM.add(d, "events", teams=[self.inf["id"]], rival="CF Rival", rival_colors="azul", sport="futbol")
        self.ses = SM.link_session(d, self.ev["id"], self.folder)
        self.doc = d
        self.work = os.path.join(self.folder, "Editadas", ".phootflow")
        os.makedirs(self.work)

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def analysis(self, photos):
        """photos = [(nombre, colores, segundos)] → analisis.json como el de Events."""
        rows = {}
        t0 = dt.datetime(2026, 12, 15, 10, 0, 0)
        for name, colors, sec in photos:
            prev = os.path.join(self.work, name + ".prev.jpg")
            objs = person_img(colors, prev)
            rows[name] = {"sig": "s-" + name, "data": {"objects": objs, "preview_path": prev,
                                                       "when": (t0 + dt.timedelta(seconds=sec)).isoformat()}}
        with open(os.path.join(self.work, "analisis.json"), "w", encoding="utf-8") as fh:
            json.dump(rows, fh)


class Asignaciones(Base):
    def test_nada_se_confirma_solo_y_lo_rechazado_no_vuelve(self):
        d = SA.empty("c", "e")
        a = SA.suggest(d, "f1.arw", "athlete", "x", "bib", 0.6)
        self.assertEqual(a["state"], "suggested")
        SA.suggest(d, "f1.arw", "athlete", "x", "bib", 0.9)
        self.assertEqual(len(d["assign"]), 1)
        self.assertAlmostEqual(d["assign"][0]["score"], 0.9)
        SA.reject(d, a["id"])
        self.assertIsNone(SA.suggest(d, "f1.arw", "athlete", "x", "bib", 0.99))
        self.assertEqual(SA.get(d, a["id"])["state"], "rejected")
        m = SA.set_manual(d, "f2.arw", "team", "t1")
        self.assertEqual((m["state"], m["source"]), ("confirmed", "manual"))
        self.assertIsNone(SA.suggest(d, "f2.arw", "team", "t1", "kit", 0.2))
        self.assertEqual(SA.photos_of(d, "team", "t1"), ["f2.arw"])
        with self.assertRaises(ValueError):
            SA.suggest(d, "f3.arw", "team", "t1", "manual", 1.0)
        SA.reopen(d, m["id"])
        self.assertIsNone(SA.get(d, m["id"]))

    def test_otro_club_no_se_mezcla(self):
        out = os.path.dirname(self.work)
        d = SA.load(out, club="c1", event="e1")
        SA.set_manual(d, "f.arw", "team", "t")
        SA.save(out, d)
        self.assertEqual(len(SA.load(out, club="c1", event="e1")["assign"]), 1)
        self.assertEqual(SA.load(out, club="c2", event="e1")["assign"], [])
        self.assertEqual(SA.load(out, club="c1", event="e9")["assign"], [])


class Equipacion(unittest.TestCase):
    def test_colores_del_texto(self):
        self.assertEqual(len(SK.parse_colors("Azulgrana")), 2)
        self.assertEqual(len(SK.parse_colors("azul marino y blanco")), 2)
        self.assertEqual(len(SK.parse_colors("rojiblancos")), 0)          # plural raro: no adivina
        self.assertEqual(len(SK.parse_colors("rojiblanco")), 2)
        self.assertEqual(len(SK.parse_colors("#112233")), 1)
        self.assertEqual(SK.parse_colors(""), [])

    def test_mismo_color_no_sugiere(self):
        c = [(SK.hex_to_lab("#F2F2F2"), 1.0)]
        self.assertEqual(SK.match(c, {"a": SK.parse_colors("blanco"), "b": SK.parse_colors("blanco")})[0], "")
        self.assertEqual(SK.match(c, {"a": SK.parse_colors("blanco"), "b": SK.parse_colors("negro")})[0], "a")
        self.assertEqual(SK.match(c, {"a": SK.parse_colors("verde")})[0], "")


class Clasificar(Base):
    def test_equipo_dorsal_y_secuencias(self):
        self.analysis([("a.arw", [RED, BLUE], 0), ("b.arw", [RED], 0.5), ("c.arw", [BLUE], 1.0),
                       ("d.arw", [BLUE], 30)])
        r = SCL.classify_session(self.doc, self.ev, self.ses, reader=FakeReader())
        self.assertEqual(r["measured"], 4)
        d = SA.load(os.path.dirname(self.work), self.doc["id"], self.ev["id"])
        self.assertTrue(all(a["state"] == "suggested" for a in d["assign"]))
        refs = lambda name: {(a["kind"], a["ref"]) for a in SA.for_photo(d, name)}
        self.assertEqual(refs("a.arw"), {("team", self.inf["id"]), ("team", SA.RIVAL), ("athlete", self.ana["id"])})
        self.assertEqual(refs("c.arw"), {("team", SA.RIVAL)})               # dorsal del rival: de nadie del club
        self.assertEqual(r["sequences"], 1)
        self.assertEqual(d["photos"]["a.arw"]["seq"], 1)
        self.assertEqual(d["photos"]["d.arw"]["seq"], 0)
        self.assertEqual(SCL.event_summary(self.doc, self.ev)["suggested"], len(d["assign"]))
        self.assertTrue(next(p for p in SM.pipeline(self.doc) if p["key"] == "classify")["state"] == "done")

    def test_reclasificar_respeta_decisiones(self):
        self.analysis([("a.arw", [RED], 0), ("b.arw", [BLUE], 10)])
        SCL.classify_session(self.doc, self.ev, self.ses)
        out = os.path.dirname(self.work)
        d = SA.load(out, self.doc["id"], self.ev["id"])
        a = SA.find(d, "a.arw", "team", self.inf["id"])
        SA.reject(d, a["id"])
        SA.set_manual(d, "b.arw", "athlete", self.bea["id"])
        SA.save(out, d)
        r = SCL.classify_session(self.doc, self.ev, self.ses, force=True)
        d = SA.load(out, self.doc["id"], self.ev["id"])
        self.assertEqual(SA.find(d, "a.arw", "team", self.inf["id"])["state"], "rejected")
        self.assertEqual(SA.find(d, "b.arw", "athlete", self.bea["id"])["state"], "confirmed")
        self.assertEqual(r["teams"], {SA.RIVAL: 1})
        # sin cambios en el análisis no se vuelve a medir
        self.assertEqual(SCL.classify_session(self.doc, self.ev, self.ses)["measured"], 0)

    def test_descartadas_y_sin_colores(self):
        self.analysis([("a.arw", [RED], 0), ("b.arw", [RED], 10)])
        with open(os.path.join(self.work, "revision.json"), "w", encoding="utf-8") as fh:
            json.dump({"_meta": {}, "b.arw": {"keep": False, "reviewed": True}}, fh)
        self.ev["rival_colors"] = ""
        r = SCL.classify_session(self.doc, self.ev, self.ses)
        self.assertEqual((r["photos"], r["skipped"]), (1, 1))
        self.assertEqual(r["missing_colors"], ["CF Rival"])

    def test_disciplina_con_ia_falsa(self):
        class AI:
            def scores(self, rgb):
                return {"futbol": 0.2, "baloncesto": 0.8}
        self.analysis([("a.arw", [RED], 0)])
        r = SCL.classify_session(self.doc, self.ev, self.ses, ai=AI())
        self.assertEqual(r["other_sport"], ["a.arw"])

    def test_textos_de_disciplinas_incluidos(self):
        self.assertTrue(SCL.disciplines_available())
        with open(os.path.splitext(SCL.DISC_EMB)[0] + ".json", encoding="utf-8") as fh:
            keys = json.load(fh)["keys"]
        self.assertEqual(np.load(SCL.DISC_EMB).shape, (len(keys), 512))
        import sports.catalog as SC
        self.assertTrue(set(keys) <= set(SC.disciplines()))


class Lector(unittest.TestCase):
    def test_solo_locales(self):
        class Remote:
            id, name, local = "nube", "Nube", False
        with self.assertRaises(ValueError):
            OCR.register(Remote())
        self.assertIsNone(OCR.reader())
        OCR.register(FakeReader())
        try:
            self.assertIsNotNone(OCR.reader())
        finally:
            OCR.unregister("falso")

    def test_candidatos_por_equipo(self):
        ath = [{"id": "1", "number": "10", "teams": ["a"], "active": True},
               {"id": "2", "number": "010", "teams": ["b"], "active": True},
               {"id": "3", "number": "10", "teams": ["a"], "active": False}]
        self.assertEqual([a["id"] for a in SB.candidates(ath, "10")], ["1", "2"])
        self.assertEqual([a["id"] for a in SB.candidates(ath, "10", "b")], ["2"])


if __name__ == "__main__":
    unittest.main()


class VistaClasificar(Base):
    def test_pagina(self):
        import tests._qt_env  # noqa: E402,F401  (offscreen + fuentes de Windows)
        from PySide6.QtCore import QSettings
        from PySide6.QtWidgets import QApplication
        QApplication.instance() or QApplication([])
        import sports.view as V
        cfg = os.path.join(self.dir, "cfg")
        v = V.SportsView(cfg)
        try:
            v.qs = QSettings(os.path.join(self.dir, "s.ini"), QSettings.IniFormat)
            msgs = []
            v._info, v._ask = msgs.append, (lambda t: True)
            doc = v.create_club("CD Vista", "club", ["futbol"])
            t = SM.add(doc, "teams", name="Infantil A", sport="futbol", colors="rojo")
            SM.add(doc, "athletes", name="Ana", number="10", teams=[t["id"]])
            e = SM.add(doc, "events", teams=[t["id"]], rival="CF Rival", rival_colors="azul")
            SM.link_session(doc, e["id"], self.folder)
            self.analysis([("a.arw", [RED], 0), ("b.arw", [BLUE], 10)])
            v._refresh_all()
            v.show_section("classify")
            with unittest.mock.patch("ai_core.ocr.ppocr.install") as get:       # pulsar el botón pregunta antes de bajar nada
                asked, v._ask = [], lambda t: asked.append(t)
                v.b_ocr.setEnabled(True)
                v.b_ocr.click()
                self.assertEqual((len(asked), get.called), (1, False))
                v._ask = lambda t: True
            self.assertEqual(v.frame.current(), "classify")
            self.assertEqual(v.c_event.currentData(), e["id"])
            v.classify_event(wait=True)
            self.assertEqual(v.t_cls.rowCount(), 2)
            self.assertEqual(SM.pipeline(doc)[7]["state"], "done")
            v._refresh_side()                           # panel del espacio: partido, lo elegido y los equipos
            facts = {k: x.text() for k, x in v.props.facts.items()}
            self.assertEqual((facts["event"], facts["hint"], facts["state"]),
                             (SM.event_title(doc, e), "", "2 por confirmar"))
            v.t_cls.selectRow(0)
            v._refresh_side()
            self.assertIn("Equipo", v.props.facts["hint"].text())
            self.assertEqual(v.props.facts["state"].text(), "Por confirmar")
            self.assertEqual(v.side_teams.count(), 1)
            v._team_athletes(v.side_teams.item(0).data(0x0100))
            self.assertEqual((v.frame.current(), v.f_team.currentData()), ("athletes", t["id"]))
            v._refresh_side()
            self.assertIn("Pedir los consentimientos", v.props.b_next.text())
            v.props._run_next()
            self.assertEqual(v.frame.current(), "privacy")
            v.show_section("classify")
            v.t_cls.selectRow(0)
            states = lambda: SA.counts(SA.load(os.path.dirname(self.work), doc["id"], e["id"]))      # noqa: E731
            B = v.cls_btns
            self.assertTrue(B["confirm"].isEnabled() and B["reject"].isEnabled() and B["manual"].isEnabled())
            B["confirm"].click()                                        # los botones, no sus funciones
            self.assertEqual(states()["confirmed"], 1)
            v.f_state.setCurrentIndex(v.f_state.findData(""))
            v.f_state.activated.emit(v.f_state.currentIndex())
            v.t_cls.selectRow(next(i for i, (_, _, a) in enumerate(v._cls_view) if a["state"] == "confirmed"))
            B["reopen"].click()
            self.assertEqual(states()["suggested"], 2)
            for _s, _d, a in v._cls_view:
                a["score"] = .95
            v._cls_buttons()
            self.assertTrue(B["high"].isEnabled())
            B["high"].click()
            self.assertEqual(states()["confirmed"], 2)
            v.t_cls.selectAll()
            B["reopen"].click()
            v.t_cls.selectRow(0)
            with unittest.mock.patch.object(V.QInputDialog, "getItem", lambda *a: ("", False)) as _:
                B["manual"].click()                                     # cancelar no asigna nada
            self.assertEqual(states()["suggested"], 2)
            v.f_state.setCurrentIndex(v.f_state.findData("suggested"))
            v.f_state.activated.emit(v.f_state.currentIndex())
            v.t_cls.selectRow(0)
            B["reject"].click()
            self.assertEqual(states()["rejected"], 1)
            v.f_state.setCurrentIndex(v.f_state.findData(""))
            self.assertEqual(v.t_cls.rowCount(), 2)
            row = next(i for i, (_, _, a) in enumerate(v._cls_view) if a["state"] == "suggested")
            v.t_cls.selectRow(row)
            self.assertTrue(v.assign_manual(("athlete", doc["athletes"][0]["id"])))
            d = SA.load(os.path.dirname(self.work), doc["id"], e["id"])
            self.assertEqual(SA.counts(d), {"suggested": 1, "confirmed": 1, "rejected": 1})
            self.assertEqual(sum(1 for x in doc["log"] if x["action"] == "clasificar"), 7)
            v.undo()                                    # deshacer en el club no toca sports.json
            self.assertEqual(SA.counts(SA.load(os.path.dirname(self.work), doc["id"], e["id"]))["confirmed"], 1)
        finally:
            v.shutdown()
            v.deleteLater()


class Buscador(Base):
    def test_fotos_de_un_deportista_y_copia(self):
        import sports.finder as F
        self.analysis([("a.arw", [RED], 0), ("b.arw", [RED], 10)])
        SCL.classify_session(self.doc, self.ev, self.ses, reader=FakeReader())
        hits = F.find(self.doc, athlete=self.ana["id"])
        self.assertEqual([(h.photo, h.state) for h in hits], [("a.arw", "suggested"), ("b.arw", "suggested")])
        self.assertEqual(F.decide(self.doc, hits[0], "confirmed", athlete=self.ana["id"]), 1)
        F.decide(self.doc, hits[1], "rejected", athlete=self.ana["id"])
        hits = F.find(self.doc, athlete=self.ana["id"], with_team=True)
        self.assertEqual([h.photo for h in hits], ["a.arw"])
        entrega = os.path.join(self.folder, "Editadas", "Entrega", "Color")
        os.makedirs(entrega)
        with open(os.path.join(entrega, "a.jpg"), "wb") as fh:
            fh.write(b"jpg")
        dest = os.path.join(self.dir, "Salida")
        with self.assertRaises(ValueError):                    # sin permiso de imagen
            F.export_athlete(self.doc, self.ana["id"], hits, dest)
        self.ana["consent"]["image"] = "si"
        rep = F.export_athlete(self.doc, self.ana["id"], hits, dest)
        self.assertEqual((rep["copied"], rep["missing"]), (1, 0))
        self.assertTrue(os.path.isfile(os.path.join(entrega, "a.jpg")))   # nunca mueve
        self.assertEqual(F.export_athlete(self.doc, self.ana["id"], hits, dest)["same"], 1)

    def test_dos_camaras_mismo_nombre(self):
        """DSC0001.ARW y DSC0001.NEF son dos fotos: la entrega de cada una es la suya (7ae8462), no la otra."""
        import sports.finder as F
        self.analysis([("DSC0001.ARW", [RED], 0), ("DSC0001.NEF", [RED], 10)])
        path = os.path.join(self.work, "analisis.json")
        with open(path, encoding="utf-8") as fh:
            rows = json.load(fh)
        rows["DSC0001.ARW"]["data"]["name"] = "DSC0001_ARW"
        rows["DSC0001.NEF"]["data"]["name"] = "DSC0001_NEF"
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(rows, fh)
        SCL.classify_session(self.doc, self.ev, self.ses, reader=FakeReader())
        hits = F.find(self.doc, athlete=self.ana["id"])
        self.assertEqual(len(hits), 2)
        entrega = os.path.join(self.folder, "Editadas", "Entrega", "Color")
        os.makedirs(entrega)
        for n in ("DSC0001_ARW", "DSC0001_NEF", "DSC0001"):
            with open(os.path.join(entrega, n + ".jpg"), "wb") as fh:
                fh.write(n.encode())
        got = {h.photo: [os.path.basename(p) for p, _bw in F.delivery_files(h)] for h in hits}
        self.assertEqual(got, {"DSC0001.ARW": ["DSC0001_ARW.jpg"], "DSC0001.NEF": ["DSC0001_NEF.jpg"]})
        for h in hits:
            F.decide(self.doc, h, "confirmed", athlete=self.ana["id"])
        hits = F.find(self.doc, athlete=self.ana["id"])
        self.ana["consent"]["image"] = "si"
        rep = F.export_athlete(self.doc, self.ana["id"], hits, os.path.join(self.dir, "Salida"))
        self.assertEqual((rep["copied"], rep["missing"]), (2, 0))

    def test_plan_de_copia_carpetas_y_agrupar(self):
        import sports.catalog as SCAT
        import sports.finder as F
        SM.update(self.doc, "teams", self.inf["id"], category=next(iter(SCAT.categories())))
        cat = SCAT.categories()[self.inf["category"]] if self.inf["category"] else ""
        self.analysis([("a.arw", [RED], 0), ("b.arw", [RED], 10)])
        SCL.classify_session(self.doc, self.ev, self.ses, reader=FakeReader())
        hits = F.find(self.doc, athlete=self.ana["id"])
        F.decide(self.doc, hits[0], "confirmed", athlete=self.ana["id"])
        F.decide(self.doc, hits[1], "confirmed", athlete=self.ana["id"])
        hits = F.find(self.doc, athlete=self.ana["id"])
        entrega = os.path.join(self.folder, "Editadas", "Entrega", "Color")
        os.makedirs(entrega)
        with open(os.path.join(entrega, "a.jpg"), "wb") as fh:
            fh.write(b"jpg")
        dest = os.path.join(self.dir, "Salida")
        plan = F.export_plan(self.doc, self.ana["id"], hits, dest, parts=("club", "category", "athlete", "event"))
        self.assertEqual([h.photo for h in plan["missing"]], ["b.arw"])          # sin exportar en Events
        rel = os.path.relpath(plan["jobs"][0][1], dest).split(os.sep)
        self.assertEqual(rel[:3], ["CD Prueba", cat, "Ana"])
        self.assertEqual(plan["folder"], os.path.join(dest, "CD Prueba"))
        self.assertFalse(os.path.exists(dest))                                    # el plan no copia nada
        self.assertEqual([k for k, _ in F.group_hits(self.doc, self.ana, hits, "category")], [cat])
        self.assertEqual([k for k, _ in F.group_hits(self.doc, self.ana, hits, "team")], ["Infantil A"])
        self.ana["consent"]["image"] = "si"
        rep = F.export_athlete(self.doc, self.ana["id"], hits, dest, parts=("athlete",))
        self.assertEqual((rep["copied"], rep["missing_names"]), (1, ["b.arw"]))
        self.assertTrue(os.path.isfile(os.path.join(dest, "Ana", "a.jpg")))
        self.assertIn("Puede", F.consent_phrase(dict(self.ana, consent=dict(self.ana["consent"], publish="si"))))
