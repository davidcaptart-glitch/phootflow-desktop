"""El usuario a la vista (D-447/D-448, lámina Usuario; sin Qt): lo que enseñan el botón de arriba a la derecha y su
menú. Lee archivos (licencia, almacenamiento, la cola de copias), así que la ventana lo llama siempre en un hilo.

    U.snapshot(cfg_dir, name="Ana", offline=False) -> Snapshot(name, initial, sub, dot, rows, account)

Sin servidor de cuentas enseña la licencia, la nube y las copias; nunca una entrada que no haga nada. Con servidor,
además, la persona de `cuenta_phootflow`. Cambiar de usuario solo existe si lo ofrece `storage.people` (`people()`)."""
from __future__ import annotations

import os
import time
from dataclasses import dataclass, field

OK, WARN, OFF = "ok", "warn", "off"          # verde · ámbar · gris
NO_SERVER, SIGNED_OUT, SIGNED_IN, REVOKED = "no_server", "signed_out", "signed_in", "revoked"
MONTHS = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
          "noviembre", "diciembre")


@dataclass
class Row:
    kind: str                 # licence | cloud | copies
    dot: str
    title: str
    sub: str
    link: str = ""            # texto del enlace de la derecha («Ver ›»); vacío = no hay


@dataclass
class Snapshot:
    name: str = ""
    sub: str = ""
    dot: str = OFF
    rows: list = field(default_factory=list)
    account: str = NO_SERVER
    pending: int = 0

    @property
    def initial(self) -> str:
        return initials(self.name)


SMALL_WORDS = {"de", "del", "la", "las", "los", "el", "y", "e", "i", "da", "do", "dos", "van", "von"}


def initials(name: str) -> str:
    """Nombre y apellido (D-537): «Ana Ribera» y «Ana de la Ribera» → «AR», «Ana María Ribera López» → «AR»; solo el nombre, la suya."""
    ws = [w for w in name.split() if any(c.isalnum() for c in w)]
    ws = [w for w in ws if w.lower() not in SMALL_WORDS] or ws
    pick = ws[:1] + ([ws[2]] if len(ws) >= 4 else ws[1:2])          # con cuatro palabras, dos son el nombre
    return "".join(next(c for c in w if c.isalnum()).upper() for w in pick)


# ------------------------------------------------------------------ su foto o el logo de su estudio (D-537)
IMAGE = os.path.join("usuario", "imagen.png")        # en la carpeta de datos de cada usuario; con modo Nube, va a la suya
IMAGE_PX = 512


def image_path(cfg_dir: str) -> str:
    """Su imagen, o "" si no tiene."""
    p = os.path.join(cfg_dir, IMAGE)
    return p if os.path.isfile(p) else ""


