"""Administración comercial (fase 4): catálogo, versiones, planes, contrataciones, concesiones e historial,
contra un PostgREST falso en memoria con las tablas de la migración 003. Y la ventana, sin red."""
import datetime as dt
import io
import json
import os
import sys
import unittest
import urllib.error
import urllib.parse
import uuid

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401  (offscreen + fuentes de Windows)

import admin_licencias as AL  # noqa: E402
import admin_licencias_comercial as AC  # noqa: E402
import derechos as D  # noqa: E402

UTC = dt.timezone.utc


def iso(dias=0):
    return (dt.datetime.now(UTC) + dt.timedelta(days=dias)).isoformat()


DEFAULTS = {
    "licencias": lambda: {"estado": "activa", "producto": "escritorio", "max_equipos": 1, "dias_offline": 7,
                          "caduca": None, "email": "", "notas": "", "creada": iso(), "origen": "manual"},
    "productos": lambda: {"activo": True, "vendible": False, "requiere": [], "orden": 0, "descripcion": "",
                          "stripe_product": None},
    "composiciones": lambda: {"nota": "", "creada": iso()},
    "workspace_compatibles": lambda: {},
    "planes": lambda: {"activo": True, "moneda": "EUR", "nombre": "", "stripe_price": None, "creado": iso()},
    "contrataciones": lambda: {"estado": "activa", "inicio": iso(), "fin_periodo": None, "gracia_hasta": None,
                               "cancelar_al_final": False, "plan_id": None, "origen": "manual", "motivo": "",
                               "ref_proveedor": None, "creada": iso(), "cambiada": iso()},
    "concesiones": lambda: {"desde": iso(), "hasta": None, "creada": iso()},
    "historial": lambda: {"cuando": iso()},
    "derechos": lambda: {"activo": True, "descripcion": ""},
    "equipos": lambda: {},
}
IDS = {"licencias", "composiciones", "planes", "contrataciones", "concesiones", "equipos"}


class Resp:
    def __init__(self, obj):
        self.raw = json.dumps(obj).encode()

    def read(self):
        return self.raw

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class FakeRest:
    """Lo justo de PostgREST: eq, neq, is.null, ilike, order, limit, select con equipos(*)."""

    def __init__(self, migrada=True):
        self.t = {k: [] for k in ("licencias", "equipos")}
        self.n = 0
        if migrada:
            for k in DEFAULTS:
                self.t.setdefault(k, [])
            self.sembrar()

    def sembrar(self):
        for c, tipo, desc in D.GRANTS:
            self.insert("derechos", {"codigo": c, "tipo": tipo, "descripcion": desc})
        for c, n, cat, v, o, r, desc in D.CATALOGO_V1["productos"]:
            self.insert("productos", {"codigo": c, "nombre": n, "categoria": cat, "vendible": v, "orden": o,
                                      "requiere": list(r), "descripcion": desc})
        for p, g in D.CATALOGO_V1["composiciones"].items():
            self.insert("composiciones", {"producto": p, "version": 1, "derechos": list(g)})
        for w, ps in D.CATALOGO_V1["compatibles"].items():
            for p in ps:
                self.insert("workspace_compatibles", {"workspace": w, "producto": p})

    def insert(self, tabla, fila):
        r = {**DEFAULTS[tabla](), **{k: v for k, v in fila.items()}}
        for k, v in DEFAULTS[tabla]().items():  # null explícito = valor por defecto (como un default de SQL)
            if r.get(k) is None and k in fila and fila[k] is None and v is not None:
                r[k] = v
        if tabla in IDS:
            r.setdefault("id", str(uuid.uuid4()))
        if tabla == "historial":
            self.n += 1
            r["id"] = self.n
        if tabla == "composiciones":
            if any(x["producto"] == r["producto"] and x["version"] == r["version"] for x in self.t[tabla]):
                raise ValueError("duplicada")
            bad = [d for d in r["derechos"] if d not in {x["codigo"] for x in self.t["derechos"]}]
            if bad:
                raise ValueError("derecho desconocido")
        if tabla == "contrataciones":
            comp = next(c for c in self.t["composiciones"] if c["id"] == r["composicion_id"])
            assert comp["producto"] == r["producto"], "FK (composicion_id, producto)"
        self.t[tabla].append(r)
        return r

    @staticmethod
    def _match(row, filtros):
        for col, op, val in filtros:
            v = row.get(col)
            if op == "eq" and str(v) != val and not (isinstance(v, bool) and str(v).lower() == val):
                return False
            if op == "neq" and str(v) == val:
                return False
            if op == "is" and val == "null" and v is not None:
                return False
            if op == "ilike" and val.strip("*").lower() not in str(v or "").lower():
                return False
        return True

    def __call__(self, req, timeout=0):
        u = urllib.parse.urlsplit(req.full_url)
        tabla = u.path.split("/rest/v1/")[1]
        if tabla not in self.t:
            raise urllib.error.HTTPError(req.full_url, 404, "Not Found", {}, io.BytesIO(
                b'{"code":"PGRST205","message":"Could not find the table"}'))
        filtros, order, limit, embed = [], [], None, False
        for k, v in urllib.parse.parse_qsl(u.query, keep_blank_values=True):
            if k == "select":
                embed = "equipos(*)" in v
            elif k == "order":
                order = v.split(",")
            elif k == "limit":
                limit = int(v)
            else:
                op, _, val = v.partition(".")
                filtros.append((k, op, val))
        m = req.get_method()
        body = json.loads(req.data) if req.data else None
        if m == "POST":
            filas = body if isinstance(body, list) else [body]
            try:
                return Resp([self.insert(tabla, f) for f in filas])
            except ValueError as e:
                raise urllib.error.HTTPError(req.full_url, 409, "Conflict", {}, io.BytesIO(str(e).encode()))
        sel = [r for r in self.t[tabla] if self._match(r, filtros)]
        if m == "PATCH":
            for r in sel:
                r.update(body)
            return Resp(sel)
        if m == "DELETE":
            self.t[tabla] = [r for r in self.t[tabla] if r not in sel]
            return Resp([])
        for o in reversed(order):
            col, _, d = o.partition(".")
            sel = sorted(sel, key=lambda r: (r.get(col) is None, r.get(col) if r.get(col) is not None else 0),
                         reverse=d == "desc")
        if limit is not None:
            sel = sel[:limit]
        if embed:
            sel = [{**r, "equipos": [e for e in self.t["equipos"] if e.get("licencia_id") == r["id"]]} for r in sel]
        return Resp(sel)


