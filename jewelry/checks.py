"""Avisos antes de fabricar (sin Qt ni OCCT): qué pasa, dónde, por qué importa y de quién es el límite.

Los límites son **del taller** y no vienen puestos: `limits` = {clave: número o {"value", "source"}} con las claves de `LIMITS`. Sin él, no se comprueba y
sale un aviso `missing` que lo dice. El aviso de un grupo de gemas lleva su nombre detrás: «prong@g1»; el de dos que se tocan, los dos: «touch@+g1». Solo es rojo (`stop`) lo que no puede ser con ningún taller; pasar un límite es ámbar (`ask`): se pregunta.

Se miran las medidas de la receta, que son exactas, y lo que mide el motor en el sólido (`solid`). Todo es de la joya terminada: que el modelo aguante la
fundición no se comprueba aquí todavía.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from textos import coma

from . import gems as G
from . import hand as HD
from . import heads as H
from . import pieces as PC
from . import quick as Q
from . import rings as R
from . import stones as ST

STOP, ASK, MISSING = "stop", "ask", "missing"
LIMITS = {"band": "Grosor mínimo del aro (mm)", "thin": "Grosor mínimo de un hilo o una chapa (mm)", "gap": "Hueco mínimo entre garras (mm)", "prong": "Garra mínima (mm)", "wall": "Pared mínima del chatón (mm)", "seat": "Cuánto se puede cortar una garra, como mucho (%)",
          "air": "De la punta de la piedra al dedo, mínimo (mm)", "cover": "Cuánto tiene que tapar la garra de la parte de arriba de la piedra, como poco (%)",
          "between": "Metal mínimo entre las gemas de una hilera, y de ellas al borde (mm)", "under": "Metal mínimo debajo de una gema de una hilera (mm)"}


@dataclass(frozen=True)
class Issue:
    code: str
    level: str
    where: str
    text: str
    why: str = ""
    value: float | None = None
    limit: float | None = None
    source: str = ""


def _mm(v: float) -> str:
    return f"{coma(v):.2f} mm"


def _pct(v: float) -> str:
    return f"{100 * v:.0f} %"


def _limit(limits: dict, k: str) -> tuple[float, str] | None:
    v = limits.get(k)
    v, source = (v.get("value"), str(v.get("source") or "")) if isinstance(v, dict) else (v, "")
    if v is None:
        return None
    if type(v) not in (int, float) or not math.isfinite(v) or v < 0 or (k in ("seat", "cover") and v > 1):
        raise ValueError(f"«{LIMITS[k]}» no vale: {v}")
    return float(v), source


def base(code: str) -> tuple[str, str]:
    """(aviso, grupo) de «prong@g1»; el de la piedra central no lleva grupo. En «touch», los dos: «+g1»."""
    a, _s, b = code.partition("@")
    return a, b


def numbers(ring: dict, gid: str = "") -> dict:
    """Las medidas de un anillo ya limpio, con las de ese grupo por su nombre corto."""
    return H.Names({}, G.prefixes(ring)[gid]).local(R.values(ring))


def cover(ring: dict, gid: str = "") -> float:
    """Qué parte de la corona tapa de verdad cada garra, a lo largo de su bisel."""
    r = R.clean(ring)
    n, st = numbers(r, gid), G.group(r, gid)["setting"] if gid else r["setting"]
    return min(_cover(v) for _a, _d, v in H.claws(n, st))     # en una oval, la que menos


def _cover(v: dict) -> float:
    tip = v["punta"] > 0.1 * v["garra"]
    r = (0.475 if tip else 0.5) * v["garra"]
    return ((v["punta"] if tip else 0) + math.sqrt(max(r * r - v["fuera"] ** 2, 0))) / v["bisel"]


def ring(ring: dict, limits: dict | None = None, volume: float | None = None, density: float | None = None) -> list[Issue]:
    """Los avisos de una joya, primero lo que lo impide. `volume` y `density` = lo que ya se sabe del sólido y de la aleación, para el peso de un pendiente."""
    r, limits = R.clean(ring), limits or {}
    unknown = set(limits) - set(LIMITS)
    if unknown:
        raise ValueError(f"No conozco el límite «{sorted(unknown)[0]}»")
    out, skin = [], "a la piel" if PC.ours(r) else "al dedo"

    def look(k, value, where, what, why, show=_mm, most=False, gid="", limit=""):
        got, code = _limit(limits, limit or k), f"{k}@{gid}" if gid else k
        if got is None:
            if not limit:
                out.append(Issue(code, MISSING, where, f"Sin comprobar: falta el dato de tu taller «{LIMITS[k]}»", why, value))
        elif value > got[0] + 1e-9 if most else value < got[0] - 1e-9:
            out.append(Issue(code, ASK, where, f"{what} {show(value)} y tu límite es {show(got[0])}", why, value, *got))

    def head(stone, st, gid=""):
        tail, name = f"@{gid}" if gid else "", G.label(r, gid) if gid else ""
        v = numbers(r, gid)
        if st["air"] <= 0:
            out.append(Issue("culet" + tail, STOP, name or "Piedra", f"La punta de la piedra llega {skin}", "Pincha y se rompe: sube la piedra", st["air"]))
        else:
            look("air", v["alto"] + ST.heights(stone)["culet"] - v["radio"], name or "Piedra", f"De la punta de la piedra {skin} hay", "Si asoma, pincha y se puede romper", gid=gid)
        if st["type"] == "prongs":
            where = name or "Garras"
            look("prong", st["prong"], where, "La garra mide", "Una garra fina no se llena bien al fundir o se abre con un golpe", gid=gid)
            look("seat", st["cut"], where, "El asiento corta la garra un", "Cuanto más se corta, menos metal sujeta la piedra", _pct, most=True, gid=gid)
            look("cover", cover(r, gid), where, "La garra tapa de la corona un", "Si tapa poco, la piedra se suelta", _pct, gid=gid)
            look("gap", R.prong_gap(r, gid=gid), where, "Entre garras, por abajo, quedan", "Por un hueco estrecho el yeso se rompe al fundir y la garra sale sucia", gid=gid)
        else:
            look("wall", st["wall"], name or "Chatón", "La pared mide", "Una pared fina no se llena bien al fundir y se dobla", gid=gid)
    if PC.ours(r):
        from . import checks_pieces as CP
        CP.look(r, look, out, Issue, volume, density)
        if r["stone"]:
            head(r["stone"], r["setting"])
        for g in r["groups"]:
            gid, name = g["id"], G.label(r, g["id"])
            under, rim = PC.under(r), (r["body"]["width"] - g["stone"]["w"]) / 2
            if under <= 0:
                out.append(Issue(f"culet@{gid}", STOP, name, "La punta de las gemas atraviesa la pulsera", "Pinchan y se rompen", under))
            else:
                look("under", under, name, "Debajo de cada gema quedan", "Con poco metal debajo, el aro se dobla y la gema salta", gid=gid)
            if rim <= 0:
                out.append(Issue(f"rim@{gid}", STOP, name, "Las gemas son más anchas que la pulsera", "No queda metal que las sujete", rim))
            else:
                look("rim", rim, name, "De cada gema al borde del aro quedan", "Con un borde fino, el metal se abolla y la gema se suelta", gid=gid, limit="between")
            look("between", g["gap"], name, "Entre una gema y la siguiente quedan", "Sin metal entre ellas, los granos no agarran y una gema puede saltar a la otra", gid=gid)
        _by_hand(r, look, out)
        return sorted(out, key=lambda i: (STOP, ASK, MISSING).index(i.level))
    look("band", r["band"]["thick"], "Aro", "El aro tiene", "Un aro fino se dobla con el uso, y el pulido lo adelgaza más")
    if r["stone"]:
        head(r["stone"], r["setting"])
    near = G.gaps(r, R.values(r)) if r["groups"] else []
    for g in r["groups"]:
        gid, name = g["id"], G.label(r, g["id"])
        if g["kind"] == "sides":
            head(g["stone"], g["setting"], gid)
            continue
        if g["kind"] == "halo":
            h = G.halo(r, R.values(r))
            look("under", h["under"], name, "Debajo de cada gema quedan", "Con poco metal debajo, la gema salta", gid=gid)
            look("rim", G.HALO["rim"], name, "De cada gema al borde del halo quedan", "Con un borde fino, el metal se abolla y la gema se suelta", gid=gid, limit="between")
            look("between", h["gap"], name, "Entre una gema y la siguiente quedan", "Sin metal entre ellas, los granos no agarran y una gema puede saltar a la otra", gid=gid)
            continue
        v = numbers(r, gid)
        under, rim = v["alto"] + ST.heights(g["stone"])["culet"] - v["radio"], (r["band"]["width"] - g["stone"]["w"]) / 2
        if under <= 0:
            out.append(Issue(f"culet@{gid}", STOP, name, "La punta de las gemas atraviesa el aro y llega al dedo", "Pinchan y se rompen", under))
        else:
            look("under", under, name, "Debajo de cada gema quedan", "Con poco metal debajo, el aro se dobla y la gema salta", gid=gid)
        mine = min((x["gap"] for x in near if x["a"] == x["b"] == gid), default=None)
        if rim <= 0:
            out.append(Issue(f"rim@{gid}", STOP, name, "Las gemas son más anchas que el aro", "No queda metal que las sujete", rim))
        else:
            look("rim", rim, name, "De cada gema al borde del aro quedan", "Con un borde fino, el metal se abolla y la gema se suelta", gid=gid, limit="between")
        if mine is not None and mine >= 0:
            look("between", mine, name, "Entre una gema y la siguiente quedan", "Sin metal entre ellas, los granos no agarran y una gema puede saltar a la otra", gid=gid)
    for x in near:
        if x["gap"] < 0:
            one, two = (G.label(r, k) for k in (x["b"], x["a"]))
            text = f"{one}: se tocan entre sí" if x["a"] == x["b"] else f"{one} y {two[0].lower() + two[1:]} se tocan"
            out.append(Issue(Q.pair("touch", x), STOP, one, text, "Dos gemas que se tocan se rompen, y sus garras no se pueden cerrar", x["gap"]))
    _by_hand(r, look, out)
    return sorted(out, key=lambda i: (STOP, ASK, MISSING).index(i.level))


def _by_hand(r: dict, look, out: list) -> None:
    """Las gemas engastadas en FORMS: se miran como las de una hilera."""
    mine, rows = HD.ours(r) if r.get("extra") else [], list(HD.lines(r).items())
    for i, (k, items) in enumerate(rows):
        t = HD.called(items)
        name = t[0].upper() + t[1:]
        if items[0]["under"] is not None:
            under = min(g["under"] for g in items if g["under"] is not None)
            if under <= 0:
                out.append(Issue(f"culet@{k}", STOP, name, f"{name}: la punta atraviesa el metal", "Pincha el dedo y se rompe", under))
            else:
                look("under", under, name, "Debajo de cada gema quedan", "Con poco metal debajo, el aro se dobla y la gema salta", gid=k)
        gap = min((HD.apart(a, b) for j, a in enumerate(items) for b in items[:j]), default=None)
        if gap is not None and gap < 0:
            out.append(Issue(f"touch@{k}+{k}", STOP, name, f"{name}: se tocan entre sí", "Dos gemas que se tocan se rompen, y sus garras no se pueden cerrar", gap))
        elif gap is not None:
            look("between", gap, name, "Entre una gema y la siguiente quedan", "Sin metal entre ellas, los granos no agarran y una gema puede saltar a la otra", gid=k)
        for j, other, label in [(j, g, HD.called(g)) for j, g in rows[:i]] + [(gid, [g for g in mine if g["id"] == gid], G.label(r, gid).lower()) for gid in dict.fromkeys(g["id"] for g in mine)]:
            near = min(HD.apart(a, b) for a in items for b in other)
            if near < 0:
                out.append(Issue(f"touch@{j}+{k}", STOP, name, f"{name} y {label}: se tocan", "Dos gemas que se tocan se rompen, y sus garras no se pueden cerrar", near))


def engraved(r: dict, cuts, limits: dict) -> list[Issue]:
    """Lo grabado en FORMS, medido por el motor: que quepa y que no deje el metal fino debajo. El mínimo es el del aro o el de las chapas."""
    out, k = [], "band" if not PC.ours(r) or r["kind"] == "bracelet" and r["base"] in PC.RIGID else "thin"
    for c in cuts:
        what = f"«{c['what']}»" if c["what"] else "El grabado"
        if c["past"]:
            out.append(Issue("engrave_past", ASK, "Grabado", f"{what} no cabe en su cara", "Se corta en el borde. En FORMS puedes hacerlo más pequeño"))
    low = min((c for c in cuts if c["left"] is not None and not c["past"]), key=lambda c: c["left"], default=None)
    got = _limit(limits, k)
    if low is None:
        return out
    if low["left"] <= 1e-3:
        out.append(Issue("engrave", STOP, "Grabado", "El grabado atraviesa el metal", "No queda nada debajo. Hazlo menos hondo en FORMS", low["left"]))
    elif got is None:
        out.append(Issue("engrave", MISSING, "Grabado", f"Sin comprobar: falta el dato de tu taller «{LIMITS[k]}»", "Al grabar queda menos metal debajo", low["left"]))
    elif low["left"] < got[0] - 1e-9:
        out.append(Issue("engrave", ASK, "Grabado", f"Debajo del grabado quedan {_mm(low['left'])} y tu límite es {_mm(got[0])}", "Al grabar queda menos metal debajo", low["left"], *got))
    return out


def solid(result: dict) -> list[Issue]:
    """Lo que dice el motor (`Engine.call("rebuild", …)`): ¿ha salido entero, válido y de una pieza?"""
    out = [Issue("engine", STOP, str(f.get("feature") or ""), f["message"], "La pieza no está completa") for f in result["failed"]]
    b = result.get("body")
    if not b or not b["volume"] > 0:
        return [*out, Issue("empty", STOP, "Pieza", "No hay ninguna pieza que fabricar")]
    if not b["valid"]:
        out.append(Issue("invalid", STOP, "Pieza", "El sólido no es válido", "La impresora podría dejar huecos"))
    if b["solids"] != 1 or len(result.get("bodies") or [b]) != 1:
        out.append(Issue("loose", STOP, "Pieza", "Hay trozos sueltos", "Al fundir saldrían piezas separadas"))
    return out
