"""Plantillas que parten de Canvix (MIT). `python tools/canvix.py convertir <carpeta con los .ts> | revisar | crear | hoja <png>`.

«convertir» lee los archivos de plantillas de Canvix sin ejecutarlos y guarda en assets/graphics/canvix/original.json solo los elegidos."""
import ast
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import template_canvix as X  # noqa: E402
import template_kit as K  # noqa: E402

OUT = os.path.join(K.OUT, "canvix.json")
KIND = {"tx": "text", "sh": "shape", "ln": "line", "gr": "graphic", "st": "sticker"}


def _python(s: str) -> str:
    """El objeto de TypeScript, escrito como un literal de Python (solo comillas, claves, llamadas y true/false)."""
    out, i = [], 0
    while i < len(s):
        c = s[i]
        if c in "'\"`":
            j = i + 1
            while s[j] != c:
                j += 2 if s[j] == "\\" else 1
            out.append(repr(s[i + 1:j]) if c == "`" else s[i:j + 1])
            i = j + 1
            continue
        if s.startswith("//", i):
            i = s.index("\n", i)
            continue
        m = re.match(r"[A-Za-z_]\w*", s[i:])
        if m:
            w = m.group(0)
            i += len(w)
            r = s[i:].lstrip()
            if r[:1] == ":":
                out.append(repr(w))
            elif w in ("true", "false"):
                out.append(w.capitalize())
            elif r[:1] == "(":
                out.append(f"({w!r},")
                i = s.index("(", i) + 1
            else:
                out.append(repr("@" + w))
            continue
        out.append(c)
        i += 1
    return "".join(out)


def read(folder: str) -> dict:
    """{slug: plantilla} de los .ts de una carpeta; lo que no se entiende se salta y se dice."""
    out = {}
    for f in sorted(os.listdir(folder)):
        if not f.endswith(".ts"):
            continue
        with open(os.path.join(folder, f), encoding="utf-8") as h:
            s = h.read()
        m = re.search(r"TemplateDef\[\]\s*=\s*\[", s)
        for part in re.split(r"\n  \{\n", s[m.end():])[1:] if m else []:
            try:
                t = ast.literal_eval("{" + _python(part[:part.rfind("\n  }")]) + "}")
            except (ValueError, SyntaxError) as e:
                print("sin leer:", f, part[:60].strip(), type(e).__name__)
                continue
            out[t["slug"]] = {"width": t["width"], "height": t["height"], "pages": [_page(p) for p in t["pages"]]}
    return out


def _page(p: dict) -> dict:
    b, els = p.get("background") or {}, []
    for e in p["elements"]:
        q = {k: v for k, v in e[-1].items() if isinstance(v, (int, float, str, bool))}
        q["kind"] = KIND[e[0]]
        if len(e) > 2:
            q["shape" if e[0] == "sh" else "what"] = e[1] if e[0] != "st" else ""                 # los emojis de allí no se guardan
        els.append(q)
    return {"bg": b.get("color") or b.get("from") or "#FFFFFF", "elements": els}


def convert(folder: str) -> None:
    with open(os.path.join(X.HERE, "cambios.json"), encoding="utf-8") as f:
        want = sorted({t["from"] for t in json.load(f)["templates"]})
    got = read(folder)
    with open(os.path.join(X.HERE, "original.json"), "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps({"origin": X.ORIGIN, "templates": {w: got[w] for w in want}}, ensure_ascii=False, separators=(",", ":")) + "\n")
    print(len(want), "de", len(got))


def create() -> None:
    import graphics_engine as G
    cache, ts = G.ImageCache(), X.load()
    os.makedirs(os.path.join(K.OUT, "miniaturas"), exist_ok=True)
    for t in ts.values():
        d = X.with_examples(X.build(t), t)
        G.render_image(d, cache, 540 / max(d["w"], d["h"] * .7), True).save(os.path.join(K.OUT, "miniaturas", t["id"] + ".jpg"), "JPG", 86)
    with open(OUT, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"format": "phootflow-graphics-template-catalog", "version": 1, "trade": "", "templates": [X.entry(t) for t in ts.values()]}, f, ensure_ascii=False, separators=(",", ":"))
    print(OUT, f"{os.path.getsize(OUT) // 1024} KB")


def sheet(path: str, only: str = "", W: int = 2620, H: int = 860) -> None:
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QFont, QImage, QPainter
    import graphics_engine as G
    K.register_fonts()
    cache, x, y, row, put = G.ImageCache(), 40, 30, 0, []
    ts = [t for i, t in enumerate(X.load().values()) if not only or str(i) in only.split(",")]
    for t in ts:
        d = X.with_examples(X.build(t), t)
        for n, v in enumerate(G.page_views(d)):
            v.pop("pages", None)
            q = min(H / v["h"], 1180 / v["w"])
            m = G.render_image(v, cache, q, True)
            if x + m.width() > W - 40:
                x, y, row = 40, y + row + 40, 0
            put.append((x, y, t["name"] + (f" · {n + 1}" if len(d["pages"]) > 1 else ""), m))
            x, row = x + m.width() + 30, max(row, m.height() + 50)
    im = QImage(W, y + row + 30, QImage.Format_RGB32)
    im.fill(QColor("#14161F"))
    p = QPainter(im)
    f = QFont("Work Sans")
    f.setPixelSize(28)
    p.setFont(f)
    p.setPen(QColor("#F2F3F7"))
    for x, y, name, m in put:
        p.drawText(QRectF(x, y, m.width(), 44), Qt.AlignVCenter | Qt.AlignLeft, name)
        p.drawImage(x, y + 48, m)
    p.end()
    im.save(path)
    print(path, im.width(), im.height())


def review() -> int:
    bad = 0
    for t in X.load().values():
        found = X.check(t)
        bad += len(found)
        print(f"{t['name']}: " + ("bien" if not found else f"{len(found)} avisos"))
        for f in found:
            print("   ", f)
    return bad


if __name__ == "__main__":
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    what = sys.argv[1] if len(sys.argv) > 1 else "revisar"
    if what == "convertir":
        convert(sys.argv[2])
    elif what == "crear":
        create()
    elif what == "hoja":
        sheet(*sys.argv[2:4])
    else:
        sys.exit(1 if review() else 0)
