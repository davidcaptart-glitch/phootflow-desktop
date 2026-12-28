"""Migración 005 de LICENSING (licencia ↔ cuenta, equipos con bloqueo, liberar, prueba gratuita) en un Postgres
de verdad (tests/licencias_pg.py). Se salta sin Docker en WSL o sin la imagen.

Qué NO se prueba así: el Supabase de verdad (Auth, PostgREST, la versión de Postgres) ni la función `licencias`
desplegada: de ella se comprueba que lo que hace hoy con una clave sigue igual con la 005 aplicada.
"""
from __future__ import annotations

import json
import time
import unittest
import uuid
from pathlib import Path

from tests.licencias_pg import LEGADO, Pg, PgError, available, huella

SKIP = available()


@unittest.skipIf(SKIP, SKIP)
class Licencia005(unittest.TestCase):
    pg: Pg

    @classmethod
    def setUpClass(cls):
        cls.pg = Pg("pf-licencias-005")
        try:
            cls.pg.start()
        except RuntimeError as e:
            raise unittest.SkipTest(str(e))
        cls.pg.base(hasta="005")

    @classmethod
    def tearDownClass(cls):
        cls.pg.stop()

    def sql(self, t):
        return self.pg.sql(t)

    def equipo(self, lic, h, usuario=None, disp=None):
        u = f"'{usuario}'" if usuario else "null"
        d = f"'{disp}'" if disp else "null"
        return self.sql(f"select licencia.equipo('{lic}', '{h}', 'PC', '1.0', {u}, {d})")

    # ---- aplicar y deshacer
    def test_idempotente_y_down(self):
        self.pg.apply("005_licencia_cuenta.sql")
        uid = self.pg.user()
        lid = self.pg.licence(uid)
        self.pg.apply("005_licencia_cuenta_down.sql")
        self.assertEqual(self.sql("select count(*) from pg_namespace where nspname = 'licencia'"), "0")
        self.assertEqual(self.sql("select to_regclass('public.pruebas') is null"), "t")
        self.assertEqual(self.sql("select count(*) from information_schema.columns where table_name = 'licencias' "
                                  "and column_name = 'cuenta_id'"), "0")
        self.assertEqual(self.sql("select v from public.ajustes where k = 'firma_privada'"), "no-tocar")
        self.assertEqual(self.sql(f"select count(*) from public.licencias where id = '{lid}'"), "1")
        self.assertEqual(self.sql("select count(*) from public.perfiles") != "0", True)      # la 004 sigue
        self.pg.apply("005_licencia_cuenta_down.sql")                                        # se puede repetir
        self.pg.apply("005_licencia_cuenta.sql")
        self.assertEqual(self.sql("select count(*) from pg_namespace where nspname = 'licencia'"), "1")

    def test_no_toca_ajustes_ni_la_licencia_de_antes(self):
        self.assertEqual(self.sql("select v from public.ajustes where k = 'firma_privada'"), "no-tocar")
        self.assertEqual(self.sql(f"select c.producto || ',' || c.origen from public.contrataciones c "
                                  f"join public.licencias l on l.id = c.licencia_id where l.clave = '{LEGADO}'"),
                         "PF-ALL,legado")
        for fn in ("licencia.vincular", "licencia.equipo", "licencia.liberar", "licencia.prueba_empezar"):
            src = self.sql(f"select prosrc from pg_proc where oid = '{fn}'::regproc")
            self.assertNotIn("ajustes", src)

    def test_nueva_clave(self):
        claves = self.sql("select string_agg(licencia.nueva_clave(), ',') from generate_series(1, 50)").split(",")
        self.assertEqual(len(set(claves)), 50)
        for k in claves:
            self.assertRegex(k, r"^PF-[0-9A-HJKMNP-TV-Z]{5}(-[0-9A-HJKMNP-TV-Z]{5}){3}$")

    # ---- el camino de la clave sigue como hoy
    def test_clave_como_hoy(self):
        lid = self.sql(f"select id from public.licencias where clave = '{LEGADO}'")
        # lo que hace hoy la función `licencias` por PostgREST, con la 005 aplicada
        self.sql(f"select * from public.licencias where clave = '{LEGADO}'")
        h1 = huella()
        self.sql(f"insert into public.equipos (licencia_id, huella, nombre, version) values ('{lid}', '{h1}', 'A', '1')")
        self.sql(f"update public.equipos set ultima = now(), nombre = 'A2' where licencia_id = '{lid}' and huella = '{h1}'")
        # y la función nueva sin cuenta da lo mismo: el mismo PC sí, otro no (max_equipos = 1)
        self.assertIn('"nuevo": false', self.equipo(lid, h1))
        with self.assertRaisesRegex(PgError, r"limite_equipos\|1"):
            self.equipo(lid, huella())
        self.sql(f"delete from public.equipos where licencia_id = '{lid}'")

    def test_revocada_no_da_equipo_nuevo(self):
        lid = self.pg.licence(max_equipos=3)
        h = huella()
        self.equipo(lid, h)
        self.sql(f"update public.licencias set estado = 'revocada' where id = '{lid}'")
        self.assertIn('"nuevo": false', self.equipo(lid, h))                  # el que estaba se actualiza
        self.assertIn('"equipo_id": null', self.equipo(lid, huella()))         # uno nuevo, no

    def test_dos_pcs_a_la_vez_no_pasan_del_limite(self):
        lid = self.pg.licence(max_equipos=1)
        texto = ("begin; select licencia.equipo('{l}', '{h}', 'PC', '1', null, null); select pg_sleep(1.5); commit;")
        a = self.pg.popen(texto.format(l=lid, h=huella()))
        time.sleep(0.3)
        b = self.pg.popen(texto.format(l=lid, h=huella()))
        ea, eb = a.communicate(timeout=60)[1], b.communicate(timeout=60)[1]
        self.assertEqual(sorted([a.returncode == 0, b.returncode == 0]), [False, True])   # psql da 3 al fallar
        self.assertIn("limite_equipos", ea + eb)
        self.assertEqual(self.sql(f"select count(*) from public.equipos where licencia_id = '{lid}'"), "1")

    # ---- con cuenta
    def test_equipos_por_persona(self):
        uid = self.pg.user()
        l1 = self.pg.licence(uid, max_equipos=2)
        l2 = self.pg.licence(uid, max_equipos=1)
        a, b = huella(), huella()
        self.equipo(l1, a, uid)
        self.equipo(l1, b, uid)
        self.assertIn('"nuevo": true', self.equipo(l2, a, uid))              # el mismo PC en otra licencia suya
        with self.assertRaisesRegex(PgError, r"limite_equipos\|2"):
            self.equipo(l2, huella(), uid)

    def test_enlace_con_el_dispositivo(self):
        uid, otro = self.pg.user(), self.pg.user()
        lid = self.pg.licence(uid, max_equipos=3)
        d = self.pg.device(uid)
        d_otro = self.pg.device(otro)
        h = huella()
        self.equipo(lid, h, uid, d_otro)                                       # de otra persona: no se enlaza
        self.assertEqual(self.sql(f"select dispositivo_id is null from public.equipos where huella = '{h}'"), "t")
        self.equipo(lid, h, uid, d)
        self.assertEqual(self.sql(f"select dispositivo_id from public.equipos where huella = '{h}'"), d)
        self.sql(f"select identidad.dispositivo_revocar('{uid}', '{d}')")
        self.assertEqual(self.sql(f"select dispositivo_id from public.equipos where huella = '{h}'"), d)  # sigue
        fila = self.sql(f"select licencia.mis_equipos('{uid}')")
        for k in ('"equipo_id"', '"licencia"', '"producto"', '"dispositivo_id"', '"nombre"', '"version"',
                  '"ultimo_uso"'):
            self.assertIn(k, fila)
        self.assertIn(d, fila)
        h2 = huella()
        self.equipo(lid, h2, uid, d)                                           # revocado: no se enlaza
        self.assertEqual(self.sql(f"select dispositivo_id is null from public.equipos where huella = '{h2}'"), "t")
        self.sql(f"delete from auth.users where id = '{uid}'")                 # baja: el enlace queda nulo
        self.assertEqual(self.sql(f"select count(*) from public.equipos where dispositivo_id = '{d}'"), "0")

    def test_vincular(self):
        uid, otro = self.pg.user(), self.pg.user()
        lid = self.pg.licence()
        clave = self.sql(f"select clave from public.licencias where id = '{lid}'")
        self.assertEqual(self.sql(f"select licencia.vincular('  {clave.lower()} ', '{uid}')"), lid)
        self.assertEqual(self.sql(f"select licencia.vincular('{clave}', '{uid}')"), lid)          # otra vez: igual
        with self.assertRaisesRegex(PgError, "de_otra_cuenta"):
            self.sql(f"select licencia.vincular('{clave}', '{otro}')")
        with self.assertRaisesRegex(PgError, "clave_no_valida"):
            self.sql(f"select licencia.vincular('PF-NO-EXISTE', '{uid}')")
        with self.assertRaisesRegex(PgError, "cuenta_inactiva"):
            self.sql(f"select licencia.vincular('{clave}', '{self.pg.user(confirmed=False)}')")
        self.assertEqual(self.sql(f"select count(*) from public.historial where licencia_id = '{lid}' "
                                  f"and accion = 'vincular'"), "1")

    def test_liberar(self):
        uid, otro = self.pg.user(), self.pg.user()
        lid = self.pg.licence(uid, max_equipos=9)
        eqs = []
        for _ in range(4):
            h = huella()
            self.equipo(lid, h, uid)
            eqs.append(self.sql(f"select id from public.equipos where licencia_id = '{lid}' and huella = '{h}'"))
        ajena = self.pg.licence(otro, max_equipos=2)
        h = huella()
        self.equipo(ajena, h, otro)
        eq_ajeno = self.sql(f"select id from public.equipos where huella = '{h}'")
        with self.assertRaisesRegex(PgError, "no_encontrado"):
            self.sql(f"select licencia.liberar('{uid}', '{eq_ajeno}')")
        # su PC en la licencia de otro (la de una organización, más adelante): solo la titular libera
        h2 = huella()
        self.equipo(ajena, h2, uid)
        eq_suyo_ajeno = self.sql(f"select id from public.equipos where huella = '{h2}'")
        with self.assertRaisesRegex(PgError, "solo_administrador"):
            self.sql(f"select licencia.liberar('{uid}', '{eq_suyo_ajeno}')")
        quedan = [self.sql(f"select licencia.liberar('{uid}', '{e}') ->> 'quedan'") for e in eqs[:3]]
        self.assertEqual(quedan, ["2", "1", "0"])
        with self.assertRaisesRegex(PgError, r"limite\|20\d\d-\d\d-\d\dT"):
            self.sql(f"select licencia.liberar('{uid}', '{eqs[3]}')")
        self.assertEqual(self.sql(f"select count(*) from public.equipos where id = '{eqs[3]}'"), "1")
        # pasados 30 días vuelve a poder
        self.sql(f"update public.historial set cuando = cuando - interval '31 days' "
                 f"where quien = 'cuenta:{uid}' and accion = 'equipo_liberado'")
        self.assertEqual(self.sql(f"select licencia.liberar('{uid}', '{eqs[3]}') ->> 'quedan'"), "2")

    # ---- prueba gratuita (§2.1 bis)
    def test_prueba_una_por_cuenta_y_por_equipo(self):
        uid = self.pg.user()
        h = huella()
        r = self.sql(f"select licencia.prueba_empezar('{uid}', '{h}')")
        lid = self.sql(f"select id from public.licencias where cuenta_id = '{uid}'")
        self.assertIn(lid, r)
        self.assertEqual(self.sql(f"select origen from public.licencias where id = '{lid}'"), "web")
        self.assertEqual(self.sql(f"select caduca is null from public.licencias where id = '{lid}'"), "t")
        n_all = self.sql("select cardinality(derechos) from public.composiciones where producto = 'PF-ALL' "
                         "order by version desc limit 1")
        self.assertEqual(self.sql(f"select count(*) from public.concesiones where licencia_id = '{lid}' "
                                  f"and motivo = 'prueba' and hasta between now() + interval '13 days 23 hours' "
                                  f"and now() + interval '14 days 1 hour'"), n_all)
        self.assertEqual(self.sql(f"select licencia.producto_de('{lid}')"), "Prueba de PHOOTFLOW COMPLETE")
        with self.assertRaisesRegex(PgError, "prueba_usada"):
            self.sql(f"select licencia.prueba_empezar('{uid}', '{huella()}')")       # misma cuenta, otro PC
        with self.assertRaisesRegex(PgError, "prueba_usada_equipo"):
            self.sql(f"select licencia.prueba_empezar('{self.pg.user()}', '{h}')")   # cuenta nueva, mismo PC
        # borrar la cuenta no deja empezar otra en ese PC
        self.sql(f"delete from auth.users where id = '{uid}'")
        with self.assertRaisesRegex(PgError, "prueba_usada_equipo"):
            self.sql(f"select licencia.prueba_empezar('{self.pg.user()}', '{h}')")

    def test_prueba_no_si_ya_paga_ni_sin_confirmar(self):
        uid = self.pg.user()
        self.pg.licence(uid, producto_pf="PF-PHO")
        with self.assertRaisesRegex(PgError, "ya_tiene_licencia"):
            self.sql(f"select licencia.prueba_empezar('{uid}', '{huella()}')")
        with self.assertRaisesRegex(PgError, "cuenta_inactiva"):
            self.sql(f"select licencia.prueba_empezar('{self.pg.user(confirmed=False)}', '{huella()}')")
        with self.assertRaisesRegex(PgError, "peticion"):
            self.sql(f"select licencia.prueba_empezar('{self.pg.user()}', 'no-es-huella')")
        self.assertEqual(self.sql(f"select count(*) from public.pruebas where cuenta_id = '{uid}'"), "0")

    def test_prueba_a_la_vez_en_el_mismo_pc(self):
        h = huella()
        texto = "begin; select licencia.prueba_empezar('{u}', '{h}'); select pg_sleep(1.5); commit;"
        a = self.pg.popen(texto.format(u=self.pg.user(), h=h))
        time.sleep(0.3)
        b = self.pg.popen(texto.format(u=self.pg.user(), h=h))
        a.communicate(timeout=60)
        b.communicate(timeout=60)
        self.assertEqual(sorted([a.returncode == 0, b.returncode == 0]), [False, True])   # psql da 3 al fallar
        self.assertEqual(self.sql(f"select count(*) from public.pruebas where huella = '{h}'"), "1")

    # ---- permisos
    def test_solo_la_clave_de_servicio(self):
        uid = self.pg.user()
        for bad in (f"select licencia.mis_equipos('{uid}')", "select licencia.nueva_clave()",
                    "select count(*) from public.pruebas"):
            for rol in ("anon", "authenticated"):
                with self.assertRaises(PgError, msg=f"{rol}: {bad}"):
                    self.sql(f"begin; set local role {rol}; {bad}; commit;")
        self.sql(f"begin; set local role service_role; select licencia.mis_equipos('{uid}'); commit;")


