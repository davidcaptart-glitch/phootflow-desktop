"""Catálogo de Specialized Workspaces: los 18 registrados, estados (registrado / funcional / disponible), que no se
asigna nada comercial a los planificados, motores declarados que existen de verdad y descubrimiento en JSON para el
WORKSPACE CONTEXT ENGINE. Sin Qt."""
import importlib.util
import json
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import derechos as D  # noqa: E402
import entitlements as EN  # noqa: E402
import workspaces as W  # noqa: E402
from workspaces import engines as EG  # noqa: E402
from workspaces import registry as R  # noqa: E402

EXPECTED = ("tattoo", "signage", "brand", "dtf", "illustration", "engraving", "sports", "product", "real-estate",
            "food", "celebration", "nightlife", "portrait", "footwear", "accessory", "automotive",
            "interior-design", "jewelry")


class TestCatalog(unittest.TestCase):
    def test_all_eighteen_registered_once(self):
        ids = [w.id for w in R.catalog()]
        self.assertEqual(len(ids), len(set(ids)))
        for wid in EXPECTED:
            self.assertIsNotNone(R.get(wid), wid)
        codes = [w.code for w in R.catalog()]
        grants = [w.grant for w in R.catalog()]
        self.assertEqual(len(codes), len(set(codes)))
        self.assertEqual(len(grants), len(set(grants)))

    def test_codes_are_stable(self):
        self.assertEqual(R.get("real-estate").code, "WS-REAL-ESTATE")
        self.assertEqual(R.get("interior-design").env, "ws:interior-design")
        self.assertEqual(R.get("tattoo").code, "WS-TATTOO")

    def test_every_entry_is_complete(self):
        for w in R.catalog():
            with self.subTest(w.id):
                self.assertTrue(w.name and w.icon and w.description and w.category in R.CATEGORIES)
                self.assertIn(w.status, R.STATUSES)
                self.assertTrue(w.requires or w.id in ("print3d", "jewelry"), w.id)      # usan FORMS y RENDER, gratuitos
                self.assertTrue(w.engines)
                self.assertTrue(w.workflows)
                self.assertTrue(w.config_schema)
                self.assertEqual(R.profile_errors(w, R.profile(w)), [])

    def test_builtin_modules_load(self):
        # un módulo de workspace roto no tumba el Shell, pero tiene que verse aquí
        self.assertEqual(R.load_errors(), {})


class TestPlannedHonesty(unittest.TestCase):
    def planned(self):
        return R.catalog(R.PLANNED)

    def test_planned_are_not_functional_nor_listed(self):
        self.assertTrue(self.planned())
        listed = {w.id for w in W.all_workspaces()}
        for w in self.planned():
            self.assertFalse(w.functional)
            self.assertFalse(w.view)
            self.assertNotIn(w.id, listed)
            self.assertTrue(all(s == R.PLANNED for _, _, s in w.workflows), w.id)
            self.assertTrue(all(s == R.PLANNED for _, _, s in w.integrations), w.id)

    def test_planned_cannot_be_entered_even_with_everything(self):
        allg = {g: None for g, _, _ in D.GRANTS}
        allg.update({w.grant: None for w in self.planned()})
        for w in self.planned():
            acc = R.access(w, EN.Entitlements(allg))
            self.assertFalse(acc.ok, w.id)
            self.assertIn("todavía no existe", acc.message)
            self.assertFalse(R.state(w)["available"])

    def test_no_commercial_assignment(self):
        # dar de alta en el registro no crea derechos ni productos en el catálogo comercial
        cat = D.catalog_v1()
        grants = {g for g, _, _ in D.GRANTS}
        for w in self.planned():
            if w.grant not in grants:
                self.assertNotIn(w.code, cat["productos"], w.id)
            for p in w.proposed_products:
                self.assertTrue(p.startswith("PF-"))
            self.assertEqual(R.describe(w)["offer"], D.workspace_offer(cat, w.code) if w.code in cat["productos"]
                             else {})

    def test_photography_is_not_an_environment(self):
        for w in R.catalog():
            self.assertNotIn("photography", w.requires + w.optional_envs)

    def test_3d_is_an_engine_not_the_fashion_environment(self):
        for wid in ("automotive", "jewelry", "footwear", "accessory"):
            w = R.get(wid)
            self.assertNotIn("fashion", w.requires, wid)
            self.assertIn("viewer_3d", w.engines, wid)


class TestEngines(unittest.TestCase):
    def test_declared_modules_exist(self):
        for e in EG.ENGINES.values():
            with self.subTest(e.id):
                self.assertIn(e.state, EG.ENGINE_STATES)
                if e.state == EG.MISSING:
                    self.assertEqual(e.modules, ())
                else:
                    self.assertTrue(e.modules)
                    for m in e.modules:
                        self.assertIsNotNone(importlib.util.find_spec(m), m)

    def test_missing_engines_are_reported(self):
        d = R.describe(R.get("automotive"))
        states = {e["id"]: e["state"] for e in d["engines"]}
        self.assertEqual(states["model_3d_import"], EG.MISSING)
        self.assertEqual(states["viewer_3d"], EG.PARTIAL)


