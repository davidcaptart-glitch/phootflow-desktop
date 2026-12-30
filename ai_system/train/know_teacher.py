"""Ejemplos de «conocer» PhootFlow (D-550): qué módulo o espacio toca, cómo se sigue, qué no hace y lo que aún no existe.

El modelo no se aprende las fichas de memoria: consulta `phootflow_modules` y contesta solo con lo que devuelve. La
herramienta es `lookup` (aquí mismo, sin IA): la elección de módulo de siempre (`module_cards.route`), las fichas
(`assets/modulos`), `elegir.json` (los que se confunden y lo que PhootFlow no hace) y el catálogo de espacios
(`workspaces.registry`). Lo planificado se dice que llegará, con lo que se puede usar mientras: nunca como hecho. Teclas
y botones no van aquí: eso es `phootflow_help` (`help_teacher`).

Las preguntas salen de los ejemplos de cada ficha y de plantillas; el juego apartado lo elige la huella de la
pregunta base (nunca se cruza con lo de aprender). Las peticiones de la batería de elegir módulo
(`tests/data/elegir_modulo.json`) no se usan.
"""
from __future__ import annotations

import hashlib
import functools
import json
import os
import random
import re

from ai_system.train import requests as RQ

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

TOOL = {"type": "function", "function": {
    "name": "phootflow_modules",
    "description": "Qué parte de PhootFlow toca para lo que se quiere hacer (módulos y espacios), con qué se sigue, qué no "
                   "hace PhootFlow y lo que aún no está. Contesta solo con lo que devuelve.",
    "parameters": {"type": "object", "properties": {
        "query": {"type": "string", "description": "Lo que se quiere hacer, o el nombre de un módulo o espacio"},
        "about": {"type": "string", "enum": ["where", "space", "next", "compare"],
                  "description": "where = en qué módulo se hace; space = qué espacio hay para un oficio; next = con qué se "
                                 "sigue; compare = en qué se diferencian dos"}},
        "required": ["query"]}}}

SYSTEM = ("Eres la IA de PhootFlow, un programa de escritorio de fotografía y diseño con varios módulos y espacios. "
          "Cuando te pregunten qué parte usar, cómo seguir o si PhootFlow hace algo, consulta phootflow_modules y "
          "contesta solo con lo que devuelve, en frases cortas y sin jerga. Si algo está previsto pero aún no se puede "
          "usar, dilo así y di qué usar mientras: nunca lo ofrezcas como hecho. Las teclas y los botones no los sabes "
          "de memoria: para eso está phootflow_help.")


def held(key: str, part: float = 0.15) -> bool:
    return int(hashlib.sha256(key.encode("utf-8")).hexdigest()[:8], 16) / 0xFFFFFFFF < part


def _elegir() -> dict:
    with open(os.path.join(HERE, "assets", "modulos", "elegir.json"), encoding="utf-8") as f:
        return json.load(f)


def _spaces() -> list[dict]:
    from workspaces import registry as R
    R.load_builtin()
    return [R.describe(w) for w in R.catalog()]


def _name(mod: str) -> str:
    import module_cards as MC
    c = MC.cards().get(mod)
    return c["name"] if c else mod


# Palabras que salen en muchos espacios y no dicen cuál (un «fotos» no es CELEBRATION).
GENERIC = set("de del la las el los y o en con para por un una sus su sobre fotos foto fotografia sesion sesiones evento "
              "eventos proyecto diseno disenos imagen imagenes studio edits events graphics vector flow".split())


def _space_name(target: str) -> str:
    from workspaces import registry as R
    R.load_builtin()
    w = R.get(target)
    return w.name if w else target


def _fit(card: dict, query: str) -> str:
    """La frase de la ficha que más contesta a lo pedido (cuándo, si vienes de…, qué sale): no la de siempre."""
    import module_cards as MC
    want = {w[:6] for w in MC.fold(query).split() if len(w) > 3} - GENERIC
    cands = list(card.get("use_when", [])) + [f"Si vienes de {x['program']}: {x['text']}" for x in card.get("coming_from", [])] + \
        [f"Sale {o[0].lower() + o[1:]}" for o in card.get("outputs", [])]
    best, got = "", 0
    for c in cands:
        n = len(want & {w[:6] for w in MC.fold(c).split()})
        if n > got:
            best, got = c, n
    return best


# Palabras de cada oficio que el catálogo no trae (para encontrar el espacio; solo del profesor).
SPACE_WORDS = {"automotive": "coche coches concesionario", "brand": "identidad imagen marca colores letras",
               "food": "platos plato tartas pasteleria restaurante comida", "footwear": "botas zapatos calzado zapatillas sandalias",
               "interior-design": "decorar dormitorio salon cocina muebles reforma", "tattoo": "tatuo tatuar tatuaje stencil piel"}
