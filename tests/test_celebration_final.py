"""CELEBRATION STUDIO, entrega final (fase 5). Fotos sintéticas y Drive simulado."""
import os
import unittest
import zipfile
from unittest import mock

import celebration.album as CA
import celebration.delivery as CD
import celebration.final as CF
import celebration.model as CM
import celebration.photos as PH
import collab.transport.resume as RS
import portrait.delivery as PD
import ratings as RT
from tests.test_celebration_album import Base
from tests.test_portrait_delivery import LinkDrive


def open_bytes(p):
    with open(p, "rb") as f:
        return f.read()


class Drive2(LinkDrive):
    def children(self, parent, name=None):
        return [{"id": k, "name": f["name"]} for k, f in self.files.items()
                if f.get("parent") == parent and name in (None, f["name"])]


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
        self.assertEqual((res["files"], os.path.exists(self.dest), os.path.exists(self.dest + CF.STAGE)), ([], False, False))
        self.assertIsNone(CF.record(self.doc, res))
        rows = self.rs()
        rows[0] = dict(rows[0], path=os.path.join(self.folder, "nada.jpg"), stem="nada", name="nada.jpg")
        res = CF.prepare(self.cfg, self.doc, rows, self.dest)
        self.assertEqual(([x[0] for x in res["errors"]], len(res["files"]), res["stale"]), (["nada.jpg"], 15, []))

    def tree(self):
        return {os.path.join(b, f): open_bytes(os.path.join(b, f)) for b, _d, fs in os.walk(self.dest) for f in fs}

    def test_parar_una_puesta_al_dia_no_cambia_nada(self):
        self.go("picked", web=True, pack=True)
        was = self.tree()
        for r in self.rs("picked")[:5]:
            from PIL import Image
            p = CD.finished(r)[1]
            self.before[p] = None
            Image.new("RGB", (610, 400), (1, 2, 3)).save(p)
            self.before[p] = open_bytes(p)
        for at in (1, 6, 20, 28):                                   # en las fotos y dentro del ZIP
            n = []
            res = CF.prepare(self.cfg, self.doc, self.rs("picked"), self.dest, web=True, pack=True,
                             cancel=lambda: n.append(1) or len(n) > at)
            self.assertTrue(res["cancelled"], at)
            self.assertEqual(self.tree(), was)
        real, n = os.replace, []

        def flaky(a, b):                                            # un archivo abierto en otro programa, a mitad de pasar
            if str(b).startswith(self.dest + os.sep):
                n.append(b)
                if len(n) == 4:
                    raise PermissionError(13, "abierto")
            return real(a, b)
        with mock.patch("celebration.final.os.replace", flaky), self.assertRaises(PD.NotAllowed):
            CF.prepare(self.cfg, self.doc, self.rs("picked"), self.dest, web=True, pack=True)
        self.assertEqual(self.tree(), was)
        self.assertFalse(os.path.exists(self.dest + CF.STAGE))
        res, _e = self.go("picked", web=True, pack=True)
        self.assertEqual((res["new"], res["same"]), (10, 18))

    def test_ver_antes_de_preparar(self):
        pv = CF.preview(self.doc, self.rs(), self.dest, web=True)
        self.assertEqual([(f["name"], f["photos"]) for f in pv["folders"]],
                         [("01 Ceremonia", 7), ("02 Cóctel", 5), ("03 Primer baile", 4)])
        self.assertEqual((len(pv["new"]), pv["edited"], pv["gone"], pv["fits"]), (16, [], [], True))
        self.assertFalse(os.path.exists(self.dest))
        self.go("picked")
        pv = CF.preview(self.doc, self.rs("picked"), self.dest)
        self.assertEqual((pv["new"], pv["edited"], pv["gone"], pv["touched"], pv["bytes"]), ([], [], [], [], 0))
        RT.write(os.path.join(self.folder, "cer1.jpg"), client=True)
        p = CD.finished(next(r for r in self.rs() if r["key"] == self.k["cer2"]))[1]
        with open(p, "ab") as f:
            f.write(b"0")
        self.before[p] = open_bytes(p)
        CM.set_pick(self.doc, [self.k["cer3"]], None)
        with open(os.path.join(self.dest, CF.FULL, "01 Ceremonia", "cer4.jpg"), "ab") as f:
            f.write(b"x")
        pv = CF.preview(self.doc, self.rs("picked"), self.dest)
        self.assertEqual((pv["edited"], [os.path.basename(f["path"]) for f in pv["gone"]],
                          [os.path.basename(x) for x in pv["touched"]]), ([self.k["cer2"]], ["cer3.jpg"], ["cer4.jpg"]))
        with mock.patch("celebration.final._free_space", return_value=10), self.assertRaises(PD.NotAllowed):
            CF.prepare(self.cfg, self.doc, self.rs(), self.dest)

    def test_parar_y_retomar_la_subida(self):
        _res, e = self.go()
        dr, n = Drive2(), []
        jpg = lambda: sorted(f["name"] for f in dr.files.values() if f["name"].endswith(".jpg"))   # noqa: E731
        with self.assertRaises(RS.Stopped) as c:
            CF.publish(dr, self.cfg, self.doc, e, self.rs(), cancel=lambda: n.append(1) or len(n) > 5)
        self.assertEqual((c.exception.done, len(jpg()), e["url"]), (5, 5, ""))
        self.assertFalse(any(x["type"] == "anyone" for ps in dr.perms.values() for x in ps))         # nadie la ve aún
        real, k = dr.upload, []

        def cut(path, parent, progress=None):                       # sube y se corta antes de contestar
            fid = real(path, parent)
            k.append(1)
            if len(k) == 3:
                raise ConnectionError("sin red")
            return fid
        dr.upload = cut
        with self.assertRaises(ConnectionError):
            CF.publish(dr, self.cfg, self.doc, e, self.rs())
        self.assertEqual(CF.link_state(self.cfg, self.doc, self.rs())["up"], 7)
        CM.set_pick(self.doc, [], "in")
        rows = [r for r in self.rs() if r["key"] != self.k["cer0"]]                                  # una ya no va
        dr.upload = real
        out = CF.publish(dr, self.cfg, self.doc, e, rows)
        self.assertEqual((out["kept"], out["uploaded"], out["updated"], out["removed"]), (6, 8, 1, 1))
        up = dr.children(out["folder_id"])
        self.assertEqual((len(up), len({f["name"] for f in up})), (15, 15))                          # ninguna repetida
        out = CF.publish(dr, self.cfg, self.doc, e, rows)
        self.assertEqual((out["kept"], out["uploaded"], out["updated"]), (15, 0, 0))
        dr.files.pop(up[0]["id"])                                   # borrada en Drive: se vuelve a subir
        self.assertEqual(CF.publish(dr, self.cfg, self.doc, e, rows)["kept"], 14)

    def test_avisos_y_drive(self):
        p = CM.add(self.doc, "participants", name="Carmen Ruiz")
        p["consent"]["image"] = "no"
        self.m["baile"]["people"].append(p["id"])
        w = CF.warnings(self.doc, self.rs())
        self.assertTrue(any("Carmen Ruiz" in x and "en 4" in x for x in w))
        self.assertTrue(any("1 sin editar" in x for x in w))
        _res, e = self.go()                                                               # en la carpeta solo avisa
        dr = Drive2()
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

    def test_el_no_vale_tambien_dentro_del_album(self):
        """El PDF del álbum lleva las fotos dentro: con un «no» en una de ellas, no sube al enlace."""
        p = CM.add(self.doc, "participants", name="Carmen Ruiz")
        p["consent"]["image"] = "no"
        self.m["baile"]["people"].append(p["id"])
        a = self.make(size="20x20")
        CM.set_pick(self.doc, [self.k[f"baile{i}"] for i in range(4)], None)       # solo van en el álbum
        _res, e = self.go("picked", album=a)
        every = self.all()
        up = lambda dr: {f["name"] for f in dr.files.values() if "." in f["name"]}       # noqa: E731
        dr, rows = Drive2(), self.rs("picked")
        self.assertFalse(any("baile" in r["key"] for r in rows))
        self.assertEqual(len(CF.link_state(self.cfg, self.doc, rows, e, every)["doubt"][0][1]), 4)
        with self.assertRaises(PD.NotAllowed):                                     # sin decir si sale, nada
            CF.publish(dr, self.cfg, self.doc, e, rows, every=every)
        ks = [self.k[f"baile{i}"] for i in range(4)]
        CD.answer(self.doc, ks, p["id"], False)
        CF.publish(dr, self.cfg, self.doc, e, rows, every=every)
        self.assertIn("Álbum.pdf", up(dr))
        CD.answer(self.doc, ks[:1], p["id"], True)                                 # se ve después: se saca del enlace
        st = CF.link_state(self.cfg, self.doc, rows, e, every)
        self.assertEqual((st["out"], len(st["ok"])), ([], len(rows)))
        self.assertIn("Sale Carmen Ruiz", st["album"])
        out = CF.publish(dr, self.cfg, self.doc, e, rows, every=every)
        self.assertEqual(out["removed"], 1)
        self.assertNotIn("album", e["sent"])
        folder = {f["name"] for f in dr.children(out["folder_id"])}
        self.assertNotIn("Álbum.pdf", folder)
        self.assertEqual(len(folder), len(rows))
        self.assertTrue(CF.album_block(self.cfg, self.doc, e, rows))               # sin saber qué fotos son, tampoco
        CF.album_file(e).pop("photos")
        self.assertIn("no se sabe", CF.album_block(self.cfg, self.doc, e, rows, every))


if __name__ == "__main__":
    unittest.main()
