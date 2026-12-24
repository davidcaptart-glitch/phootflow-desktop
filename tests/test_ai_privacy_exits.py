"""Nada de lo que un espacio ha dicho que no sale hacia un proveedor de IA (D-165), por ningún camino: un adjunto del
disco, de LIBRARY o de Referencias, una foto puesta en un diseño de Graphics o Flow (de LIBRARY, de su biblioteca, de
una hoja al combinar o de un adjunto) y lo que ve el modelo al revisar. La regla es la común de compartir
(`collab.transport.module_share.LeaveCheck`, con lo que saben los espacios); un espacio que no se puede leer no se da
por permitido. Fotos sintéticas y proveedor falso: ninguna llamada real."""
import tests._qt_env  # noqa: E402,F401

import io
import json
import os
import shutil
import unittest

from PIL import Image
from PySide6.QtWidgets import QApplication

import ai_attachments as AA
import graphics_ai_core as GC
from ai_system import attach as AT
from ai_system import providers as PV
from collab.transport import module_share as MS
from tests import test_space_privacy as SP

APP = QApplication.instance() or QApplication([])
RED = (230, 20, 20)


def _celebration(self):
    """El mismo montaje que `test_space_privacy.Celebration.setUp` (sin su `super()`)."""
    import celebration.model as CM
    import celebration.store as CS
    self.CM, self.CS = CM, CS
    d = self.doc = CM.new_project("Boda", "boda", "2027-06-12")
    self.cer = CM.add(d, "moments", name="Ceremonia", kind="ceremonia", start="12:30", end="13:15")
    CM.add(d, "moments", name="Cóctel", kind="coctel", start="14:00")
    self.folder = SP.fake_session(self.tmp, "A", [("C1.jpg", "2027-06-12T12:40:00", "SONY", "X"),
                                                  ("C2.jpg", "2027-06-12T12:50:00", "SONY", "X"),
                                                  ("K1.jpg", "2027-06-12T14:30:00", "SONY", "X")])
    self.c1, self.c2, self.k1 = (SP._photo(os.path.join(self.folder, n), i * 20)
                                 for i, n in enumerate(("C1.jpg", "C2.jpg", "K1.jpg")))
    CM.link_source(d, self.folder)
    self.key = {os.path.basename(x): f"{d['sources'][0]['id']}/{os.path.basename(x)}"
                for x in (self.c1, self.c2, self.k1)}


class Base(SP.Base):
    """Una boda de CELEBRATION en la que «Tía Carmen» dijo que no y sale en C1 (C2: no se ha dicho; K1: no está)."""
    say_no = SP.Celebration.say_no

    def setUp(self):
        SP.Base.setUp(self)
        _celebration(self)

    def blocked(self, att):
        self.assertFalse(att.can_send, att.why)
        self.assertIsNone(att.payload)
        self.assertEqual(att.faces, [])
        self.assertIsNone(AT.gate(att))                               # la puerta de envío tampoco deja nada
        self.assertEqual(AT.parts([att])[0], [])

    def library_id(self, path):
        from library import catalog as C
        cat = C.Catalog.for_cfg(self.cfg, with_adapters=False)
        try:
            return cat.add_asset(path)["id"]
        finally:
            cat.close()

    def break_space(self):
        self.CS.STORE.save(self.cfg, self.doc)
        path = os.path.join(self.CS.STORE.root(self.cfg), "proyectos", self.doc["id"], self.CS.STORE.project_file)
        with open(path, "w", encoding="utf-8") as f:
            f.write("{ roto")


class Attachments(Base):
    def test_from_the_disk(self):
        self.say_no()
        self.blocked(AA.read(self.c1, self.cfg))
        self.blocked(AA.read(self.c2, self.cfg))                      # no se ha dicho si sale: tampoco
        k1 = AA.read(self.k1, self.cfg)
        self.assertNotIn("Tía Carmen", k1.why)
        self.assertEqual(MS.leave_block(self.cfg, self.k1), "")

    def test_several_at_once_read_the_spaces_once(self):
        self.say_no()
        a, k = AA.read_many([self.c1, self.k1], self.cfg)
        self.blocked(a)
        self.assertIn("Tía Carmen", a.why)
        self.assertNotIn("Tía Carmen", k.why)

    def test_from_library(self):
        aid = self.library_id(self.c1)
        self.say_no()
        att = AA.read("library:" + aid, self.cfg)
        self.blocked(att)
        self.assertIn("Tía Carmen", att.why)

    def test_from_references(self):
        from references import model as RM
        board = RM.Board.open(None, self.cfg)
        it = board.add_file(self.c1)
        board.save()
        self.assertTrue(AA.read("ref:::" + it["id"], self.cfg).ok)      # se lee: no es un error lo que la frena
        self.say_no()
        att = AA.read("ref:::" + it["id"], self.cfg)
        self.blocked(att)
        self.assertIn("Tía Carmen", att.why)

    def test_a_text_or_a_document_with_a_no_does_not_leave_either(self):
        from library import catalog as C
        txt = os.path.join(self.tmp, "lista.txt")
        with open(txt, "w", encoding="utf-8") as f:
            f.write("Mesa 3: los primos")
        cat = C.Catalog.for_cfg(self.cfg, with_adapters=False)
        try:
            a = cat.add_asset(txt)
            cat.update_asset(a["id"], perms={"share": False})
        finally:
            cat.close()
        att = AA.read(txt, self.cfg)
        self.blocked(att)
        self.assertIn("no compartirse", att.why)

    def test_an_unreadable_space_lets_nothing_out(self):
        self.break_space()
        att = AA.read(self.k1, self.cfg)
        self.blocked(att)
        self.assertIn("espacio", att.why)


