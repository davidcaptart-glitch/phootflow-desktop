"""Destinos que el WORKSPACE CONTEXT ENGINE puede recomendar, y cuáles abre esta licencia (sin Qt).

Tres familias, todas sacadas de lo que ya existe (nada se inventa aquí):
- **entornos** (`derechos.APP_ENVIRONMENTS`): Events, Studio, Edits, Graphics, Vector, Flow, Fashion, Render, Forms y Sculpt;
- **Specialized Workspaces** del registro (`workspaces.registry.catalog()`), con su estado real;
- **tipos de sesión de Events** (`session_setup.TYPES`, menos «Automático»).

Señales: cada destino declara las suyas donde vive. Un workspace, con sus `keywords` y `file_ext` del registro,
el tipo de sesión de su perfil por defecto (`tipo_sesion`) y, si quiere más, `extra["context"]` (dict con
keywords/scenes/exts/objects/weight). Un tipo de sesión, con `keywords`/`objects` y su `style` como escena de la
IA. Así, un workspace nuevo entra en las recomendaciones solo con registrarse: este módulo no cambia.

Disponibilidad (`discover`): lo decide siempre la licencia (`entitlements`) y, para los workspaces,
`registry.access`. Un workspace que todavía no se puede abrir (planificado o sin vista) no sale como disponible
ni como bloqueado: va en `planned`, y si su perfil apunta a un tipo de sesión de Events, ese tipo es su
**sustituto** (`stand_in`): «Events · Discoteca / noche» en lugar de NIGHTLIFE STUDIO (decisión del 15/12/2026).
"""
from __future__ import annotations

from dataclasses import dataclass, field

import derechos as D
from workspace_context.model import ENVIRONMENT, SESSION_TYPE, WORKSPACE, Availability, Signals, Target

# Extensiones de los documentos de cada entorno (las pruebas comprueban que coinciden con su módulo:
# session_file.EXT, vector_model.EXT, flow_model.EXT, fashion_doc.EXT; importarlos aquí cargaría de más)
ENV_EXTS = {"events": (".phootflow",), "vector": (".pfvector",), "flow": (".pfflow",), "fashion": (".pffashion",),
            "render": (".pfscene", ".glb", ".obj"), "forms": (".pfpart", ".pfweld", ".pfasm", ".pfform", ".step", ".stp", ".igs", ".iges", ".sldprt", ".prt", ".ipt", ".par", ".psm", ".x_t", ".x_b"),
            "sculpt": (".pfsculpt",)}

# (nombre, icono, frase, palabras): las mismas frases que la píldora de entornos del Shell
ENV_INFO = {
    "events": ("Events", "events", "Edición automática de sesiones completas",
               "sesion sesiones evento eventos fotos reportaje"),
    "studio": ("Studio", "studio", "Edición foto a foto, como Lightroom", "revelado raw lightroom"),
    "edits": ("Edits", "edits", "Retoque: piel, objetos, fondos", "retoque photoshop piel fondo montaje"),
    "graphics": ("Graphics", "graphics", "Diseño: posts, flyers, imprenta",
                 "diseno cartel flyer post invitacion tarjeta poster redes"),
    "vector": ("Vector", "vector", "Ilustración vectorial: pluma, nodos, capas, SVG",
               "vector vectorial logo ilustracion svg icono"),
    "flow": ("Flow", "flow", "Composición y producción: álbumes, revistas, presentaciones, moodboards e imprenta",
             "album revista libro catalogo presentacion moodboard maqueta"),
    "fashion": ("Fashion", "fashion", "Diseño de prendas: catálogo, patrones y visor 3D",
                "moda prenda prendas camiseta sudadera polo patron coleccion"),
    "render": ("Render", "render", "Imágenes realistas de objetos 3D: materiales, luz y escena", "render renders 3d"),
    "forms": ("Forms", "forms", "Piezas 3D con medidas exactas, para fabricar o imprimir en 3D", "pieza piezas cad solido mecanizado"),
    "sculpt": ("Sculpt", "sculpt", "Figuras 3D a partir de tus dibujos, con pinceles", "escultura esculpir figura figuras"),
}


def env_id(env: str) -> str:
    return "env:" + env


def session_id(key: str) -> str:
    return "events:" + key


def ws_id(wid: str) -> str:
    return "ws:" + wid


# ------------------------------------------------------------------ destinos
def environment_targets() -> list[Target]:
    out = []
    for env in D.APP_ENVIRONMENTS:
        name, icon, tip, kw = ENV_INFO.get(env, (env.capitalize(), env, "", ""))
        out.append(Target(env_id(env), ENVIRONMENT, name, icon, tip, open=env,
                          signals=Signals.build(kw, exts=ENV_EXTS.get(env, ()))))
    return out


