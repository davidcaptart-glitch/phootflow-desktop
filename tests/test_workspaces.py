"""H4: la puerta común de entornos y workspaces (workspaces.gate), sin depender de ningún workspace concreto."""
import os
import re
import sys
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import derechos as D  # noqa: E402
import entitlements as EN  # noqa: E402
import workspaces.gate as G  # noqa: E402
from workspaces import registry as R  # noqa: E402

ORDER = ("events", "studio", "edits", "graphics", "vector", "flow", "fashion")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def product_rights(*codes):
    cat = D.catalog_v1()
    out = {}
    for c in codes:
        for g in D.current_composition(cat, c)["derechos"]:
            out[g] = None
    return EN.Entitlements(out)


class TestEnvironments(unittest.TestCase):
    def test_legacy_token_opens_everything(self):
        ent = EN.Entitlements(None)
        for env in D.ENVIRONMENTS:
            self.assertTrue(G.env_access(env, ent).ok, env)
        self.assertEqual(G.allowed_envs(ORDER, ent), list(ORDER))

    def test_no_rights_closes_everything(self):
        ent = EN.Entitlements({})
        for env in D.ENVIRONMENTS:
            acc = G.env_access(env, ent)
            self.assertFalse(acc.ok)
            self.assertEqual(acc.missing, [D.env_grant(env)])
            self.assertIn(env.upper(), acc.message)
        self.assertIsNone(G.first_allowed(ORDER, ent))
        self.assertIsNone(G.next_allowed(ORDER, "events", ent))

    def test_photography(self):
        ent = product_rights("PF-PHO")
        self.assertEqual(G.allowed_envs(ORDER, ent), ["events", "studio", "edits"])
        acc = G.env_access("vector", ent)
        self.assertFalse(acc.ok)
        self.assertIn("PF-DES", acc.offer)
        self.assertIn("PF-ALL", acc.offer)
        self.assertNotIn("PF-PHO", acc.offer)
        self.assertIn("PHOOTFLOW DESIGN", acc.message)
        self.assertTrue(G.short_offer(acc).startswith("Incluido en "))

    def test_offer_uses_the_environment_names(self):
        self.assertEqual(G.offer_for("fashion"), "Viene con Style o Completo")
        self.assertEqual(G.offer_for("ws:dtf"), "Se añade a Graphic Design o Style; Completo lo trae")
        self.assertNotIn("Graphic Design", G.offer_for("edits", product_rights("PF-CRV")))   # no le ofrece lo que ya tiene
        self.assertNotIn("PHOOTFLOW", G.offer_for("vector"))
        self.assertIn("Photography", G.offer_for("ws:real-estate", product_rights("PF-PHO")))    # un espacio se añade

    def test_locked_text_speaks_of_environments(self):
        ent = product_rights("PF-PHO")
        t = G.locked_text("vector", G.env_access("vector", ent), ent)
        self.assertEqual(t, "VECTOR no está en tu licencia. Viene con Graphic Design, Style o Completo.")
        self.assertEqual(G.locked_text("events", G.env_access("events", ent), ent), "")

    def test_an_add_on_is_not_said_to_be_included(self):
        acc = G.target_access("ws:dtf", product_rights("PF-DES"))
        self.assertFalse(acc.ok)
        self.assertEqual(G.short_offer(acc),
                         "Se añade a PHOOTFLOW DESIGN o PHOOTFLOW FASHION SUITE; incluido en PHOOTFLOW COMPLETE")

    def test_design_starts_in_first_allowed(self):
        ent = product_rights("PF-DES")
        self.assertFalse(G.env_access("events", ent).ok)
        self.assertEqual(G.first_allowed(ORDER, ent, prefer="events"), "graphics")
        self.assertEqual(G.first_allowed(ORDER, ent, prefer="vector"), "vector")

    def test_ctrl_tab_skips_closed(self):
        ent = product_rights("PF-PHO")
        self.assertEqual(G.next_allowed(ORDER, "studio", ent), "edits")
        self.assertEqual(G.next_allowed(ORDER, "edits", ent), "events")       # da la vuelta saltando los cerrados
        self.assertEqual(G.next_allowed(ORDER, "ws:algo", ent), "events")     # desde un workspace: el primero

    def test_unsellable_product_not_offered(self):
        acc = G.env_access("fashion", product_rights("PF-PHO"))
        self.assertNotIn("PF-FSH", acc.offer)   # PHOOTFLOW FASHION SUITE no está a la venta todavía
        self.assertIn("PF-ALL", acc.offer)

    def test_expired_and_unknown(self):
        now = time.time()
        ent = EN.Entitlements({D.env_grant("vector"): now - 5})
        self.assertFalse(G.env_access("vector", ent, ahora=now).ok)
        self.assertTrue(G.env_access("vector", ent, ahora=now - 60).ok)
        self.assertFalse(G.env_access("photoshop", EN.Entitlements(None)).ok)