if __name__ == "__main__":
    unittest.main()


# Planes de prueba: precios con ids falsos, importes 0 (los de verdad los pone David, §11).
PLANES = {"price_pho_m": ("PF-PHO", "mensual"), "price_des_m": ("PF-DES", "mensual"),
          "price_crv_m": ("PF-CRV", "mensual"), "price_all_a": ("PF-ALL", "anual")}


@unittest.skipIf(SKIP, SKIP)
class Pagos008(unittest.TestCase):
    """008: peticiones de compra y lo que hace un aviso del proveedor con las contrataciones (§5.2)."""
    pg: Pg

    @classmethod
    def setUpClass(cls):
        cls.pg = Pg("pf-licencias-008")
        try:
            cls.pg.start()
        except RuntimeError as e:
            raise unittest.SkipTest(str(e))
        cls.pg.base(hasta="008")
        for price, (prod, per) in PLANES.items():
            cls.pg.sql(f"insert into public.planes (producto, nombre, periodo, precio_cent, stripe_price) "
                       f"values ('{prod}', 'prueba', '{per}', 0, '{price}')")

    @classmethod
    def tearDownClass(cls):
        cls.pg.stop()

    def sql(self, t):
        return self.pg.sql(t)

    def plan(self, price):
        return self.sql(f"select id from public.planes where stripe_price = '{price}'")

    def peticion(self, uid, price, desist="true"):
        import json
        return json.loads(self.sql(f"select licencia.peticion_crear('{uid}', '{self.plan(price)}', {desist})"))

    def aplicar(self, sub, evento="evt"):
        import json
        return json.loads(self.sql(f"select licencia.pago_aplicar_suscripcion($j${json.dumps(sub)}$j$, '{evento}')"))

    def sub(self, ref, lid, uid, estado="active", items=None, leida="2027-01-01T10:00:00Z", **extra):
        items = items or (("si_" + ref, "price_des_m"),)
        s = {"proveedor": "stripe", "ref": ref, "cliente": "cus_" + ref, "estado": estado,
             "cancelar_al_final": False, "periodo_fin": "2027-02-01T10:00:00Z", "leida": leida,
             "metadata": {"licencia": lid, "cuenta": uid},
             "items": [{"ref": r, "price": p, "cantidad": 1} for r, p in items]}
        s.update(extra)
        return s

    def contr(self, lid):
        return self.sql(f"select string_agg(producto || ':' || estado, ',' order by producto, estado) "
                        f"from public.contrataciones where licencia_id = '{lid}'")

    # ---- aplicar y deshacer
    def test_idempotente_y_down(self):
        self.pg.apply("008_pagos.sql")
        self.pg.apply("008_pagos_down.sql")
        self.assertEqual(self.sql("select to_regclass('public.suscripciones') is null"), "t")
        self.assertEqual(self.sql("select count(*) from pg_proc p join pg_namespace n on n.oid = p.pronamespace "
                                  "where n.nspname = 'licencia' and p.proname like 'pago%'"), "0")
        self.assertEqual(self.sql("select count(*) from pg_proc p join pg_namespace n on n.oid = p.pronamespace "
                                  "where n.nspname = 'licencia' and p.proname = 'equipo'"), "1")   # la 005 sigue
        self.assertEqual(self.sql("select v from public.ajustes where k = 'firma_privada'"), "no-tocar")
        self.pg.apply("008_pagos_down.sql")
        self.pg.apply("008_pagos.sql")
        self.pg.apply("008_pagos.sql")
        for fn in ("licencia.pago_aplicar_suscripcion", "licencia.pago_reembolso", "licencia.peticion_crear"):
            self.assertNotIn("ajustes", self.sql(f"select prosrc from pg_proc where oid = '{fn}'::regproc"))

    def test_permisos(self):
        for rol in ("anon", "authenticated"):
            self.assertEqual(self.sql(f"select has_function_privilege('{rol}', "
                                      f"'licencia.pago_aplicar_suscripcion(jsonb, text)', 'execute')"), "f")
            self.assertEqual(self.sql(f"select has_table_privilege('{rol}', 'public.suscripciones', 'select')"), "f")
        self.assertEqual(self.sql("select has_function_privilege('service_role', "
                                  "'licencia.pago_aplicar_suscripcion(jsonb, text)', 'execute')"), "t")

    # ---- antes de pagar
    def test_peticion(self):
        uid = self.pg.user()
        with self.assertRaisesRegex(PgError, "falta_desistimiento"):
            self.peticion(uid, "price_des_m", "false")
        with self.assertRaisesRegex(PgError, "cuenta_inactiva"):
            self.peticion(self.pg.user(confirmed=False), "price_des_m")
        p = self.peticion(uid, "price_des_m")
        self.assertEqual(p["modo"], "checkout")
        self.assertEqual(p["price"], "price_des_m")
        p2 = self.peticion(uid, "price_pho_m")
        self.assertEqual(p["licencia"], p2["licencia"])                       # una licencia personal
        self.assertEqual(self.sql(f"select count(*) from public.licencias where cuenta_id = '{uid}'"), "1")
        self.assertEqual(self.sql(f"select licencia.peticion_estado('{uid}', '{p['peticion']}')->>'estado'"),
                         "creada")
        otro = self.pg.user()
        self.assertEqual(self.sql(f"select licencia.peticion_estado('{otro}', '{p['peticion']}')->>'estado'"),
                         "no_existe")
        # el plan de un producto que no se vende
        self.sql("insert into public.planes (producto, periodo, precio_cent, stripe_price) "
                 "values ('PF-FSH', 'mensual', 0, 'price_fsh_m')")
        with self.assertRaisesRegex(PgError, "plan_no_valido"):
            self.peticion(uid, "price_fsh_m")

    def test_ya_incluido_y_cambio_de_plan(self):
        uid = self.pg.user()
        p = self.peticion(uid, "price_all_a")
        self.aplicar(self.sub("sub_inc", p["licencia"], uid, items=(("si_inc", "price_all_a"),)))
        with self.assertRaisesRegex(PgError, "ya_incluido"):
            self.peticion(uid, "price_des_m")                                 # PF-ALL ya trae lo de PF-DES
        import json
        b = json.loads(self.sql(f"select licencia.peticion_crear('{uid}', '{self.plan('price_des_m')}', false, true)"))
        self.assertEqual((b["modo"], b["cambios"]), ("bajar", [{"item": "si_inc", "price": "price_des_m"}]))
        uid2 = self.pg.user()
        p2 = self.peticion(uid2, "price_des_m")
        self.aplicar(self.sub("sub_cam", p2["licencia"], uid2, items=(("si_cam", "price_des_m"),)))
        a = self.peticion(uid2, "price_pho_m")                              # otro producto: se añade
        self.assertEqual((a["modo"], a["cambios"]), ("subir", [{"item": None, "price": "price_pho_m"}]))
        c = self.peticion(uid2, "price_crv_m")                              # contiene a DESIGN: lo sustituye
        self.assertEqual((c["modo"], c["cambios"]), ("subir", [{"item": "si_cam", "price": "price_crv_m"}]))
        self.assertEqual(self.peticion(uid2, "price_crv_m")["peticion"], c["peticion"])   # doble clic
        with self.assertRaisesRegex(PgError, "periodo_distinto"):
            self.peticion(uid2, "price_all_a")

    # ---- avisos del proveedor
    def test_alta_pagada_y_listo(self):
        uid = self.pg.user()
        p = self.peticion(uid, "price_des_m")
        s = self.sub("sub_alta", p["licencia"], uid)
        s["metadata"]["peticion"] = p["peticion"]
        self.assertTrue(self.aplicar(s)["aplicado"])
        self.assertEqual(self.contr(p["licencia"]), "PF-DES:activa")
        import json
        e = json.loads(self.sql(f"select licencia.peticion_estado('{uid}', '{p['peticion']}')"))
        self.assertEqual(e, {"estado": "pagada", "producto": "PHOOTFLOW DESIGN"})
        lic = json.loads(self.sql(f"select licencia.mis_licencias('{uid}')"))
        self.assertEqual(lic[0]["contrataciones"][0]["producto"], "PF-DES")
        self.assertEqual(lic[0]["suscripcion"], "sub_alta")
        clave = self.sql(f"select clave from public.licencias where id = '{p['licencia']}'")
        self.assertNotIn(clave, json.dumps(lic))                              # solo el final de la clave
        self.assertEqual(lic[0]["clave_fin"], clave[-5:])
        self.assertEqual((lic[0]["equipos_max"], lic[0]["equipos_usados"], lic[0]["caduca"]), (1, 0, None))

    def test_repetido_y_desordenado(self):
        uid = self.pg.user()
        lid = self.peticion(uid, "price_des_m")["licencia"]
        self.aplicar(self.sub("sub_ord", lid, uid, leida="2027-01-01T10:00:00Z"))
        self.assertFalse(self.aplicar(self.sub("sub_ord", lid, uid, leida="2027-01-01T10:00:00Z"))["aplicado"])
        self.aplicar(self.sub("sub_ord", lid, uid, estado="canceled", leida="2027-01-03T10:00:00Z",
                              terminada="2027-01-03T10:00:00Z"))
        r = self.aplicar(self.sub("sub_ord", lid, uid, estado="active", leida="2027-01-02T10:00:00Z"))
        self.assertEqual(r["motivo"], "viejo")                                # llega tarde: no revive
        self.assertEqual(self.contr(lid), "PF-DES:terminada")
        self.assertEqual(self.sql(f"select count(*) from public.contrataciones where licencia_id = '{lid}'"), "1")

    def test_evento_una_vez(self):
        self.assertEqual(self.sql("select licencia.pago_evento_empezar('evt_1', 'stripe', 'x', 'sub')"), "nuevo")
        self.assertEqual(self.sql("select licencia.pago_evento_empezar('evt_1', 'stripe', 'x', 'sub')"), "reintento")
        self.sql("select licencia.pago_evento_marcar('evt_1', 'fallo')")
        self.assertEqual(self.sql("select licencia.pago_evento_empezar('evt_1', 'stripe', 'x', 'sub')"), "reintento")
        self.sql("select licencia.pago_evento_marcar('evt_1', null)")
        self.assertEqual(self.sql("select licencia.pago_evento_empezar('evt_1', 'stripe', 'x', 'sub')"), "hecho")
        self.assertEqual(self.sql("select intentos || ',' || (error is null) from public.pagos_eventos "
                                  "where id = 'evt_1'"), "3,true")

    def test_impago_14_dias(self):
        uid = self.pg.user()
        lid = self.peticion(uid, "price_des_m")["licencia"]
        self.aplicar(self.sub("sub_imp", lid, uid, leida="2027-01-01T10:00:00Z"))
        self.aplicar(self.sub("sub_imp", lid, uid, estado="past_due", leida="2027-01-05T10:00:00Z",
                              primer_fallo="2027-01-05T09:00:00Z"))
        self.assertEqual(self.contr(lid), "PF-DES:impagada")
        g = "select to_char(gracia_hasta at time zone 'UTC', 'YYYY-MM-DD HH24') from public.contrataciones " \
            f"where licencia_id = '{lid}'"
        self.assertEqual(self.sql(g), "2027-01-19 09")
        # un segundo aviso del impago no alarga la gracia
        self.aplicar(self.sub("sub_imp", lid, uid, estado="past_due", leida="2027-01-08T10:00:00Z",
                              primer_fallo="2027-01-08T09:00:00Z"))
        self.assertEqual(self.sql(g), "2027-01-19 09")
        # paga: vuelve a activa sin gracia; si no paga, Stripe la cancela y termina
        self.aplicar(self.sub("sub_imp", lid, uid, leida="2027-01-10T10:00:00Z"))
        self.assertEqual(self.sql(f"select estado || ',' || (gracia_hasta is null) from public.contrataciones "
                                  f"where licencia_id = '{lid}'"), "activa,true")
        self.aplicar(self.sub("sub_imp", lid, uid, estado="past_due", leida="2027-02-05T10:00:00Z",
                              primer_fallo="2027-02-05T09:00:00Z"))
        self.aplicar(self.sub("sub_imp", lid, uid, estado="canceled", leida="2027-02-19T10:00:00Z",
                              terminada="2027-02-19T10:00:00Z"))
        self.assertEqual(self.contr(lid), "PF-DES:terminada")

    def test_cancelar(self):
        uid = self.pg.user()
        lid = self.peticion(uid, "price_des_m")["licencia"]
        self.aplicar(self.sub("sub_can", lid, uid))
        self.aplicar(self.sub("sub_can", lid, uid, cancelar_al_final=True, leida="2027-01-02T10:00:00Z"))
        self.assertEqual(self.sql(f"select estado || ',' || cancelar_al_final from public.contrataciones "
                                  f"where licencia_id = '{lid}'"), "activa,true")   # sigue hasta el fin del periodo
        self.aplicar(self.sub("sub_can", lid, uid, estado="canceled", leida="2027-02-01T10:00:00Z",
                              terminada="2027-02-01T10:00:00Z"))
        self.assertEqual(self.contr(lid), "PF-DES:terminada")

    def test_incompleta_no_da_nada(self):
        uid = self.pg.user()
        lid = self.peticion(uid, "price_des_m")["licencia"]
        self.aplicar(self.sub("sub_inc2", lid, uid, estado="incomplete"))
        self.assertIsNone(self.contr(lid) or None)
        self.aplicar(self.sub("sub_inc2", lid, uid, estado="incomplete_expired", leida="2027-01-02T10:00:00Z"))
        self.assertIsNone(self.contr(lid) or None)

    def test_cambio_de_producto_y_anadido(self):
        uid = self.pg.user()
        lid = self.peticion(uid, "price_des_m")["licencia"]
        self.aplicar(self.sub("sub_cp", lid, uid, items=(("si_a", "price_des_m"),)))
        # sube PF-DES → PF-CRV en el mismo elemento y añade PF-PHO
        self.aplicar(self.sub("sub_cp", lid, uid, items=(("si_a", "price_crv_m"), ("si_b", "price_pho_m")),
                              leida="2027-01-02T10:00:00Z"))
        self.assertEqual(self.contr(lid), "PF-CRV:activa,PF-DES:terminada,PF-PHO:activa")
        # quita PF-PHO de la suscripción
        self.aplicar(self.sub("sub_cp", lid, uid, items=(("si_a", "price_crv_m"),), leida="2027-01-03T10:00:00Z"))
        self.assertEqual(self.contr(lid), "PF-CRV:activa,PF-DES:terminada,PF-PHO:terminada")
        with self.assertRaisesRegex(PgError, "precio_desconocido"):
            self.aplicar(self.sub("sub_cp", lid, uid, items=(("si_a", "price_nadie"),), leida="2027-01-04T10:00Z"))

    def test_huerfano_y_lo_manual_no_se_toca(self):
        uid = self.pg.user()
        with self.assertRaisesRegex(PgError, "huerfano"):
            self.aplicar(self.sub("sub_h", "00000000-0000-0000-0000-000000000000", uid))
        otro = self.pg.user()
        lid = self.pg.licence(uid, producto_pf="PF-PHO")                      # contratación manual
        with self.assertRaisesRegex(PgError, "huerfano"):
            self.aplicar(self.sub("sub_h2", lid, otro))                       # la cuenta no es la dueña
        self.aplicar(self.sub("sub_h3", lid, uid))
        self.aplicar(self.sub("sub_h3", lid, uid, estado="canceled", leida="2027-01-02T10:00:00Z",
                              terminada="2027-01-02T10:00:00Z"))
        self.assertEqual(self.contr(lid), "PF-DES:terminada,PF-PHO:activa")   # la manual sigue
        with self.assertRaisesRegex(PgError, "huerfano"):                     # un elemento de otra licencia
            self.aplicar(self.sub("sub_h4", self.peticion(otro, "price_des_m")["licencia"], otro,
                                  items=(("si_sub_h3", "price_des_m"),)))
        leg = self.sql(f"select id from public.licencias where clave = '{LEGADO}'")
        self.assertEqual(self.contr(leg), "PF-ALL:activa")

    def test_reembolso_total_quita_el_acceso(self):
        import json
        uid = self.pg.user()
        lid = self.peticion(uid, "price_des_m")["licencia"]
        self.aplicar(self.sub("sub_re", lid, uid, items=(("si_re", "price_des_m"),)))
        self.sql("select licencia.pago_registrar_factura('{\"ref\": \"in_1\", \"cargo\": \"ch_1\", "
                 "\"suscripcion\": \"sub_re\", \"importe_cent\": 1000, \"estado\": \"paid\"}')")
        parcial = json.loads(self.sql("select licencia.pago_reembolso('stripe', 'ch_1', 're_1', 300, false, 'e1')"))
        self.assertEqual(parcial, {"total": False})
        self.assertEqual(self.contr(lid), "PF-DES:activa")
        total = json.loads(self.sql("select licencia.pago_reembolso('stripe', 'ch_1', 're_2', 1000, true, 'e2')"))
        self.assertEqual(total, {"total": True, "suscripcion": "sub_re"})
        self.assertEqual(self.contr(lid), "PF-DES:terminada")
        # un aviso posterior que aún dice «active» no la revive
        self.aplicar(self.sub("sub_re", lid, uid, items=(("si_re", "price_des_m"),), leida="2027-01-05T10:00:00Z"))
        self.assertEqual(self.contr(lid), "PF-DES:terminada")
        # el mismo reembolso dos veces se apunta una
        self.sql("select licencia.pago_reembolso('stripe', 'ch_1', 're_2', 1000, true, 'e2')")
        self.assertEqual(self.sql("select count(*) from public.devoluciones"), "2")
        with self.assertRaisesRegex(PgError, "huerfano"):
            self.sql("select licencia.pago_reembolso('stripe', 'ch_nadie', 're_3', 1, true, 'e3')")

    def test_compra_durante_la_prueba(self):
        import json
        uid = self.pg.user()
        lid = self.sql(f"select licencia.prueba_empezar('{uid}', '{huella()}')->>'licencia_id'")
        self.assertEqual(self.peticion(uid, "price_des_m")["modo"], "checkout")   # la prueba no cuenta como pagado
        p = self.peticion(uid, "price_all_a")
        self.assertEqual(p["licencia"], lid)                                  # misma licencia: no pierde días
        self.aplicar(self.sub("sub_pr", lid, uid, items=(("si_pr", "price_all_a"),)))
        lic = json.loads(self.sql(f"select licencia.mis_licencias('{uid}')"))
        self.assertEqual(len(lic), 1)
        self.assertIsNotNone(lic[0]["prueba_hasta"])
        self.assertEqual(lic[0]["producto"], "PHOOTFLOW COMPLETE")


    # ---- disputas, precios y cliente (lo que usan `tienda` y `pagos`)
    def test_disputa(self):
        import json
        uid = self.pg.user()
        lid = self.peticion(uid, "price_des_m")["licencia"]
        self.aplicar(self.sub("sub_di", lid, uid))
        self.sql("select licencia.pago_registrar_factura('{\"ref\": \"in_di\", \"cargo\": \"ch_di\", "
                 "\"suscripcion\": \"sub_di\"}')")
        self.sql("select licencia.pago_disputa('stripe', 'ch_di', true, false, 'd1')")
        self.assertEqual(self.contr(lid), "PF-DES:suspendida")
        self.aplicar(self.sub("sub_di", lid, uid, leida="2027-01-02T10:00:00Z"))   # sigue suspendida
        self.assertEqual(self.contr(lid), "PF-DES:suspendida")
        r = json.loads(self.sql("select licencia.pago_disputa('stripe', 'ch_di', false, true, 'd2')"))
        self.assertTrue(r["releer"])
        self.aplicar(self.sub("sub_di", lid, uid, leida="2027-01-01T11:00:00Z"))   # se relee aunque sea anterior
        self.assertEqual(self.contr(lid), "PF-DES:activa")
        self.sql("select licencia.pago_disputa('stripe', 'ch_di', true, false, 'd3')")
        self.sql("select licencia.pago_disputa('stripe', 'ch_di', false, false, 'd4')")    # perdida
        self.assertEqual(self.contr(lid), "PF-DES:terminada")

    def test_precios_y_cliente(self):
        import json
        pr = {p["producto"]: p for p in json.loads(self.sql("select licencia.precios()"))}
        self.assertEqual(set(pr) >= {"PF-PHO", "PF-DES", "PF-CRV", "PF-ALL"}, True)
        self.assertNotIn("PF-FSH", pr)                                         # no se vende
        self.assertEqual([x["periodo"] for x in pr["PF-ALL"]["planes"]], ["anual"])
        self.assertNotIn("stripe_price", json.dumps(pr))                      # el navegador nunca ve el price_
        uid = self.pg.user()
        self.assertEqual(self.sql(f"select licencia.cliente_de('{uid}') is null"), "t")
        self.sql(f"select licencia.cliente_guardar('{uid}', 'stripe', 'cus_x{uid[:6]}')")
        self.assertEqual(self.sql(f"select licencia.cliente_de('{uid}')"), f"cus_x{uid[:6]}")


