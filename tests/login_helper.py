"""Para las pruebas: rellena la ventana común de entrar (cuenta_entrar_ui, D-466) en cuanto aparece, con la contraseña
de mentira del servidor falso, o la cierra. Nunca una contraseña de verdad."""
from contextlib import contextmanager
from unittest import mock

from PySide6.QtCore import QTimer

import cuenta_entrar_ui as CE
from tests.fake_cuenta_server import PASSWORD, USER


@contextmanager
def auto_login(email=None, password: str = PASSWORD, cancel=False, seen: list | None = None):
    """Mientras dure, cada LoginDialog que se enseñe se rellena y se pulsa «Entrar» (o se cierra con `cancel`).
    `email` y `cancel` pueden ser funciones: se miran en el momento."""
    real = CE.LoginDialog.showEvent

    def show(d, e):
        real(d, e)
        if seen is not None:
            seen.append(d)

        def go():
            try:
                if cancel() if callable(cancel) else cancel:
                    return d.reject()
                d.form.f_email.setText((email() if callable(email) else email) or USER["email"])
                d.form.f_pass.setText(password)
                d.form.enter()
            except RuntimeError:                 # ya cerrada
                pass
        QTimer.singleShot(0, go)
    with mock.patch.object(CE.LoginDialog, "showEvent", show):
        yield
