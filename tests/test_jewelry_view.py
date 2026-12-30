"""JOYERÍA: la ventana. Con `offscreen` no hay tarjeta gráfica: se prueba todo menos cómo se ve. El motor es de mentira salvo donde se dice."""
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np  # noqa: E402
from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtGui import QImage  # noqa: E402
from PySide6.QtWidgets import QApplication, QLabel  # noqa: E402

app = QApplication.instance() or QApplication([])

from forms import doc as D  # noqa: E402
from forms import engine as FE  # noqa: E402
from jewelry import checks as C  # noqa: E402
from jewelry import cost_page as CP  # noqa: E402
from jewelry import fixes as F  # noqa: E402
from jewelry import gems as G  # noqa: E402
from jewelry import hand as HD  # noqa: E402
from jewelry import make as MK  # noqa: E402
from jewelry import pages as PG  # noqa: E402
from jewelry import photos as P  # noqa: E402
from jewelry import project as PJ  # noqa: E402
from jewelry import quick as Q  # noqa: E402
from jewelry import rings as R  # noqa: E402
from jewelry import shop as SH  # noqa: E402
from jewelry import versions as V  # noqa: E402
from jewelry import words as W  # noqa: E402
from jewelry.view import JewelryView  # noqa: E402

RING = {"size": 54.0, "metal": "gold750y", "band": {"thick": 1.4}, "stone": {"w": 6.5}, "setting": {"type": "prongs", "count": 6, "prong": 0.7}}


def full_shop() -> dict:
    s = SH.new("Fundición Sol")
    for k, v in {"polish_out": 0.1, "polish_in": 0.1, "extra": 0.5, "band": 1.5, "prong": 0.8, "seat_mode": "cut", "gap": 0.3, "air": 0.4, "seat": 0.5, "cover": 0.33}.items():
        SH.put(s, k, v)
    SH.put(s, "shrink", 1.5, "gold750y")
    return s


def volume(parts) -> float:
    out = 0.0
    for pos, tri, _n in parts.values():
        a, b, c = (pos[tri[:, k]] for k in range(3))
        out += float(np.einsum("ij,ij->i", a, np.cross(b, c)).sum() / 6)
    return out


class Quick(unittest.TestCase):
    def test_every_ring_draws_outwards_and_smooth(self):
        rings = [{"size": 54, **m["ring"]} for m in PG.models()["models"]]
        for r in rings:
            for cast in (None, {"out": 0.1, "in": 0.1, "extra": 0.5, "seat": "cut"}, {"out": 0.1, "in": 0.1, "extra": 0.5, "seat": "leave"}):
                for k, (pos, tri, nrm) in Q.mesh(r, cast).items():
                    f = np.cross(pos[tri[:, 1]] - pos[tri[:, 0]], pos[tri[:, 2]] - pos[tri[:, 0]])
                    self.assertTrue(np.isfinite(nrm).all())
                    self.assertGreater((np.einsum("ij,ij->i", f, nrm[tri].sum(axis=1)) >= -1e-9).mean(), 0.995, (r, k))
                    self.assertGreater(volume({k: (pos, tri, nrm)}), 0, (r, k))

    def test_the_finger_stays_free(self):
        parts = Q.mesh({"size": 50, "stone": {"w": 7}, "setting": {"type": "prongs"}})
        d = min(np.hypot(p[:, 0], p[:, 2]).min() for p, _t, _n in parts.values())
        self.assertGreater(d, 50 / (2 * np.pi) - 0.01)

    def test_every_notice_has_its_place(self):
        for st in ("prongs", "bezel"):
            r = R.clean({"size": 54, "stone": {"w": 6}, "setting": {"type": st, "air": 0.0}})
            self.assertLessEqual({i.code for i in C.ring(r)}, set(Q.spots(r)))

    @unittest.skipUnless(FE.find(), "sin el motor de FORMS")
    def test_same_size_as_the_real_solid(self):
        r, e = R.clean(RING), FE.Engine()
        try:
            j = MK.Job(e, PJ.new(ring=r), full_shop())
            for s, cast in ((j.finished(), None), (j.cast(), V.cast(r, j.shop))):
                p = np.concatenate([x[0] for x in Q.mesh(r, cast).values()])
                np.testing.assert_allclose(p.min(axis=0), s.pos.min(axis=0), atol=0.02)
                np.testing.assert_allclose(p.max(axis=0), s.pos.max(axis=0), atol=0.02)
                kinds = Q.kinds(r, cast, s.pos, s.tri)
                self.assertEqual(set(kinds.tolist()), {0, 1, 2})
                self.assertEqual(sum(len(t) for _p, t, _n in Q.shade(s.pos, s.tri, kinds).values()), len(s.tri))
        finally:
            e.close()


