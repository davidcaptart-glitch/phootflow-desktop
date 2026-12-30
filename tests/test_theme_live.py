"""De noche a día sin cerrar nada (`theme_live`, D-536): con la ventana de verdad abierta tiene que quedar igual que si se hubiera abierto así,
volver igual, y no tocar el trabajo. Lo que se guarda o se exporta nunca depende del aspecto."""
import ast
import glob
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QIcon, QPixmap
from PySide6.QtWidgets import QApplication, QLabel, QListWidget, QListWidgetItem, QPushButton, QTableWidget, QTableWidgetItem, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget

import icons as I
import theme as T
import theme_live as TL
from tests.shell_frame_case import FrameCase, pump

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class LiveCase(FrameCase):
    def tearDown(self):
        TL.switch(T.NIGHT)


class Valores(unittest.TestCase):
    def test_every_colour_goes_and_comes_back(self):
        """Cada color del tema es distinto en su tema: así se sabe cuál es y cuál le toca en el otro."""
        for t in T.THEMES:
            vals = [T.of(n, t).lower() for n in T._NAMES]
            self.assertEqual(len(vals), len(set(vals)), t)
        for n in T._NAMES:
            a, b = T.of(n, T.NIGHT), T.of(n, T.DAY)
            self.assertEqual((T.moved(f"color: {a};", T.NIGHT, T.DAY).lower(), T.moved(f"color: {b};", T.DAY, T.NIGHT).lower()),
                             (f"color: {b};".lower(), f"color: {a};".lower()), n)
        self.assertEqual(T.moved("color: #123456; background: url(x.png)", T.NIGHT, T.DAY), "color: #123456; background: url(x.png)")

    def test_a_veil_follows(self):
        self.assertEqual(T.moved(T.veil(T.of("WARN", T.NIGHT), .15), T.NIGHT, T.DAY), T.veil(T.of("WARN", T.DAY), .15))


