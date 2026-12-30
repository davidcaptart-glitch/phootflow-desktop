"""Compartir (aprobado: ventana C + pantalla B «Enlaces compartidos»), con Drive simulado y sin red."""
import os
import shutil
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np                                   # noqa: E402
from PySide6.QtWidgets import QApplication           # noqa: E402

import settings_link as SL                           # noqa: E402
import share_core as SC                              # noqa: E402
from collab.transport import drive as LD             # noqa: E402
from collab.transport import flow_compat as SH       # noqa: E402
from collab.transport import protection_prefs as PPF  # noqa: E402
from tests.test_flow_share import FakeDrive          # noqa: E402

APP = QApplication.instance() or QApplication([])


def _img(h=300, w=450):
    y, x = np.mgrid[0:h, 0:w]
    return np.dstack([x % 255, y % 255, (x + y) % 255]).astype(np.uint8)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.cfg = os.path.join(self.tmp, "cfg")
        os.makedirs(self.cfg)
        SH.cfg_dir = self.cfg

    def tearDown(self):
        SH.cfg_dir = None
        shutil.rmtree(self.tmp, ignore_errors=True)

    def links(self):
        ln = LD.Links.for_cfg(self.cfg)
        self.addCleanup(ln.close)
        return ln


class Core(Base):
    def test_sin_base_no_crea_nada(self):
        self.assertEqual(SC.rows(self.cfg), [])
        self.assertEqual(SC.counts(self.cfg)["all"], 0)
        self.assertIsNone(SC.apply_expiry(self.cfg, "flow", "x", 7))
        self.assertIsNone(SC.delivery_of(self.cfg, self.tmp))
        self.assertFalse(os.path.exists(os.path.join(self.cfg, "colaboracion")))

    def test_tarjetas(self):
        ids = [c["id"] for c in SC.cards("gallery", self.cfg)]
        self.assertEqual(ids, ["basic", "medium", "high", "maximum"])      # con marca, de menos a más
        self.assertTrue(next(c for c in SC.cards("gallery", self.cfg) if c["id"] == "medium")["default"])
        self.assertIn("clean", [c["id"] for c in SC.cards("gallery", self.cfg, current="clean")])
        dl = SC.cards("delivery", self.cfg)
        self.assertEqual([c["id"] for c in dl], ["delivery"])                # la entrega no se elige
        self.assertIn("tamaño completo", dl[0]["text"])
        self.assertIn("mosaico", SC.describe(SC._profiles(self.cfg)["high"]))

    def test_caducidad(self):
        ch = SC.expiry_choices("review", self.cfg)
        self.assertIn((None, "Sin caducidad"), ch)
        self.assertTrue(any(d == 30 and "por defecto" in t for d, t in ch))
        ln = self.links()
        ln.set_defaults({"review": 15})
        self.assertIn(15, [d for d, _ in SC.expiry_choices("review", self.cfg)])
        ln.record("flow", "s1", "review", "R", "f", "https://u", now=time.time())
        rec = SC.apply_expiry(self.cfg, "flow", "s1", 7, now=1000.0)
        self.assertAlmostEqual(rec["expires"], 1000.0 + 7 * LD.DAY)
        self.assertIsNone(SC.apply_expiry(self.cfg, "flow", "s1", None)["expires"])
        self.assertIsNone(SC.apply_expiry(self.cfg, "flow", "s1", "default"))   # deja la que tenga

    def test_filas_filtros_y_orden(self):
        ln = self.links()
        now = time.time()
        ln.record("flow", "a", "gallery", "Boda Ana", "f1", "https://a", protection="medium", now=now - 25 * LD.DAY)
        ln.record("events", "/s", "delivery", "Entrega", "f2", "https://b", protection="delivery", now=now)
        r = ln.record("flow", "c", "review", "Álbum", "f3", "https://c", protection="high", now=now)
        ln.mark_revoked(r["id"])
        rows = SC.rows(self.cfg, now=now)
        self.assertEqual([x["title"] for x in rows], ["Boda Ana", "Entrega", "Álbum"])   # lo urgente primero
        self.assertEqual(rows[1]["prot"], "Sin marca · completa")
        self.assertEqual([x["title"] for x in SC.rows(self.cfg, "expiring", now=now)], ["Boda Ana"])
        self.assertEqual([x["title"] for x in SC.rows(self.cfg, "revoked", now=now)], ["Álbum"])
        self.assertEqual([x["title"] for x in SC.rows(self.cfg, origin="events", now=now)], ["Entrega"])
        self.assertEqual([x["title"] for x in SC.rows(self.cfg, query="boda", now=now)], ["Boda Ana"])
        c = SC.counts(self.cfg, now=now)
        self.assertEqual((c["all"], c["active"], c["expiring"], c["revoked"], c["origin:flow"]), (3, 2, 1, 1, 2))

    def test_vista_del_cliente(self):
        src = _img(600, 900)
        out = SC.preview(src, "maximum", self.cfg, max_px=400)
        self.assertLessEqual(max(out.shape[:2]), 400)
        self.assertFalse(np.array_equal(SC.preview(src, "clean", self.cfg, max_px=400),
                                        SC.preview(src, "maximum", self.cfg, max_px=400)))   # la marca se ve
        self.assertEqual(src.shape, (600, 900, 3))                                       # el original, igual

    def test_entrega_y_marca_quitada(self):
        out = os.path.join(self.tmp, "Editadas")
        self.links().record("events", os.path.normcase(os.path.abspath(out)), "delivery", "Boda", "f", "https://u")
        rec = SC.delivery_of(self.cfg, out)
        self.assertIn("Entrega compartida", SC.delivery_text(rec))
        self.assertEqual(SC.mark_off_text({}), "")
        self.assertTrue(SC.mark_off_text({"mark_off": PPF.stamp("Ana", "once", "medium")}).startswith("Sin marca"))