class Fixes(unittest.TestCase):
    def test_a_fix_changes_only_its_measure(self):
        lim = {"band": 1.5, "prong": 0.8, "seat": 0.3, "cover": 0.6, "air": 0.9}
        for i in C.ring(RING, lim):
            if i.level == C.MISSING:
                continue
            got, v = F.fix(RING, i, lim)
            part, key = F.FIELD[i.code]
            want = R.clean(RING)
            want[part][key] = v
            self.assertEqual(got, want)
            self.assertNotIn(i.code, [x.code for x in C.ring(got, lim) if x.level != C.MISSING])

    def test_all_at_once(self):
        lim = {"band": 1.5, "prong": 0.8, "seat": 0.3, "cover": 0.6, "air": 0.9, "gap": 0.3}
        self.assertFalse([i for i in C.ring(F.fix_all(RING, lim), lim)])

    def test_what_has_no_clear_fix_is_not_offered(self):
        lim = {"gap": 5.0}
        i = next(x for x in C.ring(RING, lim) if x.code == "gap")
        self.assertIsNone(F.fix(RING, i, lim))
        self.assertIsNone(F.fix(RING, C.Issue("band", C.ASK, "", "", "", 1.4, 9.0), {"band": 9.0}))

    def test_what_was_left_on_purpose_is_not_touched(self):
        lim = {"band": 1.5, "prong": 0.8}
        self.assertEqual(F.fix_all(RING, lim, {"band": 1.4})["band"]["thick"], 1.4)


class Shop(unittest.TestCase):
    def test_one_by_one_and_never_over(self):
        s = SH.new()
        SH.put(s, "band", 1.5, source="Marta")
        self.assertEqual(SH.copy_values(s, [("stuller", "band"), ("materialise", "wall")]), ["wall"])
        self.assertEqual(SH.fact(s, "band")["source"], "Marta")
        self.assertFalse(SH.fact(s, "wall")["confirmed"])
        self.assertIn("Materialise", W.who(SH.limits(s)["wall"]["source"]))
        self.assertEqual(W.who(SH.limits(s)["band"]["source"]), "tu taller pide")

    def test_cast_does_not_need_the_shrinkage(self):
        s = full_shop()
        SH.put(s, "shrink", None, "gold750y")
        self.assertEqual(set(V.sizes(RING, s)), {"finished", "cast"})
        with self.assertRaises(ValueError):
            V.scale(RING, s)

    def test_questions_are_only_what_is_missing(self):
        self.assertEqual(W.needed(RING, full_shop()), [])
        keys = [x["key"] for x in W.needed({"size": 54}, SH.new())]
        self.assertEqual(sorted(keys), ["band", "polish_in", "polish_out", "shrink"])
        t = W.questions(W.needed(RING, SH.new()))
        self.assertIn("1. ¿Cuánto encoge al fundir", t)


class FakeEngine:
    def close(self):
        self.closed = True


class Base(unittest.TestCase):
    def setUp(self):
        self.cfg = tempfile.mkdtemp()
        self.qs = QSettings(os.path.join(self.cfg, "q.ini"), QSettings.IniFormat)
        solid = MK.Solid(200.0, np.zeros((3, 3)), np.array([[0, 1, 2]]))
        self.error = ""

        def state(job):
            if self.error:
                return {}, self.error, "", 0.0
            made = {"finished": solid}
            try:
                V.cast(job.ring, job.shop)
                made["cast"] = MK.Solid(250.0, solid.pos, solid.tri)
            except ValueError:
                pass
            return made, "", "", 0.1
        for p in (mock.patch.object(MK.Job, "state", state), mock.patch.object(Q, "shade", lambda *_a: {}), mock.patch.object(Q, "kinds", lambda *_a: None), mock.patch.object(HD, "kinds", lambda *_a: None)):
            p.start()
            self.addCleanup(p.stop)
        self.v = JewelryView(self.cfg, ask=False, settings=self.qs, engine=FakeEngine())
        self.v.calc_timer.setInterval(0)

    def tearDown(self):
        self.v.shutdown()
        self.v.deleteLater()
        shutil.rmtree(self.cfg, ignore_errors=True)

    def wait(self, fn, seconds=8):
        end = time.time() + seconds
        while time.time() < end and not fn():
            app.processEvents()
            time.sleep(0.005)
        self.assertTrue(fn())

    def start(self, shop=True):
        v = self.v
        v.gallery.choose("sol6")
        v.gallery.go()
        v.replace(R.clean(RING), "x")
        if shop:
            v.use_shop(full_shop())
            PJ.save_shop(self.cfg, v.shop)
        self.wait(v.solid_ok)
        return v

    def texts(self, w) -> str:
        return "\n".join(x.text() for x in w.findChildren(QLabel))


