"""Herramientas de GRAPHICS para diseñar con llamadas (D-249, D-250; `graphics_ai.py`), con la vista real.

Cada herramienta por `actions.bind.call` (lo de Ctrl+K y Academy) y por `ai_system.tools.ToolEngine` (lo de la IA);
un parámetro malo o un id que no existe no cambia nada; y un cartel, una publicación cuadrada y una tarjeta hechos
enteros solo con estas llamadas (`build_poster`, `build_post`, `build_card`).
"""
import base64
import os
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))

import numpy as np  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

APP = QApplication.instance() or QApplication([])

import cv2  # noqa: E402

import actions.bind as AB  # noqa: E402
import actions.graphics as AGR  # noqa: E402
import actions.registry as R  # noqa: E402
import graphics_ai as GAI  # noqa: E402
import graphics_engine as G  # noqa: E402
import graphics_magic as M  # noqa: E402


class Fail(AssertionError):
    pass


def call(aid, **params):
    """La herramienta por el camino de siempre; un fallo de parámetros es un error de la prueba."""
    r = AB.call(aid, params)
    if not r.ok:
        raise Fail(f"{aid}: {r.code} {r.problems}")
    return r.value


def make_photo(folder: str, name: str = "playa.jpg", w: int = 3000, h: int = 2000) -> str:
    """Foto sintética (cielo, mar, arena y un sol): nada real en el repositorio."""
    y = np.linspace(0, 1, h)[:, None]
    img = np.zeros((h, w, 3), np.float32)
    sky = np.array([235, 180, 120]) * (1 - y) + np.array([250, 225, 200]) * y
    img[:] = sky[:, None, :] if sky.ndim == 2 else sky
    img[int(h * .55):] = (150, 110, 40)
    img[int(h * .78):] = (140, 200, 230)
    cv2.circle(img, (int(w * .7), int(h * .35)), int(h * .12), (90, 200, 255), -1)
    os.makedirs(folder, exist_ok=True)
    p = os.path.join(folder, name)
    with open(p, "wb") as f:                       # cv2.imwrite no escribe en rutas con «ñ» («diseños»)
        f.write(cv2.imencode(".jpg", img.astype(np.uint8))[1].tobytes())
    return p


# ------------------------------------------------------------------ los tres diseños, solo con llamadas
def build_poster(photo_id: str) -> dict:
    """Cartel A3 de un concierto."""
    call("graphics.doc.new", size="Póster A3", name="Cartel · Concierto en la playa", background="#0B1020")
    call("graphics.el.add_photo", source=photo_id, x=0, y=0, w=297, h=250)
    band = call("graphics.el.add_shape", shape="rect", x=0, y=230, w=297, h=190, fill="#0B1020")["id"]
    t = call("graphics.el.add_text", text="Concierto en la playa", role="title", x=20, y=248, w=257,
             font="Georgia", size=26, color="#FFFFFF", align="left")["element"]
    title = t["id"]
    call("graphics.el.set_text_fx", id=title, effect="lift")
    s = call("graphics.el.add_text", text="Sábado 12 de julio · 21:30", role="subtitle", x=20, y=t["y"] + t["h"] + 6,
             w=257, size=12, color="#F2C14E", align="left")["element"]       # debajo del título, con su alto
    sub = s["id"]
    body = call("graphics.el.add_text", text="Playa de la Concha · Entrada libre\nTrae tu silla y tu linterna.",
                x=20, y=s["y"] + s["h"] + 8, w=180, size=7, color="#E9E4DC", align="left")["id"]
    qr = call("graphics.el.add_qr", text="https://example.com/concierto", x=222, y=345, size=55)["id"]
    call("graphics.el.align", ids=f"{title},{sub},{body}", how="left")
    call("graphics.el.set_order", id=band, to="back")
    call("graphics.el.set_order", id=band, to="forward")      # por encima de la foto, debajo de los textos
    return {"title": title, "qr": qr}


