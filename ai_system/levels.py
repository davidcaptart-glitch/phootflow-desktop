"""Niveles de la IA (sin Qt): CONSULT, EXECUTE, CONFIRM y «nunca» (`docs/ai_system/19_AI_APPROVAL_ENGINE.md` §1–5).

El nivel se calcula por operación con lo que declara la acción del registro (efecto, deshacer, `external`, coste,
`approval`, `rules`), el modo de la IA (`ai_mode`), de dónde viene la petición, la política del usuario y lo que se
autorizó en la tarea. Nada de esto baja lo fijo:

- **Nunca** (`NEVER_RULES` de la acción y, por si alguien se olvida de declararlas, `NEVER_WORDS` en su id):
  licencias, pagos y compras, claves, ajustes de privacidad y caras, borrar originales o las descartadas, ejecutar
  código, permisos y el modo de la IA. Ni con aprobación: lo hace la persona a mano.
- **Siempre CONFIRM con un clic** (`ALWAYS_CONFIRM` = `approval.FIXED_RULES`): compartir, enviar, fabricar, borrar,
  coste y sacar algo del equipo. Ni «Confía en esta tarea» ni la política ni el modo lo bajan.
- Lo de un origen no confiable (texto de un archivo, comentario de un cliente, receta sin revisar) **solo CONSULT**:
  nunca sube la autonomía. Lo de un agente externo (D-225) puede leer; lo que cambia algo, CONFIRM en PhootFlow.
- En MANUAL la IA solo explica (CONSULT), también por voz (VZ-10 B, D-237).
- En HYBRID lo que cambia el documento se pregunta, salvo «Confía en esta tarea».
"""
from __future__ import annotations

from dataclasses import dataclass, field

from actions import registry as REG

CONSULT, EXECUTE, CONFIRM, NEVER = "consult", "execute", "confirm", "never"
ORDER = (EXECUTE, CONFIRM, CONSULT, NEVER)      # de menos a más restrictivo

ALWAYS_CONFIRM = REG.CONFIRM_RULES               # = approval.FIXED_RULES
NEVER_RULES = REG.NEVER_RULES
# Red de seguridad por el id (palabras sueltas entre puntos o guiones bajos): si una acción de estas olvida sus
# `rules`, sigue siendo de «nunca».
NEVER_WORDS = ("license", "licence", "licencia", "purchase", "payment", "pay", "checkout", "secret", "secrets",
               "api_key", "apikey", "password", "privacy", "faces", "delete_discards", "trash_originals",
               "trash_orig", "permissions", "roles")
NEVER_PREFIXES = ("shell.ai.mode",)              # cambiar el modo de la IA: solo la persona

POLICIES = ("nothing", "undoable", "files")     # Ajustes › IA: qué puede hacer sin preguntar (por defecto «undoable»)
DEFAULT_POLICY = "undoable"
SAFE = ("none", "view")


@dataclass
class Level:
    level: str
    why: list = field(default_factory=list)
    rules: tuple = ()

    def __str__(self) -> str:
        return self.level


def is_never(action) -> bool:
    if action.never:
        return True
    if action.id.startswith(NEVER_PREFIXES):
        return True
    words = set(action.id.replace("_", ".").split(".")) | set(action.id.split("."))
    return any(w in words for w in NEVER_WORDS)


def decide(action, mode: str = "hybrid", origin: str = "user", policy: str = DEFAULT_POLICY,
           trusted: bool = False) -> Level:
    """El nivel de una operación con sus motivos."""
    if is_never(action):
        return Level(NEVER, ["Es de lo que la IA nunca hace: hazlo tú."])
    rules = action.fixed_rules
    if origin == "untrusted":
        return Level(CONSULT, ["La petición viene de un archivo o de alguien que no eres tú: solo puedo explicarlo."],
                     rules)
    if mode == "manual":
        return Level(CONSULT, ["En el modo Manual la IA solo explica."], rules)
    if action.effect in SAFE and not rules and not action.external and action.cost == "local" \
            and action.approval != "confirm":
        return Level(EXECUTE, [], rules)                              # mirar, nunca cambia nada
    if rules:
        return Level(CONFIRM, ["Siempre se pregunta: " + ", ".join(rules)], rules)
    if action.approval == "confirm":
        return Level(CONFIRM, ["La acción pide confirmarla siempre."], rules)
    why = []
    lvl = EXECUTE
    if action.effect == "destructive":
        return Level(CONFIRM, ["No se puede deshacer."], rules)
    if action.effect == "document" and action.undo != "history":
        lvl, why = CONFIRM, ["No se deshace con Ctrl+Z."]
    elif action.effect == "disk":
        if policy == "files" or trusted:
            why = ["Crea archivos nuevos (nunca pisa): lo permite tu ajuste o esta tarea."]
        else:
            lvl, why = CONFIRM, ["Escribe en el disco."]
    if lvl == EXECUTE and policy == "nothing":
        lvl, why = CONFIRM, ["Tu ajuste: la IA pregunta antes de cambiar nada."]
    if lvl == EXECUTE and origin == "agent":
        lvl, why = CONFIRM, ["Lo pide un agente externo: decides tú, en PhootFlow."]
    if lvl == EXECUTE and mode == "hybrid" and not trusted:
        lvl, why = CONFIRM, ["En el modo Híbrido se pregunta antes de cambiar el documento."]
    return Level(lvl, why, rules)


def level_of(policy: str = DEFAULT_POLICY):
    """La función de nivel para `ToolEngine(level_of=…)`."""
    def fn(action, task) -> str:
        return decide(action, task.mode, task.origin, policy, task.trusted).level
    return fn
