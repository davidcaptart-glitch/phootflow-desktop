"""Los avisos y los datos del taller dichos en llano (sin Qt): lo que se lee en la ventana. Las cuentas son de `checks` y `shop`."""
from __future__ import annotations

from dataclasses import replace

from textos import coma

from . import checks as C
from . import gems as G
from . import metals as ME
from . import pieces as PC
from . import rings as R
from . import shop as SH

PCT = ("seat", "cover")
# aviso: (título si pasa, título si no se ha podido mirar, medida, por qué)
ISSUE = {
    "band": ("El aro es fino", "Grosor del aro", "Mide", "Se dobla con el uso, y el pulido lo adelgaza más."),
    "prong": ("Las garras son finas", "Grosor de la garra", "Miden", "Pueden no llenarse bien al fundir o abrirse con un golpe."),
    "wall": ("La pared del chatón es fina", "Pared del chatón", "Mide", "Puede no llenarse bien al fundir, y se dobla."),
    "seat": ("La garra se corta mucho", "Cuánto se corta la garra", "Se corta un", "Cuanto más se corta, menos metal sujeta la piedra."),
    "cover": ("La garra tapa poco", "Cuánto tapa la garra", "Tapa un", "Si tapa poco, la piedra se suelta."),
    "gap": ("Las garras están muy juntas", "Hueco entre garras", "Quedan", "Por un hueco estrecho el yeso se rompe al fundir y sale sucio."),
    "air": ("La piedra queda cerca del dedo", "De la piedra al dedo", "Quedan", "Si la punta asoma, pincha y se puede romper."),
    "culet": ("La piedra pincha el dedo", "", "", "La punta sale por dentro del aro. Sube la piedra."),
    "between": ("Muy poco metal entre las gemas", "Metal entre las gemas", "Quedan", "Los granos no agarran bien y una gema puede saltar a la otra."),
    "rim": ("El borde del aro queda fino", "De las gemas al borde", "Quedan", "Un borde fino se abolla y la gema se suelta."),
    "under": ("Poco metal debajo de las gemas", "Metal debajo de las gemas", "Quedan", "El aro se dobla por ahí y la gema salta."),
    "thin": ("Hay algo muy fino", "Grosor del hilo o la chapa", "Mide", "Puede no llenarse bien al fundir, y se dobla."),
    "engrave": ("Poco metal debajo del grabado", "Metal debajo del grabado", "Quedan", "La pieza se dobla o se agujerea por ahí."),
    "touch": ("Se tocan", "", "", "Dos gemas que se tocan se rompen, y sus garras no se pueden cerrar."),
}
# aviso: (lo que va mal, por qué, lo que va bien, por qué, para saber más)
WHY = {
    "band": ("Fino", "Se aplasta al apretar la mano.", "Con cuerpo", "Aguanta el uso de cada día.", "Al pulir se va metal por fuera y por dentro: lo que lleva el cliente es aún más fino."),
    "prong": ("Fina", "El metal se enfría antes de llegar a la punta.", "Con cuerpo", "Se llena entera y aguanta un golpe.", "Quien engasta corta parte de la garra para asentar la piedra: lo que queda es aún menos."),
    "wall": ("Fina", "Se queda a medio llenar o se abolla.", "Con cuerpo", "Se llena y se cierra sin romperse.", "La pared se empuja sobre la piedra al engastar: si es muy fina, se rasga."),
    "seat": ("Muy cortada", "Queda un hilo de metal en el codo.", "Lo justo", "El codo sigue siendo fuerte.", "El corte se hace donde la garra se dobla, que es donde más sufre."),
    "cover": ("Tapa poco", "Un tirón y la piedra sale.", "Bien agarrada", "La punta llega sobre la piedra.", "Tapar más sujeta mejor, pero deja ver menos piedra."),
    "gap": ("Muy juntas", "El yeso de en medio se rompe.", "Con aire", "El yeso aguanta y se puede limpiar.", "Ese hueco también es por donde se pule y se lava el anillo."),
    "air": ("Muy cerca", "La punta roza el dedo.", "Con aire", "El dedo no llega a la piedra.", "Subir la piedra deja pasar más luz, pero engancha más."),
    "culet": ("Asoma", "La punta pincha.", "Dentro", "El dedo no la toca.", "Subir la piedra deja pasar más luz, pero engancha más."),
    "between": ("Sin metal", "No hay de dónde levantar el grano.", "Con metal", "El grano agarra las dos.", "Quien engasta levanta un grano entre cada dos gemas: necesita metal ahí."),
    "rim": ("Fino", "El borde se abolla.", "Con borde", "La gema queda protegida.", "Al pulir se va metal también por los lados."),
    "under": ("Poco", "La punta casi asoma.", "Con metal", "El aro aguanta.", "Cada hueco debilita el aro: con gemas más pequeñas queda más metal."),
    "relief": ("Muy fino", "El pulido se lo come.", "Con relieve", "Se sigue viendo tras pulir.", "Lo que decide es cuánto metal quita tu taller por fuera."),
    "thin": ("Fino", "El metal se enfría antes de llenarlo.", "Con cuerpo", "Se llena entero y aguanta.", "El pulido todavía le quita metal por los dos lados."),
    "chain": ("No pasa", "La cadena no entra por el asa.", "Con aire", "La cadena corre libre.", "Si el hueco es muy grande, la joya baila en la cadena."),
    "end": ("No pasa", "El cierre se queda fuera.", "Pasa entero", "Se puede cambiar de cadena.", "Con el asa sin cerrar, la cadena se pone al montar la pieza."),
    "lean": ("Inclinado", "El peso queda por delante o por detrás.", "Derecho", "La piedra mira al frente.", "Se arregla moviendo el asa hacia donde está el peso."),
    "weight": ("Pesado", "Tira del lóbulo.", "Ligero", "Se lleva todo el día.", "Una pieza hueca o más fina pesa menos; el oro pesa más que la plata."),
    "wrist": ("Justa", "Hay que abrirla cada vez.", "Entra de canto", "Se pone sin doblarla.", "Con la muñeca de lado se entra por su parte más estrecha."),
    "hand": ("No entra", "La mano es más ancha.", "Entra", "Pasa por los nudillos.", "Se mide con el pulgar pegado a la palma."),
    "engrave": ("Poco debajo", "El fondo queda como una lámina.", "Con metal", "Se lee bien y aguanta.", "Al pulir se va metal de la cara, no del fondo: en la pieza de cera se graba eso de más."),
    "engrave_past": ("No cabe", "Se corta en el borde.", "Con aire", "Se lee entero.", "Al cambiar la medida de la joya, lo grabado conserva la suya."),
    "touch": ("Se tocan", "Una rompe a la otra.", "Con aire", "Las garras se pueden cerrar.", "Hace falta sitio para meter la herramienta entre las dos."),
}
DIAL = {"band": "Grosor del aro", "prong": "Grosor de la garra", "wall": "Pared del chatón", "seat": "Cuánto se corta la garra", "cover": "Cuánto tapa la garra",
        "air": "De la piedra al dedo", "culet": "De la piedra al dedo", "between": "Hueco entre gemas", "chain": "Alto del asa", "end": "Alto del asa", "lean": "El asa, delante o detrás", "wrist": "Abertura", "hand": "Holgura"}
