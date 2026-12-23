"""Una foto que se ha dicho que no se queda en no por cualquier camino: Subidos, LIBRARY o la biblioteca de Flow, y en
cada uso de Flow (marco, poner en un marco, maquetar y combinar datos). Motivos: «Solo referencia», alguien sensible
sin permiso en LIBRARY (persona sin consentimiento, deportista menor sin quién firme), un proveedor sin fotos y un
adjunto que es solo referencia. Sin red."""
import tests._qt_env  # noqa: E402,F401

import os
import shutil
import tempfile
import unittest
from unittest import mock

import cv2
import numpy as np
from PySide6.QtWidgets import QApplication

import flow_ai_core as FC
import flow_assets as FA
import graphics_ai_core as GC
from library import catalog as LC
from library import schema as LS
from ai_system import attach as AX

APP = QApplication.instance() or QApplication([])


class Rules(unittest.TestCase):
    def setUp(self):
        self.cfg = tempfile.mkdtemp()
        self.photo = os.path.join(self.cfg, "fotos", "retrato.jpg")
        os.makedirs(os.path.dirname(self.photo))
        cv2.imwrite(self.photo, (np.random.default_rng(1).random((60, 90, 3)) * 255).astype(np.uint8))
        self.cat = LC.Catalog(LC.default_path(self.cfg), LS.Schema(self.cfg), [])
        self.asset = self.cat.add_asset(self.photo)
        self.flow_rec = FA.Library(self.cfg).import_files([self.photo])[0]
        self.ctx = FC.Ctx(cfg_dir=self.cfg)
        self.doc = FC.new_document(self.ctx, preset=FC.FM.PRESET_NAMES[0], brand=False)

    def tearDown(self):
        self.cat.close()
        shutil.rmtree(self.cfg, ignore_errors=True)

    def sensitive(self, type_, consent=""):
        e = self.cat.create_entity(type_, "Alguien", data={"consent_publish": consent} if consent else None)
        self.cat.relate(self.asset["ref"], "depicts", e["ref"])
        return e

    def refused(self, source):
        with self.assertRaises(GC.Refused):
            FC.photo_record(self.ctx, source)

    def test_free_photo_is_fine_both_ways(self):
        self.assertEqual(GC.default_photo(self.ctx, self.asset["id"])[0], self.photo)
        self.assertEqual(FC.photo_record(self.ctx, self.flow_rec["id"])["path"], self.flow_rec["path"])

    def test_person_without_consent(self):
        self.sensitive("person")
        with self.assertRaises(GC.Refused):
            GC.default_photo(self.ctx, self.asset["id"])
        self.refused(self.flow_rec["id"])                    # antes la biblioteca de Flow la dejaba pasar

    def test_person_with_consent(self):
        self.sensitive("person", consent="si")
        self.assertTrue(FC.photo_record(self.ctx, self.flow_rec["id"]))

    def test_minor_athlete_without_signature(self):
        self.sensitive("athlete")
        self.refused(self.flow_rec["id"])

    def test_reference_only_even_from_flows_library(self):
        with mock.patch.object(GC, "is_reference", return_value=True):
            self.refused(self.flow_rec["id"])
        self.cat.close()
        os.remove(LC.default_path(self.cfg))                  # sin LIBRARY: solo la biblioteca de Flow
        with mock.patch.object(GC, "is_reference", return_value=True):
            self.refused(self.flow_rec["id"])
        self.cat = LC.Catalog(LC.default_path(self.cfg), LS.Schema(self.cfg), [])

    def test_provider_without_photos_and_reference_attachment(self):
        self.ctx.photo = AX.no_photos("DeepSeek")
        self.refused(self.flow_rec["id"])

        class Att:
            id, use, kind, local_path = "adj1", "reference", "image", self.photo
        self.ctx.photo = AX.photo_fn(lambda: {"adj1": Att()})
        self.refused("adj1")

    def test_every_flow_use_keeps_the_no(self):
        self.sensitive("person")
        pid = self.flow_rec["id"]
        frame = FC.apply("flow.el.add_frame", self.doc, self.ctx)["id"]
        before = FC.copy.deepcopy(self.doc)
        for tool, kw in (("flow.el.add_frame", {"photo": pid}), ("flow.el.put_photo", {"id": frame, "photo": pid}),
                         ("flow.photos.place", {"photos": pid})):
            with self.assertRaises(GC.Refused, msg=tool):
                FC.apply(tool, self.doc, self.ctx, **kw)
            self.assertEqual(self.doc, before, tool)          # nada ha cambiado
        FC.apply("flow.el.add_frame", self.doc, self.ctx, field="Foto")
        with self.assertRaises(GC.Refused):
            FC.merge(self.doc, self.ctx, f"Foto\n{pid}")


if __name__ == "__main__":
    unittest.main()
