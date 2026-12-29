"""MOTION fuera de MOTION: encima del vídeo en el Editor, exportar (también con transparencia), Library, historial, Ctrl+K y la guía."""
import os
import shutil
import tempfile
import time
import unittest
from fractions import Fraction as F
from pathlib import Path
from unittest import mock

import tests._qt_env  # noqa: F401

import cv2
import numpy as np
from PySide6.QtCore import QPointF, Qt
from PySide6.QtWidgets import QApplication

import motion.export as MX
import motion.link as ML
import motion.model as MM
import motion.mov as MOV
import motion.ops as MO
import motion.paint as MP
import video.export as X
import video.model as M
import video.ops as O
import video.over as OV
import video.paint as P
import video_shell as VS
from motion.store import STORE as MS
from tests import video_media as V
from tests.shell_frame_case import FrameCase, pump
from tests.test_motion_view import drag
from video.store import STORE

APP = QApplication.instance() or QApplication([])


def anim(name="Rótulo", color="#FF0000", dur=F(2), x=960, y=540):
    """Un rectángulo de 400 × 200 en un sitio, sobre nada."""
    d = MM.new_project(name)
    MO.add_shape(d, "rect", F(0), dur, w=400, h=200, x=x - 200, y=y - 100, fill=color)
    return d


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="pf_motion_")
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.cfg, self.out = V.folder(self.dir, "cfg"), V.folder(self.dir, "Mis vídeos ñ")
        self.doc = M.new_project("Costa")
        self.photo = V.photo(os.path.join(self.dir, "azul.png"), 640, 360, (0, 0, 255))
        import video.media as MD
        O.add_clip(self.doc, O.add_media(self.doc, MD.probe(self.photo)), dur=F(4))

    def put(self, d=None, at=F(1)):
        self.mpath = MS.save(self.cfg, d or anim())
        self.rec = OV.keep(STORE.motion_dir(self.cfg, self.doc["id"]), self.mpath)
        return O.add_motion(self.doc, self.rec, at)

    def px(self, t, x=.5, y=.5, doc=None):
        p = P.Painter(strict=True)
        a = p.frame(doc or self.doc, F(t), 640, 360)
        p.close()
        return tuple(int(v) for v in a[int(y * 359), int(x * 639)])


