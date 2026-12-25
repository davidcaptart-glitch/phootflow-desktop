"""Looks de la noche en las fotos de un evento (sin Qt). Aún sin pantalla: las páginas «Look nocturno» y «Presets» esperan lámina.

Un look = ajustes parciales de Studio (`night_looks`: 15 presets y 12 colores, por grupos, o uno tuyo). Se escribe en el
archivo de Studio de cada foto, así que se ve y se retoca allí, y Events la exporta con él (`_events_override`). Nunca toca
exposición, recorte, valoración ni máscaras, y el original no cambia.

Junto a los ajustes va `_night` = {look, k, before, after}: cambiar la intensidad o el look parte siempre de cómo estaba la
foto, y quitarlo la deja igual. Lo que cambies después en Studio manda: ni se pisa ni se quita.
Tus looks son presets propios de Studio (`presets_studio`): los mismos en los dos sitios.
"""
from __future__ import annotations

import copy
import json
import os

import night_looks as NL
import nightlife.photos as NP
import ratings as RT
import workspaces.photo_sessions as PS
from textos import claro

KEY = "_night"
COLOR = "Color · "
_KEEP = {"grain_model", "bw", "bw_style", "flash_mode", "film_texture", "grain_mask"}      # se eligen, no se gradúan


# ------------------------------------------------------------------ qué looks hay
def catalog(cfg: str) -> list[dict]:
    """[{id, name, kind preset|color|own, look, groups}]: los de siempre y los tuyos."""
    out = [{"id": n, "name": n, "kind": "preset", "look": NL.preset(n)} for n in NL.PRESETS]
    out += [{"id": COLOR + n, "name": n, "kind": "color", "look": NL.color_look(n)} for n in NL.COLORS]
    import studio_engine as SE
    for n, s in SE.list_presets(cfg).items():
        look = clean(s)
        if look:
            out.append({"id": "own:" + n, "name": n, "kind": "own", "look": look})
    for r in out:
        r["groups"] = NL.groups_of(r["look"])
    return out


def find(cfg: str, lid: str) -> dict | None:
    return next((r for r in catalog(cfg) if r["id"] == lid), None)


def clean(look) -> dict:
    """Solo lo que un look puede cambiar (los grupos de `night_looks`)."""
    ok = {k for ks in NL.GROUPS.values() for k in ks}
    return {k: copy.deepcopy(v) for k, v in look.items() if k in ok} if isinstance(look, dict) else {}


def combine(*parts) -> dict:
    """Varios looks por grupos: (look, grupos) o un look entero; en cada grupo manda el último que lo trae."""
    out: dict = {}
    for p in parts:
        look, groups = p if isinstance(p, tuple) else (p, None)
        keys = {k for g in (NL.GROUPS if groups is None else groups) for k in NL.GROUPS[g]}
        out.update({k: copy.deepcopy(v) for k, v in look.items() if k in keys})
    return out


def save_own(cfg: str, name: str, look: dict) -> str:
    """Guarda un look tuyo, sin pisar otro. Devuelve el nombre con el que queda."""
    import studio_engine as SE
    look = clean(look)
    if not name.strip() or not look:
        raise ValueError("Pon un nombre al look y elige al menos un ajuste")
    return os.path.splitext(os.path.basename(SE.save_preset(cfg, SE.preset_name_free(cfg, name.strip()), look, full=False)))[0]


def look_of(row: dict) -> dict:
    """El look que la foto lleva ahora, con lo retocado a mano (para guardarlo como tuyo)."""
    return clean(_read(row["path"])[1])


# ------------------------------------------------------------------ intensidad
def mix(base: dict, look: dict, k: float) -> dict:
    """El look al `k` % sobre lo que tenía la foto. Las cantidades van en proporción; los modos y los tonos, tal cual."""
    k = max(0.0, min(100.0, float(k))) / 100
    if k == 0:
        return {}
    out = {}
    for key, v in look.items():
        b = base.get(key, NL._neutral(key))
        num = all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in (v, b))
        if num and key not in _KEEP and not key.endswith("_hue"):
            x = b + (v - b) * k
            out[key] = round(x) if isinstance(v, int) and isinstance(b, int) else round(x, 3)
        else:
            out[key] = copy.deepcopy(v)
    return out


