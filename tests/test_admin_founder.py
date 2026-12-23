"""Founders desde el panel de David (D-272): el correo igual que el de la función admin, el recorrido contra la 011
en Postgres (si hay Docker) y la pestaña con datos falsos (y su captura)."""
from __future__ import annotations

import datetime as dt
import json
import os
import shutil
import subprocess
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import admin_licencias_founder as AF  # noqa: E402

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class Correo(unittest.TestCase):
    def test_huella_y_token(self):
        t, h = AF.nuevo_token()
        self.assertEqual(len(t), 43)
        self.assertEqual(h, AF.huella(t))
        self.assertRegex(h, "^[0-9a-f]{64}$")

    @unittest.skipUnless(shutil.which("node"), "sin Node")
    def test_mismo_texto_que_la_funcion(self):
        casos = [dict(para="ana@ejemplo.test", enlace="https://x/founder?t=abc", nombres=["PHOOTFLOW DESIGN"],
                      hasta=None, caduca="2027-01-06T10:00:00Z"),
                 dict(para="b@ejemplo.test", enlace="https://x/founder?t=d", nombres=["Todo PhootFlow"],
                      hasta="2028-01-01T00:00:00Z", caduca="2026-12-31T23:30:00Z")]
        js = ("import { invitacionFounder } from './servidor_licencias/functions/_shared/correo.ts';"
              f"console.log(JSON.stringify({json.dumps(casos)}.map(invitacionFounder)));")
        r = subprocess.run(["node", "--input-type=module", "-e", js], cwd=RAIZ, capture_output=True, text=True,
                           encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout), [AF.mensaje(**c) for c in casos])

    def test_opciones(self):
        f = AF.Founders(lambda *_: None)
        with self.assertRaises(AF.ErrorFounder):
            f._opciones([])
        with self.assertRaises(AF.ErrorFounder):
            f._opciones(["todo", "PF-DES"])
        with self.assertRaises(AF.ErrorFounder):
            f.invitar("no-es-un-correo", ["PF-DES"])


try:
    from tests.licencias_pg import Pg, PgError, available
    SKIP = available()
except Exception as e:  # pragma: no cover
    SKIP = f"sin Postgres: {e}"


def _lit(v):
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, list):
        return "array[" + ", ".join("'" + str(x).replace("'", "''") + "'" for x in v) + "]::text[]"
    if isinstance(v, (dict,)):
        return "'" + json.dumps(v).replace("'", "''") + "'::jsonb"
    return "'" + str(v).replace("'", "''") + "'"


@unittest.skipIf(SKIP, SKIP)
class ContraPostgres(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pg = Pg("pf-licencias-founder-panel")
        try:
            cls.pg.start()
        except RuntimeError as e:
            raise unittest.SkipTest(str(e))
        cls.pg.base(hasta="011")

    @classmethod
    def tearDownClass(cls):
        cls.pg.stop()

    def rpc(self, fn, args):
        out = self.pg.sql(f"select coalesce(licencia.{fn}(" + ", ".join(f"{k} => {_lit(v)}" for k, v in args.items())
                          + ")::text, 'null')")
        return json.loads(out)

    def test_recorrido(self):
        f = AF.Founders(self.rpc, web="https://cuenta.test", quien="admin:david")
        uid = self.pg.user()
        correo = self.pg.sql(f"select email from auth.users where id = '{uid}'")
        inv, m = f.invitar(correo, ["PF-DES"], None, "amiga fotógrafa")
        self.assertEqual(m["para"], correo)
        token = m["texto"].split("/founder?t=")[1].split()[0]
        r = json.loads(self.pg.sql(f"select licencia.founder_aceptar('{uid}', '{AF.huella(token)}')"))
        self.assertFalse(r["ya"])
        f.cambiar(inv["id"], [AF.TODO], None, True)
        self.assertEqual(f.lista()[0]["nombres"], ["Todo PhootFlow"])
        f.retirar(inv["id"])
        acciones = [h["accion"] for h in f.ver(inv["id"])["historial"]]
        self.assertEqual(acciones, ["founder_invitar", "founder_aceptar", "founder_cambiar", "founder_retirar"])
        self.assertEqual(self.pg.sql(f"select count(*) from public.admin_auditoria where objeto = 'founder:{inv['id']}'"),
                         "3")
        # reenviar una pendiente: el enlace anterior deja de valer
        u2 = self.pg.user()
        c2 = self.pg.sql(f"select email from auth.users where id = '{u2}'")
        inv2, m1 = f.invitar(c2, ["PF-PHO"], (dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=90)).isoformat())
        _, m2 = f.reenviar(inv2["id"])
        viejo = m1["texto"].split("/founder?t=")[1].split()[0]
        with self.assertRaises(PgError):
            self.pg.sql(f"select licencia.founder_aceptar('{u2}', '{AF.huella(viejo)}')")