def build_post(photo_id: str) -> dict:
    """Publicación cuadrada de Instagram con estilo de Graphics."""
    call("graphics.doc.new", size="Instagram cuadrado", name="Publicación · Nueva colección")
    ph = call("graphics.el.add_photo", source=photo_id, x=0, y=0, w=1080, h=1080)["id"]
    call("graphics.el.set_crop", id=ph, zoom=1.2, fx=0.6, fy=0.45)
    veil = call("graphics.el.add_shape", shape="rect", x=0, y=640, w=1080, h=440, fill="#05070F")["id"]
    call("graphics.el.set_opacity", id=veil, opacity=0.85)
    te = call("graphics.el.add_text", text="Nueva colección", role="title", y=690, w=1000, size=104,
              color="#FFFFFF")["element"]
    t = te["id"]
    s = call("graphics.el.add_text", text="Verano 2027 · ya en la tienda", role="subtitle",
             y=te["y"] + te["h"] + 24, w=900, size=44, color="#F50D8A")["id"]
    dot = call("graphics.el.add_shape", shape="ellipse", x=960, y=40, w=80, h=80, fill="#F50D8A")["id"]
    call("graphics.el.align", ids=f"{t},{s}", how="hcenter", to="page")
    call("graphics.style.apply", name="Noche magenta")
    return {"title": t, "subtitle": s, "dot": dot}


def build_card() -> dict:
    """Tarjeta de visita de dos caras (85 × 55 mm)."""
    call("graphics.doc.new", size="Tarjeta de visita", name="Tarjeta · Laura Ruiz", background="#FBF7EF")
    bar = call("graphics.el.add_shape", shape="rect", x=0, y=0, w=6, h=55, fill="#C9A86A")["id"]
    n = call("graphics.el.add_text", text="Laura Ruiz", x=12, y=10, w=60, font="Georgia", size=6,
             color="#2B2620", align="left", bold=True)["id"]
    r = call("graphics.el.add_text", text="Fotografía de bodas", x=12, y=18, w=60, size=3.2, color="#6F5530",
             align="left")["id"]
    c = call("graphics.el.add_text", text="+34 600 000 000\nhola@example.com", x=12, y=36, w=45, size=2.8,
             color="#2B2620", align="left")["id"]
    call("graphics.el.align", ids=f"{n},{r},{c}", how="left")
    call("graphics.el.group", ids=f"{n},{r}")
    call("graphics.page.add")
    call("graphics.page.background", color="#2B2620")
    logo = call("graphics.el.add_text", text="LR", role="title", y=14, font="Georgia", size=16,
                color="#C9A86A")["id"]
    q = call("graphics.el.add_qr", text="https://example.com/laura", y=34, size=16, color="#2B2620",
             background="#FBF7EF")["id"]
    call("graphics.el.align", ids=logo, how="hcenter")
    call("graphics.el.align", ids=q, how="hcenter")
    return {"bar": bar, "name": n, "logo": logo, "qr": q}


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import graphics
        cls.tmp = tempfile.TemporaryDirectory()
        cls.cfg = os.path.join(cls.tmp.name, "cfg")
        cls.v = graphics.GraphicsView(cls.cfg)
        cls.photo = make_photo(cls.v.uploads_dir())

    @classmethod
    def tearDownClass(cls):
        cls.v.deleteLater()
        APP.processEvents()
        cls.tmp.cleanup()

    def tok(self):
        return self.v.history_token()


class RegistryTest(unittest.TestCase):
    def test_tools_are_ai_and_safe(self):
        R.load_builtin()
        ids = [a.id for a in AGR.DESIGN]
        self.assertEqual(len(ids), len(set(ids)))
        for a in AGR.DESIGN:
            self.assertEqual(a.ai, AGR.DESIGN_AI, a.id)
            self.assertIn(a.effect, ("none", "view", "document"), a.id)
            self.assertEqual(a.approval_level, "execute", a.id)
            if a.effect == "document":
                self.assertEqual(a.undo, "history", a.id)
            self.assertTrue(a.ai_doc, a.id)
            self.assertFalse(a.keys, a.id)                  # la ventana y las teclas de hoy no cambian
        self.assertEqual(R.conflicts(), [])

    def test_constants_match_engine(self):
        self.assertEqual(tuple(AGR.G_SHAPES), tuple(G.SHAPES))
        self.assertEqual(list(AGR._STYLE_NAMES), M.STYLE_NAMES)

    def test_agent_can_see_them(self):
        from ai_system import agent_gate as AGT
        from dataclasses import replace
        for a in AGR.DESIGN:
            self.assertTrue(AGT.allowed(replace(a, ai=True)), a.id)

    def test_choice_errors_say_what_is_valid(self):
        from actions import params as P
        bad = P.check({"to": {"type": "choice", "choices": ["front", "back"]}}, {"to": "top"})
        self.assertIn("vale: front, back", bad[0])


