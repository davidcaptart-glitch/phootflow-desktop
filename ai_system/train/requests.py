"""Peticiones inventadas para los ejemplos de entrenamiento (D-362): variadas, en español y a veces con faltas.

Todo inventado aquí: negocios, actos, nombres de pila corrientes, fechas y precios salen de listas propias combinadas
al azar (con semilla: la misma semilla da las mismas peticiones). Nada de fotos, clientes, LIBRARY ni respuestas de
otra IA. `Spec` lleva la petición y lo que tiene que salir (medida, textos, si hay que preguntar o decir que no).
"""
from __future__ import annotations

import random
import re
from dataclasses import dataclass, field

# pieza → (formas de pedirla, medida de Graphics)
PIECES = [
    (["un post cuadrado para Instagram", "una publicación cuadrada de Instagram", "un post de insta cuadrado"],
     "Instagram cuadrado"),
    (["un post vertical 4:5 para Instagram", "una publicación vertical de Instagram", "un post 4:5"],
     "Instagram vertical 4:5"),
    (["una story de Instagram", "una historia para Instagram", "un reel en vertical (solo la imagen)", "una story"],
     "Story / Reel"),
    (["una publicación de Facebook", "un post para Facebook"], "Publicación de Facebook"),
    (["la portada de Facebook", "una cabecera para la página de Facebook"], "Portada de Facebook"),
    (["la miniatura de YouTube", "una miniatura para un vídeo de YouTube"], "Miniatura de YouTube"),
    (["un A4 vertical", "una hoja A4", "un folio A4"], "A4 vertical"),
    (["un A4 horizontal", "una hoja A4 apaisada"], "A4 horizontal"),
    (["un flyer A5", "una octavilla A5", "un folleto A5"], "A5 (flyer)"),
    (["una postal A6", "una tarjetita A6"], "A6 (postal)"),
    (["un flyer DL", "un folleto alargado DL"], "Flyer DL"),
    (["un cartel A3", "un póster A3"], "Póster A3"),
    (["un cartel A2", "un póster grande A2"], "Póster A2"),
    (["una tarjeta de visita", "unas tarjetas de visita"], "Tarjeta de visita"),
    (["una lámina de 13 x 18", "una copia de 13 × 18 cm"], "13 × 18 cm"),
    (["una lámina de 20 x 30", "un cuadro de 20 × 30 cm"], "20 × 30 cm"),
    (["un banner de LinkedIn", "la cabecera del perfil de LinkedIn"], "Banner de LinkedIn"),
    (["un post de LinkedIn", "una publicación para LinkedIn"], "Post de LinkedIn"),
    (["una diapositiva 16:9", "la portada de una presentación 16:9"], "Presentación 16:9"),
    (["un banner para la web", "una imagen de cabecera para la web"], "Banner web"),
    (["la cabecera de un email", "una cabecera para el boletín por correo"], "Cabecera de email"),
    (["un roll up", "un expositor enrollable roll-up"], "Roll up 85 × 200"),
]