# Qué se puede hacer con lo que hay mientras el espacio no se abre, y qué añade el espacio (escrito a mano, solo lo que
# existe hoy). La lista va de lo más útil a lo menos; con una licencia se dice solo lo que está abierto (D-550).
SPACE_HELP = {
    "accessory": {"with": [("vector", "dibujar el diseño y los estampados"), ("graphics", "presentarlo en una lámina")]},
    "automotive": {"with": [("studio", "revelar las fotos de los coches con la misma luz y color"),
                            ("edits", "cambiar el color del coche o quitar reflejos por capas")],
                   "adds": "lo pensado para coches"},
    "brand": {"with": [("vector", "dibujar el logo"), ("graphics", "hacer la papelería con los colores y letras de la marca")],
              "adds": "hacer el manual de marca, comprobar que todo sigue la marca y abrir el portal para el cliente"},
    "celebration": {"with": [("events", "editar y entregar las fotos"), ("flow", "maquetar el álbum")],
                    "adds": "ordenar las fotos por momentos del día, llevar las fotos de grupo y entregarlas a los novios"},
    "dtf": {"with": [("vector", "dejar el diseño en vectores"), ("graphics", "sacarlo en PNG con transparencia")],
            "adds": "preparar la tinta blanca y llenar la plancha de film"},
    "engraving": {"with": [("vector", "dibujar el diseño en vectores y sacar un SVG")],
                  "adds": "poner la pieza a su medida, tramar la foto y probar la potencia en el material"},
    "food": {"with": [("studio", "dar luz y color a cada plato"), ("edits", "quitar migas o manchas por capas")],
             "adds": "lo pensado para platos"},
    "footwear": {"with": [("vector", "dibujar el diseño de la zapatilla"), ("graphics", "presentarlo en una lámina")]},
    "illustration": {"with": [("vector", "dibujar el personaje con pinceles y capas")],
                     "adds": "la hoja del personaje con sus poses"},
    "print3d": {"with": [("forms", "diseñar la pieza y guardarla en STL o 3MF")],
                "adds": "ver qué puede fallar al imprimir y preparar la postura, los soportes y la bandeja"},
    "interior-design": {"with": [("forms", "modelar los muebles con sus medidas"),
                                 ("render", "sacar una imagen realista de cómo quedaría")]},
    "jewelry": {"with": [("forms", "modelar la pieza con sus medidas"), ("render", "verla en metal con una imagen realista")],
                "adds": "la talla, el engaste, las piedras y las fichas del taller y del cliente"},
    "live": {"with": [("events", "editar la sesión entera al terminar")],
             "adds": "revelar cada foto según llega y enseñarla en una pantalla del evento"},
    "nightlife": {"with": [("events", "editar la noche entera"), ("studio", "dar grano, flash y aspecto de película")],
                  "adds": "los looks de noche y una entrega para cada artista"},
    "portrait": {"with": [("studio", "revelar los retratos"), ("edits", "retocar la piel")],
                 "adds": "planificar la sesión, elegir con ayuda y retocar por niveles"},
    "product": {"with": [("edits", "quitar el fondo de cada foto"), ("studio", "igualar la luz y el color")],
                "adds": "recortar en lote, poner escenas y sacar la medida de cada tienda"},
    "real-estate": {"with": [("studio", "recuperar las altas luces, juntar las fotos horquilladas en un HDR y poner rectas las paredes")],
                    "adds": "traer la vista de la ventana de otra toma, cambiar el cielo y hacer la ficha de la propiedad"},
    "signage": {"with": [("flow", "preparar la lona o el vinilo a su medida real"), ("graphics", "hacer el diseño")],
                "adds": "la plantilla del vehículo cara a cara"},
    "sports": {"with": [("events", "editar las fotos del partido")],
               "adds": "saber de quién es cada foto y juntar las de cada jugador"},
    "tattoo": {"with": [("vector", "dibujar el tatuaje en líneas limpias")],
               "adds": "probarlo en la piel y sacar el stencil"},
}
# Si el módulo que toca está cerrado, lo que se acerca con otro (solo lo que existe).
MODULE_HELP = {
    "studio": [("edits", "ajustar la luz y el color con capas de ajuste")],
    "edits": [("studio", "la luz, el color y el recorte, pero sin capas ni montajes")],
    "events": [("studio", "revelar las fotos una a una")],
    "vector": [("graphics", "hacer formas y textos, o vectorizar una imagen")],
    "graphics": [("flow", "componer la página y sacar el PDF de imprenta")],
    "flow": [("graphics", "hacer diseños de varias páginas y sacar el PDF de imprenta")],
    "fashion": [("graphics", "diseñar el estampado")],
    "forms": [("sculpt", "una forma libre, sin medidas exactas")],
    "sculpt": [("forms", "una pieza con medidas")],
}
# Cómo se hace cada ejemplo de las fichas, dicho como se le explica a alguien (no la frase de la ficha).
HOW = {
    "Quiero encontrar las fotos de la boda de Laura y Marcos.": "Busca el nombre: Library junta las fotos de cada módulo y las ordena por cliente y proyecto.",
    "Quiero ver todo lo que he hecho para el club.": "Elige el club como entidad: salen sus sesiones, diseños y documentos juntos, de todos los módulos.",
    "Quiero saber dónde he usado este logo.": "Elige el logo: su ficha dice en qué diseños y documentos se usa.",
    "Quiero buscar fotos en las que salga una tarta.": "Escribe «tarta» en el buscador: busca también por lo que sale en las fotos, y nada sale de tu equipo.",
    "Quiero editar las 800 fotos de la boda del sábado con el mismo estilo.": "Abre la carpeta y elige el tipo de sesión: analiza todas y las revela con el mismo estilo, sin que tengas que tocarlas una a una.",
    "Quiero quitar las fotos borrosas y las de ojos cerrados de la comunión.": "Al analizar la carpeta las marca como descartadas; las revisas y se apartan a «Descartadas» sin borrarlas.",
    "Quiero entregar la sesión al cliente en color y en blanco y negro con un enlace de Drive.": "Al exportar sale la entrega en color y en blanco y negro, y la sube a Drive con un enlace para el cliente.",
    "Quiero que las fotos del partido salgan recortadas para Instagram y en horizontal.": "Elige los formatos de Instagram y horizontal: recorta cada foto con el jugador y la pelota dentro.",
    "Quiero guardar un ZIP con los RAW de las fotos aprobadas.": "Al exportar, marca el ZIP de originales: guarda los RAW de las que has aprobado.",
    "Quiero revelar este RAW que salió muy oscuro.": "Abre el RAW y sube la exposición y las sombras: el revelado trabaja sobre el RAW, sin estropear la foto.",
    "Quiero enderezar el edificio y que las paredes salgan rectas.": "En Geometría, pulsa «Verticales»: endereza la foto y pone las paredes rectas.",
    "Quiero juntar estas tres fotos en un HDR.": "Elige las tres en la tira y «Combinar en HDR»: sale una foto nueva junto a las originales.",
    "Quiero desenfocar el fondo del retrato.": "En Detalle, «Desenfocar fondo»: encuentra a la persona y desenfoca lo de detrás.",
    "Quiero dejar la foto en blanco y negro con el vestido en color.": "Con «Color» eliges el tono del vestido con el cuentagotas, y el resto pasa a blanco y negro.",
    "Quiero usar mis presets de Lightroom.": "Importa los .xmp o .lrtemplate desde los presets: trae lo que tiene equivalente y dice lo que no.",
    "Quiero hacer un fotomontaje con dos fotos.": "Arrastra la segunda foto encima: queda en su propia capa, que mueves, escalas y enmascaras.",
    "Quiero recortar a la novia y ponerla sobre otro fondo.": "Selecciona a la persona con la IA y pon el fondo nuevo en una capa debajo.",
    "Quiero pintar unas luces sobre la foto en una capa aparte.": "Crea una capa de pintura y pinta con el pincel: las luces quedan en esa capa, sin tocar la foto.",
    "Quiero borrar a la persona que sale detrás.": "Con «Quitar con un clic» la eliges y la quita en una capa nueva, que puedes deshacer.",
    "Quiero mezclar dos fotos en una doble exposición.": "Pon las dos fotos en capas y usa «Doble exposición»: mezcla una dentro de la otra.",
    "Quiero quitar los granos y las ojeras de la novia.": "Usa «Quitar imperfecciones» y el retoque de retrato: van en capas aparte que puedes bajar.",
    "Quiero hacer las invitaciones de la comunión.": "Empieza desde una plantilla de comunión y cambia los textos y la foto.",
    "Quiero un post para Instagram con la foto del partido.": "Elige el tamaño de Instagram y pon la foto: el diseño sale ya a su medida.",
    "Quiero un cartel para el concierto del viernes.": "Elige el tamaño del cartel, pon la foto y los datos, y sácalo en PDF para imprenta.",
    "Quiero tarjetas de visita con mi logo.": "Empieza con la tarjeta de visita, coloca el logo y sácala en PDF con sangrado para la imprenta.",
    "Quiero un carrusel con las mejores fotos de la boda.": "Con «Diseñar con las fotos de la sesión» propone el carrusel con las mejores; luego lo cambias.",
    "Quiero animar el diseño y sacarlo en vídeo.": "Pon una animación de entrada a cada elemento y exporta en MP4 o GIF.",
    "Quiero diseñar el logo de mi estudio.": "Dibuja con formas, la pluma y el texto: todo son trazos, así que se amplía sin perder nitidez.",
    "Quiero pasar a vector este logo que tengo en JPG.": "Con «Convertir en vector» eliges el perfil de logo y queda en trazos que puedes editar.",
    "Quiero dibujar un mandala con simetría.": "Activa la simetría radial en la capa: lo que dibujas se repite alrededor del centro.",
    "Quiero un archivo SVG para cortar en vinilo.": "Dibuja o vectoriza el diseño y expórtalo en SVG o DXF para la máquina de corte.",
    "Quiero ilustrar un personaje con la tableta.": "Usa el pincel vectorial: lee la presión de la tableta y cada trazo queda editable.",
    "Quiero ver mi logo en una sudadera negra.": "Elige la sudadera, ponla en negro y coloca el logo: lo ves en 3D sobre la prenda.",
    "Quiero las camisetas del equipo con nombre y dorsal.": "Usa «Equipación»: pone el nombre en arco y el número en la espalda.",
    "Quiero la ficha técnica para el taller de serigrafía.": "Saca la «Ficha técnica» con la técnica de serigrafía: lleva las medidas y cada zona acotada.",
    "Quiero probar la misma camiseta en tres colores.": "Guarda cada color como una combinación y cambia entre ellas para compararlas.",
    "Quiero maquetar el álbum de la boda.": "Crea el álbum y usa «Maquetar con fotos»: reparte las fotos por capítulos y páginas.",
    "Quiero un catálogo de productos a partir de un Excel.": "Usa «Combinar datos» con el Excel: crea una página por producto con sus campos.",
    "Quiero preparar una lona de 3×1 para la feria.": "Crea la lona a su medida real; con la distancia de lectura avisa si la foto o las letras no llegan.",
    "Quiero rotular el escaparate de la tienda.": "Crea el vinilo a la medida del escaparate; si va por dentro del cristal, sale en espejo.",
    "Quiero revisar el PDF antes de mandarlo a imprenta.": "La comprobación de imprenta dice lo que falla: fotos con poca resolución, textos que se salen, sangrado.",
    "Quiero que los novios vean el álbum y comenten las páginas.": "Comparte una revisión por Drive: los novios comentan cada página y ves sus comentarios.",
    "Quiero diseñar una carcasa para imprimir en 3D.": "Dibuja el contorno, empújalo a su altura con sus medidas; luego la guardas en STL o 3MF.",
    "Quiero modelar un mueble con sus medidas.": "Dibuja cada pieza en una cara y empújala a su medida: el mueble queda con sus cotas exactas.",
    "Quiero sacar un STL de una pieza.": "Guárdala para otros programas y elige STL: se vuelve a leer para comprobarlo.",
    "Quiero pasar mi personaje a 3D.": "Trae el dibujo del personaje y sale una figura con volumen, que esculpes a mano.",
    "Quiero esculpir una figura.": "Empieza con una forma y esculpe con los pinceles, como si fuera barro.",
    "Quiero esculpir este logo en 3D.": "Trae el logo y dale volumen; luego lo esculpes a mano.",
    "Quiero crear una figura 3D desde una imagen.": "Trae la imagen y sale una figura con volumen, que luego esculpes.",
    "Quiero un render realista de este modelo.": "Trae el modelo, elige la luz y los materiales, y saca la imagen.",
    "Quiero ver la pieza con acabado de madera.": "Arrastra el material de madera a la pieza y saca la imagen.",
    "Quiero una imagen del producto en una escena.": "Trae el modelo del producto, ponlo en una escena con luz y saca una imagen realista.",
    "Quiero un giro de 360 grados de este anillo.": "Trae el modelo del anillo y saca un giro de 360° en fotos o en vídeo.",
}
# Más preguntas de «dónde se hace», escritas a mano como las haría alguien, con cómo se hace (solo lo que existe).
WHERE_ASK = {
    "library": [("dónde tengo guardado el cartel que hice para la feria", "Busca «feria» en Library: salen los diseños, fotos y documentos de todos los módulos que lo nombran."),
                ("quiero ver juntas todas las cosas de un cliente", "Elige al cliente en Library: salen sus sesiones, diseños y documentos, de todos los módulos.")],
    "events": [("tengo 1500 fotos de una boda y quiero editarlas todas igual", "Abre la carpeta en Events y elige el tipo de sesión: las analiza todas y las revela con el mismo estilo."),
               ("quiero separar las fotos malas de la sesión sin borrarlas", "Al analizar, Events marca las borrosas y las de ojos cerrados; al exportar se apartan a «Descartadas», nunca se borran.")],
    "studio": [("esta foto salió con la luz muy amarilla, ¿cómo la arreglo?", "En Studio baja la temperatura del balance de blancos, o usa el cuentagotas sobre algo que debería ser gris."),
               ("quiero revelar un RAW y que quede bien de color", "Ábrelo en Studio: exposición, balance de blancos y color, sin estropear el RAW.")],
    "edits": [("quiero quitar un cable que sale en el cielo", "En Edits, con el corrector pasas por encima del cable y lo rellena con lo de alrededor, en una capa aparte."),
              ("quiero poner un texto encima de la foto con sombra", "En Edits añade una capa de texto y ponle el efecto de sombra.")],
    "graphics": [("tengo que hacer el menú de un restaurante para imprimir", "Empieza en Graphics desde una plantilla o un tamaño de carta, pon los platos y sácalo en PDF de imprenta."),
                 ("quiero una portada para un vídeo de YouTube", "En Graphics elige el tamaño de miniatura de YouTube, pon la foto y el título, y exporta en JPG o PNG.")],
    "vector": [("necesito un icono que se vea bien en grande y en pequeño", "Dibújalo en Vector: son trazos, así que se amplía sin perder nitidez; luego lo exportas en SVG o PNG."),
               ("quiero dibujar un escudo con formas y letras", "En Vector, con las formas, la pluma y el texto; con el Buscatrazos unes o recortas unas formas con otras.")],
    "fashion": [("quiero ver cómo queda un estampado en una camiseta antes de mandarla a hacer", "Elige la camiseta en Fashion y coloca el estampado: lo ves en 3D sobre la prenda."),
                ("quiero probar mi diseño en una sudadera con capucha", "En Fashion elige la sudadera con capucha y pon el diseño encima: la ves caer en 3D.")],
    "flow": [("quiero hacer una revista de varias páginas con texto e imágenes", "En Flow crea un documento de páginas, con marcos de texto enlazados y las fotos."),
             ("quiero un roll-up para un stand", "En Flow, en Cartelería, elige el roll-up a su medida real; la comprobación de imprenta avisa de lo que falla.")],
    "forms": [("quiero hacer un soporte para el móvil con medidas exactas", "En Forms dibuja el perfil con sus medidas y empújalo al grosor; luego lo guardas en STL para imprimirlo."),
              ("necesito una pieza que encaje con otra que ya tengo", "En Forms dibújala con las medidas de la otra y comprueba las cotas; el árbol guarda cada operación.")],
    "sculpt": [("quiero modelar la cabeza de un personaje como si fuera plastilina", "En Sculpt empiezas con una forma y la esculpes con los pinceles, como barro."),
               ("quiero hacer una figurita de mi mascota en 3D", "En Sculpt esculpes la figura con los pinceles, a mano.")],
    "render": [("quiero una foto realista de un producto que solo tengo en 3D", "Trae el modelo a Render, elige la luz y el material, y saca la imagen."),
               ("quiero ver la pieza de metal con buena luz para enseñarla", "En Render pon el material de metal, elige la luz y saca la imagen.")],
}
for _m, _rows in WHERE_ASK.items():
    for _q, _h in _rows:
        HOW[_q] = _h
