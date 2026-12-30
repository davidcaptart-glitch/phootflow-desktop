"""MOTION, el motor: proyecto, puntos, curvas, movimientos, deshacer e imagen (sin ventanas)."""
import copy
import json
import os
import shutil
import tempfile
import unittest
from fractions import Fraction as F
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", "C:/Windows"), "Fonts"))

import numpy as np
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication

import graphics_engine as G
import motion.model as M
import motion.moves as MV
import motion.ops as O
import motion.paint as P
import vector_model as VM
from motion.store import STORE
from video.ops import Editor as VideoEditor

app = QGuiApplication.instance() or QApplication([])


def old_graphics(kind, i, t, W, H):
    """Las cuentas de `anim_state` tal como estaban: si alguien cambia unas u otras, salta aquí."""
    p = min(1.0, max(0.0, (t - i * 0.18) / 0.7))
    e = 1 - (1 - p) ** 3
    c = 1.70158
    return {"": (1, 0, 0, 1), "fade": (e, 0, 0, 1), "rise": (e, 0, (1 - e) * H * .08, 1),
            "drop": (e, 0, -(1 - e) * H * .08, 1), "slide": (e, -(1 - e) * W * .15, 0, 1), "zoom": (e, 0, 0, .6 + .4 * e),
            "pop": (min(1, p * 3), 0, 0, max(.01, 1 + (c + 1) * (p - 1) ** 3 + c * (p - 1) ** 2))}[kind]