METAL = {"gold750y": "oro de 18", "gold750r": "oro rosa de 18", "gold750w": "oro blanco de 18", "gold585y": "oro de 14", "gold585r": "oro rosa de 14",
         "gold585w": "oro blanco de 14", "silver925": "plata", "platinum950": "platino"}


#      aviso que compara dos cosas de la joya, no un límite del taller: (cómo se llama lo que hay, con qué se compara)
OWN = {"chain": ("El hueco del asa", "Tu cadena"), "end": ("El hueco del asa", "Su cierre"), "lean": ("Se inclina", ""), "weight": ("Cada oreja", "Tu tope"),
       "wrist": ("La abertura", "La muñeca, de canto"), "hand": ("Por dentro", "La mano cerrada")}
DO = {"chain": "Agrandar el asa", "end": "Agrandar el asa", "lean": "Ponerlo recto", "wrist": "Abrir más", "hand": "Darle holgura"}


def skin(ring: dict, text: str) -> str:
    """Un anillo toca el dedo; lo demás, la piel."""
    if not PC.ours(ring):
        return text
    for a, b in (("al dedo", "a la piel"), ("del dedo", "de la piel"), ("el dedo", "la piel"), ("El dedo", "La piel")):
        text = text.replace(a, b)
    return text


def metal(mid: str) -> str:
    return METAL.get(mid) or ME.get(mid)["name"].lower()


