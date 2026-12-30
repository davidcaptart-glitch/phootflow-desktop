"""Cambiar de noche a día (o al revés) con todo abierto, al momento y sin tocar el trabajo (D-536).

`switch("dia")` cambia los colores de `theme` y pone al día lo que ya estaba hecho con los de antes, sin que cada módulo tenga que saberlo:
- las constantes de los módulos que importan `theme` (hojas de estilo, colores, diccionarios), las de sus clases y los valores por defecto;
- las cachés (`lru_cache`) de esos módulos y las de `theme.picture`;
- la hoja del programa y la de cada widget, los iconos y dibujos hechos con `icons`, `brand_icons`, `shell_buttons` o cualquier función con `@theme.picture`,
  los textos con color y los colores de las filas de listas, árboles y tablas.

Lo que esa traducción no puede ver, lo dice el módulo:
- `THEMED = ("_color", "_pen")` en una clase de widget: atributos suyos que guardan un color del tema;
- un método `theme_changed(self)`: rehacer un dibujo guardado o algo que no es solo color;
- `theme.on_change(fn)`: lo mismo para una función de módulo;
- `w.setProperty("ownColors", True)`: la hoja de este widget lleva un color del usuario (una muestra): no se traduce;
- `THEME_FIXED = ("PALETTE", "Clase.COSA")` en un módulo: constantes que no son de la interfaz y no cambian con el tema.
Los colores de un documento nunca pasan por aquí: ni se leen ni se escriben."""
from __future__ import annotations

import sys
import types

from PySide6.QtCore import QSizeF, Qt
from PySide6.QtGui import QAction, QBrush, QColor, QIcon, QPen, QPixmap
from PySide6.QtWidgets import (QAbstractButton, QApplication, QComboBox, QLabel, QListWidget, QTabBar, QTableWidget, QTreeWidget, QTreeWidgetItemIterator,
                               QWidget)

import theme as T

SYSTEM = "sistema"                                        # como tenga puesto Windows (o el Mac)
_after: list = []                                         # a quién avisar cuando ya está todo cambiado


_set_pixmap = QLabel.setPixmap


_icon_pixmap = QIcon.pixmap
_from: dict = {}                                          # los últimos dibujos sacados de un icono conocido → la clave de ese icono


def _pixmap_of(self, *a, **k) -> QPixmap:
    """`icon(…).pixmap(18, 18)` es una copia: se apunta de qué icono salió, por si acaba en un QLabel (solo el dibujo normal, no el apagado ni el marcado)."""
    pm = _icon_pixmap(self, *a, **k)
    if not k and not isinstance(a[-1], (QIcon.Mode, QIcon.State)) and (key := T.pic_key(self)) in T._made:
        if len(_from) > 200:
            _from.clear()
        _from[T.pic_key(pm)] = key
    return pm


def _label_pixmap(self, pm) -> None:
    """Un QLabel guarda a su manera un dibujo a doble resolución y ya no se sabe cuál era: se apunta su clave, o la del icono del que salió."""
    _set_pixmap(self, pm)
    key = T.pic_key(pm)
    self._pic = key if key in T._made else _from.get(key, key)


QIcon.pixmap = _pixmap_of
QLabel.setPixmap = _label_pixmap


def _parts(ic: QIcon, was: str):
    """Un icono montado a mano con dibujos conocidos (`QIcon(icons.pixmap(…))`, `addPixmap`): se rehace pieza a pieza."""
    parts, known = [], False
    for mode in (QIcon.Normal, QIcon.Active, QIcon.Selected, QIcon.Disabled):
        for state in (QIcon.Off, QIcon.On):
            for s in ic.availableSizes(mode, state):
                pm = next((x for d in (2.0, 1.0) for x in [ic.pixmap((QSizeF(s) / d).toSize(), d, mode, state)] if T.pic_key(x) in T._made), None)
                new = _again(pm, was) if pm is not None else None
                known = known or new is not None
                parts.append((new if new is not None else ic.pixmap(s, 1.0, mode, state), mode, state))
    if not known:
        return None
    out = QIcon()
    for pm, mode, state in parts:
        out.addPixmap(pm, mode, state)
    return out


