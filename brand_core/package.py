"""Paquete de marca y portal (sin Qt al importar).

Un **paquete** es una carpeta (y su ZIP) con lo que un tercero necesita para usar la marca sin PhootFlow:
logotipos, paleta (JSON, CSS, ASE de Adobe, PNG y texto con lo comprobado y lo que no), tipografía (solo los
nombres y su licencia: los archivos de fuente **nunca** se copian), el manual en PDF, las plantillas aprobadas
(PNG por página y PDF) y los recursos aprobados. Se hace en `marcas\\paquetes\\<marca>\\<nombre>-r<rev>-<fecha>\\`;
los anteriores se quedan (nada se borra).

El **portal** es ese paquete en una carpeta de Google Drive con enlace de **solo lectura** («cualquiera con el
enlace»), con `drive.Drive` (lo mismo que las galerías de Flow). La caducidad es **manual**: se apunta una fecha y,
pasada, el panel avisa; el enlace solo se quita al pulsar «Dejar de compartir» (`stop_share`). Permisos por persona,
cuando el servidor tenga usuarios. Todo queda en `b["portal"]` = {"packages": [...], "shares": [...]}.

Los paquetes se describen con `LEEME.txt`: qué es cada cosa, qué está comprobado (CMYK con perfil, referencias de
color verificadas) y qué es solo orientativo.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import shutil
import struct
import time
import uuid
import zipfile

from brand_core import model as BM
from brand_core.guidelines import brand_hash
from textos import claro

CONTENTS = {"logos": "Logotipos", "palette": "Paleta de colores", "fonts": "Tipografía (nombres y licencias)",
            "manual": "Manual de marca en PDF", "templates": "Plantillas aprobadas", "assets": "Recursos aprobados"}
APPROVED = ("approved", "published")
SHARE_STATUS = {"active": "Compartido", "expired": "Caducado (sigue abierto)", "stopped": "Detenido"}
IMAGE_EXT = (".png", ".jpg", ".jpeg", ".webp", ".svg", ".pdf", ".tif", ".tiff", ".eps", ".ai")


# ------------------------------------------------------------------ utilidades
def _slug(s: str) -> str:
    s = re.sub(r"[^\w\- ]+", "", s or "", flags=re.UNICODE).strip()
    return re.sub(r"\s+", " ", s)[:60] or "marca"


def _unique(path: str) -> str:
    base, ext = os.path.splitext(path)
    n, out = 2, path
    while os.path.exists(out):
        out = f"{base}-{n}{ext}"
        n += 1
    return out


def portal(b: dict) -> dict:
    p = b.get("portal") if isinstance(b.get("portal"), dict) else {}
    p.setdefault("packages", [])
    p.setdefault("shares", [])
    b["portal"] = p
    return p


def packages_dir(cfg: str, b: dict) -> str:
    return os.path.join(cfg, "marcas", "paquetes", b["id"])


# ------------------------------------------------------------------ paleta
def ase_bytes(colors: list[tuple[str, str]]) -> bytes:
    """Adobe Swatch Exchange (ASEF 1.0) con muestras RGB globales: [(nombre, "#RRGGBB")]."""
    blocks = b""
    for name, hx in colors:
        nm = (name or hx)[:60] + "\0"
        enc = nm.encode("utf-16-be")
        r, g, bl = (int(hx[i:i + 2], 16) / 255 for i in (1, 3, 5))
        body = struct.pack(">H", len(nm)) + enc + b"RGB " + struct.pack(">fffH", r, g, bl, 2)
        blocks += struct.pack(">HI", 0x0001, len(body)) + body
    return b"ASEF" + struct.pack(">HHI", 1, 0, len(colors)) + blocks


def read_ase(data: bytes) -> list[tuple[str, str]]:
    """Lee las muestras RGB de un ASE (lo justo para comprobar lo escrito)."""
    if data[:4] != b"ASEF":
        raise ValueError("No es un archivo ASE")
    n = struct.unpack(">I", data[8:12])[0]
    pos, out = 12, []
    for _ in range(n):
        kind, ln = struct.unpack(">HI", data[pos:pos + 6])
        body = data[pos + 6:pos + 6 + ln]
        pos += 6 + ln
        if kind != 1:
            continue
        nl = struct.unpack(">H", body[:2])[0]
        name = body[2:2 + nl * 2].decode("utf-16-be").rstrip("\0")
        model = body[2 + nl * 2:6 + nl * 2]
        if model == b"RGB ":
            r, g, bl = struct.unpack(">fff", body[6 + nl * 2:18 + nl * 2])
            out.append((name, "#{:02X}{:02X}{:02X}".format(*(round(v * 255) for v in (r, g, bl)))))
    return out


def _palette_rows(b: dict) -> list[dict]:
    rows = []
    for c in b.get("colors") or []:
        rows.append({"name": c.get("name") or c["hex"], "hex": c["hex"], "role": BM.COLOR_ROLES.get(c.get("role"), ""),
                     "cmyk": c.get("cmyk"), "refs": c.get("refs") or []})
    return rows


def _write_palette(folder: str, b: dict) -> list[str]:
    rows = _palette_rows(b)
    if not rows:
        return []
    os.makedirs(folder, exist_ok=True)
    out = []

    def w(name: str, data, binary=False):
        p = os.path.join(folder, name)
        with open(p, "wb" if binary else "w", **({} if binary else {"encoding": "utf-8", "newline": "\n"})) as f:
            f.write(data)
        out.append(p)
    w("paleta.json", json.dumps([dict(r, rgb=[int(r["hex"][i:i + 2], 16) for i in (1, 3, 5)]) for r in rows],
                                ensure_ascii=False, indent=2))
    css = [":root {"] + [f"  --{_css_name(r['name'], i)}: {r['hex']};" for i, r in enumerate(rows)] + ["}"]
    w("paleta.css", "\n".join(css) + "\n")
    w("paleta.ase", ase_bytes([(r["name"], r["hex"]) for r in rows]), binary=True)
    lines = [f"Paleta de {b['name']} (revisión {b.get('revision', 1)})", ""]
    for r in rows:
        rgb = ", ".join(str(int(r["hex"][i:i + 2], 16)) for i in (1, 3, 5))
        lines.append(f"{r['name']}  ·  {r['role'] or 'sin papel'}")
        lines.append(f"  HEX {r['hex']}   RGB {rgb}")
        cm = r["cmyk"]
        if isinstance(cm, dict) and all(k in cm for k in "cmyk"):
            src = str(cm.get("source", ""))
            how = (f"con el perfil {src[4:]} de la imprenta" if src.startswith("icc:") else
                   "dato de la imprenta, escrito a mano" if src == "manual" else
                   "aproximado, sin perfil: solo orientativo")
            lines.append(f"  CMYK {cm['c']:.0f} {cm['m']:.0f} {cm['y']:.0f} {cm['k']:.0f}  ({how})")
        for ref in r["refs"]:
            ok = "comprobada" if ref.get("verified") else "SIN COMPROBAR: no usar para imprenta"
            lines.append(f"  {ref.get('system', '')} {ref.get('code', '')}  ({ok})")
        lines.append("")
    lines.append("Los colores en pantalla y en papel no son iguales: para imprimir, pide prueba de color.")
    w("paleta.txt", "\n".join(lines) + "\n")
    try:
        import cv2
        import numpy as np
        sw, h = 220, 260
        img = np.full((h, sw * len(rows), 3), 255, np.uint8)
        for i, r in enumerate(rows):
            rgb = [int(r["hex"][k:k + 2], 16) for k in (1, 3, 5)]
            img[:190, i * sw:(i + 1) * sw] = rgb[::-1]
            cv2.putText(img, r["hex"], (i * sw + 14, 228), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (30, 30, 30), 2,
                        cv2.LINE_AA)
        ok, buf = cv2.imencode(".png", img)
        if ok:
            w("paleta.png", buf.tobytes(), binary=True)
    except ImportError:
        pass
    return out


def _css_name(name: str, i: int) -> str:
    import unicodedata
    s = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return f"marca-{s or i + 1}"


# ------------------------------------------------------------------ resto del contenido
def _write_fonts(folder: str, b: dict) -> list[str]:
    fams = (b.get("typography") or {}).get("families") or []
    if not fams:
        return []
    os.makedirs(folder, exist_ok=True)
    lines = [f"Tipografía de {b['name']}", ""]
    for f in fams:
        lines.append(f"{f['family']}  ·  {BM.FONT_ROLES.get(f.get('role'), '')}  ·  licencia: "
                     f"{BM.FONT_LICENSES.get(f.get('license', '?'), 'sin comprobar')}")
    hier = (b.get("typography") or {}).get("hierarchy") or []
    if hier:
        lines += ["", "Jerarquía:"]
        for lv in hier:
            fam = BM.family(b, lv.get("family", ""))
            lines.append(f"  {lv['name']}: {fam['family'] if fam else '—'} {lv.get('weight', '')}, "
                         f"{lv.get('size_pt', '')} pt")
    lines += ["", "Los archivos de las fuentes no van en el paquete: descárgalas de su origen y respeta su licencia."]
    p = os.path.join(folder, "tipografia.txt")
    with open(p, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines) + "\n")
    return [p]


def _write_logos(cfg: str, folder: str, b: dict, notes: list[str]) -> list[str]:
    out = []
    for lg in b.get("logos") or []:
        src = (lg.get("asset") or {}).get("path", "")
        if not os.path.isfile(src):
            notes.append(f"Logotipo «{(lg.get('asset') or {}).get('name') or lg['id']}»: no se encuentra el archivo.")
            continue
        os.makedirs(folder, exist_ok=True)
        stem = _slug(f"{BM.LOGO_VARIANTS.get(lg.get('variant'), 'Logo')} "
                     f"{BM.BACKGROUNDS.get(lg.get('background'), '')}")
        ext = os.path.splitext(src)[1].lower()
        if ext in IMAGE_EXT:
            dst = _unique(os.path.join(folder, stem + ext))
            shutil.copy2(src, dst)
            out.append(dst)
        if ext not in (".png", ".jpg", ".jpeg", ".webp"):
            from brand_core import applications as BA
            png = BA.logo_png(cfg, b, lg)
            if png:
                dst = _unique(os.path.join(folder, stem + ".png"))
                shutil.copy2(png[0], dst)
                out.append(dst)
            if ext == ".pfvector":
                try:
                    import vector_model as VM
                    import vector_svg as VSV
                    dst = _unique(os.path.join(folder, stem + ".svg"))
                    with open(dst, "w", encoding="utf-8") as fh:
                        fh.write(VSV.to_svg(VM.load(src)))
                    out.append(dst)
                except Exception as e:  # noqa: BLE001 — sin SVG queda el PNG
                    notes.append(f"Logotipo «{stem}»: sin SVG ({claro(e)}).")
    return out


def _write_manual(folder: str, b: dict, notes: list[str]) -> list[str]:
    from brand_core import guidelines as GL
    for g in GL.entries(b):
        if not os.path.isfile(g.get("doc", "")):
            continue
        os.makedirs(folder, exist_ok=True)
        p = os.path.join(folder, _slug(g.get("name") or "Manual de marca") + ".pdf")
        try:
            GL.export_pdf(g, p, target="screen")
        except Exception as e:  # noqa: BLE001
            notes.append(f"Manual: no se pudo hacer el PDF ({claro(e)}).")
            return []
        if g.get("status") not in APPROVED:
            notes.append("El manual va en borrador (no está aprobado).")
        if GL.state(g, b) == "outdated":
            notes.append("El manual no está al día con la marca: actualízalo antes de compartir.")
        return [p]
    notes.append("No hay manual de marca: se puede crear en la sección «Manual».")
    return []


def _write_templates(folder: str, b: dict, notes: list[str]) -> list[str]:
    from brand_core import applications as BA
    import graphics_engine as G
    out, cache = [], None
    approved = [g for g in BA.entries(b) if g.get("status") in APPROVED]
    if not approved:
        notes.append("Ninguna aplicación está aprobada: no van plantillas.")
        return []
    for g in approved:
        d = BA.load_design(g)
        if d is None:
            notes.append(f"Plantilla «{g.get('name')}»: no se encuentra el diseño.")
            continue
        cache = cache or G.ImageCache()
        os.makedirs(folder, exist_ok=True)
        stem = _slug(g.get("name") or BA.kind_name(g.get("kind", "")))
        views = G.page_views(d)
        for i, v in enumerate(views):
            p = _unique(os.path.join(folder, stem + (f" {i + 1}" if len(views) > 1 else "") + ".png"))
            G.export_raster(v, p, cache)
            out.append(p)
        p = _unique(os.path.join(folder, stem + ".pdf"))
        G.export_image_pdf(d, p, cache)
        out.append(p)
    return out


def _private(cfg: str, cands: list[tuple[dict, str]]) -> dict[str, str]:
    """{ruta: motivo} de lo que LIBRARY no deja sacar del equipo (alguien sin permiso de publicar, un documento
    sensible, un 3D sin licencia, «no compartir»). La regla es la de «Compartir…» de los módulos
    (`collab.transport.module_share.plan`), la misma para todos."""
    if not cfg or not cands:
        return {}
    from collab.transport import module_share as MS
    items = [MS.Item(path=src, name=src, source=src) for _r, src in cands]
    try:
        p = MS.plan(cfg, items)
    except Exception:  # noqa: BLE001 - sin LIBRARY no se sabe nada más: lo de siempre
        return {}
    return {n: w for n, w in p["out"] if "Solo referencia" not in w}


def _write_assets(folder: str, b: dict, notes: list[str], cfg: str = "",
                  withheld: list[dict] | None = None) -> list[str]:
    """Los recursos aprobados. Lo que LIBRARY no deja publicar no entra: cuál y por qué va a `withheld` (se ve en
    PhootFlow); dentro del ZIP (`notes` → LEEME.txt) solo cuántos, nunca el nombre de nadie ni el motivo."""
    from references import model as RM
    known = RM.ref_only_paths(cfg) if cfg else set()
    out, refs = [], 0
    cands = [(r, (r.get("asset") or {}).get("path", "")) for r in b.get("assets") or []
             if r.get("status") in APPROVED]
    blocked = _private(cfg, [(r, src) for r, src in cands if src and os.path.isfile(src)
                             and not RM.is_ref_only(src, cfg, known)])
    kept = 0
    for r in b.get("assets") or []:
        if r.get("status") not in APPROVED:
            continue
        src = (r.get("asset") or {}).get("path", "")
        if src and RM.is_ref_only(src, cfg, known):      # referencia de apoyo: nunca sale en el paquete
            refs += 1
            continue
        if not os.path.isfile(src):
            notes.append(f"Recurso «{(r.get('asset') or {}).get('name')}»: no se encuentra el archivo.")
            continue
        if src in blocked:
            kept += 1
            if withheld is not None:
                withheld.append({"name": (r.get("asset") or {}).get("name") or os.path.basename(src), "path": src,
                                 "why": blocked[src]})
            continue
        sub = os.path.join(folder, _slug(BM.ASSET_CATEGORIES.get(r.get("category"), "Otros")))
        os.makedirs(sub, exist_ok=True)
        dst = _unique(os.path.join(sub, os.path.basename(src)))
        shutil.copy2(src, dst)
        out.append(dst)
    if refs:
        notes.append(("1 referencia no se incluye" if refs == 1 else f"{refs} referencias no se incluyen")
                     + ": son solo referencia.")
    if kept:
        notes.append(("1 recurso no se incluye" if kept == 1 else f"{kept} recursos no se incluyen")
                     + " por privacidad.")
    return out


def _readme(b: dict, contents: list[str], notes: list[str]) -> str:
    when = dt.datetime.now().strftime("%d/%m/%Y %H:%M")
    lines = [f"Paquete de marca: {b['name']}", f"Revisión {b.get('revision', 1)} · {when}",
             f"Estado de la marca: {BM.STATUSES.get(b.get('status'), '')}", "", "Contenido:"]
    folders = {"logos": "Logotipos/", "palette": "Paleta/", "fonts": "Tipografia/", "manual": "Manual/",
               "templates": "Plantillas/", "assets": "Recursos/"}
    lines += [f"  {folders[k]:<13} {CONTENTS[k]}" for k in contents]
    if b.get("identity", {}).get("tagline"):
        lines += ["", f"«{b['identity']['tagline']}»"]
    lines += ["", "Usa siempre los archivos de este paquete y respeta el área de protección y el tamaño mínimo del",
              "logotipo que indica el manual."]
    if notes:
        lines += ["", "Avisos:"] + [f"  - {n}" for n in notes]
    lines += ["", "Hecho con PhootFlow."]
    return "\n".join(lines) + "\n"


# ------------------------------------------------------------------ construir
def build(cfg: str, b: dict, contents=tuple(CONTENTS), name: str = "") -> dict:
    """Prepara el paquete (carpeta + ZIP) y lo apunta en `b["portal"]["packages"]` (hay que guardar la marca).
    Devuelve la entrada {id, name, folder, zip, files (relativas), contents, revision, created, notes}."""
    contents = [k for k in CONTENTS if k in contents]
    if not contents:
        raise ValueError("Elige al menos una cosa para el paquete.")
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    base = _slug(name or b["name"])
    folder = _unique(os.path.join(packages_dir(cfg, b), f"{base}-r{b.get('revision', 1)}-{stamp}"))
    os.makedirs(folder)
    notes: list[str] = []
    withheld: list[dict] = []                # lo que no sale por privacidad, con el motivo: fuera del ZIP
    sub = {"logos": "Logotipos", "palette": "Paleta", "fonts": "Tipografia", "manual": "Manual",
           "templates": "Plantillas", "assets": "Recursos"}
    files: list[str] = []
    for k in contents:
        dst = os.path.join(folder, sub[k])
        if k == "logos":
            files += _write_logos(cfg, dst, b, notes)
        elif k == "palette":
            files += _write_palette(dst, b)
        elif k == "fonts":
            files += _write_fonts(dst, b)
        elif k == "manual":
            files += _write_manual(dst, b, notes)
        elif k == "templates":
            files += _write_templates(dst, b, notes)
        elif k == "assets":
            files += _write_assets(dst, b, notes, cfg, withheld)
    readme = os.path.join(folder, "LEEME.txt")
    with open(readme, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(_readme(b, contents, notes))
    files.append(readme)
    zpath = folder + ".zip"
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        for p in files:
            z.write(p, os.path.relpath(p, folder))
    entry = {"id": uuid.uuid4().hex[:10], "name": base, "folder": folder, "zip": zpath,
             "files": [os.path.relpath(p, folder).replace(os.sep, "/") for p in files], "contents": contents,
             "revision": b.get("revision", 1), "created": time.time(), "notes": notes,
             "withheld": withheld, "brand_hash": brand_hash(b)}
    portal(b)["packages"].insert(0, entry)
    return entry


def packages(b: dict) -> list[dict]:
    return list(portal(b)["packages"])


def package(b: dict, pid: str) -> dict | None:
    return next((p for p in portal(b)["packages"] if p.get("id") == pid), None)


def forget_package(b: dict, pid: str) -> bool:
    """Lo quita de la lista (la carpeta y el ZIP se quedan en el disco)."""
    p = portal(b)
    n = len(p["packages"])
    p["packages"] = [x for x in p["packages"] if x.get("id") != pid]
    return len(p["packages"]) != n


def outdated(b: dict, pkg: dict) -> bool:
    if pkg.get("brand_hash"):                  # lo que cambió es la marca, no que se haya guardado
        return pkg["brand_hash"] != brand_hash(b)
    return int(pkg.get("revision", 0)) < int(b.get("revision", 1))


# ------------------------------------------------------------------ portal (Drive)
def shares(b: dict) -> list[dict]:
    return list(portal(b)["shares"])


def share(b: dict, sid: str) -> dict | None:
    return next((s for s in portal(b)["shares"] if s.get("id") == sid), None)


def put_share(b: dict, s: dict) -> None:
    """Apunta un enlace (nuevo o cambiado) en la marca: lo que se hizo en Drive mientras la marca seguía cambiando."""
    rows = portal(b)["shares"]
    for i, x in enumerate(rows):
        if x.get("id") == s["id"]:
            rows[i] = s
            return
    rows.insert(0, s)


def valid_date(text: str) -> str:
    """'' o la fecha AAAA-MM-DD (ValueError si no lo es)."""
    text = (text or "").strip()
    if not text:
        return ""
    dt.date.fromisoformat(text)
    return text


def status(s: dict, today: dt.date | None = None) -> str:
    if s.get("status") == "stopped":
        return "stopped"
    exp = s.get("expires") or ""
    today = today or dt.date.today()
    if exp and dt.date.fromisoformat(exp) < today:
        return "expired"
    return "active"


def due(b: dict, today: dt.date | None = None) -> list[dict]:
    """Enlaces caducados que siguen abiertos (la caducidad es manual: hay que detenerlos)."""
    return [s for s in portal(b)["shares"] if status(s, today) == "expired"]


def _upload(drive, pkg: dict, s: dict, progress=None) -> None:
    folders = s.setdefault("folders", {})
    files = s.setdefault("files", {})
    todo = list(pkg["files"]) + ["__zip__"]
    keep = set()
    for i, rel in enumerate(todo):
        if rel == "__zip__":
            path, rel_name, parent = pkg["zip"], "Descargar todo.zip", s["folder_id"]
        else:
            path, rel_name = os.path.join(pkg["folder"], *rel.split("/")), rel
            parent = s["folder_id"]
            parts = rel.split("/")[:-1]
            for j in range(len(parts)):
                key = "/".join(parts[:j + 1])
                if key not in folders:
                    folders[key] = drive.ensure_folder(parts[j], parent)
                parent = folders[key]
        keep.add(rel_name)
        if rel_name in files:
            drive.update_content(files[rel_name], path)
        else:
            files[rel_name] = drive.upload(path, parent)
        if progress:
            progress(i + 1, len(todo))
    for rel_name in [k for k in files if k not in keep]:   # lo que ya no va: a la papelera de Drive
        drive.trash(files.pop(rel_name))


def share_package(drive, b: dict, pkg: dict, expires: str = "", parent: str = "root", progress=None) -> dict:
    """Sube el paquete a una carpeta nueva de Drive y la comparte en solo lectura. Lo apunta en el portal."""
    expires = valid_date(expires)
    s = {"id": uuid.uuid4().hex[:10], "package": pkg["id"], "revision": pkg.get("revision", 1),
         "name": f"{b['name']} · paquete de marca", "created": time.time(), "updated": time.time(),
         "expires": expires, "status": "active", "files": {}, "folders": {}}
    # con la hora y un código: Drive daría la carpeta de otro enlace del mismo día, y al cerrar uno se cerrarían los dos
    s["folder_id"] = drive.ensure_folder(f"{s['name']} ({dt.datetime.now():%Y-%m-%d %H.%M} · {s['id'][:4]})", parent)
    try:
        _upload(drive, pkg, s, progress)
        s["link"] = drive.share_link(s["folder_id"], "reader")
    except Exception:
        try:                                   # a medias no sirve y nadie la ve: no se queda suelta en tu Drive
            drive.unshare(s["folder_id"])
            drive.trash(s["folder_id"])
        except Exception:  # noqa: BLE001 - sin red
            pass
        raise
    portal(b)["shares"].insert(0, s)
    return s


def update_share(drive, b: dict, sid: str, pkg: dict, progress=None) -> dict:
    """Pone otro paquete en un enlace ya compartido (mismo enlace; los archivos que sobran van a la papelera)."""
    s = share(b, sid)
    if s is None:
        raise ValueError("No está ese enlace.")
    if s.get("status") == "stopped":
        raise ValueError("Ese enlace está detenido: comparte de nuevo.")
    _upload(drive, pkg, s, progress)
    s.update(package=pkg["id"], revision=pkg.get("revision", 1), updated=time.time())
    return s


def stop_share(drive, b: dict, sid: str, trash: bool = False) -> int:
    """Quita el «cualquiera con el enlace». `trash`: además, la carpeta a la papelera de Drive. Devuelve cuántos
    permisos se quitaron."""
    s = share(b, sid)
    if s is None:
        return 0
    n = drive.unshare(s["folder_id"])
    if trash:
        drive.trash(s["folder_id"])
    s.update(status="stopped", stopped=time.time())
    return n


def set_expiry(b: dict, sid: str, expires: str) -> bool:
    s = share(b, sid)
    if s is None:
        return False
    s["expires"] = valid_date(expires)
    return True


def forget_share(b: dict, sid: str) -> bool:
    """Solo para enlaces detenidos: lo quita de la lista."""
    p = portal(b)
    s = share(b, sid)
    if s is None or s.get("status") != "stopped":
        return False
    p["shares"] = [x for x in p["shares"] if x.get("id") != sid]
    return True
