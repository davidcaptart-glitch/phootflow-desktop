"""PhootFlow en directo: la ventana con el motor de verdad y la cámara simulada (sin fotos reales ni red)."""
import tests._qt_env  # noqa: F401
import gc
import json
import os
import shutil
import tempfile
import time
import unittest
from unittest import mock

from PySide6.QtCore import QEvent, QEventLoop, QPoint, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog

import engine as E
import session_presets as SP
from live import alerts as A
from live import closing as K
from live import close_view as CV
from live import events as EV
from live import now_view as N
from live import review_view as RV
from live import session as L
from live import view as V
from tests import live_camera as C
from workspaces import registry as R

app = QApplication.instance() or QApplication([])


def spin(ms):
    """Con el bucle de eventos real: `QTest.qWait` no deja correr a los hilos del motor."""
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


class Base(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.cfg = os.path.join(self.root, "cfg")
        self.folder = os.path.join(self.root, "Boda de prueba", "Llegan")
        os.makedirs(self.folder)
        self.cam = C.Camera(self.folder, size=(480, 320))
        C.share_develops(self)
        self.views = []
        self.v = self.view()

    def tearDown(self):
        for v in self.views:
            v.shutdown()
            v.close()
            v.deleteLater()
        self.views, self.v = [], None
        app.sendPostedEvents(None, QEvent.DeferredDelete)       # aquí, no cuando a Python le toque recogerla en un hilo del motor
        gc.collect()
        shutil.rmtree(self.root, ignore_errors=True)

    def view(self):
        v = V.LiveView(self.cfg, session_kw=dict(settle=0.1, poll=0.05, workers=1, long_side=400))
        v.resize(1290, 770)
        v._choose_dir = lambda *a: self.folder
        v._ask = lambda *a: True
        v._warn = mock.Mock()
        v.show()
        v.activateWindow()                                                  # sin ventana activa, Qt no atiende los atajos
        app.processEvents()
        self.views.append(v)
        return v

    def begin(self, v=None):
        v = v or self.v
        v.new_event()
        v.pick_folder()
        self.assertTrue(v.start_event())
        return v.now

    def until(self, ok, sec=40):
        t = time.time()
        while not ok() and time.time() - t < sec:
            spin(40)
        self.assertTrue(ok())

    def arrive(self, n=1, **kw):
        s = self.v.s
        want = len(s.photos) + n
        for _ in range(n):
            self.cam.take(jpg_file=False, **kw)
        self.until(lambda: len(s.photos) == want and s.idle() and all(
            r["version"] for r in s.listing() if r["state"] == L.DONE))
        self.v.now.refresh()
        self.v.now.swapped = 0.0


class Start(Base):
    def test_registered_in_development_and_not_for_sale(self):
        import derechos as D
        import entitlements as E
        w = R.get("live")
        self.assertIn(w, R.all_workspaces())
        self.assertNotIn(w.grant, {g for g, _, _ in D.GRANTS})              # sin alta comercial (D-212)
        self.assertNotIn(w.product, D.catalog_v1()["productos"])
        self.assertTrue(R.access(w, E.Entitlements(None)).ok)
        photo = E.Entitlements({g: None for g in D.CATALOGO_V1["composiciones"]["PF-PHO"]})
        no = R.access(w, photo)
        self.assertFalse(no.ok)
        self.assertIn("en desarrollo", no.message)
        self.assertTrue(R.access(w, E.Entitlements({g: None for g in D.CATALOGO_V1["composiciones"]["PF-ALL"]})).ok)

    def test_empty_folder_waits_and_the_first_photo_shows_up_alone(self):
        self.assertFalse(self.v.frame.nav.item(2).flags() & Qt.ItemIsEnabled)
        self.v.new_event()
        self.assertFalse(self.v.b_start.isEnabled())                        # sin carpeta no se empieza
        self.v.pick_folder()
        self.assertEqual(self.v.name.text(), "Boda de prueba")              # no «Llegan»
        self.v.start_event()
        self.assertEqual(self.v.frame.current(), "now")
        self.assertIn("primera foto", self.v.now.photo.message)
        self.assertFalse(self.v.now.b_keep.isEnabled())
        self.arrive()
        self.until(lambda: self.v.now.key == "DSC00001.ARW" and self.v.now.photo.pm.width() > 0)
        self.assertEqual((self.v.now.f_in.value.text(), self.v.now.f_todo.value.text()), ("1", "1"))
        self.assertIn("Boda", self.v.now.photo.caption)

    def test_checking_the_folder_leaves_nothing_in_it(self):
        self.assertTrue(EV.check_folder(self.folder)["ok"])
        self.assertEqual(os.listdir(self.folder), [])
        self.assertFalse(EV.check_folder(os.path.join(self.root, "no"))["ok"])

    def test_going_on_later_with_the_same_name_style_and_decisions(self):
        now = self.begin()
        self.v.name.setText("Laura y Pablo")
        self.v._renamed()
        deporte = SP.BUILTIN["Deporte"]
        self.v.set_style("Deporte", dict(EV.base_values(), **{k: x for k, x in deporte.items() if k[0] != "_"}))
        self.arrive(2)
        now.decide(keep=True, fav=True)
        kept = now.key
        self.v.stop_event()
        self.assertFalse(self.v.frame.nav.item(2).flags() & Qt.ItemIsEnabled)
        w = self.view()
        e = EV.recent(self.cfg)[0]
        self.assertEqual((e["name"], e["preset"]), ("Laura y Pablo", "Deporte"))
        self.assertTrue(w.resume_event(e))
        self.assertEqual((w.title.text(), w.s.st.style_name, w.s.st.look), ("Laura y Pablo", "Deporte", "Vivo"))
        self.assertTrue(w.s.photos[kept].fav and w.s.photos[kept].reviewed)
        self.assertEqual(w.now.fresh, set())                                # lo de antes no es «NUEVA»

    def test_the_name_on_top_is_the_event_and_is_changed_right_there(self):
        import shell_rename as SRN
        self.assertIsNone(self.v.doc)                                       # sin evento, arriba va el nombre del espacio
        self.assertFalse(self.v.title.isEnabled())
        self.begin()
        SRN.field(self.v.title, "Laura y Pablo")
        self.assertEqual((self.v.doc["name"], self.v.name.text(), EV.recent(self.cfg)[0]["name"]), ("Laura y Pablo",) * 3)
        SRN.field(self.v.title, "  ")                                       # vacío: se queda el de antes
        self.assertEqual((self.v.title.text(), self.v.doc["name"]), ("Laura y Pablo",) * 2)

    def test_inside_the_frame_the_photo_reaches_the_edges_and_the_buttons_stay_clear(self):
        now = self.begin()
        self.v.set_air((100, 60, 10, 90))
        m = self.v.frame.pages.contentsMargins()
        self.assertEqual((m.left(), m.top(), m.right(), m.bottom()), (0, 0, 0, 0))
        QApplication.processEvents()
        at = now.b_pause.mapTo(now, now.b_pause.rect().topLeft())
        self.assertGreaterEqual(at.y(), 60)
        self.assertLessEqual(now.list.mapTo(now, now.list.rect().bottomLeft()).y(), now.height() - 90)
        self.assertGreaterEqual(now.photo.mapTo(now, now.photo.rect().topLeft()).x(), 100)
        self.v.frame.go("wall")
        self.assertEqual(self.v.frame.pages.contentsMargins().left(), 100)
        self.v.set_air(None)
        self.assertEqual(self.v.frame.pages.contentsMargins().left(), 0)

    def test_the_events_menu_starts_one_or_goes_on_with_another(self):
        self.begin()
        self.v.stop_event()
        self.v._fill_events()
        acts = [a for a in self.v.events_menu.actions() if not a.isSeparator()]
        self.assertEqual(len(acts), 2)
        acts[1].trigger()
        self.assertIsNotNone(self.v.s)
        self.v._fill_events()                                               # el que ya está abierto no se ofrece
        self.assertEqual(len([a for a in self.v.events_menu.actions() if not a.isSeparator()]), 1)

    def test_the_same_event_in_two_windows_is_told_and_nothing_breaks(self):
        self.begin()
        w = self.view()
        w.new_event()
        w.pick_folder()
        self.assertFalse(w.start_event())
        self.assertIn("otra ventana", w.ev_error.text())
        self.assertIsNone(w.s)
        self.assertIsNotNone(self.v.s)

    def test_damaged_recent_list_is_just_empty(self):
        os.makedirs(os.path.join(self.cfg, "directo"))
        for bad in ("{", '{"a": 1}', '[1, {"name": "x"}]'):
            with open(os.path.join(self.cfg, "directo", "recientes.json"), "w") as f:
                f.write(bad)
            self.assertEqual(EV.recent(self.cfg), [])
        self.v._refresh_panel()

    def test_setup_panel_only_gives_values_back(self):
        self.begin()
        seen = []

        def run(dlg):
            seen.append(dlg)
            dlg.v["look"] = "Vivo"
            dlg.preset_name = ""
            return QDialog.Accepted
        self.v._exec = run
        self.v.open_setup()
        self.assertEqual((self.v.preset, self.v.s.st.look), ("Elegido a mano", "Vivo"))
        self.assertEqual(seen[0].current["style"], "Boda")

    def test_card_cannot_be_the_event_folder_or_hold_it(self):
        self.begin()
        for d in (self.folder, os.path.dirname(self.folder), os.path.join(self.folder, "Editadas")):
            self.v._choose_dir = lambda *a, d=d: d
            self.v.add_card()
        self.assertEqual((len(self.v.s.sources), self.v._warn.call_count), (0, 3))


    def test_nothing_steals_the_focus_and_the_keys_work_from_the_start(self):
        now = self.begin()
        self.assertIs(app.activeWindow(), self.v)
        self.assertTrue(now.hasFocus())


class Settings(unittest.TestCase):
    def test_same_settings_as_the_events_window(self):
        import app as APP
        with tempfile.TemporaryDirectory() as d, mock.patch.object(APP, "CFG_DIR", d):
            m = APP.Main()
            for p in SP.BUILTIN.values():
                m.apply_snapshot({k: v for k, v in p.items() if k[0] != "_"})
                a, b = m.settings(), EV.settings_from(m.snapshot(), d)
                for f in ("style", "style_name", "uniform", "camera_look", "camera_profile", "cull_eyes", "nr", "straighten",
                          "ev_comp", "cull_focus", "cull_exposure", "cull_dupes", "sensitivity", "ratios", "sizes", "quality",
                          "bw", "bw_style", "look", "bokeh", "portrait", "undereye", "smart_crop", "auto_enhance",
                          "keep_exif", "write_xmp", "archive_originals", "export_original_ratio"):
                    self.assertEqual(getattr(a, f), getattr(b, f), f)
            m.close()

    def test_nothing_that_deletes_comes_from_a_preset(self):
        st = EV.settings_from({"del_disc": True, "trash_orig": True, "zip": True})
        self.assertFalse(st.delete_discards or st.trash_originals)

    def test_unknown_values_do_not_break(self):
        st = EV.settings_from({"style": "Uno que ya no existe", "ratios": ["9:9"], "raro": 1, "look": None})
        self.assertEqual((st.ratios, st.look), ([], E.Settings().look))


class Now(Base):
    def key(self, k):
        QTest.keyClick(self.v.now, k)

    def test_keys_decide_and_undo(self):
        now = self.begin()
        self.arrive(2)
        ph = self.v.s.photos[now.key]
        self.key(Qt.Key_P)
        self.assertTrue(ph.reviewed and ph.keep and now.b_keep.isChecked())
        self.key(Qt.Key_F)
        self.assertTrue(ph.fav and now.b_fav.isChecked())
        self.key(Qt.Key_X)
        self.assertTrue(ph.reviewed and not ph.keep and now.b_out.isChecked())
        self.assertTrue(os.path.exists(ph.path))                            # descartar no toca nada
        for _ in range(3):
            QTest.keyClick(now, Qt.Key_Z, Qt.ControlModifier)
        self.assertFalse(ph.reviewed or ph.fav)
        self.assertFalse(now.b_undo.isEnabled())

    def test_arrows_only_move_and_a_new_photo_does_not_take_you_away(self):
        now = self.begin()
        self.arrive(3)
        last = now.key
        self.key(Qt.Key_Left)
        mine = now.key
        self.assertNotEqual(mine, last)
        self.assertTrue(now.b_last.isVisible())
        self.assertFalse(any(p.reviewed for p in self.v.s.photos.values()))
        self.arrive()
        self.assertEqual(now.key, mine)
        self.assertIn("DSC00004.ARW", now.fresh)
        self.key(Qt.Key_End)
        self.assertEqual(now.key, "DSC00004.ARW")
        self.assertFalse(now.b_last.isVisible())
        self.key(Qt.Key_Right)                                              # no hay más allá de la última
        self.assertEqual(now.key, "DSC00004.ARW")

    def test_a_tap_meant_for_the_previous_photo_does_not_decide_the_new_one(self):
        now = self.begin()
        self.arrive()
        self.arrive()
        now.swapped = now.clock() - 0.1
        self.key(Qt.Key_X)
        self.assertFalse(any(p.reviewed for p in self.v.s.photos.values()))
        self.assertIn("otra foto", now.said.text())
        now.swapped = now.clock() - 1
        self.key(Qt.Key_X)
        self.assertTrue(self.v.s.photos[now.key].reviewed)

    def test_the_last_one_is_the_last_to_arrive_even_with_a_camera_running_late(self):
        now = self.begin()
        self.arrive()
        slow = C.Camera(self.folder, prefix="OTR", size=(480, 320), seed=50, clock=C.T0.replace(hour=9))
        slow.take(jpg_file=False)
        self.until(lambda: "OTR00001.ARW" in self.v.s.photos and self.v.s.idle())
        now.refresh()
        self.assertEqual(self.v.s.listing()[0]["key"], "OTR00001.ARW")      # la primera por hora…
        self.assertEqual((now.key, now.model.rows[0]["key"]), ("OTR00001.ARW",) * 2)     # …y la última en llegar

    def test_space_pauses_wherever_you_clicked_before(self):
        now = self.begin()
        self.arrive()
        QTest.mouseClick(now.b_keep, Qt.LeftButton)
        self.key(Qt.Key_Space)
        self.assertTrue(self.v.s.paused)
        self.assertTrue(self.v.s.photos[now.key].keep)
        self.assertEqual((now.band.isVisible(), now.b_pause.text()), (True, "Seguir"))
        self.cam.take(jpg_file=False)
        self.until(lambda: len(self.v.s.photos) == 2)                       # siguen entrando, sin revelar
        now.refresh()
        self.assertIn("Hay 1 esperando", now.band.text.text())
        now.band.action.emit("resume")
        self.until(lambda: self.v.s.idle())
        now.refresh()
        self.assertFalse(now.band.isVisible())

    def test_damaged_photo_one_band_and_it_stays_until_you_say(self):
        now = self.begin()
        self.v.s.watch.give_up = 0.2
        self.arrive()
        shot = self.cam.shoot(jpg_file=False)
        C.write(self.cam.paths(shot)[0], shot["raw"], stop_at=0.5)
        self.until(lambda: any(n["kind"] == "damaged" for n in self.v.s.notices))
        now.refresh()
        self.assertIn("DSC00002.ARW", now.band.text.text())
        spin(1300)
        self.assertTrue(now.band.isVisible())
        now._alert_action("ack")
        self.assertFalse(now.band.isVisible())

    def test_folder_lost_red_until_it_comes_back(self):
        now = self.begin()
        self.arrive()
        real, gone = os.scandir, os.path.normcase(self.folder)

        def scandir(p="."):
            if os.path.normcase(os.path.abspath(p)) == gone:
                raise OSError(53, "no responde")
            return real(p)
        with mock.patch("os.scandir", scandir), mock.patch("os.listdir", side_effect=OSError(53, "no responde")):
            self.until(lambda: now.band.isVisible() and "no responde" in now.band.text.text(), 10)
            now._alert_action("ack")                                        # verlo no lo arregla: sigue
            spin(1200)
            self.assertTrue(now.band.isVisible())
            self.assertEqual((now.band.now[0], now.state["folder"].text()), (A.RED, "no responde"))
            self.assertEqual((now.f_live.value.text(), now.b_pause.text()), ("● Parado", "Reintentar"))
            now.toggle_pause()                                              # Espacio: vuelve a mirar, no pausa
            self.assertFalse(self.v.s.paused)
        self.until(lambda: not now.band.isVisible(), 10)
        self.assertEqual(now.b_pause.text(), "Pausar")

    def test_no_discard_proposals_when_switched_off(self):
        now = self.begin()
        self.arrive(3)
        self.arrive(blur=9)
        self.assertTrue(now.row()["proposal"])
        self.assertIn("Descartar", now.photo.mark)
        self.v.sw_propose.click()
        self.assertEqual(self.v.s.proposals, {})
        self.assertTrue(self.v.s.photos[now.key].keep)
        self.v.sw_propose.click()
        self.assertIn(now.key, self.v.s.proposals)

    def test_a_decision_that_cannot_be_saved_is_told_and_not_kept(self):
        now = self.begin()
        self.arrive()
        with mock.patch.object(self.v.s, "_write_rows", side_effect=OSError(28, "sin sitio")):
            self.key(Qt.Key_P)
        self.assertFalse(self.v.s.photos[now.key].reviewed or now.b_keep.isChecked())
        self.assertIn("No se ha podido guardar", now.said.text())

    def test_retouch_goes_to_studio_and_back(self):
        self.v.host = mock.Mock()
        now = self.begin()
        self.arrive()
        self.key(Qt.Key_R)
        (env, path, back, trip), kw = self.v.host.open_in.call_args
        self.assertEqual((env, os.path.basename(path), back, trip), ("studio", now.key, "ws:live", True))
        self.assertTrue(kw["init"])

    def test_paints_with_every_state(self):
        now = self.begin()
        self.arrive(2)
        base = now.model.rows[0]
        now.model.set_rows([dict(base, key=f"k{i}", state=st, version="" if i % 2 else "1", proposal="x" if i == 3 else "",
                                 reviewed=i > 5, keep=i > 6, fav=i > 5)
                            for i, st in enumerate((L.QUEUED, L.WORKING, L.FAILED, L.DONE, L.ASIDE, L.LATE, L.DONE, L.DONE))])
        self.assertFalse(self.v.grab().isNull())
        self.assertTrue(all(N.state_words(r) for r in now.model.rows))


class Words(unittest.TestCase):
    def test_every_kind_of_alert_has_its_words_and_a_way_out(self):
        for k in L.LiveSession.ORDER + ("faces", "algo_nuevo"):
            level, title, _text, acts = A.words({"id": 1, "kind": k, "about": "a.ARW", "text": "t", "data": {}}, {})
            self.assertIn(level, (A.RED, A.AMBER, A.GREY), k)
            self.assertTrue(title and acts, k)

    def test_recent_events_file_has_only_what_is_needed(self):
        with tempfile.TemporaryDirectory() as d:
            for i in range(EV.MAX + 5):
                EV.remember(d, os.path.join(d, str(i)), {"name": str(i)})
            EV.remember(d, os.path.join(d, "20"), {"name": "otra vez"})
            r = EV.recent(d)
            self.assertEqual((len(r), r[0]["name"]), (EV.MAX, "otra vez"))
            self.assertEqual(sum(e["folder"].endswith("20") for e in r), 1)
            with open(os.path.join(d, "directo", "recientes.json"), encoding="utf-8") as f:
                self.assertEqual(set(json.load(f)[0]), {"name", "folder", "at"})


class Review(Base):
    def open(self, n=4, **kw):
        self.begin()
        self.arrive(n, **kw)
        self.v.frame.go("review")
        page = self.v.review
        self.until(lambda: page.model.rows and page.key)
        page.setFocus()
        return page

    def press(self, page, key):
        QTest.keyClick(page, key)
        app.processEvents()

    def test_deciding_goes_to_the_next_one_and_a_new_photo_does_not_move_you(self):
        page = self.open()
        self.assertEqual((page.key, page.todo.text()), ("DSC00001.ARW", "4 de 4 por revisar"))
        self.press(page, Qt.Key_P)
        self.assertEqual((page.key, page.todo.text()), ("DSC00002.ARW", "3 de 4 por revisar"))
        self.assertTrue(self.v.s.photos["DSC00001.ARW"].reviewed)
        self.press(page, Qt.Key_Right)                                      # las flechas solo mueven
        self.assertEqual((page.key, page.pending), ("DSC00003.ARW", 3))
        self.arrive()
        page.refresh()
        self.assertEqual(page.key, "DSC00003.ARW")
        self.assertIn("+", page.pill.text())
        self.press(page, Qt.Key_X)
        self.press(page, Qt.Key_P)
        self.press(page, Qt.Key_P)
        self.assertEqual(page.key, "DSC00002.ARW")                          # al final, vuelve a la que se saltó
        self.assertFalse(page.b_close.isVisible())
        self.press(page, Qt.Key_P)
        self.assertEqual((page.pending, page.todo.text()), (0, "todas revisadas"))
        self.assertTrue(page.b_close.isVisible())
        self.assertFalse(self.v.s.photos["DSC00003.ARW"].keep)
        self.assertTrue(os.path.exists(os.path.join(self.folder, "DSC00003.ARW")))

    def test_undo_from_the_photo_goes_back_to_it(self):
        page = self.open(2)
        self.press(page, Qt.Key_X)
        self.assertTrue(page.toast.isVisible() and "descartada" in page.said.text())
        page.b_undo.click()
        self.assertEqual((page.key, page.pending), ("DSC00001.ARW", 2))
        self.assertTrue(self.v.s.photos["DSC00001.ARW"].keep)

    def test_only_the_new_ones(self):
        page = self.open(2)
        self.assertFalse(page.b_filter.isEnabled() and page.news == 0)
        page.show_key("DSC00001.ARW")
        page.show_key("DSC00002.ARW")
        self.arrive(2)
        page.refresh()
        page.b_filter.click()
        self.assertEqual([r["key"] for r in page.model.rows], ["DSC00003.ARW", "DSC00004.ARW"])
        self.press(page, Qt.Key_P)                                          # decidida, no desaparece bajo los pies
        self.assertEqual((len(page.model.rows), page.key), (2, "DSC00004.ARW"))
        page.b_filter.click()
        self.assertEqual(len(page.model.rows), 4)

    def swipe(self, page, dx, dy=0, end=True):
        if not hasattr(Review, "dev"):
            Review.dev = QTest.createTouchDevice()
        a = page.photo.rect().center()
        QTest.touchEvent(page.photo, Review.dev).press(0, a, page.photo)
        QTest.touchEvent(page.photo, Review.dev).move(0, a + QPoint(dx // 2, dy // 2), page.photo)
        QTest.touchEvent(page.photo, Review.dev).move(0, a + QPoint(dx, dy), page.photo)
        app.processEvents()
        hint = page.photo.hint[0]
        QTest.touchEvent(page.photo, Review.dev).release(0, a + QPoint(dx, dy), page.photo)
        app.processEvents()
        return hint

    def test_with_the_finger_right_keeps_left_discards_and_a_short_one_does_nothing(self):
        page, ph = self.open(3), self.v.s.photos
        self.assertEqual(self.swipe(page, 50), "")
        self.swipe(page, 60, 200)                                           # en vertical, tampoco
        self.assertEqual((page.key, page.pending, page.photo.shift), ("DSC00001.ARW", 3, 0))
        self.assertEqual(self.swipe(page, 200), "Conservar")
        self.assertTrue(ph["DSC00001.ARW"].keep and ph["DSC00001.ARW"].reviewed)
        self.assertEqual(self.swipe(page, -200), "Descartar")
        self.assertFalse(ph["DSC00002.ARW"].keep)
        self.assertEqual(page.key, "DSC00003.ARW")


class Close(Base):
    def open(self, n=3):
        self.begin()
        self.arrive(n)
        self.v.open_close()
        self.until(lambda: self.v.close_page.plan is not None and self.v.close_page.job is None)
        return self.v.close_page

    def lines(self):
        app.processEvents()
        return [w.title.text() for w in self.v.close_page.findChildren(CV.Line) if w.isVisible()]

    def jpgs(self):
        d = os.path.join(self.v.s.out, "Entrega", "Color")
        return sorted(os.listdir(d)) if os.path.isdir(d) else []

    def finished(self):
        self.until(lambda: not self.v._delivering())

    def test_nothing_happens_until_accepted_and_then_it_is_delivered_at_full_size(self):
        page = self.open()
        self.assertEqual(page.pages.currentIndex(), 1)
        self.assertTrue(self.lines()[0].startswith("Revelar 3 fotos a tamaño completo"))
        self.assertTrue(any("3 que no has mirado se entregan" in x for x in self.lines()))
        self.assertTrue(page.late[L.ASK].isChecked())
        self.assertFalse(self.v.s.closed() or self.v.s.paused or self.jpgs())
        page.stay.emit()
        self.assertEqual((self.v.frame.current(), self.v.s.closed()), ("now", False))
        self.v.open_close()                                                 # sin novedades, no se vuelve a calcular
        self.assertEqual(page.pages.currentIndex(), 1)
        page.b_accept.click()
        self.assertTrue(self.v.s.closed())
        self.assertEqual(self.v.frame.current(), "panel")
        self.assertFalse(self.v.b_close.isVisible() and self.v.b_close.isEnabled())
        self.finished()
        self.assertEqual((self.jpgs(), self.v.out_name.text()), ([f"DSC0000{i}.jpg" for i in (1, 2, 3)], "Entrega lista"))

    def test_what_you_decide_after_the_summary_is_in_the_numbers(self):
        page = self.open()
        page.review.emit(RV.TODO)
        self.assertEqual((self.v.frame.current(), len(self.v.review.model.rows)), ("review", 3))
        self.v.review.decide(keep=False)
        self.v.open_close()
        self.assertTrue(self.lines()[0].startswith("Revelar 2 fotos"))
        self.assertIn("1 descartada", page.safe.text())
        page.b_accept.click()
        self.finished()
        self.assertEqual(len(self.jpgs()), 2)

    def test_photo_by_photo_you_choose_the_look_and_the_locked_one_does_not_move(self):
        page = self.open(4)
        s, p = self.v.s, page.plan
        keys = sorted(s.photos)
        for k in keys[:2]:                       # como si se hubiera visto más clara (en directo se guarda a 4 decimales)
            p.before[k]["ev"] = round(p.before[k]["ev"] + 0.8, 4)
        s.decide(keys[2], crop=(.1, .1, .8, .8))
        s.decide(keys[3], keep=False)
        page._recount()
        page.open_each(CV.CHANGE)
        self.assertEqual([r["key"] for r in page.model.rows], keys[:2])
        self.assertTrue(page.b_even.isChecked() and page.b.isVisible())     # de salida, igualada
        self.until(lambda: len(page._views) == 2)
        page.b_live.click()
        self.assertEqual((page.per, page.key), ({keys[0]: K.LIVE}, keys[0]))
        page.set_filter(CV.EVERY)
        self.assertEqual([r["fixed"] for r in page.model.rows], [False, False, True, True])
        page.show_key(keys[2])
        self.assertFalse(page.b_live.isVisible() or page.b.isVisible())
        QTest.keyClick(page, Qt.Key_X)                                      # no es una propuesta: la tecla no decide
        self.assertTrue(s.photos[keys[2]].keep)
        page.show_summary()
        self.assertIn("1 marcadas", page.findChildren(CV.Line)[0].text.text())
        page.b_apply.click()
        self.assertEqual(s.store.section("closed")[keys[0]]["ev"], p.before[keys[0]]["ev"])
        self.finished()

    def test_a_proposal_is_decided_here(self):
        page = self.open(3)
        k = "DSC00002.ARW"
        page.plan.reasons[k] = "Desenfocada (12)"
        page._recount()
        page.show_summary()
        self.assertTrue(any("propuesta de descartar" in x for x in self.lines()))
        page.open_each(CV.PROPOSE)
        self.assertTrue(page.b_out.isVisible() and "movida" in page.a.caption)
        page.b_out.click()
        self.assertFalse(self.v.s.photos[k].keep)
        self.assertEqual((page.filter, page.chips[CV.PROPOSE].isEnabled()), (CV.EVERY, False))

    def test_one_that_arrives_after_the_summary_waits_for_you(self):
        page = self.open()
        self.arrive()
        self.until(lambda: page.newer.isVisible())
        page.b_accept.click()
        self.assertEqual(len(self.v.s.late()), 1)
        self.finished()
        self.assertEqual(len(self.jpgs()), 3)
        self.assertTrue(self.v.c_late.isVisible() and not self.v.b_close.isVisible())
        self.v._late(True)
        self.assertFalse(self.v.c_late.isVisible())
        self.assertTrue(self.v.b_close.isVisible())                         # hay que volver a cerrar
        self.until(self.v.s.idle)
        self.v.open_close()
        self.until(lambda: page.plan is not None)
        page.b_accept.click()
        self.finished()
        self.assertEqual(len(self.jpgs()), 4)

    def test_stopping_and_going_on_another_day(self):
        page, real = self.open(8), E.export         # más que las que caben a la vez en los hilos
        slow = lambda *a, **k: (time.sleep(.4), real(*a, **k))[1]           # noqa: E731
        with mock.patch.object(E, "export", slow):
            page.b_accept.click()
            self.until(lambda: self.jpgs())
            self.v.halt_delivery()
            self.finished()
        done = len(self.jpgs())
        self.assertTrue(0 < done < 8, done)
        self.assertIn("por revelar", self.v.out_name.text())
        self.v.stop_event()
        w = self.v = self.view()
        self.assertTrue(w.resume_event(EV.recent(self.cfg)[0]))
        self.assertEqual(w.frame.current(), "panel")                        # cerrado: no entra en el directo
        self.assertTrue(w.b_go_on.isVisible())
        w.b_go_on.click()
        self.finished()
        self.assertEqual((len(self.jpgs()), w.out_name.text()), (8, "Entrega lista"))

    def test_cancelling_the_summary_gives_the_live_back(self):
        self.begin()
        self.arrive(2)
        go, real = [], K.plan

        def plan(s, st=None, progress=None, cancelled=lambda: False):
            while not cancelled():
                go.append(1)
                time.sleep(.02)
            return real(s, st, progress, cancelled)
        page = self.v.close_page
        with mock.patch.object(K, "plan", plan):
            self.v.open_close()
            self.until(lambda: go)
            page.b_cancel.click()
            self.assertEqual(self.v.frame.current(), "now")
            self.until(lambda: page.job is None)
        self.assertIsNone(page.plan)
        self.assertFalse(self.v.s.paused or self.v.s.closed())
        self.v.open_close()
        self.until(lambda: page.plan is not None)

    def test_with_the_folder_gone_nothing_is_closed(self):
        page = self.open()
        with mock.patch.object(self.v.s, "tick", lambda: False):
            spin(300)                                                       # la mirada que estuviera a medias acaba y ya no lo cambia
            self.v.s.watch.lost = True
            page.b_accept.click()
            self.assertFalse(self.v.s.closed())
            self.v._warn.assert_called_once()
            page.start()
            self.assertEqual(page.wait_text.text(), "La carpeta no responde")
            self.assertIsNone(page.job)
        self.v.s.watch.lost = False


if __name__ == "__main__":
    unittest.main()
