"""LIBRARY · dónde está cada archivo (lámina LibraryNube, D-342): `library.cloud` sin ventana y las tres pantallas de
`library_cloud_ui` con la ventana real y el Drive simulado. Nada sale a la red."""
import os
import shutil
import sys
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import tests._qt_env  # noqa: E402,F401

from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])

import library_ui as LU  # noqa: E402
from library import catalog as C  # noqa: E402
from library import cloud as LC  # noqa: E402
from library import schema as S  # noqa: E402
from storage import config as SC  # noqa: E402
from storage import status as ST  # noqa: E402
from tests.test_library_ui import Host  # noqa: E402
from tests.test_storage_status import Base, read, write  # noqa: E402


def wait(cond, secs=10):
    t0 = time.time()
    while time.time() - t0 < secs:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.01)
    return False


class PlainTest(unittest.TestCase):
    def test_words_and_sizes(self):
        self.assertEqual(LC.size_text(8_600_000_000)[-2:], "GB")
        self.assertEqual(LC.size_text(15 * (1 << 20)), "15 MB")
        self.assertEqual(LC.count_text(2342), "2 342")
        self.assertEqual(len(LC.STATES), 7)
        self.assertEqual(LC.job_text({"up": 6, "down": 2, "bytes_left": 240 * (1 << 20)}, (1 << 20)),
                         "Subiendo 6 y bajando 2 · quedan unos 4 min")
        self.assertEqual(LC.CHOICES[0][0], "both")              # de entrada, «Quedarme con las dos»


class ScreenTest(Base):
    def setUp(self):
        super().setUp()
        SC.save(self.cfg_dir, self.cfg)
        self.st._config = None
        self.key = os.path.normcase(os.path.abspath(self.cfg_dir))
        ST.Storage._shared[self.key] = self.st
        self.both = self.delivery("a.jpg")
        self.upload(self.both)
        self.freed = self.delivery("b.jpg", b"entrega-b")
        self.upload(self.freed)
        self.st.request("free_local", [self.freed])
        self.q.run_all()
        self.raw = write(os.path.join(self.sess, "DSC1.ARW"), b"raw")
        self.st.request("upload", [self.raw], base=self.sess)
        self.q.run_all()
        self.here = self.delivery("c.jpg", b"solo aqui")
        self.cat = C.Catalog(C.default_path(self.cfg_dir), S.Schema(self.cfg_dir))
        self.ids = {}
        for p in (self.both, self.freed, self.raw, self.here):
            if not os.path.exists(p):
                os.makedirs(os.path.dirname(p), exist_ok=True)
            self.ids[p] = self.cat.add_asset(p, type="photo")["id"] if os.path.exists(p) else None
        self.win = LU.LibraryScreen(self.cfg_dir, Host(), catalog=self.cat)
        self.win.sync_refresh = True
        self.msgs = []
        self.win.info = self.msgs.append
        self.win.resize(1366, 800)
        self.cloud = self.win.cloud

    def tearDown(self):
        self.win.shutdown()
        self.win.deleteLater()
        app.processEvents()
        ST.Storage._shared.pop(self.key, None)
        super().tearDown()

    def explore(self):
        self.win.go("explore")
        self.win.refresh_results()
        self.assertTrue(wait(lambda: self.cloud.on and len(self.cloud.statuses) >= 3))

    def test_states_on_cards_and_left_column(self):
        self.explore()
        st = {self.cloud.paths[a]: fs.state for a, fs in self.cloud.statuses.items()}
        self.assertEqual(st[self.both], "both")
        self.assertEqual(st[self.here], "local")
        self.assertEqual(st[self.raw], "both")
        self.assertTrue(self.cloud.where.isVisible() or not self.win.isVisible())
        self.assertEqual(self.cloud.where.rows["both"][1].text(), "2")
        self.cloud.set_filter("here")
        hidden = [self.win.results.item(i).isHidden() for i in range(self.win.results.count())]
        self.assertFalse(all(hidden))

    def test_originals_never_freed_and_free_page(self):
        self.explore()
        self.cloud.open_free()
        page = self.cloud.free_page
        freeable = [p for _cb, g in page.checks for p in g.paths]
        self.assertIn(os.path.normcase(self.both), [os.path.normcase(p) for p in freeable])
        self.assertNotIn(os.path.normcase(self.raw), [os.path.normcase(p) for p in freeable])
        kept = LC.free_plan(page.statuses)[1]
        self.assertIn("original", [g.key for g in kept])
        self.assertTrue(page.b_go.text().startswith("Liberar "))
        page.do_free()
        self.assertTrue(wait(lambda: self.cloud.jobs, 5))
        self.q.run_all()
        self.assertTrue(wait(lambda: page.result.isVisibleTo(page), 10))
        self.assertFalse(os.path.exists(self.both))
        self.assertTrue(os.path.exists(os.path.join(self.bin, "a.jpg")))       # a la Papelera
        self.assertTrue(os.path.exists(self.raw))

    def test_right_panel_reasons(self):
        self.explore()
        self.win.pick_asset(self.ids[self.raw])
        self.assertTrue(wait(lambda: self.cloud.block.fs is not None))
        b, why = self.cloud.block.acts["free_local"]
        self.assertFalse(b.isEnabled())
        self.assertIn("original", why.text())

    def test_conflict_page(self):
        self.upload(self.here)
        rid, _ = self.drive_file("PhootFlow/Boda/Entrega/Color/c.jpg")
        self.fake._set(rid, b"del otro equipo")
        time.sleep(0.02)
        write(self.here, b"de este equipo")
        self.upload(self.here)
        self.explore()
        aid = self.ids[self.here]
        self.assertTrue(wait(lambda: self.cloud.statuses.get(aid) and self.cloud.statuses[aid].state == "conflict"))
        self.cloud.open_conflict(self.cloud.statuses[aid])
        page = self.cloud.conflict_page
        self.assertTrue(page.radios["both"].isChecked())
        self.assertTrue(wait(lambda: page.b_do.isEnabled()))
        self.assertIn("conflicto, PC-PRUEBA", page.cards["local"][4].text())
        page.radios["local"].setChecked(True)
        page.do_it()
        self.assertTrue(wait(lambda: self.msgs))
        self.assertIn("Versiones anteriores", self.msgs[-1])
        self.assertEqual(read(self.here), b"de este equipo")


