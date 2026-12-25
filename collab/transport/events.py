"""Entrega de Events por Google Drive (C2, sin Qt).

Hace lo mismo que hacía `Worker.upload` (app.py) con Drive: carpeta de la sesión, «Editadas» con su árbol, el ZIP
de originales si se pidió y el enlace de la carpeta «Editadas». Además anota el enlace en COLLABORATION
(`collab.transport.drive`), con su caducidad, y qué archivo de Drive es cada foto (`drive_inbox.record_files`), para
que los comentarios del cliente lleguen a la bandeja con su foto.

La entrega es la **final** al cliente: se suben los JPG de Entrega tal cual, nunca con marca de agua ni reducidos
(perfil `delivery`). Si anotar el enlace falla, la entrega no falla.

Comentarios (D-247): una entrega **nueva** se comparte para comentar («commenter»: ver, descargar y comentar; los
comentarios los ve cualquiera con el enlace), y lo que escriba el cliente llega a la bandeja como propuesta (D-20),
como en Flow. Una ya compartida conserva su permiso al volver a subirla: una «solo ver» no se amplía sola. Lo que se
elige en la ventana de compartir (`share_ui.events_before` → `set_next_role`) manda sobre las dos cosas. La carpeta
«Originales» no se comparte nunca.
"""
from __future__ import annotations

import json
import os

from collab.transport import drive as LD

PROFILE = "delivery"
COMMENT = "commenter"        # ver, descargar y comentar (por defecto en una entrega nueva)
VIEW = "reader"              # solo ver y descargar
DEFAULT_PARENTS = ("PhootFlow", "Entregas")   # sin carpeta elegida (D-334): la crea PhootFlow en tu Drive
PASTED_NOT_VISIBLE = (
    "PhootFlow ya no puede subir a esta carpeta de Drive. Desde ahora PhootFlow solo pide permiso para lo que crea "
    "él (no ve el resto de tu Drive), y esta carpeta la creaste tú.\n\n"
    "Deja vacío el campo de la carpeta y PhootFlow creará «PhootFlow › Entregas › <sesión>» en tu Drive, o elige "
    "«Carpeta sincronizada» si usas Drive para escritorio.\n\n"
    "Lo que ya compartiste antes sigue igual, con su enlace y su caducidad.")


def delivery_parent(drive, folder_link: str = "") -> str:
    """El id de la carpeta de Drive donde va la carpeta de la sesión. Sin enlace, «PhootFlow/Entregas» (la crea la
    app, así que vale con `drive.file`); con enlace, el id de la carpeta pegada (si PhootFlow no puede verla, lo dirá
    Drive al crear dentro la carpeta de la sesión: `publish_session` lo cambia por `PASTED_NOT_VISIBLE`)."""
    import drive as gdrive
    link = (folder_link or "").strip()
    if not link:
        parent = "root"
        for name in DEFAULT_PARENTS:
            parent = drive.ensure_folder(name, parent)
        return parent
    return gdrive.folder_id_from(link)


def _session_folder(drive, session: str, folder_link: str) -> str:
    import drive as gdrive
    try:
        return drive.ensure_folder(session, delivery_parent(drive, folder_link))
    except gdrive.DriveError as e:
        if (folder_link or "").strip() and gdrive.not_visible(e):
            raise gdrive.DriveError(PASTED_NOT_VISIBLE, e.code) from e
        raise


def check_destination(drive, folder_link: str = "") -> None:
    """Antes de exportar: lanza `DriveError` con palabras llanas si la carpeta pegada no vale. Vacío = vale (no
    pregunta nada a Drive)."""
    import drive as gdrive
    if (folder_link or "").strip():
        try:
            drive.check_folder(gdrive.folder_id_from(folder_link))
        except gdrive.DriveError as e:
            if gdrive.not_visible(e):
                raise gdrive.DriveError(PASTED_NOT_VISIBLE, e.code) from e
            raise


def ref_of(out: str) -> str:
    return os.path.normcase(os.path.abspath(out))


def _pending_path(cfg_dir: str) -> str:
    return os.path.join(cfg_dir, "colaboracion", "entrega_permiso.json")


def _read_pending(cfg_dir: str) -> dict:
    try:
        with open(_pending_path(cfg_dir), encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def set_next_role(cfg_dir: str, out: str, comments: bool) -> None:
    """Lo elegido en la ventana de compartir para la próxima subida de la entrega de `out` (la sube `Worker`)."""
    if not cfg_dir:
        return
    d = _read_pending(cfg_dir)
    d[ref_of(out)] = COMMENT if comments else VIEW
    path = _pending_path(cfg_dir)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False)
    os.replace(tmp, path)


def _take_next_role(cfg_dir: str | None, ref: str) -> str | None:
    if not cfg_dir:
        return None
    d = _read_pending(cfg_dir)
    role = d.pop(ref, None)
    if role is not None:
        try:
            with open(_pending_path(cfg_dir), "w", encoding="utf-8") as f:
                json.dump(d, f, ensure_ascii=False)
        except OSError:
            pass
    return role if role in (COMMENT, VIEW) else None


