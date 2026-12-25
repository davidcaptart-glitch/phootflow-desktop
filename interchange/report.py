"""Informe de lo que pasa al abrir o guardar un archivo de otro programa (D-431): nada se pierde en silencio.

Tres apartados, en este orden, con las mismas palabras en todos los formatos:
  · conservado  — llega igual y se puede editar;
  · cambiado    — llega, pero distinto (se dice cómo: «a imagen», «en la fuente del marco»…);
  · no se ha podido — no llega (se dice qué y, si se sabe, dónde).

Las entradas iguales se agrupan con su número («Sombra paralela · 3 objetos»). Sin Qt: la ventana lo pinta con
`interchange_ui`, la IA y las pruebas lo leen con `to_dict`.
"""
from __future__ import annotations

from dataclasses import dataclass, field

KEPT, CHANGED, FAILED = "kept", "changed", "failed"
TITLES = {KEPT: "Conservado", CHANGED: "Cambiado", FAILED: "No se ha podido"}
ORDER = (KEPT, CHANGED, FAILED)


@dataclass
class Entry:
    kind: str           # KEPT | CHANGED | FAILED
    what: str           # «Estilos de párrafo», «Sombra paralela»…
    how: str = ""       # cómo ha cambiado o por qué no se ha podido
    count: int = 1
    where: list[str] = field(default_factory=list)   # «página 3», «historia u1a2»… (como mucho WHERE_MAX)


WHERE_MAX = 6


class Report:
    """Lo que se ha conservado, cambiado o no se ha podido traer (o llevar) de un archivo."""

    def __init__(self, source: str = "", fmt: str = "", direction: str = "open"):
        self.source, self.fmt, self.direction = source, fmt, direction   # direction: open | save
        self._e: dict[tuple, Entry] = {}
        self.notes: list[str] = []          # avisos generales (no probado con archivos reales, etc.)

    def _add(self, kind: str, what: str, how: str = "", n: int = 1, where: str = "") -> None:
        if n <= 0:
            return
        key = (kind, what, how)
        e = self._e.get(key)
        if e is None:
            e = self._e[key] = Entry(kind, what, how, 0)
        e.count += n
        if where and where not in e.where and len(e.where) < WHERE_MAX:
            e.where.append(where)

    def kept(self, what: str, n: int = 1, how: str = "", where: str = "") -> None:
        self._add(KEPT, what, how, n, where)

    def changed(self, what: str, how: str, n: int = 1, where: str = "") -> None:
        self._add(CHANGED, what, how, n, where)

    def failed(self, what: str, how: str = "", n: int = 1, where: str = "") -> None:
        self._add(FAILED, what, how, n, where)

    def note(self, text: str) -> None:
        if text not in self.notes:
            self.notes.append(text)

    def entries(self, kind: str | None = None) -> list[Entry]:
        out = [e for e in self._e.values() if kind is None or e.kind == kind]
        return sorted(out, key=lambda e: (ORDER.index(e.kind), e.what.lower(), e.how))

    def counts(self) -> dict[str, int]:
        return {k: sum(e.count for e in self.entries(k)) for k in ORDER}

    @property
    def clean(self) -> bool:
        """Nada cambiado ni perdido."""
        c = self.counts()
        return not c[CHANGED] and not c[FAILED]

    def summary(self) -> str:
        c = self.counts()
        verb = "abrir" if self.direction == "open" else "guardar"
        if self.clean:
            return f"Todo se ha podido {verb} tal cual."
        parts = []
        if c[CHANGED]:
            parts.append(f"{c[CHANGED]} cambio{'s' if c[CHANGED] != 1 else ''}")
        if c[FAILED]:
            parts.append(f"{c[FAILED]} cosa{'s' if c[FAILED] != 1 else ''} que no se ha podido {verb}")
        return "Al " + verb + ": " + " y ".join(parts) + "."

    def lines(self) -> list[str]:
        """El informe como texto llano, por apartados."""
        out = [self.summary()]
        for k in ORDER:
            es = self.entries(k)
            if not es:
                continue
            out.append("")
            out.append(TITLES[k].upper())
            for e in es:
                s = f"· {e.what}" + (f" ({e.count})" if e.count > 1 else "")
                if e.how:
                    s += f": {e.how}"
                if e.where:
                    s += " — " + ", ".join(e.where) + ("…" if e.count > len(e.where) and k != KEPT else "")
                out.append(s)
        for n in self.notes:
            out += ["", n]
        return out

    def to_dict(self) -> dict:
        return {"source": self.source, "format": self.fmt, "direction": self.direction, "counts": self.counts(),
                "summary": self.summary(), "notes": list(self.notes),
                "entries": [{"kind": e.kind, "what": e.what, "how": e.how, "count": e.count,
                             "where": list(e.where)} for e in self.entries()]}