@unittest.skipIf(SKIP, SKIP)
class Admin010(unittest.TestCase):
    """010: roles del backoffice, auditoría de solo añadir y las funciones que usa la función `admin` (§8)."""
    pg: Pg

    @classmethod
    def setUpClass(cls):
        cls.pg = Pg("pf-licencias-010")
        try:
            cls.pg.start()
        except RuntimeError as e:
            raise unittest.SkipTest(str(e))
        cls.pg.base(hasta="010")

    @classmethod
    def tearDownClass(cls):
        cls.pg.stop()

    def sql(self, t):
        return self.pg.sql(t)

    def j(self, t):
        import json
        return json.loads(self.sql(t))

    def owner(self):
        uid = self.pg.user()
        self.sql(f"insert into public.admin_roles (usuario_id, rol, dado_por) values ('{uid}', 'owner', 'prueba')")
        return uid

    def test_auditoria_solo_anadir(self):
        uid = self.owner()
        self.sql(f"select licencia.admin_auditar('{uid}', 'owner', 'prueba', 'x', null, null, 'motivo', '')")
        with self.assertRaises(PgError):
            self.sql("update public.admin_auditoria set motivo = 'otro'")
        with self.assertRaises(PgError):
            self.sql("delete from public.admin_auditoria")
        filas = self.j("select licencia.admin_auditoria_ver(null, 10)")
        self.assertEqual(filas[0]["accion"], "prueba")

    def test_roles_nunca_sin_owner(self):
        self.sql("delete from public.admin_roles")
        a = self.owner()
        b = self.pg.user()
        self.assertEqual(self.j(f"select licencia.admin_rol_poner('{b}', 'soporte', 'admin:{a}')")["despues"], "soporte")
        self.assertEqual(self.sql(f"select licencia.admin_rol('{b}')"), "soporte")
        with self.assertRaisesRegex(PgError, "ultimo_owner"):
            self.sql(f"select licencia.admin_rol_poner('{a}', null, 'admin:{a}')")
        with self.assertRaisesRegex(PgError, "ultimo_owner"):
            self.sql(f"select licencia.admin_rol_poner('{a}', 'soporte', 'admin:{a}')")
        self.sql(f"select licencia.admin_rol_poner('{b}', 'owner', 'admin:{a}')")
        self.sql(f"select licencia.admin_rol_poner('{a}', null, 'admin:{b}')")        # ya hay otro owner
        self.assertEqual(self.sql(f"select coalesce(licencia.admin_rol('{a}'), '-')"), "-")
        with self.assertRaisesRegex(PgError, "peticion"):
            self.sql(f"select licencia.admin_rol_poner('{a}', 'dios', 'admin:{b}')")
        with self.assertRaisesRegex(PgError, "no_existe"):
            self.sql(f"select licencia.admin_rol_poner(gen_random_uuid(), 'soporte', 'admin:{b}')")

    def test_buscar_y_ficha_y_prueba(self):
        uid = self.pg.user()
        correo = self.sql(f"select email from auth.users where id = '{uid}'")
        r = self.j(f"select licencia.prueba_empezar('{uid}', '{huella()}')")
        lic = r["licencia_id"]
        clave = self.sql(f"select clave from public.licencias where id = '{lic}'")
        self.assertEqual([c["cuenta"] for c in self.j(f"select licencia.admin_buscar('{correo[:6]}')")], [uid])
        self.assertEqual([c["cuenta"] for c in self.j(f"select licencia.admin_buscar('{clave.lower()}')")], [uid])
        self.assertEqual(self.j("select licencia.admin_buscar('ab')"), [])                  # demasiado corto
        self.assertEqual(self.j("select licencia.admin_buscar('%%%')"), [])                 # sin comodines
        f = self.j(f"select licencia.admin_cliente('{uid}')")
        self.assertEqual(f["correo"], correo)
        self.assertEqual(f["claves"][0]["clave"], clave)
        self.assertIsNotNone(f["prueba"])
        self.assertEqual(self.sql("select licencia.admin_cliente(gen_random_uuid()) is null"), "t")
        antes = f["prueba"]["hasta"]
        a = self.j(f"select licencia.admin_prueba_alargar('{uid}', 7, 'admin:x')")
        self.assertEqual(a["antes"][:16].replace("T", " "), antes[:16].replace("T", " "))
        self.assertEqual(self.sql(f"select count(*) from public.concesiones where licencia_id = '{lic}' "
                                  f"and motivo = 'prueba' and hasta = '{a['hasta']}'::timestamptz")
                         , self.sql(f"select count(*) from public.concesiones where licencia_id = '{lic}' "
                                    f"and motivo = 'prueba'"))
        self.assertEqual(self.sql(f"select count(*) from public.historial where licencia_id = '{lic}' "
                                  f"and accion = 'prueba_alargar'"), "1")
        for dias in (0, 91):
            with self.assertRaisesRegex(PgError, "peticion"):
                self.sql(f"select licencia.admin_prueba_alargar('{uid}', {dias}, 'admin:x')")
        with self.assertRaisesRegex(PgError, "no_existe"):
            self.sql(f"select licencia.admin_prueba_alargar('{self.pg.user()}', 7, 'admin:x')")

    def test_liberar_sin_limite_y_pendientes(self):
        lic = self.sql("select id from public.licencias where clave = 'PF-LEGADO' or titular = 'Antiguo' limit 1")
        self.sql(f"update public.licencias set max_equipos = 10 where id = '{lic}'")
        for _ in range(4):                                     # más de las 3 del cliente en 30 días
            e = self.sql(f"insert into public.equipos (licencia_id, huella, nombre) values "
                         f"('{lic}', '{huella()}', 'PC') returning id")
            self.assertEqual(self.j(f"select licencia.admin_liberar('{e}', 'admin:x')")["licencia"], lic)
        with self.assertRaisesRegex(PgError, "no_encontrado"):
            self.sql("select licencia.admin_liberar(gen_random_uuid(), 'admin:x')")
        self.sql("insert into public.pagos_eventos (id, tipo, ref_objeto, error, intentos) "
                 "values ('evt_mal', 'customer.subscription.updated', 'sub_x', 'huerfano', 1)")
        p = self.j("select licencia.admin_pagos_pendientes()")
        self.assertIn("evt_mal", [e["id"] for e in p["eventos"]])
        self.assertEqual(self.j("select licencia.admin_evento('evt_mal')")["error"], "huerfano")

    def test_permisos(self):
        for rol in ("anon", "authenticated"):
            for fn in ("licencia.admin_rol(uuid)", "licencia.admin_cliente(uuid)",
                       "licencia.admin_rol_poner(uuid, text, text)", "licencia.admin_liberar(uuid, text)"):
                self.assertEqual(self.sql(f"select has_function_privilege('{rol}', '{fn}', 'execute')"), "f", fn)
            self.assertEqual(self.sql(f"select has_table_privilege('{rol}', 'public.admin_roles', 'select')"), "f")

    def test_idempotente_y_down(self):
        self.pg.apply("010_admin.sql")
        self.pg.apply("010_admin_down.sql")
        self.assertEqual(self.sql("select to_regclass('public.admin_roles') is null"), "t")
        self.assertEqual(self.sql("select count(*) from pg_proc p join pg_namespace n on n.oid = p.pronamespace "
                                  "where n.nspname = 'licencia' and p.proname like 'admin%'"), "0")
        self.assertEqual(self.sql("select to_regclass('public.suscripciones') is not null"), "t")   # la 008 sigue
        self.assertEqual(self.sql("select v from public.ajustes where k = 'firma_privada'"), "no-tocar")
        self.pg.apply("010_admin_down.sql")
        self.pg.apply("010_admin.sql")
        self.pg.apply("010_admin.sql")


