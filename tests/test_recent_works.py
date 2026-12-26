"""«Últimos trabajos» (D-451): de dónde salen y su fecha, buscar por nombre y días, el panel y el inicio con la ventana real."""
import json
import os
import shutil
import tempfile
import time
import unittest
from datetime import date, datetime, timedelta
from unittest import mock

import tests._qt_env  # noqa: F401
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

import entitlements as EN
import recent_works as RW
import shell_welcome as W

TODAY = date(2026, 12, 24)               # jueves


def stamp(d: date, h: int = 12) -> float:
    return datetime(d.year, d.month, d.day, h).timestamp()


def doc(cfg, *parts, **d):
    p = os.path.join(cfg, *parts)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(d, f)
    return p


def session(folder: str, when: float) -> str:
    from PIL import Image
    w = os.path.join(folder, "Editadas", ".phootflow")
    os.makedirs(w)
    Image.new("RGB", (60, 40), (200, 90, 40)).save(os.path.join(folder, "a.jpg"))
    for n in ("analisis.json", "revision.json"):
        with open(os.path.join(w, n), "w") as f:
            f.write("{}")
        os.utime(os.path.join(w, n), (when, when))
    return folder


def pump(ok, secs=8.0):
    t = time.time()
    while time.time() - t < secs and not ok():
        QApplication.processEvents()
        time.sleep(.01)
    return ok()


