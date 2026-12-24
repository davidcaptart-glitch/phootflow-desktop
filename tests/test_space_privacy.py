"""Un «no» puesto en un espacio frena todo camino de compartir y sale en el aviso de «Quitarla de los enlaces». La regla
común (`module_share.plan`) abre LIBRARY con lo que saben los espacios (`Catalog.for_sharing`); un espacio que no se
puede leer no se da por permitido. Fotos sintéticas y Drive simulado: nada sale del equipo."""
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401

from PIL import Image  # noqa: E402

from collab.transport import module_share as MS  # noqa: E402
from library import adapters as A  # noqa: E402
from tests.test_celebration import fake_session  # noqa: E402


def _photo(path, tone=0):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    Image.new("RGB", (640, 480), (40 + tone, 120, 200)).save(path)
    return path


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.cfg = os.path.join(self.tmp, "cfg")
        os.makedirs(self.cfg)

    def tearDown(self):
        shutil.rmtree(self.tmp, True)

    def plan(self, paths, own=""):
        return MS.plan(self.cfg, [MS.Item(p, os.path.basename(p), source=p) for p in paths], own=own)

    def assertBlocked(self, p, plan, why=""):
        names = [it.name for it in plan["blocked"]]
        self.assertIn(os.path.basename(p), names)
        if why:
            reason = dict(plan["out"])[os.path.basename(p)]
            self.assertIn(why, reason)

    def assertFree(self, p, plan):
        self.assertIn(os.path.basename(p), [it.name for it in plan["ok"]])


class TodosLosEspacios(unittest.TestCase):
    def test_cada_espacio_registrado_dice_quien_sale_o_que_no_guarda_personas(self):
        import workspaces.registry as R
        R.load_builtin()
        ids = {w.id for w in R.all_workspaces()}
        self.assertTrue(ids)
        missing = ids - set(A.PRIVACY_OF) - set(A.NO_PEOPLE)
        self.assertEqual(missing, set(), "un espacio nuevo: dale su adaptador de privacidad (library.adapters."
                                         "SpacePrivacy) o di en NO_PEOPLE por qué no guarda personas")
        self.assertEqual(set(A.PRIVACY_OF) & set(A.NO_PEOPLE), set())
        for ws, cls in A.PRIVACY_OF.items():          # todos entran en la regla común
            self.assertIn(cls, A.ADAPTERS, ws)
            self.assertIn(cls, [type(a) for a in A.sharing_adapters("x")], ws)
        for ws, cls in A.PRIVACY_OF.items():          # y el espacio que comparte no se mira dos veces
            if ws != "sports":
                self.assertNotIn(cls, [type(a) for a in A.sharing_adapters("x", own=ws)], ws)


class Sports(Base):
    def test_un_no_de_un_deportista_frena_compartir(self):
        from sports import model as SM, store as SS, assign as SA
        from workspaces import photo_sessions as PS
        club = SM.new_club("CD Prueba", sports=["futbol"])
        team = SM.add(club, "teams", name="Infantil", season=club["current"], sport="futbol")
        kid = SM.add(club, "athletes", name="Pablo", teams=[team["id"]],
                     consent={"image": "no", "publish": "no", "faces": "no", "ai": "no", "by": "su madre"})
        folder = os.path.join(self.tmp, "Partido")
        a, b = _photo(os.path.join(folder, "001.jpg")), _photo(os.path.join(folder, "002.jpg"), 30)
        ev = SM.add(club, "events", name="Jornada 1", season=club["current"], teams=[team["id"]],
                    sessions=[PS.clean({"folder": folder})])
        SS.STORE.save(self.cfg, club)
        d = SA.load(PS.out_dir(ev["sessions"][0]), club=club["id"], event=ev["id"])
        SA.set_manual(d, "001.jpg", "athlete", kid["id"])
        SA.save(PS.out_dir(ev["sessions"][0]), d)
        p = self.plan([a, b])
        self.assertBlocked(a, p, "Pablo")
        self.assertFree(b, p)
        self.assertEqual(p["errors"], [])


