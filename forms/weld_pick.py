"""Pieza soldada, sin Qt ni OCCT: lo que se puede señalar en ella. Qué esquinas hay y cómo se encuentran, dónde cabe una cartela, una tapa o
un pie, qué es igual a qué (para hacerlo en todas a la vez), y la lista de corte como tabla.

`s` es siempre lo que devuelve `forms.weld.solve`.
"""
from __future__ import annotations

import csv
import io
import math

from . import weld as W

PAIR = (("miter", "A inglete", "Los dos en bisel. Queda cerrada y limpia."), ("a", "A tope, sigue A", "A llega hasta el final; B se queda corto."),
        ("b", "A tope, sigue B", "Al revés que la anterior."), ("cope", "Adaptado", "La punta copia la forma del otro. Para tubo redondo."))
ONE = (("butt", "A tope", "A se corta plano contra el otro."), ("cope", "Adaptado", "La punta copia la forma del otro. Para tubo redondo."))


def _sort(me) -> tuple:
    """Lo que hace parecido a un trozo de otro: su perfil, su largo y si va tumbado."""
    return me.m["profile"], round(me.long, 1), round(abs(me.d[2]), 3)


def _angle(a, b) -> float:
    return round(math.degrees(math.acos(min(1.0, abs(W.dot(a.d, b.d))))), 1)


def corners(s: dict) -> list[dict]:
    """Cada encuentro que se puede cambiar: {p, a, ea, b: [ids], eb, pair, sig}. `pair` = acaban los dos ahí y se decide cómo; si no, solo cambia
    la punta de `a`, que llega contra `b`. Los que tienen la misma `sig` son iguales."""
    ms, out, seen = s["members"], [], []
    for me in ms.values():
        for end in "ab":
            p = me.p if end == "a" else me.q
            if any(math.dist(p, q) < W.NEAR for q in seen):
                continue
            seen.append(p)
            here = [(o, e) for o in W.legs(ms) if (e := o.has(p))]
            ends, mid = [(o, e) for o, e in here if e != "mid"], [o for o, e in here if e == "mid"]
            pair = None
            if not mid and len(ends) > 1:
                pair = _pair(ends)
            if pair:
                (a, ea), (b, eb) = pair
                out.append({"p": p, "a": a.id, "ea": ea, "b": [b.id], "eb": eb, "pair": True, "sig": ("pair", *sorted((_sort(a), _sort(b))), _angle(a, b))})
            for o, e in ends:
                if pair and o in (pair[0][0], pair[1][0]):
                    continue
                to = [x for x in (mid or ([pair[0][0], pair[1][0]] if pair else [])) if x is not o and abs(W.dot(x.d, o.d)) < 0.9999]
                if to:
                    out.append({"p": p, "a": o.id, "ea": e, "b": [x.id for x in to], "eb": "", "pair": False,
                                "sig": ("one", _sort(o), *sorted((_sort(x), _angle(o, x)) for x in to))})
    return out


def _pair(ends: list) -> tuple | None:
    """Los dos que se reparten la esquina: los que ya van a inglete o de los que uno sigue; si no, los dos primeros que no van en línea."""
    for o, e in ends:
        x = getattr(o, "m_end", {}).get(e, {})
        to = x.get("with") if x.get("type") == "miter" else (x.get("to") or [""])[0] if x.get("type") == "over" else ""
        other = next(((q, k) for q, k in ends if q.id == to), None)
        if other:
            return (o, e), other
    for i, a in enumerate(ends):
        for b in ends[i + 1:]:
            if abs(W.dot(a[0].d, b[0].d)) < 0.9999:
                return a, b
    return None


def now(s: dict, c: dict) -> tuple[str, float | str]:
    """(cómo se encuentran: una clave de `PAIR` u `ONE`, separación)"""
    x = getattr(s["members"][c["a"]], "m_end", {}).get(c["ea"], {"type": "free"})
    if not c["pair"]:
        return ("cope" if x["type"] == "cope" else "butt" if x["type"] == "butt" else ""), x.get("gap") or 0
    y = getattr(s["members"][c["b"][0]], "m_end", {}).get(c["eb"], {"type": "free"})
    if x["type"] == "miter":
        return "miter", x.get("gap") or 0
    if y["type"] == "cope" and x["type"] == "over":
        return "cope", y.get("gap") or 0
    if x["type"] == "over":
        return "a", y.get("gap") or 0
    if y["type"] == "over":
        return ("cope", x.get("gap") or 0) if x["type"] == "cope" else ("b", x.get("gap") or 0)
    return "", 0