class TestFakeWorkspace(unittest.TestCase):
    """Un workspace inventado, metido en el registro solo durante la prueba."""

    def setUp(self):
        R.load_builtin()
        self.ws = R.Workspace(id="prueba", name="PRUEBA STUDIO", icon="star", tip="", grant=D.AI_VECTORIZATION,
                              product="WS-PRUEBA", requires=("vector",), view="workspaces.gate:ENV_LABEL",
                              file_ext=".pfprueba")
        R._check(self.ws)
        R._REGISTRY["prueba"] = self.ws

    def tearDown(self):
        R._REGISTRY.pop("prueba", None)

    def test_same_door_as_environments(self):
        self.assertTrue(G.target_access("ws:prueba", EN.Entitlements(None)).ok)
        acc = G.target_access("ws:prueba", EN.Entitlements({}))
        self.assertFalse(acc.ok)
        self.assertEqual(acc.message, R.access(self.ws, EN.Entitlements({})).message)
        self.assertIn("PRUEBA STUDIO", acc.message)

    def test_needs_its_environment(self):
        acc = G.target_access("ws:prueba", EN.Entitlements({D.AI_VECTORIZATION: None}))
        self.assertFalse(acc.ok)
        self.assertEqual(acc.missing, [D.env_grant("vector")])

    def test_document_by_extension(self):
        self.assertIs(G.workspace_for_file(r"C:\x\cliente.PFPRUEBA"), self.ws)
        self.assertIsNone(G.workspace_for_file("cliente.txt"))
        self.assertIsNone(G.workspace_for_file(""))
        self.assertFalse(G.target_access("ws:no-existe", EN.Entitlements(None)).ok)


class TestShellUsesTheDoor(unittest.TestCase):
    """El Shell no se construye en las pruebas (es pesado; lo cubre el selftest): se comprueba en su código que
    no hay otra forma de cambiar de pantalla ni de entrar en un entorno que `switch`, y que switch usa la puerta."""

    @classmethod
    def setUpClass(cls):
        with open(os.path.join(ROOT, "app.py"), encoding="utf-8") as f:
            src = f.read()
        start = src.index("\nclass Shell(")
        end = src.index("\ndef ", start)
        cls.shell = src[start:end]
        m = re.search(r"\n    def switch\(.*?(?=\n    def )", cls.shell, re.S)
        cls.switch = m.group(0)

    def test_only_switch_changes_screen(self):
        self.assertEqual(len(re.findall(r"self\.stack\.setCurrent(Widget|Index)", self.shell)), 1)
        self.assertIn("self.stack.setCurrentWidget", self.switch)

    def test_switch_checks_rights_first(self):
        gate = self.switch.index("self._can_enter(")
        self.assertLess(gate, self.switch.index("self.stack.setCurrentWidget"))
        self.assertLess(gate, self.switch.index("self.return_views()"))
        self.assertIn("WG.target_access", self.shell)

    def test_jumps_stop_when_denied(self):
        # «cambiar y hacer algo» solo sigue si se pudo entrar: nada de «(self.switch(X), hacer())»
        self.assertNotRegex(self.shell, r"\(self\.switch\(ENV_\w+\),")
        for name in ("open_session_file", "open_from_flow", "edit_in_studio", "edit_in_edits", "open_workspace_file"):
            body = re.search(rf"\n    def {name}\(.*?(?=\n    def )", self.shell, re.S).group(0)
            if "self.open_in(" in body:   # alias de la puerta única: la comprobación vive en shell_open
                continue
            self.assertRegex(body, r"(if not self\.switch\(|or not self\.switch\()", name)
        with open(os.path.join(ROOT, "shell_open.py"), encoding="utf-8") as f:
            self.assertIn("if not shell.switch(env):", f.read())


if __name__ == "__main__":
    unittest.main()
