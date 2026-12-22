"""«Proponer al cliente» (proposals_ui, Colab6, D-232). Drive simulado: nada se envía ni sale a la red."""
import os
import sys
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import QApplication  # noqa: E402

from collab import proposals as P  # noqa: E402
from collab import proposal_render as PR  # noqa: E402
from collab.transport import drive as LD  # noqa: E402
from library import catalog as C  # noqa: E402
import proposals_ui as U  # noqa: E402
from tests.test_proposals import Base, CommentDrive, fake_render  # noqa: E402

APP = QApplication.instance() or QApplication([])


class SimDrive(CommentDrive):
    def connected(self):
        return True


class SheetBase(Base):
    def setUp(self):
        super().setUp()
        self.drive = SimDrive()
        self.asked = []
        self.infos = []

    def sheet(self, confirm=True, catalog=None, props=None):
        sh = U.ProposeSheet(self.cfg, self.hist, self.fid, drive_factory=lambda: self.drive, catalog=catalog,
                            props=props or P.Proposals(self.cfg, self.hist, render=fake_render, catalog=catalog))
        sh.sync = True
        sh._confirm = lambda title, text, ok: (self.asked.append(text), confirm)[1]
        sh._ask = lambda title, text: True
        sh._info = self.infos.append
        sh.resize(1300, 700)
        self.addCleanup(sh.deleteLater)
        return sh

    def fill_people(self, sh):
        sh.people_rows = [{"name": "Ana", "email": "ana@example.com", "chooses": True},
                          {"name": "Luis", "email": "luis@example.com", "chooses": True}]
        sh._fill_people()
        sh.update_send()


class PrepareTest(SheetBase):
    def test_branches_labels_and_reasons(self):
        self.hist.undo(self.fid)                                            # deshacer y seguir: automática
        self.hist.record(self.fid, {"x": 9}, label="Otra")
        alt = next(b["id"] for b in self.hist.branches(self.fid) if b["auto"])
        sh = self.sheet()
        sh.show_prepare()
        self.assertEqual(sh.mode, "prepare")
        self.assertFalse(sh.branch_checks[alt].isEnabled())
        self.assertEqual(len(sh.picked), 3)                                  # tres con nombre, marcadas
        self.assertIn("persona", sh.reason())                                # falta a quién
        self.fill_people(sh)
        self.assertEqual(sh.reason(), "")
        self.assertTrue(sh.send_btn.isEnabled())
        self.assertEqual(sh.send_btn.text(), "Enviar a 2 personas")
        self.assertFalse(sh.two_choose.isHidden())                          # dos eligen: decides tú
        sh.label_edits[sh.picked[1]].setText("Propuesta 1")                 # dos iguales
        self.assertIn("igual", sh.why.text())
        self.assertFalse(sh.send_btn.isEnabled())
        sh.label_edits[sh.picked[1]].setText("Luz de tarde")
        self.assertTrue(sh.send_btn.isEnabled())
        sh.people_rows.append({"name": "Sara", "email": "", "chooses": False})
        sh._fill_people()
        sh.update_send()
        self.assertIn("Sara no tiene correo", sh.why.text())
        sh.remove_person(2)
        for b in sh.picked[1:]:
            sh.branch_checks[b].setChecked(False)
        self.assertIn("al menos 2", sh.why.text())
        sh._ask_text = lambda *a: "Alternativa con nombre"
        sh.name_branch(self.hist.branch(alt))
        self.assertTrue(sh.branch_checks[alt].isEnabled())

    def test_send_shows_who_and_what_then_publishes(self):
        sh = self.sheet(confirm=False)
        sh.show_prepare()
        self.fill_people(sh)
        self.assertFalse(sh.send())                                          # sin el clic de confirmar, nada
        self.assertFalse(os.path.isdir(P.default_dir(self.cfg)) and os.listdir(P.default_dir(self.cfg)))
        text = self.asked[0]
        for want in ("Ana <ana@example.com>", "Luis <luis@example.com>", "«Propuesta 1.jpg»", "Caduca: en 30 días"):
            self.assertIn(want, text)
        self.assertNotIn("Cálida", text)                                     # el nombre de la rama no sale
        sh = self.sheet(confirm=True)
        sh.show_prepare()
        self.fill_people(sh)
        sh.set_days(7)
        self.assertTrue(sh.send())
        self.assertEqual(sh.mode, "sent")
        p = sh.props().get(sh.rid)
        self.assertEqual(p["status"], "sent")
        self.assertEqual(len((p["drive"] or {}).get("people") or {}), 2)
        ln = LD.Links.for_cfg(self.cfg)
        rec = ln.all()[0]
        ln.close()
        self.assertAlmostEqual(rec["expires"] - sh.clock(), 7 * U.DAY, delta=60)
        again = U.ProposeSheet(self.cfg, self.hist, self.fid, props=sh.props())
        self.addCleanup(again.deleteLater)
        again.open()
        self.assertEqual((again.mode, again.rid), ("sent", sh.rid))       # abrir otra vez: la enviada

    def test_drive_not_connected(self):
        self.drive.connected = lambda: False
        sh = self.sheet()
        sh.show_prepare()
        self.fill_people(sh)
        self.assertFalse(sh.send())
        self.assertIn("Google Drive", self.infos[-1])
        self.assertEqual(self.asked, [])


