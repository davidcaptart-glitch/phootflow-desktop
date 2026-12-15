"""FLOW · combinación de datos (sin interfaz): una hoja de cálculo genera muchas versiones de un diseño.

Cada fila es un registro (invitado, deportista, alumno…). En los textos de la plantilla, `{{Campo}}` se cambia por el
valor de esa columna (sin distinguir mayúsculas ni espacios); en un marco de foto, `el["field"]` = columna con la
ruta de la imagen (relativa a la carpeta de la hoja o absoluta). Con varios registros por página (`cols` × `rows`:
credenciales, etiquetas, tarjetas), el diseño de un registro va en la primera celda (arriba a la izquierda, dentro de
los márgenes) y se repite en las demás. El resultado es un documento nuevo: la plantilla no se toca.

Hojas: CSV (coma, punto y coma o tabulador; UTF-8 o Windows) y XLSX (primera hoja, leída sin dependencias).
"""
from __future__ import annotations

import copy
import csv
import io
import os
import re
import time
import zipfile

import flow_assets as FA
import flow_model as FM
import flow_text as FT
import graphics_engine as G

FIELD = re.compile(r"\{\{\s*([^{}]+?)\s*\}\}")
MAX_PAGES = 2000


def _key(name: str) -> str:
    return re.sub(r"\s+", " ", str(name)).strip().lower()


# ------------------------------------------------------------------ leer la hoja
def read_table(path: str) -> tuple[list[str], list[dict]]:
    """(columnas, filas) de un CSV o XLSX. Filas vacías fuera; columnas sin nombre = «Columna N»."""
    ext = os.path.splitext(path)[1].lower()
    rows = _read_xlsx(path) if ext in (".xlsx", ".xlsm") else _read_csv(path)
    rows = [[str(c).strip() for c in r] for r in rows]
    rows = [r for r in rows if any(r)]
    if not rows:
        return [], []
    head = [h or f"Columna {n + 1}" for n, h in enumerate(rows[0])]
    seen: dict[str, int] = {}
    for n, h in enumerate(head):                    # nombres repetidos: «Nombre», «Nombre 2»
        k = _key(h)
        if k in seen:
            seen[k] += 1
            head[n] = f"{h} {seen[k]}"
        else:
            seen[k] = 1
    out = []
    for r in rows[1:]:
        r = r + [""] * (len(head) - len(r))
        out.append({h: r[n] for n, h in enumerate(head)})
    return head, out


def _read_csv(path: str) -> list[list[str]]:
    with open(path, "rb") as f:
        raw = f.read()
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=";,\t")
    except csv.Error:
        dialect = csv.excel
        dialect.delimiter = ";" if text.count(";") > text.count(",") else ","
    return list(csv.reader(io.StringIO(text), dialect))


def _xml_text(s: str) -> str:
    return (s.replace("&lt;", "<").replace("&gt;", ">").replace("&quot;", '"').replace("&apos;", "'")
            .replace("&amp;", "&"))


def _col(ref: str) -> int:
    n = 0
    for ch in re.match(r"[A-Z]+", ref).group(0):
        n = n * 26 + ord(ch) - 64
    return n - 1


def _read_xlsx(path: str) -> list[list[str]]:
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        shared = []
        if "xl/sharedStrings.xml" in names:
            xml = z.read("xl/sharedStrings.xml").decode("utf-8", "replace")
            for si in re.findall(r"<si>(.*?)</si>", xml, re.S):
                shared.append(_xml_text("".join(re.findall(r"<t[^>]*>(.*?)</t>", si, re.S))))
        sheet = "xl/worksheets/sheet1.xml" if "xl/worksheets/sheet1.xml" in names else \
            sorted(n for n in names if n.startswith("xl/worksheets/sheet"))[0]
        xml = z.read(sheet).decode("utf-8", "replace")
    rows = []
    for row in re.findall(r"<row[^>]*>(.*?)</row>", xml, re.S):
        vals: dict[int, str] = {}
        for attrs, body in re.findall(r"<c([^>]*?)(?:/>|>(.*?)</c>)", row, re.S):
            ref = re.search(r'r="([A-Z]+)\d+"', attrs)
            if not ref:
                continue
            t = re.search(r't="(\w+)"', attrs)
            t = t.group(1) if t else ""
            v = re.search(r"<v>(.*?)</v>", body or "", re.S)
            if t == "s" and v:
                val = shared[int(v.group(1))]
            elif t == "inlineStr":
                val = _xml_text("".join(re.findall(r"<t[^>]*>(.*?)</t>", body or "", re.S)))
            elif v:
                val = _xml_text(v.group(1))
                if re.fullmatch(r"-?\d+\.0+", val):
                    val = val.split(".")[0]
            else:
                val = ""
            vals[_col(ref.group(1))] = val
        rows.append([vals.get(i, "") for i in range(max(vals) + 1)] if vals else [])
    return rows


