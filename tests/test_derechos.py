"""Modelo comercial: catálogo, derechos efectivos, Specialized Workspaces y derechos en la app.

Referencia: docs/modelo_comercial.md. La matriz oficial y la regla de TATTOO STUDIO están aquí escritas a mano a
propósito: si alguien cambia el catálogo por error, estas pruebas lo dicen.
"""
import copy
import json
import os
import re
import shutil
import subprocess
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import derechos as D  # noqa: E402
import entitlements as ENT  # noqa: E402
import license as LIC  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MIGRACION = os.path.join(ROOT, "servidor_licencias", "migraciones", "003_catalogo.sql")

T0 = 1_800_000_000  # «ahora» de las pruebas
DIA = 86400

# Matriz oficial (encargo, §3): entorno -> productos que lo incluyen
MATRIZ = {
    "events": {"PF-PHO", "PF-ALL"},
    "studio": {"PF-PHO", "PF-ALL"},
    "edits": {"PF-PHO", "PF-ALL"},
    "graphics": {"PF-DES", "PF-FSH", "PF-CRV", "PF-ALL"},
    "vector": {"PF-DES", "PF-FSH", "PF-CRV", "PF-ALL"},
    "fashion": {"PF-FSH", "PF-ALL"},
    "flow": {"PF-CRV", "PF-ALL"},
}
# Regla TATTOO STUDIO (definitiva)
TATTOO = {"PF-PHO": None, "PF-DES": "opcional", "PF-FSH": None, "PF-CRV": None, "PF-ALL": "incluido"}
# Regla CELEBRATION STUDIO (aprobada por David, 15/12/2026): complemento de PHOTOGRAPHY, incluido en COMPLETE
CELEBRATION = {"PF-PHO": "opcional", "PF-DES": None, "PF-FSH": None, "PF-CRV": None, "PF-ALL": "incluido"}
# Regla PORTRAIT STUDIO (aprobada por David, 15/12/2026): incluido en PHOTOGRAPHY y en COMPLETE, no es un añadido
PORTRAIT = {"PF-PHO": "incluido", "PF-DES": None, "PF-FSH": None, "PF-CRV": None, "PF-ALL": "incluido"}
PRINCIPALES = ("PF-PHO", "PF-DES", "PF-FSH", "PF-CRV", "PF-ALL")

CASOS = []  # todo lo que pasa por resolve(), para la prueba de paridad con TypeScript


