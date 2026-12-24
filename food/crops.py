"""Un recorte para cada sitio (sin Qt): carta, redes, historia y web (lámina D-360, paso 5).

El recorte busca que el plato salga entero, con aire; si en esa proporción no cabe, se dice qué sitio lo corta y se
ofrece centrar en la comida («Ver opciones»). Nada se amplía: lo que da la foto para imprimir se cuenta en cm a 300 ppp.

    box(w, h, sujeto, "redes", opciones) -> (x0, y0, x1, y1), cortado
"""
from __future__ import annotations

PRINT_DPI = 300
GOOD_CM = 10.0            # por debajo, la carta se verá blanda
AIR = 0.08                # aire alrededor del plato (parte del recorte)
TEXT_ROOM = 0.32          # «Dejar sitio para texto»: arriba queda esta parte libre
# id: (nombre, proporción, píxeles de salida o None = los que dé la foto, formato, texto bajo la miniatura)
DESTS = {
    "menu": ("Carta", (1, 1), None, "TIFF", "1:1 · imprenta, 300 ppp"),
    "social": ("Redes", (4, 5), (1080, 1350), "JPG", "4:5 · 1080 × 1350"),
    "story": ("Historia", (9, 16), (1080, 1920), "JPG", "9:16 · 1080 × 1920"),
    "web": ("Web", (16, 9), (1600, 900), "JPG", "16:9 · 1600 × 900"),
}
DEFAULT_OPTS = {"dx": 0.0, "dy": 0.0, "zoom": 1.0, "text": False, "center": "plate"}


def opts(plan: dict, dest: str) -> dict:
    return dict(DEFAULT_OPTS, **(plan.get("crops") or {}).get(dest, {}))


def box(w: int, h: int, subj, dest: str, o: dict | None = None) -> tuple[tuple[int, int, int, int], bool]:
    """Recorte en píxeles de una imagen w × h con el sujeto `subj` = (x0, y0, x1, y1) en 0..1 (o None = centrado).
    Devuelve (caja, si corta el sujeto)."""
    o = dict(DEFAULT_OPTS, **(o or {}))
    rw, rh = DESTS[dest][1]
    r = rw / rh
    mh = min(h, w / r)                       # el mayor recorte de esa proporción
    mw = mh * r
    if subj is None:
        sx0, sy0, sx1, sy1 = 0.25 * w, 0.25 * h, 0.75 * w, 0.75 * h
    else:
        sx0, sy0, sx1, sy1 = subj[0] * w, subj[1] * h, subj[2] * w, subj[3] * h
    sw, sh = sx1 - sx0, sy1 - sy0
    need_h = max(sh / (1 - 2 * AIR), sw / (1 - 2 * AIR) / r)
    if o["text"]:
        need_h = max(need_h, sh / (1 - AIR - TEXT_ROOM))
    ch = min(mh, max(need_h, 0.62 * mh)) * float(o["zoom"])
    cw = ch * r
    cut = cw < sw * 0.999 or ch < sh * (1.0 if not o["text"] else 1.0) * 0.999
    cx = (sx0 + sx1) / 2
    if o["text"]:
        y0 = sy1 + AIR * ch - ch                         # el plato abajo, sitio arriba
    else:
        y0 = (sy0 + sy1) / 2 - ch / 2
    x0 = cx - cw / 2 + float(o["dx"]) * cw
    y0 = y0 + float(o["dy"]) * ch
    x0 = min(max(0.0, x0), w - cw)
    y0 = min(max(0.0, y0), h - ch)
    cut = cut or x0 > sx0 + 1 or y0 > sy0 + 1 or x0 + cw < sx1 - 1 or y0 + ch < sy1 - 1
    return (int(round(x0)), int(round(y0)), int(round(x0 + cw)), int(round(y0 + ch))), bool(cut)


def print_cm(crop_w_px: int) -> float:
    return crop_w_px / PRINT_DPI * 2.54


def notes(results: dict, scale: float = 1.0) -> list[dict]:
    """Avisos de la página de recortes: qué sitios cortan el plato y hasta dónde se puede imprimir la carta.
    `results` = {dest: {"box": caja, "cut": bool}}; `scale` = píxeles de la foto entera por píxel de esas cajas (si
    se miden en una vista reducida)."""
    out = []
    cut = [DESTS[d][0] for d, r in results.items() if r["cut"]]
    if cut:
        names = " y ".join(f"«{n}»" for n in cut) if len(cut) <= 2 else ", ".join(f"«{n}»" for n in cut)
        out.append({"kind": "warn", "action": "options",
                    "title": f"En {names} el plato no cabe entero",
                    "text": "Puedes centrarlo en la comida, alejar el recorte o mover el plato en la foto."})
    menu = results.get("menu")
    if menu:
        x0, _y0, x1, _y1 = menu["box"]
        cm = print_cm(round((x1 - x0) * scale))
        if cm >= GOOD_CM:
            out.append({"kind": "ok", "title": f"Se puede imprimir hasta {cm:.0f} cm",
                        "text": "La foto tiene píxeles de sobra para la carta."})
        else:
            out.append({"kind": "warn", "title": "A este tamaño se verá blanda",
                        "text": f"Da para {cm:.1f} cm con buena calidad. Baja el tamaño o repite la foto."
                        .replace(".", ",", 1)})
    return out
