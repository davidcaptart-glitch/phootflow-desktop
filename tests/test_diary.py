"""«Diario» (D-461), los datos: por dónde ibas, el resumen del día y lo que espera algo de ti. Sin ventana ni red."""
import json
import os
import shutil
import sqlite3
import tempfile
import time
import unittest
from datetime import date, datetime, timedelta
from types import SimpleNamespace as NS
from unittest import mock

import tests._qt_env  # noqa: F401
import diary as D
import engine as E
import recent_works as RW

T = date(2026, 12, 26)                   # sábado


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.cfg = os.path.join(self.dir, "cfg")
        os.makedirs(self.cfg)
        self.folder = os.path.join(self.dir, "Boda inventada")
        self.wd = os.path.join(self.folder, "Editadas", ".phootflow")
        os.makedirs(self.wd)
        self.r = RW._row("Boda inventada", "events", 1.0, self.folder, kind="session")

    def put(self, name, x):
        with open(os.path.join(self.wd, name), "w", encoding="utf-8") as f:
            f.write(x if isinstance(x, str) else json.dumps(x))

    def review(self, total, reviewed, kept=None):
        kept = total if kept is None else kept
        self.put("revision.json", {"_meta": {"stage": "revisando"},
                                   **{f"DSC{i:04}.ARW": {"keep": i < kept, "reviewed": i < reviewed} for i in range(total)}})


class Sesion(Base):
    def main(self):
        return D.facts(self.cfg, self.r, T).get("main")

    def test_por_donde_ibas(self):
        self.assertEqual(D.facts(self.cfg, self.r, T), {})                       # sin nada que decir
        self.review(480, 312)
        self.assertEqual(D.facts(self.cfg, self.r, T), {"main": "Te quedaste revisando: 312 de 480 fotos", "more": "Sin exportar"})
        self.review(1480, 0)
        self.assertEqual(self.main(), "1.480 fotos analizadas, sin revisar")
        self.review(5, 5)
        self.assertEqual(self.main(), "Revisadas las 5 fotos")
        self.put("revision.json", "{roto")
        self.assertEqual(D.facts(self.cfg, self.r, T), {})
        self.assertEqual(sorted(os.listdir(self.wd)), ["revision.json"])         # mirar no aparta ni crea nada

    def test_en_directo_no_se_inventa_el_total(self):
        self.review(3, 3)
        self.put("directo.json", "x")
        for i in range(9):
            open(os.path.join(self.folder, f"DSC{i:04}.ARW"), "w").close()
        self.assertEqual(self.main(), "3 fotos revisadas")

    def test_entrega_a_medias(self):
        tag = lambda: D.tags(self.cfg, [self.r]).get(self.folder)
        self.review(10, 10, kept=6)
        self.assertIsNone(tag())                                                  # sin empezar a exportar no es «a medias»
        self.put("exportadas.txt", "DSC0000\nDSC0001_ARW\nDSC0009\n")             # la 9 está descartada: no cuenta
        self.assertEqual(tag(), ("2 de 6", "warn", "Entrega a medias: exportadas 2 de 6 fotos"))
        self.put("exportadas.txt", "".join(f"DSC{i:04}\n" for i in range(6)))
        self.assertIsNone(tag())
        self.put("entregas.json", {"draft": {"sel": ["a", "b"]}, "deliveries": []})
        self.assertEqual(tag()[2], "Una propuesta de 2 fotos para entregar, sin aceptar")
        self.put("entregas.json", {"draft": {"sel": ["a", "b"]}, "deliveries": [{"id": "e", "keys": ["a", "b"]}]})
        self.assertIsNone(tag())                                                  # aceptada

    def test_lo_revisado_cada_dia(self):
        """Con el `save_review` de verdad: cuenta desde donde se empezó ese día, solo en la carpeta de datos."""
        photos = [E.Photo(os.path.join(self.folder, f"DSC{i:04}.ARW"), name=f"DSC{i:04}", thumb="x") for i in range(6)]
        fn = D.listen(self.cfg)
        self.addCleanup(E.on_review_saved, fn, False)
        E.save_review(photos, self.wd, {"stage": "analizada"})
        self.assertFalse(os.path.exists(os.path.join(self.cfg, D.FILE)))          # abrir y guardar sin decidir no es trabajar
        for p in photos[:2]:
            p.reviewed = True
            E.save_review(photos, self.wd, {"stage": "revisando"})
        self.assertEqual(D.facts(self.cfg, self.r)["more"], "Hoy: 2 fotos revisadas · Sin exportar")
        D._log.clear()                                                            # al volver a abrir PhootFlow sigue la cuenta del día
        photos[2].reviewed = True
        E.save_review(photos, self.wd, {"stage": "revisando"})
        self.assertIn("Hoy: 3 fotos revisadas", D.facts(self.cfg, self.r)["more"])
        self.assertIn("Ayer: 3 fotos", D.facts(self.cfg, self.r, date.today() + timedelta(days=1))["more"])
        self.assertEqual(D.facts(self.cfg, self.r, date.today() + timedelta(days=9))["more"], "Sin exportar")

    def test_un_fallo_al_apuntar_no_estorba_y_lo_viejo_se_va(self):
        D.note_review(self.cfg, self.wd, 0, 5, T - timedelta(days=90))
        D.note_review(self.cfg, self.wd, 5, 9, T)
        with open(os.path.join(self.cfg, D.FILE), encoding="utf-8") as f:
            self.assertEqual(list(json.load(f).values()), [{T.isoformat(): [5, 9]}])
        with mock.patch("os.replace", side_effect=OSError):
            D.note_review(self.cfg, self.wd, 9, 10, T)