def leer(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def contrato(producto, cid=None, version=1, **kw):
    c = {"id": cid or producto, "producto": producto, "composicion_id": f"{producto}@{version}",
         "estado": "activa", "inicio": None, "fin_periodo": None, "gracia_hasta": None}
    c.update(kw)
    return c


def resolver(contratos, concesiones=(), ahora=T0, catalogo=None, licencia=None):
    caso = {"licencia": licencia or {"estado": "activa"}, "contrataciones": list(contratos),
            "concesiones": list(concesiones), "catalogo": catalogo or D.catalog_v1(), "ahora": ahora}
    CASOS.append(copy.deepcopy(caso))
    return D.resolve(caso["licencia"], caso["contrataciones"], caso["concesiones"], caso["catalogo"], ahora)


def envs(r):
    return {g.split(".")[1] for g in r["derechos"] if g in D.ENV_GRANTS}


class Catalogo(unittest.TestCase):
    def test_matriz_oficial(self):
        cat = D.catalog_v1()
        for env, productos in MATRIZ.items():
            for p in PRINCIPALES:
                tiene = D.env_grant(env) in D.current_composition(cat, p)["derechos"]
                self.assertEqual(tiene, p in productos, f"{env} en {p}")

    def test_regla_tattoo(self):
        oferta = D.workspace_offer(D.catalog_v1(), "WS-TATTOO")
        for p, modo in TATTOO.items():
            self.assertEqual(oferta.get(p), modo, p)

    def test_regla_celebration(self):
        cat = D.catalog_v1()
        oferta = D.workspace_offer(cat, "WS-CELEBRATION")
        for p, modo in CELEBRATION.items():
            self.assertEqual(oferta.get(p), modo, p)
        self.assertEqual(cat["productos"]["WS-CELEBRATION"]["categoria"], D.WORKSPACE)
        self.assertEqual(cat["productos"]["WS-CELEBRATION"]["requiere"], [D.EVENTS])
        self.assertFalse(cat["productos"]["WS-CELEBRATION"]["vendible"])
        self.assertNotIn("celebration", D.ENVIRONMENTS)

    def test_regla_portrait(self):
        cat = D.catalog_v1()
        oferta = D.workspace_offer(cat, "WS-PORTRAIT")
        for p, modo in PORTRAIT.items():
            self.assertEqual(oferta.get(p), modo, p)
        self.assertNotIn("WS-PORTRAIT", cat["compatibles"])
        self.assertEqual(cat["productos"]["WS-PORTRAIT"]["requiere"], [D.STUDIO, D.EDITS])
        self.assertFalse(cat["productos"]["WS-PORTRAIT"]["vendible"])
        r = resolver([contrato("PF-PHO")])
        self.assertIn(D.WS_PORTRAIT_ACCESS, r["derechos"])
        self.assertNotIn(D.WS_PORTRAIT_ACCESS, resolver([contrato("PF-DES")])["derechos"])

    def test_un_solo_entorno_por_nombre_y_workspace_no_es_entorno_ni_principal(self):
        self.assertEqual(len(D.ENVIRONMENTS), 7)
        self.assertEqual(len(set(D.ENV_GRANTS)), 7)
        cat = D.catalog_v1()
        principales = [c for c, p in cat["productos"].items() if p["categoria"] == D.PRINCIPAL]
        self.assertEqual(sorted(principales), sorted(PRINCIPALES))
        self.assertEqual(cat["productos"]["WS-TATTOO"]["categoria"], D.WORKSPACE)
        self.assertNotIn("tattoo", D.ENVIRONMENTS)
        self.assertEqual(cat["productos"]["WS-TATTOO"]["requiere"], [D.GRAPHICS, D.VECTOR])

    def test_no_se_vende_lo_que_no_existe(self):
        # FASHION y TATTOO STUDIO aún no existen en la app: en el catálogo, pero no vendibles
        cat = D.catalog_v1()
        self.assertFalse(cat["productos"]["PF-FSH"]["vendible"])
        self.assertFalse(cat["productos"]["WS-TATTOO"]["vendible"])
        for p in ("PF-PHO", "PF-DES", "PF-CRV", "PF-ALL"):
            self.assertTrue(cat["productos"][p]["vendible"], p)

    def test_todo_derecho_de_una_composicion_existe(self):
        known = {g for g, _, _ in D.GRANTS}
        for p, g in D.CATALOGO_V1["composiciones"].items():
            self.assertLessEqual(set(g), known, p)
            self.assertEqual(len(g), len(set(g)), p)

    def test_migracion_siembra_el_mismo_catalogo(self):
        sql = leer(MIGRACION)
        seed = sql.split("-- ------------------------------------------------------------------ catálogo v1")[1]
        bloque = lambda tabla: seed.split(f"insert into public.{tabla} ")[1].split("on conflict")[0]  # noqa: E731
        # derechos
        filas = re.findall(r"\('([a-z_.-]+)', '(\w+)', '([^']*)'\)", bloque("derechos"))
        self.assertEqual([(c, t) for c, t, _ in filas], [(c, t) for c, t, _ in D.GRANTS])
        # productos: código, categoría, vendible, orden
        filas = re.findall(r"\('([A-Z]+(?:-[A-Z]+)+)', '[^']*', '(\w+)', (true|false), (\d+)", bloque("productos"))
        esperado = [(c, cat, "true" if v else "false", str(o)) for c, _, cat, v, o, _, _ in D.CATALOGO_V1["productos"]]
        self.assertEqual(filas, esperado)
        # composiciones
        comps = {p: re.findall(r"'([^']+)'", arr) for p, arr in
                 re.findall(r"\('([A-Z]+(?:-[A-Z]+)+)', 1, array\[(.*?)\]", bloque("composiciones"), re.S)}
        self.assertEqual(comps, D.CATALOGO_V1["composiciones"])
        # compatibilidades
        compat = re.findall(r"\('([A-Z]+(?:-[A-Z]+)+)', '([A-Z]+(?:-[A-Z]+)+)'\)", bloque("workspace_compatibles"))
        self.assertEqual(compat, [(w, p) for w, ps in D.CATALOGO_V1["compatibles"].items() for p in ps])
        # no se inventan precios
        self.assertNotIn("insert into public.planes", sql)

    def test_migracion_conserva_los_clientes_de_escritorio(self):
        sql = leer(MIGRACION)
        self.assertIn("where l.producto = 'escritorio'", sql)
        self.assertRegex(sql, r"select l\.id, 'PF-ALL', c\.id, 'activa', l\.caduca, 'legado'")
        down = leer(MIGRACION.replace(".sql", "_down.sql"))
        for t in ("licencias", "equipos", "ajustes"):
            self.assertNotIn(f"drop table if exists public.{t};", down)


class Escenarios(unittest.TestCase):
    """Los 19 escenarios obligatorios del encargo (§16), más TATTOO STUDIO."""

    def test_01_cliente_nuevo_sin_productos(self):
        r = resolver([])
        self.assertEqual(r["derechos"], {})
        self.assertFalse(r["sugerir_complete"])

    def test_02_solo_photography(self):
        r = resolver([contrato("PF-PHO")])
        self.assertEqual(envs(r), {"events", "studio", "edits"})
        self.assertIn(D.AI_ENHANCE, r["derechos"])
        self.assertEqual(r["productos"], {"PF-PHO": None})

    def test_03_solo_design(self):
        self.assertEqual(envs(resolver([contrato("PF-DES")])), {"graphics", "vector"})

    def test_04_solo_fashion(self):
        self.assertEqual(envs(resolver([contrato("PF-FSH")])), {"fashion", "graphics", "vector"})

    def test_05_solo_creative(self):
        self.assertEqual(envs(resolver([contrato("PF-CRV")])), {"graphics", "vector", "flow"})

    def test_06_solo_complete(self):
        r = resolver([contrato("PF-ALL")])
        self.assertEqual(envs(r), set(D.ENVIRONMENTS))
        self.assertIn(D.WS_TATTOO_ACCESS, r["derechos"])
        self.assertFalse(r["sugerir_complete"])

    def test_07_design_mas_fashion_consolida_y_avisa(self):
        r = resolver([contrato("PF-DES"), contrato("PF-FSH")])
        self.assertEqual(envs(r), {"graphics", "vector", "fashion"})
        # GRAPHICS una sola vez, con sus dos fuentes para auditar
        self.assertEqual(list(r["derechos"]).count(D.GRAPHICS), 1)
        self.assertEqual(r["fuentes"][D.GRAPHICS], ["PF-DES", "PF-FSH"])
        self.assertEqual(r["redundantes"], ["PF-DES"])  # FASHION SUITE ya contiene DESIGN

    def test_08_fashion_mas_creative(self):
        r = resolver([contrato("PF-FSH"), contrato("PF-CRV")])
        self.assertEqual(envs(r), {"fashion", "graphics", "vector", "flow"})
        self.assertEqual(r["redundantes"], [])

    def test_09_photography_mas_design(self):
        r = resolver([contrato("PF-PHO"), contrato("PF-DES")])
        self.assertEqual(envs(r), {"events", "studio", "edits", "graphics", "vector"})
        self.assertFalse(r["sugerir_complete"])

    def test_10_los_cuatro_individuales_sugiere_complete(self):
        r = resolver([contrato(p) for p in ("PF-PHO", "PF-DES", "PF-FSH", "PF-CRV")])
        self.assertEqual(envs(r), set(D.ENVIRONMENTS))
        self.assertTrue(r["sugerir_complete"])
        self.assertIn("PF-DES", r["redundantes"])
        self.assertNotIn(D.WS_TATTOO_ACCESS, r["derechos"])  # TATTOO solo viene con COMPLETE

    def test_11_de_photography_a_photography_mas_design(self):
        pho = contrato("PF-PHO")
        antes = resolver([pho])
        des = contrato("PF-DES", inicio=T0 + DIA)
        self.assertEqual(envs(resolver([pho, des])), envs(antes))  # aún no ha empezado
        self.assertEqual(envs(resolver([pho, des], ahora=T0 + 2 * DIA)),
                         {"events", "studio", "edits", "graphics", "vector"})

    def test_12_de_varios_productos_a_complete(self):
        r = resolver([contrato("PF-PHO"), contrato("PF-CRV"), contrato("PF-ALL")])
        self.assertEqual(envs(r), set(D.ENVIRONMENTS))
        self.assertEqual(r["redundantes"], ["PF-CRV", "PF-PHO"])  # COMPLETE ya los contiene
        self.assertFalse(r["sugerir_complete"])

    def test_13_cancela_uno_de_sus_productos(self):
        crv = contrato("PF-CRV", fin_periodo=T0 + 10 * DIA, cancelar_al_final=True)
        fsh = contrato("PF-FSH", fin_periodo=T0 + 30 * DIA)
        r = resolver([fsh, crv])
        self.assertIn("flow", envs(r))  # pagado hasta fin de periodo
        self.assertEqual(r["derechos"][D.GRAPHICS], T0 + 30 * DIA)  # vence con la fuente más lejana
        r = resolver([fsh, crv], ahora=T0 + 11 * DIA)
        self.assertEqual(envs(r), {"fashion", "graphics", "vector"})  # GRAPHICS sigue: lo da FASHION SUITE

    def test_14_cancela_complete(self):
        c = contrato("PF-ALL", fin_periodo=T0 + 5 * DIA, cancelar_al_final=True)
        self.assertEqual(envs(resolver([c])), set(D.ENVIRONMENTS))
        self.assertEqual(resolver([c], ahora=T0 + 6 * DIA)["derechos"], {})

    def test_15_pago_fallido(self):
        gracia = contrato("PF-DES", estado="impagada", fin_periodo=T0 - DIA, gracia_hasta=T0 + 3 * DIA)
        r = resolver([gracia])
        self.assertEqual(envs(r), {"graphics", "vector"})
        self.assertEqual(r["derechos"][D.GRAPHICS], T0 + 3 * DIA)
        self.assertEqual(resolver([gracia], ahora=T0 + 4 * DIA)["derechos"], {})
        self.assertEqual(resolver([contrato("PF-DES", estado="impagada")])["derechos"], {})  # sin gracia
        self.assertEqual(resolver([contrato("PF-DES", estado="suspendida")])["derechos"], {})
        reactivada = contrato("PF-DES", estado="activa", fin_periodo=T0 + 30 * DIA)
        self.assertEqual(envs(resolver([reactivada])), {"graphics", "vector"})

    def test_16_suscripcion_vencida(self):
        self.assertEqual(resolver([contrato("PF-PHO", fin_periodo=T0 - 1)])["derechos"], {})
        self.assertEqual(resolver([contrato("PF-PHO", estado="terminada")])["derechos"], {})

    def test_17_entorno_no_contratado(self):
        r = resolver([contrato("PF-DES")])
        e = ENT.Entitlements(r["derechos"])
        self.assertTrue(e.can_enter("graphics", T0))
        for env in ("events", "studio", "edits", "fashion", "flow"):
            self.assertFalse(e.can_enter(env, T0), env)
        self.assertFalse(e.allowed("environment.inventado.access", T0))
        self.assertEqual(ENT.offered_by(D.EVENTS), ["PHOOTFLOW PHOTOGRAPHY", "PHOOTFLOW COMPLETE"])

    def test_18_licencia_sin_derechos_aunque_tenga_contratos(self):
        # Los derechos son de la licencia (no hay organizaciones todavía): revocada, nada
        r = resolver([contrato("PF-ALL")], licencia={"estado": "revocada"})
        self.assertEqual(r["derechos"], {})
        self.assertEqual(ENT.Entitlements(r["derechos"]).environments(T0), [])

    def test_19_derechos_heredados(self):
        k = {"id": "k1", "derecho": D.FLOW, "desde": T0 - 100 * DIA, "hasta": T0 + 60 * DIA,
             "motivo": "heredado de PF-CRV"}
        r = resolver([contrato("PF-DES")], [k])
        self.assertEqual(envs(r), {"graphics", "vector", "flow"})
        self.assertEqual(r["fuentes"][D.FLOW], ["k1"])
        self.assertNotIn("flow", envs(resolver([contrato("PF-DES")], [k], ahora=T0 + 61 * DIA)))


class Workspaces(unittest.TestCase):
    def test_tattoo_con_cada_producto(self):
        for p in PRINCIPALES:
            r = resolver([contrato(p), contrato("WS-TATTOO")])
            tiene = D.WS_TATTOO_ACCESS in r["derechos"]
            self.assertEqual(tiene, TATTOO[p] is not None, p)
            if TATTOO[p] is None:
                self.assertEqual(r["latentes"], [D.WS_TATTOO_ACCESS], p)

    def test_design_sin_tattoo_no_lo_tiene(self):
        self.assertNotIn(D.WS_TATTOO_ACCESS, resolver([contrato("PF-DES")])["derechos"])

    def test_tattoo_solo_no_abre_nada(self):
        r = resolver([contrato("WS-TATTOO")])
        self.assertEqual(r["derechos"], {})
        self.assertEqual(r["latentes"], [D.WS_TATTOO_ACCESS])

    def test_complete_lo_incluye_y_comprarlo_aparte_es_pagar_dos_veces(self):
        r = resolver([contrato("PF-ALL"), contrato("WS-TATTOO")])
        self.assertIn(D.WS_TATTOO_ACCESS, r["derechos"])
        self.assertEqual(r["redundantes"], ["WS-TATTOO"])

    def test_tattoo_no_dura_mas_que_design(self):
        r = resolver([contrato("PF-DES", fin_periodo=T0 + 10 * DIA),
                      contrato("WS-TATTOO", fin_periodo=T0 + 300 * DIA)])
        self.assertEqual(r["derechos"][D.WS_TATTOO_ACCESS], T0 + 10 * DIA)
        self.assertEqual(r["productos"]["WS-TATTOO"], T0 + 10 * DIA)

    def test_inclusion_versionada_en_complete(self):
        # v2 de COMPLETE sin TATTOO (p. ej. pasa a premium): los que firmaron la v1 lo conservan
        cat = D.catalog_v1()
        v2 = [g for g in cat["composiciones"]["PF-ALL@1"]["derechos"] if g != D.WS_TATTOO_ACCESS]
        cat["composiciones"]["PF-ALL@2"] = {"id": "PF-ALL@2", "producto": "PF-ALL", "version": 2, "derechos": v2}
        self.assertEqual(D.current_composition(cat, "PF-ALL")["version"], 2)
        self.assertEqual(D.workspace_offer(cat, "WS-TATTOO"), {"PF-DES": "opcional"})
        self.assertIn(D.WS_TATTOO_ACCESS, resolver([contrato("PF-ALL")], catalogo=cat)["derechos"])
        self.assertNotIn(D.WS_TATTOO_ACCESS, resolver([contrato("PF-ALL", version=2)], catalogo=cat)["derechos"])

    def test_nuevo_workspace_sin_tocar_el_codigo(self):
        # Alta de un workspace solo con datos: un derecho, un producto, una composición y su compatibilidad
        cat = D.catalog_v1()
        cat["productos"]["WS-JEWELRY"] = {"codigo": "WS-JEWELRY", "categoria": D.WORKSPACE, "vendible": False,
                                          "orden": 120, "nombre": "JEWELRY STUDIO", "requiere": []}
        cat["composiciones"]["WS-JEWELRY@1"] = {"id": "WS-JEWELRY@1", "producto": "WS-JEWELRY", "version": 1,
                                                "derechos": ["workspace.jewelry.access"]}
        cat["compatibles"]["WS-JEWELRY"] = ["PF-DES", "PF-FSH"]
        r = resolver([contrato("PF-FSH"), contrato("WS-JEWELRY")], catalogo=cat)
        self.assertIn("workspace.jewelry.access", r["derechos"])
        # COMPLETE no lo incluye salvo que se añada a su composición
        self.assertEqual(D.workspace_offer(cat, "WS-JEWELRY"), {"PF-DES": "opcional", "PF-FSH": "opcional"})


class Robustez(unittest.TestCase):
    def test_composicion_de_otro_producto_se_ignora(self):
        malo = contrato("PF-DES")
        malo["composicion_id"] = "PF-ALL@1"
        self.assertEqual(resolver([malo])["derechos"], {})

    def test_determinista_con_cualquier_orden(self):
        cs = [contrato(p) for p in ("PF-CRV", "PF-PHO", "PF-DES", "PF-FSH")]
        self.assertEqual(resolver(cs), resolver(cs[::-1]))

    def test_dos_contratos_iguales_uno_es_redundante(self):
        r = resolver([contrato("PF-DES", cid="a"), contrato("PF-DES", cid="b")])
        self.assertEqual(r["redundantes"], ["a"])

    def test_sin_fin_gana_al_vencimiento(self):
        r = resolver([contrato("PF-DES", fin_periodo=T0 + DIA), contrato("PF-CRV")])
        self.assertIsNone(r["derechos"][D.GRAPHICS])
        self.assertEqual(r["redundantes"], ["PF-DES"])

    def test_un_contrato_mas_corto_no_cubre_uno_mas_largo(self):
        r = resolver([contrato("PF-DES"), contrato("PF-CRV", fin_periodo=T0 + DIA)])
        self.assertEqual(r["redundantes"], [])


class ParidadTypeScript(unittest.TestCase):
    """La Edge Function (derechos.ts) da exactamente lo mismo que derechos.py en todos los casos de arriba."""

    @classmethod
    def setUpClass(cls):
        # que existan los casos aunque se ejecute solo esta clase
        for k in (Catalogo, Escenarios, Workspaces, Robustez):
            suite = unittest.defaultTestLoader.loadTestsFromTestCase(k)
            suite.run(unittest.TestResult())

    def test_mismo_resultado(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("sin Node")
        casos = json.loads(json.dumps(CASOS))  # lo mismo que viaja por la red: sin tipos de Python
        self.assertGreater(len(casos), 40)
        p = subprocess.run([node, os.path.join(ROOT, "tests", "derechos_paridad.mjs")], input=json.dumps(casos),
                           capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(p.returncode, 0, p.stderr)
        ts = json.loads(p.stdout)
        for caso, got in zip(casos, ts):
            want = D.resolve(caso["licencia"], caso["contrataciones"], caso["concesiones"], caso["catalogo"],
                             caso["ahora"])
            self.assertEqual(got, json.loads(json.dumps(want)))

    def test_version_minima_igual(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("sin Node")
        casos = [{"derechos": d, "version": v} for d, v in VERSION_CASOS]
        p = subprocess.run([node, os.path.join(ROOT, "tests", "derechos_paridad.mjs")], input=json.dumps(casos),
                           capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(p.returncode, 0, p.stderr)
        for (d, v), got in zip(VERSION_CASOS, json.loads(p.stdout)):
            self.assertEqual(got, {"needs": D.needs_update(d, v), "minima": D.VERSION_DERECHOS}, (d, v))


class UsoGratuita(unittest.TestCase):
    """Contrato de la versión gratuita (D-274): lo que dice el token en `uso`. Los módulos aún no lo aplican."""

    def test_sin_nada_es_la_gratuita(self):
        u = D.uso(resolver([]))
        self.assertTrue(u["gratuita"])
        self.assertEqual(u["familias"], [])
        self.assertEqual(set(u["entornos"].values()), {"gratuita"})
        self.assertEqual(u["limites"], {"export_max_px": 2048, "marca": False, "imprenta": False, "espacios": False})

    def test_una_familia_y_lo_demas_en_gratuita(self):
        u = D.uso(resolver([contrato("PF-PHO")]))
        self.assertFalse(u["gratuita"])
        self.assertEqual(u["familias"], ["PF-PHO"])
        self.assertEqual({e for e, m in u["entornos"].items() if m == "completo"}, {"events", "studio", "edits"})
        self.assertEqual(u["entornos"]["fashion"], "gratuita")

    def test_creative_no_es_fashion_aunque_compartan_graphics_y_vector(self):
        u = D.uso(resolver([contrato("PF-CRV")]))
        self.assertEqual(u["familias"], ["PF-CRV"])
        self.assertEqual(u["entornos"]["fashion"], "gratuita")
        self.assertEqual(u["entornos"]["graphics"], "completo")

    def test_complete_da_las_tres_que_se_venden_nunca_3d(self):
        u = D.uso(resolver([contrato("PF-ALL")]))
        self.assertEqual(u["familias"], ["PF-PHO", "PF-CRV", "PF-FSH"])
        self.assertEqual(set(u["entornos"].values()), {"completo"})

    def test_revocada_o_vencida_vuelve_a_la_gratuita(self):
        self.assertTrue(D.uso(resolver([contrato("PF-PHO")], licencia={"estado": "revocada"}))["gratuita"])
        self.assertTrue(D.uso(resolver([contrato("PF-PHO", fin_periodo=T0 - 1)]))["gratuita"])

    def test_paridad_con_typescript(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("sin Node")
        propios = [resolver([contrato(p)]) for p in PRINCIPALES] + [resolver([contrato("PF-PHO"), contrato("PF-FSH")])]
        resueltos = propios + [D.resolve(c["licencia"], c["contrataciones"], c["concesiones"], c["catalogo"],
                                         c["ahora"]) for c in CASOS] + [{"derechos": {}}]
        p = subprocess.run([node, os.path.join(ROOT, "tests", "derechos_paridad.mjs")],
                           input=json.dumps([{"uso": r} for r in resueltos]), capture_output=True, text=True,
                           encoding="utf-8", timeout=60)
        self.assertEqual(p.returncode, 0, p.stderr)
        for r, got in zip(resueltos, json.loads(p.stdout)):
            self.assertEqual(got, D.uso(r))

    def test_el_token_lo_lleva(self):
        """Mira el token que firma la función (sin base), no el texto del código."""
        node = shutil.which("node")
        if not node:
            self.skipTest("sin Node")
        p = subprocess.run([node, "--test", "--test-name-pattern=el token lleva",
                            os.path.join(ROOT, "tests", "licencias_funcion.test.mjs")], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=120)
        self.assertEqual(p.returncode, 0, p.stdout[-3000:] + p.stderr[-2000:])
        self.assertIn("pass 1", p.stdout)

_TODO = {g: None for g in D.ENV_GRANTS}
_DES = {D.env_grant("graphics"): None, D.env_grant("vector"): None, D.AI_VECTORIZATION: None}
VERSION_CASOS = [(_TODO, "0.1.0"), (_TODO, ""), (_DES, "0.12.2"), (_DES, "0.12.3"), (_DES, "0.12.10"),
                 (_DES, "0.13"), (_DES, "1.0.0b1"), (_DES, ""), (_DES, "basura"), ({}, "0.12.2"), ({}, "0.12.3")]


class VersionMinima(unittest.TestCase):
    """Las versiones ya publicadas no leen los derechos: con una licencia parcial el servidor pide actualizar."""

    def test_reglas(self):
        self.assertFalse(D.needs_update(_TODO, "0.1.0"))      # COMPLETE (las de siempre): cualquier versión
        self.assertFalse(D.needs_update(_TODO, ""))
        self.assertTrue(D.needs_update(_DES, "0.12.2"))       # la última publicada sin derechos
        self.assertFalse(D.needs_update(_DES, D.VERSION_DERECHOS))
        self.assertFalse(D.needs_update(_DES, "0.12.10"))     # se compara por números, no por texto
        self.assertFalse(D.needs_update(_DES, "0.13"))
        self.assertTrue(D.needs_update(_DES, ""))             # sin versión = antigua
        self.assertTrue(D.needs_update({}, "0.12.2"))         # sin derechos también: abriría todo

    def test_la_version_de_la_app_ya_los_respeta(self):
        from version import __version__
        if D._ver(__version__) < D._ver(D.VERSION_DERECHOS):
            self.skipTest("aún sin subir la versión: el release que lleve entitlements debe ser ≥ VERSION_DERECHOS")
        self.assertFalse(D.needs_update(_DES, __version__))


class DerechosEnLaApp(unittest.TestCase):
    """Token v2 en license.py y entitlements.py, sin servidor."""
    SEED = bytes(range(32))

    def setUp(self):
        self.saved = LIC.PUBLIC_KEY
        LIC.PUBLIC_KEY = LIC.ed25519_public(self.SEED).hex()

    def tearDown(self):
        LIC.PUBLIC_KEY = self.saved

    def guardado(self, **extra):
        t = {"v": 1, "clave": "PF-X", "huella": LIC.fingerprint(), "estado": "activa", "titular": "Ana",
             "emitido": T0, "hasta": T0 + 7 * DIA, "producto": "escritorio", "licencia": "escritorio"}
        t.update(extra)
        return {"clave": "PF-X", "token": LIC.make_token(self.SEED, t), "visto": 0}

    def test_token_v1_es_acceso_completo(self):
        st = LIC.evaluate(self.guardado(), ahora=T0)
        self.assertTrue(st.ok)
        e = ENT.from_estado(st)
        self.assertTrue(e.legacy)
        self.assertEqual(e.environments(T0), list(D.ENVIRONMENTS))

    def test_token_v2_solo_lo_contratado(self):
        r = resolver([contrato("PF-DES", fin_periodo=T0 + 3 * DIA)])
        st = LIC.evaluate(self.guardado(v=2, derechos=r["derechos"], productos=r["productos"]), ahora=T0)
        self.assertTrue(st.ok)
        e = ENT.from_estado(st)
        self.assertEqual(e.environments(T0), ["graphics", "vector"])
        self.assertEqual(e.productos, {"PF-DES": T0 + 3 * DIA})
        # sin conexión, cada derecho caduca solo
        self.assertEqual(e.environments(T0 + 4 * DIA), [])
        st = LIC.evaluate(self.guardado(v=2, derechos=r["derechos"]), ahora=T0 + 4 * DIA)
        self.assertEqual((st.ok, st.codigo), (False, "sin_productos"))

    def test_token_v2_sin_productos(self):
        st = LIC.evaluate(self.guardado(v=2, derechos={}, productos={}), ahora=T0)
        self.assertEqual((st.ok, st.codigo), (False, "sin_productos"))
        self.assertEqual(ENT.from_estado(st).environments(T0), [])

    def test_no_se_pueden_anadir_derechos_al_token(self):
        d = self.guardado(v=2, derechos={D.GRAPHICS: None}, productos={})
        p, s = d["token"].split(".")
        data = json.loads(LIC._b64d(p))
        data["derechos"][D.EVENTS] = None
        d["token"] = LIC._b64e(json.dumps(data).encode()) + "." + s
        self.assertEqual(LIC.evaluate(d, ahora=T0).codigo, "sin_licencia")


if __name__ == "__main__":
    unittest.main()
