"""Los datos literales de un encargo: lo que la persona escribió y tiene que salir tal cual en el diseño (nombres,
precios, fechas, horas, teléfonos, webs, lo que va entre comillas y las listas tras dos puntos). Sin modelo y sin Qt.

`extract(texto)` → `[Literal]`; `missing(literales, textos_del_diseño)` → los que no están. Cada literal se busca por
sus partes que importan (`keys`): el número de un precio («35 euros» vale con «35 €»), las cifras de un teléfono, las
palabras con contenido de un nombre o de una frase. Reglas generales, nunca casos sueltos: lo usan el encargo de
cualquier módulo y cualquier modelo (D-424). Si una regla se equivoca, el encargo lo rechaza como mucho dos veces
(`errand.DATA_TRIES`): un falso aviso no puede impedir terminar.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

MONTHS = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "setiembre",
          "octubre", "noviembre", "diciembre")
DAYS = ("lunes", "martes", "miercoles", "jueves", "viernes", "sabado", "domingo")
# Palabras con mayúscula que no son datos de la persona: formatos, redes y lo que empieza una frase de encargo.
NOT_NAMES = {
    "a3", "a2", "a4", "a5", "a6", "a1", "dl", "pdf", "png", "jpg", "svg", "instagram", "linkedin", "youtube",
    "facebook", "pinterest", "whatsapp", "tiktok", "twitter", "x", "google", "story", "reel", "post", "banner", "web",
    "un", "una", "unos", "unas", "el", "la", "los", "las", "con", "para", "por", "de", "del", "en", "y", "o", "que", "quiero",
    "necesito", "haz", "hazme", "hacer", "crea", "creame", "diseña", "diseñame", "prepara", "preparame", "pon", "algo",
    "cartel", "flyer", "folleto", "tarjeta", "postal", "invitacion", "certificado", "menu", "lamina", "portada",
    "cabecera", "miniatura", "presentacion", "diapositivas", "curriculum", "logo", "imagen", "foto", "fotos", "es",
    "se", "mi", "mis", "tu", "su", "sus", "nuestro", "nuestra", "lo", "le", "me", "nos", "este", "esta", "ese", "esa",
    "hola", "gracias", "vale", "si", "no", "sí", "también", "tambien", "ademas", "además", "luego", "despues", "después",
    "horizontal", "vertical", "cuadrado", "cuadrada", "nuevo", "nueva", "gran", "feliz",
} | set(MONTHS) | set(DAYS)
CONNECT = {"de", "del", "la", "las", "los", "y", "el", "e", "da", "do", "van", "von"}
SIZE_UNITS = r"(?:px|mm|cm|m|pulgadas|in|ppp|dpi|segundos|seg|s|p[aá]ginas|diapositivas|caras|copias)"
STOP = {"de", "del", "la", "las", "los", "el", "y", "e", "o", "a", "en", "con", "para", "por", "un", "una", "al",
        "lo", "su", "sus", "que", "se", "desde", "hasta", "todo", "toda"}


@dataclass(frozen=True)
class Literal:
    text: str          # tal como lo escribió la persona
    kind: str          # quote, price, time, date, phone, web, name, number, item
    keys: tuple        # lo que tiene que aparecer (normalizado)


def norm(s: str) -> str:
    """Minúsculas, sin tildes, «€» como palabra y espacios simples."""
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode("ascii").lower()
    s = s.replace("€", " euros ").replace("eur ", " euros ")
    return re.sub(r"\s+", " ", s).strip()


def fold(s: str) -> str:
    """Minúsculas y sin tildes, con la misma longitud (las posiciones valen para el texto original)."""
    return "".join(unicodedata.normalize("NFKD", ch).encode("ascii", "ignore").decode("ascii")[:1] or ch
                   for ch in str(s).lower())


def _num_keys(n: str) -> tuple:
    n = n.strip()
    return (n.replace(".", ",") if re.fullmatch(r"\d+[.,]\d{1,2}", n) else n,)


def _words(s: str) -> tuple:
    """Las palabras con contenido (de 3 letras o más, o números)."""
    return tuple(w for w in re.findall(r"[a-z0-9]+(?:[.,:][0-9]+)?", norm(s)) if w not in STOP and (len(w) >= 3 or w.isdigit()))


ARTICLES = {"un", "una", "unos", "unas", "el", "la", "los", "las"}
FORMATS = {"story", "stories", "reel", "post", "cartel", "flyer", "folleto", "banner", "portada", "miniatura",
           "postal", "tarjeta", "instagram", "facebook", "linkedin", "youtube", "tiktok", "whatsapp", "pinterest",
           "pdf", "a3", "a4", "a5", "a6", "diapositiva", "diapositivas", "pagina", "paginas", "version"}
LONG_QUOTE = 9         # palabras: una cita más larga vale con el 80 % de sus palabras (se puede partir en dos textos)


def extract(text: str) -> list[Literal]:
    """Los datos literales de un texto de la persona, sin repetir. Primero las listas tras dos puntos (cada parte con
    sus datos: un teléfono de la lista se sigue buscando por sus cifras), luego lo demás."""
    t = str(text or "")
    out: list[Literal] = []
    for m in re.finditer(r"(?<!\d):(?!\d)\s*([^:.\n«»\"]{3,400})", t):       # no los dos puntos de una hora
        parts = [p.strip(" .;") for p in re.split(r"(?<!\d),|,(?!\d)|\s+y\s+", m.group(1)) if p.strip(" .;")]
        if len(parts) < 3:
            continue
        for p in parts:
            ws = norm(p).split()
            if not ws or ws[0] in ARTICLES or set(ws) & FORMATS:
                continue
            found = _basic(p)
            rest = p
            for lit in found:
                rest = rest.replace(lit.text, " ")
                if not any(x.keys == lit.keys for x in out):
                    out.append(lit)
            left = tuple(w for w in _words(rest) if not any(w in x.keys for x in found))
            if left and len(left) <= 5 and not any(x.keys == left[:3] for x in out):
                out.append(Literal(p, "item", left[:3]))
        t = t[:m.start(1)] + " " * len(m.group(1)) + t[m.end(1):]          # lo de la lista no se vuelve a leer
    for lit in _basic(t):
        if not any(x.keys == lit.keys for x in out):
            out.append(lit)
    return out


def _basic(text: str) -> list[Literal]:
    t = str(text or "")
    out: list[Literal] = []
    taken: list[tuple[int, int]] = []

    def add(start, end, lit):
        if any(not (end <= a or start >= b) for a, b in taken):
            return
        taken.append((start, end))
        if lit.keys and all(lit.keys) and not any(x.keys == lit.keys for x in out):
            out.append(lit)

    for m in re.finditer(r"«([^»]{1,200})»|“([^”]{1,200})”|\"([^\"]{1,200})\"", t):
        q = next(g for g in m.groups() if g is not None).strip()
        if q:
            add(m.start(), m.end(), Literal(q, "quote", _words(q) or (norm(q),)))
    f = fold(t)
    for m in re.finditer(r"\ba las (\d{1,2})(?![\d:.])(\s+de la (?:tarde|noche))?", f):
        h = int(m.group(1))
        alt = f"{h}|{h + 12}" if 1 <= h <= 11 else str(h)              # «a las 6 de la tarde» vale como 18:00
        add(m.start(), m.end(), Literal(t[m.start():m.end()], "time", (alt,)))
    for m in re.finditer(r"(?<![\w.,])(\d{1,5}(?:[.,]\d{1,2})?)\s*(?:€|euros?\b|eur\b)", t, re.I):
        add(m.start(), m.end(), Literal(m.group(0), "price", _num_keys(m.group(1))))
    for m in re.finditer(r"(?<!\d)(?:\+?\d{2}\s?)?\d{3}[\s.]?\d{2,3}[\s.]?\d{2,3}(?:[\s.]?\d{2})?(?!\d)", t):
        digits = re.sub(r"\D", "", m.group(0))
        if len(digits) >= 9:
            add(m.start(), m.end(), Literal(m.group(0), "phone", (digits,)))
    for m in re.finditer(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b|\b(?:https?://)?(?:www\.)?[\w-]+(?:\.[\w-]+)*\.(?:es|com|org|net|eu|info|cat|gal|eus|shop|studio|art)\b(?:/[\w/-]*)?", t, re.I):
        add(m.start(), m.end(), Literal(m.group(0), "web", (norm(m.group(0)),)))
    for m in re.finditer(r"(?<![\d:])([01]?\d|2[0-3])[:.h]([0-5]\d)(?!\d)", t):
        add(m.start(), m.end(), Literal(m.group(0), "time", (f"{int(m.group(1))}:{m.group(2)}",)))
    month = "|".join(MONTHS)
    for m in re.finditer(rf"(?<!\d)(\d{{1,2}})\s+de\s+({month})\b", f):
        add(m.start(), m.end(), Literal(t[m.start():m.end()], "date", (m.group(1), m.group(2))))
    for m in re.finditer(rf"\b(?:{'|'.join(DAYS)})\s+(\d{{1,2}})\b", f):
        add(m.start(), m.end(), Literal(t[m.start():m.end()], "date", (m.group(1),)))
    for m in re.finditer(r"\b(?:el|del|dia)\s+(\d{1,2})\b(?!\s*(?:[x×]|%|" + SIZE_UNITS + r"\b))", f):
        if 1 <= int(m.group(1)) <= 31:
            add(m.start(), m.end(), Literal(t[m.start():m.end()], "date", (m.group(1),)))
    # números sueltos con lo que cuentan (20 horas, 18 grupos, 10 km, cumple 40, número 12, episodio 7)
    for m in re.finditer(r"(?<![\w.,:×x])(?<![x×] )(\d{1,4}(?:[.,]\d+)?)(?![\w.,:]*\d)(?!\s*(?:[x×]\s*\d|%|" + SIZE_UNITS + r"\b))", t):
        before = t[max(0, m.start() - 2):m.start()]
        if re.search(r"[A-Za-z]$", before):           # A3, A4…
            continue
        add(m.start(), m.end(), Literal(m.group(0), "number", _num_keys(m.group(1))))
    # nombres: palabras con mayúscula (no al empezar una frase salvo si son dos o más seguidas)
    for m in re.finditer(r"(?:[A-ZÁÉÍÓÚÑÜ][\wáéíóúñü'-]+)(?:\s+(?:(?:de|del|la|las|los|y|el|e)\s+)?[A-ZÁÉÍÓÚÑÜ][\wáéíóúñü'-]+)*", t):
        name = m.group(0)
        ws = [w for w in name.split() if norm(w) not in CONNECT]
        ws = [w for w in ws if norm(w) not in NOT_NAMES]
        if not ws:
            continue
        start_of_sentence = m.start() == 0 or re.search(r"[.!?¿¡:;\n]\s*$", t[:m.start()])
        if start_of_sentence and len(ws) < 2:
            continue
        clean = " ".join(ws)
        add(m.start(), m.end(), Literal(clean, "name", _words(clean)))
    return out


def _has(key: str, hay: str, digits: str) -> bool:
    if key.isdigit() and len(key) >= 7:
        return key in digits
    if re.fullmatch(r"\d+(?:,\d+)?", key) or re.fullmatch(r"\d+:\d\d", key):
        alt = key.replace(",", "[.,]")
        if ":" in key:
            h, mm = key.split(":")
            alt = rf"0?{h}[:.h]{mm}" + (rf"|0?{h}\s*h\b" if mm == "00" else "")
        return re.search(rf"(?<![\d]){alt}(?![\d])", hay) is not None
    return re.search(rf"(?<![a-z0-9]){re.escape(key)}(?![a-z0-9])", hay) is not None


def missing(lits: list[Literal], texts: list[str]) -> list[Literal]:
    """Los literales que no aparecen en los textos del diseño (en cualquier forma razonable)."""
    hay = norm(" ".join(str(x) for x in texts))
    digits = re.sub(r"\D", "", hay)
    def ok(lit):
        got = [any(_has(a, hay, digits) for a in k.split("|")) for k in lit.keys]
        if lit.kind == "quote" and len(lit.keys) > LONG_QUOTE:
            return sum(got) >= 0.8 * len(got)
        return all(got)
    return [lit for lit in lits if not ok(lit)]


def from_person(texts: list[str]) -> list[Literal]:
    """Todo lo que ha dicho la persona (el encargo y sus respuestas), sin repetir."""
    out: list[Literal] = []
    for t in texts:
        for lit in extract(t):
            if not any(x.keys == lit.keys for x in out):
                out.append(lit)
    return out
