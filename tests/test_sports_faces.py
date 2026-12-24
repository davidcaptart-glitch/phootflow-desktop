"""SPORTS: reconocer deportistas por fotos de referencia (D-312, D-315). Sin caras reales: el describidor se
sustituye por uno que devuelve vectores inventados, y las imágenes son sintéticas."""
import datetime as dt
import json
import os
import shutil
import sys
import tempfile
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import engine as E  # noqa: E402
import sports.assign as SA  # noqa: E402
import sports.faces as SF  # noqa: E402
import sports.model as SM  # noqa: E402
import sports.store as SS  # noqa: E402

TODAY = dt.date(2026, 12, 15)
RNG = np.random.default_rng(7)


def unit(v):
    v = np.asarray(v, np.float32)
    return v / np.linalg.norm(v)


def person(seed: int) -> np.ndarray:
    """Un «quién» inventado: un vector de 128 al azar."""
    return unit(np.random.default_rng(seed).normal(size=128))


def near(v: np.ndarray, sim: float, seed: int = 0) -> np.ndarray:
    """Otro vector con parecido `sim` (coseno) a `v`."""
    r = np.random.default_rng(10_000 + seed).normal(size=v.size).astype(np.float32)   # otra semilla que person()
    r -= r.dot(v) * v
    r = unit(r)
    return unit(sim * v + np.sqrt(max(0.0, 1 - sim * sim)) * r)


def fake(*faces):
    """Describidor de pruebas: devuelve siempre estas caras [(vector, lado, nitidez)]."""
    return lambda img: [SF.Face((10.0 * i, 10.0, side, side), side, blur, emb) for i, (emb, side, blur)
                        in enumerate(faces)]


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.cfg = os.path.join(self.dir, "cfg")
        self.was = dict(E.FACES)
        E.FACES["ready"] = True          # el describidor es de mentira: no se baja nada
        E.enable_faces(True)
        d = self.doc = SM.new_club("Club", today=TODAY)
        d["seasons"][0]["end"] = "2099-08-31"                       # que no caduque con el calendario
        self.team = SM.add(d, "teams", name="Infantil A")
        self.ana = SM.add(d, "athletes", name="Ana", teams=[self.team["id"]])
        self.leo = SM.add(d, "athletes", name="Leo", minor=True, teams=[self.team["id"]])
        self.img = np.zeros((40, 40, 3), np.uint8)

    def tearDown(self):
        E.FACES.clear()
        E.FACES.update(self.was)
        shutil.rmtree(self.dir, ignore_errors=True)


