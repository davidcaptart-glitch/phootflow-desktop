"""Álbumes de laboratorio y presupuesto (FLW-13), sin Qt.

Cada perfil de fabricante (`production.Profiles`) puede llevar los álbumes que hace ese laboratorio, **tal como los
escribe el usuario** con lo que le dice su laboratorio: ningún dato de ningún fabricante viene incluido ni se
supone. Lo que falta se dice («falta el precio base»), nunca se rellena.

  profile["albums"] = [{id, name, w_mm, h_mm, min_pages, max_pages, step, cover, paper, leaf_mm,
                        price: {base, base_pages, per_step, cover}, notes}]
  profile["album_extras"] = [{id, name, price, per: "album"|"page"|"order"}]      (caja, estuche, laminado…)
  profile["quote"] = {currency, tax_pct, tax_name, breaks: [[cantidad, descuento %]…], shipping}

`quote(perfil, álbum, páginas, cantidad, extras)` = líneas con su importe, total y avisos. Los precios no
salen de PhootFlow ni van a ningún sitio: son los del usuario para hacer su presupuesto.
"""
from __future__ import annotations

import copy
import math
import uuid

import flow_model as FM
import graphics_engine as G
import production as PR

PER = {"album": "por álbum", "page": "por página", "order": "por pedido"}
COVERS = {"": "Sin decir", "hard": "Tapa dura", "soft": "Tapa blanda", "layflat": "Lay-flat", "other": "Otra"}

ALBUM_DEFAULTS = {"id": "", "name": "", "w_mm": 0.0, "h_mm": 0.0, "min_pages": 0, "max_pages": 0, "step": 2,
                  "cover": "", "paper": "", "leaf_mm": 0.0,
                  "price": {"base": None, "base_pages": 0, "per_step": None, "cover": None}, "notes": ""}
QUOTE_DEFAULTS = {"currency": "€", "tax_pct": 0.0, "tax_name": "IVA", "breaks": [], "shipping": None}


def _num(v):
    try:
        return None if v is None or v == "" else float(v)
    except (TypeError, ValueError):
        return None


def normalize_album(a: dict) -> dict:
    out = copy.deepcopy(ALBUM_DEFAULTS)
    for k, v in (a or {}).items():
        if k == "price" and isinstance(v, dict):
            out["price"].update({kk: _num(vv) if kk != "base_pages" else int(vv or 0) for kk, vv in v.items()})
        else:
            out[k] = v
    for k in ("w_mm", "h_mm", "leaf_mm"):
        out[k] = float(out.get(k) or 0.0)
    for k in ("min_pages", "max_pages", "step"):
        out[k] = int(out.get(k) or 0)
    out["step"] = max(1, out["step"])
    if not out["id"]:
        out["id"] = "a" + uuid.uuid4().hex[:10]
    return out


def albums(profile: dict) -> list[dict]:
    return [normalize_album(a) for a in (profile.get("albums") or [])]


def album(profile: dict, aid: str) -> dict | None:
    return next((a for a in albums(profile) if a["id"] == aid), None)


def set_album(profile: dict, a: dict) -> dict:
    """Añade o sustituye (por id) un álbum del perfil. Devuelve el álbum guardado."""
    a = normalize_album(a)
    lst = [x for x in albums(profile) if x["id"] != a["id"]]
    old = [x["id"] for x in albums(profile)]
    if a["id"] in old:
        lst.insert(old.index(a["id"]), a)
    else:
        lst.append(a)
    profile["albums"] = lst
    return a


def remove_album(profile: dict, aid: str) -> None:
    profile["albums"] = [a for a in albums(profile) if a["id"] != aid]


def extras(profile: dict) -> list[dict]:
    out = []
    for e in profile.get("album_extras") or []:
        e = dict({"id": "", "name": "", "price": None, "per": "album"}, **e)
        e["price"] = _num(e["price"])
        if e["per"] not in PER:
            e["per"] = "album"
        if not e["id"]:
            e["id"] = "x" + uuid.uuid4().hex[:8]
        out.append(e)
    return out


def quote_settings(profile: dict) -> dict:
    q = dict(QUOTE_DEFAULTS, **(profile.get("quote") or {}))
    q["tax_pct"] = float(q.get("tax_pct") or 0.0)
    q["shipping"] = _num(q.get("shipping"))
    br = []
    for b in q.get("breaks") or []:
        try:
            br.append([int(b[0]), float(b[1])])
        except (TypeError, ValueError, IndexError):
            pass
    q["breaks"] = sorted(br)
    return q


