"""Caras en directo (`live/faces.py`, `people.People.add`) y lo que el directo añade a Events (`Photo.live`).

Ninguna cara de nadie: los vectores son números al azar y el reconocedor, uno falso que los lee de una tabla.
"""
import tests._qt_env  # noqa: F401
import copy
import json
import os
import shutil
import tempfile
import unittest
from unittest import mock

import numpy as np

import engine as E
import people as P
from live import closing as K
from live import session as L
from tests import live_camera as C
from tests.test_live_session import Base, settings


def person(i):
    v = np.random.default_rng(i).normal(size=128)
    return v / np.linalg.norm(v)


def faces(*ids, seed=0, noise=0.35):
    """Los datos de caras de una foto en la que salen esas personas, una al lado de otra."""
    r = np.random.default_rng(1000 + seed)
    e = [person(i) + noise * r.normal(size=128) / np.sqrt(128) for i in ids]
    b = [[0.1 + 0.2 * n, 0.1, 0.25 + 0.2 * n, 0.3, 120, 0.95, 300.0] for n in range(len(ids))]
    return {"v": 1, "b": b, "e": P.encode(np.array(e, np.float32)) if e else ""}


def photo(name, *ids, seed=0):
    ph = E.Photo(path=name, name=name)
    ph.people = faces(*ids, seed=seed)
    return ph


def by_photo(pe):
    """Los grupos como conjuntos de caras, sin importar su número."""
    out = {}
    for k, p in pe.assign.items():
        if p:
            out.setdefault(p, set()).add(k)
    return sorted(map(sorted, out.values()))


class Groups(unittest.TestCase):
    def party(self, n=40):
        r = np.random.default_rng(5)
        return [photo(f"{i}.ARW", *r.choice(6, size=r.integers(0, 4), replace=False), seed=i) for i in range(n)]

    def test_adding_one_by_one_gives_the_same_groups_as_all_at_once(self):
        phs = self.party()
        one = P.People().build([], {})
        for ph in phs:
            one.add(ph)
        self.assertEqual(by_photo(one), by_photo(P.People().build(phs)))
        self.assertEqual(len(one.groups()), 6)

    def test_what_was_corrected_by_hand_stays(self):
        phs = self.party()
        pe = P.People().build(phs[:20])
        a, b, c = pe.groups()[:3]
        pe.rename(a, "Persona de prueba")
        pe.merge(b, c)
        out = pe.members(a)[0]
        pe.remove_face(out)
        both = set(pe.members(b))
        for ph in phs[20:]:
            pe.add(ph)
        self.assertEqual((pe.names[a], pe.assign[out]), ("Persona de prueba", ""))
        self.assertLessEqual(both, set(pe.members(b)))
        self.assertNotIn(c, pe.assign.values())
        again = P.People().build(phs, json.loads(json.dumps(pe.to_json())), regroup=True, keep_hand=True)
        self.assertEqual((again.names[a], again.assign[out]), ("Persona de prueba", ""))
        self.assertLessEqual(both, set(again.members(b)))

    def test_add_says_who_grows_and_a_repeated_photo_does_not_count_twice(self):
        pe = P.People().build([photo("1", 0, 1), photo("2", 0, seed=2)])
        zero = pe.assign["2#0"]
        self.assertEqual(pe.add(photo("3", 0, seed=3)), [zero])
        self.assertEqual(len(pe.photos_of(zero)), 3)
        pe.add(photo("3", 0, seed=3))
        self.assertEqual((len(pe.photos_of(zero)), pe._sums[zero][1]), (3, 3))
        pe.drop("3")
        self.assertEqual((len(pe.photos_of(zero)), pe._sums[zero][1]), (2, 2))

    def test_the_raw_inherits_what_was_corrected_in_its_jpg(self):
        pe = P.People().build([photo("1.ARW", 0), photo("2.ARW", 1, seed=2), photo("3.JPG", 0, seed=3)])
        other = pe.assign["2.ARW#0"]
        pe.move_face("3.JPG#0", other)
        pe.add(photo("3.ARW", 0, seed=4), "3.JPG")
        self.assertEqual(pe.assign["3.ARW#0"], other)
        self.assertNotIn("3.JPG#0", pe.assign)

    def test_two_faces_of_a_photo_are_never_the_same_person(self):
        pe = P.People().build([photo("1", 0), photo("2", 0, seed=2)])
        pe.add(photo("3", 0, 0, seed=3))
        self.assertNotEqual(pe.assign["3#0"], pe.assign["3#1"])


