"""El cliente de cada trabajo en la pantalla de Colaboración (maqueta APROBADA Colab3 A, D-256), sin Qt.

El dato sale de LIBRARY y **solo de lo confirmado**: un archivo del trabajo «pertenece a» o «se usa en» un cliente,
empresa u organización (`CLIENT_TYPES`), directamente o subiendo por lo que lo contiene («es dueño de», «tiene»: el
cliente es dueño del proyecto, el proyecto tiene la sesión…). Nada se deduce solo: sin esa relación el trabajo va en
«Sin cliente», y desde ahí `assign` la crea confirmada, a mano, en todos sus archivos.

Lee las relaciones guardadas en LIBRARY (`Catalog.for_cfg(cfg, with_adapters=False)`): no lee los módulos."""
from __future__ import annotations

import os

CLIENT_TYPES = ("client", "company", "organization")
UP = ("owns", "has")                        # lo que contiene, de abajo arriba
FROM_ASSET = ("belongs_to", "used_in")
DEPTH = 5


def _db(cfg_dir: str) -> str:
    from library import catalog as C
    return C.default_path(cfg_dir)


def open_catalog(cfg_dir: str, create: bool = False):
    """El catálogo de LIBRARY, o None si aún no existe y no se pide crearlo."""
    from library import catalog as C
    if not create and not os.path.isfile(_db(cfg_dir)):
        return None
    return C.Catalog.for_cfg(cfg_dir, with_adapters=False)


def _client_of_asset(cat, ref: str) -> str | None:
    seen = {ref}
    frontier = [r["object"] for r in cat.relations(ref, direction="out", implicit=False)
                if r["predicate"] in FROM_ASSET]
    for _ in range(DEPTH):
        nxt = []
        for e in frontier:
            if e in seen:
                continue
            seen.add(e)
            if cat.type_of(e) in CLIENT_TYPES:
                return e
            nxt += [r["subject"] for r in cat.relations(e, direction="in", implicit=False) if r["predicate"] in UP]
        frontier = nxt
        if not frontier:
            break
    return None


def client_of(cat, paths) -> tuple[str, str] | None:
    """(ref, nombre) del cliente de esos archivos (el que más se repite), o None."""
    if cat is None:
        return None
    votes: dict[str, int] = {}
    for p in {p for p in paths if p}:
        a = cat.by_path(p)
        if not a:
            continue
        c = _client_of_asset(cat, a["ref"])
        if c:
            votes[c] = votes.get(c, 0) + 1
    if not votes:
        return None
    ref = max(sorted(votes), key=lambda k: votes[k])
    e = cat.entity(ref)
    return (ref, e["name"]) if e else None


def clients(cat) -> list[dict]:
    """Clientes, empresas y organizaciones de LIBRARY, para elegir uno."""
    if cat is None:
        return []
    out = []
    for t in CLIENT_TYPES:
        out += cat.entities(type=t)
    return sorted(out, key=lambda e: e["name"].lower())


def assign(cfg_dir: str, paths, client_ref: str = "", new_name: str = "", by: str = "") -> str:
    """Pone ese cliente a los archivos del trabajo (relación confirmada, a mano). `new_name` crea antes un cliente
    nuevo. Devuelve la ref del cliente. Un archivo que LIBRARY no tenía se añade (por referencia: no se copia)."""
    paths = [p for p in paths if p and os.path.isfile(p)]
    if not paths:
        raise ValueError("Este trabajo no tiene archivos en este equipo: ponle el cliente desde LIBRARY.")
    cat = open_catalog(cfg_dir, create=True)
    try:
        if new_name.strip():
            client_ref = cat.create_entity("client", new_name.strip(), by=by)["ref"]
        if not client_ref or cat.type_of(client_ref) not in CLIENT_TYPES:
            raise ValueError("Elige un cliente.")
        for p in paths:
            a = cat.by_path(p) or cat.add_asset(p, module="collab")
            cat.relate(a["ref"], "belongs_to", client_ref, source="manual", by=by)
        return client_ref
    finally:
        cat.close()
