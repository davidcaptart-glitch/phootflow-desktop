"""La carta completa del restaurante (sin ventana): los platos de la carta → un documento de FLOW.

    doc["dishes"] = [{id, section, name, desc, price, allergens, photo, show}]   los platos, en su orden
    doc["menu"]   = {flow, size, t, sig}                                         la carta montada y con qué datos

- Se maqueta con lo de FLOW (documento, estilos de párrafo, marcos de foto): cambiar un estilo allí cambia toda la carta.
- Nada se inventa: lo que falta (precio, alérgenos) se dice y no se rellena. Los alérgenos salen como los escribes.
- `update` nunca pisa lo hecho a mano en FLOW: si nadie tocó la carta, se rehace entera; si la tocaste, solo cambian
  los textos y las fotos que siguen como salieron de aquí, y se dice lo que queda por mirar.
"""
from __future__ import annotations

import csv
import hashlib
import json
import os
import re
import time

import flow_store as FLS
import food.model as FM
from workspace_context.model import normalize as _plain

COLUMNS = (("section", "Sección"), ("name", "Plato"), ("desc", "Descripción"), ("price", "Precio"),
           ("allergens", "Alérgenos"), ("photo", "Foto"))
GUESS = {"section": ("seccion", "categoria", "apartado", "grupo", "tipo"), "name": ("plato", "nombre", "producto"),
         "desc": ("descripcion", "ingredientes", "detalle", "que lleva"), "price": ("precio", "pvp", "euros", "importe"),
         "allergens": ("alergenos", "alergeno", "alergias"), "photo": ("foto", "imagen", "archivo")}
# nombre, ancho, alto (mm), margen, columnas, lado de la foto (parte del ancho de la columna)
SIZES = {"a4": ("A4, dos columnas", 210, 297, 15, 2, 0.32), "a5": ("A5, una columna", 148, 210, 12, 1, 0.26)}
STYLES = (("carta_titulo", "Carta: título", 30, dict(bold=True, align="center", line=1.1)),
          ("carta_seccion", "Carta: sección", 15, dict(bold=True, align="left", line=1.15)),
          ("carta_plato", "Carta: plato", 11, dict(bold=True, align="left", line=1.15)),
          ("carta_precio", "Carta: precio", 11, dict(bold=True, align="right", line=1.15)),
          ("carta_descripcion", "Carta: descripción", 9, dict(align="left", line=1.25, color="#55504a")),
          ("carta_alergenos", "Carta: alérgenos", 7.5, dict(align="left", line=1.2, color="#55504a")))
STYLE_OF = {"name": "carta_plato", "price": "carta_precio", "desc": "carta_descripcion",
            "allergens": "carta_alergenos"}


# ------------------------------------------------------------------ los platos
def price_text(v: str) -> str:
    """«12», «12.5» o «12,50€» → «12,50 €». Lo que no es solo un número («s/m», «12 / 18 €») se queda como está."""
    t = str(v or "").strip()
    m = re.fullmatch(r"(\d+)(?:[.,](\d{1,2}|\d{4,}))?\s*(?:€|eur|euros)?", t, re.I)
    return f"{float(m[1] + '.' + (m[2] or '0')):.2f} €".replace(".", ",") if m else t


def add_from_photos(doc: dict) -> int:
    """Un plato por cada foto que aún no tiene; el precio, los alérgenos y lo demás los escribes tú."""
    have = {d["photo"] for d in doc["dishes"] if d["photo"]}
    named = {_plain(d["name"]): d for d in doc["dishes"] if not d["photo"]}
    n = 0
    for p in doc["photos"]:
        if p["id"] in have:
            continue
        d = named.pop(_plain(p["name"]), None)
        if d is not None:
            d["photo"] = p["id"]
        else:
            doc["dishes"].append(FM.dish({"name": p["name"], "photo": p["id"]}))
        n += 1
    return n


