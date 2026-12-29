"""VIDEO enlazado con el resto: abrir un montaje por la puerta del Shell, «Últimos trabajos», «Dónde se usa», y nada de eso con VIDEO apagado."""
import os
import shutil
import tempfile
import unittest
from fractions import Fraction as F
from pathlib import Path
from unittest import mock

import recent_works as RW
import shell_open as SO
import shell_shortcuts as SC
import video.model as M
import video.ops as O
import video_shell as VS
from library import catalog as C
from library import link as LK
from tests import video_media as V
from tests.shell_frame_case import FrameCase
from video import cover
from video import media as MD
from video.store import STORE


def saved(cfg: str, name: str, paths, extra=()) -> str:
    """Un montaje guardado con `paths`; `extra` se trae y no se pone."""
    d = M.new_project(name)
    for p in paths:
        r = MD.probe(p)
        mid = O.add_media(d, r)
        O.add_sound(d, mid, F(0)) if r["kind"] == "audio" else O.add_clip(d, mid)
    for p in extra:
        O.add_media(d, MD.probe(p))
    return STORE.save(cfg, d)


class Files(unittest.TestCase):
    def setUp(self):
        self.cfg, self.d = tempfile.mkdtemp(), tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.cfg, True)
        self.addCleanup(shutil.rmtree, self.d, True)
        self.addCleanup(VS.turn, False)
        self.photo, self.clip = V.photo(os.path.join(self.d, "b.jpg")), V.video(os.path.join(self.d, "a.mp4"), 50)
        self.spare = V.photo(os.path.join(self.d, "z.jpg"))
        self.p = saved(self.cfg, "Viaje a la costa", [self.clip, self.photo], [self.spare])

    def test_recent_works_with_its_picture(self):
        self.assertEqual(RW._docs(self.cfg), [])
        VS.turn(True)
        r, = RW._docs(self.cfg)
        self.assertEqual((r.name, r.sub, r.target, r.path, r.doc_id), ("Viaje a la costa", "Video", "video", self.p, M.normalize(STORE.read(self.p))["id"]))
        self.assertEqual(RW.places([r]), ["video"])
        self.assertTrue(RW.picture(self.cfg, r).startswith(b"\xff\xd8"))
        self.assertEqual(max(cover.frame(self.p, 480).shape), 480)
        self.assertIsNone(cover.jpeg(saved(self.cfg, "Vacío", []), 480))

    def test_library_says_where_it_is_used(self):
        VS.turn(True)
        cat = C.open_catalog(self.cfg) if hasattr(C, "open_catalog") else C.Catalog(C.default_path(self.cfg))
        self.addCleanup(cat.close)
        from library.adapters import default_adapters
        cat.adapters = default_adapters(self.cfg)
        self.assertEqual(cat.refresh(), [])
        mine = cat.by_path(self.p)
        self.assertEqual((mine["type"], mine["module"], mine["name"], mine["meta"]["clips"]), ("video.project", "video", "Viaje a la costa", 2))
        self.assertEqual({b["name"] for b in cat.usage(mine["ref"])["uses"]}, {"a.mp4", "b.jpg"})             # lo que no está puesto, no
        self.assertEqual([b["id"] for b in cat.usage(cat.by_path(self.clip)["ref"])["used_in"]], [mine["id"]])
        t = LK.open_target(cat, mine["id"])
        self.assertEqual((t.kind, t.env, LK.open_choices(cat, mine["id"])[0].label), ("env", "video", "Abrir en Video"))
        self.assertNotIn(mine["id"], cat._private_ids())
        VS.turn(False)
        cat.adapters = default_adapters(self.cfg)
        cat.refresh()
        self.assertEqual(cat.usage(cat.by_path(self.clip)["ref"])["used_in"], [])
        self.assertIn(mine["id"], cat._private_ids())                                                          # apagado, ni el que ya estaba
        self.assertNotIn(".pfvideo", {**SO.DOC_EXT, **LK.DOC_EXT_ENV})

    def test_exported_mp4_comes_from_its_project(self):
        import export_visible as EV
        from library import exports as LX
        VS.turn(True)
        out = V.video(os.path.join(self.d, "Viaje a la costa.mp4"), 25)
        real = LX.record_export
        with mock.patch.object(LX, "record_export", lambda *a, **k: real(*a, cfg_dir=self.cfg, **k)):         # nunca en la Library de verdad
            EV.note_exports([out], derived_from=self.p, module="video")
        self.assertTrue(LX.flush())
        cat = C.Catalog(C.default_path(self.cfg))
        self.addCleanup(cat.close)
        a, b = cat.by_path(out), cat.by_path(self.p)
        self.assertEqual(a["module"], "video")
        r, = cat.relations(a["ref"], "derived_from", direction="out")
        self.assertIn(b["ref"], r.values())