class TestRegisterRules(unittest.TestCase):
    def setUp(self):
        self.saved = dict(R._REGISTRY)

    def tearDown(self):
        R._REGISTRY.clear()
        R._REGISTRY.update(self.saved)

    def base(self, **kw):
        d = dict(id="prueba-x", name="PRUEBA", icon="pen", tip="", grant="workspace.prueba-x.access",
                 product="WS-PRUEBA-X", requires=("graphics",), status=R.PLANNED, description="Prueba.")
        d.update(kw)
        return R.Workspace(**d)

    def test_planned_with_reserved_grant(self):
        w = R.register(self.base())
        self.assertIs(R.get("ws:prueba-x"), w)
        self.assertIs(R.register(self.base()), R.get("prueba-x"))  # lo mismo otra vez: no hace nada

    def test_rejects_duplicates_and_inconsistencies(self):
        R.register(self.base())
        with self.assertRaises(ValueError):
            R.register(self.base(name="OTRO"))                       # mismo id, otra definición
        with self.assertRaises(ValueError):
            R.register(self.base(id="prueba-y", grant="workspace.prueba-y.access"))  # mismo código
        with self.assertRaises(ValueError):
            R.register(self.base(id="prueba-z", grant="workspace.otro.access", product="WS-Z"))  # derecho
        with self.assertRaises(ValueError):
            R.register(self.base(id="prueba-v", grant="workspace.prueba-v.access", product="WS-V",
                                 view="tattoo.view:TattooView"))         # planificado con vista
        with self.assertRaises(ValueError):
            R.register(self.base(id="prueba-w", grant="workspace.prueba-w.access", product="WS-W",
                                 workflows=(("a", "A", R.ACTIVE),)))     # planificado con flujos hechos
        with self.assertRaises(ValueError):
            R.register(self.base(id="prueba-e", grant="workspace.prueba-e.access", product="WS-E",
                                 engines=("motor_inventado",)))
        with self.assertRaises(ValueError):
            R.register(self.base(id="prueba-s", grant="workspace.prueba-s.access", product="WS-S",
                                 status="casi"))
        with self.assertRaises(ValueError):
            R.register(self.base(id="prueba-p", grant="workspace.prueba-p.access", product="WS-P",
                                 config_schema={"n": {"type": "int", "default": 1}}, default_profile={"n": "uno"}))

    def test_code_replaces_its_planned_entry(self):
        R.register(self.base(engines=("vector_geometry",), workflows=(("a", "A", R.PLANNED),)))
        # sin el derecho en el catálogo comercial solo puede estar en desarrollo (reservado: ver `R.reserved`)
        with self.assertRaises(ValueError):
            R.register(self.base(status=R.BETA, view="tattoo.view:TattooView"))
        self.assertEqual(R.get("prueba-x").status, R.PLANNED)
        grants = R._grants() | {"workspace.prueba-x.access"}
        with mock.patch.object(R, "_grants", return_value=grants):
            real = R.register(self.base(status=R.DEVELOPMENT, view="tattoo.view:TattooView", description=""))
            self.assertIs(R.get("prueba-x"), real)
            self.assertTrue(real.functional)
            self.assertEqual(real.engines, ("vector_geometry",))   # lo que no declara lo toma del catálogo
            self.assertEqual(real.description, "Prueba.")
            self.assertEqual(real.workflows, (("a", "A", R.PLANNED),))
            with self.assertRaises(ValueError):                    # y ya no se puede volver a sustituir
                R.register(self.base())


class TestDiscovery(unittest.TestCase):
    def test_snapshot_is_json_and_complete(self):
        snap = R.snapshot(EN.Entitlements(None))
        json.dumps(snap, ensure_ascii=False)
        self.assertEqual({d["id"] for d in snap}, {w.id for w in R.catalog()})
        for d in snap:
            for k in ("id", "code", "name", "description", "icon", "category", "requires", "engines", "grant",
                      "features", "offer", "proposed_products", "workflows", "integrations", "config_schema",
                      "default_profile", "state"):
                self.assertIn(k, d)
            st = d["state"]
            self.assertTrue(st["registered"])
            if not st["functional"]:
                self.assertFalse(st["available"])
                self.assertFalse(st["entitled"])

    def test_tattoo_keeps_its_commercial_offer(self):
        d = R.describe(R.get("tattoo"), EN.Entitlements(None))
        self.assertEqual(d["offer"], {"PF-DES": "opcional", "PF-ALL": "incluido"})
        self.assertTrue(d["state"]["functional"])
        self.assertTrue(d["state"]["available"])
        self.assertFalse(d["state"]["sellable"])
        self.assertTrue(d["state"]["entitled"])


if __name__ == "__main__":
    unittest.main()
