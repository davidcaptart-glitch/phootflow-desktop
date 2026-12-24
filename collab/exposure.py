"""Una foto que ya no puede salir y sigue en un enlace abierto (sin Qt).

Cuando alguien marca un «no» (o «no compartir», o «Solo referencia») en algo que ya se compartió, la foto sigue a la
vista en los enlaces de antes hasta que se saque. Esto lo encuentra y lo saca, nunca solo:

- `scan(cfg)` = lo que está en un enlace vivo (`drive_link` sin quitar) y LIBRARY ya no deja salir (`module_share.plan`,
  la misma regla que al compartir). Lee lo apuntado en `drive_file` (qué archivo de Drive es cada original); no toca
  nada ni pregunta a Drive. Las entregas de Events (D-343) son privadas al cliente: una foto con un «no publicar» sale
  `soft` (se ofrece sin insistir: si se dijo «Entregarlas igual» o «Dejarla» no vuelve) y la de un menor sin quién firma
  o retirada a petición de alguien sale como las demás.
- `describe(found)` = cuáles y en qué enlaces, para enseñarlo antes de quitar nada.
- `withdraw(drive, cfg, found)` = la saca de cada enlace: fuera de la carpeta compartida, comprobado que ya no la ve
  nadie más y a la papelera (`drive_people.retire_file`); en un envío por correo, de la carpeta de cada persona
  (`person_share.remove_sources`). Lo que no se puede se dice y sigue apuntado: nunca se da por quitado sin
  comprobarlo. Una propuesta al cliente no se toca aquí: se dice dónde retirarla.
- `listen(fn)` / `changed()` = avisar de que algo pudo pasar a «no» (LIBRARY lo llama al cambiar quién sale, el
  consentimiento o «no compartir»); quien escucha decide cuándo mirar.
"""
from __future__ import annotations

import os
import threading

SKIP_KINDS = ()
_LISTENERS: list = []
_LOCK = threading.Lock()


def listen(fn) -> None:
    """fn() se llama (desde cualquier hilo) cuando algo pudo pasar a «no»."""
    with _LOCK:
        if fn not in _LISTENERS:
            _LISTENERS.append(fn)


def unlisten(fn) -> None:
    with _LOCK:
        if fn in _LISTENERS:
            _LISTENERS.remove(fn)


def changed() -> None:
    """Nunca lanza ni frena a quien lo llama."""
    with _LOCK:
        fns = list(_LISTENERS)
    for fn in fns:
        try:
            fn()
        except Exception:  # noqa: BLE001
            pass


def _db(cfg: str) -> str:
    return os.path.join(cfg, "colaboracion", "colab.db")


def scan(cfg: str, errors: list | None = None) -> list[dict]:
    """[{link, title, kind, origin, origin_ref, file_id, path, name, why}] de lo que sigue a la vista y no debería. Lo
    que un espacio no ha podido leer (no se sabe si alguien de ahí dijo que no) se añade a `errors`, si se pasa."""
    from collab.transport import drive as LD
    from collab.transport import drive_inbox as DI
    from collab.transport import module_share as MS
    if not os.path.isfile(_db(cfg)):
        return []
    links = LD.Links.for_cfg(cfg)
    try:
        DI._ready(links.st)
        live = [r for r in links.st.q("select * from drive_link where revoked_at is null")
                if r["kind"] not in SKIP_KINDS]
        rows = []
        for rec in live:
            for f in DI.files_of(links.st, rec["id"]):
                p = MS.original_path(f["path"])
                if rec["kind"] == "delivery" and rec["origin"] == "events":
                    p = DI.original_of(p)              # la foto de Entrega, por su original
                rows.append((rec, f, p))
    finally:
        links.close()
    paths = sorted({p for _r, _f, p in rows if p and os.path.isfile(p)})
    if not paths:
        return []
    plan = MS.plan(cfg, [MS.Item(p, os.path.basename(p), source=p) for p in paths])
    if errors is not None:
        errors += plan["errors"]
    why = {os.path.normcase(os.path.abspath(it.path)): w for it, w in zip(plan["blocked"], plan["blocked_why"])}
    bad = set(why)
    strict = {os.path.normcase(os.path.abspath(it.path)) for it in plan["hard"]}
    from collab.transport import events as CTE
    anyway: dict = {}
    out = []
    for rec, f, p in rows:
        k = os.path.normcase(os.path.abspath(p))
        if k not in bad:
            continue
        soft = rec["kind"] == "delivery" and k not in strict
        if soft:
            if rec["origin_ref"] not in anyway:
                anyway[rec["origin_ref"]] = CTE.delivered_anyway(cfg, rec["origin_ref"])
            if k in anyway[rec["origin_ref"]]:
                continue                               # se decidió entregarla igual: no se insiste
        out.append({"link": rec["id"], "title": rec["title"], "kind": rec["kind"], "origin": rec["origin"],
                    "origin_ref": rec["origin_ref"], "file_id": f["file_id"], "path": p,
                    "name": os.path.basename(p), "why": why[k], "soft": soft})
    return out