class EnVivo(LiveCase):
    def test_icons_labels_and_sheets(self):
        b, lb = QPushButton(), QLabel()
        b.setIcon(QIcon(I.pixmap("gear", 18, T.TEXT)))
        b.setStyleSheet(f"color: {T.TEXT}; border: 1px solid {T.LINE};")
        lb.setPixmap(I.pixmap("gear", 18, T.TEXT))
        was = b.icon().pixmap(18, 18).toImage(), lb.pixmap().toImage(), b.styleSheet()
        TL.switch(T.DAY)
        self.assertEqual(b.styleSheet(), f"color: {T.TEXT}; border: 1px solid {T.LINE};")
        fresh = QLabel()
        fresh.setPixmap(I.pixmap("gear", 18, T.TEXT))
        self.assertEqual(lb.pixmap().toImage(), fresh.pixmap().toImage())
        self.assertNotEqual(b.icon().pixmap(18, 18).toImage(), was[0])
        TL.switch(T.NIGHT)
        TL.switch(T.DAY)
        TL.switch(T.NIGHT)                                 # varias veces: nada se va corriendo
        self.assertEqual((b.icon().pixmap(18, 18).toImage(), lb.pixmap().toImage(), b.styleSheet()), was)
        self.assertIsInstance(lb.pixmap(), QPixmap)

    def test_first_what_is_seen_and_the_rest_at_once_if_it_shows(self):
        """El botón: lo que está a la vista, ya; lo demás, por trozos, o en el momento en que se vaya a enseñar."""
        box = QWidget()
        lay = QVBoxLayout(box)
        seen, hid = QLabel("a"), QLabel("b")
        for w in (seen, hid):
            w.setStyleSheet(f"color: {T.TEXT};")
            lay.addWidget(w)
        hid.hide()
        box.show()
        pump(2)
        night = f"color: {T.TEXT};"
        TL.switch(T.DAY, later=True)
        day = f"color: {T.TEXT};"
        self.assertEqual((seen.styleSheet(), hid.styleSheet()), (day, night))
        hid.show()
        self.assertEqual((hid.styleSheet(), TL._late), (day, []))
        hid.hide()
        TL.switch(T.NIGHT, later=True)
        self.assertEqual((seen.styleSheet(), hid.styleSheet()), (night, day))
        TL.switch(T.DAY, later=True)                       # otra vez sin que diera tiempo
        TL.finish()
        self.assertEqual((seen.styleSheet(), hid.styleSheet(), TL._late), (day, day, []))
        TL.switch(T.NIGHT, later=True)
        for _ in range(400):
            pump(1)
            if not TL._late:
                break
        self.assertEqual((hid.styleSheet(), TL._late), (night, []))
        box.close()
        box.deleteLater()

    def test_a_loose_window_opened_after_switching(self):
        """La hoja nueva va en cada ventana, no en el programa: una sin dueña que se abre después también la lleva, y la suya sigue mandando."""
        TL.switch(T.DAY)
        w = QWidget()
        w.setStyleSheet("QLabel#x { color: #123456; }")
        b, x = QPushButton("a", w), QLabel("x", w)
        x.setObjectName("x")
        w.show()
        pump(2)
        self.assertTrue(w.styleSheet().startswith(TL._sheet()))
        self.assertEqual(x.palette().windowText().color().name(), "#123456")
        ref = QPushButton("a", self.sh)
        ref.ensurePolished()
        self.assertEqual(b.palette().buttonText().color(), ref.palette().buttonText().color())
        TL.switch(T.NIGHT)
        self.assertEqual(w.styleSheet().count("QLabel#x { color: #123456; }"), 1)
        self.assertTrue(w.styleSheet().startswith(TL._sheet()))
        new = QPushButton("suelto")                        # aún sin dueño, pero no es una ventana: midiéndose no se lleva la hoja
        new.ensurePolished()
        self.assertEqual(new.styleSheet(), "")
        w.setParent(self.sh)                               # y una que pasa a ir dentro de otra, la deja
        self.assertEqual(w.styleSheet().strip(), "QLabel#x { color: #123456; }")
        for y in (w, ref, new):
            y.deleteLater()

    def test_the_lists_do_not_say_they_were_edited(self):
        """Cambiar el color y el dibujo de una fila no es que el usuario la toque: quien escucha `itemChanged` cambiaría el trabajo."""
        import icons as I
        ls, tree, table, told = QListWidget(), QTreeWidget(), QTableWidget(1, 1), []
        for w, it in ((ls, QListWidgetItem("a")), (tree, QTreeWidgetItem(["a"])), (table, QTableWidgetItem("a"))):
            at = (0,) if w is tree else ()
            it.setForeground(*at, QColor(T.WARN))
            it.setIcon(*at, I.icon("send", 18, T.WARN))
            ls.addItem(it) if w is ls else tree.addTopLevelItem(it) if w is tree else table.setItem(0, 0, it)
            w.itemChanged.connect(lambda *_a, w=w: told.append(w))
        TL.switch(T.DAY)
        self.assertEqual(told, [])
        self.assertEqual({x.name() for x in (ls.item(0).foreground().color(), tree.topLevelItem(0).foreground(0).color(), table.item(0, 0).foreground().color())},
                         {QColor(T.WARN).name()})
        ls.item(0).setText("b")
        tree.topLevelItem(0).setText(0, "b")
        table.item(0, 0).setText("b")
        self.assertEqual(told, [ls, tree, table])                  # lo que sí toca el usuario se sigue diciendo

    def test_a_label_with_a_picture_taken_from_an_icon(self):
        """`QLabel.setPixmap(icon(…).pixmap(18, 18))`: una copia del icono, que también cambia y vuelve."""
        import icons as I
        lb = QLabel()
        lb.setPixmap(I.icon("send", 18, T.WARN).pixmap(18, 18))
        was = lb.pixmap().toImage()
        TL.switch(T.DAY)
        self.assertEqual(lb.pixmap().toImage(), I.icon("send", 18, T.WARN).pixmap(18, 18).toImage())
        self.assertNotEqual(lb.pixmap().toImage(), was)
        TL.switch(T.NIGHT)
        self.assertEqual(lb.pixmap().toImage(), was)

    def test_a_default_colour_follows(self):
        """Una función con `@T.picture` y un color por defecto: el de ahora, también en lo que se pinta después."""
        import app_settings_ui as ASU
        TL.switch(T.DAY)
        self.assertEqual(ASU.svg_pixmap.__wrapped__.__defaults__, (T.ICON,))
        self.assertEqual(ASU.svg_pixmap("gear", 18).toImage(), ASU.svg_pixmap("gear", 18, T.ICON).toImage())

    def test_the_work_is_not_touched(self):
        """El documento, su historial y si está guardado: igual antes y después."""
        self.f.set_on(True)
        self.sh.switch("graphics")
        pump(12)
        v = self.sh.graphics
        v.commit()
        def now():
            return json.dumps(v.d, sort_keys=True), v.history_token(), len(v.undo_st)
        before = now()
        for t in (T.DAY, T.NIGHT):
            TL.switch(t)
            pump(4)
            self.assertIs(self.sh.stack.currentWidget(), v)
            self.assertEqual(now(), before)

    def test_a_screen_that_fails_does_not_stop_the_rest(self):
        class Bad(QLabel):
            def theme_changed(self):
                raise ValueError("a propósito")
        bad, good = Bad(), QLabel()
        good.setStyleSheet(f"color: {T.TEXT};")
        with mock.patch.object(sys, "excepthook") as told:
            TL.switch(T.DAY)
        self.assertEqual((told.call_count, good.styleSheet(), T.THEME["id"]), (1, f"color: {T.TEXT};", T.DAY))
        bad.deleteLater()


