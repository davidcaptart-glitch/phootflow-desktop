"""«Entrégame 120» (events_pick): el número exacto, los mínimos, qué no cabe y lo hecho a mano. Filas inventadas."""
import datetime as dt
import os
import random
import sys
import tempfile
import time
import types
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import engine as E
import events_pick as P

T0 = dt.datetime(2026, 12, 20, 10, 0)


def row(k, sec=0, **kw):
    r = dict(key=k, name=k, source="", camera="A", time=T0 + dt.timedelta(seconds=sec), keep=True, fav=False, sharp=50.0,
             face_sharp=0.0, faces=0, eyes_open=1.0, dhash=0, warn="", reason="", doubts=[], fixable=False)
    r.update(kw)
    return r


def spread_rows(n, step=60, **kw):
    return [row(f"{i:04}.ARW", i * step, sharp=10 + (i * 37) % 97, **kw) for i in range(n)]


def session(n=600, seed=1, people=20, teams=3):
    r = random.Random(seed)
    rows, pe, te, t = [], {}, {}, 0
    for i in range(n):
        t += r.choice([1, 1, 2, 9, 20]) + (3000 if i and i % (n // 5) == 0 else 0)
        k = f"{i:05}.ARW"
        rows.append(row(k, t, keep=r.random() > .25, fav=r.random() < .004, sharp=1 + 99 * r.random(), faces=2,
                        face_sharp=90 * r.random(), eyes_open=.5 + .5 * r.random(),
                        dhash=r.getrandbits(64) if r.random() < .5 else 77, doubts=["Oscura"] if r.random() < .1 else []))
        pe[k] = {f"p{r.randint(0, people - 1)}" for _ in range(r.randint(0, 3))}
        te[k] = {f"t{r.randint(0, teams - 1)}"}
    return P.Pick(rows, None, None, pe, {f"p{i}": f"N{i}" for i in range(people)}, te,
                  {f"t{i}": f"E{i}" for i in range(teams)})


class TestExact(unittest.TestCase):
    def test_exact_number_and_minimums(self):
        for seed in range(6):
            for n in (1, 7, 50, 120):
                p = session(seed=seed)
                res = p.set_request(n=n, person=2 if n >= 50 else 0, team=n // 5)
                self.assertEqual(len(res.keys), max(n, len(p._fixed())), (seed, n))
                self.assertEqual(len(set(res.keys)), len(res.keys))
                for k in res.keys:
                    self.assertTrue(p.by_key[k]["keep"])
                    self.assertTrue(not p.by_key[k]["doubts"] or p.by_key[k]["fav"])
                if n >= 50:
                    self.assertFalse(res.unmet)
                    self.assertTrue(all(p.count(("p", x)) >= 2 for x in p.names))

    def test_one_per_burst(self):
        p = session()
        p.propose()
        seqs = [p.seqs[k] for k in p.sel if k in p.seqs and not p.by_key[k]["fav"]]
        self.assertEqual(len(seqs), len(set(seqs)))
        rows = [row(f"{i}.ARW", i, sharp=10 + i) for i in range(6)]
        q = P.Pick(rows)
        self.assertEqual(q.set_request(n=6, person=0).keys, ["5.ARW"])     # la más nítida de la ráfaga
        self.assertEqual(len(q.set_request(burst=False).keys), 6)

    def test_favs_always_in_and_discarded_out(self):
        rows = spread_rows(30)
        rows[3]["fav"] = rows[4]["fav"] = True
        rows[4]["keep"] = False
        rows[3]["sharp"] = 0.1
        p = P.Pick(rows)
        res = p.set_request(n=5, person=0)
        self.assertIn(rows[3]["key"], res.keys)
        self.assertNotIn(rows[4]["key"], res.keys)
        self.assertEqual(p.why(rows[3]["key"])[0][0], "★ Tuya")

    def test_too_many_fixed_is_told(self):
        rows = spread_rows(10, fav=True)
        res = P.Pick(rows).set_request(n=4, person=0)
        self.assertEqual((res.over, len(res.keys)), (6, 10))               # nunca quita sola una ★

    def test_never_fills_with_doubtful(self):
        rows = spread_rows(20)
        for r in rows[:8]:
            r["doubts"] = ["Cara poco nítida"]
        p = P.Pick(rows)
        res = p.set_request(n=20, person=0)
        self.assertEqual((len(res.keys), res.good, res.missing), (12, 12, 8))
        self.assertEqual(set(p.doubtful()), {r["key"] for r in rows[:8]})
        self.assertIsNone(p.add(rows[0]["key"]))                           # a mano sí, y no sale ninguna
        self.assertEqual(len(p.sel), 13)
        p.set_count(len(p.sel))
        self.assertTrue(p.result.exact)


class TestMoments(unittest.TestCase):
    def test_split_by_pauses(self):
        rows = [row(f"{b}{i}.ARW", b * 7200 + i * 30) for b in range(4) for i in range(10)]
        ms, a = P.split_moments(rows)
        self.assertEqual(len(ms), 4)
        self.assertEqual(ms[0]["name"], "10:00 – 10:04")
        self.assertEqual(a["35.ARW"], ms[3]["id"])
        ms, a = P.split_moments(rows + [row("x.ARW", time=None)])
        self.assertEqual(a["x.ARW"], "sin_hora")

    def test_loose_photos_join_the_near_block(self):
        rows = [row(f"a{i}.ARW", i * 10) for i in range(10)] + [row("solo.ARW", 4000)] + \
               [row(f"b{i}.ARW", 20000 + i * 10) for i in range(10)]
        ms, a = P.split_moments(rows, 45)
        self.assertEqual(len(ms), 2)
        self.assertEqual(a["solo.ARW"], ms[0]["id"])

    def test_quotas_sum_and_hand_wins(self):
        p = session()
        p.request.update(n=100, person=0, team=0)
        for s in ("auto", "equal"):
            p.request.update(spread=s, quotas={})
            self.assertEqual(sum(p.quotas().values()), 100)
        a, b = p.moments[0]["id"], p.moments[1]["id"]
        p.set_quota(a, 3)
        q = p.quotas()
        self.assertEqual((q[a], sum(q.values())), (3, 100))
        p.set_quota(b, 500)                                                # nunca pasa de lo que se pide
        self.assertEqual(sum(p.quotas().values()), min(100, sum(p.quotas().values())))
        p.propose()
        self.assertEqual(p.moment_counts()[a], 3)

    def test_every_moment_by_hand_lets_go_the_oldest(self):
        p = session()
        p.request.update(n=100, person=0, team=0)
        for m in p.moments:
            p.set_quota(m["id"], 10)
        self.assertEqual(sum(p.quotas().values()), 100)
        self.assertNotIn(p.moments[0]["id"], p.request["quotas"])

    def test_rename_and_join(self):
        p = session()
        n, a, b = len(p.moments), p.moments[0], p.moments[1]["id"]
        total = p.moment_counts(p.by_key)
        p.rename_moment(a["id"], "  Partidos ")
        p.join_moment(a["id"])
        self.assertEqual((len(p.moments), p.moments[0]["name"]), (n - 1, "Partidos"))
        self.assertEqual(p.moment_counts(p.by_key)[a["id"]], total[a["id"]] + total[b])


class TestConflict(unittest.TestCase):
    def setUp(self):
        rows = spread_rows(200)
        pe = {r["key"]: {f"p{i % 20}"} for i, r in enumerate(rows)}         # una persona por foto, 10 cada una
        rows += [row("hugo.ARW", 99999)]
        pe["hugo.ARW"] = {"h"}
        self.p = P.Pick(rows, None, None, pe, {**{f"p{i}": f"N{i:02}" for i in range(20)}, "h": "Hugo"})

    def test_does_not_fit(self):
        res = self.p.set_request(n=60, person=5)
        self.assertEqual(len(res.keys), 60)                                 # el número no se toca
        self.assertTrue(res.unmet)
        self.assertNotIn(("p", "h"), res.unmet)                             # Hugo: no hay más, es otra cosa
        self.assertIn(res.needed, (100, 101))

    def test_options_are_solved(self):
        self.p.set_request(n=101, person=6)
        ops = {o["id"]: o for o in self.p.options()}
        self.assertEqual((ops["person"]["request"]["person"], ops["person"]["n"], ops["person"]["unmet"]), (5, 101, 0))
        self.assertEqual((ops["more"]["n"], ops["more"]["unmet"]), (121, 0))
        self.assertIn("Hugo", ops["more"]["text"])
        self.assertTrue(ops["same"]["unmet"])
        self.assertEqual(self.p.request["person"], 6)                       # mirar las opciones no cambia nada
        res = self.p.set_request(**ops["person"]["request"])
        self.assertTrue(res.fits)

    def test_short_person(self):
        res = self.p.set_request(n=80, person=3)
        self.assertEqual(res.short, {("p", "h"): (1, 3, 1)})
        self.assertTrue(res.fits)
        self.assertEqual(self.p.people_table()[0]["name"], "Hugo")
        self.assertEqual(self.p.options(), [])
        self.assertEqual(self.p.set_request(skip=["h"]).short, {})

    def test_reason_says_for_whom(self):
        self.p.set_request(n=80, person=3)
        self.assertEqual(self.p.why("hugo.ARW")[0][0], "Hace falta para Hugo")


class TestByHand(unittest.TestCase):
    def test_swap_keeps_number_and_minimums(self):
        p = session()
        p.set_request(n=80, person=2, team=10)
        for _ in range(30):
            k = random.Random(_).choice(p.sel)
            m = p.assigned[k]
            new = p.swap(k)
            self.assertIsNotNone(new)
            self.assertEqual(len(p.sel), 80)
            self.assertNotIn(k, p.sel)
            self.assertFalse(p.result.unmet)
            if not p.cover.get(new):
                self.assertEqual(p.assigned[new], m)
        out = {k for k, h in p.hand.items() if h == "out"}
        p.propose()
        self.assertFalse(out & set(p.sel))                                  # la que quitas no vuelve

    def test_undo_each_step(self):
        p = session()
        p.set_request(n=50, person=1)
        before = (list(p.sel), dict(p.hand), dict(p.request))
        p.swap(p.sel[4])
        p.drop(p.sel[0])
        self.assertEqual((len(p.sel), p.request["n"]), (49, 49))
        p.pin(p.sel[1])
        for _ in range(3):
            self.assertTrue(p.undo())
        self.assertEqual((p.sel, p.hand, p.request), before)

    def test_choose_and_pin_survive_a_new_proposal(self):
        p = session()
        p.set_request(n=50, person=0, team=0)
        gone = p.sel[7]
        new = p.candidates(gone)[5]
        self.assertEqual(p.swap(gone, new), new)
        p.set_request(n=30)
        self.assertIn(new, p.sel)
        self.assertEqual(p.why(new)[0][0], "La has fijado tú")

    def test_add_takes_one_out(self):
        p = session()
        p.set_request(n=60, person=2)
        x = next(k for k in p.doubtful() if k not in p.sel)
        gone = p.add(x)
        self.assertIsNotNone(gone)
        self.assertEqual(len(p.sel), 60)
        self.assertIn(x, p.sel)
        self.assertFalse(p.result.unmet)
        bad = next(r["key"] for r in p.rows if not r["keep"])
        self.assertIsNone(p.add(bad))                                       # una descartada no entra por aquí
        self.assertNotIn(bad, p.sel)


class TestRowsAndDisk(unittest.TestCase):
    def photo(self, name, **kw):
        ph = E.Photo(path=os.path.join("C:/s", name), name=name[:-4], thumb=b"x", when=T0, sharp=50.0)
        for k, v in kw.items():
            setattr(ph, k, v)
        return ph

    def test_doubts_come_from_the_analysis(self):
        ps = [self.photo(f"{i}.ARW") for i in range(8)] + [
            self.photo("ojos.ARW", faces=1, eyes_open=0.1), self.photo("cara.ARW", faces=1, fix=["caras"]),
            self.photo("osc.ARW", fix=["luz"]), self.photo("bl.ARW", sharp=10.0), self.photo("iso.ARW", fix=["detalle"]),
            self.photo("mia.ARW", fix=["caras"], reviewed=True), self.photo("ia.ARW", fix=["caras"], enhance={"a": 1}),
            self.photo("mal.ARW", error="x"), self.photo("tarde.ARW", live={"out": "tarde"})]
        d = {r["key"]: r["doubts"] for r in P.rows_of(ps)}
        self.assertEqual(d["ojos.ARW"], ["Ojos cerrados"])
        self.assertEqual(d["cara.ARW"], ["Cara poco nítida"])
        self.assertEqual(d["osc.ARW"], ["Oscura"])
        self.assertEqual(d["bl.ARW"], ["Poco nítida"])
        self.assertEqual(d["iso.ARW"] + d["mia.ARW"] + d["ia.ARW"], [])      # el ISO alto no la hace dudosa
        self.assertNotIn("mal.ARW", d)
        self.assertNotIn("tarde.ARW", d)

    def test_nothing_is_marked(self):
        ps = [self.photo(f"{i}.ARW", when=T0 + dt.timedelta(minutes=i)) for i in range(30)]
        before = [E.review_row(p) for p in ps]
        with tempfile.TemporaryDirectory() as d:
            p = P.Pick(P.rows_of(ps))
            p.set_request(n=10)
            p.swap(p.sel[0])
            P.accept(d, p, "Entrega de 10")
            self.assertEqual(os.listdir(d), [P.FILE])
        self.assertEqual([E.review_row(x) for x in ps], before)

    def test_draft_and_deliveries(self):
        with tempfile.TemporaryDirectory() as d:
            p = session(200)
            p.set_request(n=40)
            p.rename_moment(p.moments[0]["id"], "Entrada")
            p.swap(p.sel[2])
            P.save_draft(d, p)
            q = session(200)
            self.assertTrue(q.from_json(P.load(d)["draft"]))
            self.assertEqual((q.sel, q.hand, q.request, q.moments[0]["name"]), (p.sel, p.hand, p.request, "Entrada"))
            a, b = P.accept(d, p, "Club"), P.accept(d, p, "Club")
            self.assertEqual((a["name"], b["name"]), ("Club", "Club (2)"))
            P.remove_delivery(d, b["id"])
            self.assertEqual([x["name"] for x in P.load(d)["deliveries"]], ["Club"])
            r = session(200)
            r.by_key[p.sel[0]]["keep"] = False                               # descartada después: se cae
            r.from_json(P.load(d)["draft"])
            self.assertEqual(len(r.sel), 39)
            with open(os.path.join(d, P.FILE), "w") as f:
                f.write("{roto")
            self.assertEqual(P.load(d)["deliveries"], [])
            self.assertTrue(os.path.exists(os.path.join(d, P.FILE + ".dañado")))

    def test_people_and_teams(self):
        fake = types.SimpleNamespace(groups=lambda: ["p1"], index=lambda: {"a.ARW": {"p1", "p9"}, "b.ARW": {"p9"}},
                                     name=lambda p, n: "Marta")
        self.assertEqual(P.people_of(fake), ({"a.ARW": {"p1"}}, {"p1": "Marta"}))
        self.assertEqual(P.people_of(None), ({}, {}))
        import sports.assign as SA
        with tempfile.TemporaryDirectory() as d:
            s = SA.empty("", "ev")
            SA.set_manual(s, "a.ARW", "team", "t1")
            SA.set_manual(s, "b.ARW", "team", SA.RIVAL)
            SA.suggest(s, "c.ARW", "team", "t1", "kit", 0.9)
            SA.save(d, s)
            self.assertEqual(P.teams_of(d, d, ["a.ARW", "b.ARW", "c.ARW"]), ({"a.ARW": {"t1"}}, {"t1": "Equipo 1"}))

    def test_celebration_moments(self):
        import celebration.model as CM
        import celebration.store as CS
        with tempfile.TemporaryDirectory() as d:
            self.assertIsNone(P.celebration_moments(d, "C:/s", []))
            self.assertEqual(os.listdir(d), [])                              # mirar no crea nada
            doc = CM.new_project("Boda", "boda")
            src = os.path.join(d, "fotos")
            os.makedirs(src)
            doc["date"] = "2026-12-20"
            doc["moments"] = []
            CM.add(doc, "moments", name="Ceremonia", kind="ceremonia", start="10:00", end="10:30")
            import workspaces.photo_sessions as PS
            PS.link(doc["sources"], src)
            CS.save(d, doc)
            ms, a = P.celebration_moments(d, src, [row("a.ARW", 60), row("b.ARW", 7200)])
            self.assertEqual([m["name"] for m in ms], ["Ceremonia", "Fuera de la cronología"])
            self.assertEqual(a["b.ARW"], "otros")


class TestSpeed(unittest.TestCase):
    def test_5000_photos(self):
        t = time.perf_counter()
        p = session(5000, people=45)
        p.set_request(n=120, person=8)
        p.options()
        self.assertLess(time.perf_counter() - t, 4.0)                        # ≈0,6 s en el PC de David


if __name__ == "__main__":
    unittest.main()
