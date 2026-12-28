"""024 · backoffice ampliado, pieza 1 (D-492): Usuarios e Historial, sobre un Postgres de verdad (Docker en WSL)."""
import json
import unittest
import uuid

from tests.licencias_pg import Pg, PgError


class BackofficeUsuarios024(unittest.TestCase):
    pg: Pg

    @classmethod
    def setUpClass(cls):
        cls.pg = Pg("pf-backoffice-024")
        try:
            cls.pg.start()
        except RuntimeError as e:
            raise unittest.SkipTest(str(e))
        cls.pg.base(hasta="014")
        cls.pg.apply("024_backoffice_usuarios.sql")
        cls.pg.apply("024_backoffice_usuarios.sql")             # idempotente

    @classmethod
    def tearDownClass(cls):
        cls.pg.stop()

    def sql(self, q):
        return self.pg.sql(q)

    def j(self, q):
        return json.loads(self.sql(q))

    def cuenta(self, nombre="", correo=None, visto_hace_dias=None):
        correo = correo or f"{uuid.uuid4().hex[:10]}@ejemplo.test"
        uid = self.sql(f"insert into auth.users (email, encrypted_password, email_confirmed_at, last_sign_in_at) values "
                       f"('{correo}', 'x', now(), "
                       f"{'null' if visto_hace_dias is None else f'now() - interval {chr(39)}{visto_hace_dias} days{chr(39)}'})"
                       f" returning id")
        if nombre:
            self.sql(f"update public.perfiles set nombre = '{nombre}' where id = '{uid}'")
        return uid

    def licencia(self, uid):
        return self.sql(f"insert into public.licencias (clave, cuenta_id) values "
                        f"('PF-{uuid.uuid4().hex[:12].upper()}', '{uid}') returning id")

    def pago(self, uid, estado="active"):
        lic = self.licencia(uid)
        self.sql(f"insert into public.suscripciones (ref, licencia_id, estado) values "
                 f"('sub_{uuid.uuid4().hex[:10]}', '{lic}', '{estado}')")
        return lic

    def founder(self, uid, correo):
        self.sql(f"insert into public.founder_invitaciones (correo, opciones, huella, caduca, estado, cuenta_id) values "
                 f"('{correo}', '{{todo}}', '{uuid.uuid4().hex}{uuid.uuid4().hex}', now() + interval '1 day', "
                 f"'aceptada', '{uid}')")

    def usuarios(self, texto="null", filtro="todos", pagina=0, n=50):
        t = "null" if texto == "null" else f"'{texto}'"
        return self.j(f"select licencia.admin_usuarios({t}, '{filtro}', {pagina}, {n})")

    # ---- lista
    def test_lista_entera_con_filtros(self):
        tag = uuid.uuid4().hex[:6]
        a = self.cuenta(f"Marta{tag}", f"marta{tag}@ejemplo.test", 0)
        self.pago(a, "past_due")
        b = self.cuenta(f"Leo{tag}", f"leo{tag}@ejemplo.test", 1)
        c = self.cuenta(f"Noa{tag}", f"noa{tag}@ejemplo.test", 3)
        self.founder(c, f"noa{tag}@ejemplo.test")
        d = self.cuenta(f"Ivan{tag}", f"ivan{tag}@ejemplo.test", 2)
        self.pago(d)
        r = self.usuarios(tag)                                   # sin escribir 3 letras: también por nombre
        self.assertEqual([f["cuenta"] for f in r["filas"]], [a, b, d, c])          # lo más reciente primero
        self.assertEqual(r["cuantas"], {"todos": 4, "gratuitos": 1, "de_pago": 2, "impago": 1, "founders": 1,
                                        "bloqueados": 0})
        self.assertEqual([f["cuenta"] for f in self.usuarios(tag, "impago")["filas"]], [a])
        self.assertEqual([f["cuenta"] for f in self.usuarios(tag, "gratuitos")["filas"]], [b])
        self.assertEqual([f["cuenta"] for f in self.usuarios(tag, "founders")["filas"]], [c])
        fila = self.usuarios(tag, "de_pago")["filas"][0]
        self.assertTrue(fila["impago"] and fila["de_pago"] and not fila["founder"])
        self.assertEqual(fila["nombre"], f"Marta{tag}")
        self.assertEqual(self.usuarios(tag, "otro")["filas"], [])

    def test_lista_sin_texto_y_por_paginas(self):
        todos = self.usuarios()
        self.assertGreaterEqual(todos["total"], 1)
        uno = self.usuarios(n=1)
        self.assertEqual(len(uno["filas"]), 1)
        dos = self.usuarios(pagina=1, n=1)
        if todos["total"] > 1:
            self.assertNotEqual(uno["filas"][0]["cuenta"], dos["filas"][0]["cuenta"])
        self.assertEqual(self.usuarios(n=1000)["n"], 100)                         # tope

    def test_buscar_por_clave_y_sin_comodines(self):
        u = self.cuenta()
        clave = self.sql(f"select clave from public.licencias where id = '{self.licencia(u)}'")
        self.assertEqual([f["cuenta"] for f in self.usuarios(clave.lower())["filas"]], [u])
        self.assertEqual(self.usuarios("%_")["filas"], [])                         # % y _ son letras, no comodines

    # ---- ficha
    def test_ficha_sin_claves_con_sesiones_y_dos_pasos(self):
        u = self.cuenta("Ana")
        self.licencia(u)
        self.pg.device(u)
        self.sql(f"insert into auth.mfa_factors (user_id, status) values ('{u}', 'verified')")
        f = self.j(f"select licencia.admin_usuario('{u}')")
        self.assertNotIn("claves", f)
        self.assertEqual(f["nombre"], "Ana")
        self.assertEqual(f["estado"], "ACTIVE")
        self.assertTrue(f["dos_pasos"])
        self.assertEqual(len(f["sesiones"]), 1)
        self.assertEqual(f["sesiones"][0]["version"], "1")
        self.assertIsNone(f["turno"])                            # sin la 022
        self.assertIsNone(f["admin"])
        self.assertEqual(self.sql(f"select licencia.admin_usuario('{uuid.uuid4()}') is null"), "t")

    # ---- acciones
    def test_cerrar_sesiones(self):
        u = self.cuenta()
        d = self.pg.device(u)
        self.pg.session(u)
        self.assertEqual(self.sql(f"select licencia.admin_cerrar_sesiones('{u}')"), "2")
        self.assertEqual(self.sql(f"select count(*) from auth.sessions where user_id = '{u}'"), "0")
        self.assertEqual(self.sql(f"select estado || ' ' || revocado_por from public.dispositivos where id = '{d}'"),
                         "revocado administracion")
        self.assertEqual(self.sql(f"select count(*) from public.eventos_seguridad where usuario_id = '{u}' "
                                  f"and tipo = 'sesiones_cerradas_admin'"), "1")
        with self.assertRaises(PgError):
            self.sql(f"select licencia.admin_cerrar_sesiones('{uuid.uuid4()}')")

    def test_bloquear_y_desbloquear(self):
        u = self.cuenta()
        s = self.pg.session(u)
        with self.assertRaisesRegex(PgError, "falta_motivo"):
            self.sql(f"select licencia.admin_bloquear('{u}', 'no')")
        r = self.j(f"select licencia.admin_bloquear('{u}', 'Fraude con tarjetas')")
        self.assertEqual(r, {"antes": "ACTIVE", "despues": "SUSPENDED"})
        self.assertEqual(self.sql(f"select identidad.sesion_valida('{u}', '{s}')"), "f")
        self.assertEqual(self.sql(f"select count(*) from auth.sessions where user_id = '{u}'"), "0")
        self.assertEqual(self.sql(f"select estado_motivo from public.perfiles where id = '{u}'"), "Fraude con tarjetas")
        self.assertEqual(self.usuarios(self.sql(f"select email from auth.users where id = '{u}'"), "bloqueados")
                         ["filas"][0]["cuenta"], u)
        with self.assertRaisesRegex(PgError, "ya_bloqueada"):
            self.sql(f"select licencia.admin_bloquear('{u}', 'otra vez más')")
        self.assertEqual(self.j(f"select licencia.admin_desbloquear('{u}')")["despues"], "ACTIVE")
        with self.assertRaisesRegex(PgError, "no_bloqueada"):
            self.sql(f"select licencia.admin_desbloquear('{u}')")

    def test_no_se_bloquea_a_quien_tiene_rol(self):
        u = self.cuenta()
        self.sql(f"insert into public.admin_roles (usuario_id, rol, dado_por) values ('{u}', 'soporte', 'prueba')")
        with self.assertRaisesRegex(PgError, "es_admin"):
            self.sql(f"select licencia.admin_bloquear('{u}', 'motivo largo')")

    # ---- historial
    def test_historial_de_una_cuenta_y_de_quien(self):
        jefe = self.cuenta(correo=f"jefe{uuid.uuid4().hex[:6]}@ejemplo.test")
        u, otra = self.cuenta(), self.cuenta()
        lic = self.licencia(u)
        eq = self.sql(f"insert into public.equipos (licencia_id, huella, nombre) values ('{lic}', 'h{uuid.uuid4().hex}',"
                      f" 'Estudio') returning id")
        aud = lambda acc, obj, despues="null": self.sql(
            f"select licencia.admin_auditar('{jefe}', 'owner', '{acc}', '{obj}', null, {despues}, 'motivo', '')")
        aud("bloquear", f"cuenta:{u}")
        aud("liberar", f"equipo:{eq}")
        aud("liberar", f"equipo:{uuid.uuid4()}", f"'{{\"cuenta\": \"{u}\"}}'")   # ya borrado: su cuenta en después
        aud("bloquear", f"cuenta:{otra}")
        h = self.j(f"select licencia.admin_historial(null, 50, '{u}', null, null)")
        self.assertEqual([x["accion"] for x in h], ["liberar", "liberar", "bloquear"])
        self.assertTrue(h[0]["quien_correo"].startswith("jefe"))
        correo_u = self.sql(f"select email from auth.users where id = '{u}'")
        self.assertEqual(h[0]["sobre_correo"], correo_u)                    # el borrado: por su cuenta en después
        self.assertEqual(h[2]["sobre_correo"], correo_u)
        self.assertIsNone(h[1]["sobre_correo"])                             # el ordenador sin cuenta guardada
        solo = self.j(f"select licencia.admin_historial(null, 50, null, '{jefe}', 'bloquear')")
        self.assertEqual({x["objeto"] for x in solo}, {f"cuenta:{u}", f"cuenta:{otra}"})
        pag = self.j(f"select licencia.admin_historial('{h[0]['cuando']}', 50, '{u}', null, null)")
        self.assertLessEqual(len(pag), 2)

    def test_solo_service_role(self):
        for f in ("admin_usuarios(text, text, integer, integer)", "admin_usuario(uuid)", "admin_bloquear(uuid, text)",
                  "admin_cerrar_sesiones(uuid)", "admin_historial(timestamptz, integer, uuid, uuid, text)"):
            self.assertEqual(self.sql(f"select has_function_privilege('authenticated', 'licencia.{f}', 'execute')"), "f")
            self.assertEqual(self.sql(f"select has_function_privilege('service_role', 'licencia.{f}', 'execute')"), "t")

    def test_con_la_022_trae_el_turno(self):
        self.pg.apply("022_turnos_gratuitos.sql")
        u = self.cuenta()
        e = self.sql("select codigo from public.entornos_gratuitos limit 1")
        self.sql(f"insert into public.turnos_gratuitos (cuenta_id, huella, entorno, accion) values "
                 f"('{u}', '{uuid.uuid4().hex}', '{e}', 'turno')")
        t = self.j(f"select licencia.admin_usuario('{u}')")["turno"]
        self.assertEqual(t["entorno"], e)
        self.assertIn("hasta", t)

    def test_vuelta_atras(self):
        pg = Pg("pf-backoffice-024b")
        try:
            pg.start()
        except RuntimeError as e:
            raise unittest.SkipTest(str(e))
        try:
            pg.base(hasta="014")
            pg.apply("024_backoffice_usuarios.sql")
            pg.apply("024_backoffice_usuarios_down.sql")
            self.assertEqual(pg.sql("select count(*) from pg_proc where proname like 'admin_usuario%'"), "0")
            self.assertEqual(pg.sql("select count(*) from pg_proc where proname = 'admin_cliente'"), "1")
        finally:
            pg.stop()


if __name__ == "__main__":
    unittest.main()