def _jpg(path, color=(200, 60, 90)):
    from PIL import Image
    os.makedirs(os.path.dirname(path), exist_ok=True)
    Image.new("RGB", (64, 48), color).save(path, "JPEG")
    return path


class ThumbsTest(ScreenTest):
    """Lo que solo está en la nube se ve con su miniatura: la guardada al liberar o, si no, la de Drive (una vez)."""

    def test_saved_before_freeing(self):
        from library import cloud_thumbs as CT
        p = _jpg(os.path.join(self.sess, "Entrega", "Color", "foto.jpg"))
        self.upload(p)
        aid = self.cat.add_asset(p, type="photo")["id"]
        self.explore()
        self.assertTrue(wait(lambda: aid in self.cloud.statuses))
        self.cloud.request("free_local", [p])
        self.assertTrue(wait(lambda: self.cloud.jobs, 5))
        self.assertTrue(CT.cached(self.cfg_dir, p))                   # antes de quitarlo de aquí
        self.q.run_all()
        self.assertFalse(os.path.exists(p))
        self.win.refresh_results()
        self.assertTrue(wait(lambda: self.cloud.thumb_paths.get(aid)))
        self.assertEqual(self.win.results._paths[aid], CT.cached(self.cfg_dir, p))
        self.assertTrue(wait(lambda: self.win.thumbs.get(aid) is not None))
        self.assertTrue(self.cloud.where.thumbs.text())
        self.cloud.clear_thumbs()
        self.assertTrue(wait(lambda: not os.path.isdir(CT.folder(self.cfg_dir))))

    def test_asked_to_drive_once(self):
        import io
        from PIL import Image
        from library import cloud_thumbs as CT
        buf = io.BytesIO()
        Image.new("RGB", (40, 30), (10, 200, 10)).save(buf, "PNG")
        asked = []

        def thumb(fid):
            asked.append(fid)
            return buf.getvalue()
        self.fake.thumbnail = thumb
        p = _jpg(os.path.join(self.sess, "Entrega", "Color", "otra.jpg"))
        self.upload(p)
        aid = self.cat.add_asset(p, type="photo")["id"]
        self.st.request("free_local", [p])                           # liberada sin guardar miniatura
        self.q.run_all()
        self.assertIsNone(CT.cached(self.cfg_dir, p))
        self.explore()
        self.assertTrue(wait(lambda: self.cloud.thumb_paths.get(aid)))
        self.cloud.poll()
        wait(lambda: False, 0.3)
        self.assertEqual(len(asked), 1)