@unittest.skipIf(SKIP, SKIP)
class Founder011(unittest.TestCase):
    """011: perfiles founder (D-272) sobre las concesiones: invitar, aceptar con el correo verificado, cambiar,
    reenviar y retirar, todo en el historial."""
    pg: Pg

    @classmethod
    def setUpClass(cls):
        cls.pg = Pg("pf-licencias-011")
        try:
            cls.pg.start()
        except RuntimeError as e:
            raise unittest.SkipTest(str(e))
        cls.pg.base(hasta="011")

    @classmethod
    def tearDownClass(cls):
        cls.pg.stop()

    def sql(self, t):
        return self.pg.sql(t)

    def j(self, t):
        import json
        return json.loads(self.sql(t))

    def persona(self, confirmed=True):
        uid = self.pg.user(confirmed=confirmed)
        return uid, self.sql(f"select email from auth.users where id = '{uid}'")

    def invitar(self, correo, opciones="{PF-DES}", hasta="null", caduca="now() + interval '14 days'"):
        h = huella()
        r = self.j(f"select licencia.founder_invitar('{correo}', '{opciones}', {hasta}, 'nota', '{h}', {caduca}, "
                   f"'admin:prueba')")
        return r, h

    def concedidos(self, lid):
        return self.sql(f"select coalesce(string_agg(derecho, ',' order by derecho), '') from public.concesiones "
                        f"where licencia_id = '{lid}' and motivo like 'founder:%' and (hasta is null or hasta > now())")

    def test_invitar_aceptar_y_mis_licencias(self):
        uid, correo = self.persona()
        inv, h = self.invitar(correo.upper())                                   # el correo se guarda en minúsculas
        self.assertEqual(inv["correo"], correo)
        self.assertNotIn("huella", inv)
        r = self.j(f"select licencia.founder_aceptar('{uid}', '{h}')")
        lid = r["licencia"]
        des = self.sql("select array_to_string(derechos, ',') from public.composiciones where producto = 'PF-DES' "
                       "order by version desc limit 1")
        self.assertEqual(self.concedidos(lid), ",".join(sorted(set(des.split(",")))))
        self.assertEqual(self.sql(f"select count(*) from public.contrataciones where licencia_id = '{lid}'"), "0")
        mio = self.j(f"select licencia.founder_mio('{uid}')")
        self.assertEqual((mio[0]["licencia"], mio[0]["hasta"]), (lid, None))
        self.assertTrue(self.j(f"select licencia.founder_aceptar('{uid}', '{h}')")["ya"])   # volver a pulsar
        otro, _ = self.persona()
        with self.assertRaisesRegex(PgError, "usada"):
            self.sql(f"select licencia.founder_aceptar('{otro}', '{h}')")
        acciones = [e["accion"] for e in self.j(f"select licencia.founder_ver('{inv['id']}')")["historial"]]
        self.assertEqual(acciones, ["founder_invitar", "founder_aceptar"])

    def test_solo_ese_correo_verificado_y_sin_caducar(self):
        uid, correo = self.persona()
        _, h = self.invitar(correo)
        otro, _ = self.persona()
        with self.assertRaisesRegex(PgError, "otro_correo"):
            self.sql(f"select licencia.founder_aceptar('{otro}', '{h}')")
        sin, correo2 = self.persona(confirmed=False)
        _, h2 = self.invitar(correo2)
        with self.assertRaisesRegex(PgError, "cuenta_inactiva|correo_sin_verificar"):
            self.sql(f"select licencia.founder_aceptar('{sin}', '{h2}')")
        with self.assertRaisesRegex(PgError, "invitacion_no_valida"):
            self.sql(f"select licencia.founder_aceptar('{uid}', '{huella()}')")
        u3, c3 = self.persona()
        inv3, h3 = self.invitar(c3, caduca="now() + interval '1 second'")
        time.sleep(1.5)
        with self.assertRaisesRegex(PgError, "caducada"):
            self.sql(f"select licencia.founder_aceptar('{u3}', '{h3}')")
        self.assertTrue(next(x for x in self.j("select licencia.founder_lista()") if x["id"] == inv3["id"])["vencida"])
        # reenviar: token nuevo; el viejo ya no vale
        h4 = huella()
        self.sql(f"select licencia.founder_reenviar('{inv3['id']}', '{h4}', now() + interval '14 days', 'admin:x')")
        with self.assertRaisesRegex(PgError, "invitacion_no_valida"):
            self.sql(f"select licencia.founder_aceptar('{u3}', '{h3}')")
        self.assertFalse(self.j(f"select licencia.founder_aceptar('{u3}', '{h4}')")["ya"])
        self.assertEqual(self.sql(f"select envios from public.founder_invitaciones where id = '{inv3['id']}'"), "2")

    def test_todo_cambiar_y_retirar(self):
        uid, correo = self.persona()
        inv, h = self.invitar(correo, opciones="{todo}", hasta="now() + interval '90 days'")
        lid = self.j(f"select licencia.founder_aceptar('{uid}', '{h}')")["licencia"]
        todos = self.sql("select string_agg(codigo, ',' order by codigo) from public.derechos where activo")
        self.assertEqual(self.concedidos(lid), todos)
        with self.assertRaisesRegex(PgError, "ya_tiene_founder"):
            self.invitar(correo)
        with self.assertRaisesRegex(PgError, "peticion"):
            self.invitar("x@ejemplo.test", opciones="{todo,PF-DES}")
        with self.assertRaisesRegex(PgError, "peticion"):
            self.invitar("x@ejemplo.test", opciones="{PF-NOEXISTE}")
        c = self.j(f"select licencia.founder_cambiar('{inv['id']}', '{{PF-PHO}}', null, 'solo foto', true, 'admin:x')")
        self.assertIsNone(c["hasta"])                                            # sin fin
        pho = self.sql("select array_to_string(derechos, ',') from public.composiciones where producto = 'PF-PHO' "
                       "order by version desc limit 1")
        self.assertEqual(self.concedidos(lid), ",".join(sorted(set(pho.split(",")))))
        # lo de antes no se borra: acaba
        self.assertGreater(int(self.sql(f"select count(*) from public.concesiones where licencia_id = '{lid}' "
                                        f"and motivo = 'founder:{inv['id']}' and hasta <= now()")), 0)
        self.sql(f"select licencia.founder_retirar('{inv['id']}', 'admin:x')")
        self.assertEqual(self.concedidos(lid), "")
        self.assertEqual(self.j(f"select licencia.founder_mio('{uid}')"), [])
        with self.assertRaisesRegex(PgError, "retirada"):
            self.sql(f"select licencia.founder_aceptar('{uid}', '{h}')")
        acciones = [e["accion"] for e in self.j(f"select licencia.founder_ver('{inv['id']}')")["historial"]]
        self.assertEqual(acciones, ["founder_invitar", "founder_aceptar", "founder_cambiar", "founder_retirar"])
        self.invitar(correo)                                                     # retirada: se puede volver a invitar

    def test_permisos(self):
        for rol in ("anon", "authenticated"):
            for fn in ("licencia.founder_aceptar(uuid, text)", "licencia.founder_lista()",
                       "licencia.founder_invitar(text, text[], timestamptz, text, text, timestamptz, text)"):
                self.assertEqual(self.sql(f"select has_function_privilege('{rol}', '{fn}', 'execute')"), "f", fn)
            self.assertEqual(self.sql(f"select has_table_privilege('{rol}', 'public.founder_invitaciones', "
                                      f"'select')"), "f")

    def test_idempotente_y_down(self):
        self.pg.apply("011_founder.sql")
        self.pg.apply("011_founder_down.sql")
        self.assertEqual(self.sql("select to_regclass('public.founder_invitaciones') is null"), "t")
        self.assertEqual(self.sql("select to_regclass('public.admin_roles') is not null"), "t")   # la 010 sigue
        self.assertEqual(self.sql("select v from public.ajustes where k = 'firma_privada'"), "no-tocar")
        self.pg.apply("011_founder_down.sql")
        self.pg.apply("011_founder.sql")
        self.pg.apply("011_founder.sql")


