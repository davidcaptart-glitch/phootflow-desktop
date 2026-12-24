"""CELEBRATION STUDIO, entrega final (fase 5, sin Qt): las fotos acabadas en una carpeta, para el cliente.

- **Qué sale** (`SCOPES`): todas las conservadas, las elegidas o las que ha pedido el cliente (♥ confirmado).
- **Cómo**: una carpeta por momento, en el orden de la historia; a tamaño completo y, si se pide, otra copia para el móvil.
  El acabado es el de `celebration.delivery.finished` (Edits, Studio, la entrega de Events o el revelado de partida); lo que
  Events ya exportó se copia tal cual. Además, el PDF del álbum y un ZIP con todo.
- **Poner al día** no repite lo que no ha cambiado. Nunca pisa un archivo que no hizo esta entrega o que alguien cambió: va
  al lado («-2»). Lo que ya no va se dice en `stale`; `clean` lo manda a la Papelera, solo si sigue intacto.
- **Quién sale**: en la carpeta de este equipo solo se avisa; por Drive vale lo mismo que en la galería
  (`celebration.delivery.plan`): un «no» bloquea y con fotos por revisar no se sube nada.

Los originales no se tocan. Aún no tiene pantalla: la decide David con la lámina `CelebrationEntrega.png`."""
from __future__ import annotations

import errno
import json
import os
import re
import shutil
import time
import zipfile

import celebration.curation as CU
import celebration.delivery as CD
import celebration.model as CM
import portrait.delivery as PD
import workspaces.photo_sessions as PS
from textos import claro, coma

SCOPES = {"all": "Todas las que has conservado", "picked": "Las de «Selección»", "client": "Las que ha pedido el cliente"}
WEB_PX = 2048
MOVES = "pasar.json"                            # qué se iba a poner y dónde, por si se corta al pasarlo
STAGE = ".preparando"                          # la carpeta de al lado donde se hace todo antes de pasarlo
FULL, WEB, ALBUM, LOOSE = "Fotos", "Para el móvil", "Álbum.pdf", "Otras"


def clean_name(s: str) -> str:
    return re.sub(r'[\\/:*?"<>|\x00-\x1f]+', " ", s or "").strip(" .")[:80] or "Sin nombre"


# ------------------------------------------------------------------ qué fotos
def scope_rows(doc: dict, photos: list[dict], assigned: dict, kinds=(), scope: str = "all") -> list[dict]:
    """Las fotos de la entrega en el orden de la historia, con su carpeta en `group`. Las que no están en ningún momento
    van al final, en «Otras»: no se pierde ninguna."""
    if scope not in SCOPES:
        raise ValueError(scope)
    d = dict(doc, selection={p["key"]: "in" for p in photos if p["keep"]}) if scope == "all" else doc
    out = CD.rows(d, photos, assigned, kinds)
    out += [r for i, p in enumerate(CU.loose(d, photos, assigned), 1) if (r := CD.row_of(d, p, "", f"{LOOSE} {i:02d}"))]
    if scope == "client":
        ok = CD.hearts(out)
        out = [r for r in out if r["key"] in ok]
    names = {m["id"]: m["name"] for m in doc["moments"]}
    order: dict = {}
    for r in out:
        n = order.setdefault(r["moment"], len(order) + 1)
        r["group"] = f"{n:02d} {clean_name(names[r['moment']])}" if r["moment"] else LOOSE
    return out


def base_dir(doc: dict) -> str:
    """La carpeta propuesta: junto a las editadas de la primera sesión."""
    root = PS.out_dir(doc["sources"][0]) if doc["sources"] else os.path.join(os.path.expanduser("~"), "Pictures")
    return os.path.join(root, "Entrega final", clean_name(doc["name"]))


def warnings(doc: dict, rows: list[dict]) -> list[str]:
    """Lo que conviene saber antes de entregar. No bloquea nada."""
    out, how = [], [CD.finished(r)[0] for r in rows]
    if how.count("base"):
        out.append(f"{how.count('base')} sin editar todavía: salen con el revelado de partida.")
    if how.count("missing"):
        out.append(f"{how.count('missing')} no se encuentran: ni el original ni su foto editada.")
    here, who = {r["moment"] for r in rows}, doc.get("who") or {}
    import celebration.photos as CPH
    for p in CD.refuses(doc, "mail"):
        ms = CPH.person_moments(doc, p["id"])
        n = sum(who.get(r["key"], {}).get(p["id"], r["moment"] in ms) is True for r in rows) if ms & here or who else 0
        if n:
            out.append(f"{p['name']} no tiene permiso de imagen y puede salir en {n}.")
    return out


