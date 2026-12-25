"""Las copias de fotos que SPORTS ha dejado en carpetas para cada deportista (sin Qt).

`<cfg>/sports/copias/<club>.json` apunta cada JPG copiado (`finder.export_athlete`): de quién es, de qué foto y cómo quedó. Va
aparte del club porque son rutas de este equipo y porque deshacer o volver a una versión no las des-copia. Sirve para:

- repetir la copia sin duplicar: la foto que no cambió se queda, la que se exportó otra vez sustituye a la suya;
- saber qué copias **hoy no irían** (`exposed`): ya no es suya, se descartó en EVENTS, alguien retiró su permiso;
- quitarlas (`drop`): a la Papelera, y solo si nadie las ha cambiado después.
"""
from __future__ import annotations

import json
import os

from workspaces import photo_delivery as FD


def path_of(cfg: str, club: str) -> str:
    return os.path.join(cfg, "sports", "copias", f"{club}.json")


def load(cfg: str, club: str) -> list[dict]:
    try:
        with open(path_of(cfg, club), encoding="utf-8") as fh:
            rows = json.load(fh)["files"]
        return [r for r in rows if isinstance(r, dict) and all(isinstance(r.get(k), str) for k in (
            "path", "root", "athlete", "session", "photo"))]
    except (OSError, ValueError, KeyError, TypeError):
        return []


def save(cfg: str, club: str, rows: list[dict]) -> None:
    p = path_of(cfg, club)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p + ".tmp", "w", encoding="utf-8") as fh:
        json.dump({"v": 1, "files": rows}, fh, ensure_ascii=False)
    os.replace(p + ".tmp", p)


def entry(path: str, root: str, athlete: str, session: str, photo: str, bw: bool, src: str) -> dict:
    st, so = os.stat(path), os.stat(src)
    return {"path": path, "root": root, "athlete": athlete, "session": session, "photo": photo, "bw": bw,
            "size": st.st_size, "mtime": st.st_mtime, "src": [so.st_size, so.st_mtime_ns]}


def trash(paths: list[str]) -> None:
    import engine as E
    E.send_to_trash(paths)


def drop(cfg: str, club: str, rows: list[dict]) -> tuple[int, list[str]]:
    """Esas copias, a la Papelera. (cuántas, las que alguien cambió o puso en su sitio: no se tocan)."""
    gone = [r for r in rows if os.path.exists(r["path"])]
    ours = [r["path"] for r in gone if FD.same_file(r)]
    if ours:
        trash(ours)
    left = [r["path"] for r in gone if os.path.exists(r["path"])]
    out = {os.path.normcase(r["path"]) for r in rows if not (r["path"] in left and FD.same_file(r))}      # en uso: otra vez será
    save(cfg, club, [r for r in load(cfg, club) if os.path.normcase(r["path"]) not in out])
    return len(gone) - len(left), left


def exposed(cfg: str, doc: dict) -> list[tuple[dict, str]]:
    """[(copia, por qué)] de las que siguen en su carpeta y hoy no irían. De una sesión que no se encuentra solo se sabe lo
    del permiso de su dueño."""
    import sports.finder as F
    import sports.model as SM
    out, state = [], {}
    for r in load(cfg, doc["id"]):
        if not os.path.isfile(r["path"]):
            continue
        a = SM.item(doc, "athletes", r["athlete"])
        if a is None:
            out.append((r, "ya no está en el club"))
            continue
        if not SM.consent_ok(a, "image"):
            out.append((r, f"{a['name']} no tiene permiso de imagen"))
            continue
        if r["session"] not in state:
            state[r["session"]] = F.session_state(doc, r["session"])
        why = F.not_going(doc, state[r["session"]], a["id"], r["photo"])
        if why:
            out.append((r, why))
    return out


def text(doc: dict, found: list[tuple[dict, str]]) -> str:
    """«Hay 5 fotos copiadas que hoy no irían: 4 de Ana (…)». Vacío si no hay ninguna."""
    import sports.model as SM
    if not found:
        return ""
    by: dict = {}
    for r, why in found:
        a = SM.item(doc, "athletes", r["athlete"])
        by.setdefault((a["name"] if a else "alguien que ya no está", why), []).append(r)
    bits = [f"{len(v)} de {n} ({w})" for (n, w), v in list(by.items())[:3]]
    return (f"Hay {SM.count(len(found), 'foto copiada', 'fotos copiadas')} que hoy no {'iría' if len(found) == 1 else 'irían'}: "
            + "; ".join(bits) + ("…" if len(by) > 3 else ""))
