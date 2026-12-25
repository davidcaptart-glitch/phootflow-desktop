"""Datos del partido de SPORTS para los packs (D-406): alineación, goles o puntos, parciales, permisos y sumas."""
import unittest

import sports.match as SM
import sports.model as M


def club(sport="futbol"):
    doc = M.new_club("C.D. Ribera", sports=[sport])
    ok = {"image": "si", "publish": "si", "by": "Su madre", "date": "2026-09-01"}
    names = ["Luis Marín", "Pablo Ortiz", "Iván Peña", "Raúl Lozano", "Hugo Rey", "Dani Soler", "Mario Campos",
             "Álex Vega", "Íker Duarte", "Leo Ibarra", "Sergio Nieto", "Juan Mora"]
    pos = ["Portero"] + ["Defensa"] * 4 + ["Centrocampista"] * 3 + ["Delantero"] * 4
    for i, (n, p) in enumerate(zip(names, pos)):
        M.add(doc, "athletes", name=n, number=str(i + 1), position=p, minor=True,
              consent=dict(ok) if n != "Sergio Nieto" else {"image": "si", "publish": "no", "by": "Su padre"})
    e = M.add(doc, "events", name="Ribera – Villar Norte", sport=sport, rival="Villar Norte", score="3-1",
              home=True, date="2026-05-16", time="18:00", place="Campo de La Ribera", competition="Liga territorial",
              round="24")
    return doc, e


def ids(doc):
    return [a["id"] for a in doc["athletes"]]


class TestMatch(unittest.TestCase):
    def test_survives_normalize(self):
        doc, e = club()
        e["match"] = {"lineup": [{"athlete": ids(doc)[0]}], "extra": 7}
        d2 = M.normalize(doc)
        m = d2["events"][0]["match"]
        self.assertEqual(m["lineup"][0]["athlete"], ids(doc)[0])
        self.assertEqual(m["extra"], 7)                       # lo que no se conoce, se conserva
        self.assertEqual(d2["crest"], "")

    def test_football_sums(self):
        doc, e = club()
        a = ids(doc)
        e["match"] = {"lineup": [{"athlete": i} for i in a[:11]],
                      "scorers": [{"athlete": a[7], "minute": 12}, {"athlete": a[7], "minute": 58},
                                  {"athlete": a[5], "minute": 77}],
                      "periods": [[1, 1], [2, 0]]}
        self.assertEqual(SM.check(doc, e), [])
        self.assertEqual(SM.scorer_lines(doc, e), ["Vega 12' 58'", "Soler 77'"])
        e["match"]["scorers"].pop()
        codes = [i["code"] for i in SM.check(doc, e)]
        self.assertIn("goals", codes)
        e["match"]["lineup"].pop()
        self.assertIn("lineup_count", [i["code"] for i in SM.check(doc, e)])

    def test_away_and_periods(self):
        doc, e = club()
        e.update(home=False, score="1-3")                     # fuera: 1 de ellos, 3 nuestros
        self.assertEqual(SM.ours(e), (3, 1))
        self.assertEqual(SM.score_text(e, ours_first=True), "3-1")
        e["match"] = {"periods": [[1, 0], [1, 1]]}
        self.assertIn("periods", [i["code"] for i in SM.check(doc, e)])

    def test_basketball_points(self):
        doc, e = club("baloncesto")
        a = ids(doc)
        e.update(score="78-71")
        e["match"] = {"lineup": [{"athlete": i} for i in a[:5]],
                      "points": [{"athlete": a[0], "points": 8}, {"athlete": a[1], "points": 9},
                                 {"athlete": a[2], "points": 17}, {"athlete": a[3], "points": 14},
                                 {"athlete": a[4], "points": 24}], "bench_points": 6,
                      "periods": [[18, 20], [22, 16], [17, 19], [21, 16]]}
        self.assertEqual(SM.check(doc, e), [])
        self.assertEqual(SM.sums_ok(doc, e), "72 + 6 = 78, como el resultado.")
        self.assertEqual(SM.top_points(doc, e)[0]["short"], "Rey")
        e["match"]["bench_points"] = 4
        bad = [i for i in SM.check(doc, e) if i["code"] == "points"]
        self.assertTrue(bad and "76" in bad[0]["text"])
        self.assertEqual(SM.sums_ok(doc, e), "")

    def test_no_publish_only_number(self):
        doc, e = club()
        nieto = next(a for a in doc["athletes"] if a["name"] == "Sergio Nieto")
        p = SM.person(doc, {"athlete": nieto["id"]})
        self.assertEqual((p["name"], p["number"], p["public"]), ("", "11", False))
        self.assertEqual(SM.label(p), "N.º 11")
        self.assertFalse(SM.photo_ok(doc, nieto["id"]))
        self.assertTrue(SM.photo_ok(doc, ids(doc)[0]))
        e["match"] = {"scorers": [{"athlete": nieto["id"], "minute": 5}]}
        self.assertNotIn("Nieto", " ".join(SM.scorer_lines(doc, e)))

    def test_formation_and_crests(self):
        doc, e = club()
        e["match"] = {"lineup": [{"athlete": i} for i in ids(doc)[:11]]}
        rows = SM.lineup(doc, e)
        self.assertEqual([r["line"] for r in rows].count("defensa"), 4)
        pos = SM.formation(rows)
        self.assertEqual(len(pos), 11)
        self.assertGreater(pos[0][1], pos[-1][1])             # el portero abajo, los delanteros arriba
        c = SM.crests(doc, e)
        self.assertEqual((c["club_initials"], c["rival_initials"]), ("R", "VN"))

    def test_other_sport(self):
        doc, e = club("tenis")
        self.assertEqual(SM.check(doc, e)[0]["code"], "sport")

    def test_table(self):
        doc, e = club()
        e["match"] = {"table": {"on": True, "rows": [{"team": "Puerto Alto", "points": 50},
                                                     {"team": "Ribera", "points": 52, "us": True}]}}
        self.assertEqual(SM.table_rows(e)[0]["team"], "Ribera")
        e["match"]["table"]["rows"][1]["us"] = False
        self.assertIn("table_us", [i["code"] for i in SM.check(doc, e)])


if __name__ == "__main__":
    unittest.main()


class TestAssists(unittest.TestCase):
    def test_mvp_line(self):
        """Asistencias opcionales: sin apuntar no se dice nada; la nota escrita a mano manda."""
        doc, e = club()
        a = ids(doc)
        e["match"] = {"mvp": a[7], "scorers": [{"athlete": a[7], "minute": 12}, {"athlete": a[7], "minute": 58}]}
        self.assertEqual(SM.mvp_line(doc, e), "2 goles")
        e["match"]["assists"] = [{"athlete": a[7], "count": 1}, {"athlete": "", "count": 3}]
        self.assertEqual(SM.mvp_line(doc, e), "2 goles · 1 asistencia")
        self.assertEqual(len(SM.match_of(e)["assists"]), 1)
        e["match"]["mvp_note"] = "Un partidazo"
        self.assertEqual(SM.mvp(doc, e)["note"], "Un partidazo")