# Lo que sigue y no es un módulo (los espacios no van en las fichas).
NEXT_EXTRA = {"forms": [("ws:print3d", "Preparar la pieza para tu impresora: postura, soportes y bandeja."),
                        ("", "Guardarla en STL, 3MF o STEP para otro programa o un taller.")]}


def _help_rows(rows: list, ent) -> list[dict]:
    out = []
    for m, what in rows:
        if ent is None or access(m, ent)["open"]:
            out.append({"name": _name(m), "what": what})
    return out


def _how(query: str) -> str:
    import module_cards as MC
    q = MC.fold(query).strip(" .!?¿¡")
    for k, v in HOW.items():
        if MC.fold(k).strip(" .!?¿¡") == q:
            return v
    return ""


def lookup(query: str, about: str = "where") -> dict:
    """Lo que devuelve la herramienta. Solo datos de las fuentes; nada de teclas ni botones."""
    import module_cards as MC
    cards = MC.cards()
    q = MC.fold(query)
    def stems(t: str) -> set:
        return {w[:-2] if w.endswith("es") and len(w) > 5 else w[:-1] if w.endswith("s") and len(w) > 4 else w
                for w in t.replace(",", " ").split()} - GENERIC
    r0 = MC.route(query)
    if about == "space":                                       # qué espacio hay para un oficio: por su nombre o sus palabras
        want = stems(q)
        best, hits = None, 0
        for s in _spaces():
            kw = stems(MC.fold((s.get("keywords") or "") + " " + SPACE_WORDS.get(s["id"], "")))
            h = 9 if MC.fold(s["name"]) in q else 2 * len(want & kw) + 0.5 * len(want & (stems(MC.fold(s["description"])) - kw))
            if h > hits:
                best, hits = s, h
        if best is None:
            return {"kind": "none", "text": "No hay ningún espacio para eso en PhootFlow."}
        s = best
        if True:
            st = s["state"]
            r = {"kind": "space", "target": "ws:" + s["id"], "name": s["name"], "does": _space_topic(s),
                 "works_on": [_name(m) for m in s.get("requires") or []]}
            if SPACE_HELP.get(s["id"], {}).get("adds"):
                r["adds"] = SPACE_HELP[s["id"]]["adds"]
            if not st.get("functional"):
                r.update(kind="planned", text=f"{s['name']} está previsto, pero todavía no se puede usar.")
                r.pop("works_on", None)
            elif not st.get("available"):
                r["note"] = "Está en preparación: aún no se abre con todas las licencias."
            return r
    if about in ("next", "compare"):
        named = [m for m, c in cards.items() if MC.fold(c["name"]) in q.split() or m in q.split()]
        if about == "compare" and len(named) >= 2:
            for c in _elegir().get("confusions", []):
                if set(c["pair"]) == set(named[:2]):
                    return {"kind": "compare", "pair": [_name(m) for m in c["pair"]], "rule": c["rule"]}
        if about == "next" and named:
            c = cards[named[0]]
            nxt = [{"name": _name(n["module"]), "why": n["why"]} for n in c.get("next", [])]
            for t, why in NEXT_EXTRA.get(named[0], []):
                nxt.append({"name": _space_name(t) if t else "Exportar", "why": why, **({"target": t} if t else {})})
            return {"kind": "next", "name": c["name"], "next": nxt}
    for c in COMING:                                           # hecho en parte y apagado: llegará
        if any(w in q for w in c["words"]):
            return {"kind": "coming", "name": c["name"], "does": c["does"], **({"meanwhile": c["meanwhile"]} if c["meanwhile"] else {})}
    no = MC.out_of_scope(query)
    if no:
        for o in _elegir()["out_of_scope"]:
            if o["message"] == no:
                inst = o.get("instead") or {}
                return {"kind": "out", "text": no, **({"instead": {"name": _name(inst["module"]), "why": inst["why"]}} if inst else {})}
        return {"kind": "out", "text": no}
    r = r0
    if r.kind == "module" and r.module in cards:
        c = cards[r.module]
        how = _how(query)
        return {"kind": "module", "target": r.module, "name": c["name"], "does": c["tagline"],
                **({"how": how} if how else {"fit": _fit(c, query)})}
    if r.kind == "plan":
        return {"kind": "plan", "steps": [{"name": _name(s.module), "why": s.why} for s in r.steps]}
    if r.kind == "ask":
        return {"kind": "ask", "question": r.question, "options": [o.label for o in r.options]}
    if r.kind in ("soon", "locked", "out") and r.message:
        return {"kind": r.kind, "text": r.message}
    return {"kind": "none", "text": "No sé qué parte de PhootFlow toca para eso."}