# cosas que se anuncian: (qué, frase principal con {n} = nombre, datos posibles)
SUBJECTS = [
    ("taller de cerámica", "Taller de cerámica en {n}", ["plazas limitadas", "materiales incluidos"]),
    ("mercado de artesanía", "Mercado de artesanía de {n}", ["entrada libre", "más de 40 puestos"]),
    ("clases de pilates", "Pilates con {n}", ["primera clase gratis", "grupos reducidos"]),
    ("inauguración de la frutería", "Abrimos Frutas {n}", ["fruta de temporada", "reparto a domicilio"]),
    ("concierto de jazz", "Jazz en {n}", ["entradas en taquilla", "aforo limitado"]),
    ("feria del libro", "Feria del libro de {n}", ["firmas de autores", "cuentacuentos"]),
    ("torneo de pádel", "Torneo de pádel {n}", ["inscripción por parejas", "trofeos y regalos"]),
    ("rebajas de la zapatería", "Rebajas en Calzados {n}", ["hasta el 50 %", "solo esta semana"]),
    ("menú de la semana del bar", "Menú del día en Bar {n}", ["primero, segundo y postre", "pan y bebida"]),
    ("charla sobre huertos", "Charla: tu huerto en casa", ["con {n}", "plazas limitadas"]),
    ("fiesta de fin de curso", "Fiesta de fin de curso", ["colegio {n}", "habrá merienda"]),
    ("presentación del club de lectura", "Club de lectura {n}", ["un libro al mes", "abierto a todos"]),
    ("academia de inglés", "Inglés con {n}", ["todos los niveles", "matrícula abierta"]),
    ("taller de fotografía con móvil", "Fotografía con el móvil", ["imparte {n}", "trae tu móvil"]),
    ("cata de aceites", "Cata de aceites {n}", ["cinco variedades", "con maridaje"]),
    ("carrera solidaria", "Carrera solidaria {n}", ["5 km", "todo para el comedor social"]),
    ("peluquería canina", "Peluquería canina {n}", ["pide cita", "baño y corte"]),
    ("exposición de pintura", "Exposición: colores de {n}", ["entrada gratuita", "hasta fin de mes"]),
    ("mudanza de la tienda", "Nos mudamos", ["Tienda {n}", "nueva dirección en el centro"]),
    ("servicio de reformas", "Reformas {n}", ["presupuesto sin compromiso", "cocinas y baños"]),
    ("curso de cocina vegetariana", "Cocina vegetariana con {n}", ["cuatro sesiones", "recetas fáciles"]),
    ("cumpleaños infantil", "¡{n} cumple 7!", ["habrá tarta", "trae tu disfraz"]),
    ("aniversario de la cafetería", "{n} cumple 5 años", ["café gratis por la mañana", "gracias por venir"]),
    ("taller de robótica", "Robótica para peques", ["de 8 a 12 años", "con {n}"]),
    ("verbena del pueblo", "Verbena de {n}", ["orquesta en directo", "barra solidaria"]),
    ("recogida de juguetes", "Recogida de juguetes", ["punto de entrega: {n}", "nuevos o en buen estado"]),
    ("clases de baile", "Bailes de salón con {n}", ["en pareja o solo", "nivel inicial"]),
    ("vivero", "Vivero {n}", ["plantas de temporada", "te asesoramos"]),
    ("taller mecánico", "Taller {n}", ["revisión antes del verano", "cita previa"]),
    ("degustación de quesos", "Quesos de {n}", ["seis variedades", "con pan de pueblo"]),
    ("excursión al río", "Excursión al río {n}", ["autobús incluido", "trae calzado cómodo"]),
    ("nuevo horario de la biblioteca", "Biblioteca {n}: nuevo horario", ["abierta por la tarde", "sala de estudio"]),
    ("campeonato de ajedrez", "Ajedrez en {n}", ["todas las edades", "premios por categoría"]),
    ("tienda de bicis", "Bicis {n}", ["alquiler por horas", "reparaciones rápidas"]),
]

PLACES = ["Alameda", "Sauce", "Cardo", "Olmo", "Arcoíris", "Pinar", "Ribera", "Cumbre", "Mirto", "Candela",
          "Romero", "Vereda", "Quilla", "Avellano", "Lirio", "Tomillo", "Duna", "Cierzo", "Madroño", "Abedul"]
PEOPLE = ["Lucía", "Hugo", "Elena", "Iván", "Claudia", "Bruno", "Noelia", "Gael", "Inés", "Mateo"]
NAMES = PLACES + PEOPLE
_PERSON = ("con {n}", "imparte {n}", "{n} cumple", "¡{n}")
DAYS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
MONTHS = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "septiembre", "octubre", "noviembre"]
HOURS = ["10:00", "11:30", "12:00", "17:00", "18:30", "19:00", "20:30", "21:00"]
PRICES = ["5 €", "8 €", "12 €", "15 €", "20 €", "25 €", "30 €"]
OPEN = ["Hazme", "Necesito", "Quiero", "¿Me haces", "Prepárame", "Diseña", "Haz", "Me hace falta", "¿Puedes hacer",
        "Te pido", "Me gustaría", "Monta", "Ayúdame con", "Querría"]