class ToolsTest(Base):
    def test_all_bound(self):
        self.assertEqual([a.id for a in AGR.DESIGN if AB.handler(a.id) is None], [])

    def test_read_tools(self):
        call("graphics.doc.new", size="A5 (flyer)", name="Leer")
        doc = call("graphics.doc.read")["document"]
        self.assertEqual((doc["unit"], doc["width"], doc["height"]), ("mm", 148.0, 210.0))
        t = call("graphics.el.add_text", text="Hola", x=10, y=20, size=8)["element"]
        self.assertEqual((t["x"], t["y"], t["size"]), (10.0, 20.0, 8.0))      # en mm, como el documento
        self.assertEqual(call("graphics.doc.selection")["ids"], [t["id"]])
        self.assertIn("brand", call("graphics.brand.read"))
        lst = call("graphics.templates.list")
        self.assertIn("Instagram cuadrado", [s["name"] for s in lst["sizes"]])
        self.assertTrue(lst["templates"])
        self.assertEqual(call("graphics.uploads.list")["uploads"][0]["id"], "subidos:playa.jpg")
        img = call("graphics.page.thumbnail", side=200)["image"]
        self.assertEqual(base64.b64decode(img["base64"])[:8], b"\x89PNG\r\n\x1a\n")
        self.assertEqual(max(img["w"], img["h"]), 200)
        self.assertIn("issues", call("graphics.doc.check"))

    def test_create_and_change_each_one_undo_step(self):
        call("graphics.doc.new", size="Instagram cuadrado")
        steps = len(self.v.undo_st)
        t = call("graphics.el.add_text", text="Título", role="title")["id"]
        s = call("graphics.el.add_shape", shape="star", x=10, y=10, w=100, h=100, fill="#F50D8A")["id"]
        p = call("graphics.el.add_photo", source="subidos:playa.jpg", w=500)["element"]
        self.assertAlmostEqual(p["h"], 500 / 1.5, delta=1)
        q = call("graphics.el.add_qr", text="https://example.com", size=200)["id"]
        for aid, kw in (("graphics.el.set_text", {"id": t, "text": "Otro título"}),
                        ("graphics.el.set_box", {"id": s, "x": 50, "w": 120}),
                        ("graphics.el.set_rotation", {"id": s, "degrees": 15}),
                        ("graphics.el.set_order", {"id": t, "to": "front"}),
                        ("graphics.el.set_color", {"id": t, "color": "#123456"}),
                        ("graphics.el.set_color", {"id": s, "color": "#000000", "part": "stroke"}),
                        ("graphics.el.set_font", {"id": t, "font": "Georgia", "size": 80, "italic": True}),
                        ("graphics.el.set_align", {"id": t, "align": "right"}),
                        ("graphics.el.set_opacity", {"id": s, "opacity": 0.5}),
                        ("graphics.el.set_crop", {"id": p["id"], "zoom": 1.5, "fx": 0.2}),
                        ("graphics.el.set_text_fx", {"id": t, "effect": "neon"}),
                        ("graphics.el.align", {"ids": f"{t},{s}", "how": "top"}),
                        ("graphics.el.distribute", {"ids": f"{t},{s},{q}", "axis": "h"}),
                        ("graphics.el.group", {"ids": f"{s},{q}"}),
                        ("graphics.el.ungroup", {"id": s}),
                        ("graphics.page.background", {"color": "#EEEEEE"}),
                        ("graphics.style.apply", {"name": "Bosque"}),
                        ("graphics.doc.resize", {"size": "Story / Reel"})):
            before = len(self.v.undo_st)
            call(aid, **kw)
            self.assertEqual(len(self.v.undo_st), before + 1, aid)          # un paso de Ctrl+Z por cambio
        self.assertEqual(len(self.v.undo_st), steps + 4 + 18)
        d = self.v.d
        _p, el = GAI.find(d, t)
        self.assertEqual((el["text"], el["align"], el["tfx"]["type"]), ("Otro título", "right", "neon"))
        self.assertEqual(GAI.find(d, s)[1]["rot"], 15.0)
        self.assertEqual(GAI.find(d, p["id"])[1]["source"], "subidos:playa.jpg")
        self.assertEqual((d["w"], d["h"]), (1080, 1920))
        self.v.undo()                                                       # Ctrl+Z deshace el último
        self.assertEqual((self.v.d["w"], self.v.d["h"]), (1080, 1080))

    def test_pages(self):
        call("graphics.doc.new", size="Instagram cuadrado")
        self.assertEqual(call("graphics.page.add", duplicate=False), {"page": 1, "pages": 2})
        call("graphics.el.add_text", text="En la 2")
        call("graphics.page.go", page=0)
        doc = call("graphics.doc.read", page=1)["document"]
        self.assertEqual(doc["page"], 0)
        self.assertNotIn("elements", doc["pages"][0])
        self.assertEqual(doc["pages"][1]["elements"][0]["text"], "En la 2")
        eid = doc["pages"][1]["elements"][0]["id"]
        call("graphics.el.set_text", id=eid, text="Cambiado")                # un id de otra página: va a ella
        self.assertEqual(self.v.d["page"], 1)
        self.assertEqual(GAI.find(self.v.d, eid)[1]["text"], "Cambiado")

    def test_template_and_fill_frame(self):
        call("graphics.doc.new", template="Post de evento")
        doc = call("graphics.doc.read")["document"]
        frames = [e for e in doc["pages"][0]["elements"] if e["type"] == "image" and e["empty"]]
        self.assertTrue(frames)
        out = call("graphics.el.add_photo", source="subidos:playa.jpg", into=frames[0]["id"])
        self.assertEqual(out["id"], frames[0]["id"])
        self.assertFalse(out["element"]["empty"])

    def test_brand_palette_and_fonts(self):
        call("graphics.doc.new", size="Instagram cuadrado")
        t = call("graphics.el.add_text", text="Marca", color="#05070F")["id"]
        self.v.brand.update(title_font="Georgia", body_font="Verdana",
                            palettes=[{"name": "Mar", "colors": ["#0B3954", "#E0FF4F", "#FF6663"]}])
        with self.assertRaises(GAI.ToolError) as e:
            call("graphics.brand.use_palette", name="Tierra")
        self.assertIn("Mar", str(e.exception))
        self.assertEqual(call("graphics.brand.use_palette", name="mar")["palette"], "Mar")
        call("graphics.brand.use_fonts")
        self.assertIn(GAI.find(self.v.d, t)[1]["font"], ("Georgia", "Verdana"))
        b = call("graphics.brand.read")["brand"]
        self.assertEqual(b["palettes"][0]["index"], 0)