class Over(Base):
    def test_over_the_video_only_where_it_paints(self):
        c = self.put()
        self.assertEqual((c["start"], c["dur"], M.duration(self.doc)), (1, 2, 4))
        blue = self.px("1/2")
        self.assertGreater(blue[0], 240)                               # antes de empezar, el vídeo
        self.assertEqual(self.px(2), (0, 0, 255))                      # encima, la animación
        self.assertEqual(self.px(2, .1, .1), blue)                     # lo transparente deja ver el vídeo
        self.assertEqual(self.px("7/2"), blue)

    def test_place_and_fades(self):
        c = self.put()
        O.set_place(self.doc, c["id"], x=.25, size=.5)
        self.assertEqual(self.px(2, .25), (0, 0, 255))
        self.assertGreater(self.px(2, .5)[0], 240)
        O.set_fades(self.doc, c["id"], fade_in=F(1))
        b, _g, r = self.px("3/2", .25)
        self.assertTrue(90 < b < 165 and 90 < r < 165, (b, r))

    def test_the_drawing_is_the_one_of_motion(self):
        """Lo que se ve en el Editor es lo mismo que pinta MOTION, píxel a píxel, a cualquier medida."""
        d = anim(x=700)
        MO.add_text(d, "Marea Alta", F(0), F(2), size=140, color="#FFFFFF")
        MO.set_move(d, [d["layers"][0]["id"]], "in", "slide", dur=F(1))
        self.put(d, F(0))
        for t in (F(1, 5), F(1)):
            p = P.Painter(strict=True)
            got = p.frame(self.doc, t, 960, 540).astype(int)
            im = MP.Painter().rgba(d, t, 960, 540).astype(np.float64)
            k = im[..., 3:] / 255
            want = np.array([254, 0, 0]) * (1 - k) + im[..., 2::-1] * k
            self.assertLess(np.abs(got - want).max(), 6)

    def test_split_trim_and_round_trip(self):
        c = self.put()
        a, b = O.split(self.doc, c["id"], F(2))
        self.assertEqual((a["dur"], b["in"], b["dur"]), (1, 1, 1))
        self.assertEqual(O.trim(self.doc, b["id"], "end", F(5)), 0)    # no llega más allá de su final
        d = M.normalize(M.to_json(self.doc))
        self.assertEqual(M.to_json(d), M.to_json(self.doc))
        self.assertEqual(self.px("5/2", doc=d), (0, 0, 255))

    def test_nothing_changes_alone_and_undo_brings_the_old_one(self):
        ed = O.Editor(self.doc)
        c = ed.do("Poner", O.add_motion, OV.keep(STORE.motion_dir(self.cfg, self.doc["id"]), MS.save(self.cfg, anim())), F(1))
        m = ed.doc["media"][c["media"]]
        self.assertEqual(OV.state(m), "ok")
        d = MS.read(m["orig"])
        MO.set_content(d, d["layers"][0]["id"], fill="#00FF00")
        MO.trim(d, d["layers"][0]["id"], "right", F(3, 5))
        MS.save(self.cfg, d)
        self.assertEqual(OV.state(m), "changed")
        self.assertEqual(self.px(2, doc=ed.doc), (0, 0, 255))          # sigue como estaba
        ed.do("Actualizar", O.update_motion, OV.keep(STORE.motion_dir(self.cfg, self.doc["id"]), m["orig"]))
        c = M.find(ed.doc, c["id"])[2]
        self.assertEqual((self.px(2, doc=ed.doc), c["dur"], c["start"]), ((0, 255, 0), F(13, 5), 1))      # se enseñaba entera: sigue entera
        self.assertEqual(OV.state(ed.doc["media"][c["media"]]), "ok")
        ed.undo()
        self.assertEqual(self.px(2, doc=ed.doc), (0, 0, 255))
        os.remove(m["orig"])
        self.assertEqual(OV.state(m), "missing")
        self.assertEqual(self.px(2, doc=ed.doc), (0, 0, 255))          # sin el original, también

    def test_goes_with_the_project(self):
        self.put()
        STORE.save(self.cfg, self.doc)
        new = STORE.duplicate(self.cfg, self.doc)
        m = next(m for m in new["media"].values() if m["kind"] == "motion")
        self.assertIn(new["id"], m["path"])
        self.assertEqual(self.px(2, doc=STORE.load(self.cfg, new["id"])), (0, 0, 255))

    def test_missing_photo_is_said_before_exporting(self):
        d = MM.new_project("Con foto")
        p = V.photo(os.path.join(self.dir, "logo.png"))
        MO.add_image(d, p, 4 / 3)
        self.put(d)
        self.assertEqual(X.check(self.doc), [])
        os.remove(p)
        self.assertEqual(X.check(self.doc), ["No se encuentra «logo.png»."])
        self.assertEqual(MX.check(d), ["No se encuentra «logo.png»."])


