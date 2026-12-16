"""Notas al pie de Flow (sin interfaz; QtGui solo para medir, como `flow_text`).

Datos, en la historia (`doc["stories"][sid]`):
- `s["notes"]` = {nid: {"text": str}}: el texto de cada nota.
- La llamada es un tramo del texto de la historia con `{"fn": nid, "sup": True}` y el número como texto (lo pinta
  Graphics volado: `graphics_engine.RUN_KEYS`). `renumber` rehace los números por orden de aparición (1, 2, 3…
  por historia).

Maquetado (`fit`, desde `flow_text.reflow`): las notas de las llamadas que caen en un marco van al pie de **ese**
marco; el texto del marco cabe en el alto que dejan libre (el marco no cambia de tamaño). Si las notas no dejan
sitio a la línea de su llamada, la llamada pasa al marco siguiente con su nota. Las notas son elementos de texto
generados (`el["fn_of"]` = marco, bloqueados) con una raya encima (`el["fn_rule"]`); `place` los crea, actualiza
o quita en cada reflujo. Sin notas en ninguna historia no se toca nada.

Una nota sin llamada (p. ej. si se reescribió el texto sin ella) no se borra: `orphans` la dice.
"""
from __future__ import annotations

import graphics_engine as G

NOTE_SCALE = 0.75      # tamaño de letra de las notas respecto al del marco
NOTE_LINE = 1.2        # interlineado de las notas
GAP = 0.6              # hueco entre el texto y la raya, en tamaños de letra de la nota
MAX_SHARE = 0.6        # las notas no ocupan más de esta parte del marco
RULE_SHARE = 0.33      # largo de la raya respecto al ancho del marco
NUM_SEP = " "     # entre el número y el texto de la nota


# ------------------------------------------------------------------ datos
def _nid(s: dict) -> str:
    n = 1
    while f"n{n}" in (s.get("notes") or {}):
        n += 1
    return f"n{n}"


def _runs(s: dict) -> list[dict]:
    runs = s.get("runs") or []
    if runs and "".join(r.get("t", "") for r in runs) == s.get("text", ""):
        return runs
    return [{"t": s.get("text", "")}] if s.get("text") else []


def _set_runs(s: dict, runs: list[dict]) -> None:
    runs = [r for r in runs if r.get("t")]
    s["text"] = "".join(r["t"] for r in runs)
    if any(len(r) > 1 for r in runs):
        s["runs"] = runs
    else:
        s.pop("runs", None)


def refs(s: dict) -> list[tuple[int, int, str]]:
    """Llamadas de la historia en orden: [(inicio, fin, nid)] en caracteres de `s["text"]`."""
    out, pos = [], 0
    for r in _runs(s):
        t = r.get("t", "")
        if r.get("fn"):
            out.append((pos, pos + len(t), r["fn"]))
        pos += len(t)
    return out


def has_notes(doc: dict) -> bool:
    return any(s.get("notes") for s in (doc.get("stories") or {}).values())


def renumber(s: dict) -> None:
    """Números de las llamadas por orden de aparición (1, 2, 3…)."""
    runs, n = [dict(r) for r in _runs(s)], 0
    for r in runs:
        if r.get("fn"):
            n += 1
            r["t"], r["sup"] = str(n), True
    if runs:
        _set_runs(s, runs)


def numbers(s: dict) -> dict:
    """{nid: número} de las notas con llamada."""
    return {nid: i + 1 for i, (_, _, nid) in enumerate(refs(s))}


def notes_list(s: dict) -> list[tuple[int, str, str]]:
    """[(número, nid, texto)] en orden de aparición."""
    notes = s.get("notes") or {}
    return [(n, nid, notes.get(nid, {}).get("text", "")) for nid, n in numbers(s).items()]


def orphans(s: dict) -> list[str]:
    """Notas que ya no tienen llamada en el texto."""
    have = set(numbers(s))
    return [nid for nid in (s.get("notes") or {}) if nid not in have]