class Documento(Base):
    def test_ultimo_cambio_y_cuantos_ese_dia(self):
        from history.store import HistoryStore
        now = datetime(2026, 12, 25, 18).timestamp()
        st = HistoryStore(os.path.join(self.cfg, "historial"), clock=lambda: now)
        fid = st.file_for(key="vector:v1", module="vector", name="Logo")
        st.open_state(fid, {"a": 0}) if hasattr(st, "open_state") else None
        for i in range(3):
            st.record(fid, {"a": i + 1}, label="Mover capa" if i < 2 else "Color")
        r = RW._row("Logo", "vector", now, os.path.join(self.dir, "logo.pfvector"), doc_id="v1")
        self.assertEqual(D.facts(self.cfg, r, T), {"main": "Último cambio: Color", "more": "Ayer: 3 cambios"})
        self.assertNotIn("more", D.facts(self.cfg, r, T + timedelta(days=20)))    # el detalle ya no está entero: no se cuenta
        self.assertEqual(D.facts(self.cfg, NS(kind="doc", target="flow", doc_id="z", path="z"), T), {})


class Avisos(Base):
    def seen(self, *items, links=None):
        return mock.patch.object(D, "_collab", return_value=([{"link_id": "", "path": "", "who": "", "title": "", "text": "", "at": 1.0, **x}
                                                              for x in items], links or {}))

    def test_de_cada_trabajo_lo_mas_importante(self):
        flow = os.path.join(self.cfg, "a.pfflow")
        with open(flow, "w", encoding="utf-8") as f:
            json.dump({"id": "f", "name": "Catálogo", "shares": [{"id": "s1"}]}, f)
        RW._read(flow)
        rows = [self.r, RW._row("Catálogo", "flow", 1.0, flow, doc_id="f")]
        links = {"L1": ("events", os.path.normcase(os.path.join(self.folder, "Editadas"))), "L2": ("flow", "s1"), "L3": ("flow", "otro")}
        self.assertEqual(D.tags(self.cfg, rows), {})                              # sin colab.db
        self.assertFalse(os.path.exists(os.path.join(self.cfg, "colaboracion")))
        exp = {"kind": "expiring", "link_id": "L1", "text": "Caduca en 3 días"}
        say = {"kind": "reply", "link_id": "L2", "who": "Marta R.", "text": "La página 4,\nmejor con la foto grande"}
        with self.seen(exp, say, {"kind": "reply", "link_id": "L3", "who": "Otra"}, links=links):
            got = D.tags(self.cfg, rows)
        self.assertEqual(got[self.folder], ("Caduca en 3 días", "warn", "El enlace compartido caduca en 3 días"))
        self.assertEqual(got[flow], ("Marta R. ha respondido", "new", "Marta R.: «La página 4, mejor con la foto grande»"))
        inside = os.path.join(self.folder, "Editadas", "Entrega", "Color", "a.jpg")
        self.review(4, 4)
        self.put("exportadas.txt", "DSC0000\n")
        with self.seen(exp, {"kind": "comment", "path": inside, "who": "Leo", "text": "Más luz"}, {"kind": "comment", "path": inside, "at": 0.5},
                       {"kind": "comment", "path": self.folder + " 2/a.jpg"}, links=links):
            self.assertEqual(D.tags(self.cfg, rows)[self.folder], ("2 comentarios", "new", "Leo: «Más luz»"))
        with self.seen(exp, links=links):                                         # la entrega a medias, antes que la caducidad
            self.assertEqual(D.tags(self.cfg, rows)[self.folder][0], "1 de 4")

    def test_con_la_base_de_verdad(self):
        from collab.transport import drive as LD
        ln = LD.Links.for_cfg(self.cfg)
        from collab.transport.events import ref_of
        ln.record("events", ref_of(os.path.join(self.folder, "Editadas")), "delivery", "Boda", "x", "https://x", now=time.time() - 88 * 86400)
        ln.close()
        self.assertEqual(D.tags(self.cfg, [self.r])[self.folder][1], "warn")
        with mock.patch("collab.seen.Seen.open", side_effect=sqlite3.Error):
            self.assertEqual(D.tags(self.cfg, [self.r]), {})