class Out(Base):
    def go(self, e):
        self.assertEqual(e.start().wait(90), "done", e.error)
        self.assertEqual([n for n in os.listdir(self.out) if ".part" in n], [])
        return e.path

    def grab(self, path, k):
        cap = cv2.VideoCapture(path)
        self.assertEqual(int(cap.get(cv2.CAP_PROP_FRAME_COUNT)), self.n)
        cap.set(cv2.CAP_PROP_POS_FRAMES, k)
        a = cap.read()[1]
        cap.release()
        return a

    def test_the_editor_exports_it(self):
        self.put()
        self.n = 100
        a = self.grab(self.go(X.Export(self.doc, os.path.join(self.out, "Costa.mp4"), self.cfg, short=360)), 50)
        b, _g, r = a[180, 320]
        self.assertTrue(r > 200 and b < 60, (b, r))
        b, _g, r = a[30, 30]
        self.assertTrue(b > 200 and r < 60, (b, r))

    def test_mp4_mov_and_pngs(self):
        d = anim("Rótulo ñ", dur=F(1))
        d["w"], d["h"] = 640, 360
        d["layers"][0]["base"]["pos"] = [320, 180]
        d["layers"][0]["base"]["op"] = .5
        self.n = 25
        a = self.grab(self.go(MX.Export(d, os.path.join(self.out, "Rótulo ñ.mp4"), self.cfg)), 12)
        self.assertTrue(100 < a[180, 320][2] < 155 and a[10, 10].max() < 12)
        mov = self.go(MX.Export(d, os.path.join(self.out, "Rótulo ñ.mov"), self.cfg, "mov"))
        at = MOV.frames(mov)
        self.assertEqual(len(at), 25)
        data = Path(mov).read_bytes()
        im = cv2.imdecode(np.frombuffer(data[at[12][0]:sum(at[12])], np.uint8), cv2.IMREAD_UNCHANGED)
        Path(mov + "x").write_bytes(data[:-40])
        self.assertIn("0 imágenes", MOV.verify(mov + "x", 25, 640, 360))      # cortado: se nota
        self.assertEqual((im.shape, tuple(im[10, 10])), ((360, 640, 4), (0, 0, 0, 0)))
        self.assertTrue(126 <= im[180, 320][3] <= 129 and im[180, 320][2] == 255, im[180, 320])      # medio transparente, con su color entero
        self.go(MX.Export(d, os.path.join(self.out, "Fotos"), self.cfg, "png"))
        two = self.go(MX.Export(d, os.path.join(self.out, "Fotos"), self.cfg, "png"))                  # nunca pisa
        self.assertEqual((os.path.basename(two), len(os.listdir(two)), sorted(os.listdir(two))[0]), ("Fotos (2)", 25, "Fotos_00001.png"))

    def test_free_version(self):
        """Con la versión gratuita (D-274) sale todo, también lo transparente, y nada pasa de su medida."""
        import free_export as FE
        d, self.n = anim(dur=F(1, 5)), 5
        with mock.patch.object(FE, "policy", return_value=FE.Policy("video", True, 640, False, [])), \
                mock.patch.object(FE, "finish", wraps=FE.finish) as gate:
            mp4 = self.go(MX.Export(d, os.path.join(self.out, "a.mp4"), self.cfg))
            mov = self.go(MX.Export(d, os.path.join(self.out, "a.mov"), self.cfg, "mov"))
            png = self.go(MX.Export(d, os.path.join(self.out, "a"), self.cfg, "png"))
            self.assertEqual([len(c.args[1]) for c in gate.call_args_list], [1, 0, 5])
            e = MX.Export(d, os.path.join(self.out, "b.mov"), self.cfg, "mov")
            e.size = (1920, 1080)                                    # se empezó con la completa y ya no lo es
            self.assertEqual(e.start().wait(90), "failed")
        self.assertEqual(self.grab(mp4, 2).shape[:2], (360, 640))
        self.assertEqual(MOV.verify(mov, 5, 640, 360), "")
        self.assertEqual({cv2.imdecode(np.fromfile(os.path.join(png, n), np.uint8), cv2.IMREAD_UNCHANGED).shape[:2] for n in os.listdir(png)}, {(360, 640)})
        self.assertEqual(sorted(os.listdir(self.out)), ["a", "a.mov", "a.mp4"])

    def test_cancel_leaves_nothing(self):
        d = anim(dur=F(60))
        for how, name in (("mov", "a.mov"), ("png", "b")):
            e = MX.Export(d, os.path.join(self.out, name), self.cfg, how).start()
            end = time.time() + 60
            while e.progress < .001 and e.state == "running" and time.time() < end:
                time.sleep(.02)
            e.cancel()
            self.assertEqual((e.wait(30), os.listdir(self.out)), ("cancelled", []))