def add_note(doc: dict, sid: str, at: int, text: str) -> str:
    """Llamada nueva en el carácter `at` del texto de la historia y su nota. Devuelve el id de la nota."""
    s = doc["stories"][sid]
    at = max(0, min(int(at), len(s.get("text", ""))))
    nid = _nid(s)
    out, pos, done = [], 0, False
    for r in _runs(s):
        t = r.get("t", "")
        if not done and pos <= at <= pos + len(t) and not (r.get("fn") and pos < at < pos + len(t)):
            k = at - pos
            if k:
                out.append(dict(r, t=t[:k]))
            out.append({"t": "0", "fn": nid, "sup": True})
            if t[k:]:
                out.append(dict(r, t=t[k:]))
            done = True
        else:
            out.append(dict(r))
        pos += len(t)
    if not done:
        out.append({"t": "0", "fn": nid, "sup": True})
    _set_runs(s, out)
    s.setdefault("notes", {})[nid] = {"text": text}
    renumber(s)
    _reflow(doc)
    return nid


def set_note(doc: dict, sid: str, nid: str, text: str) -> None:
    s = doc["stories"][sid]
    s.setdefault("notes", {})[nid] = dict(s["notes"].get(nid) or {}, text=text)
    _reflow(doc)


def remove_note(doc: dict, sid: str, nid: str) -> None:
    """Quita la nota y su llamada."""
    s = doc["stories"][sid]
    _set_runs(s, [dict(r) for r in _runs(s) if r.get("fn") != nid])
    (s.get("notes") or {}).pop(nid, None)
    if not s.get("notes"):
        s.pop("notes", None)
    renumber(s)
    _reflow(doc)


def _reflow(doc: dict) -> None:
    import flow_text as FT
    FT.reflow(doc)


# ------------------------------------------------------------------ maquetado
def note_element(fr: dict, items: list[tuple[int, str]]) -> dict:
    """Elemento de texto con las notas [(número, texto)] al ancho del marco (sin posición vertical aún)."""
    size = float(fr.get("size", 24)) * NOTE_SCALE
    runs, first = [], True
    for n, text in items:
        if not first:
            runs.append({"t": "\n"})
        runs.append({"t": str(n), "sup": True})
        runs.append({"t": NUM_SEP + (text or "")})
        first = False
    el = G.base_el("text", fr["x"], fr["y"], fr["w"], 1.0, text="", font=fr.get("font", "Segoe UI"), size=size,
                   bold=False, italic=False, color=fr.get("color", "#05070F"), align="left", line=NOTE_LINE,
                   spacing=0.0, upper=False, locked=True, name="Notas al pie")
    G.set_runs(el, G.clean_runs(runs) or [{"t": "".join(r["t"] for r in runs)}])
    el["h"] = measure(el)
    return el


