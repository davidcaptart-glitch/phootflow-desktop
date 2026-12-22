"""Tira «Historial ▴» (history_ui, maqueta C): resumen, tira, volver, ramas, hitos y la barra en el Shell."""
import json
import shutil
import tempfile
import time
import unittest

import tests._qt_env  # noqa: E402,F401  (offscreen y fuentes: la plataforma la fija la primera prueba que crea la QApplication)
from PySide6.QtWidgets import QApplication, QVBoxLayout, QWidget

import history_shell as HSH
import history_ui as HU


class FakeDoc:
    """El RecipeHistory de un módulo: token = (id, JSON del estado); rollback vuelve a ese estado."""

    def __init__(self):
        self.state = {"x": 0}

    def token(self):
        return ("doc1", json.dumps(self.state, sort_keys=True, separators=(",", ":")))

    def rollback(self, tok):
        self.state = json.loads(tok[-1])
        return True

    def describe(self):
        return "el diseño «Logo»"


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.cfg = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.cfg, True)
        self.addCleanup(HSH.stop)
        HSH.start(self.cfg, background=False, clean=False)
        from history import live as HL
        self.trk = HL.tracker("graphics")
        self.doc = FakeDoc()
        self.trk._hist = self.doc

    def act(self, label, **state):
        self.doc.state.update(state)
        self.trk.note(label=label)


class Datos(Base):
    def test_resumen_y_entradas(self):
        self.assertEqual(HU.summary(None), "Sin documento abierto")
        self.trk.current()
        for i in range(1, 4):
            self.act("Mover", x=i)
        fid, _ = self.trk.current()
        st = HSH.store()
        st.add_milestone(fid, "Primera", None)
        tl = st.timeline(fid)
        s = HU.summary(tl)
        self.assertTrue(s.startswith("Principal · 3 acciones · última: Mover ("), s)
        es = HU.entries(tl, "session")
        self.assertEqual(es[0]["kind"], "group")
        items = [e for e in es if e["kind"] == "item"]
        self.assertEqual(len(items), 3)
        self.assertTrue(items[-1]["item"]["current"])                     # lo nuevo a la derecha
        self.assertEqual(es[-1], {"kind": "mark", "type": "milestone", "label": "Primera", "note": "",
                                  "id": items[-1]["item"]["id"]})
        self.assertFalse(any(e["kind"] == "group" for e in HU.entries(tl, "all")))

    def test_dia(self):
        now = time.mktime((2026, 12, 22, 16, 0, 0, 0, 0, -1))
        self.assertEqual(HU.day_label(now - 3600, now), "Hoy · 15:00")
        self.assertEqual(HU.day_label(now - 86400, now), "Ayer · 16:00")
        self.assertEqual(HU.day_label(now - 5 * 86400, now), "17/12 · 16:00")


class Tira(Base):
    def strip(self):
        s = HU.HistoryStrip(self.cfg)
        s._ask = lambda *a: True
        s._info = lambda t: self.infos.append(t)
        s._ask_text = lambda *a, **k: "Versión cliente"
        self.infos = []
        s.load("graphics")
        return s

    def test_vacia(self):
        s = self.strip()
        self.assertEqual(s.scroll.widget().findChildren(HU.Card), [])
        self.assertFalse(s.b_mile.isEnabled() and s.tl and s.tl.get("sessions"))

    def test_volver_deshacer_y_rama(self):
        self.trk.current()
        for i in range(1, 4):
            self.act(f"Paso {i}", x=i)
        s = self.strip()
        cards = s.scroll.widget().findChildren(HU.Card)
        self.assertEqual([c.it["label"] for c in cards], ["Paso 1", "Paso 2", "Paso 3"])
        self.assertTrue(cards[-1].it["current"])
        self.assertTrue(s.goto(cards[0].it["id"]))                    # «Volver aquí» con el rollback del módulo
        self.assertEqual(self.doc.state, {"x": 1})
        s.refresh()                                                   # «Volver aquí» es un paso más: nada se pierde
        self.assertEqual(len(s.scroll.widget().findChildren(HU.Card)), 4)
        # deshacer (sale atenuado, se rehace) + algo nuevo = «Alternativa n» privada
        self.assertTrue(self.trk.undo())
        s.refresh()
        self.assertTrue(any(c.it["undone"] for c in s.scroll.widget().findChildren(HU.Card)))
        self.act("Color", x=9)
        s.refresh()
        names = [s.chips.itemAt(i).widget().text() for i in range(s.chips.count())]
        self.assertEqual(names[0], "Principal")
        self.assertTrue(any(n.startswith("Alternativa") for n in names), names)
        bid = s.branch_from(cards[1].it["id"])                           # «Rama desde aquí» con nombre
        self.assertIsNotNone(bid)
        self.assertEqual(self.doc.state, {"x": 2})
        st = HSH.store()
        b = next(b for b in st.branches(s.fid) if b["id"] == bid)
        self.assertEqual(b["name"], "Versión cliente")
        self.assertFalse(b["private"])
        self.assertTrue(s.checkout(next(b["id"] for b in st.branches(s.fid) if b["is_main"])))

    def test_hito_y_borrar_rama(self):
        self.trk.current()
        self.act("A", x=1)
        self.act("B", x=2)
        s = self.strip()
        aid = s.milestone()
        self.assertIsNotNone(aid)
        marks = s.scroll.widget().findChildren(HU.Mark)
        self.assertEqual([m.m["label"] for m in marks], ["Versión cliente"])
        s.remove_milestone(marks[0].m["id"])
        self.assertEqual(s.scroll.widget().findChildren(HU.Mark), [])
        main = next(b for b in HSH.store().branches(s.fid) if b["is_main"])
        self.assertFalse(s.delete_branch(main))
        self.assertIn("principal", self.infos[-1])
        first = s.scroll.widget().findChildren(HU.Card)[0].it["id"]
        bid = s.branch_from(first, "Otra")
        other = next(b for b in HSH.store().branches(s.fid) if b["id"] == bid)
        s.checkout(main["id"])
        self.assertTrue(s.delete_branch(other))
        self.assertNotIn(bid, [b["id"] for b in HSH.store().branches(s.fid)])

    def test_comparar_rama_con_ahora(self):
        """H3: la cabeza de otra rama frente a lo de ahora; «Cambiar a esta rama» y «Traer su estado aquí»."""
        from unittest import mock
        from PySide6.QtGui import QColor, QImage
        from PySide6.QtCore import QBuffer, QByteArray, QIODevice
        from PySide6.QtWidgets import QPushButton

        def png(c):
            img = QImage(8, 8, QImage.Format_RGB32)
            img.fill(QColor(c))
            ba = QByteArray()
            buf = QBuffer(ba)
            buf.open(QIODevice.WriteOnly)
            img.save(buf, "PNG")
            return bytes(ba)

        self.trk.current()
        self.act("A", x=1)
        self.act("B", x=2)
        s = self.strip()
        st = HSH.store()
        first = s.scroll.widget().findChildren(HU.Card)[0].it["id"]
        bid = s.branch_from(first, "Otra")
        self.act("C", x=7)
        main = next(b for b in st.branches(s.fid) if b["is_main"])
        s.checkout(main["id"])
        other = next(b for b in st.branches(s.fid) if b["id"] == bid)
        for aid, c in ((other["head"], "red"), (main["head"], "blue")):
            st.set_thumb(aid, png(c))
        s.refresh()
        pressed = []

        def run(d, label):
            b = next(x for x in d.findChildren(QPushButton) if x.text() == label)
            pressed.append(d.windowTitle())
            b.click()
            return 1
        with mock.patch.object(HU.QDialog, "exec", lambda d: run(d, "Traer su estado aquí")):
            s.compare_branch(other)
        self.assertEqual(pressed, ["«Otra» frente a lo de ahora"])
        self.assertEqual(self.doc.state, {"x": 7})                      # su estado, en la principal
        self.assertEqual(st.active(s.fid)["id"], main["id"])
        st.set_thumb(st.active(s.fid)["cursor"], png("red"))             # «Volver a…» es un paso nuevo
        s.refresh()
        with mock.patch.object(HU.QDialog, "exec", lambda d: run(d, "Cambiar a esta rama")):
            s.compare_branch(other)
        self.assertEqual(st.active(s.fid)["id"], bid)

    def test_grupos_y_espacio(self):
        self.trk.current()
        self.act("A", x=1)
        s = self.strip()
        s.set_group("hour")
        self.assertTrue(s.seg["hour"].isChecked())
        s.set_group("all")
        self.assertIn("Ajustes ›", s.space.text())


