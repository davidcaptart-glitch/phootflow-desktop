"""CELEBRATION STUDIO, entrega final (fase 5). Fotos sintéticas y Drive simulado."""
import os
import unittest
import zipfile

import celebration.album as CA
import celebration.delivery as CD
import celebration.final as CF
import celebration.model as CM
import celebration.photos as PH
import portrait.delivery as PD
import ratings as RT
from tests.test_celebration_album import Base
from tests.test_portrait_delivery import LinkDrive


class TestEntrega(Base):
    def setUp(self):
        super().setUp()
        self.dest = os.path.join(self.dir, "entrega")

    def rs(self, scope="all"):
        return CF.scope_rows(self.doc, self.photos, PH.assign(self.doc, self.photos), (), scope)

    def go(self, scope="all", **kw):
        res = CF.prepare(self.cfg, self.doc, self.rs(scope), self.dest, **kw)
        return res, CF.record(self.doc, res, scope)

    def names(self, sub=CF.FULL):
        return sorted(os.path.relpath(os.path.join(b, f), os.path.join(self.dest, sub)).replace("\\", "/")
                      for b, _d, fs in os.walk(os.path.join(self.dest, sub)) for f in fs)

    def test_que_fotos(self):
        self.assertEqual([len(self.rs(s)) for s in ("all", "picked", "client")], [16, 14, 0])
        RT.write(os.path.join(self.folder, "cer1.jpg"), client=True)
        self.assertEqual([r["key"] for r in self.rs("client")], [self.k["cer1"]])
        CM.update(self.doc, "moments", self.m["cock"]["id"], status="omitido")            # sin momento: no se pierden
        rs = self.rs()
        self.assertEqual((len(rs), sum(r["group"] == CF.LOOSE for r in rs)), (16, 5))

    def test_carpeta_zip_y_album(self):
        a = self.make(size="20x20")
        res, e = self.go("picked", web=True, pack=True, album=a)
        self.assertEqual((res["errors"], res["new"], e["photos"]), ([], 28, 14))
        self.assertIn("01 Ceremonia/cer1.jpg", self.names())
        self.assertEqual(self.names(), self.names(CF.WEB))
        with open(os.path.join(self.dest, CF.FULL, "01 Ceremonia", "cer1.jpg"), "rb") as f, \
                open(os.path.join(self.ent, "cer1.jpg"), "rb") as g:
            self.assertEqual(f.read(), g.read())                                          # la de Events, tal cual
        with zipfile.ZipFile(res["zip"]) as z:
            self.assertEqual((z.testzip(), len(z.namelist())), (None, 29))
        self.assertFalse([f for _b, _d, fs in os.walk(self.dest) for f in fs if f.endswith(".part")])

    def test_poner_al_dia_sin_pisar_nada(self):
        self.go("picked")
        res, _e = self.go("picked")
        self.assertEqual((res["new"], res["same"], res["stale"]), (0, 14, []))
        mine = os.path.join(self.dest, CF.FULL, "01 Ceremonia", "cer1.jpg")
        with open(mine, "wb") as f:
            f.write(b"retocada a mano")
        CM.set_pick(self.doc, [self.k["cer2"]], None)
        res, e = self.go("picked")
        with open(mine, "rb") as f:
            self.assertEqual(f.read(), b"retocada a mano")
        self.assertIn("01 Ceremonia/cer1-2.jpg", self.names())
        gone = [os.path.basename(f["path"]) for f in res["stale"]]
        self.assertIn("cer2.jpg", gone)
        sent = []
        out = CF.clean(self.doc, res["stale"], lambda ps: (sent.extend(ps), [os.remove(p) for p in ps]))
        self.assertEqual([os.path.basename(p) for p in out["done"]], ["cer2.jpg"])        # la cambiada a mano se queda
        self.assertTrue(os.path.exists(mine))
        self.assertEqual((len(self.doc["deliverables"]), len([f for f in e["files"] if f["kind"] == "full"])), (1, 14))

    def test_cancelar_y_foto_rota(self):
        n = []
        res = CF.prepare(self.cfg, self.doc, self.rs(), self.dest, progress=lambda a, b: n.append(a), cancel=lambda: len(n) > 3)
        self.assertTrue(res["cancelled"])
        self.assertEqual(len(res["files"]), 4)
        CF.record(self.doc, res)
        rows = self.rs()
        rows[0] = dict(rows[0], path=os.path.join(self.folder, "nada.jpg"), stem="nada", name="nada.jpg")
        res = CF.prepare(self.cfg, self.doc, rows, self.dest)
        self.assertEqual(([x[0] for x in res["errors"]], len(res["files"]), res["stale"]), (["nada.jpg"], 15, []))

    def test_avisos_y_drive(self):
        p = CM.add(self.doc, "participants", name="Carmen Ruiz")
        p["consent"]["image"] = "no"
        self.m["baile"]["people"].append(p["id"])
        w = CF.warnings(self.doc, self.rs())
        self.assertTrue(any("Carmen Ruiz" in x and "en 4" in x for x in w))
        self.assertTrue(any("1 sin editar" in x for x in w))
        _res, e = self.go()                                                               # en la carpeta solo avisa
        dr = LinkDrive()
        with self.assertRaises(PD.NotAllowed):
            CF.publish(dr, self.cfg, self.doc, e, self.rs())
        self.assertFalse([f for f in dr.files.values() if f["name"].endswith(".jpg")])
        ks = [self.k[f"baile{i}"] for i in range(4)]
        CD.answer(self.doc, ks[:1], p["id"], True)
        CD.answer(self.doc, ks[1:], p["id"], False)
        out = CF.publish(dr, self.cfg, self.doc, e, self.rs())
        up = [f["name"] for f in dr.files.values() if f["name"].endswith(".jpg")]
        self.assertEqual((len(up), len(out["left"])), (15, 1))
        self.assertFalse(any("baile0" in n for n in up))
        self.assertTrue(e["url"])


if __name__ == "__main__":
    unittest.main()
