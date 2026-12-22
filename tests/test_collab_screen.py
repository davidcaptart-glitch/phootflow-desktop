"""Colaboración en el Shell (Colab3 A, D-256): «Te toca», «Esperas a otros», por trabajo, buscar y recordatorio.
Sin red: datos escritos en un `colab.db` de prueba (lo que llegaría de Drive, como propuesta sin verificar)."""
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401
from PySide6.QtWidgets import QApplication, QPushButton  # noqa: E402

import collab_overview as CO  # noqa: E402

APP = QApplication.instance() or QApplication([])


def seed(cfg, tmp):
    """Una galería con dos fotos elegidas y una nota; una revisión con una aprobación de Drive sin verificar y otra
    en la que falta un aprobador."""
    from collab import inbox as IB
    from collab import review as RV
    from collab.transport import drive as LD
    photos = []
    for n in range(3):
        p = os.path.join(tmp, f"DSC{n}.jpg")
        with open(p, "wb") as f:
            f.write(b"x" * (10 + n))
        photos.append(p)
    rv = RV.Reviews.for_cfg(cfg)
    try:
        links = LD.Links(rv.st)
        rec = links.record("flow", "gal1", "gallery", "Galería Laura y Pablo", "F1",
                           "https://drive.google.com/drive/folders/F1", "commenter", "medium")
        ib = IB.Inbox(rv.st)
        for i, p in enumerate(photos[:2]):
            ib.propose("flow", f"f{i}", f"c{i}", "Esta me encanta", link_id="gal1", path=p, author="Laura")
        ib.propose("flow", "f9", "c9", "Qué bonito día", link_id="gal1", path=photos[2], author="Ana")
        r1 = rv.create("Álbum · revisión", [{"key": "p12", "path": photos[0], "title": "pág. 12"}],
                       approvers=["Pablo"], origin="flow")
        rv.submit(r1["id"])
        links.record("flow", "rev1", "review", "Álbum · revisión", "F2", "https://drive.google.com/y", "commenter",
                     "medium")
        with rv.st.tx() as db:
            db.execute("update review_request set link_id = 'rev1' where id = ?", (r1["id"],))
        ib.propose("flow", "p12f", "c12", "Aprobado", link_id="rev1", path=photos[0], author="Pablo")
        r2 = rv.create("Cartel Jornada 5", [{"key": "c", "path": photos[1], "title": "Cartel"}],
                       approvers=["Comunicación", "Dirección"], origin="graphics")
        rv.submit(r2["id"])
        rv.decide(r2["id"], "c", "Dirección", "changes", note="El escudo más arriba")
        r3 = rv.create("Álbum v4", [{"key": "a", "path": photos[2], "title": "Álbum"}],
                       approvers=["Laura", "Pablo"], mode="all", origin="flow")
        rv.submit(r3["id"])
        rv.decide(r3["id"], "a", "Laura", "approved")
    finally:
        rv.close()
    return rec


class OverviewTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.cfg = os.path.join(self.tmp, "cfg")
        os.makedirs(self.cfg)

    def tearDown(self):
        shutil.rmtree(self.tmp, True)

    def test_without_db_nothing_is_created(self):
        self.assertEqual(CO.overview(self.cfg)["mine"], [])
        self.assertFalse(os.path.exists(os.path.join(self.cfg, "colaboracion", "colab.db")))

    def test_mine_and_theirs(self):
        seed(self.cfg, self.tmp)
        o = CO.overview(self.cfg)
        titles = {c.title for c in o["mine"]}
        self.assertIn("Eligió 2 fotos", titles)                       # agrupado por persona y sugerencia
        self.assertIn("Un comentario sin decidir", titles)
        drive = next(c for c in o["mine"] if c.action == "¿Es una aprobación?")
        self.assertTrue(drive.unverified)                              # de Drive: nunca se da por aprobado solo
        self.assertEqual(drive.who, "Pablo")
        self.assertTrue(any(c.title.startswith("Pide cambios") for c in o["mine"]))
        wait = next(c for c in o["theirs"] if c.title == "Aprobar «Álbum v4»")
        self.assertEqual(wait.context, "Le falta a Pablo")
        self.assertFalse(any("Cartel" in c.title for c in o["theirs"]))  # con cambios pedidos, te toca a ti
        self.assertEqual(wait.action, "Copiar recordatorio")
        self.assertEqual(dict(o["groups"])["Galería Laura y Pablo"], 2)
        self.assertEqual(o["links"], 2)

    def test_reminder_is_plain_text_with_the_link(self):
        rec = seed(self.cfg, self.tmp)
        c = CO.Card(id="x", side="theirs", who="Pablo", title="Aprobar la v4 del álbum", context="", group="Álbum",
                    link_url=rec["url"])
        t = CO.reminder(c)
        self.assertTrue(t.startswith("Hola, Pablo: te recuerdo que queda pendiente aprobar la v4 del álbum"))
        self.assertIn(rec["url"], t)


class ScreenTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.cfg = os.path.join(self.tmp, "cfg")
        os.makedirs(self.cfg)

    def tearDown(self):
        shutil.rmtree(self.tmp, True)

    def test_empty_says_what_to_do(self):
        import collab_screen as CS
        s = CS.CollabScreen(self.cfg)
        self.assertIn("Aún no compartes nada", s.empty.text())

    def test_cards_search_group_and_reminder(self):
        import collab_screen as CS
        seed(self.cfg, self.tmp)
        s = CS.CollabScreen(self.cfg)
        self.assertEqual(s.col["mine"][0].text(), str(len(s.data["mine"])))
        s.search.setText("cartel")
        self.assertTrue(all("Cartel" in c.context or "Cartel" in c.title or "Cartel" in c.group
                            for c in s.visible_cards("mine") + s.visible_cards("theirs")))
        s.search.setText("")
        s.set_group("Galería Laura y Pablo")
        self.assertTrue(s.visible_cards("mine"))
        self.assertTrue(all(c.group == "Galería Laura y Pablo" for c in s.visible_cards("mine")))
        s.set_group("Galería Laura y Pablo")                           # otra vez = todos
        wait = s.visible_cards("theirs")[0]
        s.act(wait)
        self.assertEqual(QApplication.clipboard().text(), s.copied)    # se copia; no se envía nada
        self.assertIn("PhootFlow no envía nada", s.sub.text())

    def test_clients_from_library_and_without_client(self):
        import collab_clients as CC
        import collab_screen as CS
        seed(self.cfg, self.tmp)
        o = CO.overview(self.cfg)
        self.assertEqual(o["clients"], [])                             # sin LIBRARY: nada se deduce
        self.assertEqual(o["no_client"], len(o["mine"]) + len(o["theirs"]))
        cat = CC.open_catalog(self.cfg, create=True)
        try:
            boda = cat.create_entity("client", "Laura y Pablo")
            proj = cat.create_entity("project", "Boda en Sevilla")
            cat.relate(boda["ref"], "owns", proj["ref"])
            a = cat.add_asset(os.path.join(self.tmp, "DSC2.jpg"))
            cat.relate(a["ref"], "belongs_to", proj["ref"])               # foto → proyecto → cliente
            b = cat.add_asset(os.path.join(self.tmp, "DSC1.jpg"))
            cat.suggest(b["ref"], "belongs_to", boda["ref"], "folder", 0.9)  # sugerida: no cuenta
        finally:
            cat.close()
        o = CO.overview(self.cfg)
        self.assertEqual([(n, k > 0) for _r, n, k in o["clients"]], [("Laura y Pablo", True)])
        v4 = next(c for c in o["theirs"] if "Álbum v4" in c.title)
        self.assertEqual(v4.client_name, "Laura y Pablo")
        cartel = next(c for c in o["mine"] if c.group == "Cartel Jornada 5")
        self.assertEqual(cartel.client, "")                           # la sugerida no lo hace suyo
        s = CS.CollabScreen(self.cfg)
        s._ask_name = lambda: "CD Ribera"
        s.set_client(CS.NO_CLIENT)
        self.assertTrue(all(not c.client for c in s.visible_cards("mine")))
        card = next(c for c in s.visible_cards("mine") if c.group == "Cartel Jornada 5")
        s.set_card_client(card, "", "CD Ribera")                       # desde «Sin cliente», a mano
        names = [n for _r, n, _k in s.data["clients"]]
        self.assertIn("CD Ribera", names)
        ribera = next(r for r, n, _k in s.data["clients"] if n == "CD Ribera")
        s.set_client(ribera)
        self.assertTrue(any(c.group == "Cartel Jornada 5" for c in s.visible_cards("mine")))

    def test_panel_see_all_opens_the_screen(self):
        import collab_ui as CU
        p = CU.CollabPanel(self.cfg)
        got = []
        p.see_all.connect(lambda: got.append(1))
        b = next(b for b in p.findChildren(QPushButton) if b.text() == "Ver todo ›")
        b.click()
        self.assertEqual(got, [1])


if __name__ == "__main__":
    unittest.main()