class EnGrande(Base):
    def shot(self, target, path):
        import diary_preview as DP
        return DP.render(RW._row("x", target, 1.0, path), 600)

    def test_cada_documento_con_su_pintor_y_sin_revelar(self):
        import flow_model as FM
        import flow_render  # noqa: F401
        import flow_store as FST
        import graphics_engine as G
        import vector_model as VM
        import vector_ops as VO  # noqa: F401
        import vector_render  # noqa: F401
        from PIL import Image
        jpg = os.path.join(self.dir, "a.jpg")
        Image.new("RGB", (900, 600), (200, 40, 40)).save(jpg)
        raw = os.path.join(self.dir, "b.arw")
        shutil.copyfile(jpg, raw)
        d = {"id": "d", "name": "Cartel", "w": 400, "h": 200, "bg": "#0000FF", "elements": [
            G.base_el("image", 0, 0, 100, 200, path=jpg), G.base_el("image", 300, 0, 100, 200, path=raw)]}
        p = os.path.join(self.dir, "d.json")
        with open(p, "w", encoding="utf-8") as f:
            json.dump(d, f)
        before = open(p, "rb").read()
        with mock.patch.object(G, "load_rgb", side_effect=lambda path, *a, _f=G.load_rgb: self.fail("revela") if path == raw else _f(path, *a)):
            im = self.shot("graphics", p)
        self.assertEqual((im.width(), im.height()), (600, 300))
        self.assertGreater(im.pixelColor(75, 150).red(), 150)
        self.assertEqual(open(p, "rb").read(), before)                            # solo mira
        doc = VM.new_document(300, 150, "Logo")
        v = os.path.join(self.dir, "l.pfvector")
        VM.save(doc, v)
        im = self.shot("vector", v)
        self.assertEqual((im.width(), im.height(), im.hasAlphaChannel()), (600, 300, False))
        doc["root"]["children"][0]["children"].append({"id": "r", "type": "raster"})
        import diary_preview as DP
        self.assertTrue(DP._painted(doc["root"]))
        fl = os.path.join(self.dir, "c.pfflow")
        FST._write_json(fl, FM.new_document())
        im = self.shot("flow", fl)
        self.assertEqual(max(im.width(), im.height()), 600)

    def test_lo_que_no_se_puede(self):
        for t in ("fashion", "ws:engraving"):
            self.assertIsNone(self.shot(t, self.dir))
        import diary_preview as DP
        self.assertIsNone(DP.render(self.r))                                      # una sesión sin ningún JPG


if __name__ == "__main__":
    unittest.main()
