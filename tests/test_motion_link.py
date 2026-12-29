"""Traer a MOTION dibujos de Vector, SVG y diseños de Graphics: por capas, igual que en su módulo, enlazados y al día solo cuando se pide."""
import os
import tempfile
import unittest
from fractions import Fraction as F
from unittest import mock

import numpy as np

import tests._qt_env  # noqa: F401

from PySide6.QtGui import QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMenu

import graphics_engine as G
import motion.link as L
import motion.model as M
import motion.ops as O
import motion.paint as P
import vector_model as VM
import vector_render as VR


def px(img: QImage) -> np.ndarray:
    img = img.convertToFormat(QImage.Format_ARGB32_Premultiplied)
    return np.frombuffer(img.constBits(), np.uint8).reshape(img.height(), img.bytesPerLine() // 4, 4)[:, :img.width()].astype(int)


def st(fill="#FF0000", stroke=None, w=1.0):
    return VM.style(fill=fill, stroke=stroke, stroke_w=w)


def logo(size=400) -> dict:
    """Un logo de tres piezas en una capa, con un grupo girado, y su papel blanco."""
    d = VM.new_document(size, size, "Logo")
    turned = VM.group([VM.rect(-50, -20, 100, 40, st=st("#FFC36B")), VM.ellipse(0, 0, 15, 15, st=st("#0F2F55"))], "Sol")
    turned["transform"] = [.8, .6, -.6, .8, 200, 120]
    d["root"]["children"][0]["children"] = [
        VM.ellipse(200, 200, 150, 150, st=st("#0F2F55", "#3FA7E8", 12), name="Círculo"), turned,
        VM.text("Mar", 200, 300, st=st("#E9F6FF"), name="Letras", align="center", size=70)]
    return VM.normalize(d)


def poster(w=1200, h=675) -> dict:
    d = {"id": "cartel", "name": "Cartel", "w": w, "h": h, "unit": "px", "dpi": 96, "bg": "#102A4C", "elements": []}
    a = G.shape_el(d, "rect", x=900.0, y=-100.0, w=500.0, h=300.0, rot=30.0, fill="#FFC36B")       # se sale de la página
    b = G.text_el(d, "Marea Alta", "title", color="#FFFFFF", font="Arial", x=100.0, y=300.0, w=700.0, align="left")
    c = G.shape_el(d, "ellipse", x=100.0, y=450.0, w=160.0, h=160.0, fill="#3FA7E8", opacity=.6)
    d["elements"] = [a, b, c]
    return G.ensure_pages(d)


class Case(unittest.TestCase):
    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        self.dir = tempfile.mkdtemp()
        self.cfg = os.path.join(self.dir, "datos")
        L._READ.clear()

    def vector(self, d, name="Logo.pfvector") -> str:
        return VM.save(d, os.path.join(self.dir, name))

    def design(self, d) -> str:
        return G.save(d, self.dir)


class Engine(Case):
    def alone(self, src) -> tuple:
        """Lo traído, solo, en un proyecto de su medida."""
        doc = M.new_project("x", int(src.w), int(src.h))
        return doc, L.add(doc, src)

    def same(self, img, ref, most=.004):
        a, b = px(img), px(ref)
        self.assertEqual(a.shape, b.shape)
        self.assertLess((np.abs(a - b).max(2) > 24).mean(), most)

    def test_a_drawing_comes_in_pieces_and_looks_the_same(self):
        d = logo()
        src = L.read(self.vector(d), cfg=self.cfg)
        self.assertEqual([p.name for p in src.pieces], ["Fondo", "Círculo", "Sol", "Letras"])
        doc, g = self.alone(src)
        self.assertEqual([c["hidden"] for c in M.children(doc, g["id"])], [True, False, False, False])      # el papel, escondido
        self.same(P.Painter().frame(doc, 0), VR.render_image(d, 0, 1.0, True))
        again = M.normalize(M.to_json(doc))                                          # guardado y vuelto a abrir
        self.assertEqual(M.find(again, g["id"])["link"], src.link())
        self.assertEqual(L.refresh(again, [g["id"]], src), {"new": 0, "changed": 0, "gone": 0, "kept": 0})

    def test_only_what_is_on_the_board(self):
        d = logo()
        d["root"]["children"][0]["children"] += [VM.rect(380, 100, 200, 50, st=st()), VM.rect(900, 0, 50, 50, st=st())]
        src = L.read(self.vector(d), cfg=self.cfg)
        self.assertEqual(len(src.pieces), 5)
        doc, _g = self.alone(src)
        doc["w"] = 800                                                               # al lado queda sitio, y no asoma nada
        self.assertFalse(px(P.Painter().frame(doc, 0))[:, 401:, 3].any())

    def test_what_only_works_together_stays_together(self):
        for how in ("clip", "blend", "mask", "many"):
            d = logo()
            kids = d["root"]["children"][0]["children"]
            if how == "clip":
                kids[1]["clip"] = True
            elif how == "blend":
                kids[1]["blend"] = "multiply"
            elif how == "mask":
                d["root"]["children"][0]["mask"] = VM.ellipse(200, 200, 90, 90, st=st())
            else:
                kids += [VM.rect(i, i, 9, 9, st=st()) for i in range(80)]
            src = L.read(self.vector(d), cfg=self.cfg)
            self.assertEqual((how, len(src.pieces), src.whole), (how, 2, how == "many"))
            doc, _g = self.alone(src)
            self.same(P.Painter().frame(doc, 0), VR.render_image(d, 0, 1.0, True))

    def test_painting_and_photos_inside_come_as_pictures(self):
        import vector_raster as VRA
        d = logo()
        n = VRA.make(40, 40, 128, 128)
        a = np.zeros((128, 128, 4), np.uint8)
        a[20:90, 20:90] = (0, 200, 0, 255)
        VRA.from_rgba(n, a)
        d["root"]["children"][0]["children"].append(n)
        path = os.path.join(self.dir, "Logo.pfvector")
        VRA.save_all(d, os.path.join(self.dir, "recursos"), path)
        self.vector(d)
        src = L.read(path, cfg=self.cfg)
        p = src.pieces[-1]
        self.assertEqual((p.kind, p.content["type"]), ("el", "image"))
        self.assertTrue(p.content["path"].startswith(self.cfg))
        VRA.pixels(n).surface.tiles.clear()                                          # lo que Vector tenga a medias no cuenta
        self.assertEqual(L.read(path, cfg=self.cfg).sig, src.sig)
        doc, _g = self.alone(src)
        self.assertEqual(list(px(P.Painter().frame(doc, 0))[90, 90]), [0, 200, 0, 255])

    def test_a_design_looks_the_same_and_does_not_stick_out(self):
        d = poster()
        src = L.read(self.design(d), cfg=self.cfg)
        self.assertEqual([p.name for p in src.pieces][:2], ["Fondo", "Forma"])
        doc, g = self.alone(src)
        self.same(P.Painter().frame(doc, 0), G.render_image(G.page_views(d)[0], G.ImageCache()))
        doc["h"] = 1000
        self.assertFalse(px(P.Painter().frame(doc, 0))[690:, :, 3].any())
        wide = M.new_project("y", 1920, 1080)
        g = L.add(wide, src)
        self.assertAlmostEqual(g["base"]["size"], 1.6)                               # un cartel llena; un logo pequeño, no
        self.assertAlmostEqual(L.add(wide, L.read(self.vector(logo(600))))["base"]["size"], 1)

    def test_pages_boards_svg_and_bad_files(self):
        d = poster()
        G.add_page(d, True)
        d["elements"].pop()
        path = self.design(d)
        self.assertEqual(L.sheets(path), [("0", "Página 1"), ("1", "Página 2")])
        self.assertEqual([len(L.read(path, s).pieces) for s in ("0", "1", "")], [4, 3, 3])
        svg = os.path.join(self.dir, "a.svg")
        with open(svg, "w", encoding="utf-8") as f:
            f.write('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 50"><rect width="40" height="40" fill="red"/><circle cx="70" cy="25" r="20"/></svg>')
        a, b = L.read(svg), L.read(svg)
        self.assertEqual((a.sig, len(a.pieces), a.w), (b.sig, 2, 100))
        bad = os.path.join(self.dir, "malo.pfvector")
        with open(bad, "w") as f:
            f.write("{nada")
        for p in (bad, os.path.join(self.dir, "no está.svg"), self.vector(VM.new_document(), "vacío.pfvector"), os.path.join(self.dir, "x.txt")):
            with self.assertRaises(M.MotionError):
                L.read(p, cfg=self.cfg)

    def test_refresh_keeps_what_was_done_here(self):
        d = logo()
        path = self.vector(d)
        doc, g = self.alone(L.read(path, cfg=self.cfg))
        by = {c["name"]: c["id"] for c in M.children(doc, g["id"])}
        O.set_move(doc, [by["Sol"]], "in", "turn")
        O.add_key(doc, by["Círculo"], "pos", F(0))
        O.set_value(doc, by["Círculo"], "pos", F(1), [500, 500])
        self.assertEqual(L.check(g["link"], self.cfg), "ok")
        kids = d["root"]["children"][0]["children"]
        kids[0]["transform"] = [1, 0, 0, 1, 10, 0]                                   # se mueve
        kids[1]["children"][0]["style"]["fill"] = "#00FF00"                          # otro color
        del kids[2]                                                                  # se quita
        kids.insert(0, VM.rect(10, 10, 30, 30, st=st(), name="Detrás"))              # llega, debajo de todo
        self.vector(d)
        os.utime(path, ns=(1, 1))
        self.assertEqual(L.check(g["link"], self.cfg), "changed")
        rep = L.refresh(doc, [g["id"]], L.read(path, cfg=self.cfg))
        self.assertEqual(rep, {"new": 1, "changed": 2, "gone": 1, "kept": 0})
        self.assertEqual([c["name"] for c in M.children(doc, g["id"])], ["Fondo", "Detrás", "Círculo", "Sol"])
        self.assertEqual(M.find(doc, by["Sol"])["moves"]["in"]["kind"], "turn")
        ks = M.find(doc, by["Círculo"])["keys"]["pos"]
        self.assertAlmostEqual(ks[1]["v"][0], 510, 0)                                # sus puntos van con él
        self.assertEqual(L.check(g["link"], self.cfg), "ok")
        os.remove(path)
        self.assertEqual(L.check(g["link"], self.cfg), "missing")

    def test_refresh_respects_a_text_changed_here_and_groups_made_here(self):
        d = poster()
        path = self.design(d)
        doc, g = self.alone(L.read(path))
        _bg, a, b, c = M.children(doc, g["id"])
        O.set_content(doc, b["id"], text="Otra cosa")
        sub = O.group(doc, [a["id"], c["id"]], 0)
        O.set_value(doc, sub["id"], "size", 0, 2)
        O.set_value(doc, sub["id"], "rot", 0, 90)
        x, y = [M.world(doc, c["id"], 0)[i] for i in (4, 5)]
        d["elements"][1]["text"] = "Marea Baja"
        d["elements"][2]["x"] += 50
        rep = L.refresh(doc, [g["id"]], L.read(self.design(d)))
        self.assertEqual((rep["kept"], rep["changed"], b["content"]["text"]), (1, 1, "Otra cosa"))
        p, q = [M.world(doc, c["id"], 0)[i] for i in (4, 5)]
        self.assertAlmostEqual(p - x, 50, 3)                                         # 50 allí, 50 aquí, aunque su grupo esté girado
        self.assertAlmostEqual(q - y, 0, 3)
        self.assertIn("se queda como la tenías", L.told("Cartel", rep))

    def test_another_size_of_board(self):
        d = logo()
        path = self.vector(d)
        doc = M.new_project()
        g = L.add(doc, L.read(path))
        O.set_value(doc, g["id"], "rot", 0, 30)
        c = M.children(doc, g["id"])[1]
        was = M.world(doc, c["id"], 0)
        d["artboards"][0]["w"] = 900
        L.refresh(doc, [g["id"]], L.read(self.vector(d)))
        np.testing.assert_allclose(M.world(doc, c["id"], 0), was, atol=.6)
        self.assertEqual(g["w"], 900)
        L.unlink(doc, [g["id"]])
        self.assertEqual((L.linked(doc), L.pieces(doc, g["id"])), ({}, []))


class Window(Case):
    def setUp(self):
        super().setUp()
        from motion.view import MotionView
        self.v = v = MotionView(self.cfg)
        v.resize(1500, 900)
        v.show()
        QTest.qWait(10)

    def tearDown(self):
        self.v.close()

    def rest(self):
        """Hasta que no quede nada por leer."""
        for _ in range(1000):
            QTest.qWait(10)
            if self.v.work is None and not self.v.jobs and self.v.reading is None:
                return
        self.fail("no acaba de leer")

    def test_bring_tell_update_and_undo(self):
        v, d = self.v, logo()
        path = self.vector(d)
        v.bring([path])
        self.rest()
        g = v.one()
        self.assertEqual((g["name"], v.link_state(g["link"]), v.notice.isVisible()), ("Logo", "ok", False))
        self.assertTrue(v.side.isVisible() and not v.stage.geometry().intersects(v.side.geometry()))
        card = next(iter(v.side.cards.values()))
        self.assertEqual((card.says.text(), card.b.isVisible()), ("Enlazado · 3 capas", False))
        d["root"]["children"][0]["children"][0]["style"]["fill"] = "#00FF00"
        self.vector(d)
        os.utime(path, ns=(1, 1))
        v.look()
        self.rest()
        n = len(v.hist.undo_stack)
        self.assertIn("«Logo» ha cambiado", v.l_notice.text())
        self.assertEqual((card.says.text(), card.b.isVisible(), n), ("Ha cambiado", True, len(v.hist.undo_stack)))       # avisa y no toca nada
        v.b_later.click()
        self.assertFalse(v.notice.isVisible())
        v.look()
        self.rest()
        self.assertEqual((v.notice.isVisible(), card.says.text()), (False, "Ha cambiado"))                               # no insiste, pero lo dice
        card.b.click()
        self.rest()
        self.assertIn("1 capa cambiada", v.l_notice.text())
        self.assertEqual((card.says.text(), len(v.hist.undo_stack)), ("Enlazado · 3 capas", n + 1))
        v.undo()
        self.assertEqual(v.link_state(M.find(v.doc, g["id"])["link"]), "changed")
        v.redo()
        os.remove(path)
        v.look()
        self.rest()
        self.assertEqual((card.says.text(), card.b.isVisible()), ("No se encuentra", True))
        other = self.vector(d, "Movido.pfvector")
        with mock.patch("motion.view.QFileDialog.getOpenFileName", return_value=(other, "")):
            card.b.click()
        self.rest()
        self.assertEqual(M.find(v.doc, g["id"])["link"]["orig"], os.path.abspath(other))

    def test_pages_are_asked_and_bad_files_told(self):
        v, d = self.v, poster()
        G.add_page(d, True)
        path = self.design(d)
        with mock.patch("motion.view.QInputDialog.getItem", side_effect=lambda *a: (a[3][1], True)):
            v.bring([path])
        self.rest()
        self.assertEqual(v.one()["link"]["sheet"], "1")
        n = len(v.doc["layers"])
        with mock.patch("motion.view.QInputDialog.getItem", return_value=("", False)):
            v.bring([path])
        bad = os.path.join(self.dir, "x.json")
        with open(bad, "w") as f:
            f.write("[]")
        v.bring([bad])
        self.rest()
        self.assertIn("No se puede leer «x.json»", v.l_notice.text())
        self.assertEqual(len(v.doc["layers"]), n)

    def test_menus_and_a_small_window(self):
        v = self.v
        os.makedirs(VM.docs_dir(self.cfg), exist_ok=True)
        VM.save(logo(), os.path.join(VM.docs_dir(self.cfg), "Mi logo.pfvector"))
        G.save(poster(), G.designs_dir(self.cfg))
        m = QMenu()
        v.menu_of("add")(m)
        subs = {a.text(): [b.text() for b in a.menu().actions() if b.text()] for a in m.actions() if a.menu()}
        self.assertEqual(subs, {"Un dibujo de Vector": ["Mi logo", "Buscar en el equipo…"], "Un diseño de Graphics": ["Cartel", "Buscar en el equipo…"]})
        next(a for a in m.actions() if a.menu()).menu().actions()[0].trigger()
        self.rest()
        self.assertEqual(v.one()["name"], "Mi logo")
        v.resize(980, 620)
        v.show_page("move")
        QTest.qWait(10)
        self.assertFalse(v.side.isVisible())                                         # sin sitio: en el botón derecho de su capa
        m = QMenu()
        v.fill_layer(m)
        self.assertEqual([a.text() for a in m.actions()][:3], ["Actualizar desde el original", "Editar en Vector", "Quitar el enlace"])
        shell = mock.Mock()
        with mock.patch.object(v, "_shell", return_value=shell):
            m.actions()[1].trigger()
        self.assertEqual((shell.open_in.call_args.args[0], shell.open_in.call_args.args[2:]), ("vector", ("motion", True)))
        m.actions()[2].trigger()
        self.assertFalse(v.side.cards)

    def test_closing_while_it_reads(self):
        v = self.v
        v.bring([self.vector(logo())])
        v.close()
        self.assertTrue(v.gone and not v.jobs)


if __name__ == "__main__":
    unittest.main()
