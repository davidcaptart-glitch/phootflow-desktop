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
    r = np.random.default_rng(seed).normal(size=v.size).astype(np.float32)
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
        self.was = E.FACES.get("enabled")
        E.enable_faces(True)
        d = self.doc = SM.new_club("Club", today=TODAY)
        d["seasons"][0]["end"] = ""                       # que no caduque con el calendario
        self.team = SM.add(d, "teams", name="Infantil A")
        self.ana = SM.add(d, "athletes", name="Ana", teams=[self.team["id"]])
        self.leo = SM.add(d, "athletes", name="Leo", minor=True, teams=[self.team["id"]])
        SM.grant_faces(d, self.ana["id"], "Ana", "2026-12-01")
        SM.set_face_recognition(d, True)
        self.img = np.zeros((40, 40, 3), np.uint8)

    def tearDown(self):
        E.enable_faces(bool(self.was))
        shutil.rmtree(self.dir, ignore_errors=True)


class Referencias(Base):
    def test_puertas(self):
        d, a, ok = self.doc, self.ana, fake((person(1), 120, 200))
        self.assertIn("autorización", SF.add_reference(self.cfg, d, self.leo["id"], self.img, describer=ok).why)
        SM.update(d, "athletes", self.leo["id"], consent={"faces": True, "by": "Marta"})   # el sí antiguo
        self.assertFalse(SF.add_reference(self.cfg, d, self.leo["id"], self.img, describer=ok).ok)
        E.enable_faces(False)                                                  # interruptor general
        self.assertIn("apagado", SF.add_reference(self.cfg, d, a["id"], self.img, describer=ok).why)
        E.enable_faces(True)
        self.assertTrue(SF.add_reference(self.cfg, d, a["id"], self.img, describer=ok).ok)
        self.assertEqual(SF.ref_count(self.cfg, d, a["id"]), 1)
        self.assertEqual(SF.ref_count(self.cfg, d, self.leo["id"]), 0)       # nada calculado sin permiso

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
        SM.set_face_recognition(d, True)
        SF.add_reference(self.cfg, d, aid, self.img, describer=ok)
        d["seasons"][0]["end"] = "2027-06-30"
        self.assertEqual(SF.sync(self.cfg, d, today=dt.date(2027, 7, 1))["refs"], 1)   # acabó la temporada
        self.assertEqual(SF.ref_count(self.cfg, d, aid), 0)
        d["seasons"][0]["end"] = ""
        SF.add_reference(self.cfg, d, aid, self.img, describer=ok)
        SM.revoke_faces(d, aid)                                              # retirar
        self.assertEqual(SF.sync(self.cfg, d)["refs"], 1)
        self.assertIn("Datos de caras borrados", d["log"][-1]["detail"])

    def test_sin_modelo_y_ruta_con_tildes(self):
        from PIL import Image
        p = os.path.join(self.dir, "foto de Añá.png")
        Image.fromarray(np.full((30, 50, 3), 90, np.uint8)).save(p)
        self.assertEqual(SF._rgb8(p).shape, (30, 50, 3))
        ready = E.FACES.get("ready")
        E.FACES["ready"] = False
        try:
            r = SF.add_reference(self.cfg, self.doc, self.ana["id"], p)
            self.assertEqual(r.ok, False)
            self.assertIn("modelo", r.why)
        finally:
            E.FACES["ready"] = ready


if __name__ == "__main__":
    unittest.main()
