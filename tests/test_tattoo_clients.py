"""La piel de cada cliente: permiso, estados, dibujo que no cambia, borrado de verdad y que nada salga del equipo. Todo inventado."""
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401

from PIL import Image, ImageDraw  # noqa: E402

from body3d import bodies as BB  # noqa: E402
from body3d import figure as F  # noqa: E402
from body3d import source as BS  # noqa: E402
from library.catalog import Catalog  # noqa: E402
from scan import store as SS  # noqa: E402
from tattoo import body as TB  # noqa: E402
from tattoo import clients as C  # noqa: E402
from tattoo import model as TM  # noqa: E402
from tattoo import placement as PL  # noqa: E402
from tattoo import store as TS  # noqa: E402

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WHO, HEIGHT = "Bruno Inventado", 1783.25                                                      # lo que no puede verse en ningún archivo
YES = {"adult": True, "agrees": True}
ANCHOR = {"topo": "x", "tri": 5, "bary": [0.2, 0.3, 0.5], "up": [0, 1]}


def drawing(path="", tone=0):
    im = Image.new("RGBA", (120, 80), (0, 0, 0, 0))
    ImageDraw.Draw(im).ellipse((10, 10, 110, 70), outline=(tone, 0, 0, 255), width=6)
    if path:
        im.save(path)
    import io
    b = io.BytesIO()
    im.save(b, "PNG")
    return b.getvalue()


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.cfg = os.path.join(self.tmp, "cfg")
        os.makedirs(self.cfg)
        cat = Catalog.for_cfg(self.cfg, with_adapters=False)
        self.ref, self.kid = (cat.create_entity("client", n, data=d)["ref"] for n, d in (("Cliente 12", {}), ("Otro", {"minor": True})))
        self.brand = cat.create_entity("company", "Una empresa")["ref"]
        cat.close()

    def make(self):
        return C.create(self.cfg, self.ref, C.permission(WHO, **YES))

    def project(self, name="Brújula"):
        doc = TM.new_project(name)
        doc["client"] = {"alias": WHO, "notes": "notas suyas"}
        self.art = os.path.join(self.tmp, "brujula.png")
        drawing(self.art)
        d = TM.add_design(doc, self.art, zone="forearm")
        m = PL.clean_map({"kind": "body", "adult": True, "name": WHO, "body": F.clean({"sex": "male", "height_mm": HEIGHT}), "pose": {}})
        doc["bodymaps"].append(m)
        p = PL.place(doc, m, d["id"], ANCHOR, 80)
        return doc, m, p

    def everything(self, but=()):
        for base, _d, names in os.walk(self.cfg):
            for n in names:
                p = os.path.join(base, n)
                if not any(p.startswith(x) for x in but):
                    with open(p, "rb") as f:
                        yield p, f.read()

    def seen(self, word, but=()):
        word = str(word)
        return [p for p, b in self.everything(but) if any(w in b for w in (word.encode(), word.encode("utf-16-le"), json.dumps(word)[1:-1].encode()))]