# ------------------------------------------------------------------ campos de la plantilla
def fields_in(doc: dict, pages: list[int] | None = None) -> tuple[set[str], set[str]]:
    """(campos de texto, campos de imagen) que usan las páginas (todas si None), en minúsculas."""
    idx = range(len(doc["pages"])) if pages is None else pages
    texts, images = set(), set()
    sids = set()
    for i in idx:
        for e in doc["pages"][i]["elements"]:
            if e.get("type") == "text":
                if e.get("story"):
                    sids.add(e["story"])
                else:
                    texts |= {_key(m) for m in FIELD.findall(e.get("text", ""))}
            if e.get("field"):
                images.add(_key(e["field"]))
    for sid in sids:
        texts |= {_key(m) for m in FIELD.findall(doc.get("stories", {}).get(sid, {}).get("text", ""))}
    return texts, images


def check(doc: dict, columns: list[str], pages: list[int] | None = None) -> list[str]:
    """Campos de la plantilla que no están en la hoja."""
    have = {_key(c) for c in columns}
    t, im = fields_in(doc, pages)
    return sorted((t | im) - have)


def fill(text: str, row: dict) -> str:
    vals = {_key(k): v for k, v in row.items()}
    return FIELD.sub(lambda m: vals.get(_key(m.group(1)), m.group(0)), text)


def _fill_target(t: dict, row: dict) -> None:
    """Campos en un texto suelto o en una historia, conservando el formato de cada tramo."""
    runs = t.get("runs")
    if runs and "".join(r.get("t", "") for r in runs) == t.get("text", ""):
        # un campo partido entre tramos con distinto formato se resuelve con el formato de su inicio
        whole = t["text"]
        out, pos = [], 0
        for m in FIELD.finditer(whole):
            out.append((pos, m.start(), None))
            out.append((m.start(), m.end(), fill(m.group(0), row)))
            pos = m.end()
        out.append((pos, len(whole), None))
        new_runs = []
        for a, b, val in out:
            if b <= a:
                continue
            if val is None:
                new_runs += FT._slice_runs(runs, a, b) or [{"t": whole[a:b]}]
            else:
                fmt = next((dict(r) for r in FT._slice_runs(runs, a, a + 1) or []), {})
                fmt["t"] = val
                new_runs.append(fmt)
        new_runs = FT._merge_runs([r for r in new_runs if r.get("t")])
        t["runs"] = new_runs
        t["text"] = "".join(r["t"] for r in new_runs)
        if not any(len(r) > 1 for r in new_runs):
            t.pop("runs", None)
    else:
        t.pop("runs", None)
        t["text"] = fill(t.get("text", ""), row)


def _resolve(value: str, base_dir: str) -> str:
    v = value.strip().strip('"')
    if not v:
        return ""
    p = v if os.path.isabs(v) else os.path.join(base_dir, v)
    return os.path.normpath(p)


