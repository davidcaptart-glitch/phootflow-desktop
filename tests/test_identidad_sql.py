"""Migración 004 de IDENTITY sobre un Postgres de verdad (Docker en WSL, imagen `postgres:16` ya descargada).

Qué se prueba: que se aplica y se vuelve a aplicar (idempotente), que el `_down` la quita sin tocar `ajustes` ni
`licencias` y se puede volver a aplicar, los disparadores sobre `auth.users`, RLS (cada persona solo lee lo suyo y
nadie escribe), y las funciones que usa la función `cuenta`.

Qué NO se puede probar así: el Supabase de verdad (su `auth` tiene más columnas y lo gestiona GoTrue; aquí hay un
sustituto mínimo, `tests/data/supabase_auth_stub.sql`), los correos, el CAPTCHA, los límites de Auth, PostgREST y
Postgres 15/17 de Supabase en vez del 16. Se salta si no hay Docker en WSL o no está la imagen.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import unittest
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
MIG = os.path.join(ROOT, "servidor_licencias", "migraciones")
DISTRO = os.environ.get("PHOOTFLOW_WSL", "Ubuntu-24.04")
IMAGE = "postgres:16"
NAME = "pf-identidad-prueba-" + uuid.uuid4().hex[:8]


def _wsl(*args, input_=None, timeout=120):
    return subprocess.run(["wsl", "-d", DISTRO, "--", *args], input=input_, capture_output=True,
                          timeout=timeout, encoding="utf-8", errors="replace")


def _available() -> str:
    if os.name != "nt" or not shutil.which("wsl"):
        return "sin WSL"
    try:
        r = _wsl("docker", "image", "inspect", IMAGE, "--format", "ok", timeout=90)
    except (OSError, subprocess.TimeoutExpired):
        return "WSL no responde"
    return "" if r.returncode == 0 and "ok" in r.stdout else "sin Docker o sin la imagen postgres:16"


class PgError(RuntimeError):
    pass


def sql(text: str) -> str:
    r = _wsl("docker", "exec", "-i", NAME, "psql", "-U", "postgres", "-v", "ON_ERROR_STOP=1", "-At", "-q",
             input_=text)
    if r.returncode != 0:
        raise PgError(r.stderr.strip())
    return r.stdout.strip()


def apply(name: str) -> None:
    with open(os.path.join(MIG, name), encoding="utf-8") as f:
        sql(f.read())


def stub() -> None:
    with open(os.path.join(HERE, "data", "supabase_auth_stub.sql"), encoding="utf-8") as f:
        sql(f.read())


def as_user(uid: str, text: str) -> str:
    return sql(f"begin; set local role authenticated; set local request.jwt.claim.sub = '{uid}'; {text}; commit;")


SKIP = _available()


@unittest.skipIf(SKIP, SKIP)
class Identidad004(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        r = _wsl("docker", "run", "-d", "--rm", "--name", NAME, "-e", "POSTGRES_PASSWORD=pruebas", IMAGE)
        if r.returncode != 0:
            raise unittest.SkipTest("no arranca el contenedor: " + r.stderr[:200])
        for _ in range(60):
            if _wsl("docker", "exec", NAME, "pg_isready", "-U", "postgres").returncode == 0:
                try:
                    sql("select 1")
                    break
                except PgError:
                    pass
            _wsl("sleep", "0.5")
        stub()
        apply("004_identidad.sql")

    @classmethod
    def tearDownClass(cls):
        _wsl("docker", "rm", "-f", NAME)

    # ---- ayudas
    def user(self, email=None, confirmed=False) -> str:
        email = email or f"{uuid.uuid4().hex[:10]}@ejemplo.test"
        return sql(f"insert into auth.users (email, encrypted_password, email_confirmed_at) values "
                   f"('{email}', 'x', {'now()' if confirmed else 'null'}) returning id")

    def session(self, uid) -> str:
        return sql(f"insert into auth.sessions (user_id) values ('{uid}') returning id")

    def confirm(self, uid):
        sql(f"update auth.users set email_confirmed_at = now() where id = '{uid}'")

    # ---- aplicar y deshacer
    def test_idempotente_y_down(self):
        apply("004_identidad.sql")                      # otra vez: no falla ni duplica
        uid = self.user(confirmed=True)
        self.assertEqual(sql(f"select count(*) from public.perfiles where id = '{uid}'"), "1")
        apply("004_identidad_down.sql")
        self.assertEqual(sql("select to_regclass('public.perfiles') is null"), "t")
        self.assertEqual(sql("select count(*) from pg_namespace where nspname = 'identidad'"), "0")
        self.assertEqual(sql("select v from public.ajustes where k = 'firma_privada'"), "no-tocar")
        self.assertEqual(sql("select clave from public.licencias"), "PF-PRUEBA")
        self.assertEqual(sql(f"select count(*) from auth.users where id = '{uid}'"), "1")
        apply("004_identidad_down.sql")                 # el down también se puede repetir
        apply("004_identidad.sql")                      # y se vuelve a aplicar; el perfil se rehace
        self.assertEqual(sql(f"select estado from public.perfiles where id = '{uid}'"), "ACTIVE")

    def test_down_no_borra_lo_que_otra_migracion_usa(self):
        sql("create table public.otra (id int); create policy p on public.otra using (identidad.activa(null));")
        try:
            with self.assertRaises(PgError):
                apply("004_identidad_down.sql")
            self.assertEqual(sql("select to_regclass('public.perfiles') is not null"), "t")
            # nada a medias: los disparadores siguen (antes se borraban y el resto fallaba)
            uid = self.user(confirmed=True)
            self.assertEqual(sql(f"select estado from public.perfiles where id = '{uid}'"), "ACTIVE")
        finally:
            sql("drop table public.otra")

    # ---- disparadores
    def test_alta_y_confirmar(self):
        uid = self.user()
        self.assertEqual(sql(f"select estado from public.perfiles where id = '{uid}'"), "PENDING_VERIFICATION")
        self.assertEqual(sql(f"select identidad.activa('{uid}')"), "f")
        self.confirm(uid)
        self.assertEqual(sql(f"select estado from public.perfiles where id = '{uid}'"), "ACTIVE")
        self.assertEqual(sql(f"select identidad.activa('{uid}')"), "t")
        tipos = sql(f"select string_agg(tipo, ',' order by id) from public.eventos_seguridad where usuario_id='{uid}'")
        self.assertEqual(tipos, "registro,correo_verificado")
        sql(f"update auth.users set email = 'nuevo-{uid[:8]}@ejemplo.test', encrypted_password = 'y' "
            f"where id = '{uid}'")
        tipos = sql(f"select string_agg(tipo, ',' order by id) from public.eventos_seguridad where usuario_id='{uid}'")
        self.assertTrue(tipos.endswith("correo_cambiado,contrasena_cambiada"))
        self.assertNotIn("nuevo-", sql(f"select detalle::text from public.eventos_seguridad where usuario_id='{uid}'"))

    def test_borrar_usuario_borra_lo_suyo_menos_eventos(self):
        uid = self.user(confirmed=True)
        s = self.session(uid)
        sql(f"select identidad.registrar_dispositivo('{uid}', '{s}', 'escritorio', 'phootflow-desktop', '1', 'PC')")
        sql(f"delete from auth.users where id = '{uid}'")
        self.assertEqual(sql(f"select count(*) from public.perfiles where id = '{uid}'"), "0")
        self.assertEqual(sql(f"select count(*) from public.dispositivos where usuario_id = '{uid}'"), "0")
        self.assertNotEqual(sql(f"select count(*) from public.eventos_seguridad where usuario_id = '{uid}'"), "0")

    # ---- RLS
    def test_cada_uno_lo_suyo_y_nadie_escribe(self):
        a, b = self.user(confirmed=True), self.user(confirmed=True)
        sa = self.session(a)
        sql(f"select identidad.registrar_dispositivo('{a}', '{sa}', 'escritorio', 'phootflow-desktop', '1', 'PC')")
        self.assertEqual(as_user(a, "select count(*) from public.perfiles"), "1")
        self.assertEqual(as_user(b, "select count(*) from public.dispositivos"), "0")
        self.assertEqual(as_user(a, "select count(*) from public.dispositivos"), "1")
        for bad in (f"update public.perfiles set estado = 'ACTIVE' where id = '{a}'",
                    "insert into public.eventos_seguridad (tipo) values ('acceso')",
                    f"delete from public.dispositivos where usuario_id = '{a}'",
                    "select count(*) from public.limites",
                    f"select identidad.suspender('{b}', 'x')",
                    f"select identidad.perfil('{b}')"):
            with self.assertRaises(PgError, msg=bad):
                as_user(a, bad)
        with self.assertRaises(PgError):
            sql("begin; set local role anon; select count(*) from public.perfiles; commit;")
        # lo público sí, y solo lo marcado
        sql(f"select identidad.perfil_guardar('{b}', '{{\"nombre\": \"Bea\", \"nombre_publico\": \"Bea Foto\", "
            f"\"publico\": [\"nombre_publico\"]}}')")
        pub = sql(f"begin; set local role anon; select identidad.perfil_publico('{b}'); commit;")
        self.assertIn("Bea Foto", pub)
        self.assertNotIn('"Bea"', pub)

    def test_perfil_guardar_rechaza_campos(self):
        uid = self.user(confirmed=True)
        for campo in ("estado", "baja_efectiva", "condiciones", "id", "foto"):
            with self.assertRaisesRegex(PgError, "campo_no_valido"):
                sql(f"select identidad.perfil_guardar('{uid}', '{{\"{campo}\": \"x\"}}')")
        with self.assertRaises(PgError):
            sql(f"select identidad.perfil_guardar('{uid}', '{{\"publico\": [\"nombre\"]}}')")   # no publicable
        with self.assertRaises(PgError):
            sql(f"select identidad.perfil_guardar('{uid}', '{{\"pais\": \"españa\"}}')")
        with self.assertRaises(PgError):
            sql(f"select identidad.foto_poner('{uid}', 'avatares/{uuid.uuid4()}/a.jpg')")       # de otro
        sql(f"select identidad.foto_poner('{uid}', 'avatares/{uid}/a.webp')")

    # ---- dispositivos
    def test_registrar_idempotente_y_revocar(self):
        uid = self.user(confirmed=True)
        s = self.session(uid)
        sql(f"insert into auth.refresh_tokens (session_id, token) values ('{s}', 'r1')")
        a = sql(f"select identidad.registrar_dispositivo('{uid}', '{s}', 'escritorio', 'phootflow-desktop', '1', 'PC')")
        b = sql(f"select identidad.registrar_dispositivo('{uid}', '{s}', 'escritorio', 'phootflow-desktop', '2', 'PC')")
        self.assertIn('"nuevo": true', a)
        self.assertIn('"nuevo": false', b)
        did = sql(f"select id from public.dispositivos where sesion_id = '{s}'")
        self.assertIn(did, a)
        self.assertIn(did, b)
        self.assertEqual(sql(f"select version from public.dispositivos where id = '{did}'"), "2")
        self.assertEqual(sql(f"select identidad.dispositivo_valido('{uid}', '{did}')"), "t")
        self.assertIn('"actual": true', sql(f"select identidad.sesiones('{uid}', '{s}')"))
        sql(f"select identidad.dispositivo_renombrar('{uid}', '{did}', '  Portátil  ')")
        self.assertEqual(sql(f"select nombre from public.dispositivos where id = '{did}'"), "Portátil")
        sql(f"select identidad.dispositivo_revocar('{uid}', '{did}')")
        self.assertEqual(sql(f"select count(*) from auth.sessions where id = '{s}'"), "0")
        self.assertEqual(sql(f"select count(*) from auth.refresh_tokens where session_id = '{s}'"), "0")
        self.assertEqual(sql(f"select identidad.dispositivo_valido('{uid}', '{did}')"), "f")
        self.assertEqual(sql(f"select identidad.sesiones('{uid}', null)"), "[]")
        with self.assertRaisesRegex(PgError, "no_existe"):
            sql(f"select identidad.dispositivo_revocar('{uid}', '{did}')")

    def test_no_se_registra_en_sesion_de_otro_ni_se_revoca_lo_ajeno(self):
        a, b = self.user(confirmed=True), self.user(confirmed=True)
        sb = self.session(b)
        with self.assertRaisesRegex(PgError, "sin_sesion"):
            sql(f"select identidad.registrar_dispositivo('{a}', '{sb}', 'escritorio', 'phootflow-desktop', '1', 'x')")
        sql(f"select identidad.registrar_dispositivo('{b}', '{sb}', 'escritorio', 'phootflow-desktop', '1', 'x')")
        did = sql(f"select id from public.dispositivos where sesion_id = '{sb}'")
        with self.assertRaisesRegex(PgError, "no_existe"):
            sql(f"select identidad.dispositivo_revocar('{a}', '{did}')")
        with self.assertRaisesRegex(PgError, "no_existe"):
            sql(f"select identidad.dispositivo_renombrar('{a}', '{did}', 'mío')")
        self.assertEqual(sql(f"select count(*) from auth.sessions where id = '{sb}'"), "1")

    def test_cerrar_otras_y_suspender(self):
        uid = self.user(confirmed=True)
        s1, s2, s3 = self.session(uid), self.session(uid), self.session(uid)
        for s in (s1, s2, s3):
            sql(f"select identidad.registrar_dispositivo('{uid}', '{s}', 'escritorio', 'phootflow-desktop', '1', 'x')")
        self.assertEqual(sql(f"select identidad.cerrar_otras('{uid}', '{s1}')"), "2")
        self.assertEqual(sql(f"select count(*) from public.dispositivos where usuario_id='{uid}' and estado='activo'"),
                         "1")
        self.assertEqual(sql(f"select identidad.sesion_valida('{uid}', '{s1}')"), "t")
        sql(f"select identidad.suspender('{uid}', 'pruebas')")
        self.assertEqual(sql(f"select identidad.activa('{uid}')"), "f")
        self.assertEqual(sql(f"select count(*) from auth.sessions where user_id = '{uid}'"), "0")
        self.assertEqual(sql(f"select identidad.sesion_valida('{uid}', '{s1}')"), "f")
        sql(f"select identidad.reactivar('{uid}')")
        self.assertEqual(sql(f"select identidad.activa('{uid}')"), "t")

    def test_tocar_como_mucho_cada_5_min(self):
        uid = self.user(confirmed=True)
        s = self.session(uid)
        sql(f"select identidad.registrar_dispositivo('{uid}', '{s}', 'escritorio', 'phootflow-desktop', '1', 'x')")
        sql(f"update public.dispositivos set ultimo_uso = now() - interval '1 min' where sesion_id = '{s}'")
        sql(f"select identidad.tocar('{s}')")
        self.assertEqual(sql(f"select ultimo_uso < now() - interval '30 s' from public.dispositivos "
                             f"where sesion_id = '{s}'"), "t")
        sql(f"update public.dispositivos set ultimo_uso = now() - interval '6 min' where sesion_id = '{s}'")
        sql(f"select identidad.tocar('{s}')")
        self.assertEqual(sql(f"select ultimo_uso > now() - interval '30 s' from public.dispositivos "
                             f"where sesion_id = '{s}'"), "t")

    # ---- límites, baja, varios
    def test_limite_cuenta_en_postgres(self):
        k = "u:" + uuid.uuid4().hex
        res = sql(";".join(f"select identidad.limite('{k}', 60, 3)" for _ in range(5)))
        self.assertEqual(res.split(), ["t", "t", "t", "f", "f"])
        sql(f"update public.limites set ventana = ventana - interval '1 hour' where clave = '{k}'")
        self.assertEqual(sql(f"select identidad.limite('{k}', 60, 3)"), "t")
        self.assertEqual(sql(f"select count(*) from public.limites where clave = '{k}'"), "1")   # lo viejo, fuera

    def test_baja_en_dos_tiempos(self):
        uid = self.user(confirmed=True)
        with self.assertRaisesRegex(PgError, "pendiente_decision"):
            sql(f"select identidad.baja_pedir('{uid}', null)")       # sin el plazo de David, no
        sql(f"select identidad.baja_pedir('{uid}', 30)")
        self.assertEqual(sql(f"select identidad.activa('{uid}')"), "f")
        sql(f"select identidad.baja_cancelar('{uid}')")
        self.assertEqual(sql(f"select identidad.activa('{uid}')"), "t")
        sql(f"select identidad.baja_pedir('{uid}', 30)")
        sql(f"update public.perfiles set baja_efectiva = now() - interval '1 day' where id = '{uid}'")
        with self.assertRaisesRegex(PgError, "fuera_de_plazo"):
            sql(f"select identidad.baja_cancelar('{uid}')")

    # ---- portfolio (D-262): alias, ocultar lo publicado y archivos de Storage
    def alias(self, uid, a):
        return sql(f"select identidad.alias_poner('{uid}', {('null' if a is None else repr(a))})")

    def test_alias_formato_y_ocupado_sin_decir_por_que(self):
        ana, luis = self.user(confirmed=True), self.user(confirmed=True)
        self.assertEqual(self.alias(ana, "  Ana-Foto "), "ana-foto")          # minúsculas y sin espacios
        for malo in ("ab", "-ana", "ana-", "an--a", "ana_foto", "añá", "a" * 31, "ana foto"):
            with self.assertRaisesRegex(PgError, "alias_no_valido", msg=malo):
                self.alias(luis, malo)
        errores = set()
        for ocupado in ("ana-foto", "precios", "Admin"):                     # de otra persona, reservado
            with self.assertRaises(PgError) as c:
                self.alias(luis, ocupado)
            errores.add(str(c.exception).splitlines()[0])
        self.assertEqual(len(errores), 1)
        self.assertIn("alias_ocupado", errores.pop())
        # el que se deja queda retenido 30 días: otro no lo coge, su dueño sí lo recupera
        self.alias(ana, "ana-estudio")
        with self.assertRaisesRegex(PgError, "alias_ocupado"):
            self.alias(luis, "ana-foto")
        self.assertEqual(self.alias(ana, "ana-foto"), "ana-foto")
        sql("update identidad.alias_retenidos set hasta = now() - interval '1 day' where alias = 'ana-estudio'")
        self.assertEqual(self.alias(luis, "ana-estudio"), "ana-estudio")      # caducado: libre

    def test_alias_tope_de_cambios(self):
        uid = self.user(confirmed=True)
        self.alias(uid, "uno")                                                # elegir el primero no cuenta
        for a in ("dos", "tres", "cuatro"):
            self.alias(uid, a)
        with self.assertRaisesRegex(PgError, "alias_tope"):
            self.alias(uid, "cinco")
        self.assertEqual(self.alias(uid, "cuatro"), "cuatro")                # el mismo no es un cambio
        sql(f"update identidad.alias_cambios set cuando = now() - interval '366 days' where usuario_id = '{uid}'")
        self.assertEqual(self.alias(uid, "cinco"), "cinco")

    def test_alias_publico_y_baja_oculta(self):
        uid = self.user(confirmed=True)
        self.alias(uid, "lucia-foto")
        sql(f"""select identidad.perfil_guardar('{uid}', '{{"nombre_publico": "Lucía", "publico": ["nombre_publico"]}}')""")
        por_alias = lambda a: sql(f"select identidad.perfil_por_alias('{a}') ->> 'nombre_publico'")
        self.assertEqual(por_alias("Lucia-Foto"), "Lucía")
        self.assertEqual(sql("begin; set local role anon; select identidad.perfil_por_alias('lucia-foto') ->> 'alias'; commit;"),
                         "lucia-foto")
        sql(f"select identidad.baja_pedir('{uid}', 30)")                     # al momento: nada se ve
        self.assertEqual(por_alias("lucia-foto"), "")
        self.assertEqual(sql(f"select identidad.publicado_visible('{uid}')"), "f")
        sql(f"select identidad.baja_cancelar('{uid}')")                     # vuelve: oculto, no visible
        self.assertEqual(sql(f"select identidad.activa('{uid}')"), "t")
        self.assertEqual(sql(f"select identidad.publicado_visible('{uid}')"), "f")
        self.assertEqual(por_alias("lucia-foto"), "")
        self.assertEqual(sql(f"select identidad.alias_poner('{uid}', 'lucia-foto')"), "lucia-foto")  # sigue siendo suyo
        sql(f"""select identidad.perfil_guardar('{uid}', '{{"publicado_oculto": false}}')""")
        self.assertEqual(por_alias("lucia-foto"), "Lucía")
        self.assertEqual(por_alias("no-existe"), "")                        # lo que no existe: igual que lo oculto

    def test_borrar_cuenta_apunta_storage_y_retiene_alias(self):
        uid = self.user(confirmed=True)
        self.alias(uid, "se-va")
        sql(f"select identidad.foto_poner('{uid}', 'avatares/{uid}/a.webp')")
        sql(f"select identidad.foto_poner('{uid}', 'avatares/{uid}/b.webp')")   # la vieja, a la cola
        sql(f"select identidad.baja_pedir('{uid}', 30)")
        self.assertNotIn(uid, sql("select identidad.bajas_vencidas()"))
        sql(f"update public.perfiles set baja_efectiva = now() - interval '1 minute' where id = '{uid}'")
        self.assertIn(uid, sql("select identidad.bajas_vencidas()"))
        sql(f"delete from auth.users where id = '{uid}'")                     # lo que hace «limpiar» con Auth
        cola = sql("select ruta from identidad.archivos_por_borrar order by ruta").splitlines()
        self.assertIn(f"avatares/{uid}/a.webp", cola)
        self.assertIn(f"avatares/{uid}/b.webp", cola)
        otro = self.user(confirmed=True)
        with self.assertRaisesRegex(PgError, "alias_ocupado"):              # nadie lo coge al momento
            self.alias(otro, "se-va")
        pend = sql("select identidad.archivos_pendientes(100)")
        self.assertIn(f"avatares/{uid}/b.webp", pend)
        sql(f"select identidad.archivos_borrados(array['avatares/{uid}/a.webp', 'avatares/{uid}/b.webp'])")
        self.assertEqual(sql(f"select count(*) from identidad.archivos_por_borrar where ruta like 'avatares/{uid}/%'"), "0")
        # nadie más que la función ve ni toca estas tablas
        with self.assertRaises(PgError):
            as_user(otro, "select * from identidad.archivos_por_borrar")
        with self.assertRaises(PgError):
            as_user(otro, f"select identidad.alias_poner('{otro}', 'mio')")

    def test_sin_confirmar_y_exportar(self):
        viejo, nuevo = self.user(), self.user()
        sql(f"update auth.users set created_at = now() - interval '8 days' where id = '{viejo}'")
        ids = sql("select string_agg(x::text, ',') from identidad.sin_confirmar(7) x")
        self.assertIn(viejo, ids)
        self.assertNotIn(nuevo, ids)
        uid = self.user(confirmed=True)
        s = self.session(uid)
        sql(f"select identidad.registrar_dispositivo('{uid}', '{s}', 'escritorio', 'phootflow-desktop', '1', 'x', "
            f"'{'a' * 32}')")
        out = sql(f"select identidad.exportar('{uid}')")
        self.assertIn('"perfil"', out)
        self.assertNotIn("a" * 32, out)                            # sin la huella del equipo
        self.assertNotIn(s, out)                                   # ni la sesión

    def test_funcion_cuenta_contra_esta_base(self):
        """La función «cuenta» (TypeScript) llamando de verdad a las funciones de la 004."""
        from tests.test_cuenta_funcion import _node_ok, run_node
        if not _node_ok():
            self.skipTest("sin Node con TypeScript")
        r = run_node({"PF_PG_CONTENEDOR": NAME, "PF_WSL": DISTRO})
        self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr[-2000:])
        self.assertIn("pass 17", r.stdout)


if __name__ == "__main__":
    unittest.main()