class Ficha(Base):
    def test_no_permission_no_sheet(self):
        for who in (C.permission(WHO), C.permission(WHO, adult=True), C.permission(WHO, agrees=True), {**YES}, None):
            with self.assertRaises(C.ClientError):
                C.create(self.cfg, self.ref, who)
        for ref in (self.kid, self.brand, "lib:nadie", ""):
            with self.assertRaises(C.ClientError):
                C.create(self.cfg, ref, C.permission(WHO, **YES))
        self.assertFalse(os.path.exists(C.root(self.cfg)))

    def test_one_sheet_per_client(self):
        cid = self.make()
        self.assertEqual((self.make(), C.find(self.cfg, self.ref)), (cid, cid))
        r = C.listing(self.cfg)
        self.assertEqual([(x["name"], x["gone"]) for x in r], [("Cliente 12", False)])
        self.assertRegex(C.load(self.cfg, cid)["consent"]["at"], r"^\d{4}-\d\d-\d\dT")
        cat = Catalog.for_cfg(self.cfg, with_adapters=False)
        cat.delete_entity(self.ref)
        cat.close()
        self.assertTrue(C.listing(self.cfg)[0]["gone"])                                      # sigue saliendo: hay que poder borrarla

    def test_body(self):
        cid = self.make()
        b = C.save_body(self.cfg, cid, {"sex": "male", "height_mm": HEIGHT}, {"arm": {"mm": 338, "how": "tape"}, "waist": {"mm": 790, "how": "eye"},
                                                                              "x": {"mm": 3, "how": "tape"}, "calf": {"mm": -1, "how": "tape"}})
        self.assertEqual({k: v["how"] for k, v in b["measured"].items()}, {"arm": "tape", "waist": "eye"})
        with self.assertRaises(F.BodyError):
            C.save_body(self.cfg, cid, {"height_mm": 1200})
        with self.assertRaises(C.ClientError):
            C.save_body(self.cfg, cid, {"toon": {"head": 1.5}})
        self.assertEqual(C.load(self.cfg, cid)["body"]["spec"]["height_mm"], HEIGHT)

    def test_proposed_follows_and_done_does_not(self):
        cid, (doc, m, p) = self.make(), self.project()
        t = C.propose(self.cfg, cid, doc, m["id"], p["id"])
        self.assertEqual(C.propose(self.cfg, cid, doc, m["id"], p["id"]), t)
        PL.change(m, p["id"], w_mm=60)
        self.assertAlmostEqual(C.current(self.cfg, cid, t, doc)["size_mm"][0], 60)
        self.assertTrue(C.current(self.cfg, cid, t)["gone"])                                 # el proyecto no se ha guardado
        self.assertIsNone(C.drawing(self.cfg, cid, t))
        with self.assertRaises(C.ClientError):
            C.correct(self.cfg, cid, t, size_mm=[10, 10])
        TS.save(self.cfg, doc)
        was = C.png(doc, p)
        for bad in ("", "2026", "2999-01-01", "2026-02-31", "ayer"):
            with self.assertRaises(C.ClientError):
                C.done(self.cfg, cid, t, was, bad)
        r = C.done(self.cfg, cid, t, was, "2026-12-29", size_mm=[58, 40], side="L")
        self.assertEqual((r["state"], r["date"], r["size_mm"], r["zone"], r["place"]["size_mm"]), ("done", "2026-12-29", [58, 40], "forearm", [58, 40]))
        drawing(self.art, 200)                                                               # el tatuador retoca su diseño
        PL.change(m, p["id"], w_mm=20)
        PL.update(doc, p)
        TS.save(self.cfg, doc)
        self.assertNotEqual(C.png(doc, p), was)
        self.assertEqual(C.drawing(self.cfg, cid, t), was)
        self.assertEqual(C.current(self.cfg, cid, t, doc)["size_mm"], [58, 40])
        with self.assertRaises(C.ClientError):
            C.done(self.cfg, cid, t, C.png(doc, p), "2026-12-29")
        self.assertEqual(C.correct(self.cfg, cid, t, size_mm=[59, 41])["place"]["size_mm"], [59, 41])
        self.assertEqual(C.drawing(self.cfg, cid, t), was)

    def test_had_and_timeline(self):
        cid = self.make()
        a = C.had(self.cfg, cid, drawing(), "Olas", zone="calf", side="L", date="2018", size_mm=[118, 51], place={"anchor": ANCHOR})
        b = C.had(self.cfg, cid, drawing(), "Hoja", date="2021-06")
        C.had(self.cfg, cid, None, "Sin foto")
        self.assertEqual([r["name"] for r in C.timeline(self.cfg, cid)], ["Sin foto", "Olas", "Hoja", ""])
        self.assertEqual(C.tattoo(C.load(self.cfg, cid), a)["place"]["size_mm"], [118, 51])
        C.forget(self.cfg, cid, a)
        self.assertEqual(C.drawing(self.cfg, cid, b), drawing())                             # el mismo dibujo lo usaba otro
        C.forget(self.cfg, cid, b)
        self.assertFalse([n for n in os.listdir(os.path.join(C.root(self.cfg), cid)) if n.startswith("d")])
        for bad in (b"no", b""):
            with self.assertRaises(C.ClientError):
                C.had(self.cfg, cid, bad or b"x")

    def test_damage_is_said(self):
        cid = self.make()
        t = C.had(self.cfg, cid, drawing())
        home = os.path.join(C.root(self.cfg), cid)
        f = os.path.join(home, C.load(self.cfg, cid)["tattoos"][0]["drawing"]["file"])
        with open(f, "r+b") as h:
            h.seek(40)
            h.write(b"\0\0\0\0")
        with self.assertRaises(C.ClientError):
            C.drawing(self.cfg, cid, t)
        with open(os.path.join(home, C.SHEET), "wb") as h:
            h.write(b"nada")
        self.assertIn("error", C.listing(self.cfg)[0])
        self.assertTrue(C.erase(self.cfg, cid, sure=True)["left"])                           # y aun así se puede tirar
        self.assertEqual(C.listing(self.cfg), [])

    @unittest.skipUnless(BS.ready(), "sin los archivos del cuerpo")
    def test_seen_on_the_body_after_adjusting_it(self):
        cid = self.make()
        body = TB.Body(TB.add({"bodymaps": []}, {"sex": "male"}))
        el, wr = body.joint("lowerarm01.L"), body.joint("wrist.L")
        a = body.hit(el + (wr - el) * 0.4, (0, 0, 1))
        t = C.had(self.cfg, cid, drawing(), "Olas", size_mm=[60, 40], place={"anchor": a})
        wide = TB.Body(TB.add({"bodymaps": []}, {"sex": "male", "shape": {"arm": 0.6, "forearm": 0.6}}))
        for b in (body, wide):
            patch, rgba, k = C.layer(self.cfg, cid, t, b)
            self.assertEqual((rgba.shape, k), ((80, 120, 4), 1.0))
            self.assertAlmostEqual(b.report(patch)["real_mm"][0], 60, delta=2)