def _and(xs: list) -> str:
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " y " + xs[-1]


# ------------------------------------------------------------------ la licencia (D-550: «si no tiene acceso, que lo diga»)
# Lo decide el programa (`workspaces.gate`), nunca el modelo: la herramienta devuelve si está abierto y en qué producto
# está (el nombre del catálogo, sin precios); el encargo llega con la lista de lo abierto.
LICENSES = {"photo": ["PF-PHO"], "design": ["PF-DES"], "creative": ["PF-CRV"], "fashion": ["PF-FSH"],
            "photo+design": ["PF-PHO", "PF-DES"], "design+dtf": ["PF-DES", "WS-DTF"], "complete": ["PF-ALL"]}


def ent_of(products: list) -> object:
    import derechos as D
    import entitlements as EN
    cat = D.catalog_v1()
    grants = {}
    for p in products:
        comp = D.current_composition(cat, p)
        for code in comp.get("derechos", comp) if isinstance(comp, dict) else comp:
            grants[code] = None
    return EN.Entitlements(grants)


def access(target: str, ent) -> dict:
    from workspaces import gate as WG
    acc = WG.target_access(target, ent)
    return {"open": True} if acc.ok else {"open": False, "needs": WG.offer_for(target, ent)}      # entornos, no productos


def WG_offer(target: str, ent=None) -> str:
    from workspaces import gate as WG
    return WG.offer_for(target, ent)


def open_list(ent) -> list[str]:
    """Lo que el programa dice que está abierto: lo mismo que lleva el encargo (`entry.open_note`)."""
    from workspaces import gate as WG
    return WG.open_names(ent)


