"""VECTOR: historial de deshacer y rehacer (sin Qt).

Todo cambio del documento pasa por una transacción con operaciones que saben deshacerse:

    ("set", obj, clave, antes, después)     obj es el dict (nodo, mesa, documento) que cambia
    ("ins", lista, índice, elemento)
    ("del", lista, índice, elemento)
    ("list", lista, antes, después)        todo el contenido de una lista (los hijos de un grupo que se rehace)
    ("fn", deshacer, rehacer)              cambios fuera del documento (píxeles de un nodo raster, vector_raster)

Se guardan referencias a los propios dicts: al deshacer un borrado vuelve a la lista el mismo objeto, así que las
referencias de las operaciones anteriores siguen valiendo. Un arrastre entero es una sola transacción (las
asignaciones repetidas a la misma clave se funden) y dos transacciones seguidas con la misma «merge» (mover con las
flechas, un regulador) se funden en un solo paso.
"""
from __future__ import annotations

import copy
import time

_MISSING = object()
MAX_STEPS = 300
MERGE_SECONDS = 1.2
_LISTENERS: list = []


def add_listener(fn) -> None:
    """`fn(historial, qué, nombre, clave, fundido)` en cada paso: qué = «begin» (antes del primer cambio de una
    transacción), «commit», «undo», «redo» o «undo_empty»/«redo_empty» (Ctrl+Z / Ctrl+Y sin nada en la pila). Lo
    usa el historial por acciones (`history.live`)."""
    if fn not in _LISTENERS:
        _LISTENERS.append(fn)


def remove_listener(fn) -> None:
    if fn in _LISTENERS:
        _LISTENERS.remove(fn)


def _tell(hist, what: str, label: str = "", key: str = "", merged: bool = False) -> None:
    for fn in list(_LISTENERS):
        try:
            fn(hist, what, label, key or "", merged)
        except Exception:  # noqa: BLE001 — el historial por acciones nunca rompe el de Vector
            pass


class Transaction:
    def __init__(self, history: "History", label: str, merge: str = ""):
        self.history = history
        self.label = label
        self.merge = merge
        self.ops: list[tuple] = []
        self._sets: dict[tuple[int, str], int] = {}

    # ---- operaciones
    def set(self, obj: dict, key: str, value) -> None:
        old = obj.get(key, _MISSING)
        if old is not _MISSING and old == value:
            return
        value = copy.deepcopy(value)
        k = (id(obj), key)
        if k in self._sets:  # mismo valor tocado otra vez en la transacción: se conserva el «antes» original
            i = self._sets[k]
            op = self.ops[i]
            self.ops[i] = ("set", obj, key, op[3], value)
        else:
            self._sets[k] = len(self.ops)
            self.ops.append(("set", obj, key, old, value))
        obj[key] = value

    def unset(self, obj: dict, key: str) -> None:
        """Quita la clave (deshacer la devuelve)."""
        if key not in obj:
            return
        k = (id(obj), key)
        if k in self._sets:
            i = self._sets[k]
            op = self.ops[i]
            self.ops[i] = ("set", obj, key, op[3], _MISSING)
        else:
            self._sets[k] = len(self.ops)
            self.ops.append(("set", obj, key, obj[key], _MISSING))
        obj.pop(key)

    def replace(self, obj: dict, values: dict) -> None:
        """Deja en obj exactamente esas claves (cambiar de tipo un nodo sin cambiar el dict)."""
        for k in [k for k in obj if k not in values]:
            self.unset(obj, k)
        self.update(obj, values)

    def update(self, obj: dict, values: dict) -> None:
        for k, v in values.items():
            self.set(obj, k, v)

    def insert(self, lst: list, index: int, item) -> None:
        index = max(0, min(index, len(lst)))
        lst.insert(index, item)
        self.ops.append(("ins", lst, index, item))

    def append(self, lst: list, item) -> None:
        self.insert(lst, len(lst), item)

    def remove(self, lst: list, item) -> None:
        index = next(k for k, x in enumerate(lst) if x is item)
        lst.pop(index)
        self.ops.append(("del", lst, index, item))

    def assign(self, lst: list, items: list) -> None:
        """Cambia todo el contenido de la lista. A diferencia de `set`, al deshacer vuelven los **mismos** elementos, y los
        pasos anteriores que tocaron uno de ellos se siguen pudiendo deshacer. Repetido en un arrastre, se funde."""
        k = (id(lst), "[]")
        i = self._sets.get(k)
        if i is not None and not any(op[0] in ("ins", "del") and op[1] is lst for op in self.ops[i:]):
            self.ops[i] = ("list", lst, self.ops[i][2], list(items))
        else:
            self._sets[k] = len(self.ops)
            self.ops.append(("list", lst, list(lst), list(items)))
        lst[:] = items

    def custom(self, undo, redo) -> None:
        """Un cambio que no está en los dicts del documento (las teselas de un raster): ya hecho; deshacer llama
        a `undo()` y rehacer a `redo()`."""
        self.ops.append(("fn", undo, redo))

    def move(self, src: list, item, dst: list, index: int) -> None:
        self.remove(src, item)
        self.insert(dst, index, item)

    # ---- fin
    def commit(self) -> None:
        for hook in list(self.history.before_commit):  # p. ej. los símbolos: copias al día en el mismo paso
            if self.ops:
                hook(self)
        self.history._commit(self)

    def cancel(self) -> None:
        _undo_ops(self.ops)
        self.ops = []
        self.history._active = None

    def __enter__(self):
        return self

    def __exit__(self, et, ev, tb):
        if et is None:
            self.commit()
        else:
            self.cancel()
        return False


