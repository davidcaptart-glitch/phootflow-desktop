"""Repaso a fondo de LIBRARY con datos sintéticos: N fotos (10 000 por defecto) en 4 sesiones de Events de 3 clientes,
con su revisión y su Entrega; después se mueve una carpeta y se borran fotos, y se mira qué ve LIBRARY. Archivos
vacíos en una carpeta temporal que se borra al acabar; no toca tu catálogo.

    python tools/repaso_library.py [N]
"""
import json
import os
import shutil
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import temporales  # noqa: E402
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from library import adapters as A  # noqa: E402
from library import catalog as C  # noqa: E402
from library import modules as M  # noqa: E402
from library import suggest as SG  # noqa: E402

N = int(sys.argv[1]) if len(sys.argv) > 1 else 10000
SESSIONS = (("Boda Ana y Luis", "Ana"), ("Comunión Marta", "Marta"), ("Boda Ana — preboda", "Ana"),
            ("Club Atlético — final", "Club Atlético"))
rows_out = []


def say(what, value, secs=None):
    rows_out.append((what, value, secs))
    print(f"{what:<58} {value!s:<14} {'' if secs is None else f'{secs:.2f} s'}")


def session(tmp, name, n, day):
    ses = os.path.join(tmp, "Fotos", name)
    work = os.path.join(ses, "Editadas", ".phootflow")
    os.makedirs(work)
    os.makedirs(os.path.join(ses, "Editadas", "Entrega", "Color"))
    rows, rev = {}, {}
    for i in range(n):
        f = f"DSC{i:05d}.ARW"
        rows[f] = {"sig": 1, "data": {"when": f"2026-0{day}-1{i % 3}T12:{i % 60:02d}:00", "scene": "wedding"}}
        keep = i % 5 != 0
        rev[f] = {"keep": keep, "reviewed": True}
        open(os.path.join(ses, f), "wb").close()
        if keep:
            open(os.path.join(ses, "Editadas", "Entrega", "Color", f"DSC{i:05d}.jpg"), "wb").close()
    json.dump(rows, open(os.path.join(work, "analisis.json"), "w"))
    json.dump(rev, open(os.path.join(work, "revision.json"), "w"))
    return ses


def timed(fn):
    t = time.time()
    r = fn()
    return r, time.time() - t


def main():
    tmp = temporales.carpeta("pf_medir_")
    cfg = os.path.join(tmp, "cfg")
    os.makedirs(cfg)
    per = N // len(SESSIONS)
    folders = [session(tmp, s, per, k + 1) for k, (s, _) in enumerate(SESSIONS)]
    for f in folders:
        M.add_session(cfg, f)
    cat, t = timed(lambda: C.Catalog.for_cfg(cfg))
    say("Abrir el catálogo", "", t)
    _, t = timed(cat.refresh)
    say("Primera lectura (fotos + Entrega)", cat.count_assets(), t)
    _, t = timed(cat.refresh)
    say("Segunda lectura (sin cambios)", cat.count_assets(), t)

    clients = {}
    for (s, who), f in zip(SESSIONS, folders):
        if who not in clients:
            clients[who] = cat.create_entity("client", who)["ref"]
        cat.relate(clients[who], "owns", A.session_ref(f))
    r, t = timed(lambda: cat.find(related=[clients["Ana"]], limit=None))
    say("Fotos de Ana (2 sesiones, con Entrega)", len(r), t)
    r, t = timed(lambda: cat.find("DSC00042"))
    say("Buscar «DSC00042»", len(r), t)
    r, t = timed(lambda: cat.find(related=[clients["Marta"]], types=["photo"], limit=None))
    say("Fotos de Marta (tipo foto, Entrega incluida)", len(r), t)
    _, t = timed(lambda: SG.suggest(cat))
    say("Sugerencias por carpeta y fecha", len(cat.pending()), t)

    # mover una sesión de sitio
    moved = folders[1] + " (movida)"
    shutil.move(folders[1], moved)
    _, t = timed(cat.refresh)
    old = A.session_ref(folders[1])
    gone = sum(1 for x in cat.find(related=[old], limit=None) if cat.link_status(x["id"]) == "missing")
    say("Tras mover «Comunión Marta»: fotos que no encuentra", gone, t)
    r = cat.find(related=[clients["Marta"]], limit=None)
    say("  …y Marta sigue con sus fotos", len(r))
    M.add_session(cfg, moved)
    _, t = timed(cat.refresh)
    r = cat.find(related=[clients["Marta"]], limit=None)
    say("  tras volver a añadir la carpeta movida, fotos de Marta", len(r), t)
    say("  la sesión movida, en el catálogo", bool(cat.entity(A.session_ref(moved))))

    # borrar fotos
    for i in range(0, per, 50):
        p = os.path.join(folders[0], f"DSC{i:05d}.ARW")
        if os.path.exists(p):
            os.remove(p)
    _, t = timed(cat.refresh)
    miss = [x for x in cat.find(related=[A.session_ref(folders[0])], types=["photo"], limit=None)
            if cat.link_status(x["id"]) == "missing"]
    say(f"Tras borrar {len(range(0, per, 50))} RAW: los que marca «falta»", len(miss), t)

    from PySide6.QtWidgets import QApplication
    import library_ui as LU
    app = QApplication.instance() or QApplication([])
    scr, t = timed(lambda: LU.LibraryScreen(cfg, None, catalog=cat))
    scr.sync_refresh = True
    say("Pantalla", "", t)
    _, t = timed(lambda: (scr.go("explore"), app.processEvents()))
    say("Explorar", "", t)
    _, t = timed(lambda: (scr.show_entity(clients["Ana"]), app.processEvents()))
    say("Abrir el cliente Ana", "", t)
    scr.shutdown()
    cat.close()
    shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