def current_role(cfg_dir: str | None, out: str) -> str | None:
    """Permiso con que ya se compartió la entrega de `out` (None = nunca). Solo lee: sin `colab.db` no la crea."""
    if not cfg_dir or not os.path.isfile(os.path.join(cfg_dir, "colaboracion", "colab.db")):
        return None
    try:
        links = LD.Links.for_cfg(cfg_dir)
        try:
            rec = links.find("events", ref_of(out))
        finally:
            links.close()
    except Exception:  # noqa: BLE001
        return None
    return (rec.get("role") or VIEW) if rec else None


def publish_session(drive, session: str, out: str, tree, zip_path=None, originals: bool = False,
                    progress=None, folder_link: str = "", cfg_dir: str | None = None) -> str:
    """`tree` = [(carpeta, archivo)] bajo `out`; `progress(a, b, texto)`. Devuelve el enlace de «Editadas»."""
    emit = progress or (lambda *a: None)
    tree = list(tree)
    root = _session_folder(drive, session, folder_link)
    edited = drive.ensure_folder("Editadas", root)
    cache = {".": edited}
    uploaded = []
    for j, (r, f) in enumerate(tree):
        rel, parent = os.path.relpath(r, out), edited
        acc = ""
        for part in rel.split(os.sep):
            acc = os.path.join(acc, part)
            if acc not in cache:
                cache[acc] = drive.ensure_folder(part, parent)
            parent = cache[acc]
        emit(j, len(tree), f"Subiendo a Drive {f} ({j + 1}/{len(tree)})")
        uploaded.append((drive.upload(os.path.join(r, f), parent), os.path.join(r, f)))
    if zip_path and originals:
        orig = drive.ensure_folder("Originales", root)
        drive.upload(zip_path, orig, lambda a, b: emit(
            int(a / 2 ** 20), int(b / 2 ** 20), "Subiendo originales comprimidos a Drive (MB)…"))
    cfg = cfg_dir or getattr(drive, "cfg", None)
    ref = ref_of(out)
    role = _take_next_role(cfg, ref) or current_role(cfg, out) or COMMENT   # lo elegido > lo que ya tenía > comentar
    link = drive.share_link(edited, role)                                   # solo «Editadas»: «Originales», nunca
    try:
        links = LD.Links.for_cfg(cfg)
        try:
            rec = links.record("events", ref, "delivery", session, edited, link, role, PROFILE)
            from collab.transport import drive_inbox as DI
            DI.record_files(links.st, rec["id"], [(fid, p) for fid, p in uploaded if fid])   # qué foto es cada una
        finally:
            links.close()
    except Exception:  # noqa: BLE001 - el registro nunca tumba una entrega
        pass
    return link


def withdraw_retired(drive, cfg_dir: str, out: str, rels: list[str]) -> str:
    """Lo descartado después de subirlo sale también de Drive (a su papelera): `rels` = `export_state.gone_from_delivery`.
    Devuelve lo que hay que decir ("" si no había nada subido)."""
    from collab import exposure as EX
    from collab.transport import drive_inbox as DI
    want = {os.path.normcase(os.path.abspath(os.path.join(out, r))) for r in rels}
    if not want:
        return ""
    links, ref, found = LD.Links.for_cfg(cfg_dir), ref_of(out), []
    try:
        for rec in links.all():
            if rec["origin"] != "events" or rec["origin_ref"] != ref:
                continue
            found += [{"link": rec["id"], "title": rec["title"], "kind": rec["kind"], "origin": rec["origin"], "origin_ref": ref,
                       "file_id": f["file_id"], "path": f["path"], "name": os.path.basename(f["path"]), "why": ""}
                      for f in DI.files_of(links.st, rec["id"]) if os.path.normcase(f["path"]) in want]
    finally:
        links.close()
    if not found:
        return ""
    r = EX.withdraw(drive, cfg_dir, found)
    n = r["done"]
    return ((f" {n} archivos descartados se han quitado" if n > 1 else " 1 archivo descartado se ha quitado") + " también de Drive." if n else "") + \
        (" No se ha podido quitar de Drive: " + "; ".join(r["failed"]) + "." if r["failed"] else "")


# ------------------------------------------------------------------ quién sale en la entrega (D-343)
WARN_TITLE = "Hay fotos que no se pueden publicar"
ANYWAY = "events.deliver_anyway"     # actividad: «Entregarlas igual», con las originales
HELD = "events.deliver_held"         # actividad: lo que se apartó


def originals_of(photos) -> dict:
    """{nombre de salida (minúsculas): ruta del original} de las fotos de la sesión (`ph.name`, `ph.path`)."""
    return {str(p.name).lower(): p.path for p in photos if getattr(p, "path", "")}