@unittest.skipIf(SKIP, SKIP)
class Precios012(unittest.TestCase):
    """012: tarifa de la página de precios (D-274) y prueba de 30 días (D-273). Las cuentas, solo en el servidor."""
    pg: Pg

    @classmethod
    def setUpClass(cls):
        cls.pg = Pg("pf-licencias-012")
        try:
            cls.pg.start()
        except RuntimeError as e:
            raise unittest.SkipTest(str(e))
        cls.pg.base(hasta="012")

    @classmethod
    def tearDownClass(cls):
        cls.pg.stop()

    def p(self, fams, esps=(), periodo="mensual", venta=True):
        import json
        a = lambda xs: "array[" + ",".join(f"'{x}'" for x in xs) + "]::text[]"
        return json.loads(self.pg.sql(f"select licencia.presupuesto({a(fams)}, {a(esps)}, '{periodo}', {venta})"))

    def test_lo_de_la_lamina(self):
        r = self.p(["PF-PHO"])
        self.assertEqual((r["total_cent"], r["descuento_cent"]), (1295, 0))
        r = self.p(["PF-PHO", "PF-CRV"])
        self.assertEqual((r["familias_cent"], r["descuento_pct"], r["descuento_cent"], r["total_cent"]),
                         (2590, 10, 259, 2331))
        r = self.p(["PF-FSH", "PF-PHO", "PF-CRV"])
        self.assertEqual((r["descuento_pct"], r["descuento_cent"], r["total_cent"]), (30, 1165, 2720))
        self.assertEqual([x["nombre"] for x in r["lineas"]], ["Photography", "Creative", "Fashion"])
        r = self.p(["PF-PHO", "PF-CRV"], periodo="anual")
        self.assertEqual((r["mensual_cent"], r["meses"], r["total_cent"]), (2331, 10, 23310))   # 233,10 €
        # lo de «más adelante» (con lo que llega Próximamente): un espacio no lleva descuento; tope = Completo
        r = self.p(["PF-PHO"], ["WS-LIVE", "WS-CELEBRATION"], venta=False)
        self.assertEqual((r["espacios_cent"], r["total_cent"]), (990, 2285))                  # 22,85 €
        r = self.p(["PF-PHO", "PF-CRV", "PF-FSH"], ["WS-LIVE", "WS-NIGHTLIFE", "WS-SPORTS", "WS-TATTOO"], venta=False)
        self.assertTrue(r["completo"] and r["supera_completo"])                                 # 27,20 + 19,80 > 43
        self.assertEqual((r["total_cent"], r["familias"], r["espacios"]), (4300, ["PF-ALL"], []))
        r = self.p(["PF-PHO", "PF-CRV", "PF-FSH", "PF-3D"], venta=False)                       # las cuatro = Completo
        self.assertEqual((r["completo"], r["supera_completo"], r["total_cent"]), (True, False, 4300))
        r = self.p(["PF-PHO", "PF-CRV", "PF-FSH"], ["WS-LIVE", "WS-TATTOO", "WS-DTF"], venta=False)
        self.assertEqual((r["completo"], r["total_cent"]), (False, 2720 + 3 * 495))             # 42,05: aún no

    def test_errores(self):
        for fams, esps, err in ((["PF-3D"], [], "proximamente"), (["PF-ALL"], [], "proximamente"),
                                (["PF-PHO"], ["WS-LIVE"], "proximamente"), (["PF-DES"], [], "no_existe"),
                                (["PF-PHO", "PF-PHO"], [], "peticion"), ([], [], "peticion"),
                                (["WS-LIVE"], [], "no_existe")):
            with self.assertRaisesRegex(PgError, err, msg=(fams, esps)):
                self.p(fams, esps)
        with self.assertRaisesRegex(PgError, "sin_familia"):
            self.p(["PF-CRV"], ["WS-LIVE"], venta=False)                    # En directo va sobre Photography
        with self.assertRaisesRegex(PgError, "peticion"):
            self.p(["PF-PHO"], periodo="semanal")

    def test_tarifa_y_catalogo(self):
        import json
        t = json.loads(self.pg.sql("select licencia.tarifa()"))
        self.assertEqual((t["familia_cent"], t["espacio_cent"], t["completo_cent"], t["meses_anual"], t["prueba_dias"],
                          t["pcs"], t["equipo_min"]), (1295, 495, 4300, 10, 30, 2, 2))
        o = {x["producto"]: x for x in t["oferta"]}
        self.assertEqual([k for k, x in o.items() if x["estado"] == "venta"], ["PF-PHO", "PF-CRV", "PF-FSH"])
        self.assertEqual(o["WS-DTF"]["sobre"], ["PF-CRV", "PF-FSH"])
        self.assertEqual(o["PF-PHO"]["incluye"], ["WS-PORTRAIT"])
        self.assertNotIn("PF-DES", o)
        self.assertEqual(self.pg.sql("select vendible from public.productos where codigo = 'PF-FSH'"), "t")
        # COMPLETE con todo: versión nueva; la anterior sigue para quien ya la tiene
        self.assertEqual(self.pg.sql("select count(*) from public.composiciones where producto = 'PF-ALL'"), "2")
        self.assertEqual(self.pg.sql("select 'workspace.live.access' = any (derechos) from public.composiciones "
                                     "where producto = 'PF-ALL' order by version desc limit 1"), "t")
        # una sola tarifa activa
        with self.assertRaises(PgError):
            self.pg.sql("insert into public.tarifas (version, familia_cent, espacio_cent, descuentos, completo_cent, "
                        "meses_anual, prueba_dias, pcs, equipo_min, activa) values (2, 1, 1, '{}', 1, 10, 30, 2, 2, true)")

    def test_prueba_de_30_dias_configurable(self):
        uid = self.pg.user()
        r = self.pg.sql(f"select licencia.prueba_empezar('{uid}', '{huella()}')->>'dias'")
        self.assertEqual(r, "30")
        self.assertEqual(self.pg.sql(f"select count(*) from public.pruebas where cuenta_id = '{uid}' and hasta "
                                     f"between now() + interval '29 days 23 hours' and now() + interval '30 days 1 hour'"), "1")
        self.pg.sql("update public.tarifas set prueba_dias = 21 where activa")
        r = self.pg.sql(f"select licencia.prueba_empezar('{self.pg.user()}', '{huella()}')->>'dias'")
        self.assertEqual(r, "21")
        self.pg.sql("update public.tarifas set prueba_dias = 30 where activa")

    def test_permisos(self):
        for rol in ("anon", "authenticated"):
            self.assertEqual(self.pg.sql(f"select has_function_privilege('{rol}', "
                                         f"'licencia.presupuesto(text[], text[], text, boolean)', 'execute')"), "f")
            self.assertEqual(self.pg.sql(f"select has_table_privilege('{rol}', 'public.tarifas', 'select')"), "f")

    def test_idempotente_y_down(self):
        self.pg.apply("012_precios.sql")
        self.pg.apply("012_precios_down.sql")
        self.assertEqual(self.pg.sql("select to_regclass('public.tarifas') is null"), "t")
        self.assertEqual(self.pg.sql("select vendible from public.productos where codigo = 'PF-FSH'"), "f")
        self.assertEqual(self.pg.sql("select v from public.ajustes where k = 'firma_privada'"), "no-tocar")
        self.pg.apply("012_precios_down.sql")
        self.pg.apply("012_precios.sql")
        self.pg.apply("012_precios.sql")
        self.assertEqual(self.pg.sql("select count(*) from public.composiciones where producto = 'PF-ALL'"), "2")


@unittest.skipIf(SKIP, SKIP)
class Cestas013(unittest.TestCase):
    """013: una cesta de familias = un producto con la unión de sus derechos y un plan con el total del servidor."""
    pg: Pg

    @classmethod
    def setUpClass(cls):
        cls.pg = Pg("pf-licencias-013")
        try:
            cls.pg.start()
        except RuntimeError as e:
            raise unittest.SkipTest(str(e))
        cls.pg.base(hasta="013")

    @classmethod
    def tearDownClass(cls):
        cls.pg.stop()

    def j(self, q):
        import json
        return json.loads(self.pg.sql(q))

    def test_codigos_y_union(self):
        self.assertEqual(self.pg.sql("select licencia.cesta_codigo(array['PF-CRV','PF-PHO'])"), "PF-PHO-CRV")
        self.assertEqual(self.pg.sql("select licencia.cesta_codigo(array['PF-FSH'])"), "PF-FSH")
        self.assertEqual(self.pg.sql("select licencia.cesta_codigo(array['PF-PHO','PF-CRV','PF-FSH','PF-3D'])"), "PF-ALL")
        c = self.j("select licencia.cesta_asegurar(array['PF-FSH','PF-PHO'])")
        self.assertEqual((c["producto"], c["familias"]), ("PF-PHO-FSH", ["PF-PHO", "PF-FSH"]))
        d = self.pg.sql("select array_to_string(derechos, ',') from public.composiciones where producto = 'PF-PHO-FSH'")
        for x in ("environment.events.access", "environment.fashion.access", "workspace.portrait.access"):
            self.assertIn(x, d)
        self.j("select licencia.cesta_asegurar(array['PF-FSH','PF-PHO'])")                      # otra vez: igual
        self.assertEqual(self.pg.sql("select count(*) from public.composiciones where producto = 'PF-PHO-FSH'"), "1")
        with self.assertRaisesRegex(PgError, "no_existe"):
            self.pg.sql("select licencia.cesta_codigo(array['PF-DES'])")
        # la lista vieja de precios no enseña las cestas
        self.assertNotIn("PF-PHO-FSH", self.pg.sql("select licencia.precios()::text"))

    def test_necesarios(self):
        n = self.j("select licencia.tarifa_necesarios()")
        self.assertEqual(len(n), 14)
        x = next(i for i in n if i["producto"] == "PF-PHO-CRV-FSH" and i["periodo"] == "anual")
        self.assertEqual((x["precio_cent"], x["plan"], x["nombre"]), (27200, None, "Photography + Creative + Fashion"))
        with self.assertRaisesRegex(PgError, "precio_no_listo"):
            self.pg.sql(f"select licencia.cesta_plan('{self.pg.user()}', array['PF-PHO'], 'mensual')")

    def test_idempotente_y_down(self):
        self.j("select licencia.cesta_asegurar(array['PF-CRV','PF-PHO'])")
        self.pg.apply("013_cestas.sql")
        self.pg.apply("013_cestas_down.sql")
        self.assertEqual(self.pg.sql("select to_regclass('public.cestas') is null"), "t")
        self.assertEqual(self.pg.sql("select count(*) from public.productos where codigo = 'PF-PHO-CRV'"), "0")
        self.assertEqual(self.pg.sql("select to_regclass('public.tarifas') is not null"), "t")       # la 012 sigue
        self.pg.apply("013_cestas_down.sql")
        self.pg.apply("013_cestas.sql")
        self.pg.apply("013_cestas.sql")


