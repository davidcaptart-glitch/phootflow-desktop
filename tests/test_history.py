"""Historial por acciones (history/): deltas, acciones, deshacer/rehacer persistente, ramas automáticas, hitos,
check-in (lo que ve el equipo), limpieza con reloj simulado, presupuestos, importar versiones y el enlace con
actions.bind. Sin fotos ni red; todo en una carpeta temporal."""
import copy
import json
import os
import random
import shutil
import tempfile
import unittest

from history import delta as D
from history import store as HS

DAY = 86400.0


class Clock:
    def __init__(self, t=1_800_000_000.0):
        self.t = t

    def __call__(self):
        return self.t

    def tick(self, s=1.0):
        self.t += s
        return self.t


def doc(n=40):
    return {"id": "d1", "name": "Cartel", "pages": [{"elements": [
        {"id": f"e{i}", "x": i * 10, "y": 5, "text": f"elemento {i}" * 3} for i in range(n)]}]}


class DeltaTest(unittest.TestCase):
    def test_roundtrip_random(self):
        rnd = random.Random(7)
        a = doc()
        for _ in range(200):
            b = copy.deepcopy(a)
            els = b["pages"][0]["elements"]
            op = rnd.randrange(6)
            if op == 0 and els:
                rnd.choice(els)["x"] += rnd.randint(-5, 5)
            elif op == 1:
                els.insert(rnd.randrange(len(els) + 1), {"id": f"n{rnd.random()}", "x": 1})
            elif op == 2 and els:
                els.pop(rnd.randrange(len(els)))
            elif op == 3 and len(els) > 1:
                i, j = rnd.randrange(len(els)), rnd.randrange(len(els))
                els[i], els[j] = els[j], els[i]
            elif op == 4:
                b["name"] = rnd.choice(["A", "B", None, 3])
            else:
                b.pop("name", None) if rnd.random() < .5 else b.update(extra=[1, {"a": 2}])
            ops = D.diff(a, b)
            self.assertEqual(D.apply(a, ops), b)
            self.assertEqual(D.revert(b, ops), a)
            a = b

    def test_small_change_small_delta(self):
        a = doc(300)
        b = copy.deepcopy(a)
        b["pages"][0]["elements"][150]["x"] = 9999
        self.assertLess(len(json.dumps(D.diff(a, b))), 200)

    def test_root_and_types(self):
        self.assertEqual(D.apply([1, 2], D.diff([1, 2], {"a": 1})), {"a": 1})
        self.assertEqual(D.apply({"a": 1}, D.diff({"a": 1}, {"a": 1.5})), {"a": 1.5})
        self.assertEqual(D.apply({"a": [1]}, D.diff({"a": [1]}, {"a": "x"})), {"a": "x"})


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.clock = Clock()
        self.st = HS.HistoryStore(self.dir, clock=self.clock)
        self.fid = self.st.file_for(key="graphics:d1", module="graphics", name="Cartel")

    def tearDown(self):
        self.st.close()
        shutil.rmtree(self.dir, ignore_errors=True)

    def edit(self, d, i, x, label="Mover elemento"):
        d = copy.deepcopy(d)
        d["pages"][0]["elements"][i]["x"] = x
        self.clock.tick(2)
        return d, self.st.record(self.fid, d, label=label, action_id="graphics.object.move", key=f"e{i}")