class Tmp(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.cfg = os.path.join(self.dir, "cfg")


class Lista(Tmp):
    def test_de_todos_los_sitios_con_la_fecha_del_trabajo(self):
        now = time.time()
        p = doc(self.cfg, "vectores", "logo.pfvector", id="v1", name="Logo Café", modified=now - 50)
        os.utime(p, (now - 9e6, now - 9e6))                          # copiado o indexado: la fecha del archivo no cuenta
        doc(self.cfg, "diseños", "d1.json", id="d1", name="Cartel", modified=now - 100, w=10, h=10, elements=[])
        doc(self.cfg, "diseños", "marca.json", colors=[])           # no es un diseño
        doc(self.cfg, "engraving", "proyectos", "e1", "proyecto.pfengrave", id="e1", name="Placa", modified=now - 200)
        doc(self.cfg, "joyeria", "proyectos", "j1", "proyecto.pfjewel", id="j1", name="Anillo", modified=now - 300)
        s = session(os.path.join(self.dir, "Boda inventada"), now - 400)
        RW.note_session(self.cfg, s)
        RW.note_session(self.cfg, self.dir)                         # sin trabajo de Events: no entra
        gone = session(os.path.join(self.dir, "Se fue"), now)
        RW.note_session(self.cfg, gone)
        shutil.rmtree(gone)
        rows = RW.collect(self.cfg)
        self.assertEqual([(r.name, r.target) for r in rows], [("Logo Café", "vector"), ("Cartel", "graphics"), ("Placa", "ws:engraving"),
                                                              ("Anillo", "ws:jewelry"), ("Boda inventada", "events"), ("Se fue", "events")])
        self.assertEqual([r.name for r in rows if r.missing], ["Se fue"])
        self.assertAlmostEqual(rows[4].when, now - 400, delta=1)
        self.assertEqual(RW.picture(self.cfg, rows[4]), os.path.join(s, "a.jpg"))
        self.assertIsNone(RW.picture(self.cfg, rows[5]))

    def test_la_carpeta_dice_donde_se_trabajo(self):
        from workspace_context import project as PC
        s = session(os.path.join(self.dir, "Retratos"), 1000.0)
        RW.note_session(self.cfg, s)
        PC.note_use(s, "env:studio", now="2026-12-20T10:00:00")
        r, = RW.collect(self.cfg)
        self.assertEqual((r.target, r.sub), ("studio", r.sub))
        self.assertEqual(datetime.fromtimestamp(r.when).date(), date(2026, 12, 20))

    def test_buscar_y_fechas(self):
        mk = lambda n, d: W.Recent(n, "Vector", "vector", stamp(d), n)  # noqa: E731
        day = lambda k: TODAY - timedelta(days=k)  # noqa: E731
        rows = [mk("Logo Café Ñu", TODAY), mk("Cartel café", day(1)), mk("Lunes", day(3)), mk("Domingo", day(4)), mk("Viejo", day(40))]
        names = lambda rs: [r.name for r in rs]  # noqa: E731
        self.assertEqual([(k, len(v)) for k, v in RW.groups(rows, TODAY)], [("Hoy", 1), ("Ayer", 1), ("Esta semana", 1), ("Antes", 2)])
        self.assertEqual(names(RW.find(rows, "CAFE")), ["Logo Café Ñu", "Cartel café"])
        self.assertEqual(names(RW.find(rows, "nu cafe")), ["Logo Café Ñu"])
        self.assertEqual(names(RW.find(rows, "", RW.span("today", TODAY))), ["Logo Café Ñu"])
        self.assertEqual(names(RW.find(rows, "", RW.span("week", TODAY)))[-1], "Lunes")
        self.assertEqual(len(RW.find(rows, "", RW.span("month", TODAY))), 4)
        self.assertEqual(names(RW.find(rows, "cafe", RW.span("between", TODAY, TODAY, day(0)))), ["Logo Café Ñu"])
        self.assertEqual(names(RW.find(rows, "", RW.span("between", TODAY, day(3), day(4)))), ["Lunes", "Domingo"])   # al revés

    def test_dos_mil(self):
        for i in range(2000):
            doc(self.cfg, "vectores", f"{i}.pfvector", id=str(i), name=f"Dibujo {i}", modified=time.time() - i * 3600)
        rows = RW.collect(self.cfg)
        self.assertEqual(len(rows), 2000)
        t = time.perf_counter()
        for q in ("d", "di", "dibujo 19", ""):
            RW.groups(RW.find(rows, q, RW.span("month")))
        self.assertLess((time.perf_counter() - t) / 4, .1)


class Ventana(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import app as A
        cls.dir = tempfile.mkdtemp()
        cls.cfg = os.path.join(cls.dir, "cfg")
        now = time.time()
        import vector_model as VM
        cls.vec = os.path.join(cls.cfg, "vectores", "logo.pfvector")
        os.makedirs(os.path.dirname(cls.vec))
        VM.save(VM.new_document(400, 300, "Logo Café"), cls.vec)
        doc(cls.cfg, "vectores", "viejo.pfvector", id="v0", name="Viejo", modified=now - 40 * 86400)
        from engraving import model as EM, store as ES
        cls.job = EM.new_project("Placa")
        ES.save(cls.cfg, cls.job)
        cls.ses = session(os.path.join(cls.dir, "Boda inventada"), now - 3 * 86400)
        RW.note_session(cls.cfg, cls.ses)
        gone = session(os.path.join(cls.dir, "Se fue"), now)
        RW.note_session(cls.cfg, gone)
        shutil.rmtree(gone)
        cls.ps = [mock.patch.object(A, "CFG_DIR", cls.cfg), mock.patch.object(A.Main, "load_models", lambda s: None),
                  mock.patch.object(A.Main, "check_update", lambda s, m: None), mock.patch.object(A.Shell, "remember_start", False)]
        for p in cls.ps:
            p.start()
        A.make_app()
        cls.sh = A.Shell()
        cls.sh.resize(1500, 900)
        cls.sh.show()
        QApplication.processEvents()
        cls.c = cls.sh.recent_works

    @classmethod
    def tearDownClass(cls):
        cls.c.reader.stop()
        cls.sh.close()
        for p in cls.ps:
            p.stop()
        shutil.rmtree(cls.dir, True)

    def setUp(self):
        self.sh._ent = EN.Entitlements(None)
        self.sh.apply_rights()
        self.said = []
        p = mock.patch.object(self.c, "_tell", self.said.append)
        p.start()
        self.addCleanup(p.stop)
        self.addCleanup(self.c.close_panel)

    def panel(self):
        self.c.read = False
        QTest.mouseClick(self.c.button(), Qt.LeftButton)
        self.assertTrue(pump(lambda: self.c.read))
        return self.c.panel

    def shown(self):
        return [x if isinstance(x, str) else x.name for x in self.c.panel.model.items]

    def row(self, name):
        return next(r for r in self.c.all if r.name == name)

    def click(self, name):
        p = self.c.panel
        i = p.model.index(self.shown().index(name))
        p.list.scrollTo(i)
        QTest.mouseClick(p.list.viewport(), Qt.LeftButton, pos=p.list.visualRect(i).center())

    def test_panel_buscar_filtrar_y_abrir(self):
        self.sh.switch("graphics")
        p = self.panel()
        self.assertTrue(p.isVisible())
        self.assertEqual(self.shown()[0], "Hoy")
        self.assertEqual(set(self.shown()) - {"Hoy", "Ayer", "Esta semana", "Antes"}, {"Logo Café", "Placa", "Boda inventada", "Se fue", "Viejo"})
        QTest.keyClicks(p.e_find, "cafe")
        self.assertEqual(self.shown(), ["Hoy", "Logo Café"])
        QTest.keyClicks(p.e_find, "zzz")
        self.assertTrue(p.note.isVisible() and "ese nombre" in p.note.text())
        p.e_find.clear()
        p.set_period("today")
        self.assertNotIn("Viejo", self.shown())
        p.set_period("between")
        self.assertTrue(p.dates.isVisible())
        self.assertNotIn("Viejo", self.shown())                      # de fábrica, el último mes
        p.d_a.setDate(p.d_a.date().addMonths(-2))
        self.assertIn("Viejo", self.shown())
        p.set_period("all")
        self.click("Logo Café")
        self.assertFalse(p.isVisible())
        self.assertEqual((self.sh.env, os.path.normcase(self.sh.vector.path)), ("vector", os.path.normcase(self.vec)))
        self.panel()
        self.assertIn("GRAPHICS", self.c.panel.b_back.text().upper())     # con vuelta, como los atajos
        self.c.panel._go_back()
        self.assertEqual(self.sh.env, "graphics")

    def test_abre_un_espacio_y_una_sesion(self):
        self.panel()
        self.click("Placa")
        self.assertEqual(self.sh.env, "ws:engraving")
        self.assertEqual(self.sh._ws_views()["ws:engraving"].doc["id"], self.job["id"])
        self.panel()
        with mock.patch.object(self.sh.events, "open_session") as op:
            self.click("Boda inventada")
        self.assertEqual(os.path.normcase(op.call_args[0][0]), os.path.normcase(self.ses))

    def test_lo_que_falta_se_dice_y_sigue(self):
        self.panel()
        self.click("Se fue")
        self.assertIn("No se encuentra", self.said[0])
        self.panel()
        self.assertIn("Se fue", self.shown())

    def test_sin_licencia_con_candado(self):
        self.panel()
        env = self.sh.env
        r = self.row("Placa")
        with mock.patch("shell_shortcuts._access", return_value=(False, "No está en tu licencia.")):
            self.assertEqual(self.c.look(r), (True, "No está en tu licencia."))
            self.assertFalse(self.c.open(r))
        self.assertEqual((self.said, self.sh.env), (["No está en tu licencia."], env))

    def test_no_se_puede_guardar_y_me_quedo(self):
        self.panel()
        with mock.patch.object(self.sh.shortcuts, "_safe", return_value=False), mock.patch("shell_shortcuts.jump") as j:
            self.assertFalse(self.c.open(self.row("Logo Café")))
        j.assert_not_called()

    def test_en_todas_las_pantallas_y_estrecha(self):
        b = self.c.button()
        for env in ("events", "vector", "ws:engraving"):
            self.sh.switch(env)
            self.assertTrue(b.isVisible(), env)
        import history_ui as HU
        bar = HU.HistoryBar()
        wide = bar.minimumSizeHint().width()
        bar.set_narrow(True)
        self.assertEqual(bar.works.text(), "")
        self.assertLess(bar.minimumSizeHint().width(), wide)
        self.assertLess(bar.minimumSizeHint().width(), 420)

    def test_el_inicio_en_los_tres_estilos(self):
        import shell_welcome_host as WH
        for st in ("cards", "list", "search"):
            self.sh.s.setValue(W.STYLE_KEY, st)
            self.c.all, self.c.read = [], False
            WH.show(self.sh)
            w = self.sh.welcome
            self.assertEqual(w.recents, [])                              # primero la pantalla
            self.assertTrue(pump(lambda: bool(w.recents)), st)            # luego, la lista
            self.assertEqual({r.name for r, _c in w.work_items}, {"Logo Café", "Placa", "Boda inventada", "Se fue", "Viejo"})
            self.assertTrue(pump(lambda: self.c.pics.get(self.row("Boda inventada").path) is not None))
            self.assertTrue(w.more.isVisibleTo(w))
            QTest.mouseClick(w.more, Qt.LeftButton)
            self.assertTrue(self.c.panel.isVisible())
            self.c.close_panel()
        r, tile = next(x for x in w.work_items if x[0].name == "Logo Café")
        QTest.mouseClick(tile, Qt.LeftButton, pos=QPoint(20, 20))
        self.assertEqual(self.sh.env, "vector")

    def test_ctrl_k(self):
        from actions import bind as AB
        self.panel()
        names = [e[1] for e in AB.palette_entries()]
        self.assertTrue(any("Últimos trabajos" in n for n in names))
        self.assertTrue(any("Logo Café" in n for n in names))


if __name__ == "__main__":
    unittest.main()