# ---------------------------------------------------------------- traducir valores
def _again(pic, was: str):
    """El mismo icono o dibujo con los colores de ahora; None si no se sabe cómo se hizo."""
    if pic is None or pic.isNull():
        return None
    out = _how(T.pic_key(pic), was)
    return out if out is not None or not isinstance(pic, QIcon) else _parts(pic, was)


def _how(key, was: str):
    how = T._made.get(key)
    if how is None:
        return None
    fn, a, k = how
    return fn(*(_value(x, was) for x in a), **{n: _value(x, was) for n, x in k.items()})


def _value(v, was: str):
    """Un valor suelto con sus colores cambiados; el mismo objeto si no llevaba ninguno."""
    if isinstance(v, (QIcon, QPixmap)):
        return _again(v, was) or v
    if isinstance(v, str):
        return T.moved(v, was)
    if type(v) is QColor:
        name = v.name()
        new = T.moved(name, was)
        if new != name and new[0] == "#":
            c = QColor(new)
            c.setAlpha(v.alpha())
            return c
        return v
    if type(v) in (QPen, QBrush):
        c = _value(v.color(), was)
        if c is not v and c != v.color():
            n = type(v)(v)
            n.setColor(c)
            return n
    return v


def _deep(v, was: str, seen: dict, depth: int = 0):
    """Lo mismo por dentro de listas, tuplas y diccionarios. Los que se comparten se cambian por dentro, una vez."""
    if isinstance(v, (dict, list, tuple, set)):
        if depth > 4 or len(v) > 3000:
            return v
        if id(v) in seen:
            return seen[id(v)][0]
        seen[id(v)] = (v, v)                              # el segundo, para que nadie reutilice su id mientras dura
        if type(v) is dict:
            for k, x in list(v.items()):
                n = _deep(x, was, seen, depth + 1)
                if n is not x:
                    v[k] = n
            return v
        if type(v) is list:
            for i, x in enumerate(v):
                n = _deep(x, was, seen, depth + 1)
                if n is not x:
                    v[i] = n
            return v
        if type(v) is tuple:
            n = tuple(_deep(x, was, seen, depth + 1) for x in v)
            if any(a is not b for a, b in zip(n, v)):
                seen[id(v)] = (n, v)
                return n
        return v
    n = _value(v, was)
    return v if isinstance(v, str) and n == v else n


def themed_modules() -> list:
    """Los módulos cargados que usan `theme`."""
    return [m for n, m in list(sys.modules.items()) if isinstance(m, types.ModuleType) and m is not T and m.__name__ != __name__
            and any(v is T for v in list(vars(m).values()))]


def _function(f, was: str, seen: dict) -> None:
    f = getattr(f, "__wrapped__", f)
    if not isinstance(f, types.FunctionType):
        return
    if f.__defaults__:
        f.__defaults__ = _deep(f.__defaults__, was, seen)
    if f.__kwdefaults__:
        _deep(f.__kwdefaults__, was, seen)