class Dialog(Base):
    def test_galeria_dos_pasos(self):
        import share_ui as SHU
        d = SHU.ShareDialog(None, "gallery", "Boda", 12, [_img()] * 4, self.cfg)
        self.assertEqual(d.steps.currentIndex(), 0)
        d._next()
        self.assertEqual(d.steps.currentIndex(), 1)
        d.set_profile("high")
        self.assertTrue(d.mark_btn.isEnabled())
        d.set_profile("maximum")
        self.assertFalse(d.mark_btn.isEnabled())                      # «Máxima» no se quita
        self.assertIn("Máxima", d.mark_why.text())
        d.set_profile("medium")
        d.expiry.setCurrentIndex(d.expiry.findData(7))
        d._next()
        self.assertEqual(d.result, {"kind": "gallery", "name": "Boda", "profile": "medium", "days": 7,
                                    "mark_scope": ""})

    def test_entrega_sin_eleccion(self):
        import share_ui as SHU
        d = SHU.ShareDialog(None, "delivery", "Boda", 5, [_img()], self.cfg)
        self.assertEqual(d.steps.currentIndex(), 1)                   # directo al paso 2
        self.assertEqual(list(d.cards), ["delivery"])
        d.set_profile("medium")
        self.assertEqual(d.profile, "delivery")
        self.assertTrue(d.mark_btn.isHidden())
        d._next()
        self.assertEqual(d.result["profile"], "delivery")
        self.assertTrue(d.result["comments"])                         # nueva: se puede comentar (D-247)

    def test_ir_a_ajustes_cierra_la_ventana(self):
        """La ventana tapa el programa: si no se cierra, «Cambiar en Ajustes ›» parece no hacer nada."""
        import share_ui as SHU
        from unittest import mock
        from PySide6.QtWidgets import QPushButton
        d = SHU.ShareDialog(None, "delivery", "Boda", 5, [_img()], self.cfg)
        d.show()
        b = next(b for b in d.findChildren(QPushButton) if "caducidad por defecto" in b.text())
        with mock.patch.object(SL, "open_settings") as go:
            b.click()
        go.assert_called_once_with("share", "expiry_delivery")
        self.assertFalse(d.isVisible())

    def test_entrega_comentar_o_solo_ver(self):
        import share_ui as SHU
        from PySide6.QtWidgets import QLabel
        d = SHU.ShareDialog(None, "delivery", "Boda", 5, [_img()], self.cfg)
        texts = " ".join(lb.text() for lb in d.findChildren(QLabel))
        self.assertIn("Puede ver, descargar y comentar", texts)       # dicho antes de crear el enlace
        self.assertIn("los ve cualquiera que tenga el enlace", texts)
        d.set_comments(False)                                         # «Solo ver»
        d._next()
        self.assertFalse(d.result["comments"])
        old = SHU.ShareDialog(None, "delivery", "Boda", 5, [_img()], self.cfg, was_view_only=True)
        self.assertFalse(old.comments)                                # ya era solo ver: sigue así
        self.assertIn("ya se compartió solo para ver", " ".join(lb.text() for lb in old.findChildren(QLabel)))
        old.set_comments(True)                                        # salvo que se elija
        old._next()
        self.assertTrue(old.result["comments"])
        g = SHU.ShareDialog(None, "gallery", "Boda", 5, [_img()], self.cfg)
        g.go(1)
        g._next()
        self.assertNotIn("comments", g.result)                        # solo en la entrega

    def test_quitar_la_marca_en_flow(self):
        import share_ui as SHU

        class View:
            cfg_dir = self.cfg

            def _drive(self_):
                d = FakeDrive()
                d.cfg = self.cfg
                return d
        s = SH.new_share({"shares": []}, "gallery", "Boda")
        SHU._apply(View(), s, {"profile": "medium", "days": 7, "mark_scope": "once"})
        self.assertEqual(s["protection"], PPF.NO_MARK)
        self.assertEqual(s["mark_off"]["scope"], "once")
        self.assertEqual(s["expiry_days"], 7)
        SHU._apply(View(), s, {"profile": "high", "days": 30, "mark_scope": ""})
        self.assertEqual(s["protection"], "high")
        self.assertNotIn("mark_off", s)


