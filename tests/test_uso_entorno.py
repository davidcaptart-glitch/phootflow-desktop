"""Un solo entorno gratuito o solo lo pagado (D-473, D-484, D-485): la tabla de entornos, los tres estados y que
con los tokens de hoy (sin la regla del servidor) todo sigue exactamente igual."""
import json
import os
import shutil
import subprocess
import unittest

import derechos as D
import entitlements as EN
from tests.test_derechos import CASOS, PRINCIPALES, ROOT, contrato, resolver
from workspaces import gate as G

T = 1_800_000_000.0


def todos():
    return [resolver([contrato(p)]) for p in PRINCIPALES] + [
        resolver([]), resolver([contrato("PF-PHO"), contrato("PF-FSH")]),
        resolver([contrato("PF-PHO")], licencia={"estado": "revocada"})] + [
        D.resolve(c["licencia"], c["contrataciones"], c["concesiones"], c["catalogo"], c["ahora"]) for c in CASOS]


def ent(resuelto, regla=None, legacy=False):
    if legacy:
        return EN.Entitlements(None)
    return EN.Entitlements(resuelto["derechos"], resuelto.get("productos"), D.uso(resuelto, regla))


class Tabla(unittest.TestCase):
    def test_los_entornos_de_d473(self):
        self.assertEqual(D.ENTORNOS_APP["PF-PHO"]["modulos"], ("events", "studio", "edits", "flow"))
        self.assertEqual(D.ENTORNOS_APP["PF-CRV"]["modulos"], ("graphics", "vector", "edits", "flow"))
        self.assertEqual(D.ENTORNOS_APP["PF-FSH"]["modulos"], ("fashion", "graphics", "vector"))
        self.assertNotIn("vector", D.ENTORNOS_APP["PF-3D"]["modulos"])            # D-474

    def test_todo_modulo_esta_en_algun_entorno_y_todo_existe(self):
        for m in D.APP_ENVIRONMENTS:
            self.assertTrue(D.entornos_de(m), m)
        for e in D.ENTORNOS_APP.values():
            self.assertTrue(set(e["modulos"]) <= set(D.APP_ENVIRONMENTS))

    def test_un_espacio_en_dos_entornos(self):
        dueños = [c for c, e in D.ENTORNOS_APP.items() if "dtf" in e["espacios"]]
        self.assertEqual(dueños, ["PF-CRV", "PF-FSH"])                              # D-476

    def test_el_reparto_de_los_espacios(self):
        de = lambda ws: [c for c, e in D.ENTORNOS_APP.items() if ws in e["espacios"]]  # noqa: E731
        self.assertEqual({ws: de(ws) for ws in ("jewelry", "illustration", "print3d", "food", "engraving")},      # D-535
                         {"jewelry": ["PF-FSH", "PF-3D"], "illustration": ["PF-CRV"], "print3d": ["PF-3D"], "food": ["PF-PHO"],
                          "engraving": ["PF-CRV", "PF-3D"]})

    def test_paridad_de_la_tabla(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("sin Node")
        p = subprocess.run([node, os.path.join(ROOT, "tests", "derechos_paridad.mjs")],
                           input=json.dumps([{"tabla": True}]), capture_output=True, text=True, encoding="utf-8",
                           timeout=60)
        self.assertEqual(p.returncode, 0, p.stderr)
        got = json.loads(p.stdout)[0]
        want = [[c, {"nombre": e["nombre"], "modulos": list(e["modulos"]), "espacios": list(e["espacios"])}]
                for c, e in D.ENTORNOS_APP.items()]
        self.assertEqual(got, want)


class Apagado(unittest.TestCase):
    """Sin regla (los tokens de hoy): `uso`, la puerta, el modo y los límites, idénticos a antes."""

    def test_uso_sin_regla_no_trae_nada_nuevo(self):
        for r in todos():
            u = D.uso(r)
            self.assertEqual(set(u), {"v", "gratuita", "familias", "entornos", "limites"})
            self.assertEqual(u["v"], 1)

    def test_entitlements_sin_regla_nunca_cierra(self):
        for r in todos():
            e = ent(r)
            self.assertFalse(e.rule)
            for m in D.APP_ENVIRONMENTS:
                self.assertNotEqual(e.state(m, T), "cerrado")
                self.assertTrue(e.can_enter(m, T), m)
                self.assertTrue(G.env_access(m, e, ahora=T).ok, m)
            self.assertIsNone(e.free_info())

    def test_david_founders_y_sin_uso_completos(self):
        for e in (EN.Entitlements(None), EN.Entitlements({g: None for g, _, _ in D.GRANTS})):
            for m in D.APP_ENVIRONMENTS:
                self.assertEqual(e.state(m), "completo", m)
                self.assertIsNone(e.limits(m))

    def test_un_programa_antiguo_ignora_las_claves_nuevas(self):
        """Mismo USO_VERSION: lo que lee un programa de antes (`entornos`) no cambia al encender la regla."""
        for r in todos():
            for g in (None, "PF-PHO", "PF-3D"):
                u = D.uso(r, {"gratuito": g})
                self.assertEqual(u["v"], D.USO_VERSION)
                self.assertEqual({k: u[k] for k in ("v", "gratuita", "familias", "entornos", "limites")},
                                 D.uso(r))
                self.assertNotIn("cerrado", u["entornos"].values())


class Encendido(unittest.TestCase):
    def test_sin_elegir_nada_abierto(self):
        e = ent(resolver([]), {"gratuito": None})
        self.assertEqual([m for m in D.APP_ENVIRONMENTS if e.can_enter(m, T)], [])
        self.assertFalse(G.env_access("events", e, ahora=T).ok)

    def test_gratis_un_entorno_y_con_limites(self):
        e = ent(resolver([]), {"gratuito": "PF-PHO"})
        self.assertEqual({m for m in D.APP_ENVIRONMENTS if e.can_enter(m, T)}, {"events", "studio", "edits", "flow"})
        self.assertEqual(e.state("events", T), "gratuita")
        self.assertEqual(e.limits("events", T)["export_max_px"], 2048)
        self.assertEqual(e.state("forms", T), "cerrado")                             # ya no abierto a todos
        acc = G.env_access("vector", e, ahora=T)
        self.assertFalse(acc.ok)
        self.assertIn("cambiar tu entorno gratuito", acc.message)

    def test_cerrado_siempre_con_limites(self):
        e = ent(resolver([]), {"gratuito": "PF-PHO"})
        self.assertIsNotNone(e.limits("vector", T))

    def test_gratis_3d_abre_forms_sculpt_render(self):
        e = ent(resolver([]), {"gratuito": "PF-3D"})
        self.assertEqual({m for m in D.APP_ENVIRONMENTS if e.can_enter(m, T)}, {"forms", "sculpt", "render"})

    def test_pagando_solo_lo_suyo_aunque_haya_un_gratuito_elegido(self):
        e = ent(resolver([contrato("PF-PHO")]), {"gratuito": "PF-FSH"})
        abiertos = {m for m in D.APP_ENVIRONMENTS if e.can_enter(m, T)}
        self.assertEqual(abiertos, {"events", "studio", "edits"})                    # PF-PHO de hoy, sin Flow
        self.assertEqual(e.state("fashion", T), "cerrado")
        self.assertIsNone(e.free_info()["gratuito"])
        self.assertIn("añadirlo", G.env_access("fashion", e, ahora=T).message)

    def test_licencia_antigua_se_reconoce_por_su_composicion(self):
        u = D.uso(resolver([contrato("PF-PHO")]), {"gratuito": None})
        self.assertEqual(u["tiene"], ["PF-PHO"])
        sin_producto = {"derechos": {D.env_grant(m): None for m in ("events", "studio", "edits")}, "productos": {}}
        self.assertEqual(D.uso(sin_producto, {})["tiene"], ["PF-PHO"])

    def test_completo_lo_tiene_todo(self):
        e = ent(resolver([contrato("PF-ALL")]), {"gratuito": "PF-3D"})
        self.assertEqual(e.free_info()["tiene"], list(D.ENTORNOS_APP))
        for m in D.ENVIRONMENTS:
            self.assertEqual(e.state(m, T), "completo")

    def test_v1_y_token_sin_uso_siguen_completos_con_la_regla_en_el_servidor(self):
        self.assertTrue(EN.Entitlements(None).can_enter("forms"))
        self.assertTrue(EN.Entitlements({g: None for g, _, _ in D.GRANTS}, {}, None).can_enter("forms"))

    def test_paridad_con_regla(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("sin Node")
        casos = [(r, g) for r in todos() for g in ({"gratuito": None}, {"gratuito": "PF-PHO", "turnos": {"x": 1}},
                                                   {"gratuito": "PF-3D"}, {"gratuito": "NO"})]
        p = subprocess.run([node, os.path.join(ROOT, "tests", "derechos_paridad.mjs")],
                           input=json.dumps([{"uso": r, "regla": g} for r, g in casos]), capture_output=True,
                           text=True, encoding="utf-8", timeout=60)
        self.assertEqual(p.returncode, 0, p.stderr)
        for (r, g), got in zip(casos, json.loads(p.stdout)):
            self.assertEqual(got, D.uso(r, g))


if __name__ == "__main__":
    unittest.main()
