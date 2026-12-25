"""NIGHTLIFE STUDIO N1: catálogo y puerta de derechos, evento nocturno, sesiones de Events enlazadas e importadas
(workspaces.photo_sessions), almacén y la vista. Sin fotos reales ni red."""
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401  (offscreen + fuentes de Windows)

from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])

from PIL import Image  # noqa: E402

import derechos as D  # noqa: E402
import entitlements as EN  # noqa: E402
import nightlife.model as NM  # noqa: E402
import workspaces as W  # noqa: E402
from nightlife.store import STORE  # noqa: E402
from workspaces import photo_sessions as PS  # noqa: E402

PHOTO = {D.EVENTS: None, D.STUDIO: None, D.EDITS: None}


class Tmp(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.cfg = os.path.join(self.dir, "cfg")

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def photo(self, folder, name, color=(20, 20, 40)):
        os.makedirs(folder, exist_ok=True)
        p = os.path.join(folder, name)
        Image.new("RGB", (40, 30), color).save(p)
        return p


class TestCatalogo(unittest.TestCase):
    def test_complemento_de_photography_e_incluido_en_complete(self):
        cat = D.catalog_v1()
        self.assertEqual(D.workspace_offer(cat, "WS-NIGHTLIFE"), {"PF-PHO": "opcional", "PF-ALL": "incluido"})
        p = cat["productos"]["WS-NIGHTLIFE"]
        self.assertEqual(p["categoria"], D.WORKSPACE)
        self.assertFalse(p["vendible"])     # sin looks nocturnos todavía: no se vende
        self.assertEqual(p["requiere"], [D.EVENTS, D.STUDIO, D.EDITS])
        self.assertIn(D.WS_NIGHTLIFE_ACCESS, {g for g, _, _ in D.GRANTS})

    def test_resolver(self):
        cat = D.catalog_v1()

        def con(p):
            return {"id": p, "producto": p, "composicion_id": f"{p}@1", "estado": "activa", "inicio": None,
                    "fin_periodo": None, "gracia_hasta": None}
        r = D.resolve({"estado": "activa"}, [con("PF-PHO"), con("WS-NIGHTLIFE")], [], cat, 0)
        self.assertIn(D.WS_NIGHTLIFE_ACCESS, r["derechos"])
        r = D.resolve({"estado": "activa"}, [con("PF-DES"), con("WS-NIGHTLIFE")], [], cat, 0)
        self.assertEqual(r["latentes"], [D.WS_NIGHTLIFE_ACCESS])     # DESIGN no lo admite
        r = D.resolve({"estado": "activa"}, [con("PF-ALL")], [], cat, 0)
        self.assertIn(D.WS_NIGHTLIFE_ACCESS, r["derechos"])


class TestPuerta(unittest.TestCase):
    def setUp(self):
        self.ws = W.get("nightlife")

    def test_registro(self):
        self.assertEqual(self.ws.grant, D.WS_NIGHTLIFE_ACCESS)
        self.assertEqual(self.ws.product, "WS-NIGHTLIFE")
        self.assertEqual(self.ws.requires, ("events", "studio", "edits"))
        self.assertEqual(self.ws.file_ext, NM.EXT)
        self.assertIn(self.ws, W.all_workspaces())
        self.assertIs(self.ws.view_class().__name__ == "NightlifeView", True)

    def test_puerta(self):
        self.assertTrue(W.access(self.ws, EN.Entitlements(None)).ok)            # token v1: todo
        self.assertTrue(W.access(self.ws, EN.Entitlements(dict(PHOTO, **{D.WS_NIGHTLIFE_ACCESS: None}))).ok)
        acc = W.access(self.ws, EN.Entitlements(PHOTO))
        self.assertFalse(acc.ok)
        self.assertEqual(acc.missing, [D.WS_NIGHTLIFE_ACCESS])
        self.assertIn("PHOOTFLOW PHOTOGRAPHY", acc.message)
        # con el derecho del workspace pero sin EDITS no entra: es un entorno que usa
        acc = W.access(self.ws, EN.Entitlements({D.WS_NIGHTLIFE_ACCESS: None, D.EVENTS: None, D.STUDIO: None}))
        self.assertFalse(acc.ok)
        self.assertEqual(acc.missing, [D.EDITS])
        self.assertTrue(EN.Entitlements(None).allowed(D.WS_NIGHTLIFE_ACCESS))


class TestEvento(unittest.TestCase):
    def test_nuevo_y_saneado(self):
        d = NM.new_event("Fin de año", "festival", "2026-12-31")
        self.assertEqual((d["type"], d["date"], d["format"]), ("festival", "2026-12-31", NM.FORMAT))
        self.assertEqual(len(NM.EVENT_TYPES), 14)
        bad = NM.normalize(dict(d, type="opera", date="2026-02-30", end_date="2026-12-01",
                                venue="no", artists=[{"name": ""}, {"name": "X", "role": "?", "start": "25:00"}],
                                photographers=["Ana", " ", "Luis"], tags=["Techno", "techno"]))
        self.assertEqual(bad["type"], NM.DEFAULT_TYPE)
        self.assertEqual(bad["date"], "")
        self.assertEqual(bad["venue"], {"name": "", "room": "", "location": ""})
        self.assertEqual(len(bad["artists"]), 1)
        self.assertEqual((bad["artists"][0]["role"], bad["artists"][0]["start"]), ("artist", ""))
        self.assertEqual(bad["photographers"], ["Ana", "Luis"])
        self.assertEqual(bad["tags"], ["techno"])
        e = NM.normalize(dict(d, end_date="2026-12-30"))     # termina antes de empezar
        self.assertEqual(e["end_date"], "")
        self.assertEqual(NM.normalize(json.loads(json.dumps(d))), d)

    def test_otro_formato_o_mas_nuevo(self):
        with self.assertRaises(ValueError):
            NM.normalize({"format": "phootflow-tattoo"})
        with self.assertRaises(ValueError):
            NM.normalize({"format": NM.FORMAT, "version": NM.VERSION + 1})

    def test_conserva_lo_de_fases_siguientes(self):
        d = NM.normalize(dict(NM.new_event(), galleries=[{"id": "g1"}, "x"], deliveries=[{"a": 1}],
                              privacy={"private": True, "minors": True}))
        self.assertEqual(d["galleries"], [{"id": "g1"}])
        self.assertEqual(d["deliveries"], [{"a": 1}])
        self.assertTrue(d["privacy"]["private"] and d["privacy"]["minors"])

    def test_artistas_y_horario(self):
        d = NM.new_event()
        a = NM.add_artist(d, "Dj Uno", "dj", "23:30", "01:00", "Sala 2")
        NM.set_item(d, "artists", a["id"], start="99:99", stage="Principal")
        self.assertEqual((a["start"], a["stage"], a["role"]), ("", "Principal", "dj"))
        with self.assertRaises(ValueError):
            NM.add_artist(d, "  ")
        for label, t in (("Cierre", "05:00"), ("Apertura", "23:00"), ("Cabeza de cartel", "02:00"),
                         ("Sin hora", "")):
            NM.add_slot(d, label, t)
        self.assertEqual([s["label"] for s in NM.sorted_schedule(d)],
                         ["Apertura", "Cabeza de cartel", "Cierre", "Sin hora"])   # la noche cruza medianoche
        self.assertTrue(NM.remove_item(d, "artists", a["id"]))
        self.assertFalse(NM.remove_item(d, "artists", a["id"]))

    def test_buscar(self):
        rows = [{"name": "Apertura", "venue": "Sala Apolo", "date": "2026-10-01", "type": "club"},
                {"name": "Cierre", "venue": "", "date": "2026-12-31", "type": "festival"}]
        self.assertEqual(len(NM.search(rows, "")), 2)
        self.assertEqual([r["name"] for r in NM.search(rows, "apolo")], ["Apertura"])
        self.assertEqual([r["name"] for r in NM.search(rows, "FESTIVAL")], ["Cierre"])
        self.assertEqual([r["name"] for r in NM.search(rows, "2026-12")], ["Cierre"])

    def test_nombre_de_carpeta(self):
        d = NM.new_event('Noche: "Techno" / Live?', date="2026-12-31")
        self.assertEqual(NM.import_folder_name(d, "Ana"), "2026-12-31 Noche Techno  Live - Ana")


class TestSesiones(Tmp):
    def test_enlazar_no_toca_nada_y_cuenta(self):
        s_dir = os.path.join(self.dir, "sesion")
        for n in ("DSC1.jpg", "DSC2.jpg"):
            self.photo(s_dir, n)
        before = sorted(os.listdir(s_dir))
        d = NM.new_event()
        s = NM.link_session(d, s_dir, photographer="Ana")
        self.assertIs(NM.link_session(d, s_dir + os.sep), s)          # la misma carpeta no se repite
        self.assertEqual(d["photographers"], ["Ana"])
        self.assertEqual(sorted(os.listdir(s_dir)), before)
        st = NM.session_stats(s)
        self.assertEqual((st["exists"], st["photos"], st["analyzed"], st["exported"]), (True, 2, 0, 0))
        self.assertEqual(st["out"], os.path.join(s_dir, "Editadas"))
        # lo que deja Events: análisis, revisión (conservar/descartar) y exportadas
        work = os.path.join(s_dir, "Editadas", ".phootflow")
        os.makedirs(work)
        with open(os.path.join(work, "analisis.json"), "w", encoding="utf-8") as f:
            json.dump({"DSC1.jpg": {"sig": "x", "data": {}}, "DSC2.jpg": {"sig": "y", "data": {}}}, f)
        with open(os.path.join(work, "revision.json"), "w", encoding="utf-8") as f:
            json.dump({"_meta": {"reviewed": 2}, "DSC1.jpg": {"keep": True, "reviewed": True},
                       "DSC2.jpg": {"keep": False, "reviewed": True}}, f)
        with open(os.path.join(work, "exportadas.txt"), "w", encoding="utf-8") as f:
            f.write("DSC1\n")
        st = NM.session_stats(s)
        self.assertEqual((st["analyzed"], st["kept"], st["reviewed"], st["exported"]), (2, 1, 2, 1))
        steps = {x["key"]: x["state"] for x in NM.pipeline(d)}
        self.assertEqual(steps["photos"], "done")
        self.assertEqual(steps["analysis"], "done")
        self.assertEqual(steps["export"], "done")
        self.assertEqual(steps["look"], "done")
        self.assertNotEqual(steps["delivery"], "unavailable")
        # desaparece la carpeta: se avisa, no se borra la sesión
        shutil.rmtree(s_dir)
        t = NM.totals([NM.session_stats(s)])
        self.assertEqual((t["missing"], t["photos"]), (1, 0))
        self.assertTrue(NM.unlink_session(d, s["id"]))
        self.assertEqual(d["sessions"], [])

    def test_salida_del_archivo_de_sesion(self):
        import session_file as SF
        s_dir = os.path.join(self.dir, "s")
        self.photo(s_dir, "a.jpg")
        out = os.path.join(self.dir, "fuera", "Entregas")
        os.makedirs(out)
        SF.write(s_dir, out)
        s = PS.clean({"folder": s_dir})
        self.assertEqual(os.path.normcase(PS.out_dir(s)), os.path.normcase(out))
        self.assertTrue(PS.open_target(s).endswith(SF.EXT))

    def test_no_enlaza_lo_que_no_existe(self):
        with self.assertRaises(ValueError):
            NM.link_session(NM.new_event(), os.path.join(self.dir, "no"))

    def test_importar_copia_sin_tocar_el_origen(self):
        card = os.path.join(self.dir, "tarjeta")
        dcim = os.path.join(card, "DCIM", "100MSDCF")
        self.photo(dcim, "DSC1.jpg")
        self.photo(dcim, "DSC2.jpg", (200, 0, 0))
        with open(os.path.join(dcim, "DSC1.xmp"), "w") as f:
            f.write("<x/>")
        with open(os.path.join(dcim, "leeme.txt"), "w") as f:
            f.write("no es una foto")
        self.photo(os.path.join(card, ".phootflow"), "cache.jpg")      # ocultas y de PhootFlow: fuera
        src_before = {n: os.path.getsize(os.path.join(dcim, n)) for n in os.listdir(dcim)}
        dest = os.path.join(self.dir, "evento", "noche")
        seen = []
        rep = PS.import_photos(card, dest, progress=lambda a, b: seen.append((a, b)))
        self.assertEqual((rep["copied"], rep["skipped"], rep["errors"]), (3, 0, []))
        self.assertEqual(sorted(os.listdir(dest)), ["DSC1.jpg", "DSC1.xmp", "DSC2.jpg"])
        self.assertEqual({n: os.path.getsize(os.path.join(dcim, n)) for n in os.listdir(dcim)}, src_before)
        self.assertEqual(seen[-1], (3, 3))
        # otra vez: lo idéntico se salta
        rep = PS.import_photos(card, dest)
        self.assertEqual((rep["copied"], rep["skipped"]), (0, 3))
        # otra tarjeta con un DSC1 distinto: entra con otro nombre y su .xmp le sigue
        card2 = os.path.join(self.dir, "tarjeta2")
        self.photo(card2, "DSC1.jpg", (0, 200, 0))
        with open(os.path.join(card2, "DSC1.xmp"), "w") as f:
            f.write("<y/>")
        rep = PS.import_photos(card2, dest)
        self.assertEqual((rep["copied"], rep["renamed"]), (2, 2))
        self.assertIn("DSC1-2.jpg", os.listdir(dest))
        self.assertIn("DSC1-2.xmp", os.listdir(dest))
        self.assertFalse([n for n in os.listdir(dest) if n.endswith(".part")])

    def test_importar_cancelado(self):
        card = os.path.join(self.dir, "t")
        for i in range(5):
            self.photo(card, f"F{i}.jpg")
        n = [0]

        def cancel():
            n[0] += 1
            return n[0] > 2
        rep = PS.import_photos(card, os.path.join(self.dir, "d"), cancel=cancel)
        self.assertEqual(rep["copied"], 2)
        self.assertEqual(len(os.listdir(card)), 5)


class TestAlmacen(Tmp):
    def test_guardar_versiones_papelera(self):
        d = NM.new_event("Noche")
        NM.add_artist(d, "DJ", "dj")
        STORE.save(self.cfg, d)
        rows = STORE.list_projects(self.cfg)
        self.assertEqual(rows[0]["name"], "Noche")
        self.assertEqual(rows[0]["artists"], 1)
        self.assertEqual(STORE.load(self.cfg, d["id"])["artists"][0]["name"], "DJ")
        self.assertTrue(STORE.path_of(self.cfg, d["id"]).endswith(NM.EXT))
        self.assertTrue(os.path.isdir(os.path.join(self.cfg, "nightlife", "proyectos")))
        folder = STORE.delete(self.cfg, d["id"])
        self.assertEqual(STORE.list_projects(self.cfg), [])
        STORE.restore_deleted(self.cfg, folder)
        self.assertEqual(STORE.load(self.cfg, d["id"])["name"], "Noche")


class TestVista(Tmp):
    def setUp(self):
        super().setUp()
        import nightlife.view as NV
        self.NV = NV
        ini = os.path.join(self.dir, "n.ini")
        real, NV.QSettings = NV.QSettings, lambda *a: QSettings(ini, QSettings.IniFormat)   # nunca los de verdad
        try:
            self.v = NV.NightlifeView(self.cfg)
        finally:
            NV.QSettings = real

    def tearDown(self):
        self.v.shutdown()
        self.v.deleteLater()
        super().tearDown()

    def test_version_que_no_se_guarda_no_dice_que_si(self):
        from unittest import mock
        v = self.v
        doc = NM.new_event("Noche", "club", "2026-12-31")
        STORE.save(self.cfg, doc)
        v.open_event(doc["id"])
        full = OSError(28, "No space left on device")
        with mock.patch.object(self.NV.QInputDialog, "getText", return_value=("Antes", True)):
            with mock.patch.object(STORE, "snapshot", side_effect=full):
                v.save_version()
            self.assertIn("No se pudo guardar la versión", v.saved_lbl.text())
            self.assertNotIn("space left", v.saved_lbl.text())
            v.doc["name"] = "Otra"
            v._changed("Cambiar el nombre")
            with mock.patch.object(STORE, "save", side_effect=full):
                v.save_version()
            self.assertIn("No se pudo guardar", v.saved_lbl.text())
            v.save_version()
        self.assertEqual(v.saved_lbl.text(), "Versión guardada")

    def test_ficha_deshacer_y_guardar(self):
        v = self.v
        doc = NM.new_event("Noche", "club", "2026-12-31")
        STORE.save(self.cfg, doc)
        v._set_doc(doc)
        self.assertFalse(v.frame.is_locked("look"))                         # nada «Próximamente»: los presets son los de Events
        v._set_field("venue.name", "Sala Apolo")
        v._set_field("photographers", "Ana, Luis")
        v._set_field("date", "2026-02-30")      # no existe: se queda la que había y se avisa
        self.assertEqual(v.doc["date"], "2026-12-31")
        self.assertTrue(v.e_warn.text())
        v.c_minors.setChecked(True)
        self.assertTrue(v.doc["privacy"]["minors"])
        self.assertIn("menores", v.p_warn.text())
        v.save_now()
        saved = STORE.load(self.cfg, doc["id"])
        self.assertEqual((saved["venue"]["name"], saved["photographers"]), ("Sala Apolo", ["Ana", "Luis"]))
        v.undo()
        self.assertFalse(v.doc["privacy"]["minors"])
        v.undo()
        self.assertEqual(v.doc["photographers"], [])

    def test_tablas_y_sesiones(self):
        v = self.v
        doc = NM.new_event("Noche")
        s_dir = os.path.join(self.dir, "s")
        self.photo(s_dir, "a.jpg")
        NM.link_session(doc, s_dir, photographer="Ana")
        NM.add_artist(doc, "DJ Uno", "dj", "23:30")
        v._set_doc(doc)
        self.assertEqual(v.t_art.rowCount(), 1)
        self.assertEqual(v.t_art.cellWidget(0, 1).currentData(), "dj")
        v.t_art.item(0, 2).setText("26:00")          # hora imposible: queda vacía
        self.assertEqual(v.doc["artists"][0]["start"], "")
        v.show_section("photos")
        self.assertEqual(v.frame.current(), "photos")
        self.assertEqual((v.t_sess.rowCount(), v.t_sess.item(0, 2).text()), (1, "1"))
        self.assertIn("1 foto ", v.p_summary.text())
        # duplicar para otra noche: ficha y artistas sí, sesiones no
        v.duplicate_event()
        self.assertNotEqual(v.doc["id"], doc["id"])
        self.assertEqual((len(v.doc["artists"]), v.doc["sessions"]), (1, []))
        self.assertEqual(len(STORE.list_projects(self.cfg)), 2)

    def test_hecha_con_el_kit(self):
        from workspaces import registry as R
        from workspaces import view_kit as VK
        v = self.v
        self.assertIsInstance(v.frame, VK.WorkspaceFrame)
        self.assertEqual(v.frame.keys()[:3], ["panel", "event", "photos"])
        planned = [w for w, _, st in R.get("nightlife").workflows if st == "planned"]
        self.assertEqual(list(planned), [])                    # nada que se vea y no funcione
        self.assertTrue(all(v.frame.is_locked(w) for w in planned))
        self.assertEqual(v.frame.current(), "panel")
        self.assertFalse(v.nav.item(1).flags() & self.NV.Qt.ItemIsEnabled)   # sin evento, Evento apagado
        self.assertTrue(v.p_empty.isVisibleTo(v.p_page) or not v.doc)
        v._set_doc(NM.new_event("Noche"))
        self.assertTrue(v.nav.item(1).flags() & self.NV.Qt.ItemIsEnabled)
        self.assertEqual(v.p_page.h1.text(), "Noche")
        v.show_section("event")
        self.assertEqual(v.frame.current(), "event")
        v.show_section("look")                       # no es una página: no se entra
        self.assertEqual(v.frame.current(), "event")

    def test_sin_estilos_propios(self):
        import re
        path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "nightlife", "view.py")
        with open(path, encoding="utf-8") as fh:
            src = fh.read()
        self.assertNotIn("setStyleSheet", src)
        code = "\n".join(line.split("#", 1)[0] for line in src.splitlines())
        self.assertIsNone(re.search(r"[\"']#[0-9A-Fa-f]{6}", code))
        self.assertNotRegex(src, r"\bnt(Bar|Nav|Name|Title|Warn|Empty)\b")


if __name__ == "__main__":
    unittest.main()