class ErrorsTest(Base):
    def setUp(self):
        call("graphics.doc.new", size="Instagram cuadrado")
        self.t = call("graphics.el.add_text", text="Hola")["id"]

    def assertNothing(self, fn, *words):
        tok, steps = self.tok(), len(self.v.undo_st)
        with self.assertRaises(GAI.ToolError) as e:
            fn()
        for w in words:
            self.assertIn(w, str(e.exception))
        self.assertEqual(self.tok(), tok)
        self.assertEqual(len(self.v.undo_st), steps)

    def test_unknown_id_says_the_valid_ones(self):
        self.assertNothing(lambda: call("graphics.el.set_text", id="nada", text="x"), "«nada»", self.t)

    def test_bad_values(self):
        self.assertNothing(lambda: call("graphics.el.set_color", id=self.t, color="rojo"), "#RRGGBB")
        self.assertNothing(lambda: call("graphics.el.set_font", id=self.t, font="Fuente Que No Existe"), "fuente")
        self.assertNothing(lambda: call("graphics.el.set_crop", id=self.t, zoom=2), "no es una foto")
        self.assertNothing(lambda: call("graphics.el.set_color", id=self.t, color="#000000", part="fill"), "text")
        self.assertNothing(lambda: call("graphics.el.distribute", ids=self.t, axis="h"), "3")
        self.assertNothing(lambda: call("graphics.page.go", page=7), "de 0 a 0")
        self.assertNothing(lambda: call("graphics.doc.resize", size="Folio raro"), "Instagram cuadrado")
        self.assertNothing(lambda: call("graphics.el.add_text", text="   "), "vacío")

    def test_photos_never_by_path(self):
        self.assertNothing(lambda: call("graphics.el.add_photo", source=self.photo), "no por una ruta")
        self.assertNothing(lambda: call("graphics.el.add_photo", source="subidos:otra.jpg"), "playa.jpg")
        self.assertNothing(lambda: call("graphics.el.add_photo", source="lib:nada"), "LIBRARY")

    def test_locked_is_not_changed(self):
        GAI.find(self.v.d, self.t)[1]["locked"] = True
        self.v.commit()
        self.assertNothing(lambda: call("graphics.el.set_text", id=self.t, text="x"), "bloqueado")
        GAI.find(self.v.d, self.t)[1]["locked"] = False
        self.v.commit()

    def test_schema_errors_do_not_run(self):
        tok = self.tok()
        r = AB.call("graphics.el.set_order", {"id": self.t, "to": "top"})
        self.assertEqual(r.code, "invalid_params")
        self.assertIn("vale: front, back, forward, backward", r.problems[0])
        r = AB.call("graphics.el.set_opacity", {"id": self.t, "opacity": 3})
        self.assertEqual(r.code, "invalid_params")
        self.assertEqual(self.tok(), tok)