class Shell(FrameCase):
    @classmethod
    def setUpClass(cls):
        cls.env = mock.patch.dict(os.environ, {VS.ENV_VAR: "1"})      # el ajuste guardado lo borra `FrameCase` en cada prueba
        cls.env.start()
        VS.turn(True)
        super().setUpClass()
        cls.dir = tempfile.mkdtemp()
        cls.photo = V.photo(os.path.join(cls.dir, "a.png"), 640, 360, (0, 0, 255))

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls.env.stop()
        VS.turn(False)
        shutil.rmtree(cls.dir, True)

    def setUp(self):
        super().setUp()
        import shell_open as SO
        SO._trips(self.sh).clear()
        self.sh.switch("video")
        self.v = self.sh.video
        self.v._said = None
        self.v.new_doc()
        self.v.add_files([self.photo])
        self.v.player.seek(F(1))
        self.sh.switch("motion")
        self.m = self.sh.motion
        self.m.new_doc()
        self.m.new_text("Marea")
        self.m.show_page("")
        pump()

    def clip(self):
        return next(c for t in M.tracks(self.v.doc, "title") for c in t["clips"])

    def test_there_and_back(self):
        """Llevarla, cambiarla desde allí con el vídeo detrás, y verla cambiada al volver."""
        v, m = self.v, self.m
        self.assertTrue(m.bt["editor"].isEnabled())
        m.press("editor")
        self.assertEqual((m.b_editor.text(), m.b_again.isHidden(), m.c_behind.isHidden()), ("Llevar al Editor", True, True))
        m.b_editor.click()
        pump()
        c = self.clip()
        self.assertEqual((self.sh.env, c["start"], v.tl.sel, v.picked()[0], v.open_page), ("video", 1, c["id"], "motion", "clip"))
        self.assertFalse(v.motion_box.isHidden())
        v.b_motion.click()
        pump(30)
        self.assertEqual((self.sh.env, m.bt["editor"].value(), m.behind_on), ("motion", "Enlazado", True))
        end = time.time() + 10
        while m.back_im is None and time.time() < end:
            pump(5)
        self.assertGreater(m.back_im.pixelColor(20, 20).blue(), 200)         # su foto, sin la animación encima
        m.act("Texto", MO.set_content, m.doc["layers"][0]["id"], text="Marea Alta")
        m.show_page("editor")
        self.assertEqual(m.b_editor.text(), "Actualizarla en el Editor")
        n, old = len(v.ed.history.undo_stack), c["media"]
        m.b_editor.click()
        pump()
        self.assertEqual((self.sh.env, len(v.ed.history.undo_stack)), ("video", n + 1))
        self.assertNotEqual(self.clip()["media"], old)
        self.assertEqual(len(M.tracks(v.doc, "title")[0]["clips"]), 1)
        import shell_open as SO
        self.assertIsNone(SO.trip(self.sh))

    def test_back_button_of_the_frame(self):
        """«Volver a…» del marco: Motion → Vector → Motion, y Editor → Motion → Editor, con lo cambiado en su sitio."""
        import vector_model as VM
        from tests.test_motion_link import logo
        m, v = self.m, self.v
        self.on()
        art = logo()
        path = VM.save(art, os.path.join(self.dir, "Logo.pfvector"))
        self.sh.switch("motion")
        m.new_doc()
        m.bring([path])
        end = time.time() + 20
        while (m.work is not None or m.jobs or m.reading is not None) and time.time() < end:
            pump(3)
        m.edit_link(next(iter(ML.linked(m.doc))))
        pump(20)
        b = self.f.b_back
        self.assertEqual((self.sh.env, b.isVisible(), b.accessibleName()), ("vector", True, "Volver a Motion"))
        dv = self.sh.made("vector")
        self.assertEqual(os.path.normcase(dv.path), os.path.normcase(path))
        art["root"]["children"][0]["children"][1]["children"][0]["style"]["fill"] = "#FF7A5C"
        VM.save(art, path)
        b.click()
        pump(20)
        self.assertEqual((self.sh.env, b.isVisible()), ("motion", False))
        while not m._old_links() and time.time() < end + 10:
            pump(3)
        self.assertIn("ha cambiado", m.l_notice.text())
        m.to_editor()
        pump()
        v.edit_motion(self.clip()["id"])
        pump(20)
        self.assertEqual((self.sh.env, b.isVisible(), b.accessibleName()), ("motion", True, "Volver a Video"))
        old = self.clip()["media"]
        m.new_text("Hola")
        b.click()
        pump(20)
        self.assertEqual((self.sh.env, b.isVisible()), ("video", False))
        self.assertNotEqual(self.clip()["media"], old)               # al volver, ya cambiada

    def test_a_phone_video_stays_upright(self):
        """Lo primero que se trae es vertical: el montaje también, y la animación que se empieza para él. Lo que elige la persona manda."""
        v, m = self.v, self.m
        tall = V.photo(os.path.join(self.dir, "movil.png"), 360, 640)
        v.new_doc()
        v.add_files([tall])
        self.assertEqual(v.doc["format"], "9:16")
        self.assertIn("9:16", v.l_notice.text())
        m.new_doc()
        self.assertEqual((m.doc["w"], m.doc["h"], m.ed.history.undo_stack), (1080, 1920, []))
        v.undo()
        self.assertEqual((v.doc["format"], M.frames(v.doc)), ("16:9", 0))
        v.new_doc()
        v.act("Formato", O.set_format, "1:1")
        v.add_files([tall])
        self.assertEqual(v.doc["format"], "1:1")
        v.new_doc()
        v.add_files([tall, self.photo])                              # de las dos formas: se queda como estaba
        self.assertEqual(v.doc["format"], "16:9")

    def test_changed_on_its_own_is_only_said(self):
        v, m = self.v, self.m
        m.to_editor()
        self.sh.switch("motion")
        m.act("Texto", MO.set_content, m.doc["layers"][0]["id"], text="Otro")
        old = self.clip()["media"]
        self.sh.switch("video")
        pump()
        self.assertEqual(self.clip()["media"], old)
        self.assertIn("ha cambiado en Motion", v.l_notice.text())
        v.b_later.click()
        self.assertNotIn("ha cambiado", v.l_notice.text() if v.notice.isVisible() else "")
        v.later.clear()
        v._notices()
        v.b_notice.click()
        self.assertNotEqual(self.clip()["media"], old)
        self.assertEqual(self.v.motions, {self.m.path: "ok"})

    def test_a_deleted_original_comes_back(self):
        m, v = self.m, self.v
        m.to_editor()
        gone = m.path
        m.new_doc()
        MS.delete(self.cfg, os.path.basename(os.path.dirname(gone)))
        v.edit_motion(self.clip()["id"])
        pump()
        self.assertEqual((self.sh.env, len(m.doc["layers"]), bool(m.in_editor())), ("motion", 1, True))

    def test_touching_it_on_the_picture(self):
        v = self.v
        self.m.to_editor()
        pump()
        v.player.seek(F(2))
        s, c = v.stage, self.clip()
        box = s.motion_box(c)
        a = box.topLeft() + QPointF(60, 60)                          # por lo transparente también se agarra, ya elegida
        drag(s, a, a + QPointF(80, 0), Qt.ControlModifier)
        self.assertAlmostEqual(self.clip()["place"]["x"], .5 + 80 / s.picture().width(), 3)
        v.undo()
        self.assertEqual(self.clip()["place"]["x"], .5)
        v.tl.choose("")
        drag(s, a, a)                                                # sin elegir, lo transparente no la agarra
        self.assertEqual(v.picked()[0], "")

    def test_actions_history_and_other_modules(self):
        from actions import bind as AB
        from actions import registry as R
        from history import live as HL
        m = self.m
        self.assertEqual((AB.missing("motion"), AB.missing("video")), ([], []))
        self.assertGreater(len(R.actions("motion")), 40)
        m.tl.choose([m.doc["layers"][0]["id"]])
        self.assertTrue(AB.run("motion.in.letters"))
        self.assertEqual(m.doc["layers"][0]["moves"]["in"]["kind"], "letters")
        self.assertIsNotNone(HL.tracker("motion"))
        h = AB.history("motion")
        tok = h.token()
        AB.run("motion.shape.star")
        self.assertEqual(len(m.doc["layers"]), 2)
        self.assertTrue(h.rollback(tok))
        self.assertEqual(len(m.doc["layers"]), 1)
        self.assertTrue(h.hist_restore(h.state_of_doc(m.doc)))
        self.assertIsInstance(h.thumbnail(), bytes)

    def test_export_from_the_window(self):
        m = self.m
        import export_visible as EV
        out = os.path.join(self.dir, "Marea.mov")
        m.act("Medida", MO.set_size, 1080, 1080)
        with mock.patch.object(EV, "note_exports") as note:
            m.export_to(out, "mov")
            self.assertIn("Cancelar", m.b_notice.text())
            end = time.time() + 90
            while m.job is not None and time.time() < end:
                pump(10)
        self.assertTrue(os.path.isfile(out), m.l_notice.text())
        note.assert_called_once_with([out], derived_from=m.path, module="motion")


