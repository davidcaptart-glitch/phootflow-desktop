"""Las acciones comunes de los módulos 3D: una sola lista (hoja «Comunes 3D» del lienzo) que cada módulo registra con su
nombre: `render.nav.orbit`, `forms.nav.orbit`… Las teclas son las mismas en todos, y las de SolidWorks (D-403, D-404): flechas, Z, F, Ctrl+1…8 y la barra
espaciadora. Todas se cambian en el editor de atajos, así que valen para los decks. `CANVAS` = las que solo valen con el lienzo delante (`render3d.nav.install`).

    actions("render")             # para `register_all` en actions/render.py
    handlers("render", viewer, …) # en render3d.nav: qué hace cada una con el visor común
"""
from actions.registry import Action

VIEW, EDIT = {"effect": "view"}, {"effect": "view", "kind": "tool"}
# (id sin el módulo, nombre, teclas, palabras clave, resto)
COMMON = (
    ("nav.orbit", "Vista: orbitar", ("O",), "girar rodear alrededor modelo", EDIT),
    ("nav.pan", "Vista: desplazar", ("H",), "mano mover encuadre", EDIT),
    ("nav.zoom", "Vista: acercar o alejar arrastrando", (), "lupa ampliar rueda", EDIT),
    ("nav.fit", "Vista: encajar todo", ("F", "Ctrl+0"), "centrar ver entero", VIEW),
    ("views.persp", "Vista: 3D", ("0",), "perspectiva", VIEW),
    ("views.top", "Vista: planta", ("7", "Ctrl+5"), "arriba cenital", VIEW),
    ("views.front", "Vista: alzado", ("1", "Ctrl+1"), "frente", VIEW),
    ("views.side", "Vista: perfil derecho", ("3", "Ctrl+4"), "lado lateral derecha", VIEW),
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

KEY = {"effect": "view", "repeat": True}
HOST = {"effect": "view", "via": "host", "repeat": True}
SOLID = (
    ("nav.zoom_out", "Vista: alejar", ("Z",), "zoom menos reducir", KEY),
    ("nav.zoom_in", "Vista: acercar", ("Shift+Z",), "zoom mas ampliar", KEY),
    ("views.back", "Vista: alzado posterior", ("Ctrl+2",), "detras trasera", VIEW),
    ("views.left", "Vista: perfil izquierdo", ("Ctrl+3",), "lado lateral izquierda", VIEW),
    ("views.bottom", "Vista: planta inferior", ("Ctrl+6",), "abajo debajo inferior", VIEW),
    ("views.iso", "Vista: isométrica", ("Ctrl+7",), "esquina tres cuartos", VIEW),
    ("views.normal", "Vista: de frente a la cara", ("Ctrl+8",), "normal a perpendicular plano croquis", VIEW),
    ("views.menu", "Vista: elegir una vista", ("Space",), "orientacion menu selector", {"effect": "view", "via": "host"}),
    ("nav.left", "Vista: girar a la izquierda", ("Left",), "rotar flecha", HOST),
    ("nav.right", "Vista: girar a la derecha", ("Right",), "rotar flecha", HOST),
    ("nav.up", "Vista: girar hacia arriba", ("Up",), "rotar flecha mirar debajo", HOST),
    ("nav.down", "Vista: girar hacia abajo", ("Down",), "rotar flecha mirar encima", HOST),
    ("nav.left90", "Vista: girar 90° a la izquierda", ("Shift+Left",), "rotar cuarto vuelta", HOST),
    ("nav.right90", "Vista: girar 90° a la derecha", ("Shift+Right",), "rotar cuarto vuelta", HOST),
    ("nav.up90", "Vista: girar 90° hacia arriba", ("Shift+Up",), "rotar cuarto vuelta", HOST),
    ("nav.down90", "Vista: girar 90° hacia abajo", ("Shift+Down",), "rotar cuarto vuelta", HOST),
    ("nav.pan_left", "Vista: mover a la izquierda", ("Ctrl+Left",), "desplazar flecha", HOST),
    ("nav.pan_right", "Vista: mover a la derecha", ("Ctrl+Right",), "desplazar flecha", HOST),
    ("nav.pan_up", "Vista: mover hacia arriba", ("Ctrl+Up",), "desplazar flecha", HOST),
    ("nav.pan_down", "Vista: mover hacia abajo", ("Ctrl+Down",), "desplazar flecha", HOST),
    ("nav.roll_left", "Vista: ladear a la izquierda", ("Alt+Left",), "inclinar horizonte", HOST),
    ("nav.roll_right", "Vista: ladear a la derecha", ("Alt+Right",), "inclinar horizonte", HOST),
)
COMMON += SOLID
SOLID_IDS = tuple(a[0] for a in SOLID)
CANVAS = tuple(a[0] for a in SOLID if a[4].get("via") == "host")
# acción → vista (`render3d.views.VIEWS`), en el orden de SolidWorks; «normal» = de frente a la cara
VIEW_OF = {"views.front": "front", "views.back": "back", "views.left": "left", "views.side": "right", "views.top": "top", "views.bottom": "bottom",
           "views.iso": "iso", "views.persp": "persp", "views.normal": "normal"}


def by_id(aid: str) -> tuple:
    return next(a for a in COMMON if a[0] == aid)


def actions(env: str) -> list[Action]:
    return [Action(f"{env}.{aid}", env, name, keys=keys, keywords=words, **kw) for aid, name, keys, words, kw in COMMON]