def set_corner(w: dict, c: dict, how: str, gap=0) -> None:
    """Cambia cómo se encuentran. Una separación va una vez, en el que se queda corto; a inglete, mitad en cada uno."""
    a = W.find(w, c["a"]).setdefault("ends", {})
    if not c["pair"]:
        a[c["ea"]] = {"type": how, "to": list(c["b"]), "gap": gap}
        return
    b = W.find(w, c["b"][0]).setdefault("ends", {})
    if how == "miter":
        a[c["ea"]], b[c["eb"]] = {"type": "miter", "with": c["b"][0], "gap": gap}, {"type": "miter", "with": c["a"], "gap": gap}
    elif how in ("a", "cope"):
        a[c["ea"]], b[c["eb"]] = {"type": "over", "to": [c["b"][0]]}, {"type": "butt" if how == "a" else "cope", "to": [c["a"]], "gap": gap}
    else:
        b[c["eb"]], a[c["ea"]] = {"type": "over", "to": [c["a"]]}, {"type": "butt", "to": [c["b"][0]], "gap": gap}


def alike(rows: list[dict], one: dict) -> list[dict]:
    return [r for r in rows if r["sig"] == one["sig"]]


# ------------------------------------------------------------------------------------------------- sitios para placas
def nooks(s: dict, side: float = 60) -> list[dict]:
    """Los rincones entre dos trozos donde cabe una cartela: {key, a, b, flip, p (dónde se marca), sig}."""
    ms, out = [m for m in W.legs(s["members"]) if m.id not in s["errors"] and not m.round], []
    for i, a in enumerate(ms):
        for b in ms[i + 1:]:
            if a.id == b.id or abs(W.dot(a.d, b.d)) > 0.9999:
                continue
            at = next(((ea, eb) for p in (a.p, a.q, b.p, b.q) if (ea := a.has(p)) and (eb := b.has(p))), None)
            if at is None:
                continue
            for fa in ((0, 1) if at[0] == "mid" else (0,)):
                for fb in ((0, 1) if at[1] == "mid" else (0,)):
                    flip = [fa, fb]
                    try:
                        c, u1, u2 = W.nook(a, b, flip)[:3]
                    except ValueError:
                        continue
                    k = min(side, a.long, b.long) / 3
                    out.append({"key": ("g", a.id, b.id, fa, fb), "a": a.id, "b": b.id, "flip": flip, "p": W.add(W.add(c, u1, k), u2, k),
                                "sig": ("g", *sorted(((_sort(a), at[0] == "mid"), (_sort(b), at[1] == "mid"))), _angle(a, b))})
    return out


def tips(s: dict) -> list[dict]:
    """Las puntas a escuadra que no van contra nada, donde cabe una tapa o un pie: {key, member, end, p, sig}."""
    out = []
    for me in s["members"].values():
        for e in "ab":
            if me.id not in s["errors"] and getattr(me, "m_end", {}).get(e, {}).get("type") == "free":
                t = me.tip(e)
                p = t.at((0, 0), t.z0 if e == "a" else t.z1)
                out.append({"key": ("e", me.id, e), "member": me.id, "end": e, "p": p, "sig": ("e", _sort(me), round(me.away(e)[2], 2))})
    return out


def spot_of(w: dict, g: dict) -> tuple:
    """El sitio de una placa que ya está puesta, con la misma `key`."""
    if g["type"] == "gusset":
        a, b = g["members"]
        f = list(g.get("flip") or (0, 0))
        ids = [m["id"] for m in w["members"]]
        if a in ids and b in ids and ids.index(a) > ids.index(b):
            a, b, f = b, a, f[::-1]
        return ("g", a, b, int(f[0]), int(f[1]))
    return ("e", g["member"], g["end"]) if g["type"] in ("cap", "foot") else ("s", g["id"])


def same_plates(w: dict, g: dict) -> list[str]:
    """Las placas iguales a esa, con ella: mismas medidas y material."""
    keep = lambda x: {k: v for k, v in x.items() if k not in ("id", "member", "members", "end", "flip", "name", "side", "at")}  # noqa: E731
    return [x["id"] for x in w["plates"] if keep(x) == keep(g)]


# ------------------------------------------------------------------------------------------------- cordones
def _what(w: dict, s: dict, i: str) -> tuple:
    if i in s["members"]:
        return _sort(s["members"][i])
    g = W.find(w, i)
    return g["type"], repr(g.get("size")), repr(g.get("t"))


