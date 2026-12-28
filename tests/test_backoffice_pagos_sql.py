"""025 · backoffice ampliado, pieza 2 (D-492): Pagos, sobre un Postgres de verdad (Docker en WSL)."""
import json
import unittest
import uuid

from tests.licencias_pg import Pg, PgError


class BackofficePagos025(unittest.TestCase):
    pg: Pg

    @classmethod
    def setUpClass(cls):
        cls.pg = Pg("pf-backoffice-025")
        try:
            cls.pg.start()
        except RuntimeError as e:
            raise unittest.SkipTest(str(e))
        cls.pg.base(hasta="014")
        cls.pg.apply("025_backoffice_pagos.sql")
        cls.pg.apply("025_backoffice_pagos.sql")                # idempotente

    @classmethod
    def tearDownClass(cls):
        cls.pg.stop()

    def sql(self, q):
        return self.pg.sql(q)

    def j(self, q):
        return json.loads(self.sql(q))

    def cliente(self, tag, estado="active", cancelar=False, importe=1295, factura="paid", gracia_dias=None,
                devuelto=0, reembolsada=False):
        """Una cuenta con su licencia, su suscripción, una factura y (si es impago) una contratación impagada."""
        correo = f"{tag}{uuid.uuid4().hex[:6]}@ejemplo.test"
        uid = self.sql(f"insert into auth.users (email, encrypted_password, email_confirmed_at) values "
                       f"('{correo}', 'x', now()) returning id")
        lic = self.sql(f"insert into public.licencias (clave, cuenta_id) values "
                       f"('PF-{uuid.uuid4().hex[:12].upper()}', '{uid}') returning id")
        ref = "sub_" + uuid.uuid4().hex[:12]
        sus = self.sql(f"insert into public.suscripciones (ref, licencia_id, estado, cancelar_al_final, periodo_fin, "
                       f"reembolsada) values ('{ref}', '{lic}', '{estado}', {str(cancelar).lower()}, "
                       f"now() + interval '20 days', {'now()' if reembolsada else 'null'}) returning id")
        fac = self.sql(f"insert into public.facturas (ref, cargo, suscripcion_ref, licencia_id, importe_cent, moneda, "
                       f"estado, emitida) values ('in_{uuid.uuid4().hex[:10]}', 'ch_{uuid.uuid4().hex[:10]}', '{ref}', "
                       f"'{lic}', {importe}, 'eur', '{factura}', now()) returning id")
        if devuelto:
            self.sql(f"insert into public.devoluciones (factura_id, importe_cent, total) values ('{fac}', {devuelto}, "
                     f"{str(devuelto >= importe).lower()})")
        if gracia_dias is not None:
            comp = self.sql("select id from public.composiciones where producto = 'PF-PHO' order by version desc limit 1")
            self.sql(f"insert into public.contrataciones (licencia_id, producto, composicion_id, estado, gracia_hasta, "
                     f"origen, ref_proveedor) values ('{lic}', 'PF-PHO', '{comp}', 'impagada', "
                     f"now() + interval '{gracia_dias} days', 'stripe', 'si_{uuid.uuid4().hex[:8]}')")
        return {"uid": uid, "lic": lic, "sus": sus, "ref": ref, "fac": fac, "correo": correo}

    def pagos(self, texto, filtro="todos"):
        return self.j(f"select licencia.admin_pagos('{texto}', '{filtro}', 0, 50)")

    def test_lista_con_estados_en_palabras(self):
        t = "p" + uuid.uuid4().hex[:5]
        al = self.cliente(t + "a")
        im = self.cliente(t + "b", estado="past_due", factura="open", gracia_dias=6)
        ca = self.cliente(t + "c", cancelar=True)
        de = self.cliente(t + "d", devuelto=1295, reembolsada=True)
        r = self.pagos(t)
        vistas = {f["suscripcion"]: f["vista"] for f in r["filas"]}
        self.assertEqual(vistas, {al["sus"]: "al_dia", im["sus"]: "impago", ca["sus"]: "cancelado", de["sus"]: "devuelto"})
        self.assertEqual(r["filas"][0]["suscripcion"], im["sus"])                      # el impago, arriba
        self.assertEqual(r["cuantas"], {"todos": 4, "al_dia": 1, "impago": 1, "cancelado": 1, "devuelto": 1, "se_van": 1})
        f = next(x for x in r["filas"] if x["vista"] == "impago")
        self.assertEqual(f["importe_cent"], 1295)
        self.assertIsNotNone(f["gracia_hasta"])
        self.assertEqual([x["suscripcion"] for x in self.pagos(t, "devuelto")["filas"]], [de["sus"]])
        self.assertEqual(self.pagos(t, "otro")["filas"], [])

    def test_ficha(self):
        c = self.cliente("ficha", devuelto=500)
        f = self.j(f"select licencia.admin_pago('{c['sus']}')")
        self.assertEqual(f["vista"], "devuelto")                                      # parcial: también se ve
        self.assertEqual(f["facturas"][0]["devuelto_cent"], 500)
        self.assertTrue(f["facturas"][0]["con_cargo"])
        self.assertNotIn("cargo", f["facturas"][0])                                   # el ch_… no sale
        self.assertEqual(f["devoluciones"][0]["importe_cent"], 500)
        self.assertEqual(self.sql(f"select licencia.admin_pago('{uuid.uuid4()}') is null"), "t")

    def test_dar_mas_dias(self):
        c = self.cliente("dias", estado="past_due", factura="open", gracia_dias=2)
        antes = self.sql(f"select gracia_hasta from public.contrataciones where licencia_id = '{c['lic']}'")
        r = self.j(f"select licencia.admin_mas_dias('{c['sus']}', 7, 'admin:x')")
        self.assertEqual(self.sql(f"select gracia_hasta = '{antes}'::timestamptz + interval '7 days' "
                                  f"from public.contrataciones where licencia_id = '{c['lic']}'"), "t")
        self.assertEqual(r["licencia"], c["lic"])
        self.assertEqual(self.sql(f"select count(*) from public.historial where licencia_id = '{c['lic']}' "
                                  f"and accion = 'gracia_alargada'"), "1")
        for dias in (0, 31):
            with self.assertRaisesRegex(PgError, "peticion"):
                self.sql(f"select licencia.admin_mas_dias('{c['sus']}', {dias}, 'x')")

    def test_mas_dias_ya_vencida_cuenta_desde_ahora(self):
        c = self.cliente("vencida", estado="past_due", gracia_dias=-3)
        self.sql(f"select licencia.admin_mas_dias('{c['sus']}', 5, 'x')")
        self.assertEqual(self.sql(f"select gracia_hasta between now() + interval '4 days 23 hours' and now() + "
                                  f"interval '5 days 1 hour' from public.contrataciones where licencia_id = '{c['lic']}'"),
                         "t")

    def test_sin_impago_no_se_dan_dias(self):
        c = self.cliente("aldia")
        with self.assertRaisesRegex(PgError, "no_impagada"):
            self.sql(f"select licencia.admin_mas_dias('{c['sus']}', 5, 'x')")
        with self.assertRaisesRegex(PgError, "no_existe"):
            self.sql(f"select licencia.admin_mas_dias('{uuid.uuid4()}', 5, 'x')")

    def test_la_gracia_dada_sobrevive_al_siguiente_aviso(self):
        """pago_aplicar_suscripcion conserva la gracia que ya hay (coalesce): Stripe no la pisa al reintentar."""
        src = self.sql("select prosrc from pg_proc where proname = 'pago_aplicar_suscripcion'")
        self.assertIn("coalesce(c.gracia_hasta", src)

    def test_solo_service_role(self):
        for f in ("admin_pagos(text, text, integer, integer)", "admin_pago(uuid)", "admin_mas_dias(uuid, integer, text)",
                  "admin_pagos_base()"):
            self.assertEqual(self.sql(f"select has_function_privilege('authenticated', 'licencia.{f}', 'execute')"), "f")

    def test_vuelta_atras(self):
        pg = Pg("pf-backoffice-025b")
        try:
            pg.start()
        except RuntimeError as e:
            raise unittest.SkipTest(str(e))
        try:
            pg.base(hasta="014")
            pg.apply("025_backoffice_pagos.sql")
            pg.apply("025_backoffice_pagos_down.sql")
            self.assertEqual(pg.sql("select count(*) from pg_proc where proname in ('admin_pagos', 'admin_pago', 'admin_pagos_base', 'admin_pago_estado') "
                                    "or proname = 'admin_mas_dias'"), "0")
        finally:
            pg.stop()


if __name__ == "__main__":
    unittest.main()