def _modules(was: str) -> dict:
    """Pone al día las constantes. Devuelve lo cambiado: {módulo: nombres}."""
    seen: dict = {}
    changed: dict = {}
    for m in themed_modules():
        fixed = getattr(m, "THEME_FIXED", ())
        for name, v in list(vars(m).items()):
            if name.startswith("__") or name in fixed or isinstance(v, types.ModuleType):
                continue
            if isinstance(v, type):
                if v.__module__ != m.__name__:
                    continue
                for k, x in list(vars(v).items()):
                    if k.startswith("__") and k != "__init__":
                        continue
                    if f"{name}.{k}" in fixed:
                        continue
                    if isinstance(x, (types.FunctionType, staticmethod, classmethod)):
                        _function(getattr(x, "__func__", x), was, seen)
                    elif isinstance(x, (str, dict, list, tuple, QColor, QPen, QBrush)):
                        n = _deep(x, was, seen)
                        if n is not x:
                            setattr(v, k, n)
                            changed.setdefault(m.__name__, []).append(f"{name}.{k}")
            elif callable(getattr(v, "cache_clear", None)):
                v.cache_clear()
                _function(getattr(v, "__wrapped__", v), was, seen)      # y sus colores por defecto
            elif isinstance(v, types.FunctionType):
                if v.__module__ == m.__name__:
                    _function(v, was, seen)
            elif isinstance(v, (str, dict, list, tuple, QColor, QPen, QBrush)):
                before = repr(v) if isinstance(v, (dict, list)) and len(v) < 400 else None
                n = _deep(v, was, seen)
                if n is not v:
                    setattr(m, name, n)
                if n is not v or (before is not None and repr(v) != before):
                    changed.setdefault(m.__name__, []).append(name)
    return changed


# ---------------------------------------------------------------- las ventanas abiertas
def _items(w, was: str) -> None:
    """Las filas de una lista, un árbol o una tabla: su letra, su fondo y su dibujo."""
    if isinstance(w, QListWidget):
        cells = [(w.item(i), ()) for i in range(w.count())]
    elif isinstance(w, QTreeWidget):
        cells, it = [], QTreeWidgetItemIterator(w)
        while it.value():
            cells += [(it.value(), (c,)) for c in range(w.columnCount())]
            it += 1
    elif isinstance(w, QTableWidget):
        cells = [(x, ()) for r in range(w.rowCount()) for c in range(w.columnCount()) if (x := w.item(r, c)) is not None]
    else:
        return
    quiet = w.blockSignals(True)                           # si no, la lista avisa como si la hubiera tocado el usuario, y quien escucha cambia el trabajo
    try:
        _paint_cells(cells, was)
    finally:
        w.blockSignals(quiet)


def _paint_cells(cells: list, was: str) -> None:
    for it, at in cells:
        for get, put, role in ((it.foreground, it.setForeground, Qt.ForegroundRole), (it.background, it.setBackground, Qt.BackgroundRole)):
            if it.data(*at, role) is None:
                continue
            old = get(*at)
            new = _value(old, was)
            if new is not old:
                put(*at, new)
        pic = _again(it.icon(*at), was)
        if pic is not None:
            it.setIcon(*at, pic)


_sheets: dict = {}


def instead(w: QWidget, make) -> None:
    """En este cambio, la hoja de `w` la pone `make()`; no se traduce la que tiene. Lo llama quien la calcula, desde su `theme.on_change`."""
    _sheets[id(w)] = make


def refresh(w: QWidget, was: str) -> None:
    """Un widget ya hecho, con los colores de ahora."""
    own, make = w.property("ownColors"), _sheets.get(id(w))
    if not own:
        css = "" if make else w.styleSheet()
        if css:
            new = T.moved(css, was)
            if new != css:
                w.setStyleSheet(new)
        for name in w.dynamicPropertyNames():
            n = bytes(name.data()).decode("latin-1")
            try:
                v = w.property(n)
            except RuntimeError:                          # una que pone Qt para sí: no se deja leer
                continue
            if isinstance(v, str):
                new = T.moved(v, was)
                if new != v:
                    w.setProperty(n, new)
    if make:
        make()
    for prop, fn in T.redo.items():
        if w.property(prop) is not None:
            fn(w)
    for n in getattr(type(w), "THEMED", ()):
        v = getattr(w, "__dict__", {}).get(n)             # lo de la clase ya lo ha cambiado `_modules`
        if v is not None:
            new = _deep(v, was, {})
            if new is not v:
                setattr(w, n, new)
    if isinstance(w, QAbstractButton):
        pic = _again(w.icon(), was)
        if pic is not None:
            w.setIcon(pic)
    elif isinstance(w, QLabel):
        pm = w.pixmap()
        if pm is not None and not pm.isNull():
            pic = _how(getattr(w, "__dict__", {}).get("_pic"), was)
            if pic is not None:
                w.setPixmap(pic if isinstance(pic, QPixmap) else pic.pixmap(pm.deviceIndependentSize().toSize()))
        elif not own and "<" in w.text():
            new = T.moved(w.text(), was)
            if new != w.text():
                w.setText(new)
    elif isinstance(w, QComboBox):
        for i in range(min(w.count(), 400)):
            pic = _again(w.itemIcon(i), was)
            if pic is not None:
                w.setItemIcon(i, pic)
    elif isinstance(w, QTabBar):
        for i in range(w.count()):
            pic = _again(w.tabIcon(i), was)
            if pic is not None:
                w.setTabIcon(i, pic)
    else:
        _items(w, was)
    fn = getattr(w, "theme_changed", None)
    if callable(fn):
        fn()
    w.update()


