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
    w = Window(client=client)
    if path:
        w.open(path)
    w.show()
    code = app.exec()
    w.shut()
    return code