class Privado(Base):
    def full(self):
        """Una ficha con de todo, y su proyecto con versiones, autoguardado, un duplicado y uno en la papelera."""
        cid, (doc, m, p) = self.make(), self.project()
        body = BB.save(self.cfg, WHO, {"sex": "male", "height_mm": HEIGHT})
        C.save_body(self.cfg, cid, body["spec"], {"arm": {"mm": 338, "how": "tape"}}, was=body["id"])
        t = C.propose(self.cfg, cid, doc, m["id"], p["id"])
        C.done(self.cfg, cid, t, C.png(doc, p), "2026-12-29")
        C.had(self.cfg, cid, drawing(), "Olas", date="2018")
        return cid, doc, m

    def test_nothing_readable_on_disk(self):
        before = set(os.listdir(tempfile.gettempdir()))
        cid = self.make()
        C.save_body(self.cfg, cid, {"sex": "male", "height_mm": HEIGHT})
        C.had(self.cfg, cid, drawing(), "Olas secretas")
        for word in (WHO, HEIGHT, "Olas secretas", "height_mm"):
            self.assertEqual(self.seen(word), [], word)
        self.assertEqual([p for p, b in self.everything() if b"PNG\r\n" in b], [])
        self.assertEqual([n for n in set(os.listdir(tempfile.gettempdir())) - before if "PhootFlow" in n], [])

    def test_library_learns_nothing(self):
        cid = self.make()
        old = {r: self._entity(r) for r in (self.ref, self.kid)}
        C.save_body(self.cfg, cid, {"sex": "male", "height_mm": HEIGHT})
        C.had(self.cfg, cid, drawing(), "Olas")
        self.assertEqual({r: self._entity(r) for r in old}, old)
        cat = Catalog.for_cfg(self.cfg)
        self.assertEqual([a for a in cat.assets([r["id"] for r in cat.find()]) if C.HOME in (a.get("path") or "")] if cat.count_assets() else [], [])
        cat.close()

    def _entity(self, ref):
        cat = Catalog.for_cfg(self.cfg, with_adapters=False)
        try:
            return cat.entity(ref)
        finally:
            cat.close()

    def test_never_to_the_cloud_nor_to_a_disk(self):
        from storage import external as EX
        from storage import hooks as SH
        from storage import mirror as MR
        from storage import sync as SY
        self.full()
        mine = [os.path.join(b, n) for b, _d, ns in os.walk(C.root(self.cfg)) for n in ns]
        self.assertGreater(len(mine), 3)
        copied = set(EX.walk(self.cfg)) | {p for d, _n in EX.space_sources(self.cfg) for p in EX.walk(d)}
        for p in mine:
            self.assertTrue(SY.blocked_reason(p), p)                                         # la cola de la nube (modo híbrido y al exportar)
            for c in SH.PROJECT_CATEGORIES:
                self.assertTrue(SH.project_reason(p, c))
            self.assertNotIn(p, copied)                                                      # aunque se elija copiar toda la carpeta a un disco
            for a in MR.areas(self.cfg):                                                     # la copia de todo el trabajo
                rel = os.path.relpath(p, a.local).replace(os.sep, "/")
                self.assertFalse(not rel.startswith("..") and a.allowed(rel), (a.key, p))

    def test_never_to_the_ai_nor_shared(self):
        import ai_attachments as AT
        from collab.transport import module_share as MS
        self.full()
        for b, _d, ns in os.walk(C.root(self.cfg)):
            for n in ns:
                p = os.path.join(b, n)
                a = AT.read(p, self.cfg)
                self.assertFalse(a.can_send, p)
                self.assertFalse(a.payload)
                self.assertEqual(MS.plan(self.cfg, [MS.Item(p, n, source=p)])["ok"], [])      # ni elegido a mano

    def test_no_way_out_knows_this_module(self):
        """Nada de lo que manda cosas fuera lo importa. Si un día hace falta, que sea a sabiendas."""
        import re
        out = []
        for d in ("storage", "collab", "library", "ai_system", "ai_core", "entity_hub", "actions", "history", "."):
            for b, ds, ns in os.walk(os.path.join(HERE, d)):
                if d == ".":
                    ds[:] = []
                for n in ns:
                    if n.endswith(".py") and (d != "." or n.startswith(("ai_", "drive", "share", "agent", "mcp"))):
                        with open(os.path.join(b, n), encoding="utf-8") as f:
                            if re.search(r"tattoo\.clients|from tattoo import[^\n]*\bclients\b", f.read()):
                                out.append(os.path.join(b, n))
        self.assertEqual(out, [])

    def test_the_project_goes_without_the_body(self):
        cid, doc, m = self.full()
        C.save_body(self.cfg, cid, {"sex": "male", "height_mm": HEIGHT, "weight": 0.7})
        C.wear(self.cfg, cid, doc, m["id"])
        self.assertEqual(m["body"]["weight"], 0.7)
        out = C.without(doc)
        self.assertNotIn(str(HEIGHT), json.dumps(out["bodymaps"]))
        self.assertNotIn(WHO, json.dumps(out["bodymaps"], ensure_ascii=False))
        self.assertEqual((m["body"]["height_mm"], len(out["bodymaps"][0]["placements"])), (HEIGHT, 1))      # el abierto no cambia
        back = C.within(self.cfg, TM.normalize(json.loads(json.dumps(out))))
        self.assertEqual(back["bodymaps"][0]["body"], m["body"])
        C.erase(self.cfg, cid, sure=True)
        self.assertEqual(C.within(self.cfg, TM.normalize(out))["bodymaps"][0]["body"]["height_mm"], F.HEIGHT["male"])

    def test_saving_never_writes_the_body(self):
        """Guardado, versión, autoguardado y copia: su altura no está en claro en ninguno, y al abrirlo aquí vuelve."""
        cid, doc, m = self.full()
        C.save_body(self.cfg, cid, {"sex": "male", "height_mm": HEIGHT, "weight": 0.7}, {"arm": {"mm": 338, "how": "tape"}, "calf": {"mm": 999, "how": "eye"}})
        TS.snapshot(self.cfg, doc, "Antes de ser suyo")
        C.wear(self.cfg, cid, doc, m["id"])
        self.assertEqual(self.seen(HEIGHT, [BB.folder(self.cfg)]), [])                       # tampoco en lo guardado mientras se ajustaba
        TS.save(self.cfg, doc)
        TS.snapshot(self.cfg, doc, "Con su cuerpo")
        TS.autosave(self.cfg, doc)
        dup = TS.duplicate(self.cfg, doc)
        doc["client"] = {"alias": "", "notes": ""}
        for p in C._files(self.cfg):
            with open(p, encoding="utf-8") as f:
                d = json.load(f)
            if any(x.get("client") for x in d["bodymaps"]):
                self.assertNotIn(str(HEIGHT), json.dumps(d["bodymaps"]))
                self.assertNotIn("0.7", json.dumps([x["body"] for x in d["bodymaps"]]))
        for got in (TS.load(self.cfg, doc["id"]), TS.load(self.cfg, dup["id"]), TS.recovery(self.cfg, doc["id"]),
                    TS.restore_version(TS.versions(self.cfg, doc["id"])[0]["path"], self.cfg)):
            self.assertEqual(got["bodymaps"][0]["body"]["height_mm"], HEIGHT)
        m["body"]["weight"] = 0.4                                                            # lo que se cambia al trabajar va a su ficha
        C.keep(self.cfg, doc)
        b = C.load(self.cfg, cid)["body"]
        self.assertEqual((b["spec"]["weight"], sorted(b["measured"])), (0.4, ["arm"]))

    def test_erase_everything(self):
        cid, doc, m = self.full()
        TS.save(self.cfg, doc)
        TS.snapshot(self.cfg, doc, "antes")
        TS.autosave(self.cfg, doc)
        TS.duplicate(self.cfg, doc)
        gone = TS.duplicate(self.cfg, doc, "a la papelera")
        TS.delete(self.cfg, gone["id"])
        other, om, op = self.project("De otra persona")
        om["name"], other["client"] = "Otra", {"alias": "Otra", "notes": "suyas"}
        TS.save(self.cfg, other)
        BB.remove(self.cfg, C.load(self.cfg, cid)["links"]["bodies"][0])                     # «quitado» solo lo aparta
        scans = SS.Store(self.cfg)
        sid = scans.create("forearm", WHO, SS.consent(WHO, True, True))
        C.link(self.cfg, cid, scan=sid)
        self.assertGreaterEqual(len(self.seen(HEIGHT)), 6)
        w = C.what(self.cfg, cid)
        self.assertEqual((w["body"], w["tattoos"], w["scans"], w["named_bodies"]), (True, 2, 1, 1))
        with self.assertRaises(C.ClientError):
            C.erase(self.cfg, cid)
        r = C.withdraw(self.cfg, cid, sure=True)
        self.assertEqual(r["left"], [])
        self.assertIn(doc["id"], r["ids"])
        self.assertEqual(C.listing(self.cfg), [])
        self.assertFalse(os.path.exists(C.root(self.cfg)))
        self.assertEqual(scans.listing(), [])
        mine = TS.project_dir(self.cfg, other["id"]), TS.versions_dir(self.cfg, other["id"])
        self.assertEqual(self.seen(HEIGHT, mine), [])
        self.assertEqual(self.seen(WHO, mine), [])
        self.assertEqual(TS.load(self.cfg, other["id"])["client"]["alias"], "Otra")          # la de al lado, intacta
        self.assertEqual(len(TS.load(self.cfg, other["id"])["bodymaps"]), 1)
        self.assertEqual(len(TS.load(self.cfg, doc["id"])["designs"]), 1)                    # y los diseños del tatuador
        self.assertTrue(os.path.isfile(self.art))
        self.assertEqual(self._entity(self.ref)["name"], "Cliente 12")

    def test_a_copied_key_is_useless_elsewhere(self):
        from unittest import mock
        from storage import secrets as S
        cid = self.make()
        with mock.patch.object(S, "unprotect", side_effect=S.SecretError("otro usuario")), self.assertRaises(C.ClientError):
            C.load(self.cfg, cid)

    def test_the_scan_goes_when_done(self):
        cid, scans = self.make(), SS.Store(self.cfg)
        a, b = (scans.create("forearm", "x", SS.consent(WHO, True, True)) for _ in range(2))
        with self.assertRaises(C.ClientError):
            C.from_scan(self.cfg, cid, a, [{"picture": b"roto", "name": "Olas"}])
        self.assertTrue(scans.private(a))                                                    # si falla, no hay que repetir el escaneo
        C.from_scan(self.cfg, cid, a, [{"picture": drawing(), "name": "Olas", "zone": "forearm"}])
        C.from_scan(self.cfg, cid, b, [], keep=True)
        self.assertEqual([x["id"] for x in scans.listing()], [b])
        self.assertEqual(C.load(self.cfg, cid)["links"]["scans"], [b])


if __name__ == "__main__":
    unittest.main()