def dial(code: str) -> str:
    """La medida de la que habla un aviso, para el historial."""
    return DIAL.get(C.base(code)[0], "que quepan las gemas")


def value(code: str, v: float) -> str:
    if C.base(code)[0] in PCT:
        return f"{100 * v:.0f} %"
    if code in ("lean", "weight"):
        return f"{abs(v):.0f}°" if code == "lean" else f"{coma(v):.2f} g"
    return f"{coma(v):.2f} mm"


def who(source: str) -> str:
    """De quién es el límite, sin decir «tu taller» si tu taller no lo ha confirmado."""
    name, _s, rest = source.partition(" · ")
    if rest:
        return f"{name.split(',')[0]} dice (sin confirmar)"
    return "tu taller pide"


def issue(i: C.Issue) -> tuple[str, str]:
    """(título, explicación) de un aviso."""
    code, gid = C.base(i.code)
    if code == "touch":
        return i.text, ISSUE["touch"][3]
    if code in ISSUE and gid:                                  # el de un grupo dice de cuál
        head, more = issue(replace(i, code=code))
        return f"{i.where}: {head[0].lower() + head[1:]}", more
    if i.code not in ISSUE:
        return i.text, i.why + ("." if i.why and not i.why.endswith(".") else "")
    bad, name, how, why = ISSUE[i.code]
    if i.level == C.MISSING:
        return f"{name}: sin comprobar", f"Ahora {how[0].lower() + how[1:]} {value(i.code, i.value)}. Falta el límite de tu taller."
    if i.code == "culet":
        return bad, why
    if i.limit is None or i.level == C.STOP and i.code == "engrave":                                        # así no sale con ningún taller
        return i.text, i.why + "."
    lim = value(i.code, i.limit)
    ask = who(i.source)
    ask = f"{ask} {'hasta ' if i.code == 'seat' else ''}{lim}"
    return bad, f"{how} {value(i.code, i.value)}; {ask}. {why}"