def session_targets() -> list[Target]:
    import session_setup as SS
    out = []
    for t in SS.TYPES:
        if t.key == SS.AUTO:
            continue
        out.append(Target(session_id(t.key), SESSION_TYPE, f"Events · {t.label}", t.icon, t.text, open="events",
                          session_type=t.key,
                          signals=Signals.build(getattr(t, "keywords", ""), scenes=(t.style,),
                                                objects=getattr(t, "objects", ()))))
    return out


def _ws_session_type(ws) -> str:
    """El tipo de sesión de Events al que apunta el perfil por defecto del workspace («disco»), o ''."""
    from workspaces import registry as R
    try:
        st = R.profile(ws).get("tipo_sesion", "")
    except Exception:  # noqa: BLE001  (un esquema raro no debe tumbar el descubrimiento)
        st = ""
    return st if isinstance(st, str) and st != "auto" else ""


def workspace_signals(ws) -> Signals:
    """Señales de un workspace a partir de lo que ya declara en el registro (+ `extra["context"]`)."""
    import session_setup as SS
    sig = Signals.build(ws.keywords, exts=(ws.file_ext,) if ws.file_ext else ())
    st = SS.BY_KEY.get(_ws_session_type(ws))
    if st is not None:
        sig = sig.merged(Signals.build(st.keywords, scenes=(st.style,), objects=st.objects))
    ctx = (ws.extra or {}).get("context")
    if isinstance(ctx, dict):
        sig = sig.merged(Signals.build(ctx.get("keywords", ""), ctx.get("scenes", ()), ctx.get("exts", ()),
                                       ctx.get("objects", ()), ctx.get("weight", 1.0)))
    return sig


def workspace_targets() -> list[Target]:
    from workspaces import registry as R
    return [Target(ws_id(w.id), WORKSPACE, w.name, w.icon, w.description or w.tip, open=w.env, workspace=w.id,
                   category=w.category, signals=workspace_signals(w)) for w in R.catalog()]


def all_targets() -> list[Target]:
    """Todos los destinos conocidos, se puedan abrir o no (entornos, tipos de sesión y workspaces)."""
    return environment_targets() + session_targets() + workspace_targets()


def get(target_id: str) -> Target | None:
    return next((t for t in all_targets() if t.id == target_id), None)


# ------------------------------------------------------------------ disponibilidad
def _env_message(env: str) -> str:
    import entitlements as EN
    by = EN.offered_by(D.env_grant(env))
    msg = f"Tu licencia no incluye {env.upper()}."
    return msg + (f" Viene en {', '.join(by)}." if by else "")


def availability(t: Target, ent, ahora: float | None = None) -> Availability:
    """¿Puede esta licencia abrir `t`? Nunca lo decide el producto contratado, solo los derechos."""
    if t.kind == ENVIRONMENT:
        ok = ent.can_enter(t.open, ahora)
        return Availability(t, ok, "" if ok else _env_message(t.open), [] if ok else [D.env_grant(t.open)])
    if t.kind == SESSION_TYPE:
        ok = ent.can_enter("events", ahora)
        return Availability(t, ok, "" if ok else _env_message("events"), [] if ok else [D.EVENTS])
    from workspaces import registry as R
    ws = R.get(t.workspace)
    if ws is None:
        return Availability(t, False, f"{t.name} ya no está registrado.")
    st = _ws_session_type(ws)
    acc = R.access(ws, ent, ahora=ahora)
    return Availability(t, acc.ok, acc.message, list(acc.missing), status=ws.status,
                        stand_in=session_id(st) if st else "")


@dataclass
class Discovery:
    available: list = field(default_factory=list)   # Target que esta licencia abre ahora
    locked: list = field(default_factory=list)      # Availability: existen pero la licencia no los incluye
    planned: list = field(default_factory=list)     # Availability: workspaces que aún no se pueden abrir

    def ids(self) -> list[str]:
        return [t.id for t in self.available]

    def stand_in(self, target_id: str) -> Target | None:
        """El destino disponible que hace las veces de un workspace que no se puede abrir todavía."""
        a = next((a for a in self.planned + self.locked if a.target.id == target_id), None)
        if a is None or not a.stand_in:
            return None
        return next((t for t in self.available if t.id == a.stand_in), None)

    def to_dict(self) -> dict:
        return {"available": [t.to_dict() for t in self.available],
                "locked": [a.to_dict() for a in self.locked], "planned": [a.to_dict() for a in self.planned]}


def discover(ent, ahora: float | None = None) -> Discovery:
    """Reparte todos los destinos: los que se abren, los que la licencia no incluye y los que aún no existen.
    Un workspace que no es funcional va siempre a `planned`, nunca a `available`, tenga la licencia lo que tenga."""
    from workspaces import registry as R
    out = Discovery()
    for t in all_targets():
        a = availability(t, ent, ahora)
        if t.kind == WORKSPACE and not R.get(t.workspace).functional:
            a.ok = False
            out.planned.append(a)
        elif a.ok:
            out.available.append(t)
        else:
            out.locked.append(a)
    return out