def montar(migrada=True):
    db = FakeRest(migrada)
    adm = AL.Admin("https://x.supabase.co", "sb_secret_prueba", db)
    return db, adm, AC.Comercial(adm, quien="prueba")


def envs(r):
    return {g.split(".")[1] for g in r["derechos"] if g in D.ENV_GRANTS}


class Comercial(unittest.TestCase):
    def setUp(self):
        self.db, self.adm, self.com = montar()
        self.lic = self.adm.create("Ana")

    def acciones(self):
        return [h["accion"] for h in self.db.t["historial"]]

    def test_sin_migracion_no_esta_disponible(self):
        _, _, com = montar(migrada=False)
        self.assertFalse(com.disponible())
        self.assertTrue(self.com.disponible())

    def test_catalogo_leido_es_el_v1(self):
        cat = self.com.catalogo()
        for p in ("PF-PHO", "PF-DES", "PF-FSH", "PF-CRV", "PF-ALL", "WS-TATTOO", "WS-CELEBRATION"):
            self.assertEqual(D.current_composition(cat, p)["derechos"], D.CATALOGO_V1["composiciones"][p])
        self.assertEqual(D.workspace_offer(cat, "WS-TATTOO"), {"PF-DES": "opcional", "PF-ALL": "incluido"})

    def test_contratar_y_derechos_efectivos(self):
        self.assertEqual(self.com.efectivos(self.lic)["derechos"], {})
        c, avisos = self.com.contratar(self.lic, "PF-DES", fin_periodo=iso(30))
        self.assertEqual(avisos, [])
        r = self.com.efectivos(self.lic)
        self.assertEqual(envs(r), {"graphics", "vector"})
        self.assertIn("contratar", self.acciones())
        h = self.com.historial(self.lic)
        self.assertEqual((h[0]["accion"], h[0]["quien"]), ("contratar", "prueba"))
        self.assertIn("GRAPHICS", AC.resumen_derechos(r))

    def test_contratar_fashion_teniendo_design_avisa(self):
        self.com.contratar(self.lic, "PF-DES")
        _, avisos = self.com.contratar(self.lic, "PF-FSH")
        self.assertTrue(any("PF-DES" in a for a in avisos), avisos)

    def test_cuatro_productos_sugiere_complete_y_pasar(self):
        for p in ("PF-PHO", "PF-DES", "PF-FSH"):
            self.com.contratar(self.lic, p)
        _, avisos = self.com.contratar(self.lic, "PF-CRV", fin_periodo=iso(20))
        self.assertTrue(any("COMPLETE" in a for a in avisos), avisos)
        nueva, retiradas = self.com.pasar_a_complete(self.lic)
        self.assertEqual(nueva["producto"], "PF-ALL")
        self.assertEqual(len(retiradas), 4)
        por = {c["producto"]: c for c in self.com.contrataciones(self.lic)}
        self.assertEqual(por["PF-PHO"]["estado"], "terminada")  # sin fin: se termina ya
        self.assertTrue(por["PF-CRV"]["cancelar_al_final"])     # con fin: hasta su fecha, sin renovar
        self.assertEqual(por["PF-CRV"]["estado"], "activa")
        r = self.com.efectivos(self.lic)
        self.assertEqual(envs(r), set(D.ENVIRONMENTS))
        self.assertIn(D.WS_TATTOO_ACCESS, r["derechos"])
        self.assertFalse(r["sugerir_complete"])

    def test_regla_tattoo_al_contratar(self):
        with self.assertRaisesRegex(AC.ErrorComercial, "PF-DES"):
            self.com.contratar(self.lic, "WS-TATTOO")  # sin DESIGN
        self.com.contratar(self.lic, "PF-FSH")
        with self.assertRaises(AC.ErrorComercial):
            self.com.contratar(self.lic, "WS-TATTOO")  # FASHION SUITE no es compatible
        self.com.contratar(self.lic, "PF-DES")
        self.com.contratar(self.lic, "WS-TATTOO")
        self.assertIn(D.WS_TATTOO_ACCESS, self.com.efectivos(self.lic)["derechos"])
        otra = self.adm.create("Eva")
        self.com.contratar(otra, "PF-ALL")
        with self.assertRaisesRegex(AC.ErrorComercial, "dos veces"):
            self.com.contratar(otra, "WS-TATTOO")  # COMPLETE ya lo incluye
        _, avisos = self.com.contratar(otra, "WS-TATTOO", forzar=True)
        self.assertTrue(avisos)
        self.assertTrue(self.db.t["historial"][-1]["despues"]["forzar"])

    def test_versiones_y_migrar_clientes(self):
        self.com.contratar(self.lic, "PF-DES")
        self.db.insert("derechos", {"codigo": "vector.extra", "tipo": "funcion"})
        with self.assertRaisesRegex(AC.ErrorComercial, "desconocidos"):
            self.com.nueva_composicion("PF-DES", [D.GRAPHICS, "no.existe"])
        with self.assertRaisesRegex(AC.ErrorComercial, "No cambia"):
            self.com.nueva_composicion("PF-DES", D.CATALOGO_V1["composiciones"]["PF-DES"])
        v2 = self.com.nueva_composicion("PF-DES", [*D.CATALOGO_V1["composiciones"]["PF-DES"], "vector.extra"])
        self.assertEqual(v2["version"], 2)
        # el cliente sigue con lo que firmó hasta que se le pasa
        self.assertNotIn("vector.extra", self.com.efectivos(self.lic)["derechos"])
        otra = self.adm.create("Eva")
        self.com.contratar(otra, "PF-DES")  # las ventas nuevas, con la v2
        self.assertIn("vector.extra", self.com.efectivos(otra)["derechos"])
        self.assertEqual(self.com.migrar_clientes("PF-DES"), 1)
        self.assertIn("vector.extra", self.com.efectivos(self.lic)["derechos"])
        self.assertIn("migrar_version", self.acciones())
        # una versión que quita algo no se aplica sin «forzar»
        self.com.nueva_composicion("PF-DES", [D.GRAPHICS, D.VECTOR])
        with self.assertRaisesRegex(AC.ErrorComercial, "quita"):
            self.com.migrar_clientes("PF-DES")
        self.assertEqual(self.com.migrar_clientes("PF-DES", forzar=True), 2)
        self.assertNotIn(D.AI_VECTORIZATION, self.com.efectivos(self.lic)["derechos"])

    def test_planes_sin_cambiar_precio(self):
        self.assertEqual(self.com.planes(), [])  # no se inventan precios
        p = self.com.crear_plan("PF-DES", "mensual", 1990, stripe_price="price_123")
        self.assertEqual((p["precio_cent"], p["moneda"], p["activo"]), (1990, "EUR", True))
        with self.assertRaisesRegex(AC.ErrorComercial, "plan nuevo"):
            self.com.cambiar_plan(p, precio_cent=990)
        with self.assertRaises(AC.ErrorComercial):
            self.com.crear_plan("PF-DES", "semanal", 100)
        self.assertFalse(self.com.cambiar_plan(p, activo=False)["activo"])
        c, _ = self.com.contratar(self.lic, "PF-DES", plan_id=p["id"])
        self.assertEqual(c["plan_id"], p["id"])

    def test_impago_gracia_retirar(self):
        c, _ = self.com.contratar(self.lic, "PF-CRV", fin_periodo=iso(10))
        with self.assertRaisesRegex(AC.ErrorComercial, "gracia"):
            self.com.cambiar_contratacion(c, estado="impagada")
        with self.assertRaises(AC.ErrorComercial):
            self.com.cambiar_contratacion(c, producto="PF-ALL")
        c = self.com.cambiar_contratacion(c, estado="impagada", gracia_hasta=iso(3))
        r = self.com.efectivos(self.lic)
        self.assertIn("flow", envs(r))
        self.assertAlmostEqual(r["derechos"][D.FLOW], AC.iso_a_epoch(c["gracia_hasta"]), delta=1)
        c = self.com.cambiar_contratacion(c, estado="activa", gracia_hasta=None)
        self.assertTrue(self.com.retirar(c)["cancelar_al_final"])
        self.assertIn("flow", envs(self.com.efectivos(self.lic)))  # pagado hasta fin de periodo
        sinfin, _ = self.com.contratar(self.lic, "PF-PHO")
        self.assertEqual(self.com.retirar(sinfin)["estado"], "terminada")
        self.assertNotIn("events", envs(self.com.efectivos(self.lic)))

    def test_concesiones(self):
        with self.assertRaisesRegex(AC.ErrorComercial, "motivo"):
            self.com.conceder(self.lic, D.FLOW, " ")
        k = self.com.conceder(self.lic, D.FLOW, "heredado de PF-CRV", hasta=iso(30))
        r = self.com.efectivos(self.lic)
        self.assertEqual(envs(r), {"flow"})
        self.assertEqual(r["fuentes"][D.FLOW], [k["id"]])
        self.com.quitar_concesion(k)
        self.assertEqual(self.com.efectivos(self.lic, ahora=dt.datetime.now(UTC).timestamp() + 1)["derechos"], {})

    def test_nuevo_workspace_solo_con_datos(self):
        self.db.insert("derechos", {"codigo": "workspace.jewelry.access", "tipo": "workspace"})
        self.com.guardar_producto("ws-jewelry", nombre="JEWELRY STUDIO", categoria=D.WORKSPACE,
                                  requiere=[D.GRAPHICS, D.VECTOR])
        self.com.nueva_composicion("WS-JEWELRY", ["workspace.jewelry.access"])
        self.com.compatible("WS-JEWELRY", "PF-FSH")
        cat = self.com.catalogo()
        self.assertEqual(D.workspace_offer(cat, "WS-JEWELRY"), {"PF-FSH": "opcional"})
        self.com.contratar(self.lic, "PF-FSH")
        self.com.contratar(self.lic, "WS-JEWELRY")
        self.assertIn("workspace.jewelry.access", self.com.efectivos(self.lic)["derechos"])
        with self.assertRaisesRegex(AC.ErrorComercial, "categoría"):
            self.com.guardar_producto("WS-JEWELRY", categoria=D.PRINCIPAL)
        self.assertFalse(self.com.guardar_producto("WS-JEWELRY", activo=False)["activo"])
        with self.assertRaisesRegex(AC.ErrorComercial, "retirado"):
            self.com.contratar(self.adm.create("Eva"), "WS-JEWELRY")
        self.com.compatible("WS-JEWELRY", "PF-FSH", False)
        self.assertEqual(self.com.catalogo()["compatibles"], D.CATALOGO_V1["compatibles"])


