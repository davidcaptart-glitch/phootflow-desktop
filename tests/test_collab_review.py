"""COLLABORATION C4: revisión y aprobación por versión (collab/review.py). Sin red ni fotos reales."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from collab import review as RV  # noqa: E402
from collab.model import CollabError  # noqa: E402


def _w(path, data: bytes):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)
    return path


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = os.path.join(self.tmp.name, "cfg")
        self.a = _w(os.path.join(self.tmp.name, "Entrega", "a.jpg"), b"a1")
        self.b = _w(os.path.join(self.tmp.name, "Entrega", "b.jpg"), b"b1")
        self.rv = RV.Reviews.for_cfg(self.cfg)

    def tearDown(self):
        self.rv.close()
        self.tmp.cleanup()

    def new(self, mode="any", approvers=("Ana",), **kw):
        r = self.rv.create("Boda · entrega", [{"path": self.a}, {"path": self.b}], approvers=approvers,
                           reviewers=("Luis",), mode=mode, **kw)
        self.rv.submit(r["id"])
        keys = [it["key"] for it in self.rv.items(r["id"])]
        return r["id"], keys


class ReviewTest(Base):
    def test_draft_needs_approvers_and_items(self):
        r = self.rv.create("Sin nadie", [{"path": self.a}])
        self.assertEqual(self.rv.state(r["id"]), RV.DRAFT)
        with self.assertRaises(CollabError):
            self.rv.submit(r["id"])
        with self.assertRaises(CollabError):
            self.rv.decide(r["id"], self.rv.items(r["id"])[0]["key"], RV.OWNER, "approved")

    def test_any_mode_and_states(self):
        rid, (ka, kb) = self.new()
        self.assertEqual(self.rv.state(rid), RV.READY)
        self.rv.comment(rid, "Luis", "Me gusta la luz", key=ka)
        self.assertEqual(self.rv.state(rid), RV.IN_REVIEW)
        self.rv.decide(rid, ka, "Ana", "approved")
        self.rv.decide(rid, kb, "Ana", "approved")
        self.assertEqual(self.rv.state(rid), RV.APPROVED)

    def test_reviewer_cannot_approve_and_strangers_cannot_decide(self):
        rid, (ka, _) = self.new()
        with self.assertRaises(CollabError):
            self.rv.decide(rid, ka, "Luis", "approved")
        with self.assertRaises(CollabError):
            self.rv.decide(rid, ka, "Pepe", "changes")
        self.rv.decide(rid, ka, "Luis", "changes", "más clara")         # revisa: puede pedir cambios
        self.assertEqual(self.rv.items(rid)[0]["status"], RV.CHANGES)

    def test_all_mode_with_two_approvers(self):
        rid, (ka, kb) = self.new(mode="all", approvers=("Ana", "Bea"))
        for k in (ka, kb):
            self.rv.decide(rid, k, "Ana", "approved")
        self.assertEqual(self.rv.state(rid), RV.IN_REVIEW)              # falta Bea
        self.assertEqual(self.rv.items(rid)[0]["approved_by"], ["Ana"])
        for k in (ka, kb):
            self.rv.decide(rid, k, "Bea", "approved")
        self.assertEqual(self.rv.state(rid), RV.APPROVED)

    def test_quorum_and_changes_win(self):
        rid, (ka, kb) = self.new(mode="quorum", quorum=2, approvers=("Ana", "Bea", "Cris"))
        self.rv.decide(rid, ka, "Ana", "approved")
        self.rv.decide(rid, ka, "Bea", "approved")
        self.assertEqual(self.rv.items(rid)[0]["status"], RV.APPROVED)
        self.rv.decide(rid, ka, "Cris", "changes", "quita la farola")
        self.assertEqual(self.rv.items(rid)[0]["status"], RV.CHANGES)    # cambios de cualquiera gana
        self.rv.decide(rid, ka, "Cris", "approved")                      # cuenta su última decisión
        self.assertEqual(self.rv.items(rid)[0]["status"], RV.APPROVED)

    def test_new_version_keeps_old_approval_and_opens_new_round(self):
        rid, (ka, kb) = self.new()
        self.rv.decide(rid, ka, "Ana", "approved")
        old = self.rv.items(rid)[0]["version"]
        _w(self.a, b"a2 reexportada")
        self.assertEqual(self.rv.refresh(rid), [ka])
        it = self.rv.items(rid)[0]
        self.assertEqual((it["status"], it["round"]), (RV.READY, 2))
        hist = self.rv.history(rid, ka)
        self.assertEqual([(d["version"], d["decision"]) for d in hist], [(old, "approved")])
        self.assertNotEqual(it["version"], old)

    def test_drive_decision_is_unverified_and_once(self):
        rid, (ka, _) = self.new()
        d = self.rv.decide(rid, ka, "Ana", "approved", transport="drive", external_id="c1")
        self.assertEqual(d["verified"], 0)
        self.assertEqual(self.rv.decide(rid, ka, "Ana", "approved", transport="drive", external_id="c1"), {})
        self.assertEqual(self.rv.items(rid)[0]["unverified"], ["Ana"])

    def test_finalize_locks_versions_and_reflects_in_library(self):
        from library import catalog as LC
        from storage import registry as R
        rid, (ka, kb) = self.new()
        with self.assertRaises(CollabError):
            self.rv.finalize(rid)                                         # sin aprobar
        for k in (ka, kb):
            self.rv.decide(rid, k, RV.OWNER, "approved")
        reg = R.Registry.for_cfg(self.cfg)
        cat = LC.Catalog.for_cfg(self.cfg, with_adapters=False)
        try:
            cat.add_asset(self.a)
            out = self.rv.finalize(rid, registry=reg, catalog=cat)
            self.assertEqual((out["locked"], out["library"], out["problems"]), (2, 1, []))
            fid = reg.by_path(self.a)["id"]
            v = reg.version(fid, self.rv.items(rid)[0]["version"])
            self.assertEqual((v["role"], bool(v["locked"])), ("final", True))
            self.assertEqual(cat.asset(LC.asset_id(self.a))["status"], "approved")
        finally:
            reg.close()
            cat.close()
        self.assertEqual(self.rv.state(rid), RV.FINAL)
        with self.assertRaises(CollabError):
            self.rv.decide(rid, ka, RV.OWNER, "changes")                 # cerrada
        _w(self.a, b"otra")
        self.assertEqual(self.rv.refresh(rid), [])                       # una final no se mueve
        self.rv.archive(rid)
        self.assertEqual(self.rv.state(rid), RV.ARCHIVED)

    def test_finalize_refuses_if_file_changed_after_approval(self):
        rid, (ka, kb) = self.new()
        for k in (ka, kb):
            self.rv.decide(rid, k, "Ana", "approved")
        _w(self.b, b"cambiada")
        with self.assertRaises(CollabError):
            self.rv.finalize(rid)
        self.assertEqual(self.rv.items(rid)[1]["status"], RV.READY)

    def test_reject_and_reopen_with_new_version(self):
        rid, (ka, _) = self.new()
        self.rv.reject(rid, note="no es lo pedido")
        self.assertEqual(self.rv.state(rid), RV.REJECTED)
        _w(self.a, b"nueva")
        self.rv.refresh(rid)
        self.assertEqual(self.rv.state(rid), RV.READY)

    def test_threads_mentions_resolve_and_old_version(self):
        rid, (ka, _) = self.new()
        c = self.rv.comment(rid, "Luis", "@Ana ¿te vale así?", key=ka)
        self.assertEqual(c["mentions"], ["Ana"])
        self.rv.comment(rid, "Ana", "Sí", parent=c["id"])
        self.rv.comment(rid, "Ana", "Todo bien en general")
        th = self.rv.comments(rid, ka)
        self.assertEqual((len(th), [r["body"] for r in th[0]["replies"]]), (1, ["Sí"]))
        self.assertEqual([m["id"] for m in self.rv.mentions_of("Ana")], [c["id"]])
        self.rv.resolve(c["id"])
        self.assertEqual(self.rv.mentions_of("Ana"), [])
        self.rv.resolve(c["id"], reopen=True)
        self.assertEqual(len(self.rv.mentions_of("Ana")), 1)
        _w(self.a, b"v2")
        self.rv.refresh(rid)
        self.assertTrue(self.rv.comments(rid, ka)[0]["old"])            # se queda en su versión
        self.assertEqual(len(self.rv.comments(rid, "")), 1)
        self.assertIsNotNone(self.rv.comment(rid, "Ana", "x", key=ka, external_id="e1"))
        self.assertIsNone(self.rv.comment(rid, "Ana", "x", key=ka, external_id="e1"))      # de Drive, una vez

    def test_report_and_activity(self):
        rid, (ka, kb) = self.new()
        self.rv.decide(rid, ka, "Ana", "changes", "más luz")
        rep = self.rv.report(rid)
        self.assertEqual((rep["status"], len(rep["items"]), rep["items"][0]["history"][0]["note"]),
                         (RV.CHANGES, 2, "más luz"))
        acts = [a["action"] for a in self.rv.st.activity()]
        for a in ("review.create", "review.submit", "review.decide"):
            self.assertIn(a, acts)


class FlowTest(Base):
    def share(self):
        import flow_share as FS
        doc = {"name": "Álbum", "shares": []}
        s = FS.new_share(doc, "review", "Revisión")
        s["items"] = [{"key": "p1", "name": "001 Portada.jpg", "page": 1, "file_id": "f1", "sig": "s1"},
                      {"key": "p2", "name": "002 Boda.jpg", "page": 2, "file_id": "f2", "sig": "s2"}]
        s["comments"] = {"f1": [{"id": "c1", "author": "Ana", "text": "Aprobado", "time": "1", "resolved": False,
                                 "verdict": FS.APPROVE, "replies": [{"id": "r1", "author": "yo", "me": True,
                                                                      "text": "¡Gracias!"}]}],
                         "f2": [{"id": "c2", "author": "Ana", "text": "Cambia la foto", "time": "2",
                                 "resolved": False, "verdict": FS.CHANGE, "replies": []}]}
        return doc, s

    def test_flow_share_is_mirrored_without_duplicates(self):
        from collab import review_flow as RF
        doc, s = self.share()
        rid = RF.sync_document(self.rv, doc)[0]
        self.assertEqual(RF.sync_document(self.rv, doc), [rid])            # repetir no duplica
        its = {it["key"]: it for it in self.rv.items(rid)}
        self.assertEqual((its["p1"]["status"], its["p2"]["status"]), (RV.APPROVED, RV.CHANGES))
        self.assertEqual(its["p1"]["unverified"], ["Ana"])                  # de Drive: sin verificar
        th = self.rv.comments(rid, "p1")
        self.assertEqual((len(th), th[0]["replies"][0]["author"]), (1, RV.OWNER))
        self.assertEqual(len(self.rv.history(rid, "p1")), 1)
        self.assertEqual(self.rv.state(rid), RV.CHANGES)

    def test_republish_opens_new_round_and_manual_wins(self):
        from collab import review_flow as RF
        doc, s = self.share()
        rid = RF.sync_document(self.rv, doc)[0]
        s["items"][0]["sig"] = "s1-nueva"                                   # se volvió a publicar con otra imagen
        s["comments"]["f1"] = []
        RF.sync_document(self.rv, doc)
        it = {i["key"]: i for i in self.rv.items(rid)}["p1"]
        self.assertEqual((it["status"], it["round"]), (RV.READY, 2))
        self.assertEqual(self.rv.history(rid, "p1")[0]["version"], "s1")   # la aprobación, en la vieja
        s["items"][1]["manual"] = "approved"                                # fijado a mano en Flow
        RF.sync_document(self.rv, doc)
        it2 = {i["key"]: i for i in self.rv.items(rid)}["p2"]
        self.assertEqual(it2["status"], RV.APPROVED)


class ModulesTest(Base):
    """Marca, rotulación y tatuaje: la revisión común lleva su resultado al estado de cada módulo."""

    def test_brand_application(self):
        from brand_core import store as BS
        from collab import review_modules as RM
        b = BS.create(self.cfg, "Café Luna")
        raw = BS.load_raw(self.cfg, b["id"])
        raw.setdefault("applications", []).append({"id": "ap1", "kind": "card", "name": "Tarjeta",
                                                   "target": {"module": "graphics", "path": self.a},
                                                   "status": "draft"})
        BS.save(self.cfg, raw, bump=False)
        rid = RM.request_brand(self.rv, self.cfg, b["id"], "ap1", approvers=("Ana",))
        self.assertEqual(RM.request_brand(self.rv, self.cfg, b["id"], "ap1"), rid)       # una abierta: esa
        self.assertEqual(RM.sync(self.rv, rid, self.cfg), "in_review")
        self.rv.decide(rid, self.rv.items(rid)[0]["key"], "Ana", "approved")
        self.assertEqual(RM.sync(self.rv, rid, self.cfg), "approved")
        app = BS.load_raw(self.cfg, b["id"])["applications"][0]
        self.assertEqual(app["status"], "approved")
        self.rv.decide(rid, self.rv.items(rid)[0]["key"], "Ana", "changes")
        self.assertEqual(RM.sync(self.rv, rid, self.cfg), "approved")                    # no retrocede allí

    def test_signage_project(self):
        from collab import review_modules as RM
        from signage import model as SM
        from signage import store as SS
        doc = SM.new_project("Furgoneta")
        SS.STORE.save(self.cfg, doc)
        v = SM.active_variant(doc)
        _w(os.path.join(SS.sheets_dir(self.cfg, doc["id"]), v["id"], "left.json"), b'{"pages": []}')
        rid = RM.request_signage(self.rv, self.cfg, doc["id"], approvers=("Cliente",))
        self.assertEqual(RM.sync(self.rv, rid, self.cfg), "client_review")
        key = self.rv.items(rid)[0]["key"]
        self.rv.decide(rid, key, "Cliente", "changes", "el logo más grande")
        self.assertEqual(RM.sync(self.rv, rid, self.cfg), "design")
        self.rv.decide(rid, key, "Cliente", "approved")
        self.assertEqual(RM.sync(self.rv, rid, self.cfg), "approved")
        self.assertTrue(SM.active_variant(SS.STORE.load(self.cfg, doc["id"]))["approved"])

    def test_tattoo_design(self):
        from collab import review_modules as RM
        from tattoo import model as TM
        from tattoo import store as TS
        doc = TM.new_project("Brazo")
        d = TM.add_design(doc, self.a, name="Rosa")
        TS.save(self.cfg, doc)
        rid = RM.request_tattoo(self.rv, self.cfg, doc["id"], d["id"], approvers=("Marta",))
        self.assertEqual(RM.sync(self.rv, rid, self.cfg), "propuesta")
        self.rv.reject(rid)
        self.assertEqual(RM.sync(self.rv, rid, self.cfg), "descartado")


class PdfTest(Base):
    """El informe PDF de una revisión de Events (criterio de C4 del roadmap)."""

    def test_events_review_pdf(self):
        import re

        import tests._qt_env  # noqa: F401
        from PIL import Image
        from PySide6.QtWidgets import QApplication

        from collab import review_pdf as RP
        QApplication.instance() or QApplication([])
        for p, c in ((self.a, (200, 40, 40)), (self.b, (40, 200, 40))):
            Image.new("RGB", (600, 400), c).save(p, "JPEG")
        from collab import review_modules as RM
        rid = RM.request_events(self.rv, self.tmp.name, "Boda Ana", approvers=("Ana",), reviewers=("Luis",),
                                folders=(("Entrega",),))
        ka, kb = [it["key"] for it in self.rv.items(rid)]
        self.rv.decide(rid, ka, "Ana", "approved", transport="drive", external_id="x")
        self.rv.decide(rid, kb, "Luis", "changes", "más contraste")
        c = self.rv.comment(rid, "Luis", "¿@Ana lo ves bien?", key=kb)
        self.rv.comment(rid, "Ana", "Sí", parent=c["id"])
        out = os.path.join(self.tmp.name, "informe.pdf")
        self.assertEqual(RP.export_pdf(self.rv, rid, out), 2)
        data = open(out, "rb").read()
        self.assertTrue(data.startswith(b"%PDF"))
        self.assertGreaterEqual(len(re.findall(rb"/Type\s*/Page[^s]", data)), 3)   # portada + una por foto
        self.assertGreater(len(re.findall(rb"/Subtype\s*/Image", data)), 1)          # con las fotos


if __name__ == "__main__":
    unittest.main()