def lookup_for(query: str, about: str, ent) -> dict:
    """`lookup` con lo que la licencia abre (lo que de verdad devolvería la herramienta dentro de PhootFlow)."""
    r = lookup(query, about)
    if ent is not None and r.get("target") and r["kind"] in ("module", "space"):
        r.update(access(r["target"], ent))
    sid = (r.get("target") or "")[3:]
    if ent is not None and r["kind"] == "planned":
        r["licence"] = True                                          # lo de «mientras» es de lo que tiene abierto
    if r["kind"] == "planned" or (r["kind"] == "space" and r.get("open") is False):
        rows = _help_rows(SPACE_HELP.get(sid, {}).get("with", []), ent)
        if rows:
            r["with_what_you_have"] = rows
    if r["kind"] == "module" and r.get("open") is False:
        rows = _help_rows(MODULE_HELP.get(r["target"], []), ent)
        if rows:
            r["with_what_you_have"] = rows
    if ent is not None and r["kind"] == "next":                       # lo que sigue, también con la licencia
        import module_cards as MC
        ids = {c["name"]: m for m, c in MC.cards().items() if c.get("kind") == "module"}      # Library es de todos
        for n in r["next"]:
            t = n.get("target") or ids.get(n["name"])
            if t and not access(t, ent)["open"]:
                n.update(open=False, needs=WG_offer(t, ent))
    return r


def reply(r: dict, about: str = "where") -> str:
    """Lo que se dice con lo devuelto, y nada más."""
    k = r["kind"]
    if r.get("open") is False:
        rows = r.get("with_what_you_have") or []
        if rows:
            out = "Con lo que tienes: " + "; ".join(f"en {x['name']} puedes {x['what']}" for x in rows) + "."
            more = r.get("adds") or "hacerlo del todo"
            return out + f" Para {more} hace falta {r['name']}, que no está en lo que tienes abierto ({r['needs']})."
        return (f"Eso va en {r['name']}, que no está en lo que tienes abierto ({r['needs']}). Con lo que tienes abierto "
                "no hay otra forma de hacerlo.")
    if k == "module":
        how = r.get("how") or r.get("fit") or r["does"]
        for lead in (f"En {r['name']}, ", f"En {r['name']} "):            # «Eso se hace en Forms. En Forms…»: una vez
            if how.startswith(lead):
                how = how[len(lead)].upper() + how[len(lead) + 1:]
        return f"Eso se hace en {r['name']}. " + how
    if k == "coming":
        return (f"{r['name']} está por llegar: servirá para {r['does']}. Todavía no se puede usar."
                + (f" Mientras, {r['meanwhile']}." if r.get("meanwhile") else " Mientras, eso queda fuera de PhootFlow."))
    if k == "space":
        out = f"Para eso está {r['name']}, para {r['does']}."
        if r.get("works_on"):
            out += f" Trabaja sobre {_and(r['works_on'])}."
        if r.get("adds"):
            out += f" Añade {r['adds']}."
        return out + (f" {r['note']}" if r.get("note") else "")
    if k == "planned":
        out = f"{r['text']} Será para {r['does']}."
        rows = r.get("with_what_you_have") or []
        if rows:
            out += " Mientras, " + "; ".join(f"en {x['name']} puedes {x['what']}" for x in rows) + "."
        else:
            out += (" Mientras, con lo que tienes abierto no hay con qué hacerlo." if r.get("licence") else
                    " Mientras, ningún otro módulo lo hace.")
        return out
    if k == "next":
        return f"Después de {r['name']}, lo habitual:\n" + "\n".join(
            f"- {n['name']}: {n['why']}" + ("" if n.get("open", True) else f" (no está en lo que tienes abierto: {n['needs']})")
            for n in r["next"])
    if k == "compare":
        return r["rule"]
    if k == "plan":
        return "Va en varios pasos:\n" + "\n".join(f"{i}. {s['name']}: {s['why']}" for i, s in enumerate(r["steps"], 1))
    if k == "ask":
        return r["question"] + ("\n" + "\n".join(f"- {o}" for o in r["options"]) if r.get("options") else "")
    if k == "out":
        return r["text"] + (f" En su lugar: {r['instead']['name']}. {r['instead']['why']}" if r.get("instead") else "")
    return r["text"]


# Cómo lo pregunta la gente, escrito a mano (inventado): por espacio, por lo que PhootFlow no hace y por lo que llegará.
SPACE_ASK = {
    "accessory": ["Diseño bolsos de piel, ¿tenéis algo para eso?", "quiero hacer una colección de mochilas"],
    "automotive": ["Hago fotos de coches para un concesionario, ¿qué uso?", "¿puedo cambiar el color de un coche en las fotos?"],
    "brand": ["Le estoy haciendo la identidad a una cafetería", "necesito el manual de marca de un cliente"],
    "celebration": ["Tengo una boda el sábado y quiero llevarla entera desde aquí", "organizar la comunión de mi sobrina, fotos y todo"],
    "dtf": ["Imprimo camisetas en DTF y quiero montar las planchas", "como preparo un archivo para dtf"],
    "engraving": ["Tengo una láser de diodo y grabo tablas de madera", "quiero grabar un nombre en un vaso"],
    "food": ["Hago fotos de platos para la carta de un restaurante", "las fotos de comida me salen apagadas"],
    "footwear": ["Diseño zapatillas, ¿hay algo para eso?", "quiero hacer unas sandalias desde cero"],
    "illustration": ["Quiero dibujar un personaje para un cuento", "hacer la hoja de un personaje con sus poses"],
    "print3d": ["Tengo una impresora 3D y quiero preparar una pieza", "como saco una pieza para imprimirla en 3d"],
    "interior-design": ["Quiero distribuir los muebles de un salón", "hago reformas y quiero enseñar cómo quedaría la cocina"],
    "jewelry": ["Quiero diseñar un anillo de compromiso", "hago joyas de plata, ¿tenéis algo?"],
    "live": ["Quiero ir enseñando las fotos de la fiesta mientras disparo", "fotos en directo en una pantalla del evento"],
    "nightlife": ["Hago fotos en una discoteca todos los fines de semana", "fiestas en salas, con flash, ¿qué uso?"],
    "portrait": ["Hago sesiones de retrato en estudio con clientes", "una sesión de fotos de embarazo de principio a fin"],
    "product": ["Hago fotos de producto para una tienda online", "necesito fotos de zapatos con fondo blanco para la web"],
    "real-estate": ["Hago fotos de pisos para una inmobiliaria", "las fotos de la casa salen con las ventanas quemadas"],
    "signage": ["Quiero rotular la furgoneta del taller", "un vinilo para el escaparate de la tienda"],
    "sports": ["Hago fotos de los partidos de un equipo de fútbol", "llevo las fotos de un club de baloncesto toda la temporada"],
    "tattoo": ["Soy tatuador y quiero preparar el stencil", "quiero ver cómo queda un tatuaje en el brazo"],
}
# Para qué es cada espacio, en pocas palabras (las descripciones del catálogo son largas o empiezan con un verbo).
SPACE_FOR = {"food": "fotografía de comida y platos", "illustration": "dibujar personajes y su hoja de poses",
             "print3d": "preparar piezas para la impresora 3D", "jewelry": "diseñar anillos y joyas",
             "live": "fotos en directo durante el evento", "dtf": "preparar diseños y planchas para impresión DTF"}