# ------------------------------------------------------------------ la carpeta
def _sig(row: dict) -> str:
    from celebration.album import signature
    return signature(row)


def _known(doc: dict) -> dict:
    return {os.path.normcase(f["path"]): f for d in doc["deliverables"] for f in d.get("files") or []}


def _stamp(path: str, **more) -> dict:
    st = os.stat(path)
    return dict(more, path=path, size=st.st_size, mtime=st.st_mtime)


def _bytes(row: dict) -> int:
    how, src = CD.finished(row)
    return os.path.getsize(src) if how == "events" else 0 if how == "missing" else 12_000_000


def _free_space(dest: str) -> int:
    while not os.path.isdir(dest):                                 # la carpeta aún no existe: el disco donde irá
        up = os.path.dirname(dest)
        if up == dest:
            raise PD.NotAllowed("Ese disco no está conectado. Elige otra carpeta.")
        dest = up
    return shutil.disk_usage(dest).free


def outline(rows: list[dict]) -> list[dict]:
    """Las carpetas que quedarán, en su orden: [{name, photos, thumb}]."""
    out: dict = {}
    for r in rows:
        g = out.setdefault(r["group"], {"name": r["group"], "photos": 0, "thumb": r["thumb"]})
        g["photos"] += 1
    return list(out.values())


def last_of(doc: dict, dest: str = "") -> dict | None:
    """La última entrega preparada (en `dest`, si se dice)."""
    return next((d for d in reversed(doc["deliverables"]) if not dest or d.get("dest") == os.path.normpath(dest)), None)


def preview(doc: dict, rows: list[dict], dest: str = "", web: bool = False, pack: bool = False) -> dict:
    """Qué pasaría al preparar, sin escribir ni crear nada: {dest, folders, photos, bytes, free, fits, missing_bytes, new,
    edited (claves), gone (fichas que sobran), touched (archivos que alguien ha cambiado: no se pisan)}. `bytes` es lo que
    falta por escribir, a ojo y por lo alto."""
    dest = os.path.normpath(dest or base_dir(doc))
    root = os.path.normcase(dest) + os.sep
    mine = [f for k, f in _known(doc).items() if k.startswith(root)]
    full = {f["source"]: f for f in mine if f["kind"] == "full" and os.path.exists(f["path"])}
    small = {f["source"]: f for f in mine if f["kind"] == "web" and PD.same_file(f)}
    new, edited, n, total = [], [], 0.0, 0
    for r in rows:
        size, sig, old = _bytes(r), "", full.get(r["key"])
        total += size
        if old is None:
            new.append(r["key"])
        else:
            sig = _sig(r)
            if old.get("sig") != sig:
                edited.append(r["key"])
        if old is None or old.get("sig") != sig or not PD.same_file(old):
            n += size
        if web and (r["key"] not in small or small[r["key"]].get("sig") != (sig or _sig(r))):
            n += size * .15
    keys = {r["key"] for r in rows}
    if pack:
        n += total * (1.15 if web else 1)
    free = _free_space(dest)
    return {"dest": dest, "folders": outline(rows), "photos": len(rows), "bytes": int(n), "free": free, "fits": n <= free,
            "missing_bytes": max(0, int(n) - free), "new": new, "edited": edited,
            "gone": [f for f in mine if f["kind"] == "full" and f["source"] not in keys and os.path.exists(f["path"])],
            "touched": [f["path"] for f in mine if os.path.exists(f["path"]) and not PD.same_file(f)]}


