"""`flow_story.build` tal como era antes de aceptar capítulos dados: solo para comprobar que sin ellos no cambia nada."""
import flow_assets as FA
import flow_model as FM
from flow_story import _crop_loss, area, chapters, fill_frames, gap, photo_info, plan, sort_photos


def build(doc: dict, recs: list[dict], at: int | None = None, density: str = "normal", heroes: float = 0.1,
          by: str = "time", gap_min: float = 40, chapter_pages: bool = True, names: list[str] | None = None,
          size_of=None, title_role: str = "title", fill: bool = True, info: dict | None = None) -> dict:
    """Añade al documento las páginas del álbum detrás de la página `at` (al final si None). Devuelve
    {pages: [índices nuevos], chapters: n, photos: n, filled: en marcos que ya había, loss: pérdida media}.
    Con `fill`, primero rellena los marcos vacíos desde la página `at` (una plantilla) y maqueta el resto.
    Con `info` (`flow_moments.analyze`), capítulos por momento con su nombre y la foto que abre cada uno, sola."""
    photos = sort_photos(photo_info(recs, size_of), by)
    filled = 0
    if fill:
        rest = fill_frames(doc, photos, 0 if at is None else at)
        filled = len(photos) - len(rest)
        photos = rest
    if info and photos:
        import flow_moments as FMO
        chs = FMO.boost(FMO.chapters(photos, info, gap_min if by == "time" else 0, names), info)
    else:
        chs = chapters(photos, gap_min if by == "time" else 0, names) if photos else []
    pos = len(doc["pages"]) if at is None else at + 1
    master = doc["pages"][min(at if at is not None else len(doc["pages"]) - 1, len(doc["pages"]) - 1)].get("master") \
        if doc["pages"] else None
    new_pages, losses = [], []
    for ch in chs:
        if chapter_pages and len(chs) > 1:
            j = FM.add_page(doc, pos, master)
            pos += 1
            new_pages.append(j)
            doc["pages"][j]["section"] = ch["name"]
            x, y, w, h = area(doc, j)
            t = FM.add_text(doc, j, ch["name"], title_role)
            t.update(x=x, w=w, y=y + h * 0.42, align="center")
        _, _, aw, ah = area(doc, max(0, pos - 1))
        for pg in plan(ch["photos"], aw / ah, density, heroes):
            j = FM.add_page(doc, pos, master)
            pos += 1
            new_pages.append(j)
            doc["pages"][j]["section"] = ch["name"] if len(chs) > 1 else doc["pages"][j].get("section", "")
            x, y, w, h = area(doc, j)
            g = gap(doc)
            for p, (cx, cy, cw, chh) in zip(pg["photos"], pg["cells"]):
                fx, fy = x + cx * w + (g / 2 if cx > 0 else 0), y + cy * h + (g / 2 if cy > 0 else 0)
                fw = cw * w - (g / 2 if cx > 0 else 0) - (g / 2 if cx + cw < 0.999 else 0)
                fh = chh * h - (g / 2 if cy > 0 else 0) - (g / 2 if cy + chh < 0.999 else 0)
                rec = p["rec"]
                FA.place(doc, rec)
                FM.add_frame(doc, j, fx, fy, fw, fh, asset=rec["id"], path=rec["path"], name=rec.get("name", ""))
                losses.append(_crop_loss(p["aspect"], fw / max(fh, 1e-6)))
    # las páginas añadidas antes de otras desplazan los índices: devolver los finales
    ids = {doc["pages"][j]["id"] for j in new_pages}
    final = [i for i, pg in enumerate(doc["pages"]) if pg["id"] in ids]
    return {"pages": final, "chapters": len(chs), "photos": len(photos) + filled, "filled": filled,
            "loss": sum(losses) / len(losses) if losses else 0.0}