class ActionsTest(Base):
    def test_checkpoints_every_50_and_reconstruct(self):
        d = doc()
        self.st.open(self.fid, d)
        states = {}
        for k in range(120):
            d, aid = self.edit(d, k % 40, k + 1000)
            states[aid] = HS.canon(d)
        rows = self.st._q("select id, chk, delta from action where file = ? and kind = 'action'", (self.fid,))
        chks = [r for r in rows if r["chk"]]
        self.assertTrue(2 <= len(chks) <= 4)
        self.assertTrue(all(r["chk"] or r["delta"] for r in rows))
        st2 = HS.HistoryStore(self.dir, clock=self.clock)       # sin caché: reconstruye desde disco
        for aid, text in states.items():
            self.assertEqual(HS.canon(st2.state(aid)), text)
            self.assertEqual(HS.sha(HS.canon(st2.state(aid))), st2.action(aid)["state_sha"])
        st2.close()

    def test_ten_minutes_makes_point(self):
        d = doc()
        self.st.open(self.fid, d)
        d, a1 = self.edit(d, 1, 1)
        self.clock.tick(700)
        d, a2 = self.edit(d, 1, 2)
        self.assertIsNone(self.st.action(a1)["chk"])
        self.assertIsNotNone(self.st.action(a2)["chk"])

    def test_same_state_is_not_an_action(self):
        d = doc()
        self.st.open(self.fid, d)
        self.assertIsNone(self.st.record(self.fid, copy.deepcopy(d), label="Nada"))
        self.assertIsNone(self.st.record(self.fid, json.dumps(d), label="Nada"))

    def test_undo_redo_survive_reopen(self):
        d0 = doc()
        self.st.open(self.fid, d0)
        d1, _ = self.edit(d0, 0, 100)
        d2, _ = self.edit(d1, 1, 200)
        self.st.close()
        self.st = HS.HistoryStore(self.dir, clock=self.clock)
        self.assertEqual(self.st.undo(self.fid), d1)
        self.assertEqual(self.st.undo(self.fid), d0)
        self.assertIsNone(self.st.undo(self.fid))               # no se pasa de lo abierto
        self.st.close()
        self.st = HS.HistoryStore(self.dir, clock=self.clock)
        self.assertTrue(self.st.can_redo(self.fid))
        self.assertEqual(self.st.redo(self.fid), d1)
        self.assertEqual(self.st.redo(self.fid), d2)
        self.assertIsNone(self.st.redo(self.fid))

    def test_undo_then_new_makes_auto_branch(self):
        d0 = doc()
        self.st.open(self.fid, d0)
        d1, a1 = self.edit(d0, 0, 1)
        d2, a2 = self.edit(d1, 0, 2)
        d3, a3 = self.edit(d2, 0, 3)
        self.st.undo(self.fid)
        self.st.undo(self.fid)                                   # en a1
        dn, an = self.edit(d1, 5, 55, "Otra cosa")
        bs = self.st.branches(self.fid)
        auto = [b for b in bs if b["auto"]]
        self.assertEqual(len(auto), 1)
        self.assertEqual((auto[0]["base"], auto[0]["head"]), (a1, a3))
        self.assertTrue(auto[0]["private"])
        self.assertEqual(self.st.action(an)["parent"], a1)
        self.assertFalse(self.st.can_redo(self.fid))
        self.assertEqual(self.st.checkout(self.fid, auto[0]["id"]), d3)   # nada de lo deshecho se pierde
        self.assertEqual(self.st.undo(self.fid), d2)

    def test_undo_redo_without_new_creates_nothing(self):
        d0 = doc()
        self.st.open(self.fid, d0)
        d1, _ = self.edit(d0, 0, 1)
        self.st.undo(self.fid)
        self.st.redo(self.fid)
        self.assertIsNone(self.st.record(self.fid, d1))
        self.assertEqual(len(self.st.branches(self.fid)), 1)

    def test_seek_follows_module_undo(self):
        d0 = doc()
        self.st.open(self.fid, d0)
        d1, _ = self.edit(d0, 0, 1)
        self.assertEqual(self.st.seek(self.fid, d0), "undo")
        self.assertEqual(self.st.seek(self.fid, d1), "redo")
        self.assertIsNone(self.st.seek(self.fid, doc(3)))

    def test_restore_same_sha(self):
        d0 = doc()
        self.st.open(self.fid, d0)
        d1, a1 = self.edit(d0, 0, 1)
        d2, _ = self.edit(d1, 0, 2)
        new, st = self.st.restore(self.fid, a1)
        self.assertEqual(st, d1)
        self.assertEqual(self.st.action(new)["state_sha"], self.st.action(a1)["state_sha"])
        self.assertEqual(self.st.action(new)["kind"], "restore")
        self.assertEqual(len(self.st.branches(self.fid)), 1)     # volver no tira lo de después

    def test_timeline_groups(self):
        d = doc()
        self.st.open(self.fid, d)
        for k in range(12):
            d, _ = self.edit(d, 3, k)
        d, last = self.edit(d, 4, 1, "Cambiar color")
        self.st.mark_saved(self.fid)
        tl = self.st.timeline(self.fid)
        items = tl["sessions"][0]["hours"][0]["items"]
        self.assertEqual(items[0]["label"], "Cambiar color")
        self.assertTrue(items[0]["saved"])
        self.assertEqual((items[1]["label"], items[1]["count"]), ("Mover elemento", 12))
        self.assertTrue(tl["can_undo"])
        self.assertEqual(sum(i["count"] for i in items), 13)     # la de partida no sale
        self.clock.tick(HS.SESSION_GAP + 5)
        d, _ = self.edit(d, 1, 1)
        self.assertEqual(len(self.st.timeline(self.fid)["sessions"]), 2)

    def test_timeline_marks_undone_and_births(self):
        d0 = doc()
        self.st.open(self.fid, d0)
        d1, a1 = self.edit(d0, 0, 1)
        self.edit(d1, 0, 2)
        self.st.undo(self.fid)
        items = self.st.timeline(self.fid)["sessions"][0]["hours"][0]["items"]
        self.assertTrue(items[0]["undone"])
        self.edit(d1, 2, 7, "Nueva")
        items = self.st.timeline(self.fid)["sessions"][0]["hours"][0]["items"]
        born = [i for i in items if i["branches"]]
        self.assertEqual(born[0]["id"], a1)
        self.assertTrue(born[0]["branches"][0]["auto"])