class Screen(Base):
    def setUp(self):
        super().setUp()
        import share_ui as SHU
        ln = self.links()
        now = time.time()
        ln.record("flow", "a", "gallery", "Boda Ana", "f1", "https://drive.google.com/a", protection="medium",
                  now=now - 25 * LD.DAY)
        ln.record("events", "/s", "delivery", "Entrega", "f2", "https://drive.google.com/b", protection="delivery")
        self.revoked = []

        class D:
            def unshare(self_, fid):
                self.revoked.append(fid)
                return 1
        self.scr = SHU.LinksScreen(self.cfg, drive_factory=D)
        self.scr.ask = lambda *a: True
        self.scr.info = lambda *a: None

    def test_tabla_aviso_y_acciones(self):
        scr = self.scr
        self.assertEqual(scr.table.rowCount(), 2)
        self.assertFalse(scr.warn.isHidden())
        self.assertIn("Boda Ana", scr.warn_text.text())
        self.assertEqual(scr.current()["title"], "Boda Ana")
        scr.extend("none")
        self.assertIsNone(self.links().find("flow", "a")["expires"])
        self.assertTrue(scr.warn.isHidden())
        scr.sel = self.links().find("events", "/s")["id"]
        scr.refresh()
        scr.revoke()
        self.assertEqual(self.revoked, ["f2"])
        self.assertIsNotNone(self.links().find("events", "/s")["revoked_at"])
        self.assertFalse(scr.b_revoke.isEnabled())
        scr.set_filter("revoked")
        self.assertEqual(scr.table.rowCount(), 1)

    def test_quitar_sin_red_queda_pendiente_y_se_dice(self):
        said = []
        self.scr.info = lambda t, x: said.append(x)

        class Off:
            def unshare(self_, fid):
                raise OSError("Sin conexión")
        self.scr.drive_factory = Off
        scr = self.scr
        scr.sel = self.links().find("events", "/s")["id"]
        scr.refresh()
        scr.revoke()
        rec = self.links().find("events", "/s")
        self.assertIsNone(rec["revoked_at"])                          # nunca se da por quitado
        self.assertEqual(LD.status(rec)["state"], "pending")
        self.assertIn("sigue abriéndose", said[-1])
        self.assertTrue(scr.b_revoke.isEnabled())                      # se puede volver a intentar
        LD.enforce_expiry(self.cfg, drive=type("D", (), {"unshare": lambda s, f: self.revoked.append(f) or 1})())
        self.assertIsNotNone(self.links().find("events", "/s")["revoked_at"])   # el reintento lo quita
        self.assertEqual(self.revoked, ["f2"])

    def test_la_caducidad_se_cumple_con_el_programa_abierto(self):
        import shell_wiring as SW
        self.assertLessEqual(SW.EXPIRY_EVERY_MS, 60 * 60 * 1000)
        src = open(SW.__file__, encoding="utf-8").read()
        self.assertIn("_expiry_timer.timeout.connect", src)

    def test_prorrogar_los_que_caducan(self):
        before = self.links().find("flow", "a")["expires"]
        self.scr.extend_expiring()
        self.assertAlmostEqual(self.links().find("flow", "a")["expires"], before + 30 * LD.DAY)

    def test_aviso_lleva_a_la_pantalla(self):
        opened = []
        SL.set_links_opener(lambda: opened.append(1) or True)
        self.addCleanup(SL.set_links_opener, None)
        n = [x for x in SL.notices(self.cfg) if x.id.startswith("links.expiring")]
        self.assertEqual(n[0].section, SL.LINKS)

        class S:
            def value(self, *a):
                return ""

            def setValue(self, *a):
                pass
        bar = SL.NoticeBar(S())
        bar.show_notices(n)
        self.assertEqual(bar.go.text(), "Ver los enlaces ›")
        bar._go()
        self.assertEqual(opened, [1])



