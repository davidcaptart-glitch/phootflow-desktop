"""Genera las recetas incluidas de ACADEMY (`assets/academy/recetas/<id>.json`).

Una o dos por módulo, cortas y útiles, solo con acciones del registro que hacen algo sin abrir un diálogo (las de
«…» piden algo al usuario: esas van como paso manual). Los pasos que necesitan elegir algo antes son manuales y lo
dicen. Al cambiar una acción que use una receta, cambia aquí y vuelve a ejecutar:
    python tools/crear_recetas_academy.py
Las pruebas (`tests/test_academy_builtin_recipes.py`) comprueban que validan, que el JSON es el del generador y que
cada una se aplica y se deshace con la vista real de su módulo.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from academy import recipe as R  # noqa: E402

OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "academy", "recetas")
CREATED = 1797379200.0   # 22/12/2026: fija, para que regenerar no cambie los archivos


def auto(action, text=""):
    return {"kind": "automated", "action": action, "text_md": text}


def manual(env, text):
    return {"kind": "manual", "env": env, "text_md": text}


RECIPES = [
    dict(id="events-mejor-de-la-rafaga", name="Quedarte con la mejor de una ráfaga",
         envs=["events"], tutorials=["events-revision-rapida"],
         description="Conserva la foto que tienes delante y márcala como favorita (★), para encontrarla después "
                     "con el filtro «★» y que salga con 5 estrellas en el XMP.",
         inputs="Una sesión analizada en Events, con la foto buena a la vista.",
         result="La foto conservada y con ★.",
         steps=[manual("events", "Ve a la **mejor foto de la ráfaga** con las flechas."),
                auto("events.photo.keep", "La conserva (aunque Events la hubiera descartado)."),
                auto("events.photo.fav", "La marca como favorita (★).")]),
    dict(id="studio-blanco-y-negro-elegida", name="Blanco y negro con ajuste automático",
         envs=["studio"], tutorials=[],
         description="Un punto de partida rápido para un retrato en blanco y negro: ajuste automático de luz, paso "
                     "a B/N y la foto marcada como elegida.",
         inputs="Una foto abierta en Studio.",
         result="La foto revelada en blanco y negro y con la bandera de elegida.",
         steps=[auto("studio.photo.auto", "Ajusta la exposición, el contraste y el balance."),
                auto("studio.develop.bw", "Pasa la foto a blanco y negro."),
                auto("studio.rate.pick", "La marca como elegida (P).")]),
    dict(id="edits-retoque-por-capas", name="Preparar un retoque de retrato por capas",
         envs=["edits"], tutorials=["edits-retrato-un-clic"],
         description="Crea las capas de siempre para retocar un retrato: una para corregir a mano, otra para "
                     "suavizar la piel y otra de luces y sombras. Cada una se ajusta, se oculta o se quita aparte.",
         inputs="Una foto abierta en Edits.",
         result="Tres capas nuevas de retoque, encima de la foto.",
         steps=[auto("edits.layer.new.retouch", "Capa de retoque: corrector, tampón y relleno."),
                auto("edits.layer.new.skin", "Capa para suavizar la piel."),
                auto("edits.layer.new.light", "Capa de luces y sombras (sobreexponer y subexponer)."),
                manual("edits", "Pinta en cada capa lo que quieras retocar y baja su opacidad si se nota.")]),
    dict(id="edits-montaje-texto", name="Poner un texto encima del montaje",
         envs=["edits"], tutorials=["edits-fotomontaje"],
         description="Añade una capa de texto encima de todo y la lleva al frente, para titular un montaje.",
         inputs="Una foto o un montaje abierto en Edits.",
         result="Una capa de texto encima de las demás.",
         steps=[auto("edits.layer.new.text", "Nueva capa de texto."),
                manual("edits", "Escribe el texto en **Propiedades** y colócalo arrastrando.")]),
    dict(id="graphics-titulo-con-sombra", name="Un título con sombra",
         envs=["graphics"], tutorials=["graphics-primer-diseno"],
         description="Añade un título y le pone la sombra de los efectos de texto, para que se lea sobre una foto.",
         inputs="Un diseño abierto en Graphics.",
         result="Un título nuevo con sombra.",
         steps=[auto("graphics.text.add_title", "Añade un título a la página."),
                auto("graphics.textfx.shadow", "Le pone sombra."),
                manual("graphics", "Haz doble clic en el título para escribir el tuyo.")]),
    dict(id="vector-unir-y-sombra", name="Unir dos formas en un logo con sombra",
         envs=["vector"], tutorials=["vector-pluma-buscatrazos"],
         description="Une las formas elegidas en una sola (Buscatrazos) y le añade una sombra que se puede editar.",
         inputs="Un dibujo en Vector con dos o más formas que se tocan.",
         result="Una forma unida con sombra.",
         steps=[manual("vector", "Elige las formas que quieres unir (Mayús + clic)."),
                auto("vector.bool.unite", "Las une en una sola forma."),
                auto("vector.fx.shadow", "Le añade una sombra (en Efectos se cambia).")]),
    dict(id="fashion-rayas-delante-y-detras", name="Rayas delante y detrás",
         envs=["fashion"], tutorials=["fashion-prenda-estampada"],
         description="Añade rayas a la pieza elegida y las copia a la espalda, para una camiseta de equipo.",
         inputs="Un proyecto de Fashion con una prenda.",
         result="Rayas en el delantero y en la espalda.",
         steps=[auto("fashion.art.stripes", "Añade rayas a la pieza."),
                auto("fashion.layer.to_back", "Las copia a la espalda.")]),
    dict(id="flow-pagina-de-capitulo", name="Una página de capítulo",
         envs=["flow"], tutorials=["flow-primer-album"],
         description="Añade una página nueva con título, subtítulo y número de página, para abrir un capítulo.",
         inputs="Un documento abierto en Flow.",
         result="Una página nueva con título, subtítulo y número.",
         steps=[auto("flow.page.add", "Añade una página nueva."),
                auto("flow.add.title", "Pone el título."),
                auto("flow.add.subtitle", "Pone el subtítulo."),
                auto("flow.add.page_number", "Pone el número de página."),
                manual("flow", "Escribe el título del capítulo en el cuadro.")]),
    dict(id="brand-poner-la-marca", name="Poner tu marca en un diseño",
         envs=["graphics"], workspaces=["brand"], tutorials=["brand-marca-en-todo"],
         tags=["marca", "branding", "paleta", "tipografía"],
         description="Pone la paleta y las letras de la marca activa en el diseño abierto y luego lo comprueba.",
         inputs="Un diseño abierto en Graphics y una marca con colores y letras.",
         result="El diseño con los colores y las letras de la marca, y la lista de lo que aún no cuadra.",
         steps=[auto("graphics.brand.apply_palette", "Pone la paleta de la marca en todo el diseño."),
                auto("graphics.brand.apply_fonts", "Pone las letras de la marca en títulos y textos."),
                auto("graphics.brand.check",
                     "Comprueba el diseño contra la marca. No cambia nada: te dice qué revisar.")]),
    dict(id="celebration-primer-album", name="El primer álbum de una boda",
         envs=["ws:celebration"], workspaces=["celebration"], tutorials=["celebration-boda-completa"],
         tags=["boda", "álbum", "comunión"],
         description="De una sesión ya editada en Events a un álbum maquetado, paso a paso.",
         inputs="Una sesión de fotos analizada en Events.", result="Un álbum en dobles páginas, listo para retocar.",
         steps=[manual("ws:celebration", "En **Panel**, pulsa **Nueva celebración** y elige qué es."),
                manual("ws:celebration", "En **Cronología**, pon la hora de cada momento."),
                manual("ws:celebration", "En **Fotos**, pulsa **Enlazar sesión de Events…** y elige la carpeta."),
                manual("ws:celebration", "En **Selección**, elige las fotos de cada momento."),
                manual("ws:celebration", "En **Álbum**, pulsa **Crear el álbum**.")]),
    dict(id="nightlife-descarte-de-noche", name="Revisar el descarte de una noche",
         envs=["ws:nightlife"], workspaces=["nightlife"], tutorials=["nightlife-noche-completa"],
         tags=["discoteca", "fiesta", "concierto"],
         description="Decidir qué fotos de la noche se quedan, sin tirar las movidas o con grano que son a propósito.",
         inputs="Un evento de Nightlife con su sesión analizada en Events.",
         result="La revisión de Events con lo que has aceptado. No se borra ninguna foto.",
         steps=[manual("ws:nightlife", "En **Descarte**, pulsa **Ver las dudosas**."),
                manual("ws:nightlife", "Di en cada una **Se queda** o **Descartar**."),
                manual("ws:nightlife", "Pulsa **Aceptar la propuesta…**. **Deshacer lo aceptado** la deja como estaba.")]),
    dict(id="sports-fotos-de-un-jugador", name="Dar a un jugador sus fotos",
         envs=["ws:sports"], workspaces=["sports"], tutorials=["sports-club-y-partidos"],
         tags=["deporte", "club", "partido"],
         description="Reunir las fotos de un deportista en todos los partidos y copiarlas a una carpeta.",
         inputs="Un club con su plantilla y algún partido clasificado y exportado en Events.",
         result="Una carpeta con copias de sus fotos.",
         steps=[manual("ws:sports", "En **Buscar fotos**, escribe su nombre o su dorsal."),
                manual("ws:sports", "Mira las que están **Por confirmar** y di si es esa persona o no."),
                manual("ws:sports", "Pulsa **Copiar sus fotos…** y elige la carpeta.")]),
    dict(id="product-fondo-blanco-tienda", name="Una foto con fondo blanco para la tienda",
         envs=["ws:product"], workspaces=["product"], tutorials=["product-fotos-para-la-tienda"],
         tags=["producto", "tienda", "fondo blanco"],
         description="Quitar el fondo a un producto y sacarlo a la medida de tu tienda.",
         inputs="Un proyecto de Product con un producto y su foto.",
         result="La foto con fondo blanco, en la carpeta de esa tienda.",
         steps=[manual("ws:product", "En la tira de la izquierda, elige el producto."),
                manual("ws:product", "En **Recorte**, repasa el borde y pulsa **Guardar recorte**."),
                manual("ws:product", "En **Tienda**, marca tu tienda y pulsa **Revisar y guardar ›**."),
                manual("ws:product", "Míralas una a una y pulsa **Guardar las** que estén bien.")]),
    dict(id="portrait-que-elija-el-cliente", name="Que el cliente elija sus retratos",
         envs=["ws:portrait"], workspaces=["portrait"], tutorials=["portrait-sesion-completa"],
         tags=["retrato", "galería", "cliente"],
         description="Mandar al cliente copias pequeñas con marca de agua y recoger las que elige.",
         inputs="Una sesión de Portrait con fotos elegidas y tu Google Drive conectado.",
         result="Las fotos que ha elegido el cliente, confirmadas por ti.",
         steps=[manual("ws:portrait", "En **Selección**, marca con P las que le quieres enseñar."),
                manual("ws:portrait", "En **Privacidad**, apunta los permisos que te ha dado."),
                manual("ws:portrait", "En **Entrega**, pulsa **Enviar para elegir…** y mándale el enlace."),
                manual("ws:portrait", "Cuando conteste, pulsa **Buscar respuestas** y confirma las elegidas.")]),
]


def build(spec: dict) -> dict:
    spec = dict(spec)
    steps = [R.new_step(s["kind"], id=f"p{n + 1}", **{k: v for k, v in s.items() if k != "kind"})
             for n, s in enumerate(spec.pop("steps"))]
    for s in steps:                       # el entorno sale de la acción si no se ha dicho
        if s["action"] and not s["env"]:
            s["env"] = s["action"].split(".")[0]
    r = R.new_recipe(spec.pop("name"), id=spec.pop("id"), steps=steps, origin="incluida", reviewed=True,
                     author="PhootFlow", **spec)
    r["created"] = r["modified"] = CREATED
    return r


def all_recipes() -> list[dict]:
    return [build(s) for s in RECIPES]


def main():
    os.makedirs(OUT, exist_ok=True)
    for r in all_recipes():
        with open(os.path.join(OUT, r["id"] + ".json"), "w", encoding="utf-8") as f:
            json.dump(r, f, ensure_ascii=False, indent=2)
            f.write("\n")
    print(f"{len(RECIPES)} recetas en {OUT}")


if __name__ == "__main__":
    main()
