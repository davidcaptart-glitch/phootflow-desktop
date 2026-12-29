"""Tipos de datos del WORKSPACE CONTEXT ENGINE (sin Qt, sin dependencias).

- `Signals`: lo que hace pensar en un destino (palabras del nombre de la carpeta, tipos de escena de la IA de
  Events, extensiones de archivo y objetos detectados). Cada destino declara las suyas; el motor no sabe de
  workspaces concretos.
- `Target`: un destino que se puede recomendar y abrir: un entorno, un Specialized Workspace o un tipo de sesión
  de Events (lo que se recomienda mientras el workspace equivalente no exista, decisión del 15/12/2026).
- `Availability`: si esta licencia lo puede abrir y, si no, por qué.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

ENVIRONMENT, WORKSPACE, SESSION_TYPE = "environment", "workspace", "session_type"
KINDS = (ENVIRONMENT, WORKSPACE, SESSION_TYPE)

_NON_WORD = re.compile(r"[^a-z0-9]+")


def normalize(text: str) -> str:
    """Minúsculas, sin tildes y sin signos: «Cumpleaños_Lucía-2026» -> «cumpleanos lucia 2026»."""
    t = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode("ascii").lower()
    return _NON_WORD.sub(" ", t).strip()


def words(text: str) -> tuple:
    """Palabras normalizadas, sin repetir y en el orden en que aparecen."""
    return tuple(dict.fromkeys(w for w in normalize(text).split() if w))


EMPTY = frozenset("a al con de del e el en in la las los o of para por the to u un una y".split())     # no dicen de qué es una carpeta


@dataclass(frozen=True)
class Signals:
    keywords: tuple = ()        # palabras normalizadas (ver `words`)
    scenes: tuple = ()          # claves de la IA de tipo de evento (styles.PRESETS / scene_ai): «Deporte»
    exts: tuple = ()            # extensiones en minúscula con punto: «.pftattoo»
    objects: tuple = ()         # etiquetas de objetos del análisis (smartcrop: «pelota», «persona»)
    weight: float = 1.0         # peso relativo del destino al puntuar

    @classmethod
    def build(cls, keywords="", scenes=(), exts=(), objects=(), weight: float = 1.0) -> "Signals":
        kw = words(keywords) if isinstance(keywords, str) else tuple(dict.fromkeys(
            w for k in keywords for w in words(k)))
        kw = tuple(w for w in kw if w not in EMPTY)          # «primera comunión de…»: la frase da sus palabras, no sus enlaces
        return cls(kw, tuple(dict.fromkeys(scenes)), tuple(dict.fromkeys(e.lower() for e in exts if e)),
                   tuple(dict.fromkeys(objects)), float(weight))

    def merged(self, other: "Signals") -> "Signals":
        """Las dos juntas, sin repetir (el peso es el de `other` si lo cambia)."""
        return Signals(tuple(dict.fromkeys(self.keywords + other.keywords)),
                       tuple(dict.fromkeys(self.scenes + other.scenes)),
                       tuple(dict.fromkeys(self.exts + other.exts)),
                       tuple(dict.fromkeys(self.objects + other.objects)),
                       other.weight if other.weight != 1.0 else self.weight)

    def to_dict(self) -> dict:
        return {"keywords": list(self.keywords), "scenes": list(self.scenes), "exts": list(self.exts),
                "objects": list(self.objects), "weight": self.weight}


@dataclass(frozen=True)
class Target:
    id: str                     # «env:events», «ws:tattoo», «events:disco»: estable, se guarda en disco
    kind: str                   # ENVIRONMENT | WORKSPACE | SESSION_TYPE
    name: str                   # «Events», «TATTOO STUDIO», «Events · Discoteca / noche»
    icon: str                   # nombre de icons.icon
    tip: str                    # una frase
    open: str                   # lo que recibe Shell.switch: «events» o «ws:tattoo»
    session_type: str = ""      # clave de session_setup.TYPES (solo SESSION_TYPE)
    workspace: str = ""         # id del registro (solo WORKSPACE)
    category: str = ""
    signals: Signals = field(default_factory=Signals)

    def to_dict(self) -> dict:
        return {"id": self.id, "kind": self.kind, "name": self.name, "icon": self.icon, "tip": self.tip,
                "open": self.open, "session_type": self.session_type, "workspace": self.workspace,
                "category": self.category, "signals": self.signals.to_dict()}


@dataclass
class Availability:
    target: Target
    ok: bool                    # esta licencia lo puede abrir ahora
    message: str = ""           # por qué no (vacío si se puede)
    missing: list = field(default_factory=list)   # derechos que faltan
    status: str = ""            # estado del workspace en el registro (planned, development…); vacío si no es uno
    stand_in: str = ""          # id del destino que lo sustituye mientras no exista («events:disco»)

    def to_dict(self) -> dict:
        return {"target": self.target.id, "ok": self.ok, "message": self.message, "missing": list(self.missing),
                "status": self.status, "stand_in": self.stand_in}


# fuentes de una recomendación, de más a menos fuerza (la interfaz dice de dónde sale)
PROJECT, RULE, MEMORY, NAME, FILES, ANALYSIS, AI, METADATA = (
    "proyecto", "regla", "memoria", "nombre", "archivos", "análisis", "ia", "metadatos")
SOURCES = (PROJECT, RULE, MEMORY, NAME, FILES, ANALYSIS, AI, METADATA)


@dataclass
class Evidence:
    """Una razón para un destino: de dónde sale, cuánto pesa (0..1 antes del peso de la fuente) y la frase."""
    target: str                 # id del destino
    source: str                 # una de SOURCES
    strength: float             # 0..1
    reason: str

    def to_dict(self) -> dict:
        return {"target": self.target, "source": self.source, "strength": round(self.strength, 3),
                "reason": self.reason}


@dataclass
class Scored:
    target: Target
    score: float
    evidence: list = field(default_factory=list)
    stands_in_for: str = ""     # id del workspace al que sustituye («ws:sports»)

    @property
    def source(self) -> str:
        """La fuente que más aporta."""
        best = max(self.evidence, key=lambda e: e.strength * SOURCE_WEIGHT.get(e.source, 0), default=None)
        return best.source if best else ""

    def to_dict(self) -> dict:
        return {"target": self.target.id, "score": round(self.score, 3), "source": self.source,
                "evidence": [e.to_dict() for e in self.evidence], "stands_in_for": self.stands_in_for}


SOURCE_WEIGHT = {PROJECT: 2.0, RULE: 1.5, MEMORY: 0.6, NAME: 0.5, FILES: 0.6, ANALYSIS: 0.5, AI: 0.4,
                 METADATA: 0.2}


@dataclass
class Recommendation:
    """Qué destino se recomienda para una carpeta, con qué confianza y por qué. `target` None = no se recomienda
    nada (poca confianza): la interfaz enseña el catálogo sin destacar ninguno."""
    target: Target | None
    confidence: float = 0.0     # 0..1
    source: str = ""            # de dónde sale lo que más pesa (SOURCES)
    reasons: list = field(default_factory=list)       # frases para la interfaz, de más a menos peso
    alternatives: list = field(default_factory=list)  # Scored, de más a menos, sin el recomendado
    signals: dict = field(default_factory=dict)       # lo medido (FolderSignals.to_dict)
    auto: bool = False          # se puede abrir sin preguntar (solo contexto del proyecto o regla, y seguro)
    stands_in_for: str = ""     # el workspace que el recomendado sustituye, si es el caso
    # destinos que encajarían mejor pero no se pueden abrir y no tienen sustituto (REAL ESTATE sin vista):
    # [{"target", "name", "message", "status", "reasons"}] para decirlo en la interfaz, nunca para abrirlos
    missed: list = field(default_factory=list)
    profile: str = ""           # perfil de trabajo propuesto (de una regla), o ''
    rule: str = ""              # id de la regla que decide, o ''
    notes: list = field(default_factory=list)         # avisos: reglas que coinciden pero no se pueden abrir

    def to_dict(self) -> dict:
        return {"target": self.target.id if self.target else "", "missed": list(self.missed), "confidence": round(self.confidence, 3),
                "source": self.source, "reasons": list(self.reasons), "auto": self.auto,
                "stands_in_for": self.stands_in_for, "alternatives": [s.to_dict() for s in self.alternatives],
                "profile": self.profile, "rule": self.rule, "notes": list(self.notes)}