def places(w: dict, s: dict, touch: list[dict]) -> list[dict]:
    """Cada sitio donde se puede soldar: {key, a, b, kind, lines, mm, bead (el id del que ya hay, o «»), sig}."""
    have = {(frozenset((b["a"], b["b"])), b["type"]): b["id"] for b in w["beads"]}
    out = []
    for t in touch:
        for kind, lines in t["lines"].items():
            mm = t["kinds"][kind]
            out.append({"key": (t["a"], t["b"], kind), "a": t["a"], "b": t["b"], "kind": kind, "lines": lines, "mm": mm,
                        "bead": have.get((frozenset((t["a"], t["b"])), kind), ""),
                        "sig": (kind, round(mm), *sorted((_what(w, s, t["a"]), _what(w, s, t["b"])), key=repr))})
    return out


def reach(w: dict, s: dict, a: str, b: str) -> str:
    """Alarga (o acorta) hasta tocar: la punta de `a` más cercana a `b`, a tope contra él; si `a` no puede, al revés. Devuelve el que ha cambiado."""
    ms = s["members"]
    if a not in ms or b not in ms:
        raise ValueError("Solo se alarga un trozo de perfil: mueve la placa")
    if ms[a].bends or ms[b].bends:
        raise ValueError("Un tubo doblado no se alarga solo: mueve su punta")
    why = ""
    for me, o in ((ms[a], ms[b]), (ms[b], ms[a])):
        gaps = {e: math.dist(p, W.add(o.p, o.d, max(0.0, min(o.long, W.dot(W.sub(p, o.p), o.d))))) for e, p in (("a", me.p), ("b", me.q))}
        end = min(gaps, key=gaps.get)
        test = {**w, "members": [{**m, "ends": {**m.get("ends", {}), end: {"type": "butt", "to": [o.id]}}} if m["id"] == me.id else m for m in w["members"]]}
        got = W.solve(test)
        if me.id in got["errors"]:
            why = got["errors"][me.id]
            continue
        n = got["members"][me.id]
        tip = n.at((0, 0), n.z0 if end == "a" else n.z1)
        t = W.dot(W.sub(tip, o.o), o.d)
        if -o.reach(o.d) - 1e-6 <= t <= o.long + 1e-6 and all(abs(W.dot(W.sub(tip, o.o), v)) <= h / 2 + n.reach(v) + 1e-3
                                                             for v, h in ((o.x, o.sec["w"]), (o.y, o.sec["h"]))):
            W.find(w, me.id).setdefault("ends", {})[end] = {"type": "butt", "to": [o.id]}
            return me.id
        why = "Alargado no llegaría a tocarlo: sus líneas no se cruzan"
    raise ValueError(why)


# ------------------------------------------------------------------------------------------------- la lista
def num(v: float, dec: int = 1) -> str:
    t = f"{v:.{dec}f}"
    return (t.rstrip("0").rstrip(".") if "." in t else t).replace(".", ",")


def cuts(r: dict) -> str:
    return " y ".join(r["angles"]) + (" · " + r["bends"] if r.get("bends") else "")


def kilos(v, n: int | None = None) -> str:
    """Un peso, o una raya si no se sabe."""
    return "—" if v is None else num(v) if n is None else num(v, n)


def plate_size(r: dict) -> str:
    return f"{num(r['size'][0])} × {num(r['size'][1])} × {num(r['t'])}"


def table(cut: dict) -> list[list[str]]:
    """La lista de corte con su cabecera, tal como se copia o se guarda."""
    rows = [["Letra", "Trozo", "Perfil", "Material", "Cuántos", "Largo (mm)", "Cortes", "Peso (kg)"]]
    for r in cut["rows"]:
        rows.append([r["letter"], r["name"] or r["size"], r["size"], r["material"], str(r["count"]), num(r["length"]), cuts(r), kilos(r["kg"], 2)])
    for r in cut["plates"]:
        rows.append(["", r["name"], f"{'Chapa plegada' if 'plegada' in r['name'] else 'Chapa'} de {num(r['t'])} mm", r["material"], str(r["count"]),
                     f"{num(r['size'][0])} × {num(r['size'][1])}", "", kilos(r["kg"], 2)])
    return rows


def write_csv(path: str, cut: dict, plan: list[dict]) -> None:
    """Para una hoja de cálculo: con «;», coma decimal y la marca que Excel necesita para las tildes."""
    f = io.StringIO()
    out = csv.writer(f, delimiter=";", lineterminator="\r\n")
    out.writerows(table(cut))
    out.writerow([])
    out.writerow(["Barra", "Perfil", "Material", "Barra de (mm)", "Trozos", "Sobran (mm)"])
    for g in plan:
        for i, b in enumerate(g["bars"], 1):
            out.writerow([str(i), g["size"], g["material"], num(g["bar"]), " + ".join(f"{k} {num(v)}" for k, v in b["pieces"]), num(b["left"])])
    with open(path, "w", encoding="utf-8-sig", newline="") as h:
        h.write(f.getvalue())