# ------------------------------------------------------------------ comprobar páginas y medida
def page_issues(a: dict, pages: int) -> list[str]:
    """Lo que no cuadra entre un número de páginas y lo que admite el álbum (frases para el usuario)."""
    out = []
    if a["min_pages"] and pages < a["min_pages"]:
        out.append(f"Tiene {pages} páginas; el álbum «{a['name']}» empieza en {a['min_pages']}.")
    if a["max_pages"] and pages > a["max_pages"]:
        out.append(f"Tiene {pages} páginas; el álbum «{a['name']}» admite como mucho {a['max_pages']}.")
    if a["step"] > 1 and pages % a["step"]:
        n = math.ceil(pages / a["step"]) * a["step"]
        out.append(f"Las páginas van de {a['step']} en {a['step']}: con {pages} habría que llegar a {n}.")
    return out


def fit_pages(a: dict, pages: int) -> int:
    """Páginas que cobraría el laboratorio: lo pedido subido al múltiplo y al mínimo (sin pasar del máximo)."""
    n = max(pages, a["min_pages"] or 0)
    n = math.ceil(n / a["step"]) * a["step"]
    return min(n, a["max_pages"]) if a["max_pages"] else n


def doc_issues(doc: dict, a: dict) -> list[str]:
    """Medida y páginas del documento frente al álbum (sin contar la cubierta)."""
    out = []
    inner = [i for i, pg in enumerate(doc["pages"]) if not pg.get("cover")]
    if not inner:
        return ["El documento no tiene páginas interiores."]
    if a["w_mm"] and a["h_mm"]:
        w, h = PR.trim_mm(doc, inner[0])
        if abs(w - a["w_mm"]) > 0.5 or abs(h - a["h_mm"]) > 0.5:
            out.append(f"La página mide {w:g} × {h:g} mm y el álbum «{a['name']}» {a['w_mm']:g} × {a['h_mm']:g} mm.")
    return out + page_issues(a, len(inner))


# ------------------------------------------------------------------ presupuesto
def _money(v: float, cur: str) -> str:
    s = f"{v:,.2f}".replace(",", "\u202f").replace(".", ",").replace("\u202f", ".")
    return f"{s} {cur}".strip()


def quote(profile: dict, aid: str, pages: int, qty: int = 1, extra_ids=(), extra_qty: dict | None = None) -> dict:
    """Presupuesto de `qty` álbumes de `pages` páginas con los precios del usuario.
    → {ok, lines: [{text, amount}], subtotal, discount, tax, total, currency, pages_billed, warnings, missing, text}.
    `ok` False si falta algún precio necesario (en `missing`): no se calcula un total a medias."""
    a = album(profile, aid)
    if a is None:
        raise KeyError(aid)
    q = quote_settings(profile)
    cur = q["currency"]
    qty = max(1, int(qty))
    warnings = page_issues(a, pages)
    billed = fit_pages(a, pages)
    if billed != pages:
        warnings.append(f"Se presupuestan {billed} páginas.")
    pr = a["price"]
    missing = []
    if pr.get("base") is None:
        missing.append(f"el precio base del álbum «{a['name']}»")
    extra_pages = max(0, billed - (pr.get("base_pages") or 0))
    steps = math.ceil(extra_pages / a["step"]) if extra_pages else 0
    if steps and pr.get("per_step") is None:
        missing.append(f"el precio de cada {a['step']} páginas más")
    lines = []
    unit = 0.0
    if pr.get("base") is not None:
        inc = f" (incluye {pr['base_pages']} páginas)" if pr.get("base_pages") else ""
        lines.append({"text": f"Álbum «{a['name']}»{inc}", "amount": pr["base"]})
        unit += pr["base"]
    if steps and pr.get("per_step") is not None:
        amt = steps * pr["per_step"]
        lines.append({"text": f"{extra_pages} páginas más ({steps} × {a['step']} páginas)", "amount": amt})
        unit += amt
    if pr.get("cover"):
        lines.append({"text": "Cubierta", "amount": pr["cover"]})
        unit += pr["cover"]
    per_album = list(lines)
    lines = [dict(l, amount=l["amount"] * qty, text=l["text"] + (f" × {qty}" if qty > 1 else "")) for l in per_album]
    extra_qty = extra_qty or {}
    for e in extras(profile):
        if e["id"] not in extra_ids:
            continue
        if e["price"] is None:
            missing.append(f"el precio de «{e['name']}»")
            continue
        n = {"album": qty, "page": qty * billed, "order": 1}[e["per"]] * int(extra_qty.get(e["id"], 1))
        lines.append({"text": f"{e['name']} ({PER[e['per']]}{f', × {n}' if n > 1 else ''})", "amount": e["price"] * n})
    subtotal = sum(l["amount"] for l in lines)
    disc_pct = 0.0
    for n, pct in q["breaks"]:
        if qty >= n:
            disc_pct = pct
    discount = round(subtotal * disc_pct / 100, 2) if disc_pct else 0.0
    shipping = q["shipping"] or 0.0
    base = subtotal - discount + shipping
    tax = round(base * q["tax_pct"] / 100, 2) if q["tax_pct"] else 0.0
    total = round(base + tax, 2)
    ok = not missing
    out = {"ok": ok, "album": a, "pages": pages, "pages_billed": billed, "qty": qty, "lines": lines,
           "per_album": round(unit, 2), "subtotal": round(subtotal, 2), "discount_pct": disc_pct,
           "discount": discount, "shipping": shipping, "tax_pct": q["tax_pct"], "tax_name": q["tax_name"],
           "tax": tax, "total": total if ok else None, "currency": cur, "warnings": warnings, "missing": missing}
    out["text"] = quote_text(out, profile.get("name", ""))
    return out