class Celebration(Base):
    def setUp(self):
        super().setUp()
        import celebration.model as CM
        import celebration.store as CS
        self.CM, self.CS = CM, CS
        d = self.doc = CM.new_project("Boda", "boda", "2027-06-12")
        self.cer = CM.add(d, "moments", name="Ceremonia", kind="ceremonia", start="12:30", end="13:15")
        CM.add(d, "moments", name="Cóctel", kind="coctel", start="14:00")
        self.folder = fake_session(self.tmp, "A", [("C1.jpg", "2027-06-12T12:40:00", "SONY", "X"),
                                                   ("C2.jpg", "2027-06-12T12:50:00", "SONY", "X"),
                                                   ("K1.jpg", "2027-06-12T14:30:00", "SONY", "X")])
        self.c1, self.c2, self.k1 = (_photo(os.path.join(self.folder, n), i * 20)
                                     for i, n in enumerate(("C1.jpg", "C2.jpg", "K1.jpg")))
        CM.link_source(d, self.folder)
        self.key = {os.path.basename(x): f"{d['sources'][0]['id']}/{os.path.basename(x)}"
                    for x in (self.c1, self.c2, self.k1)}

    def say_no(self, shows_in=()):
        p = self.CM.add(self.doc, "participants", name="Tía Carmen")
        p["consent"].update(image="no")
        self.cer["people"].append(p["id"])
        import celebration.delivery as CD
        CD.answer(self.doc, [self.key["C1.jpg"]], p["id"], True)
        CD.answer(self.doc, [self.key[n] for n in shows_in], p["id"], True)
        self.CS.STORE.save(self.cfg, self.doc)
        return p

    def test_quien_sale_con_un_no_no_sale_y_lo_que_no_se_sabe_tampoco(self):
        import celebration.delivery as CD
        p = self.say_no()
        CD.answer(self.doc, [self.key["C2.jpg"]], p["id"], False)       # dicho: no sale en C2
        self.CS.STORE.save(self.cfg, self.doc)
        plan = self.plan([self.c1, self.c2, self.k1])
        self.assertBlocked(self.c1, plan, "Tía Carmen")
        self.assertFree(self.c2, plan)
        self.assertFree(self.k1, plan)                                   # en el cóctel no está
        CD.answer(self.doc, [self.key["C2.jpg"]], p["id"], None)         # olvidado: no se sabe si sale
        self.CS.STORE.save(self.cfg, self.doc)
        self.assertBlocked(self.c2, self.plan([self.c2]), "no se ha dicho si sale")

    def test_su_galeria_aplica_sus_reglas_sin_mirarlo_dos_veces(self):
        self.say_no()
        self.assertFree(self.c2, self.plan([self.c2], own="celebration"))  # «por revisar»: lo decide su galería

    def test_un_proyecto_que_no_se_lee_no_se_da_por_permitido(self):
        self.CS.STORE.save(self.cfg, self.doc)
        path = os.path.join(self.CS.STORE.root(self.cfg), "proyectos", self.doc["id"], self.CS.STORE.project_file)
        with open(path, "w", encoding="utf-8") as f:
            f.write("{ roto")
        plan = self.plan([self.k1])
        self.assertEqual(plan["ok"], [])
        self.assertEqual(plan["blocked"], [])                    # un archivo dañado no saca nada de lo compartido
        self.assertIn("CELEBRATION", " ".join(plan["errors"]))
        self.assertIn("no se comparte", dict(plan["out"])["K1.jpg"])

    def test_el_aviso_lo_encuentra_en_un_enlace_abierto(self):
        from collab import exposure as EX
        from tests.test_module_share import FakeDrive
        drive = FakeDrive()
        items = [MS.Item(p, os.path.basename(p), key=os.path.basename(p), source=p) for p in (self.c1, self.k1)]
        MS.publish(drive, self.cfg, "graphics", "album", "Álbum", items)
        self.assertEqual(EX.scan(self.cfg), [])
        self.say_no()
        found = EX.scan(self.cfg)
        self.assertEqual([x["name"].lower() for x in found], ["c1.jpg"])
        self.assertIn("Tía Carmen", found[0]["why"])
        res = EX.withdraw(drive, self.cfg, found)
        self.assertEqual((res["done"], res["failed"]), (1, []))
        self.assertEqual(EX.scan(self.cfg), [])

    def test_el_aviso_dice_una_vez_que_no_se_puede_leer(self):
        from PySide6.QtWidgets import QApplication, QWidget
        import exposure_ui as EXU
        from tests.test_module_share import FakeDrive
        app = QApplication.instance() or QApplication([])
        MS.publish(FakeDrive(), self.cfg, "graphics", "album", "Álbum",
                   [MS.Item(self.k1, "K1.jpg", key="k1", source=self.k1)])
        self.CS.STORE.save(self.cfg, self.doc)
        path = os.path.join(self.CS.STORE.root(self.cfg), "proyectos", self.doc["id"], self.CS.STORE.project_file)
        with open(path, "w", encoding="utf-8") as f:
            f.write("{ roto")
        asked = []
        EXU.ask, EXU.sync = (lambda t, x, b: (asked.append((t, x)), 0)[1]), True
        host = QWidget()
        try:
            w = EXU.Watch(host, self.cfg)
            w.check()
            w.check()
            self.assertEqual([t for t, _x in asked], [EXU.TITLE_UNREAD])
            self.assertIn("CELEBRATION", asked[0][1])
        finally:
            EXU.ask, EXU.sync = None, False
            host.deleteLater()
            app.processEvents()


class Nightlife(Base):
    def test_retiradas_y_menores_sin_firma(self):
        import nightlife.model as NM
        import nightlife.store as NS
        folder = os.path.join(self.tmp, "Noche")
        a, b, c = (_photo(os.path.join(folder, n), i * 20) for i, n in enumerate(("a.jpg", "b.jpg", "c.jpg")))
        doc = NM.new_event("Fiesta", date="2027-01-10")
        s = NM.link_session(doc, folder)
        doc["withdrawn"][f"{s['id']}/a.jpg"] = {"at": 1, "who": "Luis", "id": "w1"}
        doc["privacy"]["minors"] = True
        doc["minor_photos"][f"{s['id']}/b.jpg"] = ""
        doc["minor_photos"][f"{s['id']}/c.jpg"] = "su padre"
        NS.STORE.save(self.cfg, doc)
        p = self.plan([a, b, c])
        self.assertBlocked(a, p, "pidió que se quitaran")
        self.assertBlocked(b, p, "menor")
        self.assertFree(c, p)


class Portrait(Base):
    def test_una_sesion_sensible_solo_sale_desde_portrait(self):
        import portrait.model as RM
        import portrait.store as RS
        folder = os.path.join(self.tmp, "Boudoir")
        a = _photo(os.path.join(folder, "r1.jpg"))
        doc = RM.new_project("Sesión")
        RM.link_session(doc, folder)
        RS.STORE.save(self.cfg, doc)
        self.assertFree(a, self.plan([a]))
        doc["privacy"]["sensitive"] = True
        RS.STORE.save(self.cfg, doc)
        self.assertBlocked(a, self.plan([a]), "sesión sensible")
        self.assertFree(a, self.plan([a], own="portrait"))


if __name__ == "__main__":
    unittest.main()