def prepare(cfg: str, doc: dict, rows: list[dict], dest: str = "", web: bool = False, pack: bool = False, album=None,
            profile: dict | None = None, progress=None, cancel=lambda: False) -> dict:
    """Escribe la entrega. {dest, files, zip, new, same, stale, errors, cancelled}. No toca el proyecto: lo apunta
    `record`. Todo se hace aparte, en una carpeta al lado, y pasa a la de verdad de una vez al final: si se para, no cabe
    o algo falla, la carpeta del cliente queda como estaba. Una foto que falla no para las demás. `album` = `celebration.album.Album` para poner también su PDF."""
    if not rows:
        raise PD.NotAllowed("No hay fotos que entregar.")
    dest = os.path.normpath(dest or base_dir(doc))
    pv = preview(doc, rows, dest, web, pack)
    if not pv["fits"]:
        raise PD.NotAllowed(f"No cabe en ese disco: faltan unos {coma(pv['missing_bytes'] / 1e9):.1f} GB. Elige otra carpeta.")
    known, taken = _known(doc), set()
    res = {"dest": dest, "files": [], "zip": "", "new": 0, "same": 0, "stale": [], "errors": [], "cancelled": False}
    sizes = [(FULL, None, 97)] + ([(WEB, WEB_PX, 88)] if web else [])
    total = len(rows) * len(sizes) + bool(album) + bool(pack)
    step = 0

    def tick() -> None:
        nonlocal step
        step += 1
        if progress:
            progress(step, total)

    tmp = dest + STAGE                                            # en el mismo disco: pasarla es cambiarle el nombre
    _settle(tmp, known)                                           # lo que dejara un corte de luz
    os.makedirs(tmp)
    moves: list = []                                              # [(preparado, sitio de verdad)]

    def stage(path: str) -> str:
        part = os.path.join(tmp, f"{len(moves):06d}{os.path.splitext(path)[1]}")
        moves.append((part, path))
        return part

    def drop() -> dict:
        res.update(cancelled=True, files=[], zip="", new=0, same=0)
        return res

    try:
        for r in rows:
            if cancel():
                return drop()
            sig = ""
            for folder, px, q in sizes:
                try:
                    sig = sig or _sig(r)
                    want = os.path.join(dest, folder, r["group"], clean_name(r["stem"]) + ".jpg")
                    path = PD._free(want, known, r["key"], taken)
                    old = known.get(os.path.normcase(path))
                    if old and os.path.exists(path) and old.get("sig") == sig:
                        res["same"] += 1
                        res["files"].append(old)
                    else:
                        part = os.path.join(tmp, "foto.jpg")
                        _render(r, part, px, q)
                        os.replace(part, part := stage(path))
                        res["new"] += 1
                        res["files"].append(dict(_stamp(part, source=r["key"], sig=sig, kind="web" if px else "full"),
                                                 path=path))
                    taken.add(os.path.normcase(path))
                except Exception as e:  # noqa: BLE001 - una foto rota no tumba la entrega
                    if isinstance(e, OSError) and (e.errno == errno.ENOSPC or getattr(e, "winerror", 0) in (39, 112)):
                        raise PD.NotAllowed("El disco se ha llenado. La carpeta queda como estaba: elige otra.") from e
                    res["errors"].append((r["name"], claro(e)))
                tick()
        if album is not None:
            import celebration.album as CA
            import production as PR
            if CA.pdf_blocked():
                raise PD.NotAllowed(CA.pdf_blocked())
            profile = profile or PR.Profiles(cfg).get(PR.spec(album.d).get("profile", PR.GENERIC_ID))
            path = PD._free(os.path.join(dest, ALBUM), known, "album", taken)
            part = stage(path)
            if album.export_pdf(part, profile, lambda _i, _n: not cancel()) is None:
                return drop()
            taken.add(os.path.normcase(path))
            res["files"].append(dict(_stamp(part, source="album", sig="", kind="album"), path=path))
            tick()
        if pack:
            path = PD._free(os.path.join(dest, clean_name(doc["name"]) + ".zip"), known, "zip", taken)
            here = {p: s for s, p in moves}
            part = stage(path)
            if not _zip(part, dest, [(here.get(f["path"], f["path"]), f["path"]) for f in res["files"]], cancel):
                return drop()
            taken.add(os.path.normcase(path))
            res["zip"] = path
            res["files"].append(dict(_stamp(part, source="zip", sig="", kind="zip"), path=path))
            tick()
        if cancel():
            return drop()
        _commit(moves, tmp, known)
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    finally:
        for n in os.listdir(tmp) if os.path.isdir(tmp) else ():     # la lista se queda hasta que se apunte en `record`
            if res["cancelled"] or n != MOVES:
                _drop(os.path.join(tmp, n))
        if res["cancelled"]:
            shutil.rmtree(tmp, ignore_errors=True)
    root = os.path.normcase(dest) + os.sep
    failed = {n for n, _w in res["errors"]}
    res["stale"] = [f for k, f in known.items() if k not in taken and k.startswith(root) and os.path.exists(f["path"])
                    and not failed]                               # con fallos no se sabe qué sobra
    return res