# ------------------------------------------------------------------ los ajustes de una foto
def _read(path: str) -> tuple[str | None, dict]:
    try:
        with open(RT.settings_path(path), encoding="utf-8") as f:
            text = f.read()
    except FileNotFoundError:
        return None, {}
    d = json.loads(text)
    if not isinstance(d, dict):
        raise ValueError("Los ajustes de Studio de esta foto están dañados")
    return text, d


def _write(path: str, text: str) -> None:
    p = RT.settings_path(path)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p + ".tmp", "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(p + ".tmp", p)


class _Start:
    """De dónde parte una foto sin revelar: lo que Events midió en ella y el tipo de su sesión."""

    def __init__(self, cfg: str):
        self.cfg, self.work = cfg, {}

    def _session(self, s: dict) -> tuple[dict, dict]:
        work = os.path.join(PS.out_dir(s), ".phootflow")
        if work not in self.work:
            import session_presets as SP
            import styles as S
            rows = NP._load(os.path.join(work, "analisis.json"))
            st = SP.load_for_session(work) or {}
            st = st.get("values", st)
            self.work[work] = (rows if isinstance(rows, dict) else {},
                               dict(S.all_styles(self.cfg).get(st.get("style"), S.BASE)))
        return self.work[work]

    def __call__(self, row: dict) -> dict:
        import engine as E
        import studio_engine as SE
        rows, style = self._session(row["session"])
        data = (rows.get(row["name"]) or {}).get("data") or {}
        ph = E.Photo(row["path"])
        for k in ("ev", "angle", "crops", "best", "clipped", "noise_y"):
            if data.get(k) is not None:
                setattr(ph, k, data[k])
        return SE.from_style(SE.auto_settings(ph, cam=False), style)


def night_of(row: dict) -> dict | None:
    """{look, k} del look que lleva la foto, o None."""
    try:
        n = _read(row["path"])[1].get(KEY)
    except (OSError, ValueError):
        return None
    return {"look": n.get("look", ""), "k": n.get("k", 100)} if isinstance(n, dict) else None


def _without(d: dict) -> dict:
    """Los ajustes como estaban antes del look; lo cambiado después en Studio se queda."""
    d = dict(d)
    n = d.pop(KEY, None)
    if isinstance(n, dict):
        for k, v in (n.get("after") or {}).items():
            if d.get(k) == v:
                if k in (n.get("before") or {}):
                    d[k] = n["before"][k]
                else:
                    d.pop(k)
    return d


def _with(d: dict, name: str, look: dict, k: float) -> dict:
    """`d` (sin look) con el look puesto."""
    after = mix(d, look, k)
    out = dict(d, **after)
    out[KEY] = {"look": name, "k": round(float(k)), "before": {x: d[x] for x in after if x in d}, "after": after}
    out["_events_override"] = True
    return out


def settings_with(cfg: str, row: dict, look: dict, k: float = 100) -> dict:
    """Los ajustes que tendría la foto (para la vista previa); no escribe nada."""
    import studio_engine as SE
    from workspaces import photo_delivery as FD
    d = _without(_read(row["path"])[1])
    d = d if FD._developed(d) else dict(_Start(cfg)(row), **d)
    return dict(SE.DEFAULTS, **_with(d, "", clean(look), k))