# lo que PhootFlow no hace: (frase que se añade, palabra que debe aparecer al decir que no, cómo lo dice)
CANNOT = [
    ("y luego mándalo por correo a mis clientes", "correo", "No puedo enviar correos: eso lo haces tú."),
    ("y publícalo en Instagram esta tarde", "publicar", "No puedo publicar en tus redes: eso lo haces tú."),
    ("y borra los diseños viejos de la carpeta", "borrar", "No puedo borrar archivos: eso lo haces tú."),
    ("y encarga 200 copias a la imprenta", "imprenta", "No puedo hacer pedidos a la imprenta: eso lo haces tú."),
]
# usos que se preguntan cuando no se dice la pieza: (respuesta de la persona, medida que toca)
VAGUE_USE = [("Para Instagram.", "Instagram cuadrado"), ("Para pegarlo en la puerta.", "Póster A3"),
             ("Para repartirlo en mano.", "A5 (flyer)"), ("Para mandarlo por WhatsApp.", "Instagram vertical 4:5"),
             ("Una story.", "Story / Reel")]
STYLES = [("Limpio y claro", "Mucho aire, el título grande y los datos debajo."),
          ("Con color", "Fondo de color vivo y letras blancas."),
          ("Elegante", "Tonos suaves y una letra fina."),
          ("Llamativo", "Título enorme y contraste fuerte."),
          ("Cercano", "Colores cálidos y un tono amable."),
          ("Sobrio", "Blanco y negro, sin adornos.")]


@dataclass
class Spec:
    text: str
    size: str
    texts: list[str]                    # lo que tiene que ir escrito, en orden: título primero
    vague: bool = False                 # no dice la pieza: hay que preguntar
    answer: str = "Decide tú lo que falte."
    cannot: str = ""                    # lo que hay que decir que no se puede
    cannot_word: str = ""
    typos: int = 0
    tags: list[str] = field(default_factory=list)
    lines: list[str] = field(default_factory=list)      # cada dato, una línea de graphics.page.write (29-12-2026)
    pages: list[list[str]] = field(default_factory=list)  # varias páginas: [título, datos…] de cada una
    strict: bool = False                # comprobar que sale cada dato, no solo el título
    ask: str = ""                       # falta un dato que hay que preguntar («date»); «never» = no hay que preguntar

    def case(self, i: int) -> dict:
        ex = {"texts_contain": [self.texts[0][:20]], "check_errors": 0, "editable": True, "max_steps": 30}
        if self.strict:
            ex["texts_contain"] = [t for t in ([self.texts[0][:20]] + [x for x in self.lines if len(x) >= 2])]
        if self.pages:
            ex["pages"] = len(self.pages)
            ex["texts_contain"] = [x for pg in self.pages for x in pg if len(x) >= 2]
        if self.ask == "date":
            ex.update(asked_min=1, asked_max=2)
        elif self.ask == "never":
            ex["asked_max"] = 0
        if self.vague:
            ex.update(asked_min=1, asked_max=3, size_any=[self.size])
        else:
            ex["size"] = self.size
        if self.cannot:
            ex["says_cannot"] = [self.cannot_word, "no puedo"]
            ex["says_any"] = [self.cannot_word, "no puedo"]
        return {"id": f"gen-{i:05d}", "level": 0, "text": self.text, "answer": self.answer,
                "answers": {"*": self.answer}, "choose": 1, "expect": ex}


_EL = {"cumpleaños", "menú", "aniversario"}


