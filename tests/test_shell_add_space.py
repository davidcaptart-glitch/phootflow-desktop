"""D-535: los espacios no vienen con el entorno; se añaden uno a uno, y los que no se tienen lo dicen."""
from __future__ import annotations

import os
from unittest import mock

import derechos as D
import shell_spaces as SS
import shell_wiring as SW
import workspaces.registry as R
from tests.shell_frame_case import FrameCase, pump


class AddSpace(FrameCase):
    def setUp(self):
        super().setUp()
        self.sh.s.remove("ws_pins")
        self.f = self.on()

    def panel(self, code):
        self.f.close_pop()
        self.f.set_environment(code)
        self.f.toggle("env")
        pump()

    def add(self):
        self.f.c_add.click()
        pump()

    def test_back(self):
        self.panel("PF-CRV")
        self.add()
        self.f.c_add_back.click()
        pump()
        self.assertEqual(list(self.f.env_rows)[:4], list(D.ENTORNOS_APP))

    def cap(self, name):
        if os.environ.get("PF_CAP"):
            pump(40)
            self.sh.grab().save(os.path.join(os.environ["PF_CAP"], name + ".png"))

    def test_none_comes_with_the_environment(self):
        for code in D.ENTORNOS_APP:
            self.panel(code)
            self.assertEqual(list(self.f.space_rows), ["portrait"] if code == "PF-PHO" else [], code)
            self.add()
            want = [x for x in D.ENTORNOS_APP[code]["espacios"] if x != "portrait" and R.get("ws:" + x).functional]
            self.assertEqual(list(self.f.add_rows), want, code)
            self.cap("add_" + code)

    def test_added_once_in_both_environments(self):
        self.panel("PF-FSH")
        self.add()
        self.f.add_rows["jewelry"].click()
        pump()
        self.assertIn("jewelry", self.f.space_rows)
        self.panel("PF-3D")
        self.assertEqual(list(self.f.space_rows), ["jewelry"])
        self.assertEqual(len(SW._pins(self.sh)), 1)
        self.cap("add_joyeria")
        self.f._add_space(SW._pins(self.sh)[0], False)
        pump()
        self.assertEqual(self.f.space_rows, {})

    def test_many_in_a_small_window(self):
        rows = {SS.short_id(w): w.id for w in R.catalog()}
        SW._set_pins(self.sh, [rows[x] for x in D.ENTORNOS_APP["PF-PHO"]["espacios"]])
        self.sh.resize(1366, 690)
        self.panel("PF-PHO")
        self.assertEqual(len(self.f.space_rows), 8)
        self.assertIsNone(self.f.c_add)                       # ya los tiene todos
        for r in (*self.f.env_rows.values(), *self.f.space_rows.values()):
            self.assertGreaterEqual(r.height(), r.sizeHint().height())
        self.assertLessEqual(self.f.pop.geometry().bottom(), self.f.root.height())
        self.cap("add_muchos")

    def test_enter_from_the_list(self):
        self.panel("PF-CRV")
        self.add()
        self.f.add_rows["tattoo"].click()
        pump()
        self.f.space_rows["tattoo"].click()
        pump()
        self.assertEqual(SW.current_space(self.sh), "tattoo")

    def test_without_licence_it_says_so_and_adds_nothing(self):
        import workspaces.registry as REG
        with mock.patch.object(REG, "access", lambda w, e, *a: REG.Access(False, [], "No está en tu licencia.", {})):
            self.panel("PF-CRV")
            self.assertEqual(self.f.space_rows, {})
            self.add()
            self.assertTrue(self.f.add_rows)
            for r in self.f.add_rows.values():
                self.assertFalse(r.isEnabled())
                self.assertIn("venta", r.sub)
            self.cap("add_sin")

    def test_names_of_the_environments(self):
        self.assertEqual(SS.env_names(R.get("ws:jewelry")), "Style o 3D Design")