def write_list(doc: dict, path: str) -> str:
    """La lista para rellenar en Excel (CSV con «;»): los platos que haya, o los nombres de las fotos."""
    names = {p["id"]: p["name"] for p in doc["photos"]}
    rows = [[names.get(d["photo"], "") if k == "photo" else d[k] for k, _t in COLUMNS] for d in doc["dishes"]]
    used = {d["photo"] for d in doc["dishes"]}
    rows += [["", p["name"], "", "", "", p["name"]] for p in doc["photos"] if p["id"] not in used]
    tmp = path + ".part"
    with open(tmp, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow([t for _k, t in COLUMNS])
        w.writerows(rows)
    os.replace(tmp, path)
    return path


def read_list(doc: dict, path: str) -> dict:
    """Trae una lista de Excel o CSV. Un plato que ya estaba (mismo nombre, y sección si la dice) se pone al día sin
    vaciar lo que en la lista esté en blanco; nada se quita. Devuelve {new, changed, same, photos_missing, no_name}."""
    import flow_merge as FMG
    cols, rows = FMG.read_table(path)
    at = {}
    for k, words in GUESS.items():
        at[k] = next((c for w in words for c in cols if _plain(c) == w), None) or \
            next((c for w in words for c in cols if _plain(c).startswith(w) and c not in at.values()), None)
    if not at["name"]:
        raise ValueError("La lista necesita una columna «Plato» o «Nombre».")
    photos = {_plain(p["name"]): p["id"] for p in doc["photos"]}
    photos.update({_plain(os.path.splitext(os.path.basename(p["path"]))[0]): p["id"] for p in doc["photos"]})
    rep = {"new": 0, "changed": 0, "same": 0, "photos_missing": [], "no_name": 0}
    section, seen = "", set()
    for r in rows:
        v = {k: str(r.get(c) or "").strip() if c else "" for k, c in at.items()}
        if not v["name"]:
            if v["section"]:
                section = v["section"]          # una fila que solo dice la sección, como un título
            else:
                rep["no_name"] += 1
            continue
        section = v["section"] = v["section"] or section
        v["price"] = price_text(v["price"])
        photo = os.path.splitext(v.pop("photo"))[0]
        pid = photos.get(_plain(photo), "") if photo else photos.get(_plain(v["name"]), "")
        if photo and not pid:
            rep["photos_missing"].append(photo)
        old = next((d for d in doc["dishes"] if d["id"] not in seen and _plain(d["name"]) == _plain(v["name"])
                    and (not v["section"] or not d["section"] or _plain(d["section"]) == _plain(v["section"]))), None)
        if old is None:
            old = FM.dish({**v, "photo": pid})
            doc["dishes"].append(old)
            rep["new"] += 1
        else:
            new = {k: x for k, x in {**v, "photo": pid}.items() if x and x != old[k]}
            old.update(new)
            rep["changed" if new else "same"] += 1
        seen.add(old["id"])
    return rep


def sections(doc: dict) -> list[tuple[str, list[dict]]]:
    """Los platos que salen, por secciones en el orden en que aparecen."""
    out: dict = {}
    for d in doc["dishes"]:
        if d["show"] and d["name"]:
            out.setdefault(_plain(d["section"]), (d["section"], []))[1].append(d)
    return list(out.values())


def _names(xs: list[str]) -> str:
    return ", ".join(f"«{x}»" for x in xs[:4]) + (f" y {len(xs) - 4} más" if len(xs) > 4 else "")


def issues(doc: dict) -> list[str]:
    """Lo que conviene mirar antes de montarla, en frases. Nunca rellena nada."""
    ds = [d for _s, xs in sections(doc) for d in xs]
    photos = {p["id"]: p for p in doc["photos"]}
    out = []

    def say(bad, one, many):
        if bad:
            out.append(f"{one if len(bad) == 1 else many.format(n=len(bad))}: {_names(bad)}.")
    say([d["name"] for d in ds if not d["allergens"]], "Un plato no tiene los alérgenos apuntados",
        "{n} platos no tienen los alérgenos apuntados")
    say([d["name"] for d in ds if not d["price"]], "Un plato no tiene precio", "{n} platos no tienen precio")
    seen, rep = set(), []
    for d in ds:
        k = (_plain(d["section"]), _plain(d["name"]))
        rep += [d["name"]] if k in seen else []
        seen.add(k)
    say(rep, "Un plato está dos veces", "{n} platos están repetidos")
    withp = [(d, photos[d["photo"]]) for d in ds if d["photo"] in photos]
    say([d["name"] for d, p in withp if not photo_file(p)], "Una foto no se encuentra y su plato sale sin ella",
        "{n} fotos no se encuentran y sus platos salen sin ellas")
    say([d["name"] for d, p in withp if photo_file(p) and FM.saved_state(p) != "current"],
        "Una foto no está guardada con lo último que has hecho («Guardar todo» en Entrega)",
        "{n} fotos no están guardadas con lo último que has hecho («Guardar todas las fotos», en Entrega)")
    return out


def photo_file(ph: dict | None) -> str:
    """La foto para la carta: la que guardaste en Entrega; si no hay, la tuya tal cual."""
    if ph is None:
        return ""
    f = next((f["path"] for f in (ph.get("delivered") or {}).get("files", []) if f["dest"] == "menu"), "")
    return next((p for p in (f, ph["path"]) if p and FM.is_file(p)), "")


def _texts(d: dict) -> dict:
    return {"name": d["name"], "price": d["price"], "desc": d["desc"],
            "allergens": f"Alérgenos: {d['allergens']}" if d["allergens"] else ""}


def data_sig(doc: dict) -> str:
    """Huella de lo que se ve en la carta: el nombre, los platos y qué foto lleva cada uno."""
    photos = {p["id"]: p for p in doc["photos"]}
    data = [doc["name"], [[s, [[_texts(d), photo_file(photos.get(d["photo"]))] for d in ds]]
                          for s, ds in sections(doc)]]
    return hashlib.sha256(json.dumps(data, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:20]


# ------------------------------------------------------------------ montarla en FLOW
def _pages_sig(fl: dict) -> str:
    """Huella de las páginas: si es la misma que al montarla, nadie la ha tocado en FLOW."""
    def el(e):
        return [e.get("id"), e.get("type"), e.get("text"), e.get("path"), e.get("pstyle"), e.get("over") or {},
                [round(float(e.get(k) or 0), 1) for k in ("x", "y", "w", "h", "rot")]]
    st = (fl.get("styles") or {}).get("para")
    data = [[p.get("bg"), [el(e) for e in p["elements"]]] for p in fl["pages"]]
    data += [[el(e) for e in m["elements"]] for m in fl["masters"]] + [st, fl["w"], fl["h"]]
    return hashlib.sha256(json.dumps(data, sort_keys=True, default=str).encode()).hexdigest()[:20]


class _Setter:
    """Coloca los bloques de arriba abajo y de columna en columna; lo que no cabe pasa a la siguiente."""

    def __init__(self, fl: dict, share: float):
        import flow_text as FT
        import graphics_engine as G
        self.fl, self.mm, self.share = fl, G.mm_to_px, share
        self.top = fl["layout"]["margins"][0]
        self.bottom = fl["h"] - fl["layout"]["margins"][2]
        self.cols = fl["layout"]["columns"]
        self.gap = fl["layout"]["gutter"]
        left, right = fl["layout"]["margins"][3], fl["layout"]["margins"][1]
        self.left, self.full = left, fl["w"] - left - right
        self.cw = (self.full - self.gap * (self.cols - 1)) / self.cols
        self.props = {s[0]: FT.resolve_para(fl, s[0]) for s in STYLES}
        self.i, self.c, self.y = 0, 0, self.top
        self.start = self.top                   # en la primera página, debajo del título

    def text(self, text: str, style: str, w: float, mark: dict | None = None) -> dict:
        import flow_model as FLM
        import graphics_engine as G
        el = G.text_el(FLM.page_view(self.fl, self.i), text, "body", x=0, y=0, w=w)
        el.update(self.props[style], pstyle=style, over={}, role="body")
        el["h"] = G.text_height(el)
        if mark:
            el["food"] = dict(mark, was=text)
        return el

    def place(self, els: list[tuple[dict, float, float]], h: float, after: float, keep: float = 0.0) -> None:
        """Un bloque de alto `h`; `keep` = lo que tiene que caber detrás (la sección, con su primer plato)."""
        import flow_model as FLM
        if self.y + h + keep > self.bottom and self.y > self.start:
            self.c += 1
            if self.c >= self.cols:
                self.i, self.c, self.start = FLM.add_page(self.fl), 0, self.top
            self.y = self.start
        x0 = self.left + self.c * (self.cw + self.gap)
        for el, dx, dy in els:
            el.update(x=round(x0 + dx, 1), y=round(self.y + dy, 1))
            FLM.add_element(self.fl, self.i, el)
        self.y += h + after

    def dish(self, d: dict, photo: str) -> tuple[list, float]:
        import graphics_engine as G
        els, x, tx = [], 0.0, _texts(d)
        side = self.cw * self.share
        if photo:
            els.append((G.base_el("image", 0, 0, side, side, path=photo, zoom=1.0, fx=0.5, fy=0.5, radius=0.0, bw=False,
                                  name=d["name"], food={"dish": d["id"], "field": "photo", "was": photo}), 0, 0))
            x = side + self.mm(3)
        w = self.cw - x
        price = tx["price"] and self.text(tx["price"], "carta_precio", w * 0.3, {"dish": d["id"], "field": "price"})
        name = self.text(tx["name"], "carta_plato", w * 0.68 if price else w, {"dish": d["id"], "field": "name"})
        els.append((name, x, 0))
        if price:
            els.append((price, x + w * 0.7, 0))
        y = max(name["h"], price["h"] if price else 0)
        for k in ("desc", "allergens"):
            if tx[k]:
                el = self.text(tx[k], STYLE_OF[k], w, {"dish": d["id"], "field": k})
                els.append((el, x, y + self.mm(0.6)))
                y += self.mm(0.6) + el["h"]
        return els, max(y, side if photo else 0)


def build(doc: dict, size: str = "a4") -> dict:
    """La carta como documento de FLOW nuevo (sin guardar)."""
    import flow_model as FLM
    import flow_text as FT
    import graphics_engine as G
    _t, w, h, margin, cols, share = SIZES[size]
    fl = FLM.new_document(f"Carta · {doc['name']}", FLM.MULTIPAGE, w=w, h=h, unit="mm")
    m = G.mm_to_px(margin)
    fl["layout"].update(margins=[m, m, m, m], bleed=round(G.mm_to_px(3), 2), columns=cols,
                        gutter=round(G.mm_to_px(10), 2), spreads=False)
    FT.ensure_styles(fl)
    for sid, name, pt, kw in STYLES:
        FT.styles(fl)["para"].append(dict(kw, id=sid, name=name, size=round(pt * fl["dpi"] / 72, 1), based_on="cuerpo"))
    s = _Setter(fl, share)
    title = s.text(doc["name"], "carta_titulo", s.full, {"dish": "", "field": "title"})
    title.update(x=s.left, y=s.top)
    FLM.add_element(fl, 0, title)
    s.y = s.start = s.top + title["h"] + s.mm(8)
    photos = {p["id"]: p for p in doc["photos"]}
    for name, ds in sections(doc):
        blocks = [s.dish(d, photo_file(photos.get(d["photo"]))) for d in ds]
        if name:
            el = s.text(name, "carta_seccion", s.cw, {"dish": ds[0]["id"], "field": "section"})
            if s.y > s.start:
                s.y += s.mm(3)
            s.place([(el, 0, 0)], el["h"], s.mm(2.5), keep=blocks[0][1])
        for els, bh in blocks:
            s.place(els, bh, s.mm(5))
    fl["food_menu"] = {"project": doc["id"], "sig": _pages_sig(fl)}
    return fl


def load(doc: dict) -> dict | None:
    """La carta montada, con lo último que hayas hecho en FLOW aunque no lo guardaras; None si no está."""
    path = (doc.get("menu") or {}).get("flow", "")
    if not path:
        return None
    rec = FLS.recovery(path)
    if rec is not None:
        return rec
    try:
        return FLS.read(path)
    except (OSError, ValueError):
        return None


def state(doc: dict) -> str:
    """none (sin montar), missing (su documento no está), current u outdated (has cambiado algo desde entonces)."""
    m = doc.get("menu") or {}
    if not m.get("flow"):
        return "none"
    if not os.path.isfile(m["flow"]) and FLS.recovery(m["flow"]) is None:
        return "missing"
    return "current" if m.get("sig") == data_sig(doc) else "outdated"


def mount(cfg: str, doc: dict, size: str = "a4") -> str:
    """Monta la carta en un documento nuevo de FLOW (el de antes, si lo había, se queda) y lo apunta en el proyecto."""
    if not sections(doc):
        raise ValueError("Escribe antes los platos de la carta.")
    fl = build(doc, size)
    path = FLS.save(cfg, fl)
    doc["menu"] = {"flow": path, "size": size, "t": time.time(), "sig": data_sig(doc)}
    FM.log(doc, "Carta montada en FLOW")
    return path


def update(cfg: str, doc: dict) -> dict:
    """Pone al día la carta montada, guardando antes una versión. Devuelve {rebuilt, changed, by_hand, new, gone, grown}."""
    m = doc["menu"]
    fl = load(doc)
    if fl is None:
        raise ValueError("No se encuentra la carta en FLOW: vuelve a montarla.")
    FLS.snapshot(cfg, fl, label="Antes de poner al día la carta")
    rep = {"rebuilt": False, "changed": 0, "by_hand": [], "new": [], "gone": [], "grown": []}
    if (fl.get("food_menu") or {}).get("sig") == _pages_sig(fl):
        new = build(doc, m.get("size") if m.get("size") in SIZES else "a4")
        fl.update({k: new[k] for k in ("name", "pages", "masters", "styles", "food_menu")})
        fl["pages"], fl["masters"] = new["pages"], new["masters"]
        rep["rebuilt"] = True
    else:
        _update_texts(fl, doc, rep)
    FLS.save(cfg, fl, m["flow"], version=False)
    doc["menu"] = dict(m, t=time.time(), sig=data_sig(doc))
    FM.log(doc, "Carta puesta al día")
    return rep


def _update_texts(fl: dict, doc: dict, rep: dict) -> None:
    import graphics_engine as G
    photos = {p["id"]: p for p in doc["photos"]}
    ds = {d["id"]: d for _s, xs in sections(doc) for d in xs}
    seen: dict = {}
    for pg in fl["pages"]:
        for el in pg["elements"]:
            mk = el.get("food")
            if not isinstance(mk, dict):
                continue
            did, k = mk.get("dish"), mk.get("field")
            if k == "title":
                name, want = "el título", doc["name"]
            elif did not in ds:
                if k == "name":
                    rep["gone"].append(el.get("text") or "")
                continue
            else:
                d = ds[did]
                seen.setdefault(did, set()).add(k)
                name = d["name"]
                want = photo_file(photos.get(d["photo"])) if k == "photo" else d["section"] if k == "section" \
                    else _texts(d).get(k, "")
            key = "path" if k == "photo" else "text"
            if want == mk.get("was"):
                continue
            if el.get(key) != mk.get("was"):
                rep["by_hand"].append(name)
                continue
            if k == "photo" and not want:
                continue                        # la foto no está ahora: se deja la que había
            el[key] = mk["was"] = want
            rep["changed"] += 1
            if key == "text":
                el.pop("runs", None)
                h = G.text_height(el)
                if h > el["h"] + 1:
                    rep["grown"].append(name)
                el["h"] = h
    for did, d in ds.items():
        have = seen.get(did)
        if have is None:
            rep["new"].append(d["name"])
        elif any(v and k not in have for k, v in _texts(d).items()) or (
                "photo" not in have and photo_file(photos.get(d["photo"]))):
            rep["new"].append(f"{d['name']} (algo que antes no tenía)")
    for k in ("by_hand", "grown"):
        rep[k] = list(dict.fromkeys(rep[k]))


def report_text(rep: dict) -> str:
    """Lo que ha pasado al ponerla al día, en frases."""
    if rep["rebuilt"]:
        return "La carta está al día."
    n = rep["changed"]
    out = ["He cambiado una cosa." if n == 1 else f"He cambiado {n} cosas." if n else "No había nada que cambiar solo."]
    for k, t in (("by_hand", "Los cambiaste tú en FLOW y se quedan como los dejaste"),
                 ("grown", "Ocupan más que antes: mira que no pisen lo de debajo"),
                 ("new", "Faltan en la carta: ponlos en FLOW o monta una nueva"),
                 ("gone", "Ya no están en tu lista y siguen en la carta: quítalos en FLOW")):
        if rep[k]:
            out.append(f"{t}: {_names(rep[k])}.")
    return "\n\n".join(out)


def check_pdf(doc: dict) -> list[dict]:
    """La revisión previa de imprenta de siempre sobre la carta montada (sin el aviso del perfil genérico)."""
    import graphics_engine as G
    import production as PR
    fl = load(doc)
    if fl is None:
        raise ValueError("No se encuentra la carta en FLOW: vuelve a montarla.")
    out = [i for i in PR.preflight(fl, PR.generic_profile(), G.ImageCache(), "pdf") if i["level"] != "info"]
    for i in out:
        if "ICC" in i["message"]:                       # el de FLOW es para quien conoce los perfiles
            i["message"] = ("Los colores pueden salir algo distintos en papel. Si tu imprenta te da su perfil de color, "
                            "ponlo en FLOW antes de sacar el PDF.")
    return out


def write_pdf(doc: dict, path: str) -> str:
    """PDF para la imprenta con el motor de siempre. Se escribe aparte y se cambia al acabar: nunca a medias."""
    import graphics_engine as G
    import production as PR
    fl = load(doc)
    if fl is None:
        raise ValueError("No se encuentra la carta en FLOW: vuelve a montarla.")
    tmp = os.path.splitext(path)[0] + ".part.pdf"
    try:
        PR.export_print_pdf(fl, tmp, G.ImageCache(), PR.generic_profile())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    return path