# ------------------------------------------------------------------ combinar
def merge(doc: dict, rows: list[dict], base_dir: str = "", pages: list[int] | None = None,
          cols: int = 1, grid_rows: int = 1, name: str = "") -> tuple[dict, list[str]]:
    """Documento nuevo con las páginas de plantilla repetidas para cada registro (o `cols` × `grid_rows`
    registros por página). Devuelve (documento, avisos)."""
    src = copy.deepcopy(doc)
    FT.reflow(src)
    pages = list(range(len(src["pages"]))) if pages is None else list(pages)
    per = max(1, int(cols)) * max(1, int(grid_rows))
    if per > 1 and len(pages) != 1:
        raise ValueError("Con varios registros por página, la plantilla es una sola página.")
    n_pages = -(-len(rows) // per) if per > 1 else len(rows) * len(pages)
    if n_pages > MAX_PAGES:
        raise ValueError(f"Saldrían {n_pages} páginas (máximo {MAX_PAGES}): divide la hoja.")
    out = copy.deepcopy(src)
    now = time.time()
    out.update(id=FM.new_id(), name=name or f"{doc.get('name', 'Documento')} · combinado", created=now, modified=now,
               pages=[], stories={})
    out.pop("shares", None)             # lo compartido en Drive es de la plantilla
    warns: list[str] = []
    missing = check(src, list(rows[0].keys()) if rows else [], pages)
    if missing:
        warns.append("Campos que no están en la hoja (se quedan como están): " + ", ".join(missing))
    if per > 1:
        i = pages[0]
        w, h = FM.page_size(src, src["pages"][i])
        t, r, b, lm = FM.margins(src, i)
        cw, ch = (w - lm - r) / cols, (h - t - b) / grid_rows
        for start in range(0, len(rows), per):
            pg = _new_page(src, i)
            for k, row in enumerate(rows[start:start + per]):
                els = _record(src, out, i, row, base_dir, warns, start + k)
                dx, dy = (k % cols) * cw, (k // cols) * ch
                for e in els:
                    e["x"] += dx
                    e["y"] += dy
                pg["elements"] += els
            out["pages"].append(pg)
    else:
        for n, row in enumerate(rows):
            for i in pages:
                pg = _new_page(src, i)
                pg["elements"] = _record(src, out, i, row, base_dir, warns, n)
                out["pages"].append(pg)
    if not out["pages"]:
        FM.add_page(out)
    FT.apply_styles(out)
    return out, warns


def _new_page(src: dict, i: int) -> dict:
    pg = {k: copy.deepcopy(v) for k, v in src["pages"][i].items() if k != "elements"}
    pg["id"] = FM.new_id()
    pg["elements"] = []
    return pg


def _record(src: dict, out: dict, i: int, row: dict, base_dir: str, warns: list, n: int) -> list[dict]:
    """Copia de los elementos de la página i de la plantilla con los datos de un registro."""
    els = copy.deepcopy(src["pages"][i]["elements"])
    story_of = {e["id"]: e.get("story") for e in els if e.get("story")}
    m = FM.remap_ids(els)                       # ids nuevos (quita «story»: se vuelve a poner abajo)
    back = {new: old for old, new in m.items()}
    new_story: dict[str, dict] = {}
    for e in els:
        old_sid = story_of.get(back.get(e["id"], ""))
        if old_sid and old_sid in src.get("stories", {}):
            st = new_story.get(old_sid)
            if st is None:
                st = copy.deepcopy(src["stories"][old_sid])
                st["id"] = FT._sid()
                st["frames"] = [m[f] for f in st["frames"] if f in m]
                _fill_target(st, row)
                new_story[old_sid] = st
                out.setdefault("stories", {})[st["id"]] = st
            e["story"] = st["id"]
        elif e.get("type") == "text":
            if FIELD.search(e.get("text", "")):
                _fill_target(e, row)
                e["h"] = max(e["h"], G.text_height(e))
        if e.get("field"):
            val = next((v for k, v in row.items() if _key(k) == _key(e["field"])), "")
            path = _resolve(val, base_dir)
            if path and os.path.exists(path):
                rec = FA.asset_record(path, "file")
                FA.place(out, rec)
                e["asset"], e["name"] = rec["id"], rec["name"]
                e["path"] = path if rec["kind"] in ("photo", "image") else ""
            elif val:
                warns.append(f"Registro {n + 1}: no está la imagen «{val}»")
    return els