class BranchesTest(Base):
    def setUp(self):
        super().setUp()
        self.d0 = doc()
        self.st.open(self.fid, self.d0)
        self.d1, self.a1 = self.edit(self.d0, 0, 1)
        self.d2, self.a2 = self.edit(self.d1, 0, 2)

    def test_new_branch_and_delete_keeps_trunk(self):
        b = self.st.new_branch(self.fid, self.a1, "Versión azul")
        self.assertEqual(self.st.active(self.fid)["id"], b)
        d, own1 = self.edit(self.d1, 9, 99)
        d, own2 = self.edit(d, 9, 98)
        plan = self.st.delete_plan(b)
        self.assertTrue(plan["ok"])
        self.assertEqual(sorted(plan["ids"]), [own1, own2])
        self.st.delete_branch(b)
        main = self.st.active(self.fid)
        self.assertTrue(main["is_main"])
        self.assertEqual(self.st.state(self.a2), self.d2)        # el tramo común sigue
        self.assertEqual(self.st.state(self.a1), self.d1)

    def test_delete_refuses_protected_and_main(self):
        main = self.st.active(self.fid)["id"]
        self.assertFalse(self.st.delete_plan(main)["ok"])
        b = self.st.new_branch(self.fid, self.a1, "B")
        d, own = self.edit(self.d1, 9, 99)
        self.st.approve(self.fid, own, by="cliente")
        plan = self.st.delete_plan(b)
        self.assertFalse(plan["ok"])
        self.assertIn("aprobado", plan["reason"])
        with self.assertRaises(HS.HistoryError):
            self.st.delete_branch(b)
        self.assertEqual(self.st.branch(b)["state"], "approved")

    def test_permissions_in_workspace(self):
        b = self.st.new_branch(self.fid, self.a1)
        with self.assertRaises(PermissionError):
            self.st.rename_branch(b, "X", allowed=False)
        with self.assertRaises(PermissionError):
            self.st.delete_branch(b, allowed=False)

    def test_set_main_and_archive(self):
        b = self.st.new_branch(self.fid, self.a1, "B")
        self.st.set_main(b)
        old = [x for x in self.st.branches(self.fid) if x["id"] != b][0]
        self.st.archive_branch(old["id"])
        self.assertEqual(self.st.branch(old["id"])["state"], "archived")
        with self.assertRaises(HS.HistoryError):
            self.st.archive_branch(b)

    def test_proposal(self):
        b = self.st.new_branch(self.fid, self.a1, "Azul")
        d, h = self.edit(self.d1, 9, 99)
        main = [x for x in self.st.branches(self.fid) if x["is_main"]][0]["id"]
        p = self.st.proposal(self.fid, [main, b])
        self.assertEqual([x["name"] for x in p], ["Principal", "Azul"])
        self.assertEqual(p[1]["state"], d)
        self.st.mark_shared(self.fid, h, "share1")
        self.assertIn(h, self.st.protected(self.fid))
        self.st.unmark_shared(self.fid, "share1")
        self.assertEqual(self.st.marks(self.fid, "shared"), [])


