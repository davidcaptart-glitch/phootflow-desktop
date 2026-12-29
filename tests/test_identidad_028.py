"""028 · sin lectura directa (G8): con una sesión de solo la contraseña no se leen perfiles, dispositivos ni eventos
por la API de la base; las funciones siguen leyéndolos. Postgres de verdad (Docker en WSL)."""
import json
import unittest

from tests.licencias_pg import Pg, PgError


class SinLecturaDirecta(unittest.TestCase):
    def test_028(self):
        pg = Pg("pf-identidad-028")
        try:
            pg.start()
        except RuntimeError as e:
            self.skipTest(str(e))
        try:
            pg.base(hasta="014")
            u = pg.user()
            s = pg.sql(f"insert into auth.sessions (user_id, aal) values ('{u}', 'aal1') returning id")
            claims = json.dumps({"sub": u, "aal": "aal1", "session_id": s, "role": "authenticated"})
            como = (f"set role authenticated; set request.jwt.claim.sub = '{u}'; "
                    f"set request.jwt.claims = '{claims}'; ")
            self.assertEqual(pg.sql(como + "select count(*) from public.perfiles"), "1")    # hoy (G8): se lee
            pg.apply("028_sin_lectura_directa.sql")
            pg.apply("028_sin_lectura_directa.sql")                                       # idempotente
            for t in ("perfiles", "dispositivos", "eventos_seguridad"):
                with self.assertRaises(PgError):
                    pg.sql(como + f"select count(*) from public.{t}")
            self.assertTrue(pg.sql(f"select identidad.perfil('{u}')"))                    # la función sí
            pg.apply("028_sin_lectura_directa_down.sql")
            self.assertEqual(pg.sql(como + "select count(*) from public.perfiles"), "1")
        finally:
            pg.stop()


if __name__ == "__main__":
    unittest.main()
