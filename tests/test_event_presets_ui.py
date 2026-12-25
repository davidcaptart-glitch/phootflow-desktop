"""La pantalla «Presets» de EVENTS (event_presets_ui) en la ventana de verdad, con fotos sintéticas."""
import os
import unittest

import cv2
import numpy as np

from tests import test_events_review_save as RS
from tests.test_events_review_save import _pump


def _jpg(k, side=480):
    a = np.full((side * 2 // 3, side, 3), 60 + 50 * k, np.uint8)
    a[:, :side // 2, k % 3] = 200
    return cv2.imencode(".jpg", a)[1].tobytes()


class PresetsPage(unittest.TestCase):
    setUpClass = classmethod(RS.ReviewSave.setUpClass.__func__)
    tearDownClass = classmethod(RS.ReviewSave.tearDownClass.__func__)
    _session = RS.ReviewSave._session

    def _open(self, name):
        import event_presets_ui as EPU
        EPU.Painter.sync = True
        self.addCleanup(setattr, EPU.Painter, "sync", False)
        m, wd = self._session(name, 4)
        for i, p in enumerate(m.photos):
            p.thumb, p.preview, p.lum_med, p.dhash = _jpg(i, 180), _jpg(i), i / 10, i
        m.cfg_dir = self.A.CFG_DIR
        page = EPU.open_page(m)
        _pump()
        return m, wd, page

    def test_desde_un_espacio_y_volver_a_exportar(self):
        import event_presets_ui as EPU
        m, wd, page = self._open("noche")
        done = os.path.join(m.out_dir(), ".phootflow", "exportadas.txt")
        names = [os.path.basename(p.path) for p in m.photos]
        os.makedirs(os.path.dirname(done), exist_ok=True)
        with open(done, "w", encoding="utf-8") as f:
            f.write("\n".join(names) + "\n")
        page.close_page()
        EPU.open_for(m, page.folder() + "x", "discoteca")           # ya hay otra carpeta: nada
        self.assertFalse(EPU.is_open(m))
        EPU.open_for(m, page.folder(), "discoteca", [m.photos[1].path, m.photos[2].path])
        self.assertEqual((EPU.is_open(m), page.section), (True, "discoteca"))
        page.pick("night:Neón magenta")
        page.open_parts()
        page.put_some()
        self.assertEqual([bool(p.look) for p in m.photos], [False, True, True, False])
        with open(done, encoding="utf-8") as f:                     # con otro preset, se vuelven a exportar; las demás no
            self.assertEqual(f.read().split(), [names[0], names[3]])

    def test_poner_deshacer_y_reabrir(self):
        import engine as E
        m, wd, page = self._open("uno")
        self.assertTrue(page.cards or page.section == "session")
        page.show_section("boda")
        page.pick("look:Dorado")
        self.assertFalse(page.picture(page.current(), 0).isNull())
        page.put_all()
        look = page.session_look()
        self.assertEqual(m.settings().look, look)
        self.assertEqual(E.photo_look(m.photos[0], m.settings()), look)
        page.open_parts()
        page.pick("look:Mate")
        page.plist.item(0).setSelected(True)
        page.put_some()
        self.assertTrue(m.photos[0].look)
        self.assertEqual(m.photos[1].look, "")
        ps = [E.Photo(p.path, thumb=b"x") for p in m.photos]
        E.load_review(ps, wd)
        self.assertEqual(ps[0].look, m.photos[0].look)
        page.undo_last()
        self.assertEqual(m.photos[0].look, "")
        page.undo_last()
        self.assertEqual(page.session_look(), "Natural")
        page.close_page()
        self.assertTrue(m._ev_page.isVisibleTo(m))

    def test_paginas(self):
        m, _wd, page = self._open("dos")
        page.show_section("bn")
        page.open_big()
        for how in ("side", "after", "curtain"):
            page.set_how(how)
            page.grab()
        src = os.path.join(self.tmp.name, "Seda.xmp")
        with open(src, "w", encoding="utf-8") as f:
            f.write('<rdf:Description crs:Contrast2012="+20" crs:GrainAmount="9" crs:GrainSize="50"></rdf:Description>')
        page.add_files([src])
        page.grab()
        page.bring()
        self.assertEqual((page.page, len(page.rows)), ("mine", 1))
        page.grab()
        page.back()


if __name__ == "__main__":
    unittest.main()