class Window(Base):
    def test_starts_from_a_card(self):
        v = self.v
        self.assertEqual(v.page(), "panel")
        self.assertFalse(v.frame.route.steps["design"].isEnabled())
        for m in PG.models()["models"]:
            v.gallery.choose(m["id"])
            v.gallery.go()
            self.assertEqual(v.page(), "design")
            self.assertEqual(G.total(v.ring), {"stone": 1, "band": 0}.get(m["group"], G.total(v.ring)))
        self.assertEqual(len(v.projects()), len(PG.models()["models"]))
        self.assertFalse(any(getattr(s, "locked", False) for s in v.frame.route.steps.values()))

    def test_several_gems_from_the_side(self):
        """Lámina Joyeria4, 15: añadir, cambiar una sin tocar las demás, y si no cabe, decirlo con sus dos salidas."""
        v = self.start()
        side = v.design.gems_box
        side.add("sides")
        side.add("row")
        self.assertEqual((G.total(v.ring), v.gid), (11, "g2"))
        self.assertEqual(list(side.cards.by), ["", "g1", "g2"])
        side.set_gem("sapphire")
        self.assertEqual([s["gem"] for s, _n in G.stones(v.ring)], ["diamond", "diamond", "sapphire"])
        v.pick_group("g1")
        side.size.done.emit(5.5)
        self.assertEqual(v.ring["groups"][0]["stone"]["w"], 5.5)
        notice = side.warn.itemAt(0).widget()
        self.assertIn("se tocan", notice.head)
        self.assertEqual([t.split()[0] for t in notice.buttons], ["Poner", "Separarlas"])
        self.assertIn("prongs@g1", v._tones(v.issues()))
        notice.buttons["Separarlas"].click()
        self.assertFalse(G.touching(v.ring))
        self.assertEqual(v.ring["groups"][0]["stone"]["w"], 5.5)
        v.frame.go("check")
        v.frame.go("stones")
        v.stones.edit(lambda g: g["stone"].update(gem="ruby"), "Cambiar la piedra")
        self.assertEqual(v.ring["groups"][0]["stone"]["gem"], "ruby")
        v.pick_group("")
        side.remove()                                          # con laterales puestas, la central no se quita
        self.assertIsNotNone(v.ring["stone"])
        v.pick_group("g1")
        side.remove()
        side.remove()
        self.assertEqual((v.ring["stone"], G.total(v.ring)), (None, 8))

    def test_oval_and_halo_from_the_window(self):
        """La central cambia de forma, se atraviesa y lleva un halo; cada paso se deshace."""
        v = self.start()
        side = v.design.gems_box
        v.frame.go("stones")
        v.stones.shapes.picked.emit("oval")
        self.assertEqual((v.ring["stone"]["cut"], v.ring["setting"]["across"]), ("oval", False))
        v.frame.go("design")
        self.assertFalse(side.long.isHidden() or side.across.isHidden())
        k = v.ring["stone"]["l"] / v.ring["stone"]["w"]
        side.size.done.emit(5.0)
        self.assertAlmostEqual(v.ring["stone"]["l"], 5.0 * k, 2)
        side.long.done.emit(7.0)
        side.across.click()
        self.assertEqual((v.ring["stone"]["w"], v.ring["stone"]["l"], v.ring["setting"]["across"]), (5.0, 7.0, True))
        side.add("halo")
        n = G.total(v.ring)
        self.assertGreater(n, 12)
        self.assertTrue(side.across.isHidden() and side.b_copy.isHidden() and side.count.isHidden())
        self.assertFalse([a for a in side.m_add.actions() if "Halo" in a.text() and a.isEnabled()])
        side.size.done.emit(1.6)
        self.assertLess(G.total(v.ring), n)
        side.far.done.emit(1.0)
        self.assertEqual(v.ring["groups"][0]["far"], 1.0)
        v.frame.go("stones")
        self.assertEqual([k for k, b in v.stones.shapes.by.items() if b.isEnabled()], ["brilliant"])
        for page in ("check", "cost", "photos", "deliver", "design"):
            v.frame.go(page)
        v.pick_group("")
        side.remove()                                          # con halo, la central no se quita
        self.assertIsNotNone(v.ring["stone"])
        v.undo()
        v.undo()
        v.undo()
        self.assertEqual(v.ring["groups"], [])

    def test_size_from_any_step_keeps_the_gems(self):
        v = self.start()
        v.design.gems_box.add("row")
        was = v.ring["groups"][0]
        for page in ("cost", "photos", "deliver"):
            v.frame.go(page)
            self.assertFalse(v.size_box.isHidden())
            v.b_more.click()
        self.assertEqual(v.ring["size"], 57.0)
        self.assertEqual({**v.ring["groups"][0], "at": 0}, {**was, "at": 0})

    def test_several_sizes_of_one_design(self):
        """Lámina Joyeria4, 21: se añaden, se ve qué cambia, se pasa a una y ninguna se pierde; cada una con sus archivos."""
        v = self.start()
        SH.put(v.shop, "price", 92, "gold750y", "2026-12-24")
        SH.put(v.shop, "loss", 5)
        v.frame.go("cost")
        v.show_sizes(58.0)
        p = v.sizes
        self.assertEqual((v.page(), p.sizes(), v.doc["sizes"]), ("sizes", [54.0, 58.0], [58.0]))
        self.assertIn("De la 14 a la 18", self.texts(p.side))
        self.assertIn("Las gemas y su tamaño", self.texts(p.side))
        self.assertEqual(p.next()[0], "Pasar a la 18")
        v.edit(lambda r: r["band"].update(width=3.0), "Ancho")              # un solo diseño
        self.assertTrue(all(p._ring(mm)["band"]["width"] == 3.0 for mm in p.sizes()))
        self.wait(v.solid_ok)
        p.go()
        self.assertEqual((v.ring["size"], v.doc["sizes"]), (58.0, [54.0]))
        v.undo()
        self.assertEqual((v.ring["size"], p.sizes()), (54.0, [54.0, 58.0]))
        wrote = []

        def put(path):
            with open(path, "wb") as f:
                f.write(b"x")
            wrote.append(os.path.basename(path))
            return path
        with mock.patch.object(v, "ask_folder", lambda _t: self.cfg), mock.patch.object(MK.Job, "write_print", lambda _s, x: {"path": put(x)}), \
                mock.patch("jewelry.sheet.workshop", lambda x, *_a: put(x)), mock.patch("export_visible.note_exports"), mock.patch.object(v.deliver, "_denied", lambda _k: False):
            p.prepare()
            self.wait(lambda: len(v.doc["log"]) == 4)
        self.assertEqual(len(set(wrote)), 4)
        self.assertTrue(all(any(f"talla {n}" in w for w in wrote) for n in (14, 18)))
        p.leave()
        self.assertEqual(v.page(), "cost")

    def test_a_new_shop_is_empty_and_says_so(self):
        v = self.start(shop=False)
        self.assertFalse(v.has_shop())
        self.assertTrue(all(i.level == C.MISSING for i in v.issues()))
        v.set_version("print")
        self.assertEqual(v.version, "finished")
        self.assertIn("Falta de tu taller", v.foot.text())
        v.design.three(True)
        self.assertIn("Si falta un dato, no se inventa", self.texts(v.design.three_page))

    def test_design_changes_undo_and_reopen(self):
        v = self.start()
        v.set_metal("silver925")
        v.set_setting("bezel")
        self.assertEqual(v.ring["setting"]["type"], "bezel")
        v.set_setting("none")
        self.assertIsNone(v.ring["stone"])
        self.assertIn("Alianza", v.doc["name"])
        v.undo()
        v.undo()
        self.assertEqual((v.ring["setting"]["type"], v.ring["metal"]), ("prongs", "silver925"))
        v.redo()
        v.set_setting("prongs4")
        self.assertEqual(v.ring["setting"]["count"], 4)
        v.save_now()
        self.assertEqual(PJ.STORE.load(self.cfg, v.doc["id"])["ring"], v.ring)

    def test_size_in_every_system(self):
        v = self.start()
        for s in ("es", "us", "uk", "mm", "d"):
            v.set_system(s)
            a = v.ring["size"]
            v.step_size(1)
            self.assertGreater(v.ring["size"], a, s)
            v.step_size(-1)
            self.assertAlmostEqual(v.ring["size"], a, delta=1.1)
        with mock.patch.object(v, "_text", lambda *_a: "6 1/2"):
            v.set_system("us")
            v.write_size()
        self.assertAlmostEqual(v.ring["size"], 53.1, delta=0.1)

    def test_an_impossible_measure_goes_back(self):
        v = self.start()
        v.edit(lambda r: r["setting"].update(prong=3.0, count=8), "x")
        self.assertEqual(v.ring["setting"]["prong"], 0.7)
        self.assertTrue(v.foot.text())

    def test_a_hand_given_name_stays(self):
        v = self.start()
        v.name.setText("El de Ana")
        v._rename()
        v.step_size(2)
        self.assertEqual(v.doc["name"], "El de Ana")

    def test_the_three_sizes(self):
        v = self.start()
        self.assertEqual(v.weight("cast").low / v.weight("finished").low, 1.25)
        v.design.three(True)
        t = self.texts(v.design.three_page)
        self.assertIn("53,4 mm", t)
        self.assertIn("54,2 mm", t)
        self.assertIn("Pesa un 25 % más", t)
        for k in ("cast", "print"):
            v.set_version(k)
            self.assertEqual(v.version, k)
            self.assertNotIn("stone", [n["id"] for n in v.stage.sc["nodes"]])

    def test_check_go_to_and_fix(self):
        v = self.start()
        v.frame.go("check")
        self.assertEqual([m[0] for m in v.stage.marks], ["1", "2"])
        self.assertEqual({m[1] for m in v.stage.marks}, {PG.T.CROSS_WARN})
        v.check.go_to("prong")
        self.assertEqual(v.stage.marks[0][0], "0,70 mm")
        self.assertIn("Por qué importa".upper(), self.texts(v.check.side))
        v.replace(F.fix(v.ring, next(i for i in v.issues() if i.code == "prong"), v.limits())[0], "x")
        self.assertEqual(v.check.at, "")
        self.assertEqual(v.ring["setting"]["prong"], 0.8)
        text, fn = v.check.next()
        self.assertEqual(text, "Arreglarlo")
        fn()
        self.assertFalse([i for i in v.live_issues() if i.level != C.MISSING])
        v.undo()
        self.assertEqual(v.ring["band"]["thick"], 1.4)

    def test_left_on_purpose_comes_back_if_it_changes(self):
        v = self.start()
        v.frame.go("check")
        v.accept_all([i for i in v.live_issues() if i.level == C.ASK])
        self.assertFalse(v.live_issues())
        self.assertIn("Anotado: irá en la ficha", self.texts(v.check.side))
        self.assertEqual(PJ.normalize(json.loads(json.dumps(v.doc)))["accepted"], {"band": 1.4, "prong": 0.7})
        v.edit(lambda r: r["band"].update(thick=1.3), "x")
        self.assertEqual([i.code for i in v.live_issues()], ["band"])

    def test_the_workshop_panel_is_full_from_the_first_moment(self):
        """De «Tallas» a «Mi taller»: la derecha dice lo que falta para fundir, sin pasar por un panel vacío."""
        v = self.start()
        v.resize(1500, 900)
        v.show()
        v.set_air([20, 60, 0, 80])
        v.show_sizes(56.0)
        self.wait(lambda: v.page() == "sizes")
        v.open_shop()
        self.assertGreater(v._card_need(), 300)                                  # medido ya, sin esperar a que Qt enseñe los avisos
        self.assertGreater(v.card.height(), 300)
        v.hide()

    def test_the_viewer_reaches_the_edges_and_everything_comes_back(self):
        """Con el marco nuevo el visor llega a los bordes y el panel flota; al apagarlo, cada cosa vuelve a su sitio."""
        v = self.start()
        v.resize(1500, 900)
        v.frame.go("design")
        v.set_air([20, 60, 0, 80])
        self.assertIs(v.props_side.holder.parentWidget(), v.card)
        self.assertEqual(len(v.design.groups), 2)
        self.assertIs(v.design.tools.parentWidget(), v.design.groups[0])
        self.assertLess(v.stage.free[0], v.stage.width())
        for k in ("stones", "check", "cost", "photos", "deliver", "shop", "design"):
            v.frame.go(k)
        v.set_air(None)
        self.assertIsNone(v.card)
        self.assertEqual(v.design.groups, [])
        self.assertIs(v.design.tools.parentWidget(), v.design.main)
        self.assertGreaterEqual(v.frame.body.indexOf(v.props_side.holder), 0)

    def test_long_notices_fit_in_the_floating_panel_and_it_settles(self):
        """Un aviso de varias líneas se lee entero, y el panel deja de medirse en cuanto no cambia."""
        import workspaces.view_kit as VK
        v = self.start(shop=False)
        v.resize(1500, 900)
        v.show()
        v.frame.go("cost")
        v.set_air([20, 60, 0, 80])
        v.show_shop(True)
        end = time.time() + 1.2
        while time.time() < end:
            app.processEvents()
            time.sleep(.01)
        self.assertFalse(v.fit_timer.isActive())
        self.assertEqual(v.card.height(), min(v._card_need(), v.height() - 140))
        for w in v.props.pages["shop"].findChildren(VK.Words):
            self.assertGreaterEqual(w.height(), w.heightForWidth(w.width()), w.text())
        v.hide()

    def test_the_shop_is_not_part_of_check_and_shows_first_what_is_missing(self):
        v = self.start(shop=False)
        v.frame.go("cost")
        v.open_shop()
        need = {(x["key"], x["metal"]) for x in W.needed(v.ring, v.shop)}
        self.assertEqual({(f.x["key"], f.x["metal"]) for f in v.check.shop.facts[:len(need)]}, need)
        self.assertTrue(v.check.shop.rest.isHidden())
        v.check.shop.b_rest.click()
        self.assertFalse(v.check.shop.rest.isHidden())
        v.check.show_shop(False)
        self.assertEqual(v.page(), "cost")

    def test_the_first_fact_creates_the_shop(self):
        v = self.start(shop=False)
        v.open_shop()
        self.assertEqual(v.page(), "shop")
        row = next(f for f in v.check.shop.facts if f.x["key"] == "seat")
        row.val.setText("40")
        row._value()
        self.assertTrue(v.has_shop())
        self.assertEqual(SH.get(v.shop, "seat"), 0.4)
        self.assertEqual(PJ.shops(self.cfg)[0]["name"], "Mi taller")
        self.assertEqual(SH.fact(v.shop, "seat")["source"], "Mi taller")
        row = next(f for f in v.check.shop.facts if f.x["key"] == "seat")
        for bad in ("mucho", "400"):
            row.val.setText(bad)
            row._value()
            self.assertEqual(SH.get(v.shop, "seat"), 0.4)
        row.val.setText("")
        row._value()
        self.assertIsNone(SH.get(v.shop, "seat"))

    def test_references_one_per_fact_and_unconfirmed(self):
        v = self.start(shop=False)
        v.open_shop()
        d = PG.ReferencesDialog(v, v.shop)
        self.assertFalse(d.b_ok.isEnabled())
        d.boxes[("stuller", "band")].setChecked(True)
        d.boxes[("materialise", "band")].setChecked(True)
        self.assertEqual(d.chosen(), [("materialise", "band")])
        self.assertNotIn("shrink", {k for _s, k in d.boxes})
        with mock.patch.object(v, "run_dialog", lambda dlg: dlg.boxes[("gia", "cover")].setChecked(True) or True):
            v.check.shop.copy()
        self.assertFalse(SH.fact(v.shop, "cover")["confirmed"])
        v.check.shop.confirm({"key": "cover", "metal": ""})
        self.assertTrue(SH.fact(v.shop, "cover")["confirmed"])
        self.assertIn("GIA", SH.fact(v.shop, "cover")["source"])

    def test_a_solid_that_fails_is_a_red_notice(self):
        self.error = "El motor no ha podido"
        v = self.v
        v.gallery.choose("sol6")
        v.gallery.go()
        self.wait(lambda: v.trouble)
        self.assertEqual(v.live_issues()[0].level, C.STOP)
        self.assertFalse(v.solid_ok())

    def test_a_copy_goes_to_forms(self):
        v = self.start()
        v.host = mock.Mock()
        with mock.patch.object(v, "run_dialog", side_effect=lambda d: d._copy() or True):
            v.to_forms()
        dest, path, back, trip = v.host.open_in.call_args[0]
        self.assertEqual((dest, back, trip), ("forms", "ws:jewelry", True))
        self.assertTrue(os.path.isfile(path))
        from forms import store as FST
        self.assertIn("garra", D.values(D.first(FST.STORE.read(path))))

    def test_a_file_from_elsewhere_is_a_copy(self):
        v = self.start()
        path = os.path.join(self.cfg, "de_ana.pfjewel")
        shutil.copy(v.current_path(), path)
        self.assertTrue(v.open_path(path))
        self.assertNotEqual(v.current_path(), path)
        self.assertFalse(v.open_path(os.path.join(self.cfg, "x.stl")))
        v.delete()
        self.assertEqual(v.page(), "panel")
        self.assertIsNone(v.doc)

    # ------------------------------------------------------------------ piedras, coste, fotos y entregar
    def test_stones_only_what_can_be_set_and_your_own(self):
        v = self.start()
        v.frame.go("stones")
        p = v.stones
        self.assertEqual([k for k, b in p.shapes.by.items() if b.isEnabled()], ["brilliant", "oval"])
        self.assertEqual(len(p.gems.by), 14)
        p.gems.picked.emit("ruby")
        self.assertEqual(v.ring["stone"]["gem"], "ruby")

        def fill(d, w, up, down):
            for k, x in zip(("w", "crown", "pavilion"), (w, up, down)):
                d.edits[k].setText(x)
            d.accept()
            return d.got is not None
        with mock.patch.object(v, "run_dialog", lambda d: fill(d, "6,4", "9", "2,7")):   # una altura imposible no entra
            p.own()
        self.assertFalse(v.doc["stone_own"])
        with mock.patch.object(v, "run_dialog", lambda d: fill(d, "6,4 mm", "1,1", "2,7")):
            p.own()
        s = v.ring["stone"]
        self.assertTrue(v.doc["stone_own"])
        self.assertAlmostEqual(s["crown"] * s["w"], 1.1, 3)
        p.forget()
        self.assertFalse(v.doc["stone_own"])
        self.assertEqual(v.ring["stone"]["w"], 6.4)
        v.set_setting("none")
        self.assertIn("no lleva piedra", p.many.text())

    def test_cost_asks_what_is_missing_and_never_invents(self):
        v = self.start()
        v.frame.go("cost")
        p = v.cost
        self.assertEqual(p.metals(), list(CP.START))
        cell = p.by["gold750y"].cells
        self.assertEqual(cell["metal"].button.text(), "Falta el precio")
        self.assertEqual(cell["total"].text(), "Incompleto")
        asked = iter(["92", "6", "60", "1.450", "35", "20", "18", "25"])
        with mock.patch.object(v, "_text", lambda *_a: next(asked)):
            p.ask("price", "gold750y")
            p.ask("loss")
            p.ask("sprue")
            p.ask("stones")
            for k in ("cast", "clean", "set", "polish"):
                p.ask(k)
        self.assertEqual(v.doc["stones_price"], 1450)
        self.assertFalse(p.cost("gold750y").partial)
        self.assertIn("€", p.by["gold750y"].cells["total"].text())
        self.assertEqual(p.by["platinum950"].cells["total"].text(), "Incompleto")     # el precio de uno no vale para otro
        p._toggle("silver925")
        self.assertNotIn("silver925", p.metals())
        p.by["platinum950"].clicked.emit()
        self.assertEqual(v.ring["metal"], "platinum950")

    def test_an_old_price_is_said_and_confirmed(self):
        v = self.start()
        SH.put(v.shop, "price", 92, "gold750y", date="2020-01-02")
        v.frame.go("cost")
        v.cost.show_money(True)
        self.assertIn("días", self.texts(v.cost.side))
        self.assertEqual(v.cost.when.text(), "02/01/2020")
        v.cost.put("price", 92, "gold750y")
        self.assertEqual(CP.age(SH.fact(v.shop, "price", "gold750y")["date"]), 0)
        self.assertNotIn("días", self.texts(v.cost.side))

    def test_photos_every_variant_and_the_sheet_takes_only_this_ring(self):
        v = self.start()
        v.frame.go("photos")
        p, made = v.photos, []
        self.assertEqual(len(p.variants()), 12)
        p.gems = ["ruby"]
        p.refresh()
        self.assertEqual(len(p.cells), 4)

        def shoot(tasks, each, _progress, done, _bad):
            for i, t in enumerate(tasks):
                made.append(t)
                path = os.path.join(self.cfg, f"{i}.jpg")
                im = QImage(200, 200, QImage.Format.Format_RGB32)
                im.fill(0xffffff)
                im.save(path)
                P.keep(v.cfg, v.doc["id"], t["ring"], t["what"], path)
                each(i, path)
            done(None)
        with mock.patch.object(v, "shoot", shoot), mock.patch.object(v, "ask_folder", lambda _t: self.cfg), mock.patch("export_visible.note_exports") as note:
            p.make_all()
        self.assertEqual({t["ring"]["metal"] for t in made}, {"gold750y", "gold750r", "gold750w", "silver925"})
        self.assertTrue(all(t["ring"]["stone"]["gem"] == "ruby" for t in made))
        self.assertEqual(note.call_args[0][2], "jewelry")
        self.assertEqual(P.album(v.cfg, v.doc), {})                                    # ninguna es la del diamante
        v.edit(lambda r: r["stone"].update(gem="ruby"), "x")
        self.assertEqual(list(P.album(v.cfg, v.doc)), ["whole"])
        v.edit(lambda r: r["band"].update(thick=2.0), "x")
        self.assertEqual(P.album(v.cfg, v.doc), {})                                    # el anillo ha cambiado: esa foto ya no es

    def test_deliver_says_why_not_and_writes_the_three(self):
        v = self.start()
        v.frame.go("deliver")
        with mock.patch.object(v.deliver, "blocked", lambda: "Falta de tu taller: cuánto encoge."):
            v.deliver.open_kind("print")
            self.assertEqual(v.deliver.next(), ("", None))
        v.deliver.open_kind("client")
        v.deliver.price.setText("2190")
        v.deliver.price.editingFinished.emit()
        self.assertEqual(v.doc["price"], "2190 €")

        def put(path, *_a):
            with open(path, "wb") as f:
                f.write(path.encode())
            return path
        with mock.patch.object(v, "ask_folder", lambda _t: self.cfg), mock.patch.object(MK.Job, "write_print", lambda _s, p: {"path": put(p)}), \
                mock.patch("jewelry.sheet.workshop", put), mock.patch("jewelry.sheet.client", put), mock.patch.object(v.deliver, "blocked", lambda: ""):
            v.deliver.save_all()
            self.wait(lambda: len(v.doc["log"]) == 3)
        self.assertEqual([x["kind"] for x in v.doc["log"]], ["print", "shop", "client"])
        v.undo()
        self.assertEqual(len(v.doc["log"]), 3)                                         # deshacer no borra lo entregado