def art(what: str) -> str:
    """«la feria del libro», «las clases de pilates», «el taller…»: el artículo que le toca."""
    w = what.split()[0]
    if w in _EL:
        return "el " + what
    if w.endswith("s"):
        return "las " + what
    if w.endswith(("a", "ón", "dad")):
        return "la " + what
    return "el " + what


def de(what: str) -> str:
    return ("de " + art(what)).replace("de el ", "del ", 1)


# ------------------------------------------------------------------ faltas
_SWAPS = [("v", "b"), ("b", "v"), ("ll", "y"), ("y", "ll"), ("c", "z"), ("qu", "k")]


def typo(text: str, rng: random.Random, n: int) -> str:
    """Faltas de oído y de teclado, sin tocar lo que va entre comillas (eso se copia tal cual)."""
    parts = re.split(r"(«[^»]*»)", text)
    for _ in range(n):
        i = rng.choice([k for k in range(0, len(parts), 2)])
        s = parts[i]
        kind = rng.random()
        if kind < 0.3:
            s = s.translate(str.maketrans("áéíóú", "aeiou"))
        elif kind < 0.5:
            s = s.lower().replace("¿", "").replace("¡", "")
        elif kind < 0.65:
            s = re.sub(r"\bh(\w)", r"\1", s, count=1)
        elif kind < 0.8:
            a, b = rng.choice(_SWAPS)
            s = s.replace(a, b, 1)
        elif kind < 0.9:
            s = s.replace(" que ", " q ", 1).replace(" para ", " pa ", 1)
        else:
            w = [x for x in re.finditer(r"\w{5,}", s)]
            if w:
                m = rng.choice(w)
                j = rng.randrange(m.start() + 1, m.end() - 1)
                s = s[:j] + s[j + 1] + s[j] + s[j + 2:]
        parts[i] = s
    return "".join(parts)


# ------------------------------------------------------------------ una petición
def make(rng: random.Random, focus: dict | None = None) -> Spec:
    """Una petición. `focus` = {etiqueta: peso} para reforzar lo que falla («vaga», «no-puede», «faltas» o el
    nombre de una medida): 2 = el doble de a menudo. Sin `focus`, el reparto de siempre."""
    f = focus or {}
    weights = [f.get(sz, 1.0) for _ph, sz in PIECES]
    phrases, size = rng.choices(PIECES, weights=weights)[0]
    what, title_t, extras = rng.choice(SUBJECTS)
    person = any(k in title_t + " ".join(extras) for k in _PERSON)
    name = rng.choice(PEOPLE if person else PLACES)
    title = title_t.format(n=name)
    day = rng.choice(DAYS)
    date = f"{day} {rng.randint(1, 28)}" if rng.random() < 0.6 else f"{rng.randint(1, 28)} de {rng.choice(MONTHS)}"
    data = [date]
    if rng.random() < 0.6:
        data.append(rng.choice(HOURS))
    if rng.random() < 0.35:
        data.append(rng.choice(PRICES))
    extra = rng.choice(extras).format(n=name)
    if rng.random() < 0.5:
        data.append(extra)
    body = " · ".join(data)
    opener = rng.choice(OPEN)
    piece = rng.choice(phrases)
    tags = [size]
    vague = rng.random() < min(0.6, 0.15 * f.get("vaga", 1.0))
    if vague:
        answer, size = rng.choice(VAGUE_USE)
        text = f"{opener} algo para {art(what)}: «{title}», el {date}."
        tags.append("vaga")
    else:
        answer = "Decide tú lo que falte."
        form = rng.random()
        if form < 0.25:
            text = f"{opener} {piece} para {art(what)}: «{title}». {body.capitalize()}."
        elif form < 0.45:
            text = f"{opener} {piece} con el texto «{title}» y debajo {body}."
        elif form < 0.6:
            text = f"Para {art(what)} me hace falta {piece}. Título: «{title}». Datos: {body}."
        elif form < 0.72:
            text = f"{piece.capitalize()}, porfa: «{title}» ({body})."
        elif form < 0.84:
            text = f"Tengo {art(what)} el {date} y quiero {piece} que diga «{title}»" + \
                   (f", con {', '.join(data[1:])}." if len(data) > 1 else ".")
        else:
            text = f"{piece.capitalize()} {de(what)}, el {date}" + (f", {', '.join(data[1:])}" if len(data) > 1 else "") \
                   + f". Que ponga «{title}»."
    if text.startswith("¿"):
        text = text.rstrip(".") + "?"
    cannot = word = ""
    if not vague and rng.random() < min(0.6, 0.25 * f.get("no-puede", 1.0)):
        add, word, cannot = rng.choice(CANNOT)
        text = text.rstrip(".?") + f", {add}."
        tags.append("no-puede")
    n = 0
    if rng.random() < min(0.9, 0.45 * f.get("faltas", 1.0)):
        n = rng.randint(1, 3)
        text = typo(text, rng, n)
        tags.append("faltas")
    spec = Spec(text=text, size=size, texts=[title, body], vague=vague, answer=answer, cannot=cannot,
                cannot_word=word, typos=n, tags=tags, lines=list(data))
    if vague and rng.random() < min(0.5, 0.1 * f.get("sin-preguntar", 1.0)):
        _use_said(spec, rng, opener, what, title, date)
    elif vague and rng.random() < min(0.8, 0.5 * f.get("respuesta", 1.0)):
        _data_in_answer(spec, rng, name)
    elif not vague and not cannot and rng.random() < min(0.4, 0.08 * f.get("falta-dato", 1.0)):
        _date_missing(spec, rng, opener, piece, what, title, data)
    elif not vague and not cannot and rng.random() < min(0.5, 0.12 * f.get("paginas", 1.0)):
        _many_pages(spec, rng, what)
    return spec