class PrivacyTest(SheetBase):
    def test_unknown_and_blocked(self):
        cat = C.Catalog.for_cfg(self.cfg, with_adapters=False)
        self.addCleanup(cat.close)
        sh = self.sheet(catalog=cat)
        sh.show_prepare()
        self.fill_people(sh)
        self.assertEqual(sh.last_check["warnings"], [])                     # sin fotos: se sabe
        bad = os.path.join(self.tmp, "marta.jpg")
        fake_render({}, {}, {"x": 5}, bad)
        a = cat.add_asset(bad)
        no = cat.create_entity("person", "Marta", data={"consent_publish": "no"})
        cat.relate(a["ref"], "depicts", no["ref"])
        src = {sh.picked[0]: [bad], sh.picked[1]: [], sh.picked[2]: []}
        sh.sources = lambda: src
        sh.update_send()
        self.assertEqual(set(sh.last_check["blocked"]), {sh.picked[0]})
        self.assertIn("Quita las propuestas", sh.why.text())
        self.assertFalse(sh.send_btn.isEnabled())
        sh.branch_checks[sh.picked[0]].setChecked(False)                    # quitarla: ya se puede
        self.assertTrue(sh.send_btn.isEnabled())
        src2 = {b: None for b in sh.picked}
        sh.sources = lambda: src2
        sh.update_send()
        self.assertIn("no se ha podido saber", sh.last_check["warnings"][0])

    def test_photos_in(self):
        self.assertEqual(PR.photos_in({"module": "studio", "key": "studio:C:/f/a.jpg#0"}, {}), ["C:/f/a.jpg"])
        g = {"pages": [{"elements": [{"type": "image", "path": "a.jpg"}, {"type": "text"},
                                     {"type": "group", "children": [{"type": "image", "path": "b.jpg"}]}]}]}
        self.assertEqual(PR.photos_in({"module": "graphics"}, g), ["a.jpg", "b.jpg"])
        self.assertEqual(PR.photos_in({"module": "graphics"}, {"pages": [{"elements": []}]}), [])
        v = {"root": {"type": "group", "children": [{"type": "image", "href": "c.png"}]}}
        self.assertEqual(PR.photos_in({"module": "vector"}, v), ["c.png"])
        v["root"]["children"].append({"type": "image", "href": "data:image/png;base64,AAA"})
        self.assertIsNone(PR.photos_in({"module": "vector"}, v))            # incrustada: no se sabe
        self.assertIsNone(PR.photos_in({"module": "flow"}, {}))


