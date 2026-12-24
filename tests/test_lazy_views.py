"""Las vistas de algunos módulos se crean la primera vez que se entra (el arranque no las construye todas)."""
import os
import tempfile
import unittest

from tests import _qt_env  # noqa: F401

os.environ["APPDATA"] = tempfile.mkdtemp()

import app as A                      # noqa: E402
import entitlements as EN            # noqa: E402

APP = A.make_app()


def _shell():
    A.Shell.remember_start = False
    sh = A.Shell()
    sh._ent = EN.Entitlements(None)
    sh.apply_rights()
    return sh


class LazyViews(unittest.TestCase):
    def test_created_on_first_entry(self):
        sh = _shell()
        try:
            lazy = [e for e in sh.LAZY_VIEWS if e != sh.env]
            self.assertTrue(lazy)
            for env in lazy:
                self.assertIsNone(sh.made(env), env)            # al arrancar no existe
            import shell_panes as SP
            self.assertFalse(set(lazy) & set(SP._views(sh)))     # recorrer las vistas no la crea
            env = lazy[0]
            self.assertTrue(sh.switch(env, quiet=True))
            v = sh.made(env)
            self.assertIsNotNone(v)
            self.assertIs(sh.stack.currentWidget(), v)
            self.assertIs(getattr(sh, env), v)                   # una sola vez
            sh.switch("events", quiet=True)
            self.assertTrue(sh.switch(env, quiet=True))
            self.assertIs(sh.made(env), v)
            for other in lazy[1:]:
                self.assertIsNone(sh.made(other))
        finally:
            sh.close()
            APP.processEvents()

    def test_asking_creates_it(self):
        sh = _shell()
        try:
            env = [e for e in sh.LAZY_VIEWS if e != sh.env][-1]
            v = getattr(sh, env)                                 # lo que la usa directamente la tiene
            self.assertIsNotNone(v)
            self.assertGreaterEqual(sh.stack.indexOf(v), 0)
        finally:
            sh.close()
            APP.processEvents()

    def test_eager_switch(self):
        A.Shell.eager_views = True
        try:
            sh = _shell()
            for env in sh.LAZY_VIEWS:
                self.assertIsNotNone(sh.made(env), env)
            sh.close()
            APP.processEvents()
        finally:
            A.Shell.eager_views = False

    def test_last_module_prepared_when_quiet(self):
        """El último módulo usado se prepara solo, con la ventana quieta; no si se está tocando o trabajando."""
        import time
        sh = _shell()
        try:
            env = [e for e in sh.LAZY_VIEWS if e != sh.env][0]
            sh._last_env = env
            sh.show()
            sh._prewarm_start()
            sh._quiet.last = time.monotonic()                    # se acaba de mover el ratón: espera
            sh._prewarm_try()
            self.assertIsNone(sh.made(env))
            import ai_order_host as AOH
            real = AOH._working
            AOH._working = lambda _s: True                       # exportando: espera
            try:
                sh._quiet.last = time.monotonic() - 10
                sh._prewarm_try()
                self.assertIsNone(sh.made(env))
            finally:
                AOH._working = real
            sh._prewarm_try()                                    # quieta y sin trabajo: se prepara
            self.assertIsNotNone(sh.made(env))
            self.assertIsNot(sh.stack.currentWidget(), sh.made(env))   # sin cambiar de módulo
            others = [e for e in sh.LAZY_VIEWS if e not in (env, sh.env)]
            self.assertTrue(all(sh.made(e) is None for e in others))   # solo ese
        finally:
            sh.close()
            APP.processEvents()

    def test_studio_prepared_with_a_session_in_events(self):
        """Con EVENTS a la vista y una sesión cargada, STUDIO se prepara (con la ventana quieta); sin sesión, no."""
        import time
        sh = _shell()
        try:
            sh.switch("events", quiet=True)
            sh._last_env = ""
            sh.show()
            sh._prewarm_start()
            sh._quiet.last = time.monotonic() - 10
            sh.events.photos = []
            sh._prewarm_try()
            self.assertIsNone(sh.made("studio"))                 # sin sesión
            self.assertTrue(sh._prewarm_timer.isActive())        # sigue mirando
            sh.events.photos = [object()]
            sh._quiet.last = time.monotonic()                    # tocando: espera
            sh._prewarm_try()
            self.assertIsNone(sh.made("studio"))
            sh._quiet.last = time.monotonic() - 10
            sh._prewarm_try()
            self.assertIsNotNone(sh.made("studio"))
            self.assertIs(sh.stack.currentWidget(), sh.events)   # sin cambiar de módulo
            self.assertFalse(sh._prewarm_timer.isActive())       # ya no hay nada más que preparar
        finally:
            sh.events.photos = []
            sh.close()
            APP.processEvents()

    def test_ctrl_k_lists_modules_not_created(self):
        """Ctrl+K enseña las acciones de un módulo aunque su vista aún no exista; al usarla, se entra y se crea."""
        import actions.bind as AB
        sh = _shell()
        try:
            env = [e for e in sh.LAZY_VIEWS if e != sh.env][0]
            seen = []
            entries = AB.palette_entries(go=lambda e: (seen.append(e), sh.switch(e, quiet=True)),
                                         pending=[e for e in sh.LAZY_VIEWS if sh.made(e) is None])
            mine = [x for x in entries if x[2].startswith(env + " ")]
            self.assertTrue(mine, env)
            self.assertIsNone(sh.made(env))
            ran = []
            real = AB.run
            AB.run = lambda aid, *a, **k: ran.append(aid) or True     # no se ejecuta de verdad (abriría diálogos)
            try:
                mine[0][3]()
            finally:
                AB.run = real
            self.assertEqual(seen[:1], [env])
            self.assertEqual(len(ran), 1)
            self.assertIsNotNone(sh.made(env))
        finally:
            sh.close()
            APP.processEvents()


if __name__ == "__main__":
    unittest.main()
