"""CELEBRATION STUDIO, galería para los novios. Drive simulado y fotos sintéticas: nada sale del equipo."""
import io
import json
import os
import unittest

import tests._qt_env  # noqa: F401
from tests.test_celebration import Tmp, fake_session
from tests.test_portrait_delivery import LinkDrive

from PIL import Image
from PySide6.QtCore import QSettings

import celebration.delivery as CD
import celebration.model as CM
import celebration.photos as PH
import celebration.store as CS
import ratings as RT

ANA = "ana@example.com"


class Base(Tmp):
    def setUp(self):
        super().setUp()
        self.drive = LinkDrive()
        d = self.doc = CM.new_project("Boda de prueba", "boda", "2027-06-12")
        self.cer = CM.add(d, "moments", name="Ceremonia", kind="ceremonia", start="12:30", end="13:15")
        self.cock = CM.add(d, "moments", name="Cóctel", kind="coctel", start="14:00")
        names = {"C1.jpg": "12:40", "C2.jpg": "12:50", "C3.jpg": "12:55", "K1.jpg": "14:30"}
        self.folder = fake_session(self.dir, "A", [(n, f"2027-06-12T{h}:00", "SONY", "ILCE-6700")
                                                   for n, h in names.items()])
        for i, n in enumerate(names):
            Image.new("RGB", (900, 600), (60 + 40 * i, 120, 160)).save(os.path.join(self.folder, n))
        CM.link_source(d, self.folder)
        self.photos = PH.collect(d)
        self.k = {p["name"]: p["key"] for p in self.photos}
        CM.set_pick(d, list(self.k.values()), "in")
        CM.set_pick(d, [self.k["C3.jpg"]], "out")
        CM.add(d, "contacts", name="Ana", email=ANA)
        self.before = self._bytes()

    def tearDown(self):
        now = self._bytes()
        self.assertEqual({k: now.get(k) for k in self.before}, self.before)      # originales y Events, intactos
        super().tearDown()

    def _bytes(self):
        out = {}
        for b, _d, fs in os.walk(self.folder):
            for f in fs:
                with open(os.path.join(b, f), "rb") as h:
                    out[os.path.join(b, f)] = h.read()
        return out

    def rows(self):
        return CD.rows(self.doc, self.photos, PH.assign(self.doc, self.photos))

    def person(self, name="Tía Carmen", moment=None, **consent):
        p = CM.add(self.doc, "participants", name=name)
        p["consent"].update(consent)
        if moment:
            moment["people"].append(p["id"])
        return p

    def names(self, rs):
        return [r["name"] for r in rs]

    def shared(self, email="cualquiera@example.com"):
        return {self.drive.files[k]["name"] for k in self.drive.visible_to(email)}


