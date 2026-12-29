"""Elegir el entorno gratuito desde el selector (entorno_gratuito + su enganche)."""
import os
import time
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import derechos as D
import entitlements as EN
import entorno_gratuito as EG
import entorno_gratuito_ui as EGU


def ent(gratuito=None, puede=None, desde=None, quedarse=False, pagado=None):
    der = {k: None for k, _, _ in D.GRANTS if pagado and k == "environment.graphics.access"} if pagado else {}
    uso = D.uso({"derechos": der}, {"gratuito": gratuito, "turnos": {"actual": gratuito, "puede": puede or {},
                                                                      "desde": desde, "quedarse": quedarse,
                                                                      "dias": 30}})
    return EN.Entitlements(der, {}, uso)


class Decidir(unittest.TestCase):
    def test_sin_regla_solo_se_ve(self):
        self.assertEqual(EG.decide(None, "PF-CRV").kind, EG.VIEW)
        self.assertEqual(EG.decide(EN.Entitlements(None), "PF-CRV").kind, EG.VIEW)

    def test_el_de_ahora(self):
        self.assertEqual(EG.decide(ent("PF-PHO"), "PF-PHO").kind, EG.VIEW)

    def test_3d_no_sale_pagado_para_cualquiera(self):
        """Sus módulos no tienen derecho en el catálogo: con la regla, 3D Design también se elige y gasta turno."""
        self.assertFalse(EG.paid(ent("PF-PHO"), "PF-3D"))
        self.assertEqual(EG.decide(ent("PF-PHO", {"PF-3D": None}), "PF-3D").kind, EG.ASK)
        todo = D.uso({"derechos": {}, "productos": {"PF-ALL": {}}}, {"gratuito": None, "turnos": None})
        todo["tiene"] = list(D.ENTORNOS_APP)                      # lo que manda el servidor a quien lo tiene todo
        self.assertTrue(EG.paid(EN.Entitlements({}, {}, todo), "PF-3D"))

    def test_el_primero(self):
        c = EG.decide(ent(None), "PF-PHO")
        self.assertEqual((c.kind, c.keep), (EG.ASK, False))
        self.assertIn("Photography", c.text)

    def test_cambiar(self):
        c = EG.decide(ent("PF-PHO", {"PF-CRV": None}), "PF-CRV")
        self.assertEqual(c.kind, EG.ASK)
        self.assertIn("30 días", c.text)

    def test_pronto(self):
        t = time.time() + 5 * 86400
        c = EG.decide(ent("PF-PHO", {"PF-CRV": "pronto"}, desde=t), "PF-CRV")
        self.assertEqual(c.kind, EG.NO)
        self.assertIn(time.strftime("%d/%m/%Y", time.localtime(t)), c.text)

    def test_probado_es_quedarse(self):
        c = EG.decide(ent("PF-CRV", {"PF-PHO": "probado"}), "PF-PHO")
        self.assertEqual((c.kind, c.keep), (EG.ASK, True))

    def test_fijo(self):
        self.assertEqual(EG.decide(ent("PF-PHO", {"PF-CRV": "fijo"}), "PF-CRV").kind, EG.NO)


class Enganche(unittest.TestCase):
    def setUp(self):
        from PySide6.QtWidgets import QApplication
        self.app = QApplication.instance() or QApplication([])
        self.dicho, self.pedido, self.hecho, self.releido = [], [], [], []

        class Shell:
            pass
        self.shell = Shell()
        self.shell.refresh_rights = lambda: self.releido.append(1)
        self.si = True
        EGU._ask = lambda s, t: (self.dicho.append(t), self.si)[1]
        EGU._info = lambda s, t: self.dicho.append(t)
        EGU._choose = lambda c, k: self.pedido.append((c, k)) or "ok"

    def con(self, e):
        self.shell._entitlements = lambda: e

    def test_sin_regla_no_hace_nada(self):
        self.con(None)
        self.assertFalse(EGU.pick(self.shell, "PF-CRV", lambda: self.hecho.append(1), wait=True))
        self.assertEqual((self.dicho, self.pedido), ([], []))

    def test_cambia_con_el_si(self):
        self.con(ent("PF-PHO", {"PF-CRV": None}))
        self.assertTrue(EGU.pick(self.shell, "PF-CRV", lambda: self.hecho.append(1), wait=True))
        self.app.processEvents()
        self.assertEqual((self.pedido, self.releido, self.hecho), ([("PF-CRV", False)], [1], [1]))

    def test_con_el_no_nada(self):
        self.si = False
        self.con(ent("PF-PHO", {"PF-CRV": None}))
        self.assertTrue(EGU.pick(self.shell, "PF-CRV", lambda: self.hecho.append(1), wait=True))
        self.assertEqual((self.pedido, self.hecho), ([], []))

    def test_el_servidor_dice_no(self):
        def no(c, k):
            raise RuntimeError("Podrás cambiar a partir del 01/02/2027.")
        EGU._choose = no
        self.con(ent("PF-PHO", {"PF-CRV": None}))
        EGU.pick(self.shell, "PF-CRV", lambda: self.hecho.append(1), wait=True)
        self.app.processEvents()
        self.assertIn("01/02/2027", self.dicho[-1])
        self.assertEqual((self.hecho, self.releido), ([], []))


if __name__ == "__main__":
    unittest.main()
