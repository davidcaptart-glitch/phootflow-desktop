"""La entrega tras cerrar el evento: cada foto revelada a tamaño completo, sin ventana.

    r = run(sesion, plan.photos, plan.st, on_step, cancelled)

Es la exportación de siempre de Events (`engine.export_many`, y lo retocado en Studio o Edits con su retoque), así que se
puede parar y seguir otro día: lo ya hecho consta en `exportadas.txt` y no se repite. Aquí **no** se hace nada más: ni ZIP de
originales, ni nube, ni apartar o borrar descartadas; eso sigue en Events, donde se pide y se confirma.
"""
from __future__ import annotations

import errno
import os
import shutil

# Al importar el paquete, en el hilo principal: cargado por primera vez dentro del hilo de la entrega, el proceso se cerraba solo
# (violación de acceso recogiendo memoria mientras se compila el módulo; 4 de 45 entregas, y 0 de 45 así).
import edits_engine as EE

from . import session as L
from textos import claro

PENDING, DONE = "pending", "done"


def todo(photos: list) -> list:
    return [p for p in photos if p.keep and not p.live.get("out")]


def state(session) -> str:
    """"" (nada que entregar), PENDING o DONE."""
    return session.store.get("meta", "delivery") or "" if session.store else ""


def mark(session, value: str) -> None:
    session.store.put("meta", "delivery", value or None)
    session.store.flush()


def start(session) -> None:
    """Recién cerrado: hay entrega por hacer. Lo retocado en Studio y Edits se rehace siempre."""
    for k in session.store.section("delivered"):
        session.store.put("delivered", k, None)
    mark(session, PENDING)


def _overrides(folder: str) -> dict:
    import studio_engine as SE
    d, out = SE.settings_dir(folder), {}
    for f in os.listdir(d) if os.path.isdir(d) else ():
        if f.endswith(".json"):
            s = SE.load(folder, f[:-5])
            if s and s.get("_events_override"):
                out[os.path.normcase(os.path.join(folder, f[:-5]))] = s
    return out


def run(session, photos: list, st, on_step=None, cancelled=lambda: False) -> dict:
    """`photos` y `st`: los de `closing.Plan` ya aceptado. `on_step(hechas, total)` desde hilos. Devuelve {done, total,
    errors: {archivo: motivo}, retired: descartadas que han salido de la entrega, stopped: "", "user" o "disk"}. Los detectores se preparan antes, en el hilo principal."""
    import engine as E
    import export_state as ES
    import session_file as SF
    import studio_engine as SE
    folder, out, version = session.folder, session.out, session.version
    keep, why = todo(photos), [""]
    for p in keep:
        p.error = ""                                    # las que fallaron antes se intentan otra vez
    studio = _overrides(folder)
    edits = {os.path.normcase(p.path) for p in EE.events_todo(keep, folder)}
    own = [p for p in keep if os.path.normcase(p.path) in studio or os.path.normcase(p.path) in edits]
    plain = [p for p in keep if p not in own]
    total = len(keep)

    def stop() -> bool:
        if not why[0]:
            if cancelled():
                why[0] = "user"
            else:
                try:
                    if shutil.disk_usage(out).free < session.min_free:
                        why[0] = "disk"
                except OSError:
                    why[0] = "disk"
        return bool(why[0])

    full = claro(OSError(errno.ENOSPC, ""))

    def no_room() -> None:                              # hay sitio según Windows, pero al escribir no lo había
        if not why[0] and any(p.error.startswith(full) for p in keep):
            why[0] = "disk"

    step = on_step or (lambda k, n: None)
    os.makedirs(out, exist_ok=True)
    L.keep_awake(True)
    try:
        step(0, total)
        E.export_many(plain, st, out, version, lambda k, n: step(k, total) if not why[0] else None, stop)
        no_room()
        for j, p in enumerate(own):
            key = os.path.basename(p.path)
            if stop():
                break
            if not session.store.get("delivered", key):
                try:
                    s = studio.get(os.path.normcase(p.path))
                    if s:
                        SE.export_events(p, s, st, out, version)
                        ES.others(out, [p], "studio")
                    if os.path.normcase(p.path) in edits:
                        EE.export_for_events([p], folder, out, st.sizes, st.quality)
                        ES.others(out, [p], "edits")
                    if st.write_xmp:
                        E.xmp_sidecar(p, st)
                except Exception as e:
                    p.error = claro(e)
                if not p.error:
                    session.store.put("delivered", key, 1)
                    session.store.flush()
            no_room()
            step(len(plain) + j + 1, total)
        errors = {os.path.basename(p.path): p.error for p in keep if p.error}
        retired = []
        if not why[0]:
            # lo que descartaste después de entregarlo no se queda en la entrega: pasa a «Retiradas», no se borra
            retired = ES.retire(out, [p for p in photos if p.keep or p.reviewed])
            if st.write_xmp:
                for p in photos:
                    if not p.keep and not p.error:
                        E.xmp_sidecar(p, st)
            E.write_report(photos, out)
            try:
                SF.write(folder, out, version)          # con doble clic, la sesión se abre en Events
            except OSError:
                pass
            if not errors:
                mark(session, DONE)
        have = E.exported_names(out) | set(session.store.section("delivered"))
        return {"total": total, "errors": errors, "stopped": why[0], "retired": len({os.path.basename(f) for f in retired}),
                "done": sum(os.path.basename(p.path) in have and not p.error for p in keep)}
    finally:
        L.keep_awake(False)


def left(session) -> int:
    """Cuántas faltan por revelar a tamaño completo (sin rehacer el cierre)."""
    import engine as E
    if state(session) != PENDING:
        return 0
    have = E.exported_names(session.out) | set(session.store.section("delivered"))
    return sum(bool(c.get("keep")) and k not in have for k, c in session.store.section("closed").items())


def changed_since(session) -> int:
    """Decididas de otra manera (o añadidas) después de cerrar: no cuentan hasta volver a cerrar."""
    if not session.closed():
        return 0
    closed, n = session.store.section("closed"), 0
    for r in session.listing():
        if r["state"] in (L.LATE, L.LEFT) or r["state"] == L.FAILED:
            continue
        c = closed.get(r["key"])
        n += c is None or (r["reviewed"] and bool(c.get("keep")) != r["keep"])
    return n