class Library(Base):
    def setUp(self):
        super().setUp()
        VS.turn(True)
        self.addCleanup(VS.turn, False)

    def test_what_uses_what_and_covers(self):
        from library import catalog as C
        from library import link as LK
        from motion import cover
        logo = V.photo(os.path.join(self.dir, "logo.png"))
        d = anim()
        MO.add_image(d, logo, 4 / 3)
        self.put(d)
        STORE.save(self.cfg, self.doc)
        self.assertTrue(cover.png(self.mpath, 200).startswith(b"\x89PNG"))
        cat = C.Catalog(C.default_path(self.cfg))
        self.addCleanup(cat.close)
        from library.adapters import default_adapters
        cat.adapters = default_adapters(self.cfg)
        self.assertEqual(cat.refresh(), [])
        mine = cat.by_path(self.mpath)
        self.assertEqual((mine["type"], mine["module"], mine["meta"]["layers"]), ("motion.project", "motion", 2))
        self.assertEqual(LK.open_target(cat, mine["id"]).env, "motion")
        use = cat.usage(mine["ref"])
        self.assertEqual([[os.path.basename(x["path"]) for x in use[k]] for k in ("uses", "used_in")], [["logo.png"], ["proyecto.pfvideo"]])

    def test_guide(self):
        from academy import store as S
        from actions import registry as R
        st = S.Store(self.cfg)
        t = next(t for t in st.tutorials() if t["id"] == "motion-rotulo-en-tu-video")
        for a in t["actions"]:
            self.assertIsNotNone(R.get(a), a)
        root = Path(__file__).resolve().parent.parent
        src = "".join(p.read_text(encoding="utf-8") for p in [*(root / "video").glob("*.py"), *(root / "motion").glob("*.py"), root / "shell_frame.py"])
        import re
        for word in re.findall(r"\*\*(.+?)\*\*", t["body_md"]):
            self.assertIn(word, src)
        VS.turn(False)
        self.assertNotIn("motion-rotulo-en-tu-video", {t["id"] for t in S.Store(self.cfg).tutorials()})


if __name__ == "__main__":
    unittest.main()
