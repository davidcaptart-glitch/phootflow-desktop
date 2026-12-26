"""Historial por acciones en Events: las marcas de las fotos (conservar, motivo, favorita) se apuntan cada vez que
se guarda la revisión (`engine.save_review`), con nombre («Descartar «a.jpg»») o el de la acción del registro, y se
vuelve atrás con el historial también tras reabrir (Events no tiene Ctrl+Z propio)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tests._history_env import AB, HL, _Base  # noqa: E402,F401

import engine as E  # noqa: E402
import events_actions as EA  # noqa: E402


class _Main:
    """Lo que el historial usa de la ventana de Events: las fotos, la carpeta y guardar la revisión."""

    def __init__(self, root):
        self.out = os.path.join(root, "Sesion", "Editadas")
        os.makedirs(os.path.join(root, "Sesion"), exist_ok=True)      # sin carpeta de la sesión no se guarda (E.need_session)
        self.photos = [E.Photo(os.path.join(root, "Sesion", n), thumb=b"x") for n in ("a.jpg", "b.jpg", "c.jpg")]
        self.cur = self.photos[0]

    def out_dir(self):
        return self.out

    def save_review(self):
        E.save_review(self.photos, os.path.join(self.out, ".phootflow"))


class Events(_Base):
    env = "events"

    def setUp(self):
        super().setUp()
        self.m = _Main(self.tmp.name)
        self.saved = {"h": dict(AB._HANDLERS), "y": dict(AB._HISTORY)}    # la ventana real de Events no está aquí
        m = self.m

        def fav():
            m.cur.fav = not m.cur.fav
            m.save_review()
        AB.bind("events", {"events.photo.fav": fav}, history=EA.RecipeHistory(m))

    def tearDown(self):
        AB._HANDLERS.clear()
        AB._HANDLERS.update(self.saved["h"])
        AB._HISTORY.clear()
        AB._HISTORY.update(self.saved["y"])
        super().tearDown()

    def marks(self):
        return [(p.keep, p.reason, p.fav) for p in self.m.photos]

    def test_marks_named_and_undo_after_reopen(self):
        m = self.m
        m.save_review()                                               # revisión guardada sin cambios
        start = self.marks()
        m.photos[1].keep, m.photos[1].reason = False, "Descartada a mano"   # tecla X de la ventana
        m.save_review()
        self.assertEqual(self.labels(), ["Abrir", "Descartar «b.jpg»"])
        self.assertTrue(AB.run("events.photo.fav"))                   # una acción del registro: dice qué foto
        self.assertTrue(self.labels()[-1].startswith("Marcar como favorita «"), self.labels()[-1])
        for p in m.photos[1:]:                                        # dos a la vez
            p.keep, p.reason = True, ""
        m.photos[1].keep = True
        m.photos[2].keep, m.photos[2].reason = False, "Movida"
        m.save_review()
        self.assertEqual(self.labels()[-1], "Cambiar las marcas")
        after = self.marks()
        self.reopen()                                                 # otro día: el historial sigue
        self.assertTrue(HL.undo("events"))
        self.assertTrue(HL.undo("events"))
        self.assertEqual(self.marks()[1][0], False)
        self.assertEqual(self.marks()[0][2], False)
        self.assertTrue(HL.undo("events"))
        self.assertEqual(self.marks(), start)
        self.assertEqual(E.load_review(m.photos, os.path.join(m.out, ".phootflow")) >= 0, True)
        self.assertEqual(self.marks(), start)                          # y la revisión del disco también
        for _ in range(3):
            HL.redo("events")
        self.assertEqual(self.marks(), after)

    def test_first_change_keeps_what_was_on_disk(self):
        """La primera vez que se ve la sesión, el «antes» es la revisión del disco, no lo que ya cambió."""
        m = self.m
        HL.uninstall()
        m.save_review()                                               # guardada sin el historial puesto
        HL.install(self.st, background=False)
        m.photos[0].fav = True
        m.save_review()
        self.assertEqual(self.labels(), ["Abrir", "Marcar como favorita «a.jpg»"])


if __name__ == "__main__":
    unittest.main()