def measure(el: dict) -> float:
    """Alto del texto `el` (con Qt, el maquetado de Graphics; sin aplicación Qt, una estimación)."""
    try:
        from PySide6.QtGui import QGuiApplication
        if QGuiApplication.instance() is None:
            raise RuntimeError
        _, h = G._text_layout(el)
        return float(h)
    except Exception:
        size, w = float(el.get("size", 18)), float(el["w"])
        per_line = max(1, int(w / (size * 0.55)))
        lines = sum(max(1, -(-len(p) // per_line)) for p in el.get("text", "").split("\n"))
        return lines * size * float(el.get("line", NOTE_LINE))


def block_height(fr: dict, items: list[tuple[int, str]]) -> float:
    """Alto que quitan al marco las notas `items` (raya y hueco incluidos), con el tope `MAX_SHARE`."""
    if not items:
        return 0.0
    gap = float(fr.get("size", 24)) * NOTE_SCALE * GAP
    return min(note_element(fr, items)["h"] + gap, float(fr["h"]) * MAX_SHARE)


def fit(s: dict, fr: dict, rest: str, runs: list[dict], pos: int, n: int, measure_fit) -> tuple[int, list[str]]:
    """Con notas: cuántos caracteres de `rest` (que empieza en `pos` de la historia) caben en el marco dejando sitio
    a las notas de las llamadas que entran, y qué notas van en él. `n` = lo que cabe sin notas;
    `measure_fit(frame, n_max)` mide como `flow_text.fit_chars`."""
    rf = refs(s)
    if not rf or not s.get("notes"):
        return n, []
    nums = numbers(s)
    notes = s["notes"]

    def inside(k):           # llamadas enteras dentro de [pos, pos + k)
        return [nid for a, b, nid in rf if a >= pos and b <= pos + k and nid in notes]

    def items(ids):
        return [(nums[i], notes[i].get("text", "")) for i in ids]

    want = inside(n)
    if not want:
        return n, []
    best = None
    for _ in range(4):
        h = max(0.0, float(fr["h"]) - block_height(fr, items(want)))
        k = measure_fit(dict(fr, h=h), n)
        got = inside(k)
        if set(got) <= set(want):          # cabe: las notas que entran ocupan como mucho lo reservado
            best = (k, got)
            if got == want:
                break
            want = got
            if not want:
                break
        else:
            break
    if best is None:
        return 0, []
    k, got = best
    # se reservó sitio para notas que al final no entran: se vuelve a medir con el de las que sí, sin pasar de la
    # primera llamada que se queda fuera (esa va al marco siguiente con su nota)
    left = [a - pos for a, b, nid in rf if a >= pos and nid in notes and nid not in got]
    h = max(0.0, float(fr["h"]) - block_height(fr, items(got)))
    k2 = measure_fit(dict(fr, h=h), n)
    if left:
        k2 = min(k2, min(left))
    return max(k, k2), got


def place(doc: dict, placed: dict[str, list[str]]) -> None:
    """Notas al pie de cada marco (`placed` = {marco: [nid]}): crea, actualiza o quita sus elementos."""
    sts = doc.get("stories") or {}
    by_frame = {}
    for i, pg in enumerate(doc["pages"]):
        for e in pg["elements"]:
            if e.get("fn_of"):
                by_frame.setdefault(e["fn_of"], {})["rule" if e.get("fn_rule") else "note"] = (i, e)
    frames = {e["id"]: (i, e) for i, pg in enumerate(doc["pages"]) for e in pg["elements"] if e.get("story")}
    for fid, olds in by_frame.items():          # marcos que ya no tienen notas
        if placed.get(fid):
            continue
        for i, e in olds.values():
            doc["pages"][i]["elements"].remove(e)
    for fid, ids in placed.items():
        if not ids or fid not in frames:
            continue
        i, fr = frames[fid]
        s = sts.get(fr.get("story") or "") or {}
        nums, notes = numbers(s), s.get("notes") or {}
        el = note_element(fr, [(nums[n], notes[n].get("text", "")) for n in ids if n in nums])
        el["h"] = min(el["h"], float(fr["h"]) * MAX_SHARE)
        el["y"] = float(fr["y"]) + float(fr["h"]) - el["h"]
        el["fn_of"] = fid
        gap = float(fr.get("size", 24)) * NOTE_SCALE * GAP
        lw = max(0.5, float(fr.get("size", 24)) * 0.04)
        rule = G.base_el("shape", fr["x"], el["y"] - gap / 2 - lw / 2, float(fr["w"]) * RULE_SHARE, lw,
                         shape="rect", fill=fr.get("color", "#05070F"), stroke="#05070F", stroke_w=0.0, radius=0.0,
                         locked=True, name="Raya de las notas", fn_of=fid, fn_rule=True)
        pg = doc["pages"][i]["elements"]
        olds = by_frame.get(fid, {})
        for key, new in (("note", el), ("rule", rule)):
            if key in olds and olds[key][0] == i and olds[key][1] in pg:
                old = olds[key][1]
                keep = old["id"]
                old.clear()
                old.update(new, id=keep)
            else:
                if key in olds:
                    oi, oe = olds[key]
                    if oe in doc["pages"][oi]["elements"]:
                        doc["pages"][oi]["elements"].remove(oe)
                pg.insert(pg.index(fr) + 1, new)


def preflight(doc: dict) -> list[str]:
    """Avisos: notas sin llamada y llamadas sin nota."""
    out = []
    for s in (doc.get("stories") or {}).values():
        if s.get("notes") and orphans(s):
            out.append(f"{len(orphans(s))} notas sin llamada en el texto")
        lost = [nid for _, _, nid in refs(s) if nid not in (s.get("notes") or {})]
        if lost:
            out.append(f"{len(lost)} llamadas de nota sin texto de nota")
    return out
