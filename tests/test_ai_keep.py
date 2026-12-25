"""D-426: al retocar un diseño que ya existe, la IA no toca lo que nadie ha pedido (ai_system/keep y el encargo).
Diseños y clubes inventados."""
import tests._qt_env  # noqa: E402,F401

import json
import unittest

import graphics_ai_core as GC
from ai_system import entry as EN
from ai_system import errand as ER
from ai_system import keep as KP
from ai_system import providers as PV
from tests.test_ai_errand import Base, call, setUpModule, tearDownModule  # noqa: F401


def design():
    d = GC.new_design(GC.Ctx(), size="Instagram cuadrado", name="Torneo", background="#102030", brand=False)
    GC.add_text(d, GC.Ctx(), text="Torneo de los Almendros", role="title")
    GC.add_text(d, GC.Ctx(), text="Sábado 7 · 10:00", role="body")
    return d


def ids(d):
    return [e["id"] for e in d["pages"][d.get("page", 0)]["elements"] if e.get("type") == "text"]


class Drift(unittest.TestCase):
    def setUp(self):
        self.d = design()
        self.before = KP.props(self.d)
        self.title, self.date = ids(self.d)

    def now(self, **change):
        for e in self.d["pages"][0]["elements"]:
            if e["id"] in change:
                e.update(change[e["id"]])
        return KP.props(self.d)

    def test_color_nobody_asked_for(self):
        now = self.now(**{self.title: {"color": "#FF0000"}})
        ch = KP.drift(self.before, now, ["Ponlo en formato historia"])
        self.assertEqual([(c.id, c.what) for c in ch], [(self.title, "color")])
        self.assertIn("antes", ch[0].text())

    def test_asked_changes_and_fitting_are_fine(self):
        now = self.now(**{self.title: {"color": "#FF0000", "x": 5, "size": 20}})
        self.assertEqual(KP.drift(self.before, now, ["Pon el título en rojo"]), [])
        self.setUp()
        now = self.now(**{self.date: {"text": "Domingo 8 · 10:00"}})
        self.assertEqual(KP.drift(self.before, now, ["Cambia la fecha al domingo 8"]), [])

    def test_removed_and_unasked_text(self):
        now = self.now(**{self.date: {"hidden": True}, self.title: {"text": "Gran torneo"}})
        whats = sorted(c.what for c in KP.drift(self.before, now, ["Haz más grande el título"]))
        self.assertEqual(whats, ["quitado", "texto"])


class Errand(Base):
    def test_unasked_color_is_returned_or_said(self):
        d = design()
        title = ids(d)[0]
        e = ER.new_errand("Haz más grande el título", [], "graphics", "fake", "fake-1")
        script = [PV.Turn(stop=PV.TOOLS, calls=[call("graphics__el__set_color", id=title, color="#FF0000")]),
                  PV.Turn(stop=PV.TOOLS, calls=[call("finish", summary="Título más grande.")]),
                  PV.Turn(stop=PV.TOOLS, calls=[call("finish", summary="Título más grande.")])]
        r = EN.make_runner(self.cfg, e, PV.FakeProvider(script), design=d)
        self.assertTrue(r.e.baseline)
        r.run_here()
        res = [json.loads(p.text) for m in r.e.messages if m.role == PV.USER for p in m.parts
               if isinstance(p, PV.Result)]
        self.assertTrue(any(x.get("unasked_changes") for x in res))                 # se le dice al cambiarlo
        self.assertTrue(any(str(x.get("text", "")).startswith("Aún no: Has cambiado") for x in res))
        self.assertEqual(r.e.state, ER.AWAITING, r.e.reason)
        self.assertIn("sin que lo pidieras", r.e.summary)                            # y lo ve la persona

    def test_new_designs_have_no_baseline(self):
        e = ER.new_errand("Post del torneo", [], "graphics", "fake", "fake-1")
        r = EN.make_runner(self.cfg, e, PV.FakeProvider([]))
        self.assertEqual(r.e.baseline, {})


if __name__ == "__main__":
    unittest.main()