class MilestonesTest(Base):
    def test_several_per_action_by_origin(self):
        """Una acción admite varios hitos: el puesto a mano y los de cada módulo; quitar uno deja los demás, en los
        dos órdenes, y el puesto a mano sigue protegido."""
        d0 = doc()
        self.st.open(self.fid, d0)
        _, a1 = self.edit(d0, 0, 1)
        for first, second in ((("Versión para el cliente", ""), ("Cálida", "studio-snapshot")),
                              (("Cálida", "studio-snapshot"), ("Versión para el cliente", ""))):
            for name, origin in (first, second):
                self.st.add_milestone(self.fid, name, a1, origin=origin)
            self.assertEqual(sorted((m["name"], m["origin"]) for m in self.st.milestones(self.fid)),
                             [("Cálida", "studio-snapshot"), ("Versión para el cliente", "")])
            self.st.remove_milestone(fid=self.fid, origin="studio-snapshot", name="Cálida")
            self.assertEqual([m["name"] for m in self.st.milestones(self.fid)], ["Versión para el cliente"])
            self.assertIn(a1, self.st.protected(self.fid))
            self.st.add_milestone(self.fid, "Cálida", a1, origin="studio-snapshot")
            self.assertEqual(self.st.remove_milestone(a1), 1)                  # «Quitar el hito»: solo el manual
            self.assertEqual([m["name"] for m in self.st.milestones(self.fid)], ["Cálida"])
            self.st.remove_milestone(a1, origin=None)
        tl_before = self.st.timeline(self.fid)
        self.assertTrue(tl_before["sessions"])

    def test_old_database_migrates(self):
        """Una base de la versión anterior (un hito por acción) pasa a la de ahora sin perder nada; un hito de módulo
        que juntaba varios nombres («A · B») vuelve a ser uno por nombre."""
        import sqlite3
        d0 = doc()
        self.st.open(self.fid, d0)
        _, a1 = self.edit(d0, 0, 1)
        _, a2 = self.edit(_, 0, 2)
        self.st.close()
        db = sqlite3.connect(os.path.join(self.dir, "historial.db"))
        db.executescript("""drop table milestone;
create table milestone (
    action integer primary key references action(id) on delete cascade, file text not null, name text not null,
    note text not null default '', created real not null, by text not null default '',
    published integer not null default 0);
update meta set v = '1' where k = 'schema';""")
        db.execute("insert into milestone values (?, ?, 'Entregado', 'para Ana', 5, 'luis', 1)", (a1, self.fid))
        db.execute("insert into milestone values (?, ?, 'Cálida · Fría', ?, 6, '', 0)",
                   (a2, self.fid, 'studio-snapshot:["Cálida", "Fría"]'))
        db.commit()
        db.close()
        self.st = HS.HistoryStore(self.dir, clock=self.clock)
        ms = [(m["action"], m["name"], m["note"], m["origin"], m["by"], m["published"])
              for m in self.st.milestones(self.fid)]
        self.assertEqual(ms, [(a1, "Entregado", "para Ana", "", "luis", 1),
                              (a2, "Cálida", "", "studio-snapshot", "", 0),
                              (a2, "Fría", "", "studio-snapshot", "", 0)])
        self.assertEqual(self.st._one("select v from meta where k = 'schema'")["v"], str(HS.SCHEMA))
        self.st.add_milestone(self.fid, "A mano", a2)                    # y se puede seguir usando
        self.assertEqual(len(self.st.milestones(self.fid)), 4)
        self.st.close()
        self.st = HS.HistoryStore(self.dir, clock=self.clock)          # abrirla otra vez no cambia nada
        self.assertEqual(len(self.st.milestones(self.fid)), 4)

    def test_import_versions_keeps_other_milestones(self):
        """Traer versiones antiguas con nombre añade su hito sin pisar otros de la misma acción."""
        n = self.st.import_versions(self.fid, [{"time": 1.0, "state": doc(), "label": "Versión 1"}])
        self.assertEqual(n, 1)
        aid = self.st.milestones(self.fid)[0]["action"]
        self.st.add_milestone(self.fid, "Cálida", aid, origin="studio-snapshot")
        self.st.import_versions(self.fid, [{"time": 1.0, "state": doc(), "label": "Versión 1"}])
        self.assertEqual(sorted(m["name"] for m in self.st.milestones(self.fid)), ["Cálida", "Versión 1"])


