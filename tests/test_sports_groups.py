"""SPORTS: agrupar por caras las fotos de un partido y poner nombre (D-316). Sin caras reales: describidor falso
con vectores inventados según el color de la camiseta de imágenes sintéticas."""
import json
import os
import sys
import time
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import engine as E  # noqa: E402
import sports.assign as SA  # noqa: E402
import sports.faces as SF  # noqa: E402
import sports.groups as SG  # noqa: E402
import sports.model as SM  # noqa: E402
from tests.test_sports_faces import Base, near, person, PS_out  # noqa: E402


class Agrupar(Base):
    def setUp(self):
        super().setUp()
        from tests.test_sports_classify import RED, BLUE, person_img
        self.RED, self.BLUE = RED, BLUE
        d = self.doc
        self.ev = SM.add(d, "events", teams=[self.team["id"]], rival="CF Rival")
        folder = os.path.join(self.dir, "Partido")
        os.makedirs(folder)
        self.ses = SM.link_session(d, self.ev["id"], folder)
        work = os.path.join(folder, "Editadas", ".phootflow")
        os.makedirs(work)
        rows = {}
        for i, color in enumerate((RED, RED, RED, BLUE, BLUE)):          # 3 de una persona, 2 de otra
            name = f"f{i}.arw"
            prev = os.path.join(work, name + ".prev.jpg")
            rows[name] = {"sig": "s", "data": {"objects": person_img([color], prev), "preview_path": prev,
                                                "when": "2026-12-15T10:00:00"}}
        with open(os.path.join(work, "analisis.json"), "w", encoding="utf-8") as fh:
            json.dump(rows, fh)
        self.analisis = os.path.join(work, "analisis.json")
        with open(self.analisis, "rb") as fh:
            self.before = fh.read()
        self.n = 0

    def describer(self, img):
        self.n += 1
        c = (np.asarray(img)[140, 140] * 255).round()
        who = 1 if c[0] > c[2] else 2
        return [SF.Face((60.0, 40.0, 100.0, 100.0), 100, 200, near(person(who), 0.85, self.n))]

    def test_agrupar_y_nombrar(self):
        d = self.doc
        g = SG.build(self.cfg, d, self.ev, describer=self.describer)
        self.assertEqual(sorted(len(g.photos(p)) for p in g.groups()), [2, 3])
        with open(self.analisis, "rb") as fh:
            self.assertEqual(fh.read(), self.before)                  # nada en analisis.json
        path = SG.temp_path(self.cfg, d["id"], self.ev["id"])
        with open(path, "rb") as fh:
            self.assertNotIn(b"f0.arw", fh.read())                    # temporal cifrado
        g = SG.load(self.cfg, d["id"], self.ev["id"])                 # y se vuelve a abrir igual
        big = max(g.groups(), key=lambda p: len(g.photos(p)))
        small = next(p for p in g.groups() if p != big)
        # pista: el dorsal ya propone a Ana en una de las fotos del grupo
        dd = SA.load(PS_out(self.ses), club=d["id"], event=self.ev["id"])
        SA.suggest(dd, g.photos(big)[0][1], "athlete", self.ana["id"], "bib", 0.6, "Dorsal 10")
        SA.save(PS_out(self.ses), dd)
        self.assertEqual(SG.hints(d, self.ev, g, big)[0][0]["id"], self.ana["id"])
        g.not_this(big, self.leo["id"])
        r = SG.name_group(self.cfg, d, self.ev, g, big, athlete_id=self.ana["id"])
        self.assertEqual((r["photos"], r["refs"]), (3, 3))            # Ana tiene permiso: sus caras, de referencia
        dd = SA.load(PS_out(self.ses), club=d["id"], event=self.ev["id"])
        got = {a["photo"]: (a["state"], a["source"]) for a in dd["assign"] if a["ref"] == self.ana["id"]}
        self.assertEqual(set(got.values()), {("confirmed", "manual")})   # lo ha dicho él: confirmadas
        self.assertEqual(len(got), 3)
        # Leo no tiene permiso: el nombre vale para sus fotos y no se guarda ninguna cara
        r = SG.name_group(self.cfg, d, self.ev, g, small, athlete_id=self.leo["id"])
        self.assertEqual((r["photos"], r["refs"]), (2, 0))
        self.assertIn("No se guarda", r["why_no_refs"])
        self.assertEqual(SF.ref_count(self.cfg, d, self.leo["id"]), 0)
        self.assertEqual(g.people.faces, {})                           # nombrados: fuera del temporal
        SG.finish(self.cfg, d["id"], self.ev["id"])
        self.assertFalse(os.path.exists(path))
        self.assertNotIn(SF._enc(person(1))[:20], json.dumps(d["log"]))

    def test_nombre_nuevo_y_unir(self):
        d = self.doc
        g = SG.build(self.cfg, d, self.ev, describer=self.describer)
        a, b = g.groups()
        g.merge(a, b)
        self.assertEqual(len(g.groups()), 1)
        k = g.faces(a)[0]
        g.remove_face(k)
        self.assertEqual(len(g.photos(a)), 4)
        r = SG.name_group(self.cfg, d, self.ev, g, a, new_name="Nora")
        self.assertEqual((r["athlete"]["name"], r["athlete"]["teams"]), ("Nora", [self.team["id"]]))
        self.assertEqual(r["refs"], 0)                                 # nueva: sin autorización
        with self.assertRaises(ValueError):
            SG.name_group(self.cfg, d, self.ev, g, a)

    def test_interruptor_general_y_caducidad(self):
        E.enable_faces(False)
        with self.assertRaises(PermissionError):
            SG.build(self.cfg, self.doc, self.ev, describer=self.describer)
        self.assertEqual(self.n, 0)                                    # ni una cara mirada
        E.enable_faces(True)
        g = SG.build(self.cfg, self.doc, self.ev, describer=self.describer)
        self.assertIsNone(SG.load(self.cfg, self.doc["id"], self.ev["id"], now=g.created + 8 * 86400))
        self.assertFalse(os.path.exists(SG.temp_path(self.cfg, self.doc["id"], self.ev["id"])))
        SG.build(self.cfg, self.doc, self.ev, describer=self.describer)
        p = SG.temp_path(self.cfg, self.doc["id"], self.ev["id"])
        old = time.time() - 8 * 86400
        os.utime(p, (old, old))
        self.assertEqual(SG.sweep(self.cfg), 1)


