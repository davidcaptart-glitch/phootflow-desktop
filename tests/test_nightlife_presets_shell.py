"""«Presets de noche…» de NIGHTLIFE con la ventana principal de verdad: abre la sesión en EVENTS, la biblioteca en su
apartado de noche con las elegidas ya marcadas, se pone un preset, se exporta y se vuelve al evento. Fotos sintéticas."""
import json
import os
import shutil
import tempfile
import time
import unittest

from tests import _qt_env  # noqa: F401

os.environ.setdefault("APPDATA", tempfile.mkdtemp())

import app as A                                          # noqa: E402
import entitlements as EN                                # noqa: E402
import event_presets_ui as EPU                           # noqa: E402
import nightlife.delivery as ND                          # noqa: E402
import nightlife.model as NM                             # noqa: E402
import nightlife.photos as NP                            # noqa: E402
from nightlife.store import STORE                        # noqa: E402
import ratings as RT                                     # noqa: E402
from tests.test_celebration_recorrido import analyze     # noqa: E402
from tests.test_nightlife_recorrido import camera        # noqa: E402

APP = A.make_app()


def until(fn, t=60):
    end = time.time() + t
    while time.time() < end:
        APP.processEvents()
        if fn():
            return True
        time.sleep(0.01)
    return False


class Salto(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.src = {n: os.path.join(self.dir, n) for n in ("Ana", "Leo")}
        for i, (n, f) in enumerate(self.src.items()):
            camera(f, 5, "SONY", "ILCE-6700", i + 1)
            analyze(f)
            RT.write(os.path.join(f, "DSC0001.jpg"), flag=1)
            rev = os.path.join(f, "Editadas", ".phootflow", "revision.json")
            with open(rev, encoding="utf-8") as fh:
                rows = json.load(fh)
            rows["DSC0000.jpg"]["reviewed"] = True          # revisión a medias: Events abriría la revisión sola
            with open(rev, "w", encoding="utf-8") as fh:
                json.dump(rows, fh)
        A.Shell.remember_start = False
        A.Shell.PREWARM_AFTER_MS = 10 ** 8
        self.sh = A.Shell()
        self.sh._ent = EN.Entitlements(None)
        self.sh.apply_rights()
        self.reviews = []
        self.sh.events.open_review = lambda *a: self.reviews.append(a)
        self.sh.resize(1400, 900)
        self.sh.show()
        self.addCleanup(self.close)
        self.assertTrue(self.sh.switch("ws:nightlife"))
        self.v = self.sh._ws_views()["ws:nightlife"]
        d = NM.new_event("Neón", "club", "2026-11-14")
        for f in self.src.values():
            NM.link_session(d, f)
        STORE.save(self.v.cfg, d)
        self.v.open_event(d["id"])

    def close(self):
        until(lambda: not self.sh.events.worker, 30)
        self.sh.close()
        APP.processEvents()

    def presets(self, row):
        v, ev = self.v, self.sh.events
        v.show_section("photos")
        v.t_sess.selectRow(row)
        self.assertTrue(v.b_looks.isEnabled(), v._stats)
        v.b_looks.click()
        self.assertEqual(self.sh.env, "events")
        self.assertTrue(until(lambda: EPU.is_open(ev) and not ev.worker), ev.status.text())
        until(lambda: False, 0.4)
        self.assertEqual(self.reviews, [])                  # se viene a los presets
        self.assertEqual(ev.presets_page.section, "discoteca")
        return ev.presets_page

    def test_ida_y_vuelta(self):
        v, ev = self.v, self.sh.events
        page = self.presets(0)
        page.pick("night:Neón magenta")
        page.open_parts()
        self.assertEqual([p.name for p in page._target()], ["DSC0001"])       # la elegida en Nightlife ya viene marcada
        page.put_some()
        self.assertTrue(self.sh.switch("ws:nightlife"))
        self.assertEqual(v.frame.current(), "photos")
        self.assertEqual([NM.with_look(s) for s in v.doc["sessions"]], [True, False])
        steps = {x["key"]: x for x in NM.pipeline(v.doc)}
        self.assertEqual((steps["look"]["state"], steps["look"]["detail"]), ("done", "1 sesión con preset"))

        page = self.presets(1)                              # la otra sesión: no arrastra nada de la primera
        self.assertEqual(os.path.normcase(page.folder()), os.path.normcase(self.src["Leo"]))
        page.pick("night:Neón magenta")
        page.put_all()
        page.close_page()
        ev.c_review.setChecked(False)
        ev.c_zip.setChecked(False)
        for p in ev.photos:                                 # las sintéticas parecen repetidas: aquí van todas
            p.keep = True
        ev.start_export(True)
        self.assertTrue(until(lambda: not ev.worker, 120), ev.status.text())
        self.assertTrue(self.sh.switch("ws:nightlife"))
        rows = [p for p in NP.collect(v.doc) if p["session"]["folder"] == self.src["Leo"]]
        self.assertEqual({ND.finished(p)[0] for p in rows if p["name"] != "DSC0001.jpg"}, {"events"})

        page = self.presets(1)                              # volver a la misma: sigue con su preset
        self.assertIn("Neón magenta", EPU.EP.name_of(page.session_look()))


if __name__ == "__main__":
    unittest.main()