class Referencias(Base):
    def test_puertas(self):
        d, a, ok = self.doc, self.ana, fake((person(1), 120, 200))
        SM.set_no_faces(d, self.leo["id"], True)                              # la única puerta por persona
        self.assertIn("No reconocer", SF.add_reference(self.cfg, d, self.leo["id"], self.img, describer=ok).why)
        self.assertEqual(SF.store_vectors(self.cfg, d, self.leo["id"], [person(2)]), 0)
        E.enable_faces(False)                                                  # interruptor general
        self.assertIn("apagado", SF.add_reference(self.cfg, d, a["id"], self.img, describer=ok).why)
        E.enable_faces(True)
        self.assertTrue(SF.add_reference(self.cfg, d, a["id"], self.img, describer=ok).ok)
        self.assertEqual(SF.ref_count(self.cfg, d, a["id"]), 1)
        self.assertEqual(SF.ref_count(self.cfg, d, self.leo["id"]), 0)
        SM.set_no_faces(d, self.leo["id"], False)                             # menor y sin permiso apuntado: funciona
        self.assertTrue(SF.add_reference(self.cfg, d, self.leo["id"], self.img, describer=ok).ok)

    def test_fotos_que_no_valen(self):
        d, aid = self.doc, self.ana["id"]
        r = SF.add_reference(self.cfg, d, aid, self.img, describer=fake())
        self.assertEqual((r.ok, r.why), (False, "No se ve ninguna cara."))
        two = fake((person(1), 120, 200), (person(2), 130, 200))
        r = SF.add_reference(self.cfg, d, aid, self.img, describer=two)
        self.assertFalse(r.ok)
        self.assertIn("2 caras", r.why)
        self.assertEqual(len(r.faces), 2)
        self.assertTrue(SF.add_reference(self.cfg, d, aid, self.img, pick=1, describer=two).ok)
        self.assertIn("pequeña", SF.add_reference(self.cfg, d, aid, self.img, describer=fake((person(1), 40, 200))).why)
        self.assertIn("borrosa", SF.add_reference(self.cfg, d, aid, self.img, describer=fake((person(1), 120, 5))).why)
        for _ in range(4):
            self.assertTrue(SF.add_reference(self.cfg, d, aid, self.img, describer=fake((person(1), 120, 200))).ok)
        self.assertIn("Ya tiene 5", SF.add_reference(self.cfg, d, aid, self.img,
                                                     describer=fake((person(1), 120, 200))).why)
        self.assertEqual(SF.remove_reference(self.cfg, d, aid, 0), 4)

    def test_cifrado_y_fuera_del_club(self):
        d, aid = self.doc, self.ana["id"]
        v = person(3)
        SF.add_reference(self.cfg, d, aid, self.img, describer=fake((v, 120, 200)))
        path = SF.refs_path(self.cfg, d["id"])
        with open(path, "rb") as fh:
            raw = fh.read()
        self.assertNotIn(SF._enc(v).encode()[:24], raw)                # cifrado: ni el vector ni el id en claro
        self.assertNotIn(aid.encode(), raw)
        SS.STORE.save(self.cfg, d)
        club = os.path.join(SS.STORE.project_dir(self.cfg, d["id"]), SS.STORE.project_file)
        exp = SS.export_copy(d, os.path.join(self.dir, "copia"))
        for p in (club, exp):
            with open(p, encoding="utf-8") as fh:
                txt = fh.read()
            self.assertNotIn(SF._enc(v)[:24], txt)
            self.assertNotIn("emb", json.loads(txt)["athletes"][0])
        self.assertFalse(path.startswith(SS.STORE.project_dir(self.cfg, d["id"])))   # no viaja al duplicar
        dup = SS.duplicate(self.cfg, d)
        self.assertFalse(os.path.exists(SF.refs_path(self.cfg, dup["id"])))
        self.assertNotIn(SF._enc(v)[:24], json.dumps(d["log"]))       # el registro, el hecho; nunca el dato
        SS.delete(self.cfg, d["id"])
        self.assertFalse(os.path.exists(path))                         # borrar el club las borra

    def test_retirar_baja_y_fin_de_temporada(self):
        d, aid = self.doc, self.ana["id"]
        ok = fake((person(1), 120, 200))
        SF.add_reference(self.cfg, d, aid, self.img, describer=ok)
        self.assertEqual(SF.sync(self.cfg, d)["refs"], 0)                    # todo en regla: nada que borrar
        SM.update(d, "athletes", aid, active=False)                          # baja
        self.assertEqual(SF.sync(self.cfg, d)["refs"], 1)
        self.assertFalse(os.path.exists(SF.refs_path(self.cfg, d["id"])))    # sin nadie, ni el archivo
        SM.update(d, "athletes", aid, active=True)
        SF.add_reference(self.cfg, d, aid, self.img, describer=ok)
        d["seasons"][0]["end"] = "2099-06-30"
        rec = SF._read(self.cfg, d["id"])["athletes"][aid]
        late = dict(rec, day="2099-07-02")                                   # guardada con la temporada ya acabada
        self.assertFalse(SF._expired(d, late, dt.date(2099, 8, 1)))          # se siguen repasando sus partidos
        self.assertTrue(SF._expired(d, late, dt.date(2100, 8, 1)))           # pero no más de un año
        self.assertTrue(SF._expired(d, dict(rec, season="otra")))
        self.assertEqual(SF.sync(self.cfg, d, today=dt.date(2099, 7, 1))["refs"], 1)   # acabó la temporada
        self.assertEqual(SF.ref_count(self.cfg, d, aid), 0)
        d["seasons"][0]["end"] = "2099-08-31"
        SF.add_reference(self.cfg, d, aid, self.img, describer=ok)
        SM.set_no_faces(d, aid, True)                                        # no reconocer
        self.assertEqual(SF.sync(self.cfg, d)["refs"], 1)
        self.assertIn("Datos de caras borrados", d["log"][-1]["detail"])

    def test_sin_modelo_y_ruta_con_tildes(self):
        from PIL import Image
        p = os.path.join(self.dir, "foto de Añá.png")
        Image.fromarray(np.full((30, 50, 3), 90, np.uint8)).save(p)
        self.assertEqual(SF._rgb8(p).shape, (30, 50, 3))
        ready = E.FACES.get("ready")
        E.FACES["ready"] = False
        got = []
        setup, E.setup_faces = E.setup_faces, lambda folder, progress=None: got.append(folder)
        try:
            self.assertFalse(SF.ensure(self.cfg))                             # hace falta: se intenta bajar
            self.assertEqual(got, [os.path.join(self.cfg, "modelos")])
            E.enable_faces(False)
            self.assertFalse(SF.ensure(self.cfg))                             # apagado: ni se intenta
            self.assertEqual(len(got), 1)
            E.enable_faces(True)
            r = SF.add_reference(self.cfg, self.doc, self.ana["id"], p)
            self.assertEqual(r.ok, False)
            self.assertIn("modelo", r.why)
        finally:
            E.FACES["ready"], E.setup_faces = ready, setup