class HeadlessHostTest(unittest.TestCase):
    """D-251: las mismas herramientas sobre un anfitrión sin ventana (lo que hará `ai_system/graphics_host.py`), con
    solo la interfaz que dice el docstring de `graphics_ai.Tools`."""

    class Host:
        def __init__(self, cfg):
            from types import SimpleNamespace
            self.cfg_dir, self.brand, self.steps = cfg, {}, []
            self.canvas = SimpleNamespace(cache=G.ImageCache())
            self.d = G.ensure_pages(G.new_design(1080, 1080))

        def uploads_dir(self):
            p = os.path.join(self.cfg_dir, "diseños", "subidos")
            os.makedirs(p, exist_ok=True)
            return p

        def commit(self):
            import json
            self.steps.append(json.dumps(self.d, sort_keys=True, default=str))

        def rebuild(self, select=None):
            pass

        def goto_page(self, i, recenter=False):
            G.set_page(self.d, i)

        def load_design(self, d):
            self.d = G.ensure_pages(d)

    def test_same_tools_without_window(self):
        with tempfile.TemporaryDirectory() as tmp:
            h = self.Host(tmp)
            make_photo(h.uploads_dir())
            t = GAI.Tools(h)
            t.new(size="Tarjeta de visita")
            self.assertEqual(t.read()["document"]["unit"], "mm")
            tid = t.add_text("Hola", x=10, y=10, size=5)["id"]
            t.add_photo("subidos:playa.jpg", x=40, y=5, w=40)
            t.add_page()
            t.add_qr("https://example.com", size=15)
            t.set_font(tid, font="Georgia")
            t.background("#112233", page=1)
            self.assertEqual(len(h.steps), 6)                                 # un paso por cambio
            self.assertEqual(t.selection()["ids"], [])                        # sin ventana, nada elegido
            img = t.thumbnail(page=0, side=300)["image"]
            self.assertEqual(max(img["w"], img["h"]), 300)
            self.assertEqual(t.check()["counts"]["error"], 0)
            with self.assertRaises(GAI.ToolError):
                t.set_text("nada", "x")
            self.assertEqual(len(h.steps), 6)


class CheckTest(Base):
    def test_finds_what_a_designer_would_fix(self):
        call("graphics.doc.new", size="Instagram cuadrado")
        a = call("graphics.el.add_text", text="Uno encima", y=400, size=80)["id"]
        call("graphics.el.add_text", text="del otro", y=420, size=80)
        c = call("graphics.el.add_text", text="Fuera", x=900, y=50, w=400, size=60)["id"]
        call("graphics.el.add_text", text="Gris claro", y=800, size=40, color="#DDDDDD")
        out = call("graphics.doc.check")
        rules = {x["rule"]: x for x in out["issues"]}
        self.assertEqual(rules["overlap"]["element"], a)
        self.assertEqual(rules["text_outside"]["element"], c)
        self.assertEqual(rules["text_outside"]["severity"], "error")
        self.assertIn("text_contrast", rules)                              # de brand_core.check, sin marca
        call("graphics.el.set_box", id=c, x=600)
        self.assertNotIn("text_outside", {x["rule"] for x in call("graphics.doc.check")["issues"]})