def keep_anyway(cfg: str, found: list[dict]) -> None:
    """«Dejarla» en una entrega privada: queda apuntado (como «Entregarlas igual») y el aviso no vuelve a insistir."""
    from collab.transport import events as CTE
    by_ref: dict[str, list] = {}
    for x in found:
        if x.get("soft"):
            by_ref.setdefault(x["origin_ref"], []).append({"original": x["path"], "why": x["why"]})
    for ref, rows in by_ref.items():
        CTE.note_ref(cfg, ref, CTE.ANYWAY, rows, "aviso")


def signature(found: list[dict]) -> str:
    """Igual mientras sea lo mismo: para no volver a avisar de lo que ya se dijo y se dejó para luego."""
    return "|".join(sorted(f"{x['link']}:{x['file_id']}" for x in found))


def describe(found: list[dict]) -> str:
    """«a.jpg (Luis: sin consentimiento para publicar) — en: «Boda Ana» (Galería de revisión), …»."""
    from collab.transport import drive as LD
    by_photo: dict[str, dict] = {}
    for x in found:
        d = by_photo.setdefault(x["path"], {"name": x["name"], "why": x["why"], "links": []})
        label = f"«{x['title']}» ({LD.KINDS.get(x['kind'], x['kind'])})"
        if label not in d["links"]:
            d["links"].append(label)
    lines = []
    for d in by_photo.values():
        lines.append(f"· {d['name']}" + (f" ({d['why'].rstrip('.')})" if d["why"] else "") + " — en: "
                     + ", ".join(d["links"]))
    return "\n".join(lines)


def withdraw(drive, cfg: str, found: list[dict], progress=None) -> dict:
    """{done: archivos sacados y comprobados, failed: [texto]}. Al acabar vuelve a mirar: lo que siga, fallido.
    `progress(hechos, total, nombre)` antes de cada archivo (y al acabar), desde el hilo en que se llame."""
    from collab.transport import drive as LD
    from collab.transport import drive_inbox as DI
    from collab.transport import drive_people as DP
    from collab.transport import module_share as MS
    from collab.transport import person_share as PS
    done, failed, step = 0, [], [0]
    total = len(found)

    def tick(name=""):
        if progress is not None:
            try:
                progress(min(step[0], total), total, name)
            except Exception:  # noqa: BLE001 - el progreso nunca para lo que se saca
                pass
    groups: dict[str, list[dict]] = {}
    for x in found:
        groups.setdefault(x["link"], []).append(x)
    box = ""
    for lid, xs in groups.items():
        x0 = xs[0]
        tick(x0["name"])
        if x0["kind"] == "proposal":
            step[0] += len(xs)
            failed.append(f"«{x0['title']}» es una propuesta al cliente: retírala o quita el acceso en «Proponer al "
                          "cliente»")
            continue
        if x0["kind"] == "private":
            try:
                done += PS.remove_sources(drive, cfg, x0["origin_ref"], [x["path"] for x in xs])
            except Exception as e:  # noqa: BLE001 - se dice; sigue apuntada
                failed.append(f"«{x0['title']}»: {e}")
            step[0] += len(xs)
            continue
        links = LD.Links.for_cfg(cfg)
        try:
            if not box:
                box = drive.ensure_folder(MS.RETIRED, "root")
                bad = DP.foreign_on(drive, box)
                if bad:
                    raise DP.Blocked(f"La carpeta «{MS.RETIRED}» está compartida ({DP.who(bad)}): lo que se saca "
                                     "seguiría a la vista. Quita ese acceso en Drive.", bad)
            for x in xs:
                tick(x["name"])
                step[0] += 1
                try:
                    meta = drive.metadata(x["file_id"])                 # su carpeta de verdad (entregas con subcarpetas)
                    parent = (meta.get("parents") or [links.get(lid)["folder_id"]])[0]
                    DP.retire_file(drive, x["file_id"], box, parent, x["name"])
                    with links.st.tx() as db:
                        db.execute("delete from drive_file where file_id = ?", (x["file_id"],))
                    done += 1
                except Exception as e:  # noqa: BLE001
                    failed.append(f"{x['name']} en «{x0['title']}»: {e}")
        except DP.Blocked as e:
            failed.append(str(e))
            break
        finally:
            links.close()
    step[0] = total
    tick("Comprobando…")
    left = {(x["link"], x["file_id"]) for x in scan(cfg)}
    still = [x for x in found if (x["link"], x["file_id"]) in left and x["kind"] != "proposal"]
    if still and not failed:
        failed.append("Sigue a la vista: " + ", ".join(sorted({x["name"] for x in still})))
    return {"done": done, "failed": failed}