def quote_text(qt: dict, maker: str = "") -> str:
    cur = qt["currency"]
    out = [f"Presupuesto — {qt['album']['name']}" + (f" ({maker})" if maker else ""),
           f"{qt['qty']} álbum{'es' if qt['qty'] != 1 else ''} de {qt['pages_billed']} páginas", ""]
    for l in qt["lines"]:
        out.append(f"{l['text']}: {_money(l['amount'], cur)}")
    if qt["discount"]:
        out.append(f"Descuento por cantidad ({qt['discount_pct']:g} %): −{_money(qt['discount'], cur)}")
    if qt["shipping"]:
        out.append(f"Envío: {_money(qt['shipping'], cur)}")
    if qt["tax"]:
        out.append(f"{qt['tax_name']} ({qt['tax_pct']:g} %): {_money(qt['tax'], cur)}")
    out.append("")
    if qt["ok"]:
        out.append(f"Total: {_money(qt['total'], cur)}" + ("" if qt["tax"] else " (sin impuestos)"))
    else:
        out.append("Sin total: falta " + ", ".join(qt["missing"]) + " (en el perfil del fabricante).")
    for w in qt["warnings"]:
        out.append("⚠ " + w)
    return "\n".join(out)


# ------------------------------------------------------------------ documento desde un álbum
def new_album_document(profile: dict, aid: str, pages: int | None = None, name: str = "") -> dict:
    """Documento de FLOW con la medida del álbum, páginas enfrentadas y el sangrado y zona segura del perfil.
    Sin medida escrita en el álbum no se crea (no se supone ninguna)."""
    a = album(profile, aid)
    if a is None:
        raise KeyError(aid)
    if not (a["w_mm"] and a["h_mm"]):
        raise ValueError(f"El álbum «{a['name']}» no tiene medida: escríbela en el perfil del fabricante.")
    n = fit_pages(a, pages or a["min_pages"] or 20)
    doc = FM.new_document(name or a["name"], FM.MULTIPAGE, w=a["w_mm"], h=a["h_mm"], unit="mm", pages=n)
    bleed, safe = float(profile.get("bleed_mm") or 0), float(profile.get("safe_mm") or 0)
    doc["layout"]["bleed"] = round(G.mm_to_px(bleed), 2)
    doc["layout"]["margins"] = [round(G.mm_to_px(safe), 2)] * 4
    doc["layout"]["spreads"] = True
    doc["production"] = PR.new_spec(category="Editorial", product=a["name"], bleed_mm=bleed, safe_mm=safe,
                                    profile=profile.get("id", PR.GENERIC_ID), icc=profile.get("icc", ""))
    doc["production"]["album"] = a["id"]
    return doc


def album_profile(profile: dict, aid: str) -> dict:
    """El perfil con el papel y el lomo del álbum (para `production.spine_mm`/`add_cover`)."""
    a = album(profile, aid)
    p = copy.deepcopy(profile)
    if a and a["leaf_mm"]:
        p.setdefault("paper", {})["leaf_mm"] = a["leaf_mm"]
        if a["paper"]:
            p["paper"]["name"] = a["paper"]
    return p