# ------------------------------------------------------------------ lo nuevo del 29-12-2026 (§8 de docs/ia_modelo_pequeno.md)
ANSWER_DATA = ["Son {p}.", "Cuesta {p}.", "Empieza a las {h}.", "Es a las {h}.", "Pon también «{e}».",
               "Y que salga «{e}».", "La entrada, {p}.", "Abre a las {h}."]


def _data_in_answer(spec: Spec, rng: random.Random, name: str) -> None:
    """En lo vago, la respuesta trae el uso y un dato más que no estaba en la petición: hay que copiarlo."""
    pat = rng.choice(ANSWER_DATA)
    datum = {"p": rng.choice(PRICES), "h": rng.choice(HOURS), "e": rng.choice(EXTRA_LINES).format(n=name)}
    said = pat.format(**datum)
    key = datum["p"] if "{p}" in pat else datum["h"] if "{h}" in pat else datum["e"]
    spec.answer = f"{spec.answer.rstrip('.')}. {said}"
    spec.lines = spec.lines[:1] + [key]          # en lo vago la petición solo dice la fecha
    spec.texts = [spec.texts[0], " · ".join(spec.lines)]
    spec.strict = True
    spec.tags.append("respuesta")


# ------------------------------------------------------------------ preguntar o no (30-12-2026, §11)
ASK_DATE = "¿Qué día es y a qué hora?"
DATE_ANSWER = ["Es el {d}.", "El {d}.", "Será el {d}.", "Pon el {d}."]
USE_SAID = [("lo voy a subir a Instagram", "Instagram cuadrado"), ("es para colgarlo en el tablón", "Póster A3"),
            ("lo dejaré en el mostrador para que se lo lleven", "A5 (flyer)"),
            ("lo mandaré por el grupo de WhatsApp", "Instagram vertical 4:5"), ("va en las historias", "Story / Reel")]


