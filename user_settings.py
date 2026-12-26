"""Los ajustes de QSettings de la persona activa (D-447). Un solo punto: `install()` al arrancar, antes de abrir ninguna
ventana. Los módulos siguen escribiendo `QSettings("PhootFlow", "PhootFlow")`; esto decide a dónde va cada clave.

- Una persona (o ninguna), o la primera: el registro de Windows, como siempre; no se mueve nada.
- Otra persona: su .ini en su carpeta de datos (`storage.home.data("ajustes", …)`), así lo suyo vive con lo suyo
  (y se cifrará con ello, D-449).
- Lo del equipo (`MACHINE`: pantallas y ventanas sueltas, modo de entrada; las tabletas ya van en
  `home.machine("dibujo")`) va siempre al registro, para todas.

Las pruebas que usan `aislar` lo dejan en paz: aislar ya cambia QSettings por un .ini temporal y esto se pone encima.
"""
from __future__ import annotations

import os
import sys

MACHINE = ("views/windows", "views/restore_windows", "views/new_window", "views/combos", "input_mode",
           "screens/")
ORG = "PhootFlow"


def is_machine(key: str) -> bool:
    k = str(key).lstrip("/")
    return any(k == m or k.startswith(m if m.endswith("/") else m + "/") for m in MACHINE)


def person_ini(org: str, app: str) -> str | None:
    """El .ini de la persona activa, o None si es la primera (o no hay personas): entonces, el registro de siempre."""
    from storage import home as H
    b = H.base()
    d = H.users(b)
    uid = d.get("active")
    if not uid or uid == d.get("first"):
        return None
    safe = ["".join(c if c.isalnum() or c in " -_" else "_" for c in n) or "_" for n in (org, app)]
    return os.path.join(H.user_root(b, uid), "ajustes", *safe) + ".ini"


def _make(real):
    class QSettings(real):
        """El de siempre; con otra persona activa, sus claves van a su .ini y las del equipo, al de siempre."""
        _per_person = True

        def __init__(self, *a, **k):
            self._machine = None
            parent = k.get("parent")
            names = [x for x in a if isinstance(x, str)]
            fmt = any(isinstance(x, real.Format) for x in a)
            if not names and not fmt:                       # QSettings(): los nombres de la aplicación
                from PySide6.QtCore import QCoreApplication as A
                names = [A.organizationName(), A.applicationName()] if A.organizationName() else []
                a = tuple(names) + tuple(x for x in a if not isinstance(x, str))
            native = len(names) == 2 and not fmt
            ini = person_ini(*names) if native else None
            if ini is None:
                super().__init__(*a, **k)
                return
            os.makedirs(os.path.dirname(ini), exist_ok=True)
            if parent is None:
                super().__init__(ini, real.Format.IniFormat)
            else:
                super().__init__(ini, real.Format.IniFormat, parent)
            self._machine = real(*names)

        # lo del equipo, al sitio de siempre
        def value(self, key, *a, **k):
            if self._machine is not None and is_machine(key):
                return self._machine.value(key, *a, **k)
            return super().value(key, *a, **k)

        def setValue(self, key, value):
            if self._machine is not None and is_machine(key):
                return self._machine.setValue(key, value)
            return super().setValue(key, value)

        def remove(self, key):
            if self._machine is not None and is_machine(key):
                return self._machine.remove(key)
            return super().remove(key)

        def contains(self, key):
            if self._machine is not None and is_machine(key):
                return self._machine.contains(key)
            return super().contains(key)

        def sync(self):
            if self._machine is not None:
                self._machine.sync()
            return super().sync()

    return QSettings


def install() -> bool:
    """Pone el QSettings por persona en PySide6 y en los módulos que ya lo importaron. Una vez; nunca lanza."""
    try:
        from PySide6 import QtCore
    except Exception:  # noqa: BLE001
        return False
    real = QtCore.QSettings
    if getattr(real, "_per_person", False):
        return True
    new = _make(real)
    QtCore.QSettings = new
    for m in list(sys.modules.values()):
        try:
            if getattr(m, "QSettings", None) is real:
                m.QSettings = new
        except Exception:  # noqa: BLE001
            pass
    return True