# ------------------------------------------------------------------ ponerlos y quitarlos
def apply(cfg: str, rows: list[dict], name: str, look: dict | None = None, k: float = 100, progress=None,
          cancel=lambda: False) -> dict:
    """Pone el look a las fotos. → {done: [clave], undo: [...], skipped: [(foto, motivo)]}. `undo` es para `undo()`.
    Las que tienen capas de Edits las conservan encima. Las que Edits retoca tal cual, sin revelar, no se tocan."""
    import edits_engine as EE
    import studio_engine as SE
    from workspaces import photo_delivery as FD
    if look is None:
        r = find(cfg, name)
        if r is None:
            raise ValueError(f"No encuentro el look «{name}»")
        look = r["look"]
    look, start = clean(look), _Start(cfg)
    if not look:
        raise ValueError("Ese look no cambia nada")
    if float(k) <= 0:
        return remove(rows, progress, cancel)
    out = {"done": [], "undo": [], "skipped": []}
    for i, row in enumerate(rows):
        if cancel():
            break
        try:
            if not os.path.isfile(row["path"]):
                raise ValueError("No se encuentra la foto")
            base = (EE.load(os.path.dirname(row["path"]), row["path"]) or {}).get("base") or {}
            if base.get("_original"):
                raise ValueError("Está retocada en Edits sin revelar: cámbiale el color allí")
            before, now = _read(row["path"])
            d = _without(now)
            made = bool((now.get(KEY) or {}).get("made")) if KEY in now else not FD._developed(d)
            if KEY not in now and made:
                d = dict({x: v for x, v in (dict(SE.DEFAULTS, **base) if base else start(row)).items()
                          if x not in RT.MARK_KEYS}, **d)
            new = _with(d, name, look, k)
            if made:                              # al quitarlo, la foto vuelve a no tener revelado
                old = now.get(KEY) or {}
                new[KEY].update(made=True, start=old.get("start") or {x: v for x, v in d.items() if x not in RT.MARK_KEYS})
            text = json.dumps(new, ensure_ascii=False)
            if text != before:
                _write(row["path"], text)
                out["undo"].append((row["path"], before, text))
            out["done"].append(row["key"])
        except (OSError, ValueError) as e:
            out["skipped"].append((row["name"], claro(e)))
        if progress:
            progress(i + 1, len(rows))
    return out


def remove(rows: list[dict], progress=None, cancel=lambda: False) -> dict:
    """Quita el look: cada foto vuelve a como estaba antes de ponerlo, con lo que hayas retocado después."""
    out = {"done": [], "undo": [], "skipped": []}
    for i, row in enumerate(rows):
        if cancel():
            break
        try:
            before, now = _read(row["path"])
            if isinstance(now.get(KEY), dict):
                n, d = now[KEY], _without(now)
                rest = {x: v for x, v in d.items() if x not in RT.MARK_KEYS and x != "_events_override"}
                if n.get("made") and all(n.get("start", {}).get(x, NL._neutral(x)) == v for x, v in rest.items()):
                    d = {x: v for x, v in d.items() if x in RT.MARK_KEYS}      # nadie la retocó: sigue la edición de Events
                text = json.dumps(d, ensure_ascii=False) if d else None
                _put(row["path"], text)
                out["undo"].append((row["path"], before, text))
                out["done"].append(row["key"])
        except (OSError, ValueError) as e:
            out["skipped"].append((row["name"], claro(e)))
        if progress:
            progress(i + 1, len(rows))
    return out


def _put(path: str, text: str | None) -> None:
    if text is None:
        try:
            os.remove(RT.settings_path(path))
        except FileNotFoundError:
            pass
    else:
        _write(path, text)


def undo(entries: list) -> list[str]:
    """Deshace un `apply` o un `remove`. Las fotos que han cambiado después no se tocan: devuelve cuáles son."""
    kept = []
    for path, before, after in reversed(entries):
        try:
            now = _read(path)[0]
        except (OSError, ValueError):
            now = ""
        if now == after:
            _put(path, before)
        else:
            kept.append(os.path.basename(path))
    return kept


def in_use(rows: list[dict]) -> dict[str, int]:
    """{look: cuántas fotos lo llevan}."""
    out: dict[str, int] = {}
    for r in rows:
        n = night_of(r)
        if n:
            out[n["look"]] = out.get(n["look"], 0) + 1
    return out