def _original(f: str, names: dict) -> str:
    import engine as E
    stem = os.path.splitext(f)[0]
    return names.get(stem.lower()) or names.get(E.OWN_OUTPUT.sub("", stem).lower(), "")


def check(cfg_dir: str, out: str, tree, names: dict) -> dict:
    """Antes de subir la entrega al cliente: {warn, hard, errors}. `warn` / `hard` = [{original, name, why, files}].
    `warn` = un «no publicar» (alguien sin permiso para publicar, una sesión sensible, marcado «no compartir»…): decide
    el usuario, «Quitarlas» o «Entregarlas igual». `hard` = no salen nunca: un menor sin quién firma, una foto retirada a
    petición de alguien. Si un espacio no se ha podido leer (`errors`), nada sale hasta arreglarlo. Sin tocar nada; no
    cambia lo exportado al disco."""
    from collab.transport import module_share as MS
    by_orig: dict[str, list[str]] = {}
    for r, f in tree:
        o = _original(f, names)
        if o:
            by_orig.setdefault(o, []).append(os.path.join(r, f))
    if not by_orig:
        return {"warn": [], "hard": [], "errors": []}
    items = [MS.Item(o, os.path.basename(o), source=o) for o in by_orig if os.path.isfile(o)]
    plan = MS.plan(cfg_dir, items)
    strict = {id(it) for it in plan["hard"]}
    warn, hard = [], []
    for it, why in zip(plan["blocked"], plan["blocked_why"]):
        row = {"original": it.path, "name": it.name, "why": why, "files": by_orig.get(it.path, [])}
        (hard if id(it) in strict else warn).append(row)
    return {"warn": warn, "hard": hard, "errors": plan["errors"]}


def without(tree, rows) -> list:
    """El árbol sin los archivos de esas fotos."""
    drop = {os.path.normcase(os.path.abspath(f)) for r in rows for f in r["files"]}
    return [(r, f) for r, f in tree if os.path.normcase(os.path.abspath(os.path.join(r, f))) not in drop]


def note(cfg_dir: str | None, out: str, action: str, rows, by: str = "") -> None:
    """Lo decidido, a la actividad de COLLABORATION (solo se añade). Nunca falla."""
    note_ref(cfg_dir, ref_of(out), action, rows, by)


def note_ref(cfg_dir: str | None, ref: str, action: str, rows, by: str = "") -> None:
    if not cfg_dir or not rows:
        return
    try:
        from collab.store import Store
        st = Store.for_cfg(cfg_dir)
        try:
            with st.tx() as db:
                st.log(db, action, "", by, ref,
                       json.dumps([{"original": r["original"], "why": r["why"]} for r in rows], ensure_ascii=False))
        finally:
            st.close()
    except Exception:  # noqa: BLE001
        pass


def delivered_anyway(cfg_dir: str, ref: str) -> set:
    """Originales (normcase) que se decidió entregar igual en esa entrega (`ANYWAY`): el aviso de los enlaces no insiste."""
    path = os.path.join(cfg_dir, "colaboracion", "colab.db")
    if not os.path.isfile(path):
        return set()
    from collab.store import Store
    st = Store.for_cfg(cfg_dir)
    try:
        rows = st.q("select detail from activity where action = ? and target = ?", (ANYWAY, ref))
    finally:
        st.close()
    out = set()
    for r in rows:
        try:
            out |= {os.path.normcase(os.path.abspath(x["original"])) for x in json.loads(r["detail"])}
        except (ValueError, TypeError, KeyError):
            continue
    return out


def question(c: dict) -> str:
    """El texto del aviso: qué fotos y por qué."""
    def lines(rows):
        return "\n".join(f"· {r['name']} — {r['why'].rstrip('.')}" for r in rows[:30]) + (
            f"\n· y {len(rows) - 30} más" if len(rows) > 30 else "")
    parts = []
    if c["warn"]:
        parts.append("Estas fotos no se pueden publicar. Es una entrega privada al cliente: decide tú si van.\n"
                     + lines(c["warn"]))
    if c["hard"]:
        parts.append("Estas no se entregan nunca (un menor sin quién firma, o retiradas a petición de alguien):\n"
                     + lines(c["hard"]))
    return "\n\n".join(parts)


def unattended_text(c: dict) -> str:
    """Lo que se dice al final de un proceso desatendido: se subió lo demás y se apartaron estas."""
    rows = c["warn"] + c["hard"]
    if c["errors"]:
        return (" No se ha subido la entrega: no se ha podido leer lo que sabe un espacio de quién sale ("
                + "; ".join(c["errors"]) + ").")
    if not rows:
        return ""
    return (f" Apartadas de la entrega en Drive {len(rows)} fotos que no se pueden publicar o no se entregan nunca: "
            + ", ".join(r["name"] for r in rows[:12]) + ("…" if len(rows) > 12 else "")
            + ". Siguen en el disco; súbelas tú si quieres.")
