"""Arrancar la ventana lo antes posible: si el archivo necesita al lector, su proceso sale antes de cargar Qt."""
from __future__ import annotations

import sys

from visor import files as F


def run(argv: list[str]) -> int:
    path = F.argument(argv)
    client = None
    if path and F.ext_of(path) not in F.IMAGE:
        import threading

        from visor.client import Cancelled, Client
        client = Client()

        def early():
            try:
                client.start()
            except (Cancelled, OSError):
                pass                           # lo dirá la primera lectura
        threading.Thread(target=early, daemon=True).start()
    from PySide6.QtWidgets import QApplication

    from visor.window import Window, dress
    app = QApplication.instance() or QApplication(sys.argv[:1])
    dress(app)
    if "--formatos" in argv:
        from visor.formats import FormatsDialog
        from visor.window import settings, tint
        d = FormatsDialog(None, settings())
        tint(d)
        d.exec()
        return 0
    w = Window(client=client)
    if path:
        w.open(path)
    w.show()
    _ask_once(w)
    code = app.exec()
    w.shut()
    return code


def _ask_once(w) -> None:
    """La pregunta de los formatos, con la foto ya delante. Sin registrar (como hasta que lo haga el instalador), nunca."""
    from PySide6.QtCore import QTimer

    from visor import formats

    def ask():
        if w.isVisible() and formats.should_ask(w.store):
            from visor.window import tint
            d = formats.FormatsDialog(w, w.store)
            tint(d)
            d.open()
    QTimer.singleShot(1500, w, ask)