class Space(unittest.TestCase):
    def test_registered_with_its_logo(self):
        import brand_icons as BI
        from workspaces import registry as RG
        w = RG.get("jewelry")
        self.assertEqual((w.name, w.status, w.file_ext), ("JOYERÍA", RG.DEVELOPMENT, ".pfjewel"))
        self.assertEqual(BI.SPACE_BASE["jewelry"], "forms")
        self.assertEqual(RG.load_errors(), {})


class Trips(Base):
    """Ida y vuelta con FORMS (láminas 16, 19, 20 y 21): el módulo de allí es de mentira, sus documentos no."""

    def go(self):
        v = self.start()
        v.host = mock.Mock()
        with mock.patch.object(v, "run_dialog", return_value=True) as d:
            v.to_forms()
        self.assertIn("«Antes de FORMS»", self.texts(d.call_args[0][0]))
        dest, path, _back, trip = v.host.open_in.call_args[0]
        self.assertEqual((dest, trip.band["space"], trip.band["title"]), ("forms", "jewelry", v.doc["name"]))
        return v, path, trip

    def work(self, path, fn):
        from forms import store as FST
        d = FST.STORE.load(self.cfg, os.path.basename(os.path.dirname(path)))
        fn(D.first(d))
        FST.STORE.save(self.cfg, d)

    def three(self, v):
        """Lo que diría el motor de tres zafiros."""
        ro = R.values(v.ring)["aro_fuera"]
        at = []
        for deg in (40, 49, 58):
            a = np.radians(deg)
            at.append({"o": [ro * np.sin(a), 0.0, ro * np.cos(a)], "n": [np.sin(a), 0.0, np.cos(a)], "x": [np.cos(a), 0.0, -np.sin(a)], "w": 1.3, "under": 0.6, "reach": 1.0})
        return {"gem": "sapphire", "stone": {"table": 0.55, "crown": 0.15, "pavilion": 0.43, "girdle": 0.03}, "hold": "beads", "gap": 0.2, "at": at}

    def back(self, v, path, trip, name="x"):
        """Engasta tres zafiros en FORMS y vuelve."""
        got = {}

        def put(p):
            got["id"] = D.add(p, "gems", face={"names": ["f2/side/e1"]}, start=[7.0, 0, 7.0], d=[1.0, 0, 0], count=3, w=1.3, hold="beads", gem="sapphire")
        self.work(path, put)
        with mock.patch.object(v.engine, "call", create=True, return_value={"gems": {got["id"]: self.three(v)}, "failed": []}), mock.patch.object(v, "need_engine", return_value=True):
            trip(True)
            self.wait(lambda: HD.made(v.ring))
        self.wait(v.solid_ok)

    def test_there_and_back(self):
        v, path, trip = self.go()
        self.back(v, path, trip)
        self.assertEqual((G.total(v.ring), len(v.ring["extra"])), (4, 3))
        self.assertFalse(v.design.hand_box.isHidden())
        t = self.texts(v.design.hand_box)
        for x in ("3 zafiros", "FORMS", "Adapta el aro", "Antes de FORMS", "la de ahora"):
            self.assertIn(x, t)
        self.assertFalse(v.trips.waiting("forms"))
        v.undo()                                               # se puede deshacer, y sigue sabiendo cuál es su pieza
        self.assertFalse(HD.made(v.ring))
        self.assertTrue(v.doc["away"]["forms"]["id"])
        v.redo()
        row = next(x for x in v.trips.versions() if x["label"] == "Antes de FORMS")
        v.trips.restore(row)
        self.assertFalse(HD.made(v.ring))
        self.assertTrue(any("con 3 zafiros" in x["label"] for x in v.trips.versions()))

    def test_without_changes(self):
        v, path, trip = self.go()
        was = json.dumps(v.ring)
        trip(True)
        self.assertEqual(json.dumps(v.ring), was)
        self.work(path, lambda p: p["params"].update(ancho={"value": 3.0}))
        trip(False)
        self.assertEqual(json.dumps(v.ring), was)
        self.assertFalse(v.trips.waiting("forms"))

    def test_coming_back_by_another_way_is_offered(self):
        v, path, _trip = self.go()
        self.work(path, lambda p: p["params"].update(ancho={"value": 3.0}))
        v.design.refresh()
        self.assertFalse(v.design.tab.by["hand"].isHidden())
        v.design.show_tab("hand")
        self.assertIn("En FORMS hay cambios sin traer", self.texts(v.design.hand_box))
        pid = v.doc["id"]
        v.save_now()
        self.assertTrue(v.open_project(pid))                    # aunque se haya cerrado entre medias
        self.assertTrue(v.trips.waiting("forms"))
        v.trips.take("forms")
        self.assertEqual(v.ring["band"]["width"], 3.0)

    def test_a_change_that_redoes_it_asks_first(self):
        v, path, trip = self.go()
        self.back(v, path, trip)
        was = json.dumps(v.ring)
        wide = v.ring["band"]["width"]
        with mock.patch.object(v, "run_dialog", return_value=False) as d:
            v.edit(lambda r: r["band"].update(width=wide + 0.6), "Ancho del aro")
        self.assertIn("¿Cambiar el ancho del aro", self.texts(d.call_args[0][0]))
        self.assertEqual(json.dumps(v.ring), was)
        with mock.patch.object(v, "run_dialog", return_value=True):
            v.edit(lambda r: r["band"].update(width=wide + 0.6), "Ancho del aro")
        self.assertEqual((v.ring["band"]["width"], len(v.ring["extra"])), (wide + 0.6, 3))
        self.assertTrue(any("con 3 zafiros" in x["label"] for x in v.trips.versions()))
        pid = v.doc["id"]
        with mock.patch.object(v, "run_dialog", side_effect=lambda d: d.pick.set("apart") or True):
            v.edit(lambda r: r["band"].update(width=wide), "Ancho del aro")
        self.assertNotEqual(v.doc["id"], pid)
        self.assertFalse(HD.made(v.ring) or v.ring.get("extra"))
        self.assertEqual(len(PJ.STORE.load(self.cfg, pid)["ring"]["extra"]), 3)
        with mock.patch.object(v, "run_dialog") as d:           # el metal y el color de las gemas, sin preguntar
            v.set_metal("silver925")
        d.assert_not_called()

    def test_another_size_keeps_it_or_makes_another(self):
        v, path, trip = self.go()
        self.back(v, path, trip)
        v.set_size(58.0)
        self.assertEqual((v.page(), v.ring["size"]), ("sizes", 54.0))
        t = self.texts(v.sizes.side).upper()
        self.assertIn("ESTÁ CAMBIADA A MANO", t)
        v.sizes.go()
        self.assertEqual((v.ring["size"], len(v.ring["extra"])), (58.0, 3))
        self.assertTrue(any(x["label"].startswith("Talla 14") for x in v.trips.versions()))
        pid = v.doc["id"]
        v.show_sizes(60.0)
        v.sizes.how = "new"
        v.sizes.go()
        self.assertNotEqual(v.doc["id"], pid)
        self.assertEqual((v.ring["size"], PJ.STORE.load(self.cfg, pid)["ring"]["size"], len(v.ring["extra"])), (60.0, 58.0, 3))

    def test_check_counts_them_and_says_what_it_cannot_know(self):
        v, path, trip = self.go()
        self.back(v, path, trip)
        with mock.patch.object(MK, "inner_size", return_value=54.0):
            v.frame.go("check")
            t = self.texts(v.check.side)
        for x in ("Las 4 gemas no se tocan", "Si se llenará bien al fundir", "Por dentro sigue siendo la talla 14"):
            self.assertIn(x, t)
        r = R.clean(v.ring)
        r["extra"][1]["o"] = list(r["extra"][0]["o"])
        bad = [i for i in C.ring(r) if i.level == C.STOP]
        self.assertEqual([i.code for i in bad], ["touch@x0+x0"])
        self.assertIn(bad[0].code, Q.spots(r))
        self.assertIsNone(F.fix(r, bad[0], {}))
        SH.put(v.shop, "between", 0.9)
        self.assertIn("between@x0", [i.code for i in C.ring(v.ring, v.limits())])


if __name__ == "__main__":
    unittest.main()