class LibraryPhotoTest(Base):
    def test_photo_from_library(self):
        from library import catalog as LC
        from library import schema as LS
        p = make_photo(os.path.join(self.tmp.name, "sesion"), "boda.jpg")
        cat = LC.Catalog(LC.default_path(self.cfg), LS.Schema(self.cfg), [])
        aid = cat.add_asset(p)["id"]
        cat.close()
        call("graphics.doc.new", size="Instagram cuadrado")
        el = call("graphics.el.add_photo", source=aid)["element"]
        self.assertEqual(el["source"], aid)
        self.assertNotIn(os.sep, str(call("graphics.doc.read")))           # nunca sale una ruta


class AiEngineTest(Base):
    """Por el motor de la IA: el valor llega, un cambio cuenta como hecho y un error no cambia nada."""

    def test_through_tool_engine(self):
        from dataclasses import replace
        from ai_system import tools as T
        eng = T.ToolEngine(lookup=lambda i: (lambda a: replace(a, ai=True) if a is not None and a in AGR.DESIGN
                                             else a)(R.get(i)))
        self.assertEqual(eng.call(eng.task("hybrid"), "graphics.el.add_text", {"text": "x"}).code,
                         T.NEEDS_APPROVAL)                              # en Híbrido, se pregunta
        task = eng.task("autonomous", origin="user")
        r = eng.call(task, "graphics.doc.new", {"size": "Instagram cuadrado"})
        self.assertTrue(r.ok, r.message)
        r = eng.call(task, "graphics.el.add_text", {"text": "Desde la IA", "role": "title"})
        self.assertEqual(r.code, T.DONE, r.message)
        eid = r.value["id"]
        r = eng.call(task, "graphics.doc.read", {})
        self.assertEqual(r.value["document"]["pages"][0]["elements"][0]["id"], eid)
        tok = self.tok()
        r = eng.call(task, "graphics.el.set_text", {"id": "no-existe", "text": "x"})
        self.assertEqual(r.code, T.FAILED)
        self.assertIn("no-existe", r.message)
        self.assertEqual(self.tok(), tok)
        r = eng.call(task, "graphics.el.set_order", {"id": eid, "to": "front"})     # ya está delante
        self.assertEqual(r.code, T.NO_CHANGE)
        eng.undo(task)                                                      # «Deshacer lo de la IA»
        self.assertEqual(self.v.d["elements"], [])


class DesignsTest(Base):
    """Un cartel, una publicación cuadrada y una tarjeta enteros, solo con las herramientas."""

    def _clean(self, allow=("dpi",)):
        out = call("graphics.doc.check")
        bad = [x for x in out["issues"] if x["severity"] != "info" and x["rule"] not in allow]
        self.assertEqual(bad, [])
        return out

    def test_poster(self):
        ids = build_poster("subidos:playa.jpg")
        doc = call("graphics.doc.read")["document"]
        self.assertEqual((doc["unit"], doc["width"], doc["height"]), ("mm", 297.0, 420.0))
        types = [e["type"] for e in doc["pages"][0]["elements"]]
        self.assertEqual(sorted(types), ["image", "shape", "text", "text", "text", "vector"])
        self.assertEqual(GAI.find(self.v.d, ids["title"])[1]["tfx"]["type"], "lift")
        self._clean()

    def test_post(self):
        ids = build_post("subidos:playa.jpg")
        d = self.v.d
        self.assertEqual(d.get("style"), "Noche magenta")
        t = GAI.find(d, ids["title"])[1]
        self.assertAlmostEqual(t["x"] + t["w"] / 2, 540, delta=1)          # centrado en la página
        self._clean()

    def test_card(self):
        ids = build_card()
        doc = call("graphics.doc.read")["document"]
        self.assertEqual(len(doc["pages"]), 2)
        self.assertEqual(doc["pages"][1]["background"], "#2B2620")
        front = doc["pages"][0]["elements"]
        self.assertEqual(len({e.get("group") for e in front if e.get("group")}), 1)
        self.assertEqual(GAI.find(self.v.d, ids["qr"])[0], 1)
        self._clean()


if __name__ == "__main__":
    unittest.main()