if __name__ == "__main__":
    unittest.main()


class Pantallas(Agrupar):
    def test_proponer_solo_con_todo_encendido_y_terminar(self):
        d = self.doc
        g = SG.build(self.cfg, d, self.ev, describer=self.describer)
        self.assertEqual(SG.propose_names(self.cfg, d, self.ev, g), {})      # sin referencias: nada
        SF.store_vectors(self.cfg, d, self.ana["id"], [person(1)])
        SM.set_face_recognition(d, True)
        SF.store_vectors(self.cfg, d, self.ana["id"], [person(1)])
        prop = SG.propose_names(self.cfg, d, self.ev, g)
        self.assertEqual([a["id"] for a, _s, _w in prop.values()], [self.ana["id"]])
        pid = next(iter(prop))
        dd = SA.load(PS_out(self.ses), club=d["id"], event=self.ev["id"])
        self.assertFalse([a for a in dd["assign"] if a["state"] == "confirmed"])   # propuesta, nunca confirmada
        g.not_this(pid, self.ana["id"])
        self.assertEqual(SG.propose_names(self.cfg, d, self.ev, g), {})      # «No» no vuelve
        other = next(p for p in g.groups() if p != pid)
        SG.not_in_club(self.cfg, g, other)
        self.assertNotIn(other, g.groups())
        E.enable_faces(False)
        self.assertEqual(SG.propose_names(self.cfg, d, self.ev, g), {})      # general apagado: nada
        E.enable_faces(True)
        self.assertEqual(SG.sweep(self.cfg, everything=True), 1)             # reabrir tras cerrar a medias
        self.assertIsNone(SG.load(self.cfg, d["id"], self.ev["id"]))


class Permiso(unittest.TestCase):
    def test_quien_firma_y_lo_firmado(self):
        import datetime as dt
        d = SM.new_club("CD Firma", sports=["futbol"], today=dt.date(2026, 12, 1))
        nino = SM.add(d, "athletes", name="Hugo Prieto", minor=True)
        a = SM.item(d, "athletes", nino["id"])
        self.assertTrue(any("menor" in p for p in SM.grant_problems(d, a, "Hugo Prieto", "2026-12-23", "self")))
        self.assertTrue(any("Falta qué es" in p for p in SM.grant_problems(d, a, "Marta Prieto", "2026-12-23")))
        self.assertTrue(any("papel" in p for p in SM.grant_problems(d, a, "Marta Prieto", "2026-12-23", "mother",
                                                                    paper=False)))
        with self.assertRaises(ValueError):
            SM.grant_faces(d, a["id"], "Marta Prieto", "2026-12-23")
        SM.grant_faces(d, a["id"], "Marta Prieto", "2026-12-23", relation="mother")
        s = SM.signed(d, a)
        self.assertEqual((s["by"], s["relation"], s["text"], s["paper"]), ("Marta Prieto", "Su madre",
                                                                           SM.FACE_TEXT, True))
        self.assertEqual(s["terms"], list(SM.FACE_TERMS))
        self.assertNotIn("Marta", json.dumps([x for x in d["log"] if "papel" in json.dumps(x)]))

    def test_imprimir_para_firmar(self):
        import tempfile
        import tests._qt_env  # noqa: F401
        from PySide6.QtGui import QGuiApplication
        QGuiApplication.instance() or QGuiApplication([])
        import sports.face_form as FF
        d = SM.new_club("CD Firma", sports=["futbol"])
        a = SM.add(d, "athletes", name="Hugo", minor=True)
        p = os.path.join(tempfile.mkdtemp(), "permiso.pdf")
        FF.export(d, [a, SM.add(d, "athletes", name="Irene")], p)
        with open(p, "rb") as fh:
            data = fh.read()
        self.assertTrue(data.startswith(b"%PDF"))
        self.assertEqual(data.count(b"/Type /Page\n") + data.count(b"/Type/Page\n")
                         + data.count(b"/Type /Page "), 2)