class Moves(unittest.TestCase):
    def test_the_same_as_graphics(self):
        self.assertEqual(set(MV.GRAPHICS) | {""}, set(G.ANIMS))
        for kind in G.ANIMS:
            for i in range(3):
                for t in np.linspace(-0.1, 1.3, 57):
                    a = MV.graphics_state(kind, i, t, 1920, 1080)
                    np.testing.assert_allclose(a, G.anim_state(kind, i, t, 1920, 1080), atol=1e-9, err_msg=f"{kind} {t}")
                    np.testing.assert_allclose(a, old_graphics(kind, i, t, 1920, 1080), atol=1e-9)

    def test_graphics_videos_are_the_same_to_the_pixel(self):
        """Un diseño con las seis animaciones, imagen a imagen, contra las cuentas de antes."""
        d = G.new_design(640, 360, bg="#203040")
        for n, kind in enumerate(k for k in G.ANIMS if k):
            x, y = 20 + 205 * (n % 3), 20 + 170 * (n // 3)
            d["elements"].append(G.text_el(d, f"Marea {n}", "title", x=x, y=y, w=190, font="Arial", color="#FFFFFF", anim=kind)
                                 if n % 2 else G.shape_el(d, "ellipse", x=x, y=y, w=150, h=110, rot=17, anim=kind))
        cache = G.ImageCache()
        for scale in (1.0, 1.5):
            for i in range(60):
                new = G.render_frame(d, cache, scale, i / 30)
                with mock.patch.object(G, "anim_state", old_graphics):
                    old = G.render_frame(d, cache, scale, i / 30)
                self.assertEqual(bytes(new.constBits()), bytes(old.constBits()), (scale, i))

    def test_curves(self):
        for e in list(MV.EASES) + [[0.9, 0.0, 0.1, 1.0], [0.0, 1.0, 0.0, 1.0], [1.0, 0.0, 1.0, 0.0]]:
            self.assertEqual((MV.ease(e, 0), MV.ease(e, 1), MV.ease(e, -3), MV.ease(e, 9)), (0, 1, 0, 1))
            v = [MV.ease(e, x / 200) for x in range(201)]
            self.assertLess(max(abs(np.diff(v))), 0.5)
        self.assertAlmostEqual(MV.ease("linear", 0.3), 0.3)
        self.assertAlmostEqual(MV.ease("smooth", 0.5), 0.5)
        self.assertGreater(max(MV.ease("bounce", x / 50) for x in range(51)), 1.05)
        # contra la curva dibujada punto a punto
        x1, y1, x2, y2 = e = [0.8, -0.4, 0.3, 1.6]
        for s in np.linspace(0.02, 0.98, 25):
            b = lambda a, c: 3 * a * s * (1 - s) ** 2 + 3 * c * s * s * (1 - s) + s ** 3  # noqa: E731
            self.assertAlmostEqual(MV.ease(e, b(x1, x2)), b(y1, y2), places=6)
        self.assertEqual(MV.clean_ease("rara"), "smooth")
        self.assertEqual(MV.clean_ease([5, float("nan"), 0, 1]), "smooth")
        self.assertEqual(MV.clean_ease([5, 9, -1, 1]), [1.0, 3.0, 0.0, 1.0])

    def test_six_in_three_moments_do_not_jump(self):
        for kind in MV.KINDS:
            for moment in MV.MOMENTS:
                for ease in ("linear", "out", "bounce"):
                    mv = {moment: MV.new_move(kind, moment, ease=ease, dur=0.8)}
                    rest = [t for t in (1.0, 2.0, 3.0)] if moment != "loop" else [0.0]
                    for t in rest:
                        self.assertTrue(MV.state(mv, t, 4.0, 1920, 1080).rest() or moment == "loop", (kind, moment, t))
                    prev = None
                    for i in range(401):       # nunca un salto de una imagen a la siguiente
                        s = MV.state(mv, i / 100, 4.0, 1920, 1080)
                        now = np.array([s.op, s.dx / 300, s.dy / 300, s.scale, s.rot / 180, s.draw,
                                        s.letters[0] if s.letters else 1.0])
                        if prev is not None:
                            self.assertLess(abs(now - prev).max(), 0.12, (kind, moment, ease, i))
                        prev = now

    def test_out_is_in_backwards_and_both_fit(self):
        for kind in MV.KINDS:
            a = {"in": MV.new_move(kind, "in", dur=1)}
            b = {"out": MV.new_move(kind, "out", dur=1)}
            for t in (0.1, 0.4, 0.9):
                x, y = MV.state(a, t, 4, 100, 100), MV.state(b, 4 - t, 4, 100, 100)
                for f in ("op", "dx", "dy", "scale", "rot", "draw"):
                    self.assertAlmostEqual(getattr(x, f), getattr(y, f))
        both = {"in": MV.new_move("fade", "in", dur=3), "out": MV.new_move("fade", "out", dur=1)}
        self.assertEqual(MV.spans(both, 2.0), (1.5, 0.5))
        self.assertEqual(MV.state(both, 1.5, 2.0, 1, 1).op, 1.0)


class Base(unittest.TestCase):
    def setUp(self):
        self.doc = M.new_project("Prueba", 640, 360)
        self.p = P.Painter()

    def rect(self, **kw):
        return O.add_shape(self.doc, "rect", w=100, h=50, x=270, y=155, fill="#FF0000", **kw)

    def box(self, t, w=0, h=0):
        """La caja de lo que se ve."""
        a = self.p.rgba(self.doc, t, w, h)[..., 3] > 127
        if not a.any():
            return None
        ys, xs = np.where(a)
        return xs.min(), ys.min(), xs.max() + 1, ys.max() + 1


class Project(Base):
    def test_round_trip_keeps_everything(self):
        c = self.rect(start=F(1, 25))
        O.set_value(self.doc, c["id"], "rot", 0, 30)
        O.add_key(self.doc, c["id"], "pos", F(1, 5))
        O.set_ease(self.doc, c["id"], "pos", F(1, 5), [0.2, 0, 0.1, 1.4])
        O.set_move(self.doc, [c["id"]], "in", "slide", dist=270)
        self.doc["layers"][0]["futuro"] = {"x": 1}
        self.doc["otra"] = 7
        j = json.loads(json.dumps(M.to_json(self.doc)))
        self.assertEqual(M.normalize(j), self.doc)
        self.assertEqual(self.doc["layers"][0]["keys"]["pos"][0]["t"], F(4, 25))

    def test_broken_files(self):
        with self.assertRaises(M.MotionError):
            M.normalize({"version": 99})
        with self.assertRaises(M.MotionError):
            M.normalize([])
        d = M.normalize({"w": "x", "h": -4, "fps": "7", "layers": [
            3, {"kind": "raro"}, {"kind": "el", "content": {}}, {"kind": "el", "content": {"type": "shape"}, "dur": "-1",
                                                               "w": "nan", "base": {"pos": 4, "size": 0}, "keys": {"op": [
                                                                   {"t": "1/0", "v": 1}, {"t": 1, "v": 9}, {"t": 1, "v": 0.5}]}},
            {"id": "a", "kind": "group", "parent": "b"}, {"id": "b", "kind": "group", "parent": "a"},
            {"id": "a", "kind": "group", "parent": "nadie"}]})
        self.assertEqual((d["w"], d["h"], d["fps"]), (1920, 16, "25"))
        self.assertEqual(len(d["set_aside"]), 3)
        self.assertEqual(d["layers"][0]["keys"]["op"], [{"t": F(1), "v": 0.5, "ease": "smooth"}])
        self.assertEqual([c["parent"] for c in d["layers"]], ["", "", "a", ""])       # el círculo, roto por un lado
        self.assertEqual(len({c["id"] for c in d["layers"]}), 4)
        self.p.frame(d, 0)
        self.assertEqual(M.normalize(M.to_json(d)), d)

    def test_store(self):
        cfg = tempfile.mkdtemp(prefix="pf_motion_")
        self.addCleanup(shutil.rmtree, cfg, ignore_errors=True)
        self.rect()
        STORE.save(cfg, self.doc)
        self.assertEqual(STORE.load(cfg, self.doc["id"]), self.doc)
        twin = STORE.duplicate(cfg, self.doc)
        self.assertNotEqual(twin["id"], self.doc["id"])

    def test_undo_uses_the_common_editor(self):
        self.assertIsNot(VideoEditor.model, O.Editor.model)
        ed = O.Editor(self.doc)
        c = ed.do("Añadir forma", O.add_shape)
        before = copy.deepcopy(ed.doc)
        ed.preview(O.set_value, c["id"], "pos", 0, [10, 10])
        ed.preview(O.set_value, c["id"], "pos", 0, [20, 20])
        ed.settle("Mover")
        self.assertEqual(ed.doc["layers"][0]["base"]["pos"], [20, 20])
        ed.undo()
        self.assertEqual(ed.doc, before)
        ed.undo()
        self.assertEqual(ed.doc["layers"], [])
        ed.redo()
        self.assertEqual(ed.doc, before)
        with self.assertRaises(M.MotionError):
            ed.do("Mal", O.set_ease, c["id"], "pos", 0, "linear")
        self.assertEqual(ed.doc, before)


class Keys(Base):
    def test_values_between_points(self):
        c = self.rect(start=F(1))
        i = c["id"]
        O.add_key(self.doc, i, "pos", 1)
        O.set_value(self.doc, i, "pos", 2, [420, 180])
        O.set_ease(self.doc, i, "pos", 1, "linear")
        self.assertEqual([k["t"] for k in c["keys"]["pos"]], [0, 1])
        self.assertEqual(M.value(c, "pos", -5), [320, 180])
        self.assertAlmostEqual(M.value(c, "pos", 0.25)[0], 345)
        self.assertEqual(M.value(c, "pos", 9), [420, 180])
        O.add_key(self.doc, i, "pos", F(37, 25))          # en medio: no cambia lo que se ve
        self.assertAlmostEqual(M.value(c, "pos", 0.25)[0], 345)
        O.move_key(self.doc, i, "pos", F(37, 25), 2)      # encima de otro: lo sustituye
        self.assertEqual(len(c["keys"]["pos"]), 2)
        self.assertAlmostEqual(M.value(c, "pos", 9)[0], 368)
        O.drop_key(self.doc, i, "pos", 1)
        O.drop_key(self.doc, i, "pos", 2)
        self.assertNotIn("pos", c["keys"])
        self.assertAlmostEqual(c["base"]["pos"][0], 368)

    def test_opacity_never_passes_and_size_never_flips(self):
        c = self.rect()
        for p, a, b in (("op", 0, 1), ("size", 3, 0.001)):
            O.set_value(self.doc, c["id"], p, 0, a)
            O.add_key(self.doc, c["id"], p, 0)
            O.set_value(self.doc, c["id"], p, 1, b)
            O.set_ease(self.doc, c["id"], p, 0, "bounce")
            v = [M.value(c, p, x / 50) for x in range(51)]
            self.assertGreaterEqual(min(v), M.LIMITS[p][0])
            self.assertLessEqual(max(v), M.LIMITS[p][1] if p == "op" else 3)

    def test_trim_keeps_points_in_place_and_shift_takes_them(self):
        c = self.rect(start=F(1))
        O.add_key(self.doc, c["id"], "op", 2)
        O.trim(self.doc, c["id"], "left", F(12, 25))
        self.assertEqual(c["start"] + c["keys"]["op"][0]["t"], 2)
        self.assertEqual((c["start"], M.end(c)), (F(37, 25), 5))
        O.shift(self.doc, [c["id"]], -9)
        self.assertEqual((c["start"], c["keys"]["op"][0]["t"]), (0, F(13, 25)))
        O.trim(self.doc, c["id"], "right", -99)
        self.assertEqual(c["dur"], F(1, 25))

    def test_locked(self):
        c = self.rect()
        O.set_layer(self.doc, c["id"], locked=True)
        for fn, a in ((O.set_value, ("rot", 0, 3)), (O.trim, ("left", 1))):
            with self.assertRaises(M.MotionError):
                fn(self.doc, c["id"], *a)
        with self.assertRaises(M.MotionError):
            O.remove(self.doc, [c["id"]])


class Groups(Base):
    def test_grouping_does_not_move_anything(self):
        a = self.rect()
        b = O.add_shape(self.doc, "ellipse", w=60, h=60, x=400, y=40, fill="#00FF00")
        O.set_value(self.doc, a["id"], "rot", 0, 20)
        O.add_key(self.doc, b["id"], "pos", 0)
        O.set_value(self.doc, b["id"], "pos", 1, [100, 300])
        before = [self.p.rgba(self.doc, t) for t in (0, F(1, 2), 2)]
        g = O.group(self.doc, [a["id"], b["id"]], 0)
        for t, x in zip((0, F(1, 2), 2), before):
            self.assertLessEqual(np.abs(self.p.rgba(self.doc, t).astype(int) - x).max(), 3)
        O.set_value(self.doc, g["id"], "size", 0, 0.5)
        O.set_value(self.doc, g["id"], "rot", 0, 90)
        O.set_value(self.doc, g["id"], "op", 0, 0.5)
        turned = [self.p.rgba(self.doc, t).astype(int) for t in (0, 1)]
        self.assertTrue(O.ungroup(self.doc, g["id"], 0))
        self.assertEqual(len(self.doc["layers"]), 2)
        for t, x in zip((0, 1), turned):
            self.assertLess(np.abs(self.p.rgba(self.doc, t).astype(int) - x).mean(), 0.6)

    def test_a_fading_group_does_not_show_what_is_behind(self):
        self.rect()
        self.rect()
        O.group(self.doc, [c["id"] for c in self.doc["layers"]], 0)
        O.set_value(self.doc, self.doc["layers"][-1]["id"], "op", 0, 0.5)
        self.assertAlmostEqual(int(self.p.rgba(self.doc, 0)[180, 320, 3]), 128, delta=2)

    def test_duplicate_remove_and_order(self):
        a, b = self.rect(), self.rect()
        g = O.group(self.doc, [a["id"], b["id"]], 0)
        new, = O.duplicate(self.doc, [g["id"], a["id"]])
        self.assertEqual(len(M.inside(self.doc, new)), 2)
        self.assertEqual(M.normalize(M.to_json(self.doc)), self.doc)
        O.order(self.doc, new, 0)
        self.assertEqual([c["id"] for c in M.children(self.doc)], [new, g["id"]])
        O.remove(self.doc, [g["id"]])
        self.assertEqual(len(self.doc["layers"]), 3)


class Picture(Base):
    def test_place_size_and_turn(self):
        c = self.rect()
        self.assertEqual(self.box(0), (270, 155, 370, 205))
        self.assertEqual(self.box(0, 1280, 720), (540, 310, 740, 410))
        self.assertIsNone(self.box(4))                  # al acabar la capa ya no está
        O.set_value(self.doc, c["id"], "size", 0, 2)
        self.assertEqual(self.box(0), (220, 130, 420, 230))
        O.set_value(self.doc, c["id"], "rot", 0, 90)
        np.testing.assert_allclose(self.box(0), (270, 80, 370, 280), atol=1)
        np.testing.assert_allclose(M.corners(self.doc, c["id"], 0)[0], (370, 80), atol=1e-6)

    def test_the_first_picture_is_there_and_the_last_ends(self):
        """18/25 llega al pintor como 0,72, un pelo menos: faltaba la primera imagen de lo que no empieza en 0."""
        for k in range(1, 60):
            self.doc["layers"].clear()
            c = self.rect(start=F(k, 25), dur=F(3, 25))
            seen = [self.box(F(k + i, 25)) is not None for i in (-1, 0, 2, 3)]
            self.assertEqual(seen, [False, True, True, False], (k, c["start"]))

    def test_clear_background(self):
        self.rect()
        a = self.p.rgba(self.doc, 0)
        self.assertEqual(a[0, 0].tolist(), [0, 0, 0, 0])
        self.assertEqual(a[180, 320].tolist(), [255, 0, 0, 255])
        O.set_background(self.doc, "#102030")
        self.assertEqual(self.p.rgba(self.doc, 0)[0, 0].tolist(), [16, 32, 48, 255])

    def test_still_text_is_as_sharp_as_in_graphics(self):
        el = G.text_el(self.doc, "Marea Alta", "title", x=100, y=60, w=400, color="#FFFFFF")
        O.add_element(self.doc, el)
        d = G.new_design(640, 360, bg="#000000")
        d["elements"].append(el)
        want = G.render_frame(d, G.ImageCache(), 1.0, 0)
        self.doc["bg"] = "#000000"
        got = self.p.frame(self.doc, 1).convertToFormat(want.format())
        a, b = (np.frombuffer(x.constBits(), np.uint8).astype(int) for x in (got, want))
        self.assertLess(np.abs(a - b).mean(), 0.4)

    def test_big_is_painted_big(self):
        """Lo ampliado se vuelve a pintar: el borde sigue siendo de un píxel, no un borrón."""
        c = O.add_shape(self.doc, "ellipse", w=20, h=20, x=310, y=170, fill="#FFFFFF")
        O.set_value(self.doc, c["id"], "size", 0, 12)
        row = self.p.rgba(self.doc, 0)[180, :, 3]
        self.assertLessEqual(int(((row > 5) & (row < 250)).sum()), 6)

    def test_vector_node_is_cut_to_its_board(self):
        n = VM.shape("rect", -50, 10, 100, 20) if hasattr(VM, "shape") else None
        n = n or {"id": "n", "type": "rect", "x": -50, "y": 10, "w": 100, "h": 20, "style": {"fill": "#00FF00"}}
        n["style"] = {"fill": "#00FF00"}
        O.add_node(self.doc, n, [0, 0, 100, 40])
        self.assertEqual(self.box(0), (270, 170, 320, 190))

    def test_every_move_starts_empty_and_ends_whole(self):
        t = O.add_text(self.doc, "Dos líneas\nde texto", font="Arial")
        r = self.rect()
        for c in (t, r):
            whole = self.p.rgba(M.normalize(dict(self.doc, layers=[c])), 1)
            for kind in MV.KINDS:
                d = M.normalize(M.to_json(dict(self.doc, layers=[c])))
                O.set_move(d, [c["id"]], "in", kind, dur=1)
                a = [self.p.rgba(d, F(i, 25)) for i in range(26)]
                ink = [int(x[..., 3].astype(int).sum()) for x in a]
                self.assertLess(ink[0], 0.1 * ink[-1], kind)
                self.assertGreater(ink[12], ink[0], kind)
                np.testing.assert_array_equal(a[-1], whole, kind)

    def test_letters_cover_the_text_once(self):
        c = O.add_text(self.doc, "Hola, qué tal\nAna", font="Arial")
        shot = self.p._draw(c, 1.0)
        strips = P._strips(P.letter_boxes(c["content"]), shot)
        self.assertEqual(len(strips), len("Hola,quétalAna"))
        seen = np.zeros((shot.img.height(), shot.img.width()), int)
        for r, _ in strips:
            seen[int(r.top()):int(r.bottom()), int(r.left()):int(r.right())] += 1
        self.assertEqual((seen.min(), seen.max()), (1, 1))

    def test_drawing_grows_along_the_line(self):
        c = self.rect()
        O.set_move(self.doc, [c["id"]], "in", "draw", dur=1, ease="linear")
        ink = [int((self.p.rgba(self.doc, F(i, 25))[..., 3] > 40).sum()) for i in range(0, 13, 3)]
        self.assertEqual(ink, sorted(ink))
        self.assertGreater(ink[-1], ink[1] * 2)

    def test_hit(self):
        a = self.rect()
        b = O.add_shape(self.doc, "ellipse", w=60, h=60, x=340, y=150, fill="#00FF00")
        self.assertEqual(self.p.hit(self.doc, 0, 300, 180), a["id"])
        self.assertEqual(self.p.hit(self.doc, 0, 365, 180), b["id"])
        self.assertEqual(self.p.hit(self.doc, 0, 50, 50), "")
        O.group(self.doc, [a["id"], b["id"]], 0)
        self.assertEqual(self.p.hit(self.doc, 0, 300, 180), a["id"])
        self.assertEqual(self.p.hit(self.doc, 5, 300, 180), "")

    def test_editing_shows_the_change(self):
        c = self.rect()
        self.p.frame(self.doc, 0)
        new = M.clone(self.doc)
        O.set_content(new, c["id"], fill="#0000FF", w=200)
        a = self.p.rgba(new, 0)
        self.assertEqual(a[180, 320].tolist(), [0, 0, 255, 255])
        self.assertEqual(a[180, 225, 3], 255)
        self.assertEqual(self.p.rgba(self.doc, 0)[180, 320].tolist(), [255, 0, 0, 255])

    def test_other_size_fits(self):
        c = self.rect()
        O.add_key(self.doc, c["id"], "pos", 0)
        O.set_size(self.doc, 360, 640)
        np.testing.assert_allclose(M.value(c, "pos", 0), (180, 320))
        self.assertAlmostEqual(c["base"]["size"], 360 / 640)


if __name__ == "__main__":
    unittest.main()