# ---------------------------------------------------------------------------------------------- mi taller
def rows(ring: dict, shop: dict) -> list[tuple[str, list[dict]]]:
    """Los datos del taller por grupos: [(grupo, [{"key", "metal", "label", "unit", "scale", "ask"}])]."""
    now = R.clean(ring)["metal"]
    metals = [now] + [m for m in shop["metals"] if m != now and m in METAL and any(shop["metals"][m].get(k) for k in SH.METAL)]

    def it(key, label, unit, ask, scale=1.0, metal=""):
        return {"key": key, "metal": metal, "label": label, "unit": unit, "scale": scale, "ask": ask}
    melt = [it("shrink", f"Cuánto encoge: {metal(m)}", "%", f"¿Cuánto encoge al fundir: {metal(m)}? (en tanto por ciento)", metal=m) for m in metals]
    melt += [it("polish_out", "Metal que se va por fuera", "mm", "Al repasar y pulir, ¿cuánto metal se va por fuera? (mm)"),
             it("polish_in", "Metal que se va por dentro", "mm", "¿Y por dentro del aro? (mm)"),
             it("extra", "Largo de más en garras y chatón", "mm", "¿Cuánto más largas quieres las garras, para doblarlas y recortarlas? (mm)"),
             it("seat_mode", "El asiento de la piedra", "", "El asiento de la piedra, ¿va hecho en el modelo o lo corta quien engasta?"),
             it("sprue", "Canal por donde entra el metal", "%", "¿Cuánto metal más se lleva el canal por donde entra? (en % del peso de la pieza)"),
             it("loss", "Metal que se pierde", "%", "¿Cuánto metal se pierde y no se recupera? (%)")]
    least = [it("band", "Grosor del aro", "mm", "¿Qué grosor mínimo aceptas en el aro? (mm)"), it("thin", "Un hilo o una chapa", "mm", "¿Qué grosor mínimo en un hilo o una chapa? (mm)"), it("prong", "Garra", "mm", "¿Qué grosor mínimo en una garra? (mm)"),
             it("wall", "Pared del chatón", "mm", "¿Qué pared mínima en un chatón? (mm)"), it("gap", "Hueco entre garras", "mm", "¿Qué hueco mínimo entre garras? (mm)"),
             it("air", "De la piedra al dedo", "mm", "¿Qué distancia mínima de la punta de la piedra al dedo? (mm)"),
             it("seat", "Cuánto se corta la garra, como mucho", "%", "¿Cuánto se puede cortar una garra para el asiento, como mucho? (%)", 100.0),
             it("cover", "Cuánto tapa la garra, como poco", "%", "¿Cuánto tiene que tapar la garra de la corona de la piedra, como poco? (%)", 100.0),
             it("between", "Entre gemas de una hilera", "mm", "En una hilera, ¿cuánto metal mínimo quieres entre gema y gema, y de ellas al borde? (mm)"),
             it("under", "Debajo de una gema de hilera", "mm", "¿Y cuánto metal mínimo debajo de cada gema de una hilera? (mm)")]
    pay = [it("price", f"Precio del metal: {metal(m)}", "€/g", f"¿A cuánto está el gramo de {metal(m)}? (€)", metal=m) for m in metals]
    pay += [it("density", f"Densidad de tu aleación: {metal(m)}", "g/cm³", f"¿Qué densidad tiene tu aleación de {metal(m)}? (g/cm³)", metal=m) for m in metals]
    pay += [it(k, t, "€", f"¿Cuánto cobras por {t[0].lower() + t[1:]}? (€)") for k, t in SH.TARIFFS.items()]
    return [("Al fundir y pulir", melt), ("Lo mínimo que acepta", least), ("Lo que cuesta", pay)]


def needed(ring: dict, shop: dict) -> list[dict]:
    """Lo que hace falta para fundir y revisar **este** anillo y el taller aún no ha dado."""
    r = R.clean(ring)
    by = {"none": (), "prongs": ("prong", "gap", "seat", "cover", "air"), "bezel": ("wall", "air"), "beads": ("between", "under")}
    codes = {c for t in (r["setting"]["type"], *(g.get("setting", {"type": "beads"})["type"] for g in r["groups"])) for c in by[t]}
    want = {"shrink", "polish_out", *(("polish_in", "band") if not PC.ours(r) else ("band",) if r["base"] in PC.RIGID and r["kind"] == "bracelet" else ("thin",)), *codes, *(("extra", "seat_mode") if G.total(r) else ())}
    return [x for _g, xs in rows(ring, shop) for x in xs if x["key"] in want and x["metal"] in ("", r["metal"]) and SH.get(shop, x["key"], x["metal"]) is None]


def shown(x: dict, v) -> str:
    if x["key"] == "seat_mode":
        return SH.SEATS[v].split(":")[0]
    n = 2 if x["unit"] in ("mm", "g/cm³", "€/g") else 1
    s = f"{coma(v * x['scale']):.{n}f}"
    return (s if x["unit"] == "mm" else s.rstrip("0").rstrip(",") if "," in s else s) + " " + x["unit"]


def questions(items: list[dict]) -> str:
    return "Hola. Para preparar una joya necesito que me digas:\n\n" + "\n".join(f"{n}. {x['ask']}" for n, x in enumerate(items, 1)) + "\n\nGracias."