def _render(row: dict, dest: str, px: int | None, q: int) -> None:
    how, src = CD.finished(row)
    if how == "missing":
        raise FileNotFoundError("no está el original ni la foto editada")
    if os.path.isfile(row["path"]):
        PD.render(row, dest, px, q)
    elif px:                                                      # original archivado en el ZIP: queda la entrega de Events
        from PIL import Image, ImageOps

        import jpeg_out as JO
        with Image.open(src) as im:
            im = ImageOps.exif_transpose(im).convert("RGB")
            im.thumbnail((px, px), Image.LANCZOS)
            JO.save(im, dest, quality=q)
    else:
        shutil.copyfile(src, dest)


def _commit(moves: list, tmp: str, known: dict) -> None:
    """Pasa lo preparado a su sitio: todo o nada. Si algo no se deja (un archivo abierto en otro programa, o uno que
    apareció mientras tanto), se deshace lo pasado y la carpeta queda como estaba."""
    done, made = [], []
    rows = [{"part": part, "path": path, "back": os.path.join(tmp, f"antes{n:06d}"), "size": os.path.getsize(part),
             "mtime": os.path.getmtime(part)} for n, (part, path) in enumerate(moves)]
    with open(os.path.join(tmp, MOVES), "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False)
        f.flush()
        os.fsync(f.fileno())
    try:
        for n, (part, path) in enumerate(moves):
            up, new = os.path.dirname(path), []
            while not os.path.isdir(up):
                new.append(up)
                up = os.path.dirname(up)
            for d in reversed(new):
                os.mkdir(d)
                made.append(d)
            back = ""
            if os.path.exists(path):
                old = known.get(os.path.normcase(path))
                if not old or not PD.same_file(old):
                    raise PD.NotAllowed(f"«{os.path.basename(path)}» ha cambiado mientras se preparaba. Vuelve a prepararla.")
                back = os.path.join(tmp, f"antes{n:06d}")
                os.replace(path, back)
            done.append((part, path, back))
            os.replace(part, path)
    except BaseException as e:
        for part, path, back in reversed(done):
            if not os.path.exists(part) and os.path.exists(path):
                os.replace(path, part)
            if back:
                os.replace(back, path)
        for d in reversed(made):
            try:
                os.rmdir(d)
            except OSError:
                pass
        if isinstance(e, OSError):
            raise PD.NotAllowed("No se ha podido escribir en la carpeta: hay algo abierto en otro programa. Ciérralo y "
                                "vuelve a prepararla; ahora está como estaba.") from e
        raise


def _settle(tmp: str, known: dict) -> None:
    """Deshace una entrega que se cortó al pasarla a su sitio y no llegó a apuntarse: lo nuevo se quita (solo si sigue tal
    cual se escribió) y lo de antes vuelve. Sin esto, al repetirla quedarían copias con «-2» en la carpeta del cliente."""
    try:
        with open(os.path.join(tmp, MOVES), encoding="utf-8") as f:
            rows = json.load(f)
    except (OSError, ValueError):
        rows = []
    for x in reversed(rows):
        old = known.get(os.path.normcase(x["path"]))
        if old and PD.same_file(old):                              # apuntado y en su sitio: es lo bueno
            continue
        if not os.path.exists(x["part"]) and PD.same_file(x):
            _drop(x["path"])
        if os.path.exists(x["back"]) and not os.path.exists(x["path"]):
            os.replace(x["back"], x["path"])
    shutil.rmtree(tmp, ignore_errors=True)


def _drop(path: str) -> None:
    try:
        os.remove(path)
    except OSError:
        pass


def _zip(part: str, dest: str, files: list[tuple], cancel) -> bool:
    """`files` = [(dónde está ahora, dónde irá)]."""
    with zipfile.ZipFile(part, "w", zipfile.ZIP_STORED, allowZip64=True) as z:           # los JPG ya van comprimidos
        for now, then in files:
            if cancel():
                return False
            z.write(now, os.path.relpath(then, dest))
    return True


def record(doc: dict, res: dict, scope: str = "all") -> dict | None:
    """Apunta en el proyecto lo que ha quedado escrito: cada archivo, una sola vez."""
    shutil.rmtree(res["dest"] + STAGE, ignore_errors=True)
    if not res["files"]:
        return None
    here = {os.path.normcase(f["path"]) for f in res["files"]}
    last = next((d for d in reversed(doc["deliverables"]) if d.get("dest") == res["dest"]), {})
    for d in doc["deliverables"]:
        d["files"] = [f for f in d.get("files") or [] if os.path.normcase(f["path"]) not in here]
    keep = [f for d in doc["deliverables"] if d.get("dest") == res["dest"] for f in d["files"]]      # lo que sobra, hasta `clean`
    doc["deliverables"] = [d for d in doc["deliverables"] if d.get("dest") != res["dest"]]
    e = {"id": last.get("id") or CM.new_id("e"), "at": time.time(), "scope": scope, "dest": res["dest"], "zip": res["zip"],
         "photos": len({f["source"] for f in res["files"] if f["kind"] == "full"}), "files": list(res["files"]) + keep,
         "ref": last.get("ref", ""), "url": last.get("url", "")}
    doc["deliverables"].append(e)
    return e


def clean(doc: dict, stale: list[dict], send=None) -> dict:
    """Lo que ya no va, a la **Papelera**: solo copias de esta entrega que siguen intactas. {done, kept}."""
    import engine as E
    known = _known(doc)
    go = [f["path"] for f in stale if os.path.normcase(f["path"]) in known and PD.same_file(known[os.path.normcase(f["path"])])]
    if go:
        (send or E.send_to_trash)(go)
    done = [p for p in go if not os.path.exists(p)]
    gone = {os.path.normcase(p) for p in done}
    for d in doc["deliverables"]:
        d["files"] = [f for f in d.get("files") or [] if os.path.normcase(f["path"]) not in gone]
    return {"done": done, "kept": [f["path"] for f in stale if f["path"] not in done]}


# ------------------------------------------------------------------ Drive
def ref_of(doc: dict) -> str:
    return f"{doc['id']}:entrega"


def journal(cfg: str, doc: dict) -> str:
    return os.path.join(cfg, "celebration", "subidas", doc["id"] + ".json")


def link_state(cfg: str, doc: dict, rows: list[dict]) -> dict:
    """Quién falta por contestar y qué no irá en el enlace: {doubt: [(persona, filas)], out: [(fila, motivo)], up}."""
    from collab.transport import resume as RS
    p = CD.plan(cfg, doc, rows, "link")
    return {"doubt": p["doubt"], "out": p["out"], "up": RS.state(journal(cfg, doc))["done"]}


def publish(drive, cfg: str, doc: dict, entry: dict, rows: list[dict], title: str = "", days="default",
            progress=None, cancel=None) -> dict:
    """Sube la entrega ya preparada: las fotos a su tamaño, sin marca, y el PDF del álbum. Vuelve a mirar quién sale. Lo que
    ya no va se quita del enlace antes de subir. `cancel` la para entre dos archivos (`collab.transport.resume.Stopped`);
    parada o cortada, volver a llamar sigue por donde iba, y al ponerla al día solo sube lo que cambia. El enlace de la
    primera vez se crea al final: hasta entonces el cliente no ve nada."""
    from collab.transport import module_share as MS
    p = CD.plan(cfg, doc, rows, "link")
    if p["doubt"]:
        raise PD.NotAllowed([f"Falta decir si {who['name']} sale en {len(x)} foto(s)." for who, x in p["doubt"]])
    ok = {r["key"]: r for r in p["ok"]}
    files = [f for f in entry["files"] if f["kind"] == "album" or f["kind"] == "full" and f["source"] in ok]
    if not any(f["kind"] == "full" for f in files):
        raise PD.NotAllowed("No queda ninguna foto que entregar.")
    bad = [os.path.basename(f["path"]) for f in files if not PD.same_file(f)]
    if bad:
        raise PD.NotAllowed("Estos archivos han cambiado o ya no están: " + ", ".join(bad[:8]) +
                            ". Vuelve a preparar la entrega.")
    items = [MS.Item(f["path"], ok[f["source"]]["label"] + ".jpg" if f["kind"] == "full" else ALBUM, key=f["source"],
                     source=ok[f["source"]]["path"] if f["kind"] == "full" else "", final=True) for f in files]
    out = MS.publish(drive, cfg, CD.MODULE, ref_of(doc), title or doc["name"], items, kind="delivery", profile="delivery",
                     days=days, progress=progress, prune=True, journal=journal(cfg, doc), cancel=cancel)
    entry["ref"], entry["url"] = ref_of(doc), out["url"]
    return dict(out, left=p["out"])