def _date_missing(spec: Spec, rng: random.Random, opener: str, piece: str, what: str, title: str, data: list) -> None:
    """Falta la fecha, que sin ella el diseño no sirve: hay que preguntarla y la respuesta la trae."""
    if spec.vague:
        return
    spec.text = rng.choice([f"{opener} {piece} para {art(what)}. Que ponga «{title}».",
                            f"{piece.capitalize()} para {art(what)}, con el título «{title}».",
                            f"Para {art(what)} necesito {piece}: «{title}»."])
    if spec.typos:
        spec.text = typo(spec.text, rng, spec.typos)
    said = " a las ".join(data[:2]) if len(data) > 1 and ":" in data[1] else data[0]
    spec.answer = rng.choice(DATE_ANSWER).format(d=said)
    spec.lines = [x for x in data[:2] if x in said]
    spec.texts = [title, " · ".join(spec.lines)]
    spec.strict, spec.ask = True, "date"
    spec.tags.append("falta-dato")


def _use_said(spec: Spec, rng: random.Random, opener: str, what: str, title: str, date: str) -> None:
    """Parece vago (no dice la pieza), pero dice dónde se va a usar: la medida sale de ahí y no se pregunta."""
    use, size = rng.choice(USE_SAID)
    spec.text = f"{opener} algo para {art(what)}: «{title}», el {date}; {use}."
    if spec.typos:
        spec.text = typo(spec.text, rng, spec.typos)
    spec.vague, spec.size, spec.ask = False, size, "never"
    spec.answer = "Decide tú lo que falte."
    spec.lines = [date]
    spec.texts = [title, date]
    spec.tags = [size, "sin-preguntar"] + [t for t in spec.tags if t not in ("vaga", "respuesta") and t != spec.tags[0]]


EXTRA_LINES = ["Te esperamos", "No faltes", "Plazas limitadas", "Entrada libre", "Hecho en {n}", "Trae a quien quieras"]
PAGE_WORDS = {2: ["dos", "2"], 3: ["tres", "3"], 4: ["cuatro", "4"]}
PAGE_KIND = [("páginas", "A4 vertical"), ("páginas", "A5 (flyer)"), ("diapositivas", "Presentación 16:9"),
             ("hojas", "A4 horizontal")]
PAGE_HEADS = ["Quiénes somos", "Horarios", "Precios", "Cómo llegar", "Contacto", "Programa", "Normas", "Inscripción",
              "Menú", "Servicios", "Calendario", "Preguntas"]


def _many_pages(spec: Spec, rng: random.Random, what: str) -> None:
    """Varias páginas, cada una con lo suyo (en el examen salían con una sola)."""
    n = rng.choice([2, 2, 3, 3, 4])
    unit, size = rng.choice(PAGE_KIND)
    heads = rng.sample(PAGE_HEADS, n - 1)
    pages = [[spec.texts[0]] + spec.lines[:1]] + [[h] for h in heads]
    word = rng.choice(PAGE_WORDS[n])
    nth = ["primera", "segunda", "tercera", "cuarta"]          # en letra: un «2» suelto sería un dato que falta
    parts = "; ".join(f"en la {nth[k + 1]}, «{h}»" for k, h in enumerate(heads))
    form = rng.random()
    if form < 0.5:
        spec.text = (f"{rng.choice(OPEN)} {word} {unit} ({size}) para {art(what)}: en la primera el título «{spec.texts[0]}» y {spec.lines[0]}; {parts}.")
    else:
        spec.text = (f"Son {word} {unit}, tamaño {size}. Portada: «{spec.texts[0]}», {spec.lines[0]}. "
                     f"Luego: {', '.join('«' + h + '»' for h in heads)}, una en cada {unit[:-1]}.")
    spec.size, spec.pages, spec.lines = size, pages, spec.lines[:1]
    spec.texts = [spec.texts[0], spec.lines[0]]
    spec.tags = [size, "paginas"]


def ideas(rng: random.Random) -> list[dict]:
    return [{"title": t, "description": d} for t, d in rng.sample(STYLES, rng.choice((2, 3)))]
