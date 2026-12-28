"""026 · backoffice ampliado, pieza 3 (D-492): Inicio, sobre un Postgres de verdad (Docker en WSL)."""
import json
import unittest
import uuid

from tests.licencias_pg import Pg


class BackofficeInicio026(unittest.TestCase):
    pg: Pg

    @classmethod
    def setUpClass(cls):
        cls.pg = Pg("pf-backoffice-026")
        try:
            cls.pg.start()
        except RuntimeError as e:
            raise unittest.SkipTest(str(e))
        cls.pg.base(hasta="014")
        cls.pg.apply("025_backoffice_pagos.sql")
        cls.pg.apply("026_backoffice_inicio.sql")
        cls.pg.apply("026_backoffice_inicio.sql")                # idempotente

    @classmethod
    def tearDownClass(cls):
        cls.pg.stop()

    def sql(self, q):
        return self.pg.sql(q)

    def inicio(self):
        return json.loads(self.sql("select licencia.admin_inicio()"))

    def cuenta(self):
        return self.sql(f"insert into auth.users (email, encrypted_password, email_confirmed_at) values "
                        f"('c{uuid.uuid4().hex[:8]}@ejemplo.test', 'x', now()) returning id")

    def suscripcion(self, estado, gracia=None, cancelar=False):
        uid = self.cuenta()
        lic = self.sql(f"insert into public.licencias (clave, cuenta_id) values "
                       f"('PF-{uuid.uuid4().hex[:12].upper()}', '{uid}') returning id")
        self.sql(f"insert into public.suscripciones (ref, licencia_id, estado, cancelar_al_final, periodo_fin) values "
                 f"('sub_{uuid.uuid4().hex[:10]}', '{lic}', '{estado}', {str(cancelar).lower()}, now() + interval '9 days')")
        if gracia is not None:
            comp = self.sql("select id from public.composiciones where producto = 'PF-PHO' order by version desc limit 1")
            self.sql(f"insert into public.contrataciones (licencia_id, producto, composicion_id, estado, gracia_hasta, origen, "
                     f"ref_proveedor) values ('{lic}', 'PF-PHO', '{comp}', 'impagada', now() + interval '{gracia} days', "
                     f"'stripe', 'si_{uuid.uuid4().hex[:8]}')")
        return uid

    def test_recorrido(self):
        antes = self.inicio()
        self.assertEqual(antes["avisos_stripe"]["n"], 0)                 # sin la función pagos: nada ha llegado
        self.assertIsNone(antes["avisos_stripe"]["ultimo"])
        self.suscripcion("active")
        self.suscripcion("active", cancelar=True)
        self.suscripcion("past_due", gracia=4)
        self.suscripcion("past_due", gracia=9)
        self.sql("insert into public.pagos_eventos (id, tipo, error) values ('evt_mal', 'invoice.paid', 'precio_desconocido')")
        self.sql("insert into public.pagos_eventos (id, tipo, procesado) values ('evt_bien', 'invoice.paid', now())")
        self.sql("insert into public.pagos_eventos (id, tipo) values ('evt_nuevo', 'invoice.paid')")    # aún no: no cuenta
        borra = self.cuenta()
        self.sql(f"update public.perfiles set estado = 'DEACTIVATION_PENDING', baja_efectiva = now() + interval '20 days' "
                 f"where id = '{borra}'")
        self.sql("insert into public.founder_invitaciones (correo, opciones, huella, caduca, creada_por) values "
                 "('f1@ejemplo.test', '{todo}', repeat('a', 64), now() + interval '3 days', 'x'), "
                 "('f2@ejemplo.test', '{todo}', repeat('b', 64), now() + interval '30 days', 'x')")
        r = self.inicio()
        self.assertEqual(r["impagos"]["n"], 2)
        self.assertEqual(self.sql(f"select '{r['impagos']['primero']}'::timestamptz < now() + interval '5 days'"), "t")
        self.assertEqual(r["avisos_atascados"]["n"], 1)
        self.assertEqual(r["avisos_stripe"]["n"], 3)
        self.assertEqual(r["borrados"]["n"], 1)
        self.assertEqual(r["invitaciones"]["n"], 1)                     # la de 30 días no caduca esta semana
        a = r["asi_va"]
        self.assertEqual(a["cuentas"] - antes["asi_va"]["cuentas"], 5)
        self.assertEqual(a["de_pago"] - antes["asi_va"]["de_pago"], 4)
        self.assertEqual((a["al_dia"], a["impago"], a["se_van"]), (1, 2, 1))
        self.assertEqual(r["disputas"]["n"], 0)

    def test_solo_service_role(self):
        self.assertEqual(self.sql("select has_function_privilege('authenticated', 'licencia.admin_inicio()', 'execute')"), "f")

    def test_vuelta_atras(self):
        self.pg.apply("026_backoffice_inicio_down.sql")
        try:
            self.assertEqual(self.sql("select count(*) from pg_proc where proname = 'admin_inicio'"), "0")
        finally:
            self.pg.apply("026_backoffice_inicio.sql")


if __name__ == "__main__":
    unittest.main()