def _undo_ops(ops):
    for op in reversed(ops):
        kind = op[0]
        if kind == "set":
            _, obj, key, old, _new = op
            if old is _MISSING:
                obj.pop(key, None)
            else:
                obj[key] = copy.deepcopy(old)  # copia: rehacer y deshacer otra vez no comparten listas
        elif kind == "ins":
            _, lst, _i, item = op
            for k, x in enumerate(lst):
                if x is item:
                    lst.pop(k)
                    break
        elif kind == "del":
            _, lst, i, item = op
            lst.insert(i, item)
        elif kind == "list":
            op[1][:] = op[2]
        elif kind == "fn":
            op[1]()


def _redo_ops(ops):
    for op in ops:
        kind = op[0]
        if kind == "set":
            _, obj, key, _old, new = op
            if new is _MISSING:
                obj.pop(key, None)
            else:
                obj[key] = copy.deepcopy(new)
        elif kind == "ins":
            _, lst, i, item = op
            lst.insert(i, item)
        elif kind == "del":
            _, lst, _i, item = op
            for k, x in enumerate(lst):
                if x is item:
                    lst.pop(k)
                    break
        elif kind == "list":
            op[1][:] = op[3]
        elif kind == "fn":
            op[2]()


class History:
    def __init__(self, on_change=None):
        self.undo_stack: list[Transaction] = []
        self.redo_stack: list[Transaction] = []
        self.on_change = on_change
        self.before_commit: list = []  # fn(tx) antes de guardar cada paso (puede añadir operaciones)
        self._active: Transaction | None = None
        self._last_time = 0.0
        self.saved_marker: Transaction | None = None
        self.dirty = False

    def begin(self, label: str, merge: str = "") -> Transaction:
        if self._active is not None:  # una transacción sin cerrar (no debería) se cierra antes de abrir otra
            self._active.commit()
        _tell(self, "begin", label, merge)
        self._active = Transaction(self, label, merge)
        return self._active

    @property
    def active(self) -> Transaction | None:
        return self._active

    def _commit(self, tx: Transaction) -> None:
        self._active = None
        if not tx.ops:
            return
        now = time.monotonic()
        top = self.undo_stack[-1] if self.undo_stack else None
        merged = False
        if tx.merge and top is not None and top.merge == tx.merge and now - self._last_time < MERGE_SECONDS \
                and top is not self.saved_marker:
            top.ops += tx.ops
            merged = True
        else:
            self.undo_stack.append(tx)
            del self.undo_stack[:-MAX_STEPS]
        self._last_time = now
        self.redo_stack.clear()
        self.dirty = True
        self._changed()
        _tell(self, "commit", tx.label, tx.merge, merged)

    def can_undo(self) -> bool:
        return bool(self.undo_stack)

    def can_redo(self) -> bool:
        return bool(self.redo_stack)

    def undo(self) -> str:
        if self._active is not None:
            self._active.cancel()
        if not self.undo_stack:
            _tell(self, "undo_empty")
            return ""
        tx = self.undo_stack.pop()
        _undo_ops(tx.ops)
        self.redo_stack.append(tx)
        self._last_time = 0.0
        self.dirty = True
        self._changed()
        _tell(self, "undo", tx.label)
        return tx.label

    def redo(self) -> str:
        if not self.redo_stack:
            _tell(self, "redo_empty")
            return ""
        tx = self.redo_stack.pop()
        _redo_ops(tx.ops)
        self.undo_stack.append(tx)
        self._last_time = 0.0
        self.dirty = True
        self._changed()
        _tell(self, "redo", tx.label)
        return tx.label

    def clear(self) -> None:
        self.undo_stack.clear()
        self.redo_stack.clear()
        self._active = None
        self.dirty = False
        self._changed()

    def mark_saved(self) -> None:
        self.saved_marker = self.undo_stack[-1] if self.undo_stack else None
        self.dirty = False

    def labels(self) -> list[str]:
        return [t.label for t in self.undo_stack]

    def _changed(self):
        if self.on_change:
            self.on_change()