class Designs(Base):
    def test_graphics_photo_from_library(self):
        aid = self.library_id(self.c1)
        ctx = GC.Ctx(cfg_dir=self.cfg)
        self.assertEqual(GC.default_photo(ctx, aid)[1], aid)          # antes del «no», se puede
        self.say_no()
        with self.assertRaises(GC.Refused) as cm:
            GC.default_photo(ctx, aid)
        self.assertIn("Tía Carmen", str(cm.exception))
        d = GC.new_design(ctx, size="Póster A3", name="Cartel")
        with self.assertRaises(GC.Refused):
            GC.apply("graphics.el.add_photo", d, ctx, source=aid)
        self.assertFalse([e for e in d["pages"][0]["elements"] if e.get("type") == "image" and e.get("path")])

    def test_an_attachment_read_before_the_no_is_refused_when_placed(self):
        att = AA.read(self.c1, self.cfg, use=AA.DESIGN)
        self.assertEqual(att.use, AA.DESIGN)
        self.say_no()                                                 # dicho después de adjuntarla
        fn = AT.photo_fn(lambda: {"adj1": att})
        with self.assertRaises(GC.Refused):
            fn(GC.Ctx(cfg_dir=self.cfg), "adj1")

    def test_flow_from_its_library_and_from_a_sheet(self):
        import flow_ai_core as FC
        import flow_assets as FA
        lib = FA.Library(self.cfg)
        rec = lib.import_files([self.c1])[0]
        self.say_no()
        ctx = FC.Ctx(cfg_dir=self.cfg)
        with self.assertRaises(GC.Refused):
            FC.photo_record(ctx, rec["id"])
        with self.assertRaises(GC.Refused):
            FC._photos(ctx, [rec["id"]])

    def test_an_unreadable_space_places_nothing(self):
        aid = self.library_id(self.k1)
        self.break_space()
        with self.assertRaises(GC.Refused) as cm:
            GC.default_photo(GC.Ctx(cfg_dir=self.cfg), aid)
        self.assertIn("espacio", str(cm.exception))


class WhatTheModelSees(Base):
    """El encargo de verdad con un proveedor falso: el modelo intenta poner la foto del «no» (por LIBRARY y como
    adjunto) y mira la página. Ninguna petición lleva esa foto: ni el adjunto, ni la página (fotos en gris)."""

    def setUp(self):
        super().setUp()
        from tests import test_ai_errand as TE
        TE.setUpModule()
        self.addCleanup(TE.tearDownModule)
        Image.new("RGB", (640, 480), RED).save(self.k1)               # la que sí sale: roja y sin nadie
        Image.new("RGB", (640, 480), RED).save(self.c1)               # la del «no»: igual de roja, para buscarla

    def test_no_request_carries_the_photo(self):
        from ai_system import budget as BU
        from ai_system import entry as EN
        from ai_system import keys as KY
        from ai_system import order_service as OS
        from tests import test_ai_errand as TE
        from tests.test_ai_order_service import Settings, poster_script, wait
        import ai_order as AO
        if not KY.available():
            self.skipTest("sin DPAPI")
        aid = self.library_id(self.c1)
        self.say_no()
        os.environ[EN.TRIAL_ENV] = "1"
        self.addCleanup(os.environ.pop, EN.TRIAL_ENV, None)
        KY.Keys(self.cfg).set("anthropic", "sk-ant-PRUEBA-NO-ES-UNA-CLAVE-123456")
        BU.Budget(self.cfg).set_limits(1.0, 10.0)
        atts = AA.read_many([self.c1], self.cfg, use=[AA.DESIGN])
        script = poster_script()
        script[3].calls += [TE.call("graphics__el__add_photo", source=aid),
                            TE.call("graphics__el__add_photo", source="adj1"),
                            TE.call("look")]
        prov = PV.FakeProvider(script)
        svc = OS.Service(self.cfg, Settings({EN.TRIAL_KEY: True}), provider_fn=lambda s, c: prov,
                         battery_ok=lambda m: True)
        o = svc.start("Un cartel para la boda", atts)
        self.assertTrue(wait(o, AO.ASKING), o.state.problem)
        o.send("answer", values={"hour": "23:00"})
        self.assertTrue(wait(o, AO.CHOOSING), o.state.problem)
        o.send("choose", idea=o.state.ideas[0].id)
        self.assertTrue(wait(o, AO.DONE, 30), (o.state.phase, o.state.problem))
        images, results = [], []
        for req in prov.requests:
            for m in req.messages:
                for p in m.parts:
                    if isinstance(p, PV.Image):
                        images.append(p.png)
                    if isinstance(p, PV.Result):
                        results.append(p)
                        if p.image is not None:
                            images.append(p.image.png)
        refused = [r.text for r in results if r.is_error]
        self.assertGreaterEqual(sum("no se puede poner" in t for t in refused), 2, refused)
        self.assertTrue(images)                                       # miró la página
        for png in images:
            with Image.open(io.BytesIO(png)) as im:
                px = im.convert("RGB").getcolors(1 << 20) or []
            self.assertFalse([c for n, c in px if c[0] > 200 and c[1] < 60 and c[2] < 60 and n > 50],
                             "una imagen enviada lleva la foto roja")
        sent = json.dumps([[getattr(p, "text", "") for p in m.parts] for q in prov.requests for m in q.messages],
                          ensure_ascii=False)
        self.assertNotIn("C1.jpg", sent)


if __name__ == "__main__":
    unittest.main()