class EventsDelivery(Base):
    def test_la_vista_del_cliente_ensena_las_fotos(self):
        """La vista previa del análisis son bytes o un archivo: antes se tomaba por una imagen y la vista salía vacía."""
        import types

        import cv2

        import share_ui as SHU
        jpg = cv2.imencode(".jpg", np.full((80, 120, 3), 90, np.uint8))[1].tobytes()
        path = os.path.join(self.tmp, "sesión ñ.jpg")
        with open(path, "wb") as f:
            f.write(jpg)

        def ph(**k):
            return types.SimpleNamespace(**{"keep": True, "path": "", "preview": b"", "preview_path": "", "thumb": b"", **k})
        photos = [ph(preview=jpg), ph(preview_path=path), ph(thumb=jpg), ph(path=path), ph(path="no está.jpg"), ph(keep=False, preview=jpg)]
        got = SHU.events_images(types.SimpleNamespace(photos=photos))
        self.assertEqual(len(got), 4)
        self.assertTrue(all(g.shape[2] == 3 for g in got))

    def test_entrega_un_clic_y_caducidad(self):
        import share_ui as SHU

        class St(dict):
            def value(self, k, d=""):
                return self.get(k, d)

            def setValue(self, k, v):
                self[k] = v
        out = os.path.join(self.tmp, "Editadas")

        class Main:
            s = St()

            def out_dir(self_):
                return out
        main = Main()
        self.assertEqual(SHU._last_days(main), "default")              # la de Ajustes la primera vez
        main.s[SHU.LAST_DAYS] = "none"
        self.assertIsNone(SHU._last_days(main))
        SHU.delivery_prompt = lambda m, c: False
        self.addCleanup(setattr, SHU, "delivery_prompt", None)
        self.assertFalse(SHU.events_before(main, {"kind": 1}))         # cancelar = no exportar
        SHU.delivery_prompt = lambda m, c: 7
        self.assertTrue(SHU.events_before(main, {"kind": 1}))
        self.links().record("events", os.path.normcase(os.path.abspath(out)), "delivery", "Boda", "f", "https://u")
        import library_ui as LU
        old = LU._cfg_dir
        LU._cfg_dir = lambda shell: self.cfg
        self.addCleanup(setattr, LU, "_cfg_dir", old)
        t0 = time.time()
        SHU.events_published(main, "https://u")
        exp = self.links().find("events", os.path.normcase(os.path.abspath(out)))["expires"]
        self.assertAlmostEqual(exp, t0 + 7 * LD.DAY, delta=60)
        self.assertFalse(hasattr(main, "_share_days"))


if __name__ == "__main__":
    unittest.main()