class Guide(unittest.TestCase):
    def test_guide_only_with_video_and_only_what_exists(self):
        import re
        from academy import store as S
        from actions import registry as R
        root = Path(__file__).resolve().parent.parent
        self.addCleanup(VS.turn, False)
        cfg = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, cfg, True)
        VS.turn(False)
        self.assertNotIn("video-primer-video", {t["id"] for t in S.Store(cfg).tutorials()})
        VS.turn(True)
        st = S.Store(cfg)
        t = next(t for t in st.tutorials() if t["id"] == "video-primer-video")
        self.assertEqual(st.problems(t), [])
        src = "".join(p.read_text(encoding="utf-8") for p in [*(root / "video").glob("*.py"), root / "history_ui.py", root / "shell_frame.py"])
        for label in re.findall(r"\*\*([^*]+)\*\*", t["body_md"]):
            self.assertIn(label, src)
        for aid, key in (("file.add", "Ctrl+I"), ("edit.split", "S"), ("edit.remove", "Delete"), ("file.export", "Ctrl+E"), ("view.play", "Space")):
            self.assertIn(key, R.get("video." + aid).keys)


class Doors(FrameCase):
    @classmethod
    def setUpClass(cls):
        cls.env = mock.patch.dict(os.environ, {VS.ENV_VAR: "1"})
        cls.env.start()
        super().setUpClass()
        cls.dir = tempfile.mkdtemp()
        cls.photo, cls.clip = V.photo(os.path.join(cls.dir, "b.jpg")), V.video(os.path.join(cls.dir, "a.mp4"), 50)
        cls.sh.switch("video")
        cls.v = cls.sh.made("video")
        cls.sh.switch("events")

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls.env.stop()
        VS.turn(False)

    def test_open_by_the_shell_door(self):
        a, b = saved(self.v.cfg, "Uno", [self.photo]), saved(self.v.cfg, "Dos", [self.clip])
        self.assertEqual((SO.place_of(a), SO.DOC_EXT[".pfvideo"]), ("video", "video"))
        self.sh.switch("events")
        self.assertTrue(self.sh.open_in(None, a, volver=True))
        self.assertEqual((self.sh.env, self.v.doc["name"], self.v.path, SO.current_ref(self.sh)), ("video", "Uno", a, a))
        self.assertTrue(SO.go_back(self.sh))
        self.assertEqual(self.sh.env, "events")
        r = SC.jump(self.sh, {"name": "", "target": "video", "start": {"kind": "file", "value": b}})          # «Últimos trabajos»
        self.assertEqual((r.notes, self.v.doc["name"]), ([], "Dos"))

    def test_one_from_outside_never_overwrites(self):
        a = saved(self.v.cfg, "De casa", [self.photo])
        out = shutil.copy(a, os.path.join(self.dir, "de casa.pfvideo"))
        before = Path(out).read_bytes()
        self.assertTrue(self.v.open_path(out))
        self.assertNotEqual(self.v.path, a)
        self.assertTrue(os.path.isfile(a) and Path(out).read_bytes() == before)
        with open(out, "w") as f:
            f.write("{roto")
        name = self.v.doc["name"]
        self.assertFalse(self.v.open_path(out))
        self.assertIn("no se puede leer", self.v.l_notice.text())
        self.assertEqual(self.v.doc["name"], name)

    def test_damaged_one_opens_its_last_version(self):
        a = saved(self.v.cfg, "Con versión", [self.photo])
        with open(a, "w") as f:
            f.write("{roto")
        self.assertTrue(self.v.open_path(a))
        self.assertEqual(self.v.doc["name"], "Con versión")

    def test_double_click(self):
        from visor import bridge as B
        a = saved(self.v.cfg, "Doble clic", [self.photo])
        self.assertEqual(B.document(["PhootFlow.exe", a]), ("video", a))
        VS.turn(False)
        try:
            self.assertIsNone(B.document(["PhootFlow.exe", a]))
        finally:
            VS.turn(True)

    def test_history_strip_and_export_noted(self):
        import history_shell as HSH
        from history import live as HL
        import export_visible as EV
        a = saved(self.v.cfg, "Con historial", [self.photo])
        self.assertTrue(self.sh.open_in(None, a))
        self.v.act("Formato", O.set_format, "1:1")
        host = self.sh.history_host if hasattr(self.sh, "history_host") else None
        self.assertTrue(host is None or host.env == "video")
        self.assertIsNotNone(HSH.store())
        tr = HL.tracker("video")
        tr.flush()
        fid, _ = tr.current()
        self.assertEqual(HSH.store().action(HSH.store().active(fid)["cursor"])["label"], "Formato")
        # al acabar de sacar el vídeo: el MP4 «sale de» su montaje
        e = mock.Mock(state="done", path=os.path.join(self.dir, "fuera.mp4"), noted=False)
        self.v.job, self.v.poll, self.v.job_from = e, mock.Mock(), a
        with mock.patch.object(EV, "note_exports") as note:
            self.v._export_step()
        note.assert_called_once_with([e.path], derived_from=a, module="video")

    def test_new_and_copy(self):
        import work_copy as WC
        a = saved(self.v.cfg, "Boda", [self.photo])
        new = WC.copy_work(self.v.cfg, a)
        self.assertNotEqual(new, a)
        self.assertEqual([m["path"] for m in STORE.read(new)["media"].values()], [self.photo])
        SC.jump(self.sh, {"name": "", "target": "video", "start": {"kind": "new", "value": "blank"}})
        self.assertTrue(self.v.fresh and not self.v.path)


if __name__ == "__main__":
    unittest.main()