def set_image(cfg_dir: str, src: str) -> str:
    """Guarda una copia pequeña y sin datos de la toma (el original no se toca). Una foto se recorta al centro; un logo —con
    transparencia o muy alargado— entra entero. Lanza OSError o ValueError si no es una imagen."""
    from PIL import Image, ImageOps
    with Image.open(src) as im:
        im.draft("RGB", (IMAGE_PX * 2, IMAGE_PX * 2))
        im = ImageOps.exif_transpose(im)
        im = im.convert("RGBA")
    w, h = im.size
    clear = im.getchannel("A").getextrema()[0] < 250
    if clear or max(w, h) > 1.9 * min(w, h):
        edge = im.getpixel((0, 0))
        back = Image.new("RGBA", (IMAGE_PX, IMAGE_PX), (255, 255, 255, 255) if clear else edge[:3] + (255,))
        im = ImageOps.contain(im, (round(IMAGE_PX * .72),) * 2 if clear else (round(IMAGE_PX * .9),) * 2, Image.LANCZOS)
        back.alpha_composite(im, ((IMAGE_PX - im.width) // 2, (IMAGE_PX - im.height) // 2))
        im = back
    else:
        im = ImageOps.fit(im, (IMAGE_PX, IMAGE_PX), Image.LANCZOS, centering=(.5, .4))          # las caras, algo por encima del centro
    p = os.path.join(cfg_dir, IMAGE)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    im.convert("RGB").save(p + ".tmp", "PNG")
    os.replace(p + ".tmp", p)
    return p


def drop_image(cfg_dir: str) -> None:
    p = image_path(cfg_dir)
    if p:
        os.remove(p)


def day(ts: float, now: float | None = None) -> str:
    t, n = time.localtime(ts), time.localtime(now)
    return f"{t.tm_mday} de {MONTHS[t.tm_mon - 1]}" + (f" de {t.tm_year}" if t.tm_year != n.tm_year else "")


def ago(ts: float, now: float | None = None) -> str:
    now = time.time() if now is None else now
    s = max(0, now - ts)
    if s < 90:
        return "hace un momento"
    if s < 3600:
        return f"hace {round(s / 60)} minutos"
    if s < 86400:
        h = max(1, round(s / 3600))
        return "hace 1 hora" if h == 1 else f"hace {h} horas"
    return "el " + day(ts, now)


def files(n: int) -> str:
    return "1 archivo" if n == 1 else f"{n} archivos"


# ------------------------------------------------------------------ las tres filas
def licence_row(st=None, now: float | None = None) -> Row:
    if st is None:
        import license as LIC
        st = LIC.evaluate()
    if not st.ok:
        return Row("licence", WARN, "Licencia sin activar" if st.codigo == "sin_licencia" else "Revisa tu licencia",
                   st.mensaje)
    if st.gratuita:
        return Row("licence", OK, "Versión gratuita", "Todos los módulos, exportando hasta 2048 px")
    return Row("licence", OK, "Licencia activa",
               f"Sin conexión funciona hasta el {day(st.hasta, now)}" if st.hasta else st.mensaje)


def _drive_connected(cfg_dir: str) -> bool:
    try:
        import drive as D
        return D.Drive(cfg_dir).connected()
    except Exception:  # noqa: BLE001
        return False


def cloud_row(cfg_dir: str, state: dict) -> tuple[Row, bool]:
    """La nube conectada → (fila, ¿hay nube?)."""
    clouds = [a for a in state.get("accounts", []) if a.get("kind") == "cloud"]
    on = _drive_connected(cfg_dir)
    synced = [a["label"] for a in clouds if a.get("provider") == "synced"]
    if on:
        return Row("cloud", OK, "Google Drive", "Conectado" + (f" · también {synced[0]}" if synced else "")), True
    if synced:
        return Row("cloud", OK, synced[0], "Carpeta sincronizada"), True
    if any(a.get("provider") == "gdrive" for a in clouds):
        return Row("cloud", WARN, "Google Drive sin conectar", "Hace falta tu permiso para seguir copiando",
                   "Conectar ›"), True
    return Row("cloud", OFF, "Sin nube", "Todo está solo en este equipo", "Conectar ›"), False


def _mirror():
    """El último repaso del modo Nube, si está en marcha: Result, False = aún no ha terminado el primero, o None."""
    try:
        from storage import cloud_mode as CM
        return None if CM._loop is None else (CM._loop.last or False)
    except Exception:  # noqa: BLE001
        return None


def copies_row(state: dict, offline: bool = False, mirror=None, now: float | None = None) -> Row | None:
    """Cómo van las copias, o None si no hay ninguna copia que enseñar."""
    if not state.get("accounts"):
        return None
    pend, bad = state.get("pending", 0), len(state.get("failed") or [])
    if bad:
        return Row("copies", WARN, f"No se {'ha' if bad == 1 else 'han'} podido copiar {files(bad)}",
                   f"Y faltan {pend} por copiar" if pend else "Mira cuáles y por qué", "Ver ›")
    if pend:
        return Row("copies", OFF if offline else WARN, f"{'Falta' if pend == 1 else 'Faltan'} {files(pend)}",
                   "Se copiarán al volver la conexión" if offline else "Se copian solos, sin parar tu trabajo", "Ver ›")
    if mirror is False:
        return Row("copies", OFF, "Comprobando tu nube…", "Puedes seguir trabajando")
    if mirror is not None and not mirror.ok:
        return Row("copies", OFF if mirror.stopped == "offline" else WARN, "La copia está en pausa",
                   mirror.message or "Seguirá sola")
    if offline:
        return Row("copies", OFF, "Sin conexión", "Lo que hagas se guarda aquí y se copia al volver")
    last = max((a["last"] for a in state["accounts"] if a.get("last")), default=None)
    if last:
        return Row("copies", OK, "Todo copiado", f"Última copia, {ago(last, now)}")
    if mirror is not None:
        return Row("copies", OK, "Todo copiado", "Al día en el último repaso de tu nube")
    return Row("copies", OFF, "Aún no hay copias", "Empiezan al terminar un trabajo")


def missing(cfg_dir: str, limit: int = 500) -> list[tuple[str, str]]:
    """Lo que falta por copiar: [(ruta, por qué)], primero lo que ha fallado."""
    from storage import backup_state as BS
    from storage import sync as SY
    rows = [r for r in BS._queue_rows(cfg_dir) if r["kind"] == "upload"]
    bad = [(r["local_path"], r["error"] or "No se ha podido copiar")
           for r in rows if r["state"] == "failed"]
    return (bad + [(r["local_path"], "En espera") for r in rows if r["state"] in SY.OPEN])[:limit]


def pending_uploads(cfg_dir: str) -> tuple[int, int]:
    """(cuántos archivos faltan por subir a la nube, cuánto ocupan); los discos externos no cuentan."""
    from storage import backup_state as BS
    from storage import config as SC
    from storage import external as EX
    from storage import sync as SY
    disks = {a["id"] for a in SC.load(cfg_dir).get("accounts", []) if a.get("provider") == EX.KIND}
    rows = [r for r in BS._queue_rows(cfg_dir) if r["kind"] == "upload" and r["state"] in SY.OPEN
            and r["account"] not in disks]
    return len(rows), sum(max(0, r["size"] or 0) for r in rows)


# ------------------------------------------------------------------ la persona
def people(cfg_dir: str):
    """El motor de usuarios de `storage` si ya existe y está disponible; si no, None y cambiar de usuario no sale."""
    try:
        from storage import home as H
        from storage import people as PE
        same = os.path.normcase(os.path.abspath(cfg_dir)) == os.path.normcase(os.path.abspath(H.data()))
        return PE if same and PE.available(cfg_dir) else None        # solo con los datos de la persona activa
    except Exception:  # noqa: BLE001
        return None


def unclaimed(cfg_dir: str) -> bool:
    """¿Hay trabajo de antes que nadie ha dicho que sea suyo? También si ya se preguntó a otra persona y dijo que no."""
    from storage import home as H
    PE = people(cfg_dir)
    return bool(PE and not H.users().get("first") and PE.has_work(H.base()))


def when(ts: float, now: float | None = None) -> str:
    """«Entró hoy», «Entró el martes», «Entró el 3 de mayo»."""
    now = time.time() if now is None else now
    t, n = time.localtime(ts), time.localtime(now)
    if t[:3] == n[:3]:
        return "Entró hoy"
    if 0 <= now - ts < 6 * 86400:
        return "Entró el " + ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")[t.tm_wday]
    return "Entró el " + day(ts, now)


def left_to_upload(cfg_dir: str) -> tuple[int, int]:
    """(archivos, bytes) que faltan por subir, contando los cambios del modo Nube. Mira el disco: siempre en un hilo."""
    PE = people(cfg_dir)
    if PE is None:
        return pending_uploads(cfg_dir)
    p = PE.pending(cfg_dir)
    return p["files"], p["bytes"]


def account_state(cfg_dir: str, account=None) -> tuple[str, str, str]:
    """(estado, nombre, correo) de la cuenta PhootFlow; sin servidor configurado, (NO_SERVER, "", "")."""
    import cuenta_phootflow as CP
    try:
        a = account or CP.Account(cfg_dir)
        if not a.enabled():
            return NO_SERVER, "", ""
        st = a.status()
        p = a.person() if st == CP.SIGNED_IN else None
    except Exception:  # noqa: BLE001 - un archivo dañado no deja la barra sin botón
        return NO_SERVER, "", ""
    if st == CP.SIGNED_IN and p is not None:
        return SIGNED_IN, p.name or p.email.split("@")[0], p.email
    return (REVOKED if st == CP.REVOKED else SIGNED_OUT), "", ""


def snapshot(cfg_dir: str, name: str = "", offline: bool = False, *, licence=None, account=None,
             now: float | None = None) -> Snapshot:
    """Todo lo que se enseña, leído del disco y sin red. Lo que no se pueda leer no tumba lo demás."""
    from storage import backup_state as BS
    try:
        state = BS.state(cfg_dir)
    except Exception:  # noqa: BLE001
        state = {}
    try:
        lic = licence_row(licence, now)
    except Exception:  # noqa: BLE001
        lic = Row("licence", WARN, "Licencia", "No se ha podido leer")
    cloud, has = cloud_row(cfg_dir, state)
    copies = copies_row(state, offline, _mirror(), now)
    acc, who, mail = account_state(cfg_dir, account)
    PE = people(cfg_dir) if acc != NO_SERVER else None
    if PE and has and (why := PE.may_upload(cfg_dir)):
        copies = Row("copies", OFF, "Tu nube espera", why)
    rows = [lic, cloud] + ([copies] if copies else [])
    if lic.dot == WARN or cloud.dot == WARN or acc == REVOKED:
        dot = WARN
    elif offline:
        dot = OFF
    else:
        dot = copies.dot if copies else OFF
    sub = {NO_SERVER: "Usuario de este equipo", SIGNED_OUT: "Sin entrar con tu cuenta",
           REVOKED: "Tu sesión ha caducado"}.get(acc, mail)
    pend = sum(a.get("pending", 0) for a in state.get("accounts", []) if a.get("kind") == "cloud")
    return Snapshot(who or name.strip(), sub, dot, rows, acc, pend)


def signature(cfg_dir: str, session_file: str = "cuenta_sesion.bin") -> tuple:
    """Huella barata (solo fechas) para saber si hay que volver a leer."""
    out = []
    for n in ("almacenamiento.json", "drive_token.bin", "cuenta.json", session_file, "licencia.json", IMAGE,
              os.path.join("almacenamiento", "cola.db"), os.path.join("almacenamiento", "cola.db-wal")):
        try:
            s = os.stat(os.path.join(cfg_dir, n))
            out.append((n, s.st_mtime_ns, s.st_size))
        except OSError:
            out.append((n, 0, 0))
    return tuple(out)
