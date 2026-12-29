"""«Adelanto» de Events (D-405, D-408): 24 fotos hoy mismo que no cuentan como entregadas. Sesión dibujada y Drive de mentira."""
import os
import tempfile
import unittest
from unittest import mock

import tests.pick_session as S
from tests.test_events_pick_ui import PickWindow, pump, wait

import events_adelanto as AD
import events_pick as P


class Engine(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.folder = os.path.join(cls.tmp.name, "Sesión")
        cls.photos, *_ = S.build(cls.folder, 160)
        cls.keys = [os.path.basename(p.path) for p in cls.photos]

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def pick(self, **ck):
        p = AD.make_pick(self.photos, AD.Check(**ck), os.path.join(self.tmp.name, "cfg"), self.folder)
        AD.propose(p)
        return p

    def test_24_good_spread_and_different(self):
        p = self.pick()
        self.assertEqual((len(p.sel), len(set(p.sel)), p.request["n"]), (24, 24, 24))
        self.assertEqual(p.alike(), [])
        self.assertFalse([k for k in p.sel if p.by_key[k]["doubts"] and not p.by_key[k]["fav"]])     # nada dudoso por su cuenta
        self.assertTrue(all(p.by_key[k]["keep"] for k in p.sel))
        self.assertEqual({p.assigned[k] for k in p.sel}, {m["id"] for m in p.moments})                # de todos los ratos
        for n in (20, 30):
            AD.propose(p, n)
            self.assertEqual((len(p.sel), p.alike()), (n, []))

    def test_who_said_no_never_enters(self):
        no = {k: "sale alguien que ha dicho que no" for k in self.pick().sel[:10]}
        p = self.pick(blocked=no, lost=[self.pick().sel[-1]])
        self.assertEqual(len(p.sel), 24)
        self.assertFalse(set(no) & set(p.by_key))                       # ni propuestas ni entre las que se ofrecen
        self.assertEqual(AD.why_text(no), [("Sale alguien que no se puede publicar.", 10)])

    def test_what_you_change_stays(self):
        p = self.pick()
        old, new = p.sel[3], AD.others(p, p.sel[3])[0]
        p.swap(old, new)
        AD.propose(p, 30)
        self.assertIn(new, p.sel)
        self.assertNotIn(old, p.sel)

    def test_swap_those_without_answer(self):
        a = self.pick()
        k = a.sel[0]
        ck = AD.Check(asking={k: ["Nora"], a.sel[1]: ["Nora"]}, sure={k})
        self.assertEqual(ck.names(a.sel), ["Nora"])
        self.assertEqual(AD.swap_asking(a, ck), 1)                      # solo donde consta que sale
        self.assertNotIn(k, a.sel)
        self.assertEqual(len(a.sel), 24)

    def test_options_and_deliveries_live_together(self):
        wd = os.path.join(self.tmp.name, "wd")
        os.makedirs(wd, exist_ok=True)
        AD.store(wd, options={"size": "raro", "days": None, "mark": True, "otra": 1})
        o = AD.load(wd)["options"]
        self.assertEqual((o["size"], o["days"], o["mark"], "otra" in o), (AD.MOBILE, None, True, False))
        AD.record(wd, ["a.jpg"], {"files": [1]})
        self.assertEqual(P.load(wd)["deliveries"], [])                  # no es una entrega
        self.assertEqual(len(AD.load(wd)["made"]), 1)
        P.save_draft(wd, None)                                          # «Entrégame» no se lo lleva por delante
        self.assertEqual(len(AD.load(wd)["made"]), 1)


class Window(PickWindow):
    N = 110

    def setUp(self):
        import events_pick_ui as EPK
        self.EPK, self.m = EPK, self.sh.events
        self.folder = os.path.join(self.tmp.name, self._testMethodName)
        self.data = S.open_in(self.m, self.folder, self.N)
        self.assertTrue(EPK.open_pick(self.m, adelanto=True))
        self.v = self.m.pick_view
        self.addCleanup(EPK.close_pick, self.m)
        self.assertTrue(wait(lambda: self.v.page == "grid"))

    def small(self, n=3):
        """Con pocas: lo que se prueba aquí es el recorrido, no cuántas."""
        AD.propose(self.v.pick, n)
        self.v.go("accept")

    def snapshot(self):
        wd = os.path.join(self.m.out_dir(), ".phootflow")
        return {f: open(os.path.join(wd, f), "rb").read() for f in ("exportadas.json", "exportadas.txt") if os.path.isfile(os.path.join(wd, f))}

    def deliver(self):
        self.v.accept()
        self.assertEqual(self.v.page, "done")
        self.assertTrue(wait(lambda: not self.v._exporting, 120), self.v.export_note)
        pump()

    def test_choose_and_change(self):
        v, m = self.v, self.m
        marks = [(p.keep, p.fav) for p in m.photos]
        self.assertFalse(m._ev_page.isVisible())
        self.assertEqual((len(v.pics), v.seg_n.value()), (24, "24"))
        k = v.pick.sel[5]
        v.pics[k].clicked.emit()
        self.assertEqual(v.cur, k)
        self.assertTrue(0 < len(v.alts) <= 6)
        new = next(iter(v.alts))
        v.alts[new].clicked.emit()
        self.assertIn(new, v.pics)
        self.assertNotIn(k, v.pics)
        self.assertEqual(len(v.pics), 24)
        v.undo()
        self.assertIn(k, v.pick.sel)
        v.seg_n.b["20"].click()
        self.assertEqual(len(v.pics), 20)
        self.assertEqual(marks, [(p.keep, p.fav) for p in m.photos])
        sel = list(v.pick.sel)
        self.EPK.close_pick(m)
        self.EPK.open_pick(m, adelanto=True)
        self.assertTrue(wait(lambda: v.page == "grid"))
        self.assertEqual(v.pick.sel, sel)                               # sigue donde estaba

    def test_folder_does_not_count_as_delivered(self):
        v, m = self.v, self.m
        before = self.snapshot()
        self.small()
        self.assertEqual(v.b_ok.text(), "Editar y guardar en la carpeta")
        self.deliver()
        base = os.path.join(m.out_dir(), AD.DIR)
        want = sorted(self.photo(k).name + ".jpg" for k in v.done_item["keys"])
        self.assertEqual(sorted(os.listdir(base)), want, v.export_note)
        self.assertEqual(self.snapshot(), before)                       # la sesión no se entera
        self.assertFalse(os.path.isdir(os.path.join(m.out_dir(), "Entrega")))
        self.assertTrue(all(os.path.isfile(p.path) for p in m.photos))
        self.assertEqual(P.load(v.wd)["deliveries"], [])
        old = v.pick.sel[0]                                             # se cambia una y se repite: la que sobra se retira
        v.go("grid")
        v.choose(old)
        v.put(next(iter(v.alts)))
        v.go("accept")
        self.deliver()
        gone = self.photo(old).name + ".jpg"
        self.assertNotIn(gone, os.listdir(base))
        self.assertTrue(any(gone in fs for _d, _s, fs in os.walk(os.path.join(m.out_dir(), "Retiradas"))))

    def photo(self, k):
        return next(p for p in self.m.photos if os.path.basename(p.path) == k)

    def test_link_with_mark(self):
        import module_share_ui as MSU
        from tests.fake_drive import FakeDrive
        v, d = self.v, FakeDrive()
        self.small()
        with mock.patch.object(MSU, "_drive", lambda cfg: None):
            v.seg_way.b["link"].click()
            self.assertTrue(v.l_drive.isVisible())                      # sin Drive, se dice y no se edita nada
            v.accept()
            self.assertEqual(v.page, "accept")
        with mock.patch.object(MSU, "_drive", lambda cfg: d):
            v.c_mark.setChecked(True)
            v.e_mark.setText("")
            self.assertFalse(v.b_ok.isEnabled())
            v.e_mark.setText("Estudio Prueba")
            self.assertEqual((v.b_ok.text(), v.b_ok.isEnabled()), ("Editar y crear el enlace", True))
            self.deliver()
            self.assertTrue(v.url, v.export_note)
            self.assertTrue(v.b_copy.isVisible())
            self.assertIn(AD.MESSAGE, v.share_text())
            self.assertEqual(sum(1 for c in d.calls if c[0] == "upload"), 3)
            url = v.url
            v.go("accept")
            self.assertIsNotNone(AD.link_now(self.m.cfg_dir, v.out))
            self.deliver()
            self.assertEqual(v.url, url)                                # el mismo enlace, al día
        import collab.transport.events as CTE
        from collab.transport import drive as LD
        links = LD.Links.for_cfg(self.m.cfg_dir)
        self.addCleanup(links.close)
        self.assertIsNone(links.find("events", CTE.ref_of(v.out)))      # el de la entrega final ni se toca

    def test_permits_are_said(self):
        v = self.v
        k = v.pick.sel[0]
        v.ck = AD.Check(asking={k: ["Nora"]}, sure={k})
        v.go("accept")
        self.assertTrue(v.b_other.isVisible())
        v.b_other.click()
        self.assertNotIn(k, v.pick.sel)
        v.ck = AD.Check(errors=["No se puede leer un proyecto"])
        v.opts["way"] = "link"
        v.go("accept")
        self.assertFalse(v.seg_way.b["link"].isEnabled())
        self.assertEqual(v.b_ok.text(), "Editar y guardar en la carpeta")

    def test_a_big_photo_leaves_at_the_size_you_ask(self):
        from PIL import Image
        v = self.v
        self.small()
        p = self.photo(v.pick.sel[0])
        with Image.open(p.path) as im:
            im.convert("RGB").resize((3000, 2000)).save(p.path, quality=90)
        dst = os.path.join(self.m.out_dir(), AD.DIR, p.name + ".jpg")
        for size, px in ((AD.MOBILE, 2048), (AD.FULL, 3000)):
            v.go("accept")
            v.seg_size.b[size].click()
            self.deliver()
            with Image.open(dst) as im:
                self.assertEqual(max(im.size), px)


# las pruebas heredadas son de «Entrégame»: aquí solo las propias
for _n in [n for n in dir(PickWindow) if n.startswith("test")]:
    if _n not in Window.__dict__:
        setattr(Window, _n, None)
del PickWindow

if __name__ == "__main__":
    unittest.main()