class Gratuita014(unittest.TestCase):
    """014: la gratuita con la cuenta (sin clave, sin ocupar sitios de pago) y la prueba una vez por PC (D-290)."""
    pg: Pg

    @classmethod
    def setUpClass(cls):
        cls.pg = Pg("pf-licencias-014")
        try:
            cls.pg.start()
        except RuntimeError as e:
            raise unittest.SkipTest(str(e))
        cls.pg.base(hasta="014")

    @classmethod
    def tearDownClass(cls):
        cls.pg.stop()

    def j(self, q):
        import json
        return json.loads(self.pg.sql(q))

    def sql(self, q):
        return self.pg.sql(q)

    def prueba(self, uid, h1, h2=None):
        h2s = f"'{h2}'" if h2 else "null"
        return self.j(f"select licencia.prueba_empezar('{uid}', '{h1}', {h2s})")

    def entrar(self, uid, h1, h2=None, prueba=False, pagado=None, nombre="PC"):
        """Lo que hace la función: licencia de la cuenta y luego el PC (pagado = lo que diría derechos.ts)."""
        h2s = f"'{h2}'" if h2 else "null"
        r = self.j(f"select licencia.cuenta_licencia('{uid}', '{h1}', {h2s}, {str(prueba).lower()})")
        lid = r["licencia_id"]
        if pagado is None:
            pagado = self.sql(f"select licencia.vigente(l) and licencia.prueba_aqui(l.id, '{h1}', {h2s}) "
                              f"from public.licencias l where id = '{lid}'") == "t"
        a = self.j(f"select licencia.cuenta_acceso('{uid}', '{lid}', '{h1}', {h2s}, '{nombre}', '0.5', "
                   f"{str(pagado).lower()})")
        return lid, r["prueba"], a

    # ---- la regla de las dos señales
    def test_misma_placa_otro_windows(self):
        """Formatear Windows (señal 1 nueva) en la misma placa y con otra cuenta: ya probó."""
        h2 = huella()
        self.prueba(self.pg.user(), huella(), h2)
        with self.assertRaisesRegex(PgError, "prueba_usada_equipo"):
            self.prueba(self.pg.user(), huella(), h2)

    def test_mismo_windows_otra_placa_es_un_clon(self):
        h1 = huella()
        self.prueba(self.pg.user(), h1, huella())
        self.prueba(self.pg.user(), h1, huella())                      # PC clonado de empresa: sí
        self.assertEqual(self.sql(f"select count(*) from public.pruebas where huella = '{h1}'"), "2")

    def test_mismo_windows_y_falta_la_placa(self):
        h1 = huella()
        self.prueba(self.pg.user(), h1)                                  # fila de antes, sin señal 2
        with self.assertRaisesRegex(PgError, "prueba_usada_equipo"):
            self.prueba(self.pg.user(), h1, huella())
        h1b = huella()
        self.prueba(self.pg.user(), h1b, huella())
        with self.assertRaisesRegex(PgError, "prueba_usada_equipo"):
            self.prueba(self.pg.user(), h1b)                             # ahora falta en este lado

    def test_placas_repetidas_a_la_vez_dejan_de_contar(self):
        """Un lote de placas con el mismo UUID: tres PCs distintos a la vez, en cuentas distintas."""
        h2 = huella()
        primera = self.pg.user()
        self.entrar(primera, huella(), h2, prueba=True)
        for _ in range(2):                                               # dos más en la gratuita, a la vez
            _, p, _ = self.entrar(self.pg.user(), huella(), h2, prueba=True)
            self.assertEqual(p, "prueba_usada_equipo")
        self.sql(f"update public.equipos set ultima = now() + interval '1 minute' where huella2 = '{h2}'")
        self.sql(f"update public.equipos_gratuitos set ultima = now() + interval '1 minute' where huella2 = '{h2}'")
        self.assertEqual(self.sql(f"select licencia.placa_fiable('{h2}')"), "f")
        _, p, _ = self.entrar(self.pg.user(), huella(), h2, prueba=True)
        self.assertEqual(p, "empezada")

    def test_formatear_una_y_otra_vez_no_la_vuelve_no_fiable(self):
        """Quien formatea para volver a probar deja de ver el Windows de antes: la placa sigue valiendo."""
        h2 = huella()
        self.entrar(self.pg.user(), huella(), h2, prueba=True)
        for i in range(4):
            self.sql(f"update public.equipos set ultima = now() - interval '{10 - i} days' where huella2 = '{h2}'")
            self.sql(f"update public.equipos_gratuitos set ultima = now() - interval '{10 - i} days', "
                     f"primera = least(primera, now() - interval '{10 - i} days') where huella2 = '{h2}'")
            _, p, a = self.entrar(self.pg.user(), huella(), h2, prueba=True)
            self.assertEqual((p, a["modo"]), ("prueba_usada_equipo", "gratuita"))
        self.assertEqual(self.sql(f"select licencia.placa_fiable('{h2}')"), "t")

    def test_una_por_cuenta_y_reabrir(self):
        uid, h1, h2 = self.pg.user(), huella(), huella()
        p = self.prueba(uid, h1, h2)
        with self.assertRaisesRegex(PgError, "prueba_usada"):
            self.prueba(uid, huella(), huella())
        pid = self.sql(f"select id from public.pruebas where cuenta_id = '{uid}'")
        with self.assertRaisesRegex(PgError, "peticion"):
            self.sql(f"select licencia.admin_prueba_reabrir('{pid}', 'no', 'admin:x')")
        self.j(f"select licencia.admin_prueba_reabrir('{pid}', 'Cambió la placa en garantía', 'admin:x')")
        with self.assertRaisesRegex(PgError, "ya_reabierta"):
            self.sql(f"select licencia.admin_prueba_reabrir('{pid}', 'otra vez lo mismo', 'admin:x')")
        self.assertEqual(self.sql(f"select reabierta_por || '|' || reabierta_motivo from public.pruebas "
                                  f"where id = '{pid}'"), "admin:x|Cambió la placa en garantía")
        self.assertEqual(self.sql(f"select accion from public.historial where licencia_id = '{p['licencia_id']}' "
                                  f"order by cuando desc limit 1"), "prueba_reabierta")
        # la fila sigue; ese PC y esa cuenta pueden volver a probar (la licencia ya no tiene la prueba vigente)
        self.sql(f"update public.concesiones set hasta = now() - interval '1 day' "
                 f"where licencia_id = '{p['licencia_id']}'")
        self.prueba(uid, h1, h2)
        self.assertEqual(self.sql(f"select count(*) from public.pruebas where cuenta_id = '{uid}'"), "2")
        lista = self.j(f"select licencia.admin_pruebas('{uid}', null)")
        self.assertEqual(sorted(x["reabierta"] is None for x in lista), [False, True])

    def test_admin_pruebas_por_equipo(self):
        uid, h1, h2 = self.pg.user(), huella(), huella()
        self.entrar(uid, h1, h2, prueba=True)
        eq = self.sql(f"select id from public.equipos where huella = '{h1}'")
        lista = self.j(f"select licencia.admin_pruebas(null, '{eq}')")
        self.assertEqual([(x["bloquea"], x["con_placa"]) for x in lista], [(True, True)])
        otro = self.pg.user()
        self.entrar(otro, huella(), h2)                                  # misma placa en la gratuita
        g = self.sql(f"select id from public.equipos_gratuitos where cuenta_id = '{otro}'")
        self.assertEqual(len(self.j(f"select licencia.admin_pruebas(null, '{g}')")), 1)
        with self.assertRaisesRegex(PgError, "no_encontrado"):
            self.sql(f"select licencia.admin_pruebas(null, gen_random_uuid())")
        ficha = self.j(f"select licencia.admin_cliente('{otro}')")
        self.assertEqual(len(ficha["equipos_gratuitos"]), 1)
        self.assertIsNone(ficha["prueba"])

    # ---- entrar con la cuenta
    def test_gratuita_sin_clave_y_sin_ocupar_sitios(self):
        uid = self.pg.user()
        for i in range(5):                                               # cinco PCs en la gratuita
            lid, p, a = self.entrar(uid, huella(), huella(), nombre=f"PC{i}")
            self.assertEqual((p, a["modo"], a["motivo"]), (None, "gratuita", None))
        self.assertEqual(self.sql(f"select count(*) from public.licencias where cuenta_id = '{uid}'"), "1")
        self.assertEqual(self.sql(f"select max_equipos from public.licencias where id = '{lid}'"), "2")
        self.assertEqual(self.sql(f"select count(*) from public.equipos where licencia_id = '{lid}'"), "0")
        self.assertEqual(self.sql(f"select count(*) from public.equipos_gratuitos where cuenta_id = '{uid}'"), "5")
        # paga: los dos primeros que entran ocupan los dos sitios; el tercero sigue en la gratuita, sin error
        self.sql(f"insert into public.contrataciones (licencia_id, producto, composicion_id, origen) "
                 f"select '{lid}', 'PF-PHO', id, 'manual' from public.composiciones where producto = 'PF-PHO' "
                 f"order by version desc limit 1")
        hs = [huella() for _ in range(3)]
        modos = [self.entrar(uid, h)[2] for h in hs]
        self.assertEqual([(m["modo"], m["motivo"]) for m in modos],
                         [("completo", None), ("completo", None), ("gratuita", "limite_equipos")])
        self.assertEqual(self.sql(f"select count(*) from public.equipos where licencia_id = '{lid}'"), "2")
        # la licencia de pago sigue «2 de 2»: la gratuita no cuenta
        ml = self.j(f"select licencia.mis_licencias('{uid}')")
        self.assertEqual((ml[0]["equipos_usados"], ml[0]["equipos_max"]), (2, 2))
        # un PC que pasa a pagar deja de estar en la gratuita
        self.assertEqual(self.sql(f"select count(*) from public.equipos_gratuitos where huella = '{hs[0]}'"), "0")

    def test_la_prueba_solo_en_su_pc(self):
        uid, h1, h2 = self.pg.user(), huella(), huella()
        lid, p, a = self.entrar(uid, h1, h2, prueba=True)
        self.assertEqual((p, a["modo"]), ("empezada", "completo"))
        self.assertEqual(self.sql(f"select licencia.prueba_aqui('{lid}', '{h1}', '{h2}')"), "t")
        # otro PC de la misma cuenta: la prueba no se reparte
        otro = huella()
        self.assertEqual(self.sql(f"select licencia.prueba_aqui('{lid}', '{otro}', null)"), "f")
        _, p2, a2 = self.entrar(uid, otro, prueba=True)
        self.assertEqual((p2, a2["modo"]), ("prueba_usada", "gratuita"))
        # una licencia sin prueba la deja pasar siempre
        self.assertEqual(self.sql(f"select licencia.prueba_aqui('{self.pg.licence()}', '{otro}', null)"), "t")

    def test_cuenta_sin_confirmar_y_peticion(self):
        with self.assertRaisesRegex(PgError, "cuenta_inactiva"):
            self.entrar(self.pg.user(confirmed=False), huella())
        with self.assertRaisesRegex(PgError, "peticion"):
            self.entrar(self.pg.user(), "no-es-huella")
        with self.assertRaisesRegex(PgError, "no_existe"):        # la licencia de otra persona
            self.sql(f"select licencia.cuenta_acceso('{self.pg.user()}', '{self.pg.licence()}', '{huella()}', "
                     f"null, 'x', '1', false)")

    def test_elige_la_licencia_con_algo(self):
        uid = self.pg.user()
        vieja = self.pg.licence(uid)                                     # sin nada
        paga = self.pg.licence(uid, max_equipos=2, producto_pf="PF-ALL")
        lid, _, a = self.entrar(uid, huella())
        self.assertEqual((lid, a["modo"]), (paga, "completo"))
        self.assertNotEqual(vieja, paga)

    def test_clave_rellena_la_placa(self):
        lid = self.pg.licence()
        h1, h2 = huella(), huella()
        self.sql(f"insert into public.equipos (licencia_id, huella) values ('{lid}', '{h1}')")
        self.sql(f"select licencia.equipo_placa('{lid}', '{h1}', 'basura')")
        self.assertEqual(self.sql(f"select huella2 is null from public.equipos where huella = '{h1}'"), "t")
        self.sql(f"select licencia.equipo_placa('{lid}', '{h1}', '{h2.upper()}')")
        self.assertEqual(self.sql(f"select huella2 from public.equipos where huella = '{h1}'"), h2)

    # ---- conservación
    def test_purgar_solo_con_plazo(self):
        uid = self.pg.user()
        self.prueba(uid, huella(), huella())
        self.sql(f"update public.pruebas set hasta = now() - interval '400 days' where cuenta_id = '{uid}'")
        self.sql(f"delete from auth.users where id = '{uid}'")
        self.assertEqual(self.sql("select v::text from public.licencias_config where k = 'huellas_conservar_dias'"),
                         "null")
        self.assertEqual(self.sql("select licencia.huellas_purgar()"), "0")      # pendiente: no borra nada
        self.sql("update public.licencias_config set v = '365' where k = 'huellas_conservar_dias'")
        try:
            self.assertGreaterEqual(int(self.sql("select licencia.huellas_purgar()")), 1)
        finally:
            self.sql("update public.licencias_config set v = 'null' where k = 'huellas_conservar_dias'")

    def test_permisos_y_ajustes(self):
        for fn in ("cuenta_licencia", "cuenta_acceso", "admin_prueba_reabrir", "prueba_empezar"):
            self.assertEqual(self.sql(f"select bool_or(has_function_privilege('anon', p.oid, 'execute')) "
                                      f"from pg_proc p join pg_namespace n on n.oid = p.pronamespace "
                                      f"where n.nspname = 'licencia' and p.proname = '{fn}'"), "f")
        self.assertEqual(self.sql("select v from public.ajustes where k = 'firma_privada'"), "no-tocar")

    def test_founder_ver_sin_aceptar(self):
        """La consulta de la invitación: qué incluye y hasta cuándo, sin aceptarla ni dar el correo invitado."""
        def persona(ok=True):
            uid = self.pg.user(confirmed=ok)
            return uid, self.sql(f"select email from auth.users where id = '{uid}'")

        def invitar(correo, caduca="now() + interval '14 days'"):
            h = huella()
            self.j(f"select licencia.founder_invitar('{correo}', '{{PF-DES}}', now() + interval '400 days', 'n', "
                   f"'{h}', {caduca}, 'admin:prueba')")
            return h

        yo, correo = persona()
        h = invitar(correo)
        ver = lambda uid, hh: self.j(f"select licencia.founder_consultar('{uid}', '{hh}')")
        v = ver(yo, h)
        self.assertEqual((v["estado"], v["ya"], v["correo"], v["nombres"]),
                         ("pendiente", False, "tuyo", ["PHOOTFLOW DESIGN"]))
        self.assertTrue(v["hasta"] and v["caduca"])
        self.assertNotIn(correo, json.dumps(v))                                 # nunca el correo
        otro, _ = persona()
        self.assertEqual(ver(otro, h)["correo"], "otro")
        sin, _ = persona(ok=False)
        try:                                                                    # como al aceptar
            self.assertEqual(ver(sin, h)["correo"], "sin_verificar")
        except PgError as e:
            self.assertIn("cuenta_inactiva", str(e))
        self.assertEqual(self.sql(f"select estado from public.founder_invitaciones where huella = '{h}'"),
                         "pendiente")                                           # ver no acepta nada
        self.assertEqual(self.sql("select count(*) from public.historial where accion like 'founder_acep%'"), "0")
        self.j(f"select licencia.founder_aceptar('{yo}', '{h}')")
        self.assertEqual((ver(yo, h)["estado"], ver(yo, h)["ya"]), ("aceptada", True))
        for uid, hh, codigo in [(otro, h, "usada"), (yo, huella(), "invitacion_no_valida")]:
            with self.assertRaisesRegex(PgError, codigo):
                ver(uid, hh)
        u3, c3 = persona()
        h3 = invitar(c3, caduca="now() + interval '1 second'")
        time.sleep(1.5)
        with self.assertRaisesRegex(PgError, "caducada"):
            ver(u3, h3)
        u4, c4 = persona()
        h4 = invitar(c4)
        iid = self.sql(f"select id from public.founder_invitaciones where huella = '{h4}'")
        self.sql(f"select licencia.founder_retirar('{iid}', 'admin:x')")
        with self.assertRaisesRegex(PgError, "retirada"):
            ver(u4, h4)

    def test_idempotente_y_down(self):
        self.sql("delete from public.pruebas")          # las de otras pruebas: sin la 014, dos de una persona cuentan como vivas
        self.pg.apply("014_gratuita_cuenta.sql")
        self.pg.apply("014_gratuita_cuenta_down.sql")
        self.assertEqual(self.sql("select to_regclass('public.equipos_gratuitos') is null"), "t")
        self.assertEqual(self.sql("select count(*) from information_schema.columns "
                                  "where table_name = 'pruebas' and column_name = 'huella2'"), "0")
        self.assertEqual(self.sql("select to_regprocedure('licencia.prueba_empezar(uuid, text)') is not null"), "t")
        self.pg.apply("014_gratuita_cuenta_down.sql")
        self.pg.apply("014_gratuita_cuenta.sql")
        self.assertEqual(self.sql("select v from public.ajustes where k = 'firma_privada'"), "no-tocar")


class SinPrecios015(unittest.TestCase):
    """015: encender sin cobrar. Sin tarifa publicada ni nada a la venta; la prueba y los PC, como antes."""
    pg: Pg

    @classmethod
    def setUpClass(cls):
        cls.pg = Pg("pf-licencias-015")
        try:
            cls.pg.start()
        except RuntimeError as e:
            raise unittest.SkipTest(str(e))
        cls.pg.base(hasta="015")

    @classmethod
    def tearDownClass(cls):
        cls.pg.stop()

    def sql(self, q):
        return self.pg.sql(q)

    def test_sin_tarifa_ni_venta(self):
        self.assertEqual(self.sql("select licencia.tarifa() is null"), "t")
        self.assertEqual(self.sql("select count(*) from public.oferta where estado = 'venta'"), "0")
        with self.assertRaises(PgError) as e:
            self.sql("select licencia.presupuesto(array['PF-PHO'], '{}', 'mensual')")
        self.assertIn("no_existe", str(e.exception))
        uid = self.pg.user()
        with self.assertRaises(PgError):
            self.sql(f"select licencia.cesta_plan('{uid}', array['PF-PHO'], 'mensual')")
        self.assertEqual(self.sql("select count(*) from public.planes"), "0")

    def test_la_prueba_sigue_con_30_dias_y_2_pc(self):
        uid = self.pg.user()
        r = json.loads(self.sql(f"select licencia.prueba_empezar('{uid}', '{huella()}', null)"))
        self.assertEqual(r["dias"], 30)
        self.assertEqual(self.sql(f"select max_equipos from public.licencias where id = '{r['licencia_id']}'"), "2")
        self.assertEqual(self.sql("select v from public.ajustes where k = 'firma_privada'"), "no-tocar")

    def test_down_y_otra_vez(self):
        self.pg.apply("015_sin_precios_down.sql")
        self.assertEqual(self.sql("select (licencia.tarifa()->>'familia_cent')::int"), "1295")
        self.assertEqual(self.sql("select string_agg(producto, ',' order by producto) from public.oferta "
                                  "where estado = 'venta'"), "PF-CRV,PF-FSH,PF-PHO")
        self.pg.apply("015_sin_precios.sql")
        self.pg.apply("015_sin_precios.sql")                       # idempotente
        self.assertEqual(self.sql("select licencia.tarifa() is null"), "t")
        self.assertEqual(self.sql("select count(*) from public.oferta where estado = 'venta'"), "0")