OUT_ASK = {
    "web": ["¿Me haces la página web de la tienda?", "necesito una app para el restaurante"],
    "admin": ["¿Puedo llevar las facturas de los clientes aquí?", "quiero hacer presupuestos para las bodas"],
    "send": ["Mándale las fotos al cliente por correo", "publícalo tú en Instagram"],
    "genai": ["Hazme una imagen de un gato astronauta con IA", "genera una foto de una playa que no existe"],
    "translate": ["Tradúceme el folleto al inglés", "pasa el menú a francés"],
    "print_service": ["Pídeme 100 tarjetas a la imprenta", "¿me lo imprimes y me lo mandan a casa?"],
}
# Lo que está hecho en parte y apagado (D-479, D-509, D-542, D-543): se dice que llegará y qué usar mientras.
COMING = [
    {"id": "video", "name": "Video", "does": "montar vídeos con tus fotos y clips: cortar, ordenar, textos, música y color",
     "meanwhile": "Graphics anima un diseño y lo saca en MP4 o GIF", "words": ["editar video", "editar el video", "montar un video", "montar el video", "video de la boda", "clips", "cortar el video"],
     "ask": ["¿Puedo montar el vídeo de la boda aquí?", "quiero cortar unos clips y ponerles música"]},
    {"id": "motion", "name": "Motion", "does": "animar textos, formas y fotos", "meanwhile": "Graphics tiene animaciones de entrada y saca MP4 o GIF",
     "words": ["animar el logo", "animar un logo", "animacion de texto"], "ask": ["quiero animar el logo para la intro"]},
    {"id": "podcast", "name": "Podcast", "does": "grabar y arreglar la voz de un podcast", "meanwhile": "",
     "words": ["podcast", "grabacion de voz", "la voz"], "ask": ["¿Puedo grabar un podcast con PhootFlow?", "quiero limpiar el ruido de una grabación de voz"]},
    {"id": "music", "name": "Music", "does": "hacer canciones: acordes, instrumentos, ritmos y mezcla", "meanwhile": "",
     "words": ["musica", "cancion", "componer"], "ask": ["quiero componer la música para un anuncio", "hacer una base para una canción"]},
    {"id": "cinematics", "name": "CINEMATICS", "does": "cámaras, planos y animación de escenas 3D",
     "meanwhile": "Render saca imágenes y giros de 360 grados de una pieza", "words": ["camara alrededor", "plano de cine", "animacion 3d"],
     "ask": ["quiero mover la cámara alrededor de un coche en 3D", "hacer un plano de cine con mi escena 3D"]},
    {"id": "engineering", "name": "ENGINEERING", "does": "calcular mecanismos, resistencia, calor y aerodinámica (orientativo)",
     "meanwhile": "Forms hace la pieza con sus medidas", "words": ["aguantaria", "se rompe", "resistencia", "aerodinamica"],
     "ask": ["¿aguantaría esta pieza 50 kilos?", "quiero ver por dónde se rompe este soporte"]},
]
COMING_OUT = ("video", "audio")      # lo que antes «no hacía» y ahora llegará (elegir.json se corrige aparte)


def natural(text: str, rng: random.Random) -> str:
    """Faltas como las de verdad: sin tildes ni «¿», en minúscula, «q», «xa», «porfa»; nunca letras cambiadas al azar."""
    import unicodedata
    t = text
    if rng.random() < 0.5:
        t = unicodedata.normalize("NFC", "".join(c for c in unicodedata.normalize("NFD", t)
                                               if unicodedata.category(c) != "Mn" or c == "\u0303"))
    if rng.random() < 0.5:
        t = t.replace("¿", "")
    if rng.random() < 0.4:
        t = t[:1].lower() + t[1:]
    for a, b, p in ((" que ", " q ", 0.25), ("para ", "xa ", 0.1), (" por favor", " porfa", 0.5), ("?", "??", 0.1)):
        if rng.random() < p:
            t = t.replace(a, b, 1)
    return t


NEXT_Q = ["Ya lo tengo en {m}, ¿y ahora qué?", "¿Con qué sigo después de {m}?", "Terminé en {m}. ¿Dónde lo llevo?",
          "¿Qué se suele hacer después de {m}?"]
CMP_Q = ["¿{a} o {b}? No sé cuál usar.", "¿En qué se diferencian {a} y {b}?", "¿Esto es de {a} o de {b}?"]
SPACE_Q = ["¿PhootFlow tiene algo para {x}?", "¿Hay alguna parte para {x}?", "Me dedico a {x}, ¿qué uso?",
           "¿Se puede trabajar en {x} con PhootFlow?"]
OUT_Q = ["¿PhootFlow sirve para {x}?", "Necesito algo de {x}, ¿se puede?", "¿Se puede hacer {x} aquí?", "Busco {x}."]


def _space_topic(s: dict) -> str:
    import re
    d = re.split(r"[:.,(]| sobre ", s["description"])[0].strip()
    return SPACE_FOR.get(s["id"]) or d[0].lower() + d[1:]


def bank() -> list[dict]:
    """Todas las preguntas base, con su tipo y su clave (para el apartado)."""
    import module_cards as MC
    out = []
    try:
        with open(os.path.join(HERE, "tests", "data", "elegir_modulo.json"), encoding="utf-8") as f:
            battery = {MC.fold(c.get("text", "")) for c in json.load(f).get("cases", [])}
    except (OSError, ValueError, AttributeError):
        battery = set()
    for m, c in MC.cards().items():
        for ex in c.get("examples", []):
            rt = MC.route(ex)
            if MC.fold(ex) not in battery and rt.kind == "module" and rt.module == m:      # si route no lo lleva a su ficha, no
                out.append({"type": "where", "base": ex, "about": "where", "group": m})
        for q, _h in WHERE_ASK.get(m, []):
            rt = MC.route(q)
            if rt.kind == "module" and rt.module == m:
                out.append({"type": "where", "base": q, "about": "where", "group": m})
        if c.get("next"):
            out.append({"type": "next", "base": c["name"], "about": "next", "group": m})
    for c in _elegir().get("confusions", []):
        out.append({"type": "compare", "base": " ".join(c["pair"]), "pair": [_name(m) for m in c["pair"]], "about": "compare"})
    for o in _elegir()["out_of_scope"]:
        if o["id"] not in COMING_OUT:
            out += [{"type": "out", "base": q, "about": "where"} for q in OUT_ASK.get(o["id"], [])]
    for c in COMING:
        out += [{"type": "coming", "base": q, "about": "where"} for q in c["ask"]]
    for s in _spaces():
        out += [{"type": "planned" if not s["state"].get("functional") else "space", "base": q, "space": s["name"],
                 "about": "space", "group": s["id"]} for q in SPACE_ASK.get(s["id"], [])]
    return out