def _depth(w) -> int:
    n = 0
    while (w := w.parentWidget()) is not None:
        n += 1
    return n


def switch(tid: str) -> str:
    """Cambia el aspecto ahora mismo. Devuelve el tema de antes. No toca ningún documento, ni el historial, ni lo que hay sin guardar."""
    was = T.THEME["id"]
    if tid not in T.THEMES or tid == was:
        return was
    app = QApplication.instance()
    tops = [w for w in app.topLevelWidgets() if w.updatesEnabled()] if app else []
    deaf = [f for f in _filters() if f is not None]       # quien escucha todos los eventos del programa: por él pasaban los 140 000 del cambio, y tardaba el triple
    for f in deaf:
        app.removeEventFilter(f)
    for w in tops:
        w.setUpdatesEnabled(False)
    try:
        T.set_theme(tid)
        _modules(was)
        for c in T._caches:
            c.clear()
        for fn in list(T._listeners):
            _safe(fn, was, tid)
        if app is not None:
            _app_sheet(app)
            every = sorted(app.allWidgets(), key=_depth)
            for w in every:
                _safe(refresh, w, was)
            done = set()
            for a in [a for w in every for a in w.actions()] + [a for w in tops for a in w.findChildren(QAction)]:
                if id(a) not in done:
                    done.add(id(a))
                    pic = _again(a.icon(), was)
                    if pic is not None:
                        a.setIcon(pic)
    finally:
        for f in deaf:
            app.installEventFilter(f)
        _sheets.clear()
        for w in tops:
            _safe(w.setUpdatesEnabled, True)
    for fn in list(_after):
        _safe(fn, was, tid)
    return was


def _safe(fn, *a) -> None:
    """Un módulo que falla al cambiar no deja a medias a los demás."""
    try:
        fn(*a)
    except RuntimeError as e:                             # un widget que Qt ya ha borrado
        if "already deleted" not in str(e):
            sys.excepthook(*sys.exc_info())
    except Exception:
        sys.excepthook(*sys.exc_info())


def _filters() -> list:
    """Los oyentes de todo el programa que pone el Shell, en su orden."""
    out = []
    for sh in QApplication.topLevelWidgets():
        own = getattr(sh, "__dict__", {})
        if "frame_c" in own:
            out += [own.get("input_auto"), getattr(own.get("panes"), "clicks", None), own.get("_quiet") if own.get("_quiet_on") else None,
                    sh.frame_c if sh.frame_c.on else None]
    return out


_sheet = None


def app_sheet(app, make) -> None:
    """La hoja del programa: `make()` la escribe con los colores de ahora. Se vuelve a escribir en cada cambio."""
    global _sheet
    _sheet = make
    app.setStyleSheet(make())


def _app_sheet(app) -> None:
    if _sheet is not None:
        app.setStyleSheet(_sheet())


def after(fn) -> None:
    """`fn(antes, ahora)` cuando ya está todo cambiado (el botón, para su dibujo)."""
    if fn not in _after:
        _after.append(fn)