class FindTest(ScreenTest):
    """«Buscarlos…»: también lo que el registro no conoce, por nombre, tamaño y fecha; siempre se confirma."""

    def test_moved_file_is_proposed_and_confirmed(self):
        p = write(os.path.join(self.sess, "suelta.jpg"), b"una foto")
        aid = self.cat.add_asset(p, type="photo")["id"]
        club = self.cat.create_entity("client", "Ana")
        self.cat.relate(self.cat.asset(aid)["ref"], "belongs_to", club["ref"])
        other = os.path.join(self.tmp, "Disco2")
        os.makedirs(other)
        moved = os.path.join(other, "suelta.jpg")
        shutil.copy2(p, moved)
        os.remove(p)
        self.explore()
        self.assertTrue(wait(lambda: self.cloud.statuses.get(aid) and self.cloud.statuses[aid].state == "missing"))
        self.assertTrue(self.cloud.miss_bar.title.text().startswith("1 archivo"))
        seen = []
        self.cloud.ask_folder = lambda: other
        self.cloud.confirm_found = lambda props: (seen.extend(props), [x for x in props if x.new])[1]
        self.cloud.find_missing()
        self.assertTrue(wait(lambda: self.msgs))
        self.assertEqual([x.new for x in seen if x.aid == aid], [moved])
        new = self.cat.asset(C.asset_id(moved))
        self.assertIsNotNone(new)
        self.assertIsNone(self.cat.asset(aid))
        self.assertIn(new["id"], self.cat.assets_of(club["ref"]))     # lo hecho a mano va con ella
        self.assertTrue(os.path.exists(moved))                       # el archivo no se toca

    def test_not_proposed_when_unsure(self):
        from library import cloud_find as CFD
        p = write(os.path.join(self.sess, "x.jpg"), b"12345")
        aid = self.cat.add_asset(p, type="photo")["id"]
        a, b = os.path.join(self.tmp, "A"), os.path.join(self.tmp, "B")
        for d in (a, b):
            os.makedirs(os.path.join(d, "s"))
            shutil.copy2(p, os.path.join(d, "s", "x.jpg"))
        os.remove(p)
        props = CFD.propose(self.cat, [aid], self.tmp)
        self.assertIsNone(props[0].new)
        self.assertEqual(len(props[0].others), 2)
        write(os.path.join(b, "s", "x.jpg"), b"otro tamano")
        props = CFD.propose(self.cat, [aid], b)
        self.assertIsNone(props[0].new)
        self.assertIn("otro tamaño", props[0].why)


class OffTest(unittest.TestCase):
    """Sin almacenamiento en uso, LIBRARY es la de siempre."""

    def test_nothing_shows(self):
        import tempfile
        tmp = tempfile.mkdtemp()
        cfg = os.path.join(tmp, "cfg")
        cat = C.Catalog(C.default_path(cfg), S.Schema(cfg))
        win = LU.LibraryScreen(cfg, Host(), catalog=cat)
        try:
            win.go("explore")
            win.refresh_results()
            wait(lambda: False, 0.5)
            self.assertFalse(win.cloud.on)
            self.assertFalse(win.cloud.where.isVisibleTo(win))
        finally:
            win.shutdown()
            win.deleteLater()
            app.processEvents()
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