class Live(Base):
    def setUp(self):
        super().setUp()
        self.calls = []

        def ids(rgb, raw):
            self.calls.append(1)
            if not (E.FACES["ready"] and E.FACES.get("enabled")):
                return {}
            return faces(len(self.calls) % 2, seed=len(self.calls))
        for p in (mock.patch.object(E, "face_ids", ids), mock.patch.dict(E.FACES, ready=True, enabled=True)):
            p.start()
            self.addCleanup(p.stop)

    def on_disk(self):
        """Archivos de la sesión que llevan vectores de caras: siempre cifrados («x»), nunca en claro («e»)."""
        out = []
        for d, _, fs in os.walk(self.folder):
            for f in fs:
                if f.endswith((".json", ".jsonl", ".tmp", ".log")) or "." not in f:
                    with open(os.path.join(d, f), encoding="utf-8", errors="replace") as h:
                        t = h.read()
                    self.assertNotRegex(t, '"e": "[^"]')
                    if '"x": "' in t or '"assign"' in t:
                        out.append(f)
        return out

    def shoot(self, n=4):
        for _ in range(n):
            self.cam.take(jpg_file=False)

    def test_off_unless_turned_on_in_this_event_even_with_people_on_in_events(self):
        s = self.session()
        self.shoot()
        self.run_all(s)
        K.accept(K.plan(s, settings()))
        self.assertEqual((self.calls, s.status()["faces"]["on"], self.on_disk()), ([], False, []))
        self.assertFalse(any(p.people for p in s.photos.values()))

    def test_not_without_the_permission_of_the_computer(self):
        s = self.session()
        E.FACES["enabled"] = False
        self.assertFalse(s.faces.turn_on())
        E.FACES["enabled"] = True
        self.assertTrue(s.faces.turn_on())
        E.FACES["enabled"] = False                              # se apaga en Ajustes a mitad
        self.shoot(2)
        self.run_all(s)
        self.assertEqual(self.calls, [])

    def test_faces_come_after_everything_else(self):
        s = self.session()
        s.faces.turn_on()
        self.shoot(6)
        self.look(s)
        for _ in range(6):
            s.work_one()
        self.assertEqual((len(self.out(s)), self.calls), (6, []))
        s.work_one()
        self.assertEqual((len(self.calls), s.status()["faces"]["left"]), (1, 5))
        self.cam.take(jpg_file=False)                           # llega otra: delante de las caras que faltan
        self.look(s)
        s.work_one()
        self.assertEqual((len(self.out(s)), len(self.calls)), (7, 1))
        s.pause()
        self.assertFalse(s.work_one())

    def test_groups_grow_and_survive_reopening(self):
        s = self.session()
        s.faces.turn_on()
        self.shoot(6)
        self.run_all(s)
        g = s.faces.groups()
        self.assertEqual([(len(x["photos"]), x["new"], x["name"]) for x in g], [(3, 3, "")] * 2)
        s.faces.edit("rename", g[0]["id"], "Prueba")
        s.faces.seen(g[0]["id"])
        s.close()
        n = len(self.calls)
        s = self.session()
        self.shoot(2)
        self.run_all(s)
        self.assertEqual(len(self.calls), n + 2)                # las de antes no se repiten
        g = {x["id"]: x for x in s.faces.groups()}
        self.assertEqual(sorted((len(x["photos"]), x["new"]) for x in g.values()), [(4, 1), (4, 1)])
        self.assertIn("Prueba", [x["name"] for x in g.values()])

    def test_turning_off_erases_everything(self):
        s = self.session()
        s.faces.turn_on()
        self.shoot(4)
        self.run_all(s)
        s.faces.edit("rename", s.faces.groups()[0]["id"], "Prueba")
        s._save_all()
        self.assertEqual(sorted(self.on_disk()), ["caras.jsonl", "grupos.json"])
        s.faces.turn_off()
        self.assertEqual(self.on_disk(), [])
        self.assertEqual(s.faces.data, {})
        self.assertEqual(len(E.list_photos(self.folder)), 4)
        s.close()
        s = self.session()
        self.run_all(s)
        self.assertEqual((s.faces.on, len(self.calls)), (False, 4))

    def test_what_events_already_had_is_never_touched(self):
        """«Personas» de Events con nombres puestos a mano: encender, corregir, apagar y cerrar no los cambia."""
        self.shoot(4)
        st = settings()
        phs = E.list_photos(self.folder)
        wd = os.path.join(self.folder, "Editadas", ".phootflow")
        st.cache_dir = os.path.join(wd, "previas")
        E.analyze_many(phs, st, 1)
        E.save_session(phs, st, wd)
        pe = P.People().build(phs)
        pe.rename(pe.groups()[0], "Nombre a mano")
        pe.save(wd)
        n = len(self.calls)

        def events():
            with open(os.path.join(wd, P.FILE), encoding="utf-8") as f, \
                    open(os.path.join(wd, "analisis.json"), encoding="utf-8") as g:
                return f.read(), {k: v["data"]["people"] for k, v in json.load(g).items() if k <= "DSC00004.ARW"}
        before = events()
        self.assertTrue(all(v["b"] for v in before[1].values()))
        s = self.session()
        s.faces.turn_on()
        self.shoot(2)
        self.run_all(s)
        self.assertEqual(len(self.calls), n + 2)                # las de Events se aprovechan
        s.faces.edit("rename", s.faces.groups()[0]["id"], "Otro")
        s._save_all()
        self.assertEqual(events(), before)
        s.faces.turn_off()
        self.assertEqual(events(), before)
        s.faces.turn_on()
        self.run_all(s)
        K.accept(K.plan(s, settings()))
        s.close()
        self.assertEqual(events(), before)
        self.assertEqual(sorted(self.on_disk()), ["analisis.json", P.FILE])

    def test_a_cut_while_erasing_is_finished_on_opening(self):
        s = self.session()
        s.faces.turn_on()
        self.shoot(4)
        self.run_all(s)
        s.faces.regroup()
        s._save_all()
        with mock.patch("live.faces.shutil.rmtree", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            s.faces.turn_off()
        self.crash(s)
        self.assertTrue(self.on_disk())
        s = self.session()
        self.assertEqual((s.faces.on, self.on_disk()), (False, []))

    def test_a_face_in_progress_when_turned_off_is_not_kept(self):
        s = self.session()
        s.faces.turn_on()
        self.shoot(1)
        self.look(s)
        s.work_one()
        real = E.face_pass

        def slow(c):
            c = real(c)
            s.faces.turn_off()
            return c
        with mock.patch.object(E, "face_pass", slow):
            s.work_one()
        s._save_all()
        self.assertEqual(s.faces.data, {})
        self.assertEqual(self.on_disk(), [])

    def test_closing_erases_unless_told_to_keep(self):
        for keep in (True, False):
            with self.subTest(keep=keep):
                s = self.session()
                s.faces.turn_on()
                self.shoot(4)
                self.run_all(s)
                p = K.plan(s, settings())
                self.assertTrue(p.counts()["faces"])
                K.accept(p, late=L.ADD, keep_faces=keep)
                self.assertEqual((s.faces.on, bool(self.on_disk()), bool(s.faces.groups())), (keep,) * 3)
                s.close()

    def test_the_raw_takes_the_place_of_its_jpg(self):
        s = self.session()
        s.faces.turn_on()
        self.shoot(3)
        shot = self.cam.shoot()
        raw, jpg = self.cam.paths(shot)
        C.write(jpg, shot["jpg"])
        self.run_all(s)
        s.faces.people.remove_face("DSC00004.JPG#0")
        C.write(raw, shot["raw"])
        self.run_all(s)
        a = s.faces.people.assign
        self.assertEqual((a.get("DSC00004.ARW#0"), "DSC00004.JPG#0" in a), ("", False))


class EventsUntouched(unittest.TestCase):
    """Lo que el directo guarda en una foto (`Photo.live`) no cambia nada en una sesión normal de Events."""

    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, True)
        cam = C.Camera(self.d, size=(240, 160))
        for i in range(8):
            cam.take(jpg_file=False, **({"dark": 0.35} if i == 3 else {"blur": 6.0} if i == 5 else {}))
        self.wd = os.path.join(self.d, "Editadas", ".phootflow")

    def session(self):
        st = settings(cull_focus=True, cull_dupes=True, workers=2)
        phs = E.list_photos(self.d)
        K.events_pass(phs, st, self.wd)
        return phs, st

    def test_no_live_in_what_is_saved(self):
        phs, st = self.session()
        phs[0].reviewed = True
        E.save_review(phs, self.wd)
        E.save_session(phs, st, self.wd)
        for f in ("revision.json", "analisis.json"):
            with open(os.path.join(self.wd, f), encoding="utf-8") as h:
                self.assertNotIn('"live', h.read())
        self.assertFalse(os.path.exists(os.path.join(self.wd, E.LIVE_LOOKS)))
        self.assertFalse(any(p.live or p.live_style for p in phs))

    def test_a_live_look_equal_to_the_session_changes_no_pixel(self):
        """El camino nuevo del revelado da lo mismo que el de siempre con los mismos valores."""
        phs, st = self.session()
        for p in phs[:3]:
            c = copy.copy(p)
            c.live, c.live_style = {"look": "x", "ev": p.ev}, dict(st.style)
            self.assertLess(np.abs(E.develop(p, st) - E.develop(c, st)).max(), 2e-3)

    def test_the_ones_left_out_do_not_count_for_the_rest(self):
        phs, st = self.session()
        os.rename(phs[5].path, phs[5].path + ".fuera")          # la carpeta sin esa foto…
        shutil.rmtree(os.path.dirname(self.wd))
        less, st1 = self.session()
        os.rename(phs[5].path + ".fuera", phs[5].path)
        shutil.rmtree(os.path.dirname(self.wd))
        os.makedirs(self.wd)
        out = os.path.basename(phs[5].path)
        with open(os.path.join(self.wd, "revision.json"), "w", encoding="utf-8") as f:
            json.dump({out: {"live": {"out": "tarde"}}}, f)
        more, st2 = self.session()                              # … y con ella fuera de la entrega
        rest = [p for p in more if os.path.basename(p.path) != out]
        self.assertEqual([(p.name, p.ev, p.keep, p.reason, p.best, p.fix) for p in rest],
                         [(p.name, p.ev, p.keep, p.reason, p.best, p.fix) for p in less])
        self.assertEqual(st1.style, st2.style)
        late = next(p for p in more if p not in rest)
        self.assertFalse(late.keep)
        self.assertNotIn(late.path, E.discard_files(more, self.d))      # borrar las descartadas no la borra
        self.assertEqual(E.move_discards([late], self.d), 0)


if __name__ == "__main__":
    unittest.main()