class PublicarTarifa016(unittest.TestCase):
    """016: abrir la venta con la tarifa de D-465. Preparada, no aplicada en el real."""
    pg: Pg

    @classmethod
    def setUpClass(cls):
        cls.pg = Pg("pf-licencias-016")
        try:
            cls.pg.start()
        except RuntimeError as e:
            raise unittest.SkipTest(str(e))
        cls.pg.base(hasta="016")

    @classmethod
    def tearDownClass(cls):
        cls.pg.stop()

    def sql(self, q):
        return self.pg.sql(q)

    def setUp(self):
        self.pg.apply("016_publicar_tarifa.sql")                  # cada prueba empieza publicada (idempotente)

    def total(self, familias, periodo):
        arr = "array[" + ",".join(f"'{f}'" for f in familias) + "]"
        return int(self.sql(f"select (licencia.presupuesto({arr}, '{{}}', '{periodo}')->>'total_cent')"))

    def test_importes_de_d465(self):
        t = json.loads(self.sql("select licencia.tarifa()"))
        self.assertEqual((t["familia_cent"], t["espacio_cent"], t["completo_cent"]), (1295, 495, 4300))
        self.assertEqual((t["meses_anual"], t["prueba_dias"], t["pcs"]), (10, 30, 2))
        self.assertEqual(self.sql("select string_agg(producto, ',' order by producto) from public.oferta "
                                  "where estado = 'venta'"), "PF-CRV,PF-FSH,PF-PHO")
        self.assertEqual(self.total(["PF-PHO"], "mensual"), 1295)
        self.assertEqual(self.total(["PF-PHO"], "anual"), 12950)
        self.assertEqual(self.total(["PF-PHO", "PF-CRV"], "mensual"), 2331)          # −10 %
        self.assertEqual(self.total(["PF-PHO", "PF-CRV", "PF-FSH"], "mensual"), 2720)  # −30 %, al céntimo

    def test_sin_precios_de_stripe_no_se_compra(self):
        nec = json.loads(self.sql("select licencia.tarifa_necesarios()"))
        self.assertEqual(len(nec), 14)                             # 7 cestas × mensual y anual
        self.assertTrue(all(n["plan"] is None for n in nec))
        uid = self.pg.user()
        with self.assertRaises(PgError) as e:
            self.sql(f"select licencia.cesta_plan('{uid}', array['PF-PHO'], 'mensual')")
        self.assertIn("precio_no_listo", str(e.exception))

    def test_down_vuelve_a_la_015(self):
        self.pg.apply("016_publicar_tarifa_down.sql")
        self.assertEqual(self.sql("select licencia.tarifa() is null"), "t")
        self.assertEqual(self.sql("select count(*) from public.oferta where estado = 'venta'"), "0")
        self.assertEqual(self.sql("select nota like '%sin publicar (015)' from public.tarifas where version = 1"), "t")
        self.pg.apply("016_publicar_tarifa_down.sql")             # idempotente
        self.pg.apply("016_publicar_tarifa.sql")
        self.assertEqual(self.sql("select (licencia.tarifa()->>'familia_cent')::int"), "1295")
        self.assertEqual(self.sql("select v from public.ajustes where k = 'firma_privada'"), "no-tocar")

    def test_importe_cambiado_no_publica(self):
        self.pg.apply("016_publicar_tarifa_down.sql")
        self.sql("update public.tarifas set familia_cent = 1395 where version = 1")
        try:
            with self.assertRaises(PgError) as e:
                self.pg.apply("016_publicar_tarifa.sql")
            self.assertIn("tarifa_distinta", str(e.exception))
            self.assertEqual(self.sql("select licencia.tarifa() is null"), "t")
            self.assertEqual(self.sql("select count(*) from public.oferta where estado = 'venta'"), "0")
        finally:
            self.sql("update public.tarifas set familia_cent = 1295 where version = 1")


CRON_FALSO = """
create schema if not exists cron;
create table if not exists cron.job (jobname text primary key, schedule text not null, command text not null);
create or replace function cron.schedule(n text, s text, c text) returns bigint language sql as $$
    insert into cron.job values (n, s, c) on conflict (jobname) do update set schedule = excluded.schedule,
        command = excluded.command returning 1::bigint $$;
create or replace function cron.unschedule(n text) returns boolean language sql as $$
    with d as (delete from cron.job where jobname = n returning 1) select exists (select 1 from d) $$;
"""


def _cuerpo_014(nombre: str) -> str:
    """md5 del cuerpo de una función tal como la escribe la 014 (lo que Postgres guarda en prosrc)."""
    import hashlib, os, re
    mig = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "servidor_licencias", "migraciones")
    with open(os.path.join(mig, "014_gratuita_cuenta.sql"), encoding="utf-8") as f:
        sql = f.read()
    m = re.search(r"function licencia\." + nombre + r"\(.*?as \$\$(.*?)\$\$;", sql, re.S)
    return hashlib.md5(m.group(1).encode()).hexdigest()


class PlazosConservacion017(unittest.TestCase):
    """017: 3 años para las huellas de la prueba, 12 meses para los avisos de seguridad, cada día con pg_cron."""
    pg: Pg

    @classmethod
    def setUpClass(cls):
        cls.pg = Pg("pf-licencias-017")
        try:
            cls.pg.start()
        except RuntimeError as e:
            raise unittest.SkipTest(str(e))
        cls.pg.base(hasta="016")
        cls.pg.sql(CRON_FALSO)                                   # pg_cron no está en el Postgres local
        cls.pg.apply("017_plazos_conservacion.sql")

    @classmethod
    def tearDownClass(cls):
        cls.pg.stop()

    def sql(self, q):
        return self.pg.sql(q)

    def setUp(self):
        self.pg.apply("017_plazos_conservacion.sql")             # idempotente
        self.sql("delete from public.pruebas; delete from public.eventos_seguridad")

    def test_plazos_y_tarea(self):
        self.assertEqual(self.sql("select licencia.config_int('huellas_conservar_dias', null)"), "1095")
        self.assertEqual(self.sql("select licencia.config_int('eventos_conservar_meses', null)"), "12")
        self.assertEqual(self.sql("select schedule || ' ' || command from cron.job "
                                  "where jobname = 'phootflow-purgar-plazos'"), "41 3 * * * select licencia.purgar_plazos()")
        self.assertEqual(self.sql("select count(*) from cron.job"), "1")
        self.assertEqual(self.sql("select has_function_privilege('anon', 'licencia.purgar_plazos()', 'execute')"), "f")

    def test_purga_lo_que_paso_el_plazo(self):
        uid = self.pg.user()
        self.sql(f"""
            insert into public.pruebas (cuenta_id, huella, hasta) values
                (null, '{huella()}', now() - interval '1100 days'),
                (null, '{huella()}', now() - interval '1000 days'),
                ('{uid}', '{huella()}', now() - interval '1200 days');
            insert into public.eventos_seguridad (usuario_id, tipo, cuando) values
                (null, 'entrada', now() - interval '13 months'),
                ('{uid}', 'entrada', now() - interval '13 months'),
                ('{uid}', 'entrada', now() - interval '11 months')""")
        r = json.loads(self.sql("select licencia.purgar_plazos()"))
        self.assertEqual(r, {"pruebas": 2, "eventos": 2})                           # también la de la cuenta viva
        self.assertEqual(self.sql("select count(*) from public.pruebas"), "1")
        self.assertEqual(self.sql("select hasta > now() - interval '1095 days' from public.pruebas"), "t")
        self.assertEqual(self.sql("select count(*) from public.eventos_seguridad "        # crear la cuenta deja uno de hoy
                                  "where cuando < now() - interval '1 month'"), "1")
        self.assertEqual(json.loads(self.sql("select licencia.purgar_plazos()")), {"pruebas": 0, "eventos": 0})
        self.assertEqual(self.sql("select v from public.ajustes where k = 'firma_privada'"), "no-tocar")

    def test_down_y_otra_vez(self):
        self.pg.apply("017_plazos_conservacion_down.sql")
        self.assertEqual(self.sql("select md5(prosrc) from pg_proc where oid = 'licencia.huellas_purgar()'::regprocedure"),
                         _cuerpo_014("huellas_purgar"))                       # la de la 014, letra por letra
        self.assertEqual(self.sql("select count(*) from cron.job"), "0")
        self.assertEqual(self.sql("select to_regprocedure('licencia.purgar_plazos()') is null"), "t")
        self.assertEqual(self.sql("select licencia.config_int('huellas_conservar_dias', null) is null"), "t")
        self.assertEqual(self.sql("select licencia.huellas_purgar()"), "0")
        self.pg.apply("017_plazos_conservacion_down.sql")        # idempotente
        self.pg.apply("017_plazos_conservacion.sql")
        self.assertEqual(self.sql("select count(*) from cron.job"), "1")


def _cuerpo(archivo: str, nombre: str) -> str:
    """md5 del cuerpo de una función tal como la escribe una migración (lo que Postgres guarda en prosrc)."""
    import hashlib, os, re
    mig = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "servidor_licencias", "migraciones")
    with open(os.path.join(mig, archivo), encoding="utf-8") as f:
        sql = f.read()
    m = re.search(r"function licencia\." + nombre + r"\(.*?as \$\$(.*?)\$\$;", sql, re.S)
    return hashlib.md5(m.group(1).encode()).hexdigest()


class LicenciaPersonal018(unittest.TestCase):
    """018: la licencia que crea comprar o aceptar founder nace con 2 PC (D-274), no con 1."""
    pg: Pg

    @classmethod
    def setUpClass(cls):
        cls.pg = Pg("pf-licencias-018")
        try:
            cls.pg.start()
        except RuntimeError as e:
            raise unittest.SkipTest(str(e))
        cls.pg.base(hasta="015")
        cls.pg.apply("018_licencia_personal_pcs.sql")

    @classmethod
    def tearDownClass(cls):
        cls.pg.stop()

    def sql(self, q):
        return self.pg.sql(q)

    def pcs_de_nueva(self) -> str:
        uid = self.pg.user()
        lid = self.sql(f"select licencia.licencia_personal('{uid}')")
        self.assertEqual(self.sql(f"select licencia.licencia_personal('{uid}')"), lid)   # la misma, no otra
        return self.sql(f"select max_equipos from public.licencias where id = '{lid}'")

    def test_nueva_con_2_pc_sin_tarifa_publicada(self):
        self.assertEqual(self.sql("select licencia.tarifa() is null"), "t")             # como hoy, con la 015
        self.assertEqual(self.pcs_de_nueva(), "2")

    def test_founder_aceptado_con_2_pc(self):
        uid = self.pg.user()
        correo = self.sql(f"select email from auth.users where id = '{uid}'")
        h = "a" * 64
        self.sql(f"select licencia.founder_invitar('{correo}', array['todo'], null, '', '{h}', "
                 f"now() + interval '7 days', 'prueba')")
        r = json.loads(self.sql(f"select licencia.founder_aceptar('{uid}', '{h}')"))
        self.assertEqual(self.sql(f"select max_equipos from public.licencias where id = '{r['licencia']}'"), "2")

    def test_las_de_antes_no_cambian(self):
        self.assertEqual(self.sql(f"select max_equipos from public.licencias where clave = '{LEGADO}'"), "1")

    def test_down_vuelve_a_la_008(self):
        self.pg.apply("018_licencia_personal_pcs_down.sql")
        try:
            self.assertEqual(self.sql("select md5(prosrc) from pg_proc "
                                      "where oid = 'licencia.licencia_personal(uuid)'::regprocedure"),
                             _cuerpo("008_pagos.sql", "licencia_personal"))
            self.assertEqual(self.pcs_de_nueva(), "1")
        finally:
            self.pg.apply("018_licencia_personal_pcs.sql")
            self.pg.apply("018_licencia_personal_pcs.sql")       # idempotente
        self.assertEqual(self.pcs_de_nueva(), "2")
        self.assertEqual(self.sql("select has_function_privilege('anon', 'licencia.licencia_personal(uuid)', "
                                  "'execute')"), "f")


