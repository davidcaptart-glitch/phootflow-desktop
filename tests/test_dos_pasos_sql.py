"""023 · verificación en dos pasos (D-491, piezas A y B) sobre un Postgres de verdad (Docker en WSL).

El `auth` es el sustituto de tests/data/supabase_auth_stub.sql: `auth.sessions.aal` y `auth.mfa_factors` como los guarda
GoTrue (allí son enums; las funciones comparan con ::text)."""
import json
import unittest
import uuid

from tests.licencias_pg import PgError, Pg

H = lambda: uuid.uuid4().hex + uuid.uuid4().hex        # una huella de 64


class DosPasos023(unittest.TestCase):
    pg: Pg

    @classmethod
    def setUpClass(cls):
        cls.pg = Pg("pf-dos-pasos-023")
        try:
            cls.pg.start()
        except RuntimeError as e:
            raise unittest.SkipTest(str(e))
        cls.pg.base(hasta="014")
        cls.pg.apply("023_dos_pasos.sql")
        cls.pg.apply("023_dos_pasos.sql")                       # idempotente

    @classmethod
    def tearDownClass(cls):
        cls.pg.stop()

    def sql(self, q):
        return self.pg.sql(q)

    def sesion(self, uid, aal="aal1", hace_min=0):
        return self.sql(f"insert into auth.sessions (user_id, aal, created_at) values ('{uid}', '{aal}', "
                        f"now() - interval '{hace_min} minutes') returning id")

    def factor(self, uid, hace_min=0):
        return self.sql(f"insert into auth.mfa_factors (user_id, status, created_at, updated_at) values ('{uid}', "
                        f"'verified', now() - interval '{hace_min} minutes', now() - interval '{hace_min} minutes') "
                        f"returning id")

    def paso(self, uid, s):
        return self.sql(f"select identidad.segundo_paso('{uid}', '{s}')")

    def setUp(self):
        self.sql("update identidad.dos_pasos_config set v = '\"con_factor\"' where k = 'modo';"
                 "update identidad.dos_pasos_config set v = 'null' where k = 'obligatorio_desde'")

    # ---- A
    def test_sin_factor_nada_cambia(self):
        u = self.pg.user()
        self.assertEqual(self.paso(u, self.sesion(u)), "ok")

    def test_con_factor_una_sesion_de_contrasena_no_basta(self):
        u = self.pg.user()
        self.factor(u, hace_min=60)
        self.assertEqual(self.paso(u, self.sesion(u)), "codigo")
        self.assertEqual(self.paso(u, self.sesion(u, "aal2")), "ok")

    def test_lo_abierto_antes_del_factor_no_se_cierra(self):
        u = self.pg.user()
        vieja = self.sesion(u, hace_min=120)
        self.factor(u, hace_min=60)
        self.assertEqual(self.paso(u, vieja), "ok")

    def test_apagado_es_como_hoy(self):
        u = self.pg.user()
        self.factor(u, hace_min=60)
        self.sql("update identidad.dos_pasos_config set v = '\"apagado\"' where k = 'modo'")
        self.assertEqual(self.paso(u, self.sesion(u)), "ok")

    def test_permitir_con_codigo_da_la_sesion_del_programa(self):
        u = self.pg.user()
        self.factor(u, hace_min=60)
        self.assertEqual(self.sql(f"select identidad.consentir('{u}', '{self.sesion(u)}')"), "codigo")
        web = self.sesion(u, "aal2")
        h = H()                                                 # huella del código de autorización de esa vuelta
        self.assertEqual(self.sql(f"select identidad.consentir('{u}', '{web}')"), "ok")   # solo comprueba
        self.assertEqual(self.sql("select count(*) from identidad.consentimientos where uid = '%s'" % u), "0")
        self.assertEqual(self.sql(f"select identidad.consentir('{u}', '{web}', '{h}')"), "ok")
        prog = self.sesion(u)                                   # la del programa: aal1
        self.assertEqual(self.paso(u, prog), "codigo")          # hasta que enseña su código
        self.assertEqual(self.sql(f"select identidad.consentimiento_usar('{u}', '{prog}', '{h}')"), "t")
        self.assertEqual(self.paso(u, prog), "ok")
        self.assertEqual(self.paso(u, prog), "ok")              # y sigue valiendo al renovarla
        self.assertEqual(self.paso(u, self.sesion(u)), "codigo")  # el permiso es para una sola
        self.assertEqual(self.sql(f"select identidad.consentimiento_usar('{u}', '{self.sesion(u)}', '{h}')"), "f")

    def test_g2_otra_sesion_en_ese_rato_no_hereda_el_permitir(self):
        """G2: el «Permitir» no se lo queda quien abra una sesión con la contraseña en esos minutos."""
        u = self.pg.user()
        self.factor(u, hace_min=60)
        web = self.sesion(u, "aal2")
        h = H()
        self.sql(f"select identidad.consentir('{u}', '{web}', '{h}')")
        intruso = self.sesion(u)                                # pregunta antes que el programa
        self.assertEqual(self.paso(u, intruso), "codigo")
        self.assertEqual(self.sql(f"select identidad.consentimiento_usar('{u}', '{intruso}', '{H()}')"), "f")
        prog = self.sesion(u)
        self.assertEqual(self.sql(f"select identidad.consentimiento_usar('{u}', '{prog}', '{h}')"), "t")
        self.assertEqual((self.paso(u, intruso), self.paso(u, prog)), ("codigo", "ok"))

    def test_g2_el_codigo_caduca_y_la_sesion_ha_de_ser_posterior(self):
        u = self.pg.user()
        self.factor(u, hace_min=60)
        web = self.sesion(u, "aal2")
        vieja = self.sesion(u, hace_min=5)                      # anterior al «Permitir»
        h = H()
        self.sql(f"select identidad.consentir('{u}', '{web}', '{h}')")
        self.assertEqual(self.sql(f"select identidad.consentimiento_usar('{u}', '{vieja}', '{h}')"), "f")
        self.sql(f"update identidad.consentimientos set cuando = now() - interval '11 minutes' where huella = '{h}'")
        self.assertEqual(self.sql(f"select identidad.consentimiento_usar('{u}', '{self.sesion(u)}', '{h}')"), "f")

    def test_permitir_saltandose_la_funcion_no_sirve(self):
        u = self.pg.user()
        self.factor(u, hace_min=60)
        self.assertEqual(self.paso(u, self.sesion(u)), "codigo")

    def test_obligatorio_solo_con_el_interruptor_y_pasada_la_fecha(self):
        u = self.pg.user()
        s = self.sesion(u)
        self.sql("update identidad.dos_pasos_config set v = '\"todos\"' where k = 'modo'")
        self.assertEqual(self.paso(u, s), "ok")                 # sin fecha: nada
        self.sql("update identidad.dos_pasos_config set v = to_jsonb((now() + interval '30 days')::text) "
                 "where k = 'obligatorio_desde'")
        self.assertEqual(self.paso(u, s), "ok")                 # en los 30 días de aviso
        est = json.loads(self.sql(f"select identidad.dos_pasos_estado('{u}', '{s}')"))
        self.assertIsNotNone(est["obligatorio_desde"])
        self.sql("update identidad.dos_pasos_config set v = to_jsonb((now() - interval '1 day')::text) "
                 "where k = 'obligatorio_desde'")
        self.assertEqual(self.paso(u, s), "activar")

    # ---- B: códigos
    def test_codigos_un_uso_y_solo_esta_sesion_pone_movil(self):
        u = self.pg.user()
        self.factor(u, hace_min=60)
        hs = [H() for _ in range(10)]
        self.assertEqual(self.sql(f"select identidad.codigos_guardar('{u}', array{hs})"), "10")
        mia, otra = self.sesion(u), self.sesion(u)
        self.assertEqual(self.sql(f"select identidad.codigo_usar('{u}', '{mia}', '{H()}')"), "f")
        self.assertEqual(self.sql(f"select identidad.codigo_usar('{u}', '{mia}', '{hs[0]}')"), "t")
        self.assertEqual(self.sql(f"select identidad.codigo_usar('{u}', '{mia}', '{hs[0]}')"), "f")   # un uso
        self.assertEqual(self.sql(f"select count(*) from auth.sessions where id = '{otra}'"), "0")  # cerrada (G3)
        self.assertEqual(self.paso(u, otra), "codigo")                     # y una cerrada nunca da «ok»
        self.sql(f"delete from auth.mfa_factors where user_id = '{u}'")    # lo hace la función
        self.assertEqual(self.paso(u, mia), "poner_movil")
        nueva = self.sesion(u)
        self.assertEqual(self.paso(u, nueva), "recuperar")                 # sin factor, pero no le vale
        self.factor(u)                                                     # el móvil nuevo, desde mia:
        self.assertEqual(self.paso(u, mia), "poner_movil")                 # hasta que Auth la sube a aal2
        self.sql(f"update auth.sessions set aal = 'aal2' where id = '{mia}'")
        self.assertEqual(self.paso(u, mia), "ok")
        self.assertEqual(self.sql(f"select count(*) from identidad.recuperaciones where uid = '{u}'"), "0")
        self.assertEqual(self.paso(u, nueva), "codigo")                    # ya es una cuenta con móvil
        tipos = self.sql(f"select string_agg(tipo, ',' order by id) from public.eventos_seguridad "
                         f"where usuario_id = '{u}'")
        self.assertIn("codigo_recuperacion_fallo", tipos)
        self.assertIn("codigo_recuperacion_usado", tipos)

    def test_lo_abierto_entre_el_movil_viejo_y_el_nuevo_no_vale(self):
        u = self.pg.user()
        self.factor(u, hace_min=60)
        intrusa = self.sesion(u, hace_min=30)
        hs = [H() for _ in range(10)]
        self.sql(f"select identidad.codigos_guardar('{u}', array{hs})")
        self.paso(u, self.sesion(u, "aal2"))                               # fija el primer factor
        mia = self.sesion(u)
        self.sql(f"select identidad.codigo_usar('{u}', '{mia}', '{hs[1]}')")
        self.sql(f"delete from auth.mfa_factors where user_id = '{u}'")
        self.factor(u)
        self.sql(f"update auth.sessions set aal = 'aal2' where id = '{mia}'")
        self.paso(u, mia)
        intrusa = self.sesion(u, hace_min=0)                               # la de antes la cerró la recuperación
        self.assertEqual(self.paso(u, intrusa), "codigo")

    def _recuperando(self):
        """Una cuenta con móvil y códigos que acaba de usar uno desde `mia` (la función ya quitó el móvil)."""
        u = self.pg.user()
        self.factor(u, hace_min=60)
        hs = [H() for _ in range(10)]
        self.sql(f"select identidad.codigos_guardar('{u}', array{hs})")
        mia = self.sesion(u)
        self.sql(f"select identidad.codigo_usar('{u}', '{mia}', '{hs[0]}')")
        self.sql(f"delete from auth.mfa_factors where user_id = '{u}'")
        return u, mia, hs

    def test_g3_otra_sesion_con_la_contrasena_no_se_queda_la_cuenta(self):
        """G3 (F2 de la revisión): sin factores, Auth deja poner uno a cualquiera con la contraseña; su móvil no termina
        la recuperación de otra sesión y no le da nada (aunque Auth la suba a aal2 y cierre la de la víctima)."""
        u, mia, _ = self._recuperando()
        mala = self.sesion(u)                                              # entra después con la contraseña
        self.factor(u)
        self.sql(f"update auth.sessions set aal = 'aal2' where id = '{mala}'")
        self.sql(f"delete from auth.sessions where user_id = '{u}' and aal = 'aal1'")   # lo que hace Auth
        self.assertEqual(self.paso(u, mala), "recuperar")
        self.assertEqual(self.sql(f"select count(*) from identidad.recuperaciones where uid = '{u}'"), "1")

    def test_g3_ni_en_una_recuperacion_abandonada(self):
        """F2b: una recuperación a medias de hace 30 días sigue sin dejar la cuenta a otro."""
        u, mia, _ = self._recuperando()
        self.sql(f"update identidad.recuperaciones set desde = now() - interval '30 days' where uid = '{u}'")
        mala = self.sesion(u)
        self.factor(u)
        self.sql(f"update auth.sessions set aal = 'aal2' where id = '{mala}'")
        self.assertEqual(self.paso(u, mala), "recuperar")

    def test_g4_perder_la_sesion_a_mitad_siempre_tiene_salida(self):
        """F2c: si se pierde la sesión de la recuperación, la nueva recibe «recuperar» (no «codigo», que sin móvil era
        un bucle) y la retoma con otro código, o sin códigos con la retirada; un móvil de otro se quita al retomarla."""
        u, mia, hs = self._recuperando()
        self.sql(f"delete from auth.sessions where id = '{mia}'")
        nueva = self.sesion(u)
        self.assertEqual(self.paso(u, nueva), "recuperar")
        self.assertEqual(self.sql(f"select identidad.codigo_usar('{u}', '{nueva}', '{hs[1]}')"), "t")
        self.assertEqual(self.paso(u, nueva), "poner_movil")
        # y sin códigos (tras una retirada se borran): la retirada sigue valiendo sin móvil
        self.sql(f"delete from identidad.codigos_recuperacion where uid = '{u}'")
        self.sql(f"delete from auth.sessions where id = '{nueva}'")
        otra = self.sesion(u)
        self.assertEqual(self.paso(u, otra), "recuperar")
        self.assertTrue(self.sql(f"select identidad.retirada_pedir('{u}', '{otra}', '{H()}')"))
        self.sql(f"update identidad.retiradas set efectiva = now() - interval '1 minute' where uid = '{u}'")
        self.assertEqual(self.sql(f"select identidad.retirada_completar('{u}', '{otra}')"), "ok")
        self.assertEqual(self.paso(u, otra), "poner_movil")

    def test_codigos_nuevos_anulan_los_viejos_y_solo_huellas(self):
        u = self.pg.user()
        viejos = [H() for _ in range(10)]
        self.sql(f"select identidad.codigos_guardar('{u}', array{viejos})")
        self.sql(f"select identidad.codigos_guardar('{u}', array{[H() for _ in range(10)]})")
        self.assertEqual(self.sql(f"select identidad.codigo_usar('{u}', '{self.sesion(u)}', '{viejos[0]}')"), "f")
        with self.assertRaises(RuntimeError):
            self.sql(f"select identidad.codigos_guardar('{u}', array['123456'])")

    # ---- B: retirada sin nada
    def test_retirada_tres_dias_y_se_para_con_el_enlace(self):
        u = self.pg.user()
        self.factor(u, hace_min=60)
        s = self.sesion(u)
        parar = H()
        fin = self.sql(f"select identidad.retirada_pedir('{u}', '{s}', '{parar}')")
        self.assertTrue(fin)
        with self.assertRaises(RuntimeError):                               # una sola a la vez
            self.sql(f"select identidad.retirada_pedir('{u}', '{s}', '{H()}')")
        self.assertEqual(self.sql(f"select identidad.retirada_completar('{u}', '{s}')"), "pronto")
        self.assertEqual(self.sql(f"select identidad.retirada_parar('{H()}')"), "")
        self.assertEqual(self.sql(f"select identidad.retirada_parar('{parar}')"), u)
        self.assertEqual(self.sql(f"select identidad.retirada_completar('{u}', '{s}')"), "no_existe")

    def test_retirada_pasado_el_plazo_desde_su_sesion(self):
        u = self.pg.user()
        self.factor(u, hace_min=60)
        s, otra = self.sesion(u), self.sesion(u)
        self.sql(f"select identidad.retirada_pedir('{u}', '{s}', '{H()}')")
        self.sql(f"update identidad.retiradas set efectiva = now() - interval '1 minute' where uid = '{u}'")
        self.assertEqual(self.sql(f"select identidad.retirada_completar('{u}', '{otra}')"), "otra_sesion")
        self.assertEqual(self.sql(f"select identidad.retirada_completar('{u}', '{s}')"), "ok")
        self.sql(f"delete from auth.mfa_factors where user_id = '{u}'")
        self.assertEqual(self.paso(u, s), "poner_movil")
        self.assertEqual(self.sql(f"select count(*) from auth.sessions where id = '{otra}'"), "0")   # cerrada (G3)
        self.assertEqual(self.paso(u, self.sesion(u)), "recuperar")

    def test_p2_apagado_abre_tambien_permitir(self):
        """`apagado` es la vuelta atrás de emergencia: con el móvil perdido, «Permitir» ha de valer sin código."""
        u = self.pg.user()
        self.factor(u, hace_min=60)
        s = self.sesion(u)
        self.assertEqual(self.sql(f"select identidad.consentir('{u}', '{s}')"), "codigo")
        self.sql("update identidad.dos_pasos_config set v = '\"apagado\"' where k = 'modo'")
        self.assertEqual(self.sql(f"select identidad.consentir('{u}', '{s}')"), "ok")
        self.assertEqual(self.sql(f"select identidad.consentir('{u}', '{s}', '{H()}')"), "ok")
        self.assertEqual(self.sql(f"select count(*) from identidad.consentimientos where uid = '{u}'"), "0")

    def test_p4_retirada_de_una_sesion_perdida_no_se_atasca(self):
        u = self.pg.user()
        self.factor(u, hace_min=60)
        s = self.sesion(u)
        self.sql(f"select identidad.retirada_pedir('{u}', '{s}', '{H()}')")
        viva = self.sesion(u)
        with self.assertRaises(PgError):                       # la de una sesión viva sigue mandando
            self.sql(f"select identidad.retirada_pedir('{u}', '{viva}', '{H()}')")
        self.sql(f"update auth.sessions set updated_at = now() - interval '2 days' where id = '{s}'")   # borró el navegador
        self.assertEqual(self.sql(f"select identidad.dos_pasos_estado('{u}', '{viva}') ->> 'retirada'"), "")
        self.assertTrue(self.sql(f"select identidad.retirada_pedir('{u}', '{viva}', '{H()}')"))
        self.assertEqual(self.sql(f"select string_agg(coalesce(parada_por, '-'), ',' order by id) "
                                  f"from identidad.retiradas where uid = '{u}'"), "sesion_perdida,-")
        self.sql(f"update identidad.retiradas set efectiva = now() - interval '1 minute' where uid = '{u}' "
                 f"and parada is null")
        self.assertEqual(self.sql(f"select identidad.retirada_completar('{u}', '{viva}')"), "ok")

    def test_entrar_con_codigo_para_la_retirada(self):
        u = self.pg.user()
        self.factor(u, hace_min=60)
        self.sql(f"select identidad.retirada_pedir('{u}', '{self.sesion(u)}', '{H()}')")
        self.paso(u, self.sesion(u, "aal2"))
        self.assertEqual(self.sql(f"select parada_por from identidad.retiradas where uid = '{u}'"), "codigo")

    def test_avisos_una_vez_al_dia(self):
        u = self.pg.user()
        self.factor(u, hace_min=60)
        self.sql(f"select identidad.retirada_pedir('{u}', '{self.sesion(u)}', '{H()}')")
        self.assertNotIn(u, self.sql("select string_agg(uid::text, ',') from identidad.retiradas_avisar()"))
        self.sql(f"update identidad.retiradas set ultimo_aviso = now() - interval '1 day' where uid = '{u}'")
        self.assertIn(u, self.sql("select string_agg(uid::text, ',') from identidad.retiradas_avisar()"))
        self.assertNotIn(u, self.sql("select coalesce(string_agg(uid::text, ','), '') from identidad.retiradas_avisar()"))

    def test_solo_el_servidor_lo_llama(self):
        for f in ("identidad.segundo_paso(uuid,uuid)", "identidad.codigo_usar(uuid,uuid,text)",
                  "identidad.retirada_parar(text)"):
            self.assertEqual(self.sql(f"select has_function_privilege('authenticated', '{f}', 'execute')"), "f")
            self.assertEqual(self.sql(f"select has_function_privilege('service_role', '{f}', 'execute')"), "t")
        self.assertEqual(self.sql("select has_table_privilege('authenticated', 'identidad.codigos_recuperacion', "
                                  "'select')"), "f")

    def test_down_se_niega_con_codigos_y_deshace_sin_ellos(self):
        pg = Pg("pf-dos-pasos-023b")
        try:
            pg.start()
        except RuntimeError as e:
            self.skipTest(str(e))
        try:
            pg.base(hasta="014")
            pg.apply("023_dos_pasos.sql")
            pg.apply("023_dos_pasos_down.sql")
            self.assertEqual(pg.sql("select to_regclass('identidad.codigos_recuperacion') is null"), "t")
            pg.apply("023_dos_pasos.sql")
            u = pg.user()
            pg.sql(f"select identidad.codigos_guardar('{u}', array{[H() for _ in range(10)]})")
            with self.assertRaises(RuntimeError):
                pg.apply("023_dos_pasos_down.sql")
        finally:
            pg.stop()


if __name__ == "__main__":
    unittest.main()
