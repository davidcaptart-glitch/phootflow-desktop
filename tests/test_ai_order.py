"""Encargo a la IA: el contrato (ai_order) y el encargo simulado que recorre las láminas aprobadas."""
import json
import unittest

import ai_order as O


class Contract(unittest.TestCase):
    def tearDown(self):
        O.set_service(None)

    def test_full_order(self):
        o = O.Simulator("Hazme el cartel", ["C:/x/sala-aurora.jpg"])
        seen = []
        o.listen(lambda st: seen.append(st.phase))
        self.assertTrue(o.state.waiting)
        self.assertEqual(o.state.log[0].files, ("sala-aurora.jpg",))
        o.send("choose", idea="a")                       # todavía no toca: se ignora
        self.assertEqual(o.state.phase, O.ASKING)
        o.send("answer", values={"hour": "22:00"})
        self.assertEqual(o.state.phase, O.CHOOSING)
        self.assertTrue(any(f.assumed for f in o.state.facts))
        o.send("correct", key="size", value="A3")
        f = next(f for f in o.state.facts if f.key == "size")
        self.assertEqual((f.value, f.assumed), ("A3", False))
        o.send("choose", idea="a")
        self.assertEqual(o.state.phase, O.WORKING)
        o.tick()
        self.assertIsNotNone(o.state.photo)              # la foto sale con aviso, sin parar
        self.assertEqual(o.state.phase, O.WORKING)
        o.send("no_photos")
        self.assertIsNone(o.state.photo)
        o.send("stop")
        self.assertFalse(o.tick())
        o.send("resume")
        while o.tick():
            pass
        self.assertEqual(o.state.phase, O.DONE)
        self.assertEqual(o.state.delivery.uses[0].title, "Para la imprenta")
        o.send("keep")
        self.assertEqual(o.state.phase, O.KEPT)
        self.assertEqual(seen[-1], O.KEPT)

    def test_json_round_trip(self):
        o = O.Simulator("x", ["a.jpg"])
        o.send("answer")
        o.send("choose", idea="a")
        while o.tick():
            pass
        d = json.loads(json.dumps(o.state.to_dict()))
        d["algo_nuevo"] = 1
        self.assertEqual(O.from_dict(d), o.state)
        self.assertEqual(O.from_dict({"id": "x", "phase": "rara"}).phase, O.STOPPED)

    def test_service_off_is_none(self):
        self.assertIsNone(O.service())
        O.set_service(O.SimService(on=False))
        self.assertIsNone(O.service())
        self.assertEqual(O.open_orders(), [])

        class Broken:
            def ready(self):
                raise RuntimeError

        O.set_service(Broken())
        self.assertIsNone(O.service())

    def test_open_orders(self):
        s = O.SimService()
        O.set_service(s)
        a, b = s.start("uno"), s.start("dos")
        self.assertEqual({o.state.id for o in O.open_orders()}, {a.state.id, b.state.id})
        a.send("answer"), a.send("choose", idea="a")
        while a.tick():
            pass
        self.assertEqual(O.status_text(a.state), "Por validar")
        a.send("keep")
        self.assertEqual([o.state.id for o in O.open_orders()], [b.state.id])


if __name__ == "__main__":
    unittest.main()