# ------------------------------------------------------------------ en los partidos
YELLOW, GREY = (230, 200, 20), (128, 128, 128)


class Partido(Base):
    """Un partido con tres fotos sintéticas; el describidor «ve» una cara distinta según el color de la camiseta."""

    def setUp(self):
        super().setUp()
        from tests.test_sports_classify import RED, BLUE, FakeReader, person_img
        self.RED, self.BLUE, self.reader = RED, BLUE, FakeReader()
        d = self.doc
        SM.update(d, "athletes", self.ana["id"], number="10")
        SM.update(d, "teams", self.team["id"], colors="Rojo")
        self.otro = SM.add(d, "teams", name="Cadete")
        self.leo2 = SM.add(d, "athletes", name="Pau", teams=[self.otro["id"]])   # no juega este partido
        for who, seed in ((self.ana, 1), (self.leo, 2), (self.leo2, 3)):
            r = SF.add_reference(self.cfg, d, who["id"], self.img, describer=fake((person(seed), 120, 200)))
            self.assertTrue(r.ok, r.why)
        self.ev = SM.add(d, "events", teams=[self.team["id"]], rival="CF Rival")
        folder = os.path.join(self.dir, "Partido")
        os.makedirs(folder)
        self.ses = SM.link_session(d, self.ev["id"], folder)
        self.work = os.path.join(folder, "Editadas", ".phootflow")
        os.makedirs(self.work)
        rows = {}
        for name, color in (("a.arw", RED), ("b.arw", BLUE), ("c.arw", YELLOW)):
            prev = os.path.join(self.work, name + ".prev.jpg")
            objs = person_img([color], prev)
            rows[name] = {"sig": "s-" + name, "data": {"objects": objs, "preview_path": prev,
                                                       "when": "2026-12-15T10:00:00",
                                                       # lo que pudiera traer Events: no se usa
                                                       "people": {"v": 1, "b": [[0, 0, 1, 1, 90, 0.9, 99]],
                                                                  "e": SF._enc(person(3))}}}
        with open(os.path.join(self.work, "analisis.json"), "w", encoding="utf-8") as fh:
            json.dump(rows, fh)
        self.seen = []

    def describer(self, img):
        """Camiseta roja: Ana (parecido 0,8). Azul: un desconocido. Amarilla: Pau, que no juega este partido."""
        c = tuple(int(x) for x in (np.asarray(img)[140, 140] * 255).round())
        self.seen.append(c)
        if abs(c[0] - self.RED[0]) < 30 and c[2] < 100:
            return [SF.Face((0, 0, 90, 90), 90, 200, near(person(1), 0.8, 1))]
        if abs(c[2] - self.BLUE[2]) < 30:
            return [SF.Face((0, 0, 90, 90), 90, 200, person(99))]
        return [SF.Face((0, 0, 90, 90), 90, 200, near(person(3), 0.9, 2))]

    def run_classify(self, with_faces=True, reader=None):
        import sports.classify as SCL
        m = SF.matcher(self.cfg, self.doc, self.ev, SCL.event_athletes(self.doc, self.ev), describer=self.describer) \
            if with_faces else None
        SCL.classify_session(self.doc, self.ev, self.ses, reader=reader, faces=m)
        return SA.load(PS_out(self.ses), club=self.doc["id"], event=self.ev["id"])

    def test_propone_solo_a_los_del_partido(self):
        d = self.run_classify()
        self.assertEqual(len(self.seen), 3)                       # se calculan aquí, no de analisis.json
        face = [(a["photo"], a["ref"], a["state"]) for a in d["assign"] if a["source"] == "face"]
        self.assertEqual(face, [("a.arw", self.ana["id"], "suggested")])   # ni el desconocido ni Pau
        a = SA.find(d, "a.arw", "athlete", self.ana["id"])
        self.assertAlmostEqual(a["score"], 0.8, delta=0.02)
        self.assertIn("referencia", a["note"])
        raw = open(SA.path_of(PS_out(self.ses)), encoding="utf-8").read()
        self.assertNotIn(SF._enc(person(99))[:20], raw)          # del desconocido no queda nada
        for row in d["photos"].values():                         # lo medido: personas de YOLOX, sin caras
            self.assertFalse({"faces", "face", "emb", "e"} & set(row))
            self.assertTrue(all(set(p) <= {"box", "score", "kit", "bibs"} for p in row.get("people", [])))
        SA.reject(d, a["id"])                                     # rechazada: no vuelve
        SA.save(PS_out(self.ses), d)
        d = self.run_classify()
        self.assertEqual(SA.find(d, "a.arw", "athlete", self.ana["id"])["state"], "rejected")

    def test_se_combina_con_el_dorsal(self):
        d = self.run_classify(reader=self.reader)
        a = SA.find(d, "a.arw", "athlete", self.ana["id"])
        self.assertEqual(a["source"], "bib")                      # la razón de siempre, y la cara la refuerza
        self.assertAlmostEqual(a["face"], 0.8, delta=0.02)
        self.assertIn("referencia", a["face_note"])
        d = self.run_classify(with_faces=False, reader=self.reader)
        a = SA.find(d, "a.arw", "athlete", self.ana["id"])
        self.assertNotIn("face", a)                               # sin caras: solo el dorsal

    def test_retirar_borra_lo_no_confirmado(self):
        d = self.run_classify(reader=self.reader)
        a = SA.find(d, "a.arw", "athlete", self.ana["id"])
        SA.confirm(d, a["id"])
        SA.save(PS_out(self.ses), d)
        SM.set_no_faces(self.doc, self.ana["id"], True)
        SF.sync(self.cfg, self.doc)
        d = SA.load(PS_out(self.ses), club=self.doc["id"], event=self.ev["id"])
        self.assertEqual(SA.find(d, "a.arw", "athlete", self.ana["id"])["state"], "confirmed")   # a mano: se queda
        self.assertEqual(SF.ref_count(self.cfg, self.doc, self.ana["id"]), 0)
        self.assertIsNone(SF.matcher(self.cfg, self.doc, self.ev, [self.ana], describer=self.describer))

    def test_apagar_borra_las_sugerencias(self):
        self.run_classify()
        SM.set_face_recognition(self.doc, False)
        self.assertIsNone(SF.matcher(self.cfg, self.doc, self.ev, [self.ana]))
        n = SF.sync(self.cfg, self.doc)
        self.assertEqual(n["suggestions"], 1)
        self.assertFalse(os.path.exists(SF.refs_path(self.cfg, self.doc["id"])))
        d = SA.load(PS_out(self.ses), club=self.doc["id"], event=self.ev["id"])
        self.assertFalse([a for a in d["assign"] if a["source"] == "face"])

    def test_hermanos(self):
        """Si una cara se parece casi igual a dos, se proponen los dos y se dice."""
        m = SF.Matcher({"ana": person(1)[None], "eva": near(person(1), 0.97, 5)[None]}, {"ana": "Ana", "eva": "Eva"},
                       describer=lambda img: [SF.Face((0, 0, 90, 90), 90, 200, near(person(1), 0.85, 6))])
        d = SA.empty("c", "e")
        self.assertEqual(m.suggest(d, "x.arw", self.img), {("athlete", "ana"), ("athlete", "eva")})
        self.assertTrue(all("casi igual" in a["note"] for a in d["assign"]))
        self.assertIn("Eva", SA.find(d, "x.arw", "athlete", "ana")["note"])


def PS_out(session):
    from workspaces import photo_sessions as PS
    return PS.out_dir(session)


if __name__ == "__main__":
    unittest.main()