class TestMotor(Base):
    def test_solo_lo_elegido_y_en_el_orden_de_la_historia(self):
        self.assertEqual(self.names(self.rows()), ["C1.jpg", "C2.jpg", "K1.jpg"])
        CM.set_story(self.doc, [self.cock["id"], self.cer["id"]])
        CM.set_story_order(self.doc, "own")
        self.assertEqual(self.names(self.rows()), ["K1.jpg", "C1.jpg", "C2.jpg"])
        self.assertEqual(self.rows()[0]["label"], "01 Cóctel 01 K1")

    def test_no_saber_quien_sale_avisa(self):
        p = CD.plan(self.cfg, self.doc, self.rows())
        self.assertEqual((len(p["ok"]), p["out"], p["doubt"]), (3, [], []))
        self.assertIn("no se sabe quién sale", " ".join(p["notes"]))
        self.person("Luis", self.cer)                                  # pendiente
        self.assertIn("Sin permiso confirmado todavía: Luis", " ".join(CD.plan(self.cfg, self.doc, self.rows())["notes"]))

    def test_un_no_bloquea_hasta_decir_si_sale(self):
        c = self.person(moment=self.cer, image="no")
        p = CD.plan(self.cfg, self.doc, self.rows())
        self.assertEqual(self.names(p["ok"]), ["K1.jpg"])
        self.assertEqual([(w["name"], self.names(r)) for w, r in p["doubt"]], [("Tía Carmen", ["C1.jpg", "C2.jpg"])])
        for way in CD.WAYS:
            with self.assertRaises(CD.NotAllowed):
                CD.publish(self.drive, self.cfg, self.doc, self.rows(), way, [{"id": "a", "name": "a", "email": ANA}])
        self.assertEqual(list(self.drive.files), ["root"])             # ni una carpeta
        CD.answer(self.doc, [self.k["C1.jpg"]], c["id"], True)
        CD.answer(self.doc, [self.k["C2.jpg"]], c["id"], False)
        self.doc = CM.normalize(json.loads(json.dumps(self.doc)))      # se guarda con la celebración
        p = CD.plan(self.cfg, self.doc, self.rows())
        self.assertEqual((self.names(p["ok"]), p["doubt"]), (["C2.jpg", "K1.jpg"], []))
        self.assertIn("Sale Tía Carmen", p["out"][0][1])
        CD.publish(self.drive, self.cfg, self.doc, self.rows())
        self.assertEqual(len(self.shared()), 2)

    def test_solo_entrega_privada(self):
        self.person("Eva", self.cer, image="si", publish="no")
        self.assertEqual(len(CD.plan(self.cfg, self.doc, self.rows(), "link")["doubt"]), 1)
        self.assertEqual(CD.plan(self.cfg, self.doc, self.rows(), "mail")["doubt"], [])

    def test_no_sin_momento_se_dice(self):
        self.person(image="no")
        self.assertIn("no está en ningún momento", " ".join(CD.plan(self.cfg, self.doc, self.rows())["notes"]))

    def test_enlace_respuestas_y_quitar(self):
        from collab.transport import drive_inbox as DI
        out = CD.publish(self.drive, self.cfg, self.doc, self.rows(), title="Vuestras fotos")
        CD.record(self.doc, out["entry"])
        self.assertTrue(out["url"])
        self.assertEqual(len(self.shared()), 3)
        fid = next(k for k, f in self.drive.files.items() if "C1" in f["name"])
        self.assertLessEqual(max(Image.open(io.BytesIO(self.drive.files[fid]["data"])).size), 2048)
        self.drive.say(fid, "Me encanta esta")
        fk = next(k for k, f in self.drive.files.items() if "K1" in f["name"])
        self.drive.say(fk, "¿Puede ser más clara?")
        self.assertEqual(DI.collect(self.drive, self.cfg)["new"], 2)
        sel = dict(self.doc["selection"])
        self.assertEqual(CD.hearts(self.rows()), set())                # solo propuesta
        self.assertEqual(CD.confirm_chosen(self.cfg, self.doc), 1)
        self.assertEqual(CD.hearts(self.rows()), {self.k["C1.jpg"]})
        self.assertTrue(RT.read(os.path.join(self.folder, "C1.jpg"))["client"])
        self.assertEqual(self.doc["selection"], sel)                   # la Selección no cambia sola
        self.assertEqual(len(CD.answers(self.cfg, self.doc)), 1)
        CM.set_pick(self.doc, [self.k["K1.jpg"]], "out")               # lo que ya no va, se saca
        CD.record(self.doc, CD.publish(self.drive, self.cfg, self.doc, self.rows())["entry"])
        self.assertEqual(len(self.shared()), 2)
        self.assertEqual(len(self.doc["galleries"]), 1)
        CD.close(self.cfg, self.drive, CD.shared_now(self.cfg, self.doc)[0])
        self.assertEqual(self.shared(), set())
        self.assertIsNone(CD.shared_now(self.cfg, self.doc))

    def test_por_correo_cierra_el_enlace(self):
        CD.record(self.doc, CD.publish(self.drive, self.cfg, self.doc, self.rows())["entry"])
        who = CD.people_from(f" {ANA.upper()}; {ANA}", self.doc)
        self.assertEqual([(p["name"], p["email"]) for p in who], [("Ana", ANA)])
        out = CD.publish(self.drive, self.cfg, self.doc, self.rows(), "mail", who)
        CD.record(self.doc, out["entry"])
        self.assertEqual(self.shared(), set())                         # el enlace abierto ya no vale
        self.assertEqual(len(self.shared(ANA)), 3)
        self.assertEqual(CD.shared_now(self.cfg, self.doc)[1]["people"], [ANA])
        with self.assertRaises(CD.NotAllowed):
            CD.people_from("ana", self.doc)

    def test_cancelar_no_envia(self):
        with self.assertRaises(CD.NotAllowed):
            CD.publish(self.drive, self.cfg, self.doc, self.rows(), cancel=lambda: True)
        self.assertEqual(list(self.drive.files), ["root"])

    def test_duplicar_no_lleva_nada(self):
        CD.answer(self.doc, [self.k["C1.jpg"]], self.person(image="no")["id"], True)
        CS.save(self.cfg, self.doc)
        self.assertEqual(CS.duplicate(self.cfg, self.doc)["who"], {})