class Ventana(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        import admin_licencias_comercial_gui as ACG
        import admin_licencias_gui as G
        from PySide6.QtWidgets import QMessageBox
        self.G, self.ACG = G, ACG
        self.saved = [(QMessageBox, n, getattr(QMessageBox, n)) for n in ("question", "information", "warning")]
        QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
        QMessageBox.information = staticmethod(lambda *a, **k: QMessageBox.Ok)
        self.avisos = []
        QMessageBox.warning = staticmethod(lambda *a, **k: (self.avisos.append(a[2]), QMessageBox.Yes)[1])
        self.dialogos = []

    def tearDown(self):
        for cls, n, f in self.saved:
            setattr(cls, n, f)
        for cls, f in self.dialogos:
            cls.exec = f

    def parchear(self, cls, fn):
        self.dialogos.append((cls, cls.exec))
        cls.exec = fn

    def test_sin_migracion_solo_licencias(self):
        db, adm, _ = montar(migrada=False)
        adm.create("Ana")
        w = self.G.AdminWindow(adm)
        w.reload()
        self.assertEqual(w.tabla.rowCount(), 1)
        self.assertFalse(w.tabs.isTabVisible(1) or w.tabs.isTabVisible(2))
        w.tabla.selectRow(0)
        self.assertFalse(w.contratacion.isEnabled())
        self.assertIn("migración 003", w.contratacion.efectivos.text())
        self.assertEqual(self.avisos, [])
        w.close()

    def test_alta_contratacion_catalogo_y_planes(self):
        db, adm, com = montar()
        w = self.G.AdminWindow(adm)
        w.reload()
        self.assertTrue(w.tabs.isTabVisible(1) and w.tabs.isTabVisible(2))
        n = len(D.CATALOGO_V1["productos"])   # crece con cada workspace nuevo
        self.assertEqual(w.cat_tab.t.rowCount(), n)
        tattoo = [w.cat_tab.t.item(i, 6).text() for i in range(n) if w.cat_tab.t.item(i, 0).text() == "WS-TATTOO"]
        self.assertEqual(tattoo, ["PF-DES: opcional, PF-ALL: incluido"])
        self.assertTrue(w.planes_tab.vacio.isVisible() or not w.isVisible())

        # nueva licencia de PC: por defecto contrata COMPLETE (como las de antes)
        self.parchear(self.G.LicenciaDialog, lambda d: (d.titular.setText("Eva"), 1)[-1])
        self.parchear(self.G.ClaveDialog, lambda d: 0)
        w.nueva()
        lic = next(r for r in db.t["licencias"] if r["titular"] == "Eva")
        self.assertEqual([c["producto"] for c in db.t["contrataciones"] if c["licencia_id"] == lic["id"]],
                         ["PF-ALL"])
        # el panel muestra los derechos de la licencia elegida
        w._select(lic["id"])
        self.assertEqual(w.contratacion.lic["id"], lic["id"])
        self.assertIn("EVENTS", w.contratacion.efectivos.text())
        self.assertEqual(w.contratacion.t.rowCount(), 1)
        self.assertFalse(w.contratacion.b_all.isEnabled())  # ya tiene COMPLETE

        # otra sin productos; añadir DESIGN y luego TATTOO desde el panel
        self.parchear(self.G.LicenciaDialog, lambda d: (d.titular.setText("Luis"),
                                                        d.prods["PF-ALL"].setChecked(False), 1)[-1])
        w.nueva()
        luis = next(r for r in db.t["licencias"] if r["titular"] == "Luis")
        w._select(luis["id"])
        self.assertIn("Sin derechos", w.contratacion.efectivos.text())

        def elegir(codigo):
            return lambda d: (d.prod.setCurrentIndex(d.prod.findData(codigo)), 1)[-1]
        self.parchear(self.ACG.AnadirDialog, elegir("PF-DES"))
        w.contratacion.anadir()
        self.ACG.AnadirDialog.exec = elegir("WS-TATTOO")
        w.contratacion.anadir()
        r = com.efectivos(luis)
        self.assertEqual(envs(r), {"graphics", "vector"})
        self.assertIn(D.WS_TATTOO_ACCESS, r["derechos"])
        self.assertIn("workspace.tattoo.access", w.contratacion.efectivos.text())
        # TATTOO otra vez: pagar dos veces → pregunta (sí) y queda forzado en el historial
        w.contratacion.anadir()
        self.assertTrue(db.t["historial"][-1]["despues"].get("forzar"))
        self.assertIn("WS-TATTOO", w.contratacion.efectivos.text())  # aviso de redundante

        # retirar DESIGN (sin fin: se termina ya) deja TATTOO latente
        w.contratacion.t.selectRow(0)
        w.contratacion.retirar()
        r = com.efectivos(luis)
        self.assertEqual(r["latentes"], [D.WS_TATTOO_ACCESS])
        self.assertIn("sin efecto", w.contratacion.efectivos.text())

        # pasar a COMPLETE desde el panel
        w.contratacion.complete()
        self.assertEqual(envs(com.efectivos(luis)), set(D.ENVIRONMENTS))

        # catálogo: nueva versión de COMPLETE desde el diálogo, y pasar a los clientes
        w.cat_tab.t.selectRow([w.cat_tab.t.item(i, 0).text() for i in range(6)].index("PF-ALL"))
        self.parchear(self.ACG.ComposicionDialog,
                      lambda d: (d.cbs[D.WS_TATTOO_ACCESS].setChecked(False), d.nota_txt.setText("TATTOO premium"),
                                 1)[-1])
        w.cat_tab.composicion()
        self.assertEqual(D.current_composition(w.catalogo, "PF-ALL")["version"], 2)
        w.cat_tab.t.selectRow([w.cat_tab.t.item(i, 0).text() for i in range(6)].index("PF-ALL"))
        w.cat_tab.migrar()  # quita TATTOO: avisa (warning) y, con «sí», lo hace
        self.assertTrue(any("quita" in a for a in self.avisos), self.avisos)

        # planes: alta con precio puesto por David
        self.parchear(self.ACG.PlanDialog, lambda d: (d.prod.setCurrentIndex(d.prod.findData("PF-DES")),
                                                      d.precio.setValue(19.9), 1)[-1])
        w.planes_tab.nuevo()
        self.assertEqual([(p["producto"], p["precio_cent"]) for p in db.t["planes"]], [("PF-DES", 1990)])
        self.assertEqual(w.planes_tab.t.rowCount(), 1)
        self.assertIn("19,90 EUR", w.planes_tab.t.item(0, 3).text())
        w.close()


    def test_alta_con_workspaces(self):
        db, adm, com = montar()
        cat = com.catalogo()
        # sin productos marcados nada se puede añadir; con DESIGN, TATTOO sí; COMPLETE ya los incluye
        self.assertEqual(set(AC.workspaces_al_alta(cat, []).values()), {"sin_producto"})
        e = AC.workspaces_al_alta(cat, ["PF-DES"])
        self.assertEqual(e["WS-TATTOO"], "opcional")
        self.assertEqual(e["WS-SPORTS"], "sin_producto")
        self.assertEqual(AC.workspaces_al_alta(cat, ["PF-ALL"])["WS-TATTOO"], "incluido")
        self.assertEqual(AC.workspaces_al_alta(cat, ["PF-PHO"])["WS-PORTRAIT"], "incluido")

        w = self.G.AdminWindow(adm)
        w.reload()
        d = self.G.LicenciaDialog(w, catalogo=w.catalogo)
        self.assertTrue(d.ws["WS-TATTOO"].isChecked() and not d.ws["WS-TATTOO"].isEnabled())  # PF-ALL marcado
        d.prods["PF-ALL"].setChecked(False)
        self.assertFalse(d.ws["WS-TATTOO"].isChecked() or d.ws["WS-TATTOO"].isEnabled())
        d.prods["PF-DES"].setChecked(True)
        self.assertTrue(d.ws["WS-TATTOO"].isEnabled())
        d.ws["WS-TATTOO"].setChecked(True)
        d.titular.setText("Marta")
        self.assertEqual(d.datos()["contrata"], ["PF-DES", "WS-TATTOO"])
        d.prods["PF-DES"].setChecked(False)  # sin el producto, el workspace se desmarca solo
        self.assertNotIn("WS-TATTOO", d.datos()["contrata"])
        d.close()

        # alta de verdad: DESIGN + TATTOO, en ese orden y hasta la misma fecha
        def rellenar(d):
            d.titular.setText("Marta")
            d.prods["PF-ALL"].setChecked(False)
            d.prods["PF-DES"].setChecked(True)
            d.ws["WS-TATTOO"].setChecked(True)
            return 1
        self.parchear(self.G.LicenciaDialog, rellenar)
        self.parchear(self.G.ClaveDialog, lambda d: 0)
        w.nueva()
        marta = next(r for r in db.t["licencias"] if r["titular"] == "Marta")
        self.assertEqual([c["producto"] for c in db.t["contrataciones"] if c["licencia_id"] == marta["id"]],
                         ["PF-DES", "WS-TATTOO"])
        r = com.efectivos(marta)
        self.assertEqual(envs(r), {"graphics", "vector"})
        self.assertIn(D.WS_TATTOO_ACCESS, r["derechos"])
        self.assertEqual(r["latentes"], [])
        self.assertEqual(self.avisos, [])
        w.close()

if __name__ == "__main__":
    unittest.main()