class TeamTest(Base):
    def test_checkin_publishes_named_branches_only(self):
        d0 = doc()
        self.st.open(self.fid, d0)
        d1, a1 = self.edit(d0, 0, 1)
        d2, a2 = self.edit(d1, 0, 2)
        self.st.add_milestone(self.fid, "Primera idea", a1)
        self.st.undo(self.fid)
        d3, a3 = self.edit(d1, 3, 3)                             # rama automática con a2
        main = self.st.active(self.fid)["id"]
        named = self.st.new_branch(self.fid, a1, "Versión B")
        d4, a4 = self.edit(d1, 4, 4)
        self.st.checkout(self.fid, main)
        out = self.st.checkin(self.fid, version_id="v-sha", by="luis")
        names = sorted(b["name"] for b in out["branches"])
        self.assertEqual(names, ["Principal", "Versión B"])        # la automática, no
        self.assertEqual(out["version"]["action"], a3)
        self.assertEqual([m["name"] for m in out["milestones"]], ["Primera idea"])
        self.assertNotIn("actions", out)
        tv = self.st.team_view(self.fid)
        self.assertEqual(sorted(b["name"] for b in tv["branches"]), ["Principal", "Versión B"])
        self.assertEqual(len(tv["checkins"]), 1)
        # sin cambios: el siguiente check-in no repite ramas
        self.assertEqual(self.st.checkin(self.fid)["branches"], [])
        # poner nombre a la automática: sube en el siguiente check-in
        auto = [b for b in self.st.branches(self.fid) if b["auto"]][0]
        self.st.rename_branch(auto["id"], "Lo deshecho")
        out = self.st.checkin(self.fid)
        self.assertEqual([b["name"] for b in out["branches"]], ["Lo deshecho"])
        self.assertEqual(out["branches"][0]["head"], a2)
        _ = (named, a4)

    def test_recovery_branch(self):
        d0 = doc()
        self.st.open(self.fid, d0)
        self.edit(d0, 0, 1)
        lost = doc(5)
        b = self.st.recovery_branch(self.fid, "Luis", lost)
        self.assertEqual(self.st.branch(b)["name"], "Recuperación de Luis")
        self.assertEqual(self.st.state(self.st.branch(b)["head"]), lost)