class TestVista(Base):
    def setUp(self):
        super().setUp()
        import celebration.view as V
        self.v = V.CelebrationView(self.cfg)
        self.v.qs = QSettings(os.path.join(self.dir, "c.ini"), QSettings.IniFormat)
        self.msgs, self.asked, self.yes = [], [], True
        self.v._info = self.msgs.append
        self.v._ask = lambda t, *a: self.asked.append(t) or self.yes
        self.g = self.v.gallery
        self.g.sync = self.v.selection.sync = True
        self.g.drive_factory = lambda: self.drive
        self.res = {"name": "Vuestras fotos", "profile": "", "days": 7, "mark_scope": ""}
        self.g.share_dialog = lambda info: self.res
        self.v.resize(1300, 800)

    def tearDown(self):
        self.v.gallery.stop()
        self.v.selection.stop()
        self.v.deleteLater()
        super().tearDown()

    def open(self):
        CS.save(self.cfg, self.doc)
        self.v._set_doc(self.doc)
        self.v.show_section("gallery")
        self.assertEqual(self.v.frame.current(), "gallery")

    def test_revisar_enviar_y_quitar(self):
        c = self.person(moment=self.cer, image="no")
        self.open()
        g = self.g
        self.assertFalse(g.b_send.isEnabled())
        self.assertIn("2 por revisar", g.count.text())
        g.shows[c["id"]].add(self.k["C1.jpg"])
        g.reviewed(c["id"], [self.k["C1.jpg"], self.k["C2.jpg"]])
        self.assertTrue(g.b_send.isEnabled())
        self.assertIn("Sale Tía Carmen", g.out.text())
        self.yes = False
        g.send()
        self.assertIn("Salen 2 fotos con un enlace", self.asked[-1])
        self.assertEqual(list(self.drive.files), ["root"])             # sin el sí, nada
        self.yes = True
        g.send()
        self.assertEqual(len(self.shared()), 2)
        self.assertIn("Galería enviada", self.msgs[-1])
        self.assertIn("Vuestras fotos", g.link.text())
        self.assertIn("hasta el", g.link.text())
        self.assertEqual(CS.load(self.cfg, self.doc["id"])["galleries"][0]["photos"],
                         [self.k["C2.jpg"], self.k["K1.jpg"]])
        g.forget()                                                     # se vuelve a preguntar
        self.assertFalse(g.b_send.isEnabled())
        g.close()
        self.assertEqual(self.shared(), set())
        self.assertIn("Acceso quitado", self.msgs[-1])

    def test_respuestas(self):
        self.open()
        self.g.send()
        fid = next(k for k, f in self.drive.files.items() if "C1" in f["name"])
        self.drive.say(fid, "Me encanta esta")
        self.g.collect()
        self.assertEqual(self.g.ans.count(), 1)
        self.g.accept_all()
        self.assertEqual(self.g.ans.count(), 0)
        self.assertIn("♥ 1 elegida", self.g.a_note.text())

    def test_sin_drive_o_sin_correo_no_sale(self):
        self.open()
        self.g.drive_factory = lambda: None
        self.g.send()
        self.assertIn("Conecta Google Drive", self.msgs[-1])
        self.g.way["mail"].click()
        self.g.mails.setText("")
        self.g.send()
        self.assertIn("correo", self.msgs[-1])

    def test_sin_elegidas(self):
        self.doc["selection"] = {}
        self.open()
        self.assertFalse(self.g.b_send.isEnabled())
        self.assertFalse(self.g.b_sel.isHidden())


if __name__ == "__main__":
    unittest.main()
