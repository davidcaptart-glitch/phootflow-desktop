"""FLOW: historial de operaciones con deshacer y rehacer (sin Qt).

Guarda instantáneas del documento como JSON compacto (un documento de cien páginas son unos cientos de KB; las
fotos no van dentro, solo sus rutas). Cada paso lleva un nombre («Mover», «Añadir texto»…) para la lista del
historial. Los pasos seguidos con la misma `key` (arrastrar, escribir) se funden en uno si llegan en menos de
`merge_s` segundos, así un arrastre no llena el historial.
"""
from __future__ import annotations

import json
import time


def _dump(doc: dict) -> str:
    return json.dumps(doc, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


class History:
    def __init__(self, doc: dict, limit: int = 200, merge_s: float = 1.0):
        self.limit = limit
        self.merge_s = merge_s
        self.undo_stack: list[tuple[str, str]] = []   # (nombre del paso, estado ANTES del paso)
        self.redo_stack: list[tuple[str, str]] = []
        self.cur = _dump(doc)
        self._last_key = None
        self._last_t = 0.0
        self.saved = self.cur   # estado guardado en disco: para saber si hay cambios sin guardar

    def commit(self, doc: dict, label: str, key: str | None = None) -> bool:
        """Registra que `doc` cambió con la operación `label`. Devuelve False si en realidad no cambió nada."""
        new = _dump(doc)
        if new == self.cur:
            return False
        now = time.monotonic()
        if key and key == self._last_key and now - self._last_t < self.merge_s and self.undo_stack:
            pass   # se funde con el paso anterior: su estado «antes» sigue valiendo
        else:
            self.undo_stack.append((label, self.cur))
            if len(self.undo_stack) > self.limit:
                del self.undo_stack[0]
        self._last_key, self._last_t = key, now
        self.cur = new
        self.redo_stack.clear()
        return True

    def can_undo(self) -> bool:
        return bool(self.undo_stack)

    def can_redo(self) -> bool:
        return bool(self.redo_stack)

    def undo(self) -> dict | None:
        if not self.undo_stack:
            return None
        label, before = self.undo_stack.pop()
        self.redo_stack.append((label, self.cur))
        self.cur = before
        self._last_key = None
        return json.loads(before)

    def redo(self) -> dict | None:
        if not self.redo_stack:
            return None
        label, after = self.redo_stack.pop()
        self.undo_stack.append((label, self.cur))
        self.cur = after
        self._last_key = None
        return json.loads(after)

    def labels(self) -> list[str]:
        """Pasos hechos, del más antiguo al último."""
        return [lab for lab, _ in self.undo_stack]

    def next_undo(self) -> str:
        return self.undo_stack[-1][0] if self.undo_stack else ""

    def next_redo(self) -> str:
        return self.redo_stack[-1][0] if self.redo_stack else ""

    def mark_saved(self) -> None:
        self.saved = self.cur

    def dirty(self) -> bool:
        return self.saved != self.cur
