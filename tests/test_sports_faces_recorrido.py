"""SPORTS: el recorrido entero de las caras en la ventana, con caras sintéticas (D-345): permiso, referencia, agrupar,
poner nombre, proponer en otro partido, retirar y **mirar en el disco** que no queda nada. Vectores inventados e
imágenes de colores: ninguna cara real."""
import base64
import json
import os
import re
import shutil
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import tests._qt_env  # noqa: E402,F401
from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import sports.assign as SA  # noqa: E402
import sports.classify as SCL  # noqa: E402
import sports.faces as SF  # noqa: E402
import sports.groups as SG  # noqa: E402
import sports.model as SM  # noqa: E402
import sports.store as SS  # noqa: E402
from storage.secrets import SecretFile  # noqa: E402
from tests.test_sports_faces import PS_out, near, person  # noqa: E402
from tests.test_sports_groups import Agrupar  # noqa: E402

APP = QApplication.instance() or QApplication([])


class Recorrido(Agrupar):
    # lo heredado ya se prueba en test_sports_groups
    test_agrupar_y_nombrar = test_nombre_nuevo_y_unir = test_interruptor_general_y_caducidad = None

    def setUp(self):
        super().setUp()
        import sports.view as V
        SM.revoke_faces(self.doc, self.ana["id"])               # se empieza sin ningún permiso
        self.ana["face_auth"] = SM._face_auth({})
        SM.set_face_recognition(self.doc, False)
        self.ev2 = SM.add(self.doc, "events", teams=[self.team["id"]], rival="Otro")
        folder = os.path.join(self.dir, "Partido 2")
        shutil.copytree(os.path.join(self.dir, "Partido"), folder)
        with open(os.path.join(folder, "Editadas", ".phootflow", "analisis.json"), encoding="utf-8") as fh:
            rows = json.load(fh)
        for r in rows.values():
            r["data"]["preview_path"] = os.path.join(folder, "Editadas", ".phootflow",
                                                     os.path.basename(r["data"]["preview_path"]))
        with open(os.path.join(folder, "Editadas", ".phootflow", "analisis.json"), "w", encoding="utf-8") as fh:
            json.dump(rows, fh)
        self.ses2 = SM.link_session(self.doc, self.ev2["id"], folder)
        SS.STORE.save(self.cfg, self.doc)
        self.v = V.SportsView(self.cfg)
        self.v.qs = QSettings(os.path.join(self.dir, "s.ini"), QSettings.IniFormat)
        self.msgs = []
        self.v._info, self.v._ask = self.msgs.append, (lambda t: True)
        self.v.face_notice = lambda grouping=False: True
        self.v.open_club(self.doc["id"])
        self.doc = self.v.doc
        self.ana = SM.item(self.doc, "athletes", self.ana["id"])
        self.ev, self.ev2 = (SM.item(self.doc, "events", e["id"]) for e in (self.ev, self.ev2))
        self.made: list = []                                    # todos los vectores que se calculan en la prueba
        self.real, SF.describe = SF.describe, self.seen

    def tearDown(self):
        SF.describe = self.real
        self.v.save_timer.stop()
        self.v.deleteLater()
        super().tearDown()

    def seen(self, img):
        out = self.describer(img)
        self.made += [np.array(f.emb, np.float32) for f in out]
        return out

    def disk(self) -> dict:
        """Todo lo que hay en el disco (carpeta de datos y fotos), con lo cifrado ya descifrado."""
        out = {}
        for root, _d, files in os.walk(self.dir):
            for f in files:
                p = os.path.join(root, f)
                with open(p, "rb") as fh:
                    out[p] = fh.read()
                if f.endswith(".bin"):
                    out[p + " (descifrado)"] = json.dumps(SecretFile(p, SF.ENTROPY).read()).encode()
        return out

    def with_vectors(self) -> list:
        """Archivos donde aparece alguno de los vectores calculados, tal cual o escritos en base64."""
        keys = [k for v in self.made for k in (v.tobytes()[:32], base64.b64encode(v.tobytes())[:32])]
        return sorted(p for p, b in self.disk().items() if any(k in b for k in keys))

    def classify2(self) -> dict:
        m = SF.matcher(self.cfg, self.doc, self.ev2, SCL.event_athletes(self.doc, self.ev2), describer=self.seen)
        SCL.classify_session(self.doc, self.ev2, self.ses2, faces=m)
        return SA.load(PS_out(self.ses2), club=self.doc["id"], event=self.ev2["id"])

    def grant_and_reference(self):
        import sports.faces_ui as FUI
        dlg = FUI.PermitDialog(self.v, self.doc, self.ana)
        dlg.e_by.setText("Ana")
        dlg.c_paper.setChecked(True)
        dlg.save()
        self.v.c_faces.setChecked(True)
        self.assertTrue(self.doc["privacy"]["face_recognition"])
        refs = FUI.RefsDialog(self.v, self.ana)

        def ref(_img):
            v = near(person(1), 0.95, 77)
            self.made.append(np.array(v, np.float32))
            return [SF.Face((0, 0, 100, 100), 100, 200, v)]
        self.assertTrue(refs.add_photos(["ana.jpg"], describer=ref)[0].ok)

    def test_recorrido(self):
        v, d, aid = self.v, self.doc, self.ana["id"]
        # permiso y referencia
        self.grant_and_reference()
        self.assertEqual(SF.ref_count(self.cfg, d, aid), 1)
        # agrupar el primer partido y decir quién es
        v.open_groups()
        v.groups.c_event.setCurrentIndex(v.groups.c_event.findData(self.ev["id"]))
        v.groups.build(wait=True)
        gp = v.groups
        pid = next(iter(gp.props))
        self.assertEqual(gp.props[pid][0]["id"], aid)              # «¿Es Ana?»: solo propuesta
        d1 = SA.load(PS_out(self.ses), club=d["id"], event=self.ev["id"])
        self.assertFalse(SA.photos_of(d1, "athlete", aid))
        gp.name(pid, aid)
        d1 = SA.load(PS_out(self.ses), club=d["id"], event=self.ev["id"])
        self.assertEqual(len(SA.photos_of(d1, "athlete", aid)), 3)
        self.assertGreater(SF.ref_count(self.cfg, d, aid), 1)
        # en otro partido se la propone: una se confirma, otra se rechaza y otra se queda sin decidir
        d2 = self.classify2()
        sug = [a for a in d2["assign"] if a["ref"] == aid]
        self.assertEqual([(a["source"], a["state"]) for a in sug], [("face", "suggested")] * 3)
        SA.confirm(d2, sug[0]["id"])
        SA.reject(d2, sug[1]["id"])
        SA.save(PS_out(self.ses2), d2)
        # el grupo que falta por nombrar sigue abierto: ahí también hay caras
        self.assertTrue(os.path.exists(SG.temp_path(self.cfg, d["id"], self.ev["id"])))
        self.assertTrue(self.with_vectors())                       # la búsqueda encuentra lo que hay
        self.assertTrue(all("caras" in p for p in self.with_vectors()))   # y solo cifrado, en su carpeta
        # retirar el permiso
        self.assertTrue(v.permit(self.ana))
        self.assertEqual(self.with_vectors(), [])                  # ni un vector en todo el disco
        self.assertEqual(os.listdir(os.path.join(self.cfg, "sports", "caras")), [])
        self.assertEqual(SF.leftovers(self.cfg, d, aid), [])
        self.assertIsNone(gp.g)
        self.assertEqual(self.msgs, [])
        d2 = SA.load(PS_out(self.ses2), club=d["id"], event=self.ev2["id"])
        rows = {a["photo"]: a for a in d2["assign"] if a["ref"] == aid}
        self.assertEqual({(a["state"], a["source"], a["note"]) for a in rows.values()},
                         {("confirmed", "manual", ""), ("rejected", "manual", "")})   # lo decidido, sin su parecido
        raw = open_text(SA.path_of(PS_out(self.ses2)))
        self.assertNotIn('"face"', raw)
        self.assertNotIn("referencia", raw)
        # y ya no se la busca, ni al deshacer ni al volver a abrir
        for _ in range(20):
            v.undo()
        self.assertFalse(SM.face_auth_ok(self.v.doc, SM.item(self.v.doc, "athletes", aid))[0]
                         if SM.item(self.v.doc, "athletes", aid) else False)
        self.assertFalse(self.v.doc["privacy"]["face_recognition"])
        self.assertTrue(any("retirada" in x["detail"] for x in self.v.doc["log"]))
        v.save_now()
        v.open_club(d["id"])
        self.assertIsNone(SF.matcher(self.cfg, v.doc, self.ev2, v.doc["athletes"], describer=self.seen))
        self.assertEqual(self.with_vectors(), [])

    def test_cambiar_el_texto_borra_lo_firmado_con_el_de_antes(self):
        self.grant_and_reference()
        self.v.set_face_text("Lo que dice nuestro club.")
        self.assertEqual(self.with_vectors(), [])
        self.assertIn("otro texto", SM.face_auth_ok(self.doc, self.ana)[1])
        d = SM.normalize(json.loads(json.dumps(self.doc)))          # se guarda con el club
        self.assertEqual(SM.face_text(d)["terms"], ["Lo que dice nuestro club."])
        self.assertEqual(SM.signed(d, SM.item(d, "athletes", self.ana["id"]))["terms"], list(SM.FACE_TERMS))
        self.assertEqual(SM.set_face_text(d, "Otro."), 0)
        self.assertEqual(SM.face_text(d)["version"], "club-2")
        SM.set_face_text(d, None)
        self.assertEqual(SM.face_text(d)["sha"], SM.text_sha(SM.FACE_TERMS))

    def test_apagar_y_acabar_la_temporada(self):
        self.grant_and_reference()
        self.v.c_faces.setChecked(False)
        self.assertEqual(self.with_vectors(), [])
        self.v.c_faces.setChecked(True)
        self.grant_and_reference()
        self.assertTrue(self.with_vectors())
        self.doc["seasons"][0]["end"] = "2026-12-20"                # acabó; y se abre SPORTS, no ese club
        SS.STORE.save(self.cfg, self.doc)
        self.assertEqual(SS.expire_faces(self.cfg), 1)
        self.assertEqual(self.with_vectors(), [])
        self.assertIn("Datos de caras borrados", SS.STORE.load(self.cfg, self.doc["id"])["log"][-1]["detail"])

    def test_carpeta_desconectada_se_dice(self):
        self.grant_and_reference()
        self.classify2()
        away = self.ses2["folder"] + "-fuera"
        os.rename(self.ses2["folder"], away)                        # el disco externo no está
        self.v.permit(self.ana)
        self.assertTrue(any("no están conectadas" in m for m in self.msgs))
        os.rename(away, self.ses2["folder"])
        self.v.open_club(self.doc["id"])                            # vuelve: al abrir el club se borra
        self.assertEqual(SF.leftovers(self.cfg, self.v.doc, self.ana["id"]), [])

    def test_borrar_el_club(self):
        self.grant_and_reference()
        self.classify2()
        self.v.delete_club()
        self.assertEqual(self.with_vectors(), [])
        self.assertNotIn('"source": "face"', open_text(SA.path_of(PS_out(self.ses2))))

    def test_nunca_se_dice_que_lo_ha_revisado_un_abogado(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        for f in sorted(os.listdir(os.path.join(root, "sports"))):
            if f.endswith(".py"):
                txt = open_text(os.path.join(root, "sports", f))
                self.assertIsNone(re.search(r"abogad|revisi[oó]n legal|BORRADOR|borrador-1", txt), f)


def open_text(p: str) -> str:
    with open(p, encoding="utf-8") as fh:
        return fh.read()


class Hoja(unittest.TestCase):
    def test_texto_largo_sigue_en_otra_hoja(self):
        import tempfile

        import sports.face_form as FF
        d = SM.new_club("CD Firma")
        a = SM.add(d, "athletes", name="Hugo", minor=True)
        SM.set_face_text(d, "\n".join(f"Punto {i} del texto de nuestro club, con una frase bastante larga para que ocupe "
                                      "más de una línea en la hoja." for i in range(45)))
        p = os.path.join(tempfile.mkdtemp(), "permiso.pdf")
        FF.export(d, [a], p)
        with open(p, "rb") as fh:
            data = fh.read()
        self.assertGreaterEqual(len(re.findall(rb"/Type\s*/Page\b", data)), 2)


if __name__ == "__main__":
    unittest.main()
