"""SPORTS: ventana «Buscar fotos» (D-317) con imágenes sintéticas."""
import os
import sys
import unittest

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import tests._qt_env  # noqa: E402,F401
from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import sports.assign as SA  # noqa: E402
import sports.finder as F  # noqa: E402
import sports.model as SM  # noqa: E402
from sports.store import STORE  # noqa: E402
from tests.test_sports_classify import Base, RED  # noqa: E402

APP = QApplication.instance() or QApplication([])
SHOT = os.environ.get("PF_SHOT", "")
if SHOT:                                   # capturas con el estilo de la aplicación
    import theme
    APP.setStyleSheet(theme.QSS)


class Ventana(Base):
    def setUp(self):
        super().setUp()
        import sports.view as V
        self.cfg = os.path.join(self.dir, "cfg")
        STORE.save(self.cfg, self.doc)
        self.v = V.SportsView(self.cfg)
        self.v.qs = QSettings(os.path.join(self.dir, "s.ini"), QSettings.IniFormat)
        self.msgs = []
        self.v._info, self.v._ask = self.msgs.append, (lambda t: True)
        self.v.open_club(self.doc["id"])
        self.doc = self.v.doc
        self.ana = SM.item(self.doc, "athletes", self.ana["id"])        # el de la ventana, no la copia de la prueba
        names = [f"DSC{i:05d}.arw" for i in range(1, 7)]
        self.analysis([(n, [RED], i * 10) for i, n in enumerate(names)])
        d = SA.load(os.path.join(self.folder, "Editadas"), club=self.doc["id"], event=self.ev["id"])
        for i, n in enumerate(names):
            img = np.full((200, 300, 3), (40, 120, 40), np.uint8)
            cv2.rectangle(img, (120, 40), (180, 170), (46, 16, 200), -1)
            cv2.putText(img, "10", (128, 120), cv2.FONT_HERSHEY_SIMPLEX, 1, (255, 255, 255), 2)
            cv2.imwrite(os.path.join(self.work, n + ".thumb.jpg"), img)
            if i < 4:
                SA.set_manual(d, n, "athlete", self.ana["id"])
            else:
                SA.suggest(d, n, "athlete", self.ana["id"], "bib", 0.68, note="Dorsal 10")
        SA.save(os.path.join(self.folder, "Editadas"), d)
        self.v.resize(1500, 900)

    def tearDown(self):
        self.v.deleteLater()
        super().tearDown()

    def pick(self, name):
        f = self.v.finder
        for i in range(f.list.count()):
            if f.list.item(i).text().startswith(name):
                f.list.setCurrentRow(i)
                return
        raise AssertionError(name)

    def test_sin_fotos_un_solo_aviso_y_carpeta_perdida(self):
        v, f = self.v, self.v.finder
        v.show_section("finder")
        self.assertFalse(f.e_pick.isHidden())
        self.assertTrue(f.e_none.isHidden() and f.lost_card.isHidden())
        self.pick("Ana")
        self.assertTrue(f.empty.isHidden())
        SM.add(self.doc, "athletes", name="Bea Sin Fotos", teams=list(self.ana["teams"]))
        f.refresh()
        self.pick("Bea")
        self.assertTrue(f.e_pick.isHidden())
        self.assertFalse(f.empty.isHidden() or f.e_none.isHidden())
        self.assertTrue(f.folders.isHidden())
        # la carpeta del partido se ha movido
        s = self.ev_session()
        old, new = s["folder"], self.folder + " movida"
        os.rename(old, new)
        f.refresh()
        self.assertFalse(f.lost_card.isHidden())
        empty = os.path.join(self.dir, "vacia")
        os.makedirs(empty)
        self.assertFalse(f.relink(empty))                        # sin fotos: no se acepta
        self.assertIn("no hay fotos", self.msgs[-1])
        with open(os.path.join(new, "DSC00001.arw"), "wb") as fh:
            fh.write(b"x")
        self.assertTrue(f.relink(new))
        self.assertTrue(f.lost_card.isHidden())
        self.pick("Ana")
        self.assertEqual(len(f.hits), 6)

    def test_ver_en_events_las_que_faltan(self):
        opened = []
        self.v.open_session = opened.append
        f = self.v.finder
        self.v.show_section("finder")
        self.pick("Ana")
        f._copied = {"missing_hits": f.hits[:2]}
        f.done_row.show()
        f.b_see_missing.click()
        self.assertEqual([s["id"] for s in opened], [self.ev_session()["id"]])
        f.show_athlete("")
        self.assertTrue(f.done_row.isHidden())

    def ev_session(self):
        return SM.item(self.doc, "events", self.ev["id"])["sessions"][0]

    def test_buscar_confirmar_y_copiar(self):
        v = self.v
        v.show_section("finder")
        self.assertEqual(v.frame.current(), "finder")
        f = v.finder
        self.assertTrue(f.empty.isVisible() or not f.athlete)
        self.pick("Ana")
        self.assertEqual(len(f.hits), 6)
        self.assertIn("Por confirmar  2", f.chips["suggested"].text())
        self.assertFalse(f.b_copy.isEnabled())                  # consentimiento pendiente: no se copia
        self.assertIn("Sin permiso de imagen", f.ban_text.text())
        if SHOT:
            v.grab().save(os.path.join(SHOT, "buscar_1_sin_permiso.png"))
        # de una en una
        f.chips["suggested"].click()
        self.assertIs(f.stack.currentWidget(), f.review)
        self.assertIn("¿Es Ana?", f.r_q.text())
        self.assertIn("Dorsal 10", f.r_why_text.text())
        if SHOT:
            v.grab().save(os.path.join(SHOT, "buscar_2_por_confirmar.png"))
        f._answer("confirmed")
        f._undo()                                                # vuelve a «por confirmar»
        self.assertEqual(len(f._queue), 2)
        f._answer("confirmed")
        f._answer("rejected")
        self.assertIs(f.stack.currentWidget(), f.page)          # sin más: vuelve a sus fotos
        self.assertEqual(F.summary(f.hits)["confirmed"], 5)
        # permiso y copiar
        self.ana["consent"].update(image="si", publish="no")
        v._changed("Consentimiento")
        f.load_hits()
        self.assertTrue(f.b_copy.isEnabled())
        entrega = os.path.join(self.folder, "Editadas", "Entrega", "Color")
        os.makedirs(entrega)
        for n in ("DSC00001", "DSC00002", "DSC00003"):
            with open(os.path.join(entrega, n + ".jpg"), "wb") as fh:
                fh.write(b"jpg")
        dest = os.path.join(self.dir, "Familias")
        plan = f.copy_dialog(dest=dest, parts=("athlete", "event"), run=False)["plan"]
        self.assertEqual((len(plan["jobs"]), len(plan["missing"])), (3, 2))
        f.c_group.setCurrentIndex(f.c_group.findData("team"))
        if SHOT:
            dlg = __import__("sports.finder_ui", fromlist=["CopyDialog"]).CopyDialog(
                f, self.doc, self.ana, f.hits, dest, ("athlete", "event"))
            dlg.resize(620, 480)
            dlg.grab().save(os.path.join(SHOT, "buscar_3_copiar.png"))
            v.grab().save(os.path.join(SHOT, "buscar_4_por_equipo.png"))
        rep = f.copy_dialog(dest=dest, parts=("athlete",), run=True)
        self.assertEqual((rep["copied"], rep["missing"]), (3, 2))
        self.assertTrue(os.path.isfile(os.path.join(dest, "Ana", "DSC00001.jpg")))
        self.assertIn("Faltan 2", f.done_note.text())

    def test_categoria_y_carpetas(self):
        import sports.catalog as SCAT
        cat = next(iter(SCAT.categories()))
        SM.item(self.doc, "teams", self.inf["id"])["category"] = cat
        v = self.v
        v.show_section("finder")
        f = v.finder
        self.assertEqual(f.c_cat.count(), 2)
        f.c_cat.setCurrentIndex(1)
        self.assertEqual(f.list.count(), 2)                     # Ana y Bea, de esa categoría
        self.pick("Ana")
        self.assertIn(SCAT.categories()[cat], "".join(f.c_cat.itemText(i) for i in range(f.c_cat.count())))
        self.assertIn("Ana", f.folders_text.text())
        f.group_chips["category"].click()
        self.assertEqual(f.c_group.currentData(), "category")
        self.assertTrue(f.chips["all"].isChecked())             # los filtros no se desmarcan
        if SHOT:
            v.grab().save(os.path.join(SHOT, "buscar_6_categoria.png"))

    def test_rejilla_llena(self):
        """20 deportistas y 60 fotos sintéticas en 3 partidos (para ver la rejilla llena)."""
        d = self.doc
        names = ["Carla Soto", "Hugo Prieto", "Irene Paz", "Lucía Marín", "Noa Vidal", "Pablo Gil", "Sara León",
                 "Marco Ruiz", "Elena Sanz", "Diego Mora", "Alba Cruz", "Iker Vega", "Nerea Polo", "Raúl Ortiz",
                 "Vera Blanco", "Unai Lago", "Olga Rey", "Teo Díaz"]
        states = [("si", "si", ""), ("si", "no", "Elena Marín"), ("", "", ""), ("no", "no", ""),
                  ("si", "si", "")]
        for i, n in enumerate(names):
            a = SM.add(d, "athletes", name=n, number=str(i + 2), teams=[self.inf["id"]], minor=i % 3 == 1)
            img, pub, by = states[i % len(states)]
            a["consent"].update(image=img, publish=pub, by=by or (n.split()[0] if img == "si" else ""))
        lucia = next(a for a in d["athletes"] if a["name"] == "Lucía Marín")
        lucia["consent"].update(image="si", publish="no", by="Elena Marín")
        sessions = [self.ses]
        for k, rival in enumerate(("U.D. Llanos", "C.F. Montalbo")):
            folder = os.path.join(self.dir, f"Partido{k + 2}")
            os.makedirs(os.path.join(folder, "Editadas", ".phootflow"))
            e = SM.add(d, "events", teams=[self.inf["id"]], rival=rival, date=f"2026-10-{10 + k * 14:02d}")
            sessions.append(SM.link_session(d, e["id"], folder))
        rng = np.random.default_rng(3)
        for k, ses in enumerate(sessions):
            out = os.path.join(ses["folder"], "Editadas")
            work = os.path.join(out, ".phootflow")
            ev = next(e for e in d["events"] if any(x["id"] == ses["id"] for x in e["sessions"]))
            dd = SA.load(out, club=d["id"], event=ev["id"])
            for i in range(20):
                n = f"DSC{k * 100 + i + 200:05d}.arw"
                img = np.full((200, 300, 3), (40, 130 + int(rng.integers(0, 40)), 40), np.uint8)
                for j in range(int(rng.integers(1, 4))):
                    x = int(rng.integers(20, 240))
                    col = (46, 16, 200) if j == 0 else (180, 79, 31)
                    cv2.rectangle(img, (x, 50), (x + 45, 170), col, -1)
                    cv2.circle(img, (x + 22, 35), 15, (150, 180, 220), -1)
                    cv2.putText(img, "9" if j == 0 else str(j + 3), (x + 10, 120), cv2.FONT_HERSHEY_SIMPLEX, 0.9,
                                (255, 255, 255), 2)
                cv2.imwrite(os.path.join(work, n + ".thumb.jpg"), img)
                if i % 4 == 3:
                    SA.suggest(dd, n, "athlete", lucia["id"], "bib", 0.6 + i / 100, note="Dorsal 9")
                else:
                    SA.set_manual(dd, n, "athlete", lucia["id"])
            SA.save(out, dd)
        v = self.v
        v.resize(1500, 900)
        v.show_section("finder")
        f = v.finder
        f.refresh()
        self.assertEqual(f.list.count(), 20)
        self.pick("Lucía Marín")
        self.assertEqual(len(f.hits), 60)
        v.show()
        APP.processEvents()
        f.draw()
        APP.processEvents()
        self.assertEqual(f.page.horizontalScrollBar().isVisible(), False)
        if SHOT:
            v.grab().save(os.path.join(SHOT, "buscar_7_rejilla_llena.png"))
            f.chips["suggested"].click()
            APP.processEvents()
            f._fit_review()
            APP.processEvents()
            v.grab().save(os.path.join(SHOT, "buscar_8_por_confirmar.png"))
        v.hide()

    def test_todos_los_clubes_solo_lectura(self):
        other = SM.new_club("CF Otro", sports=["futbol"])
        t = SM.add(other, "teams", name="Alevín")
        SM.add(other, "athletes", name="Ana Otra", number="3", teams=[t["id"]])
        STORE.save(self.cfg, other)
        v = self.v
        v.show_section("finder")
        f = v.finder
        f.set_club("*")
        self.assertTrue(f.read_only)
        self.pick("Ana Otra")
        self.assertFalse(f.b_copy.isEnabled())
        self.assertFalse(f.chips["suggested"].isEnabled())
        self.assertIn("solo lectura", f.page.sub.text())
        before = STORE.load(self.cfg, other["id"])
        f.decide(None, "confirmed")                              # en solo lectura no hace nada
        self.assertEqual(STORE.load(self.cfg, other["id"])["modified"], before["modified"])
        f.set_club("")
        self.assertFalse(f.read_only)


if __name__ == "__main__":
    unittest.main()