class SentTest(SheetBase):
    def sent(self):
        sh = self.sheet()
        sh.show_prepare()
        self.fill_people(sh)
        self.assertTrue(sh.send())
        return sh

    def test_unconfirmed_then_confirm_and_choose(self):
        sh = self.sent()
        p = sh.props().get(sh.rid)
        f_ana = next(fid for fid, ref in p["files"].items()
                     if ref["person"] == "ana@example.com" and ref["branch"] == p["items"][0]["branch"])
        self.drive.say(f_ana, "Me quedo con esta")
        from collab.transport import proposal_drive as PD
        PD.collect(self.drive, sh.props(), sh.rid)
        sh.show_sent(sh.rid)
        self.assertIn("Ana ha respondido: falta que lo confirmes.", sh.sent_text.text())
        btns = sh.person_rows["ana@example.com"]["buttons"]
        self.assertEqual(btns[0].text(), "Confirmar")
        btns[0].click()
        self.assertEqual(sh.props().picks(sh.rid)["ana@example.com"]["label"], "Propuesta 1")
        self.assertNotIn("falta que lo confirmes", sh.sent_text.text())
        r = sh.mark_chosen(p["items"][0]["branch"])
        self.assertTrue(r["ok"])
        self.assertEqual(sh.cards[p["items"][0]["branch"]]["mark"].text(), "Elegida ✓")
        sh.cards[p["items"][1]["branch"]]["main"].click()
        self.assertTrue(self.hist.branch(p["items"][1]["branch"])["is_main"])

    def test_changed_branch_take_access_and_withdraw(self):
        sh = self.sent()
        p = sh.props().get(sh.rid)
        b = p["items"][2]["branch"]
        self.hist.checkout(self.fid, b)
        self.hist.record(self.fid, {"x": 42}, label="Después")
        sh.show_sent(sh.rid)
        self.assertFalse(sh.cards[b]["mark"].isEnabled())                    # cambió: no se marca
        self.assertTrue(sh.b_off.isEnabled())
        self.assertTrue(sh.take_access())
        q = sh.props().get(sh.rid)
        self.assertFalse(any(g.get("perm") for g in q["drive"]["people"].values()))
        self.assertEqual(sh.model["link_state"]["state"], "revoked")
        self.assertTrue(sh.withdraw())
        self.assertEqual(sh.props().get(q["id"])["status"], "withdrawn")
        self.assertEqual(sh.mode, "prepare")

    def test_take_access_offline_is_pending(self):
        sh = self.sent()

        def boom(*a, **k):
            raise OSError("sin red")
        self.drive.delete_permission = boom
        self.drive.permissions = boom
        sh.take_access()
        self.assertEqual(sh.model["link_state"]["state"], "pending")
        self.assertIn("se reintenta", self.infos[-1])


class ImagesTest(SheetBase):
    def test_images_fill_the_middle_and_open_big(self):
        sh = self.sheet()
        sh.show_prepare()
        sh.show()
        APP.processEvents()
        sh.fit_cards()
        th = sh._fit[0][0]
        self.assertGreater(th.width(), U.CARD_W)                             # con 3 llenan la zona central
        self.assertEqual(th.height(), th.width() * 2 // 3)
        self.assertEqual(sh.label_edits[sh.picked[0]].width(), th.width())
        for b in sh.picked[2:]:
            sh.branch_checks[b].setChecked(False)
        APP.processEvents()
        sh.fit_cards()
        self.assertGreater(sh._fit[0][0].width(), th.width())               # con 2, más grandes
        sh.show_big(sh._fit[0][0])
        self.assertTrue(sh.big.isVisible())
        self.assertEqual(sh.big.geometry(), sh.rect())
        self.fill_people(sh)
        self.assertTrue(sh.send())
        APP.processEvents()
        sh.fit_cards()
        self.assertGreater(sh._fit[0][0].width(), U.CARD_W)                 # también después de enviar

    def test_initials_readable(self):
        for c in U.COLORS:
            fg = U._fg(c)
            r, g, b = (int(c[i:i + 2], 16) for i in (1, 3, 5))
            lum = 0.299 * r + 0.587 * g + 0.114 * b
            self.assertEqual(fg, "#0B0E15" if lum > 140 else "#FFFFFF")
        self.assertEqual(U._fg("#4cc38a"), "#0B0E15")                       # verde: texto oscuro


class TextTest(unittest.TestCase):
    def test_chosen_text(self):
        self.assertEqual(U.chosen_text({"branch": None, "waiting": ["Ana"], "unconfirmed": [], "disagree": ""}),
                         "Falta que elija: Ana.")
        self.assertEqual(U.chosen_text({"branch": None, "waiting": ["Luis"], "unconfirmed": ["Luis"],
                                        "disagree": ""}), "Luis ha respondido: falta que lo confirmes.")
        self.assertIn("decides tú", U.chosen_text({"disagree": "Ana eligió la Propuesta 1 y Luis la Propuesta 3: "
                                                               "decides tú.", "unconfirmed": [], "waiting": []}))

    def test_clean_people(self):
        ok, bad = U.clean_people([{"name": "Ana", "email": "ana@example.com", "chooses": True}, {"name": "Sara"},
                                  {"name": "", "email": ""}, {"name": "Pepe", "email": "pepe"},
                                  {"name": "Ana 2", "email": "ANA@example.com"}])
        self.assertEqual([x["email"] for x in ok], ["ana@example.com"])
        self.assertEqual(len(bad), 3)


if __name__ == "__main__":
    unittest.main()
