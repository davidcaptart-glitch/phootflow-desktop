"""Vistas Una/Dividida/Cuatro del Shell (shell_views, sin Qt)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import derechos as D  # noqa: E402
import shell_views as SV  # noqa: E402


class FakeEnt:
    """Derechos de prueba: solo los entornos dados."""

    def __init__(self, envs):
        self.ok = {D.env_grant(e) for e in envs}

    def allowed(self, grant, ahora=None):
        return grant in self.ok


class ViewsTest(unittest.TestCase):
    def test_modes_keep_panes(self):
        s = SV.new("vector")
        s = SV.set_mode(s, "quad")
        self.assertEqual((s["mode"], len(s["panes"]), s["ratios"]), ("quad", 4, [0.5, 0.5]))
        s = SV.open_in(s, 1, "graphics", "C:/d/a.json")
        s = SV.open_in(s, 2, "studio", "C:/d/b.jpg")
        s = SV.set_active(s, 2)
        one = SV.set_mode(s, "one")   # de Cuatro a Una: el activo
        self.assertEqual(one["panes"], [s["panes"][2]])
        self.assertEqual(one["active"], 0)
        split = SV.set_mode(s, "split")   # el activo y el siguiente
        self.assertEqual([p["env"] for p in split["panes"]], ["studio", "vector"])
        back = SV.set_mode(one, "split")   # al crecer, uno vacío del entorno del activo
        self.assertEqual(back["panes"][1], SV.pane("studio"))
        self.assertEqual(s["mode"], "quad")   # el de partida no cambió

    def test_same_doc_not_twice_editable(self):
        s = SV.set_mode(SV.new(), "split")
        s = SV.open_in(s, 0, "vector", "C:/d/logo.pfvector")
        s = SV.open_in(s, 1, "vector", "c:\\d\\LOGO.pfvector" if os.name == "nt" else "C:/d/logo.pfvector")
        self.assertEqual([p["readonly"] for p in s["panes"]], [False, True])
        with self.assertRaises(SV.ViewError):
            SV.open_in(s, 1, "vector", "C:/d/logo.pfvector", allow_readonly=False)
        s2 = SV.make_editable(s, 1)
        self.assertEqual([p["readonly"] for p in s2["panes"]], [True, False])
        one = SV.set_mode(SV.set_active(s, 1), "one")   # queda solo: vuelve a editable
        self.assertFalse(one["panes"][0]["readonly"])

    def test_swap_and_ratios(self):
        s = SV.open_in(SV.set_mode(SV.new("events"), "split"), 1, "flow")
        self.assertEqual(s["active"], 1)
        s = SV.swap(s, 0, 1)
        self.assertEqual([p["env"] for p in s["panes"]], ["flow", "events"])
        self.assertEqual(s["active"], 0)   # el activo sigue a su panel
        s = SV.set_ratios(s, [2.0])
        self.assertEqual(s["ratios"], [SV.RATIO_MAX])
        with self.assertRaises(SV.ViewError):
            SV.swap(s, 0, 3)

    def test_gate(self):
        with self.assertRaises(SV.ViewError):
            SV.open_in(SV.new(), 0, "nada")
        ent = FakeEnt(["events", "studio"])
        with self.assertRaises(SV.ViewError) as cm:
            SV.open_in(SV.new(), 0, "vector", ent=ent)
        self.assertIn("VECTOR", str(cm.exception))
        self.assertEqual(SV.open_in(SV.new(), 0, "studio", ent=ent)["panes"][0]["env"], "studio")
        with self.assertRaises(SV.ViewError):
            SV.open_in(SV.new(), 0, "graphics", ws="ws:no-existe")

    def test_save_and_load(self):
        s = SV.set_mode(SV.open_in(SV.new(), 0, "vector", "C:/d/x.pfvector"), "quad")
        s = SV.set_ratios(s, [0.3, 0.6])
        self.assertEqual(SV.from_dict(SV.to_dict(s)), s)
        bad = {"mode": "quad", "active": 9, "ratios": ["x"],
               "panes": [{"env": "vector", "doc": "C:/d/x.pfvector"}, {"env": "borrado"},
                         {"env": "vector", "doc": "C:/d/x.pfvector"}, "basura"]}
        got = SV.from_dict(bad)
        self.assertEqual(got["mode"], "split" if len(got["panes"]) == 2 else got["mode"])
        self.assertIn(got["mode"], SV.MODES)
        self.assertEqual(len(got["panes"]), SV.COUNT[got["mode"]])
        self.assertEqual(got["active"], 0)
        self.assertEqual(got["panes"][1]["env"], SV.DEFAULT_ENV)
        self.assertEqual(SV.from_dict(None), SV.new())
        ent = FakeEnt(["studio"])
        got = SV.from_dict({"mode": "one", "panes": [{"env": "vector"}]}, ent)
        self.assertEqual(got["panes"][0]["env"], "studio")   # la licencia ya no lo da: el primero que sí
        dup = SV.from_dict({"mode": "split", "panes": [{"env": "vector", "doc": "a"}, {"env": "vector", "doc": "a"}]})
        self.assertEqual([p["readonly"] for p in dup["panes"]], [False, True])

    def test_library_special(self):
        ent = FakeEnt(["studio"])
        s = SV.open_in(SV.set_mode(SV.new("studio"), "split"), 1, "library", doc="C:/x.jpg", ent=ent)
        self.assertEqual(s["panes"][1], {"env": "library", "doc": None, "ws": None, "readonly": False})
        with self.assertRaises(SV.ViewError):
            SV.open_in(SV.new(), 0, "library", ws="ws:tattoo")
        # nunca cuenta como editable: el mismo documento en dos paneles de módulo sigue la regla de siempre
        self.assertIsNone(SV.editable_elsewhere(s, None))
        # en un solo panel: pedirla en otro la mueve y lo de allí pasa a su antiguo sitio
        m = SV.open_in(s, 0, "library")
        self.assertEqual([p["env"] for p in m["panes"]], ["library", "studio"])
        # al crecer no se repite
        q = SV.set_mode(SV.set_active(m, 0), "quad")
        self.assertEqual([p["env"] for p in q["panes"]].count("library"), 1)
        # lo que se abre desde ella va a otro panel: el último enfocado, si no el primero que no es ella
        self.assertEqual(SV.target_from(q, 0, last=2)[1], 2)
        self.assertEqual(SV.target_from(q, 0, last=0)[1], 1)
        one = SV.open_in(SV.new(), 0, "library")
        st, i = SV.target_from(one, 0)
        self.assertEqual((st["mode"], i, st["panes"][0]["env"]), ("split", 1, "library"))
        self.assertNotEqual(st["panes"][1]["env"], "library")
        # se guarda y se lee; dos Library guardadas por error → una
        self.assertEqual(SV.from_dict(SV.to_dict(m)), m)
        dup = SV.from_dict({"mode": "split", "panes": [{"env": "library"}, {"env": "library"}]})
        self.assertEqual([p["env"] for p in dup["panes"]], ["library", SV.DEFAULT_ENV])


if __name__ == "__main__":
    unittest.main()