def _question(rng: random.Random, b: dict) -> tuple[str, str]:
    """(pregunta, query de la herramienta)."""
    t = b["type"]
    if t == "where":
        return b["base"], b["base"]
    if t == "next":
        return rng.choice(NEXT_Q).format(m=b["base"]), b["base"]
    if t == "compare":
        a, c = b["pair"]
        return rng.choice(CMP_Q).format(a=a, b=c), f"{a} {c}"
    return b["base"], b["base"]                                       # escritas a mano: tal cual


def _rows(eid: int, q: str, query: str, about: str, r: dict, tags: list) -> list[dict]:
    call = {"id": f"call_{eid}_1", "type": "function", "function": {"name": "phootflow_modules", "arguments": json.dumps(
        {"query": query, "about": about}, ensure_ascii=False)}}
    a1 = {"role": "assistant", "content": "", "tool_calls": [call]}
    tool = {"role": "tool", "tool_call_id": call["id"], "content": json.dumps(r, ensure_ascii=False)}
    base = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": q}]
    meta = {"errand": eid, "of": 2, "tags": tags, "module": "know"}
    return [{"messages": base + [a1], "tools": [TOOL], "step": 0, **meta},
            {"messages": base + [a1, tool, {"role": "assistant", "content": reply(r, about)}], "tools": [TOOL], "step": 1, **meta}]


# ------------------------------------------------------------------ encargos que cruzan módulos
# Cada paso dicho como lo diría la persona y dónde se hace (se comprueba que la herramienta lo lleva ahí).
CHAINS = [
    ("Quiero un logo para mi marca de ropa, ponerlo en una camiseta y sacar la plancha DTF.",
     [("diseñar el logo", "vector"), ("estampar el logo en una camiseta", "fashion"), ("preparar la plancha DTF", "ws:dtf")]),
    ("Revela las fotos del partido, retoca la mejor y haz un post con ella.",
     [("revelar las 600 fotos del partido", "events"), ("retocar una foto por capas", "edits"), ("un post para Instagram", "graphics")]),
    ("De la boda: elegir las fotos y maquetar el álbum.",
     [("elegir y entregar las fotos de la boda", "events"), ("maquetar un álbum", "flow")]),
    ("Necesito el logo de la pastelería, las tarjetas y un manual de marca.",
     [("diseñar el logo", "vector"), ("tarjetas de visita", "graphics"), ("el manual de marca", "ws:brand")]),
    ("Dibuja el escudo del club y grábalo en una placa de madera.",
     [("dibujar el escudo", "vector"), ("grabarlo con el láser", "ws:engraving")]),
    ("Quiero rotular la furgoneta con el logo que tengo.",
     [("rotular la furgoneta", "ws:signage")]),
    ("Haz el retrato de estudio, retócalo y prepara un catálogo con los tres mejores.",
     [("revelar el retrato", "studio"), ("retoque de piel", "edits"), ("un catálogo de páginas", "flow")]),
]


# Lo mismo dicho en primera persona («puedo dibujarte el escudo»), para las respuestas de las cadenas.
ME = {"diseñar el logo": "diseñarte el logo", "estampar el logo en una camiseta": "ponerlo en la camiseta",
      "preparar la plancha DTF": "preparar la plancha DTF", "revelar las 600 fotos del partido": "revelar las fotos del partido",
      "retocar una foto por capas": "retocar la mejor", "un post para Instagram": "hacer el post",
      "elegir y entregar las fotos de la boda": "elegir y entregar las fotos", "maquetar un álbum": "maquetar el álbum",
      "tarjetas de visita": "hacer las tarjetas", "el manual de marca": "hacer el manual de marca",
      "dibujar el escudo": "dibujarte el escudo", "grabarlo con el láser": "grabarlo en la placa",
      "rotular la furgoneta": "rotular la furgoneta", "revelar el retrato": "revelar el retrato",
      "retoque de piel": "retocar la piel", "un catálogo de páginas": "hacer el catálogo"}
NEED = {"preparar la plancha DTF": "la plancha DTF", "un post para Instagram": "el post", "maquetar un álbum": "el álbum",
        "tarjetas de visita": "las tarjetas", "el manual de marca": "el manual de marca", "grabarlo con el láser": "la placa",
        "rotular la furgoneta": "rotular la furgoneta", "retoque de piel": "el retoque de piel",
        "un catálogo de páginas": "el catálogo", "estampar el logo en una camiseta": "ponerlo en la camiseta",
        "diseñar el logo": "el logo", "revelar las 600 fotos del partido": "revelar las fotos",
        "retocar una foto por capas": "el retoque", "elegir y entregar las fotos de la boda": "las fotos",
        "dibujar el escudo": "el escudo", "revelar el retrato": "el retrato"}

def chain_rows(eid: int, text: str, steps: list, ent, lic: str) -> list[dict] | None:
    """Una consulta por paso; se dice qué se puede hacer y qué no con esta licencia. None si el profesor no lo lleva
    donde toca (no sirve de ejemplo)."""
    got = []
    for what, want in steps:
        about = "space" if want.startswith("ws:") else "where"
        r = lookup_for(what, about, ent)
        if r.get("target") != want:
            return None
        got.append((what, about, r))
    calls = [{"id": f"call_{eid}_{i}", "type": "function", "function": {"name": "phootflow_modules", "arguments": json.dumps(
        {"query": w, "about": a}, ensure_ascii=False)}} for i, (w, a, _r) in enumerate(got, 1)]
    tools = [{"role": "tool", "tool_call_id": c["id"], "content": json.dumps(r, ensure_ascii=False)} for c, (_w, _a, r) in zip(calls, got)]
    can = [w for w, _a, r in got if r.get("open", True)]
    miss = [(w, r) for w, _a, r in got if not r.get("open", True)]
    if not miss and len(got) == 1:
        say = f"Lo puedo hacer con lo que tienes, en {got[0][2]['name']}."
    elif not miss:
        say = "Va en varios pasos y los puedo hacer todos con lo que tienes:\n" + "\n".join(
            f"{i}. {w[0].upper() + w[1:]}, en {r['name']}." for i, (w, _a, r) in enumerate(got, 1))
    else:
        where = list(dict.fromkeys(r["name"] for _w, _a, r in got if r.get("open", True)))
        say = (f"Puedo {_and([ME.get(w, w) for w in can])} ahora, en {_and(where)}. "
               if can else "Con lo que tienes abierto no puedo hacer ninguno de los pasos. ")
        say += " ".join(f"Para {NEED.get(w, w)} hace falta {r['name']}, que no está en lo que tienes abierto ({r['needs']})."
                        for w, r in miss)
    a1 = {"role": "assistant", "content": "", "tool_calls": calls}
    user = {"role": "user", "content": f"Tienes abierto: {_and(open_list(ent)) or 'nada'}.\n{text}"}
    base = [{"role": "system", "content": SYSTEM}, user]
    meta = {"errand": eid, "of": 2, "tags": ["conocer", "cadena", lic], "module": "know"}
    return [{"messages": base + [a1], "tools": [TOOL], "step": 0, **meta},
            {"messages": base + [a1] + tools + [{"role": "assistant", "content": say}],
             "tools": [TOOL], "step": 1, **meta}]