class FalsoFounders:
    def __init__(self, rows):
        self.rows = rows

    def disponible(self):
        return True

    def lista(self):
        return self.rows


CAT = {"productos": {
    "PF-PHO": {"codigo": "PF-PHO", "nombre": "PHOOTFLOW PHOTOGRAPHY", "categoria": "principal", "orden": 1},
    "PF-DES": {"codigo": "PF-DES", "nombre": "PHOOTFLOW DESIGN", "categoria": "principal", "orden": 2},
    "PF-FSH": {"codigo": "PF-FSH", "nombre": "PHOOTFLOW FASHION", "categoria": "principal", "orden": 3},
    "PF-CRV": {"codigo": "PF-CRV", "nombre": "PHOOTFLOW CREATIVE", "categoria": "principal", "orden": 4},
    "PF-ALL": {"codigo": "PF-ALL", "nombre": "PHOOTFLOW COMPLETE", "categoria": "principal", "orden": 5},
    "WS-TATTOO": {"codigo": "WS-TATTOO", "nombre": "TATTOO STUDIO", "categoria": "workspace", "orden": 10},
    "WS-SPORTS": {"codigo": "WS-SPORTS", "nombre": "SPORTS STUDIO", "categoria": "workspace", "orden": 11},
    "WS-DTF": {"codigo": "WS-DTF", "nombre": "DTF PRODUCTION", "categoria": "workspace", "orden": 12},
    "WS-NIGHTLIFE": {"codigo": "WS-NIGHTLIFE", "nombre": "NIGHTLIFE STUDIO", "categoria": "workspace", "orden": 13}}}

FILAS = [
    {"id": "1", "correo": "laura.fotos@ejemplo.test", "estado": "aceptada", "nombres": ["Todo PhootFlow"],
     "opciones": ["todo"], "hasta": None, "creada": "2026-12-20T10:00:00Z", "aceptada": "2026-12-21T09:00:00Z",
     "nota": "beta desde el principio"},
    {"id": "2", "correo": "estudio.norte@ejemplo.test", "estado": "aceptada",
     "nombres": ["PHOOTFLOW DESIGN", "TATTOO STUDIO"], "opciones": ["PF-DES", "WS-TATTOO"],
     "hasta": "2027-06-30T23:59:00Z", "creada": "2026-12-21T12:00:00Z", "aceptada": "2026-12-22T08:00:00Z",
     "nota": "tatuadora, prueba Tattoo"},
    {"id": "3", "correo": "marc.deporte@ejemplo.test", "estado": "pendiente",
     "nombres": ["PHOOTFLOW PHOTOGRAPHY", "SPORTS STUDIO"], "opciones": ["PF-PHO", "WS-SPORTS"], "hasta": None,
     "creada": "2026-12-23T09:30:00Z", "caduca": "2027-01-06T09:30:00Z", "envios": 1, "nota": "club de fútbol"},
    {"id": "4", "correo": "ana.bodas@ejemplo.test", "estado": "pendiente", "vencida": True,
     "nombres": ["PHOOTFLOW PHOTOGRAPHY"], "opciones": ["PF-PHO"], "hasta": None,
     "creada": "2026-12-01T09:30:00Z", "caduca": "2026-12-15T09:30:00Z", "envios": 2, "nota": ""},
    {"id": "5", "correo": "pablo@ejemplo.test", "estado": "retirada", "nombres": ["PHOOTFLOW DESIGN"],
     "opciones": ["PF-DES"], "hasta": None, "creada": "2026-11-10T09:30:00Z", "nota": "dejó de usarlo"},
]