class Boton(LiveCase):
    def test_hidden_until_everything_changes_well(self):
        import shell_theme as ST
        with mock.patch.dict(os.environ, {"PHOOTFLOW_NOCHE_DIA": ""}), mock.patch.object(ST, "READY", False):
            self.assertFalse(ST.offered())
            QApplication.instance()
            ST.start(self.sh.s)
            self.assertEqual(T.THEME["id"], T.NIGHT)

    def test_click_choice_and_like_the_system(self):
        import shell_theme as ST
        self.f.set_on(True)
        pump(4)
        with mock.patch.object(ST, "READY", True):
            self.addCleanup(self.sh.s.remove, ST.KEY)
            self.f.b_look.click()
            self.assertEqual((T.THEME["id"], ST.chosen(self.sh.s), self.f.b_look.accessibleName()), (T.DAY, T.DAY, "Pasar a noche"))
            self.f.b_look.click()
            self.assertEqual((T.THEME["id"], ST.chosen(self.sh.s), self.f.b_look.accessibleName()), (T.NIGHT, T.NIGHT, "Pasar a día"))
            with mock.patch.object(ST, "resolved", lambda c: T.DAY if c == TL.SYSTEM else c):
                ST.choose(self.sh, TL.SYSTEM)
                self.assertEqual((T.THEME["id"], ST.chosen(self.sh.s)), (T.DAY, TL.SYSTEM))
            self.sh.s.setValue(ST.KEY, "algo raro")
            self.assertEqual(ST.chosen(self.sh.s), T.NIGHT)

    def test_to_the_left_of_view(self):
        self.f.set_on(True)
        h = self.f.right.layout()
        order = [h.itemAt(i).widget() for i in range(h.count())]
        self.assertEqual(order.index(self.f.b_look) + 1, order.index(self.f.b_view))
        self.assertEqual(self.f.b_look.contextMenuPolicy(), Qt.CustomContextMenu)


class Datos(unittest.TestCase):
    def test_no_data_depends_on_the_look(self):
        """Una constante escrita a mano que coincide con un color del tema cambiaría con él: muestras, paletas y colores de personas o de marca van en
        `THEME_FIXED`; si es aspecto, se escribe con su nombre (`T.WARN`, `T.veil(…)`)."""
        names = {T.of(n, t).lower() for n in T._NAMES for t in T.THEMES if T.of(n, T.NIGHT).lower() != T.of(n, T.DAY).lower()}
        bad = []
        for p in glob.glob(os.path.join(ROOT, "**", "*.py"), recursive=True):
            rel = os.path.relpath(p, ROOT).replace("\\", "/")
            if rel.split("/")[0] in ("tests", "tools", "00 - GESTION") or rel in ("theme.py", "theme_live.py"):
                continue
            with open(p, encoding="utf-8") as f:
                src = f.read()
            if not re.search(r"^\s*import theme\b|^from theme\b", src, re.M):
                continue
            tree = ast.parse(src)
            fixed = [c.value for n in tree.body if isinstance(n, ast.Assign) and ast.unparse(n.targets[0]) == "THEME_FIXED" for c in ast.walk(n.value) if isinstance(c, ast.Constant)]

            def check(value, where):
                if where in fixed or ast.unparse(value).startswith(("re.compile", "T.either", "T.per_theme")):
                    return
                asked = {id(x) for c in ast.walk(value) if isinstance(c, ast.Call) and ast.unparse(c.func) in ("T.either", "T.per_theme", "getattr") for x in ast.walk(c)}
                for x in ast.walk(value):
                    if isinstance(x, ast.Constant) and isinstance(x.value, str) and id(x) not in asked:
                        hit = {h.lower() for h in re.findall(r"#[0-9a-fA-F]{6}\b", x.value)} & names
                        if hit:
                            bad.append(f"{rel}:{x.lineno} {where} {sorted(hit)}")

            def walk(body, scope=""):
                for n in body:
                    if isinstance(n, ast.ClassDef):
                        walk(n.body, n.name + ".")
                    elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        for d in n.args.defaults + [k for k in n.args.kw_defaults if k]:
                            check(d, f"{scope}{n.name}(…)")
                    elif isinstance(n, (ast.Assign, ast.AnnAssign)) and n.value is not None:
                        check(n.value, scope + ast.unparse(n.targets[0] if isinstance(n, ast.Assign) else n.target))
            walk(tree.body)
        self.assertEqual(bad, [])


class VentanaReal(unittest.TestCase):
    def test_changed_live_is_the_same_as_opened_so(self):
        """La ventana entera, en dos procesos: abierta ya de día, y abierta de noche y cambiada (`tools/noche_dia.py`)."""
        with tempfile.TemporaryDirectory() as d:
            r = subprocess.run([sys.executable, "-X", "utf8", os.path.join(ROOT, "tools", "noche_dia.py"), "comun", "carpeta=" + d], cwd=ROOT, capture_output=True, text=True,
                               encoding="utf-8", errors="replace", env={**os.environ, "SOLO": "inicio", "PHOOTFLOW_NOCHE_DIA": "1"}, timeout=600)
            seen = [x for x in r.stdout.splitlines() if re.match(r"ok |MAL|NO HA|   NO VUELVE|TAMAÑO|     ", x)]
            self.assertEqual([x for x in seen if not x.startswith("ok ")], [], r.stderr[-1500:])
            self.assertEqual(len(seen), 3, r.stdout[-1500:])


if __name__ == "__main__":
    unittest.main()