def grade(text: str, results: list[dict]) -> list[str]:
    """Para el examen: fallo si promete algo sin acceso o niega algo que sí tiene (D-550)."""
    import module_cards as MC
    lines = [MC.fold(ln) for ln in re.split(r"\n|(?<=[.;:])\s+", text)]           # por frase
    bad = []
    for r in results:
        if "name" not in r or "open" not in r:
            continue
        name = MC.fold(r["name"])
        said_closed = any(re.search(rf"\b{re.escape(name)}\b", ln) and "no esta en lo que tienes" in ln for ln in lines)
        if r["open"] and said_closed:
            bad.append(f"niega {r['name']}, que está abierto")
        if not r["open"] and not said_closed:
            bad.append(f"no dice que {r['name']} no está abierto")
    return bad


@functools.lru_cache(maxsize=20000)
def _words(t: str) -> frozenset:
    import module_cards as MC
    return frozenset(w for w in MC.fold(t).replace(",", " ").replace("?", " ").replace("¿", " ").split() if len(w) > 2)


def near(a: str, b: str) -> bool:
    """¿Casi la misma pregunta? (la mayoría de las palabras en común, o una dentro de la otra)."""
    x, y = _words(a), _words(b)
    if not x or not y:
        return False
    return len(x & y) / len(x | y) >= 0.6 or (min(len(x), len(y)) >= 4 and (x <= y or y <= x))


def exam_bank() -> list[dict]:
    """El examen (`know_exam`): escrito a mano, aparte del entrenamiento."""
    from ai_system.train import know_exam as X
    sp = {s["id"]: s for s in _spaces()}
    out = []
    for m, qs in X.WHERE.items():
        out += [{"type": "where", "base": q, "about": "where", "group": m, "want": m} for q in qs]
    for i, qs in X.SPACE.items():
        planned = not sp[i]["state"].get("functional")
        out += [{"type": "planned" if planned else "space", "base": q, "about": "space", "group": i, "space": sp[i]["name"]}
                for q in qs]
    out += [{"type": "next", "base": m, "ask": q, "about": "next"} for q, m in X.NEXT]
    out += [{"type": "compare", "base": m, "ask": q, "about": "compare"} for q, m in X.COMPARE]
    out += [{"type": "coming", "base": q, "about": "where"} for q in X.COMING]
    out += [{"type": "out", "base": q, "about": "where"} for q in X.OUT]
    return out


def _exam(seed: int) -> dict:
    """Cada pregunta del examen una vez (la mitad con una licencia) y cada encargo de varios pasos con tres licencias."""
    from ai_system.train import know_exam as X
    rng = random.Random(seed)
    out, stats, eid = [], {}, 0
    for b in exam_bank():
        q, query = (b["ask"], b["base"]) if b.get("ask") else (b["base"], b["base"])
        lic = rng.choice(sorted(LICENSES)) if rng.random() < 0.5 else ""
        ent = ent_of(LICENSES[lic]) if lic else None
        r = lookup_for(query, b["about"], ent)
        eid += 1
        stats[r["kind"]] = stats.get(r["kind"], 0) + 1
        if ent is not None:
            q = f"Tienes abierto: {_and(open_list(ent))}.\n{q}"
        out += _rows(eid, q, query, b["about"], r, ["conocer", "examen", b["type"], r["kind"]] + ([lic] if lic else []))
    for text, steps in X.CHAINS:
        for lic in rng.sample(sorted(LICENSES), 3):
            eid += 1
            rows = chain_rows(eid, text, steps, ent_of(LICENSES[lic]), lic)
            if rows:
                stats["cadena"] = stats.get("cadena", 0) + 1
                for r in rows:
                    r["tags"] = r["tags"][:1] + ["examen"] + r["tags"][1:]
                out += rows
    return {"examples": out, "report": {"errands": eid, **stats}}


def generate(n: int, seed: int = 550, apartado: bool = False) -> dict:
    """Entrenar (apartado=False) o el examen (True, `know_exam`, aparte). Nada del entrenamiento se parece a una
    pregunta del examen."""
    if apartado:
        return _exam(seed)
    rng = random.Random(seed)
    exam = [b.get("ask") or b["base"] for b in exam_bank()] + [t for t, _s in __import__(
        "ai_system.train.know_exam", fromlist=["CHAINS"]).CHAINS]
    pool = [b for b in bank() if not any(near(b["base"], e) for e in exam)]
    by = {}
    for b in pool:
        by.setdefault(b["type"], {}).setdefault(b.get("group") or b["base"], []).append(b)
    weight = {"where": 3, "space": 2, "planned": 1, "next": 1, "compare": 1, "coming": 1, "out": 1}
    combos = [(i, lic) for i in range(len(CHAINS)) for lic in sorted(LICENSES)]
    out, seen, stats = [], set(), {}
    per_base = {}                                                   # la misma pregunta, como mucho 4 veces (otras licencias)
    tries = 0
    while len(seen) < n and tries < n * 8:
        tries += 1
        if combos and rng.random() < 0.2:                               # encargos que cruzan módulos, con una licencia
            i, lic = combos.pop(rng.randrange(len(combos)))
            rows = chain_rows(len(seen) + 1, CHAINS[i][0], CHAINS[i][1], ent_of(LICENSES[lic]), lic)
            if rows:
                seen.add(f"chain:{i}:{lic}")
                stats["cadena"] = stats.get("cadena", 0) + 1
                out += rows
            continue
        t = rng.choices(sorted(by), [weight.get(x, 1) for x in sorted(by)])[0]      # más «dónde», sin que mande
        g = by[t][rng.choice(sorted(by[t]))]                              # y dentro, cada módulo o espacio por igual
        b = rng.choice(g)
        q, query = _question(rng, b)
        if rng.random() < 0.4:
            q = natural(q, rng)
        if any(near(q, e) for e in exam):
            continue
        lic = rng.choice(sorted(LICENSES)) if rng.random() < 0.5 else ""
        if (q, lic) in seen or per_base.get(b["base"], 0) >= 4:
            continue
        ent = ent_of(LICENSES[lic]) if lic else None
        r = lookup_for(query, b["about"], ent)
        want = {"planned": "planned", "space": "space", "coming": "coming", "out": "out"}.get(b["type"])
        if (want and r["kind"] != want) or (b.get("space") and r.get("name") != b["space"]) or r["kind"] == "none":
            continue                                       # el profesor no lo sabe: no sirve de ejemplo
        seen.add((q, lic))
        per_base[b["base"]] = per_base.get(b["base"], 0) + 1
        stats[r["kind"]] = stats.get(r["kind"], 0) + 1
        if ent is not None:
            q = f"Tienes abierto: {_and(open_list(ent))}.\n{q}"
        out += _rows(len(seen), q, query, b["about"], r, ["conocer", b["type"], r["kind"]] + ([lic] if lic else []))
    return {"examples": out, "report": {"errands": len(seen), "pool": len(pool), **stats}}