class EnElShell(Base):
    def test_barra_solo_en_modulos_con_historial(self):
        from PySide6.QtWidgets import QWidget
        shell = QWidget()
        col = QVBoxLayout(shell)
        host = HU.install(shell, col, self.cfg)
        work = QWidget()                      # lo que el Shell añade después (la zona de trabajo) va encima
        col.addWidget(work, 1)
        shell.resize(900, 600)
        shell.show()
        host.on_switch("library")
        self.assertTrue(host.bar.isVisible())                              # la barra, siempre (Colaboración)
        self.assertFalse(host.bar.btn.isVisible())                         # «Historial ▴», no
        self.assertTrue(host.bar.collab.isVisible())
        self.assertFalse(host._poll.isActive())
        host.on_switch("graphics")
        self.assertTrue(host.bar.isVisible())
        self.assertEqual(col.indexOf(host.bar), col.count() - 1)
        self.assertTrue(host._poll.isActive())
        self.assertEqual(host.bar.sum.text(), "Principal · aún no hay acciones")
        self.trk.current()
        self.act("Mover", x=1)
        host.refresh()
        self.assertIn("1 acción ·", host.bar.sum.text())                       # singular
        host.toggle()
        self.assertTrue(host.strip.isVisible())
        self.assertGreater(host.strip.width(), 300)
        host.on_switch("library")
        self.assertFalse(host.strip.isVisible())
        self.assertFalse(host.bar.btn.isVisible())
        shell.close()

    def test_proponer_al_cliente(self):
        from PySide6.QtWidgets import QWidget
        shell = QWidget()
        col = QVBoxLayout(shell)
        host = HU.install(shell, col, self.cfg)
        col.addWidget(QWidget(), 1)
        shell.resize(1400, 800)
        shell.show()
        self.addCleanup(shell.close)
        host.on_switch("graphics")
        self.trk.current()
        self.act("Mover", x=1)
        host.toggle()
        self.assertFalse(host.strip.b_prop.isHidden())                     # Studio, Graphics y Vector
        sheet = host.propose()
        self.assertFalse(host.strip.isVisible())
        self.assertTrue(sheet.isVisible())
        self.assertEqual(sheet.mode, "prepare")
        self.assertLess(sheet.geometry().bottom(), host.bar.mapTo(shell, host.bar.rect().topLeft()).y())
        host.on_switch("edits")
        self.assertFalse(sheet.isVisible())
        host.toggle()
        self.assertTrue(host.strip.b_prop.isHidden())                       # en Edits, no

    def test_accion_registrada(self):
        import actions.registry as R
        R.load_builtin()
        a = R.get("shell.history.toggle")
        self.assertEqual(a.keys, ("Ctrl+Alt+Z",))
        self.assertFalse([c for c in R.conflicts() if "Ctrl+Alt+Z" in str(c)])


if __name__ == "__main__":
    unittest.main()