class Modulos3D019(unittest.TestCase):
    """019: FORMS, SCULPT y RENDER en el catálogo; «todo» y PF-3D los dan; los founders ya aceptados los reciben."""
    pg: Pg
    TRES = ("environment.forms.access", "environment.sculpt.access", "environment.render.access")

    @classmethod
    def setUpClass(cls):
        cls.pg = Pg("pf-licencias-019")
        try:
            cls.pg.start()
        except RuntimeError as e:
            raise unittest.SkipTest(str(e))
        cls.pg.base(hasta="015")
        cls.pg.apply("018_licencia_personal_pcs.sql")
        cls.todo = cls.founder(["todo"])
        cls.tres_d = cls.founder(["PF-3D"])
        cls.pho = cls.founder(["PF-PHO"])
        cls.pf_all = cls.pg.sql("select derechos::text from public.composiciones where producto = 'PF-ALL' "
                                "order by version desc limit 1")
        cls.pg.apply("019_modulos_3d.sql")

    @classmethod
    def founder(cls, opciones):
        uid = cls.pg.user()
        correo = cls.pg.sql(f"select email from auth.users where id = '{uid}'")
        h = uuid.uuid4().hex * 2
        ops = "array[" + ",".join(f"'{o}'" for o in opciones) + "]"
        cls.pg.sql(f"select licencia.founder_invitar('{correo}', {ops}, null, '', '{h}', now() + interval '7 days', 't')")
        return json.loads(cls.pg.sql(f"select licencia.founder_aceptar('{uid}', '{h}')"))["licencia"]

    @classmethod
    def tearDownClass(cls):
        cls.pg.stop()

    def sql(self, q):
        return self.pg.sql(q)

    def vivos(self, lid):
        return set(filter(None, self.sql(f"select string_agg(derecho, ',') from public.concesiones where licencia_id = "
                                         f"'{lid}' and (hasta is null or hasta > now())").split(",")))

    def test_todo_y_3d_los_tienen_photography_no(self):
        self.assertTrue(set(self.TRES) <= self.vivos(self.todo))
        self.assertTrue(set(self.TRES) <= self.vivos(self.tres_d))
        self.assertFalse(set(self.TRES) & self.vivos(self.pho))
        self.assertEqual(len(self.vivos(self.todo)), int(self.sql("select count(*) from public.derechos where activo")))

    def test_pf_all_y_la_prueba_no_cambian(self):
        self.assertEqual(self.sql("select derechos::text from public.composiciones where producto = 'PF-ALL' "
                                  "order by version desc limit 1"), self.pf_all)
        r = json.loads(self.sql(f"select licencia.prueba_empezar('{self.pg.user()}', '{huella()}', null)"))
        self.assertEqual(r["dias"], 30)
        self.assertEqual(self.sql("select v from public.ajustes where k = 'firma_privada'"), "no-tocar")

    def test_down_y_otra_vez(self):
        self.pg.apply("019_modulos_3d_down.sql")
        try:
            self.assertFalse(set(self.TRES) & self.vivos(self.todo))
            self.assertFalse(set(self.TRES) & self.vivos(self.tres_d))
            self.assertEqual(self.sql("select count(*) from public.composiciones where nota like '019%'"), "0")
        finally:
            self.pg.apply("019_modulos_3d.sql")
            self.pg.apply("019_modulos_3d.sql")                  # idempotente
        self.assertTrue(set(self.TRES) <= self.vivos(self.todo))
        self.assertEqual(self.sql("select count(*) from public.composiciones where nota like '019%'"), "1")


class FounderModulosPcs021(unittest.TestCase):
    """021: founders con módulos sueltos (`env:<módulo>`) y con su número de ordenadores."""
    pg: Pg

    @classmethod
    def setUpClass(cls):
        cls.pg = Pg("pf-licencias-021")
        try:
            cls.pg.start()
        except RuntimeError as e:
            raise unittest.SkipTest(str(e))
        cls.pg.base(hasta="015")
        for m in ("018_licencia_personal_pcs.sql", "019_modulos_3d.sql", "021_founder_modulos_pcs.sql"):
            cls.pg.apply(m)

    @classmethod
    def tearDownClass(cls):
        cls.pg.stop()

    def sql(self, q):
        return self.pg.sql(q)

    def invitar(self, opciones, equipos=None):
        uid = self.pg.user()
        correo = self.sql(f"select email from auth.users where id = '{uid}'")
        h = uuid.uuid4().hex * 2
        ops = "array[" + ",".join(f"'{o}'" for o in opciones) + "]"
        iid = json.loads(self.sql(f"select licencia.founder_invitar('{correo}', {ops}, null, '', '{h}', "
                                  f"now() + interval '7 days', 't')"))["id"]
        if equipos is not None:
            self.sql(f"select licencia.founder_equipos('{iid}', {equipos}, 't')")
        return iid, uid, h

    def aceptar(self, uid, h):
        return json.loads(self.sql(f"select licencia.founder_aceptar('{uid}', '{h}')"))["licencia"]

    def vivos(self, lid):
        return set(filter(None, self.sql(f"select string_agg(derecho, ',') from public.concesiones where licencia_id = "
                                         f"'{lid}' and (hasta is null or hasta > now())").split(",")))

    def test_modulo_suelto_y_producto(self):
        iid, uid, h = self.invitar(["env:sculpt", "WS-TATTOO"])
        lid = self.aceptar(uid, h)
        v = self.vivos(lid)
        self.assertIn("environment.sculpt.access", v)
        self.assertIn("workspace.tattoo.access", v)
        self.assertNotIn("environment.forms.access", v)
        nombres = self.sql(f"select licencia._founder_nombres(opciones)::text from public.founder_invitaciones "
                           f"where id = '{iid}'")
        self.assertIn("SCULPT", nombres)

    def test_modulo_que_no_existe_no_vale(self):
        for malo in (["env:nada"], ["env:"], ["todo", "env:forms"], ["env:tattoo"]):
            with self.assertRaises(RuntimeError, msg=malo):
                self.invitar(malo)

    def test_ordenadores_al_aceptar_y_al_cambiar(self):
        iid, uid, h = self.invitar(["todo"], equipos=5)
        lid = self.aceptar(uid, h)
        self.assertEqual(self.sql(f"select max_equipos from public.licencias where id = '{lid}'"), "5")
        self.sql(f"select licencia.founder_equipos('{iid}', 3, 't')")
        self.assertEqual(self.sql(f"select max_equipos from public.licencias where id = '{lid}'"), "3")
        self.assertEqual(self.sql(f"select count(*) from public.historial where accion = 'founder_equipos' and "
                                  f"licencia_id = '{lid}'"), "1")
        with self.assertRaises(RuntimeError):
            self.sql(f"select licencia.founder_equipos('{iid}', 11, 't')")

    def test_sin_numero_queda_el_de_la_tarifa(self):
        _, uid, h = self.invitar(["PF-PHO"])
        lid = self.aceptar(uid, h)
        self.assertEqual(self.sql(f"select max_equipos from public.licencias where id = '{lid}'"), "2")

    def test_solo_service_role(self):
        self.assertEqual(self.sql("select has_function_privilege('authenticated', "
                                  "'licencia.founder_equipos(uuid, integer, text)', 'execute')"), "f")

    def test_down_para_si_hay_modulos_y_si_no_vuelve(self):
        pg = Pg("pf-licencias-021b")
        pg.start()
        try:
            pg.base(hasta="015")
            for m in ("018_licencia_personal_pcs.sql", "019_modulos_3d.sql", "021_founder_modulos_pcs.sql"):
                pg.apply(m)
            pg.apply("021_founder_modulos_pcs_down.sql")
            self.assertEqual(pg.sql("select count(*) from information_schema.columns where table_name = "
                                    "'founder_invitaciones' and column_name = 'equipos'"), "0")
            pg.apply("021_founder_modulos_pcs.sql")
            pg.apply("021_founder_modulos_pcs.sql")
            uid = pg.user()
            correo = pg.sql(f"select email from auth.users where id = '{uid}'")
            pg.sql(f"select licencia.founder_invitar('{correo}', array['env:forms'], null, '', '{'b' * 64}', "
                   "now() + interval '7 days', 't')")
            with self.assertRaises(RuntimeError):
                pg.apply("021_founder_modulos_pcs_down.sql")
        finally:
            pg.stop()


class TurnosGratuitos022(unittest.TestCase):
    """022: los turnos del entorno gratuito, con los mismos casos que turnos.py (tests/data/turnos_casos.json)."""
    pg: Pg

    @classmethod
    def setUpClass(cls):
        cls.pg = Pg("pf-licencias-022")
        try:
            cls.pg.start()
        except RuntimeError as e:
            raise unittest.SkipTest(str(e))
        cls.pg.base(hasta="014")
        cls.pg.apply("022_turnos_gratuitos.sql")
        cls.pg.apply("022_turnos_gratuitos.sql")                     # idempotente
        # un entorno «nuevo» para los casos, como si saliera Video: en el catálogo, aún sin turnos
        cls.pg.sql("insert into public.productos (codigo, nombre, categoria) values ('PF-VID', 'Video', 'principal') "
                   "on conflict do nothing")

    @classmethod
    def tearDownClass(cls):
        cls.pg.stop()

    def sql(self, q):
        return self.pg.sql(q)

    def disponibles(self, lista):
        self.sql("update public.entornos_gratuitos set activo = false")
        for i, c in enumerate(lista):
            self.sql(f"insert into public.entornos_gratuitos (codigo, orden) values ('{c}', {i}) "
                     f"on conflict (codigo) do update set activo = true, orden = {i}")

    def elegir(self, uid, h, e, dia, quedarse=False, sin_esperar=False):
        t = f"to_timestamp(1800000000 + {dia} * 86400)"
        return json.loads(self.sql(f"select licencia._turno_elegir('{uid}', '{h}', null, '{e}', {quedarse}, "
                                   f"{sin_esperar}, {t})"))

    def test_los_casos_comunes(self):
        import turnos as T
        casos = json.loads((Path(__file__).with_name("data") / "turnos_casos.json").read_text(encoding="utf-8"))
        for c in casos["casos"]:
            uid, h = self.pg.user(), uuid.uuid4().hex
            got, want = [], []
            for p in c["pasos"]:
                self.disponibles(p.get("disponibles", casos["disponibles"]))
                r = self.elegir(uid, h, p["e"], p["dia"], p.get("quedarse", False), p.get("sin_esperar", False))
                if r["ok"]:
                    got.append(("ok", r["estado"]["fijo"] if "fijo" in p else None))
                else:
                    got.append((r["code"], None))
                want.append(("ok", p.get("fijo")) if p.get("ok") else (p["err"], None))
            self.assertEqual(got, want, c["nombre"])
        self.disponibles(casos["disponibles"])
        self.assertTrue(T.DIAS == 30)

    def test_status_igual_que_turnos_py(self):
        import turnos as T
        D4 = ["PF-PHO", "PF-CRV", "PF-FSH", "PF-3D"]
        self.disponibles(D4)
        uid, h = self.pg.user(), uuid.uuid4().hex
        st = T.nuevo()
        for dia, e in ((0, "PF-PHO"), (30, "PF-CRV")):
            self.assertTrue(self.elegir(uid, h, e, dia)["ok"])
            st = T.elegir(st, e, D4, 1_800_000_000 + dia * T.DIA)
        ahora = 1_800_000_000 + 40 * T.DIA
        got = json.loads(self.sql(f"select licencia._turno_status('{uid}', '{h}', null, to_timestamp({ahora}))"))
        want = T.status(st, D4, ahora)
        for k in ("actual", "probados", "fijo", "nuevos", "quedarse", "puede", "desde"):
            self.assertEqual(got[k], want[k], k)

    def test_otra_cuenta_en_el_mismo_pc_no_empieza_de_cero(self):
        self.disponibles(["PF-PHO", "PF-CRV", "PF-FSH", "PF-3D"])
        h = uuid.uuid4().hex
        a, b = self.pg.user(), self.pg.user()
        self.assertTrue(self.elegir(a, h, "PF-PHO", 0)["ok"])
        r = self.elegir(b, h, "PF-CRV", 1)
        self.assertEqual(r["code"], "pronto")
        self.assertEqual(self.elegir(b, h, "PF-PHO", 1)["code"], "mismo")

    def test_la_misma_cuenta_en_otro_pc_tampoco(self):
        self.disponibles(["PF-PHO", "PF-CRV", "PF-FSH", "PF-3D"])
        a = self.pg.user()
        self.assertTrue(self.elegir(a, uuid.uuid4().hex, "PF-PHO", 0)["ok"])
        self.assertEqual(self.elegir(a, uuid.uuid4().hex, "PF-CRV", 1)["code"], "pronto")

    def test_devolver_un_turno_con_motivo(self):
        self.disponibles(["PF-PHO", "PF-CRV", "PF-FSH", "PF-3D"])
        a, h = self.pg.user(), uuid.uuid4().hex
        self.assertTrue(self.elegir(a, h, "PF-PHO", 0)["ok"])
        tid = self.sql(f"select id from public.turnos_gratuitos where cuenta_id = '{a}'")
        self.assertFalse(json.loads(self.sql(f"select licencia.turno_devolver({tid}, 'soporte', ' ')"))["ok"])
        self.assertTrue(json.loads(self.sql(f"select licencia.turno_devolver({tid}, 'soporte', 'PC reparado')"))["ok"])
        self.assertTrue(self.elegir(a, h, "PF-CRV", 1)["ok"])        # vuelve a empezar
        self.assertEqual(self.sql(f"select count(*) from public.turnos_gratuitos where cuenta_id = '{a}'"), "2")

    def test_la_hora_es_la_del_servidor_y_nadie_mas_lo_llama(self):
        self.assertEqual(self.sql("select has_function_privilege('authenticated', "
                                  "'licencia.turno_elegir(uuid,text,text,text,boolean,boolean)', 'execute')"), "f")
        self.assertEqual(self.sql("select has_function_privilege('service_role', "
                                  "'licencia._turno_elegir(uuid,text,text,text,boolean,boolean,timestamptz)', 'execute')"),
                         "f")
        self.assertEqual(self.sql("select has_function_privilege('service_role', "
                                  "'licencia.turno_elegir(uuid,text,text,text,boolean,boolean)', 'execute')"), "t")
        self.assertEqual(self.sql("select licencia.config_int('turno_dias', 0)"), "30")

    def test_down_se_niega_con_turnos_y_deshace_sin_ellos(self):
        pg = Pg("pf-licencias-022b")
        try:
            pg.start()
        except RuntimeError as e:
            self.skipTest(str(e))
        try:
            pg.base(hasta="014")
            pg.apply("022_turnos_gratuitos.sql")
            pg.apply("022_turnos_gratuitos_down.sql")
            self.assertEqual(pg.sql("select to_regclass('public.turnos_gratuitos') is null"), "t")
            pg.apply("022_turnos_gratuitos.sql")
            uid = pg.user()
            pg.sql(f"select licencia._turno_elegir('{uid}', '{uuid.uuid4().hex}', null, 'PF-PHO', false, false, now())")
            with self.assertRaises(RuntimeError):
                pg.apply("022_turnos_gratuitos_down.sql")
        finally:
            pg.stop()
