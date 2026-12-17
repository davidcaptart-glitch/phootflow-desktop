"""EVENTS: qué hace cada acción del registro común (`actions/events.py`) y sus teclas.

`attach(main)` (lo llama `Main.__init__`) enlaza las acciones (Ctrl+K del Shell, recetas de Academy, «Hazlo por
mí») e instala las teclas `via="shortcut"` del registro en la ventana, con el contexto de los QShortcut de antes.
Events no tiene historial de deshacer: las recetas que lo toquen son asistidas (`academy.recipe`).
"""
from __future__ import annotations

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices

from actions import bind as AB
from actions import registry as R


def handlers(main) -> dict:
    m = main

    def toggle_keep():
        if m.cur:
            m.set_keep(not m.cur.keep)

    def fav():
        if m.cur:
            m.set_fav(not m.cur.fav)

    def split():
        m.preview.cmp.next_split()
        m.set_compare(m.preview.cmp.mode)

    def zoom():
        p = m.preview
        if p.pm is not None:
            p.zoom.toggle(None, p._area(), p.pm.size())

    return {
        "events.session.analyze": lambda: m.start_analyze(False),
        "events.session.review": m.open_review,
        "events.session.export": m.start_export,
        "events.session.process_all": lambda: m.start_analyze(True),
        "events.session.setup": lambda: m.open_setup(),
        "events.session.settings": m.open_settings,
        "events.session.save": m.save_now,
        "events.session.open_output": lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(m.out_dir())),
        "events.session.restore_zip": m.restore_session,
        "events.photo.keep": lambda: m.set_keep(True),
        "events.photo.reject": lambda: m.set_keep(False),
        "events.photo.toggle_keep": toggle_keep,
        "events.photo.fav": fav,
        "events.photo.vectorize": m.convert_to_vector,
        "events.look.bw": m.c_bw.toggle,
        "events.look.import_lut": m.import_luts,
        "events.look.learn_style": m.learn_style,
        "events.view.split": split,
        "events.view.zoom_toggle": zoom,
        "events.app.check_update": lambda: m.check_update(True),
    }


def attach(main) -> list:
    """Enlaza las acciones con la ventana de Events e instala sus teclas (contexto de ventana, como los QShortcut
    de antes). Devuelve los QShortcut creados."""
    R.load_builtin()
    AB.bind("events", handlers(main))
    return AB.install_shortcuts(main, "events", context=Qt.WindowShortcut)