class CleanupTest(Base):
    def test_seven_months_never_loses_protected(self):
        d = doc()
        self.st.open(self.fid, d)
        start = self.clock.t
        ids = []
        for day in range(210):
            for k in range(6):
                self.clock.t = start + day * DAY + k * 600
                d = copy.deepcopy(d)
                d["pages"][0]["elements"][k]["x"] = 10_000 + day * 10 + k
                ids.append((self.st.record(self.fid, d, label="Mover", key=f"e{k}"), HS.canon(d)))
        ms = ids[5][0]
        self.st.add_milestone(self.fid, "Entregado al cliente", ms)
        b = self.st.new_branch(self.fid, ids[30][0], "Idea vieja")
        self.st.checkout(self.fid, [x for x in self.st.branches(self.fid) if x["is_main"]][0]["id"])
        self.clock.t = start + 211 * DAY
        before = self.st.file_bytes(self.fid)
        out = self.st.cleanup()
        self.assertGreater(out["dropped"], 0)
        self.assertLess(self.st.file_bytes(self.fid), before)
        for aid in self.st.protected(self.fid):                  # todo lo protegido se sigue abriendo
            self.assertTrue(self.st.restorable(aid), aid)
        self.assertEqual(HS.canon(self.st.state(ms)), dict(ids)[ms])
        self.assertEqual(HS.canon(self.st.state(self.st.branch(b)["head"])), dict(ids)[ids[30][0]])
        recent = [a for a, _ in ids if self.st.action(a)["t"] > self.clock.t - 30 * DAY]
        for a in recent:                                         # el último mes, cada acción
            self.assertEqual(HS.canon(self.st.state(a)), dict(ids)[a])
        old = [a for a, _ in ids if self.st.action(a)["t"] < self.clock.t - HS.KEEP_DAYS * DAY]
        self.assertTrue(any(not self.st.restorable(a) for a in old))
        self.assertTrue(all(self.st.action(a)["label"] == "Mover" for a, _ in ids))   # los nombres se quedan
        tl = self.st.timeline(self.fid)
        self.assertGreater(len(tl["sessions"]), 100)
        self.assertEqual(self.st.undo(self.fid), json.loads(dict(ids)[ids[-2][0]]))

    def test_untouched_auto_branch_archived(self):
        d0 = doc()
        self.st.open(self.fid, d0)
        d1, a1 = self.edit(d0, 0, 1)
        self.edit(d1, 0, 2)
        self.st.undo(self.fid)
        self.edit(d1, 2, 2)
        auto = [b for b in self.st.branches(self.fid) if b["auto"]][0]
        self.clock.tick(40 * DAY)
        self.st.cleanup()
        self.assertEqual(self.st.branch(auto["id"])["state"], "archived")

    def test_file_budget(self):
        d = {"blob": ""}
        self.st.open(self.fid, d)
        rnd = random.Random(1)
        for k in range(60):
            self.clock.tick(700)                                  # cada acción, punto
            d = {"blob": "".join(rnd.choice("abcdefgh0123") for _ in range(4000))}
            self.st.record(self.fid, d, label="Pintar")
        self.clock.tick(DAY * 2)
        big = self.st.file_bytes(self.fid)
        self.st.cleanup(file_budget=big // 3)
        self.assertLessEqual(self.st.file_bytes(self.fid), big // 3 + 20000)
        b = self.st.budget(total=10)
        self.assertFalse(b["autosave"])
        self.assertTrue(b["warn"])

    def test_raster_detail_seven_days(self):
        fid = self.st.file_for(key="vector:pint", raster=True)
        d = {"t": 0}
        self.st.open(fid, d)
        ids = []
        for k in range(30):
            self.clock.tick(20)
            d = {"t": k + 1, "x": "y" * 50}
            ids.append(self.st.record(fid, d, label="Pincel"))
        self.clock.tick(10 * DAY)
        self.st.cleanup()
        self.assertTrue(any(not self.st.restorable(a) for a in ids[:-1]))
        self.assertTrue(self.st.restorable(ids[-1]))


class ImportTest(Base):
    def test_import_flow_style_versions(self):
        vd = os.path.join(self.dir, "versiones", "d1")
        os.makedirs(vd)
        for i, label in enumerate(["", "Para imprenta", ""]):
            with open(os.path.join(vd, f"2026{i}.pfflow"), "w", encoding="utf-8") as f:
                json.dump(dict(doc(3), n=i, version_label=label, version_time=1_700_000_000 + i * 60), f)
        items = HS.HistoryStore.versions_from_dir(vd, ".pfflow")
        self.st.open(self.fid, doc(3))
        self.assertEqual(self.st.import_versions(self.fid, items), 3)
        self.assertEqual(self.st.import_versions(self.fid, items), 0)
        self.assertEqual([m["name"] for m in self.st.milestones(self.fid)], ["Para imprenta"])
        main = self.st.active(self.fid)
        chain = self.st.chain(main["head"])
        self.assertEqual(len(chain), 4)
        self.assertEqual(self.st.state(chain[0])["n"], 0)
        self.assertNotIn("version_label", self.st.state(chain[1]))

    def test_moved_file_keeps_history(self):
        from storage.registry import Registry
        reg = Registry(os.path.join(self.dir, "reg.db"))
        st = HS.HistoryStore(os.path.join(self.dir, "h2"), registry=reg, clock=self.clock)
        p = os.path.join(self.dir, "a.pfvector")
        with open(p, "w") as f:
            f.write("{}")
        fid = st.file_for(path=p)
        q = os.path.join(self.dir, "b.pfvector")
        os.replace(p, q)
        self.assertEqual(st.file_for(path=q), fid)
        st.close()
        reg.close()


class _FakeHist:
    def __init__(self):
        self.doc = doc(5)
        self.rolled = []

    def token(self):
        return ("d1", json.dumps(self.doc, sort_keys=True))

    def rollback(self, token):
        self.doc = json.loads(token[1])
        self.rolled.append(token)
        return True

    def describe(self):
        return "el diseño"


class LiveTest(Base):
    def test_tracker_and_bind_listener(self):
        import tests._qt_env  # noqa: F401
        from actions import bind as AB
        from actions import registry as R
        from history import live as HL
        R.load_builtin()
        h = _FakeHist()
        trs = HL.install(self.st, envs=("graphics",), background=False)
        tr = trs["graphics"]
        tr._hist = h
        try:
            moves = [a.id for a in R.actions("graphics") if a.id.startswith("graphics.object.")][:1]
            aid = moves[0]
            old = AB.handler(aid)

            def act():
                h.doc["pages"][0]["elements"][0]["x"] += 1
            AB.bind("graphics", {aid: act})
            self.assertTrue(AB.run(aid, external=False))
            fid, _ = tr.current()
            items = self.st.timeline(fid)["sessions"][0]["hours"][0]["items"]
            self.assertEqual(items[0]["action_id"], aid)
            self.assertEqual(items[0]["label"], R.get(aid).name)
            before = copy.deepcopy(h.doc)
            h.doc["name"] = "Otro"
            HL.note("graphics", "Renombrar")
            self.assertTrue(HL.undo("graphics"))
            self.assertEqual(h.doc, before)
            n = len(self.st._q("select 1 from action where file = ?", (fid,)))
            tr.note()                                            # el rollback no se apunta otra vez
            self.assertEqual(len(self.st._q("select 1 from action where file = ?", (fid,))), n)
            self.assertTrue(HL.redo("graphics"))
            self.assertEqual(h.doc["name"], "Otro")
            # el módulo deshace con su pila: el cursor le sigue, no hay acción nueva
            h.doc = copy.deepcopy(before)
            AB._done("graphics.edit.undo", "after")
            self.assertTrue(self.st.can_redo(fid))
            with tr.recipe("academy-receta"):
                h.doc["name"] = "Receta"
                tr.note("Paso de receta")
            self.assertEqual(self.st.action(self.st.active(fid)["head"])["recipe"], "academy-receta")
            bg = HL.Tracker(self.st, "graphics", hist=h, background=True)
            h.doc["name"] = "En segundo plano"
            bg.note("Renombrar")
            bg.flush()
            self.assertEqual(self.st.state(self.st.active(fid)["head"])["name"], "En segundo plano")
            if old is not None:
                AB.bind("graphics", {aid: old})
        finally:
            HL.uninstall()


if __name__ == "__main__":
    unittest.main()
