"""Migración 005 de LICENSING (licencia ↔ cuenta, equipos con bloqueo, liberar, prueba gratuita) en un Postgres
de verdad (tests/licencias_pg.py). Se salta sin Docker en WSL o sin la imagen.

Qué NO se prueba así: el Supabase de verdad (Auth, PostgREST, la versión de Postgres) ni la función `licencias`
desplegada: de ella se comprueba que lo que hace hoy con una clave sigue igual con la 005 aplicada.
"""
from __future__ import annotations

import time
import unittest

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
