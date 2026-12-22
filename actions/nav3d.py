"""Las acciones comunes de los módulos 3D: una sola lista (hoja «Comunes 3D» del lienzo) que cada módulo registra con su
nombre: `render.nav.orbit`, `forms.nav.orbit`… Las teclas son las mismas en todos.

    actions("render")             # para `register_all` en actions/render.py
    handlers("render", viewer, …) # en render3d.nav: qué hace cada una con el visor común
"""
from actions.registry import Action

VIEW, EDIT = {"effect": "view"}, {"effect": "view", "kind": "tool"}
# (id sin el módulo, nombre, teclas, palabras clave, resto)
COMMON = (
    ("nav.orbit", "Vista: orbitar", ("O",), "girar rodear alrededor modelo", EDIT),
    ("nav.pan", "Vista: desplazar", ("H",), "mano mover encuadre", EDIT),
    ("nav.zoom", "Vista: acercar o alejar", ("Z",), "lupa ampliar rueda", EDIT),
    ("nav.fit", "Vista: encajar todo", ("Ctrl+0",), "centrar ver entero", VIEW),
    ("views.persp", "Vista: 3D", ("0",), "perspectiva", VIEW),
    ("views.top", "Vista: planta", ("7",), "arriba cenital", VIEW),
    ("views.front", "Vista: alzado", ("1",), "frente", VIEW),
    ("views.side", "Vista: perfil derecho", ("3",), "lado lateral derecha", VIEW),
    ("views.grid4", "Vista: cuatro vistas o solo 3D", ("Alt+4",), "planta alzado perfil rhino", VIEW),
    ("edit.select", "Elegir", ("V",), "seleccionar puntero", EDIT),
    ("edit.move", "Mover", ("M",), "desplazar flechas medida", EDIT),
    ("edit.rotate", "Girar", ("Q",), "rotar grados", EDIT),
    ("edit.scale", "Escalar", ("S",), "tamaño factor", EDIT),
    ("measure.tape", "Medir", ("T",), "distancia cinta metrica mm", EDIT),
    ("view.grid", "Vista: cuadrícula", ("Ctrl+'",), "suelo rejilla", VIEW),
    ("view.magnet", "Vista: imán", ("Ctrl+U",), "ajustar pegar guias", VIEW),
    ("view.isolate", "Vista: ver solo lo elegido", ("Alt+H",), "aislar ocultar ojo", VIEW),
)


def actions(env: str) -> list[Action]:
    return [Action(f"{env}.{aid}", env, name, keys=keys, keywords=words, **kw) for aid, name, keys, words, kw in COMMON]
