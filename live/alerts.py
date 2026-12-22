"""Las palabras de los avisos del directo (sin Qt). El motor da `kind` y `data`; aquí, qué se lee y qué se puede hacer.

Rojo = hay que hacer algo ya; ámbar = sigue funcionando; gris = lo has decidido tú."""
from __future__ import annotations

from settings_link import tr

RED, AMBER, GREY = "red", "amber", "grey"


def _gb(n) -> str:
    return "?" if n is None else f"{n / 2 ** 30:.1f}".replace(".", ",")


def words(a: dict, status: dict | None = None) -> tuple[str, str, str, list[tuple[str, str]]]:
    """(color, título, texto, [(acción, botón)]) de un aviso de `LiveSession.alert()`."""
    k, d, st = a["kind"], a.get("data") or {}, status or {}
    f, ok = d.get("file") or a.get("about") or "", ("ack", tr("Entendido"))
    if k == "folder_lost":
        if d.get("source"):
            return RED, tr("La tarjeta no responde"), tr("Lo ya copiado está a salvo. Sigue solo cuando vuelva."), [
                ("check", tr("Comprobar")), ok]
        return RED, tr("La carpeta no responde"), tr("Lo que llegue no se ve hasta que vuelva. Lo ya recibido está a salvo."), [
            ("check", tr("Comprobar")), ("folder", tr("Elegir otra"))]
    if k == "disk":
        return RED, tr("Queda poco disco"), tr("{n} GB libres. No se revela nada más hasta que haya sitio.").format(
            n=_gb(st.get("free", d.get("free")))), [("free", tr("Liberar")), ("folder", tr("Otra carpeta"))]
    if k == "damaged":
        return AMBER, tr("Foto dañada"), tr("{f} no se puede leer. El original no se toca.").format(f=f), [
            ("show", tr("Ver")), ("ack", tr("Seguir"))]
    if k == "failed":
        return AMBER, tr("Una foto no se ha podido revelar"), tr("{f}. El original no se toca.").format(f=f), [
            ("retry", tr("Probar otra vez")), ("ack", tr("Seguir"))]
    if k == "aside":
        return AMBER, tr("No se puede leer {f}").format(f=f), tr("Queda apartada. El original no se toca."), [
            ("show", tr("Ver")), ("ack", tr("Seguir"))]
    if k == "paused":
        n = d.get("waiting", 0)
        more = tr("Hay 1 esperando.") if n == 1 else tr("Hay {n} esperando.").format(n=n) if n else ""
        return GREY, tr("En pausa"), (tr("Las fotos se guardan en la carpeta; no se revelan.") + " " + more).strip(), [
            ("resume", tr("Seguir (Espacio)"))]
    if k == "late":
        n = d.get("count", 0)
        return AMBER, tr("Ha llegado 1 foto después de cerrar") if n == 1 else tr(
            "Han llegado {n} fotos después de cerrar").format(n=n), tr("No se revelan ni se entregan hasta que lo decidas."), [
            ("add_late", tr("Añadirlas al evento")), ("leave_late", tr("Dejarlas fuera"))]
    if k == "missing":
        return AMBER, tr("Falta una foto en la carpeta"), tr("{f} ya no está. PhootFlow no la ha movido ni borrado.").format(f=f), [ok]
    if k == "scene":
        return GREY, tr("Parece: {s}").format(s=d.get("scene", "")), tr("Se revela con el estilo básico hasta que elijas uno."), [
            ("style", tr("Elegir estilo")), ok]
    title = {"review": tr("No se puede leer lo decidido en la revisión"), "recovered": tr("Se ha recuperado el directo"),
             "internal": tr("Algo ha fallado; el directo sigue"), "copy": tr("Una foto no se ha podido copiar"),
             "replaced": tr("Ha llegado otra foto con el mismo nombre"), "renamed": tr("Una foto entra con otro nombre"),
             "same_name": tr("Dos fotos con el mismo nombre"), "redone": tr("Ha llegado el RAW: foto rehecha"),
             "faces": tr("Caras del evento")}.get(k, tr("Aviso"))
    return (RED if k == "review" else AMBER if k in ("internal", "copy", "replaced", "recovered") else GREY), title, a.get("text", ""), [ok]