class FalsoAdmin:
    """Ningún método: si la ventana intentara hablar con Supabase, AttributeError (nunca el servidor de David)."""


class Pestana(unittest.TestCase):
    def setUp(self):
        from unittest import mock

        import admin_licencias as AL
        from PySide6.QtWidgets import QMessageBox

        def nunca(*a, **k):
            raise AssertionError(f"la prueba no puede leer admin.env ni conectar: {a}")

        def aviso(_parent, titulo, texto, *a, **k):        # un modal en offscreen se queda esperando para siempre
            raise AssertionError(f"aviso inesperado «{titulo}»: {texto}")

        for p in (mock.patch.object(AL, "service_key", nunca), mock.patch.object(AL, "Admin", nunca),
                  mock.patch.object(QMessageBox, "warning", aviso), mock.patch.object(QMessageBox, "critical", aviso),
                  mock.patch.object(QMessageBox, "question", aviso), mock.patch.object(QMessageBox, "information", aviso)):
            p.start()
            self.addCleanup(p.stop)

    def test_pestana_y_captura(self):
        import admin_licencias_founder_gui as AFG
        import admin_licencias_gui as G
        app = G.make_app()
        w = G.AdminWindow(FalsoAdmin())
        w.founders_tab._f = FalsoFounders(FILAS)
        w.founders_tab.set_catalogo(CAT)
        w.tabs.setTabVisible(3, True)
        w.tabs.setCurrentIndex(3)
        w.resize(1180, 640)
        t = w.founders_tab
        self.assertEqual(t.t.rowCount(), 5)
        self.assertEqual(t.t.item(3, 1).text(), "invitación caducada")
        self.assertEqual(t.t.item(0, 3).text(), "indefinido")
        self.assertIn("2 founders · 2 invitaciones", t.resumen.text())
        t.t.selectRow(2)
        self.assertTrue(t.b_reenviar.isEnabled())
        t.t.selectRow(4)
        self.assertFalse(t.b_retirar.isEnabled())
        self.assertTrue(t.b_hist.isEnabled())
        t.t.selectRow(1)
        d = AFG.InvitarDialog(w, CAT, FILAS[1])
        self.assertEqual(d.opciones.value(), ["PF-DES", "WS-TATTOO"])
        self.assertFalse(d.hasta.sin.isChecked())
        n = AFG.InvitarDialog(w, CAT)
        n.correo.setText("nueva@ejemplo.test")
        n.opciones.todo.setChecked(True)
        self.assertEqual(n.datos()["opciones"], ["todo"])
        self.assertIsNone(n.datos()["hasta"])
        carpeta = os.environ.get("PF_CAPTURAS")
        if carpeta:
            w.show()
            app.processEvents()
            w.grab().save(os.path.join(carpeta, "founders_lista.png"))
            n.correo.setText("")
            n.opciones.todo.setChecked(False)
            n.opciones.casillas["PF-DES"].setChecked(True)
            n.opciones.casillas["WS-TATTOO"].setChecked(True)
            n.nota_e.setText("tatuadora, prueba Tattoo")
            n.correo.setText("estudio.norte@ejemplo.test")
            n.adjustSize()
            n.show()
            app.processEvents()
            n.grab().save(os.path.join(carpeta, "founders_invitar.png"))
            m = AF.mensaje("estudio.norte@ejemplo.test", "https://cuenta.phootflow.com/founder?t=" + "x" * 43,
                           ["PHOOTFLOW DESIGN", "TATTOO STUDIO"], "2027-06-30T23:59:00Z", "2027-01-06T09:30:00Z")
            md = AFG.MensajeDialog(w, m)
            md.show()
            app.processEvents()
            md.grab().save(os.path.join(carpeta, "founders_correo.png"))
        w.close()


if __name__ == "__main__":
    unittest.main()
