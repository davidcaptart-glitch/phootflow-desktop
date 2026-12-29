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
import graphics_ai_core as C  # noqa: E402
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


def fix_from_check(rounds: int = 4) -> int:
    """Aplica los `fix` de graphics.doc.check (y nada más) hasta que no quede ninguno. Devuelve cuántos aplicó."""
    done = 0
    for _ in range(rounds):
        fixes = [x["fix"] for x in call("graphics.doc.check")["issues"] if x.get("fix")]
        if not fixes:
            break
        call(fixes[0]["tool"], **fixes[0]["params"])
        done += 1
    return done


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


def _bare(d):
    """El diseño sin lo que cambia de una vez a otra (ids, grupos, fechas) para comparar."""
    import json
    js = json.dumps(d, sort_keys=True, default=str)
    ids = {}
    for pg in d["pages"]:
        for e in pg["elements"]:
            ids[e["id"]] = f"E{len(ids)}"
            if e.get("group"):
                ids.setdefault(e["group"], f"G{len(ids)}")
    for k, v in ids.items():
        js = js.replace(k, v)
    out = json.loads(js)
    for k in ("id", "created", "modified", "page", "elements", "bg"):
        out.pop(k, None)
    return out


SEQ = [
    ("graphics.el.add_text", {"text": "Título", "role": "title", "y": 100, "color": "#F50D8A"}),
    ("graphics.el.add_shape", {"shape": "rect", "x": 0, "y": 800, "w": 1080, "h": 280, "fill": "#05070F"}),
    ("graphics.el.add_photo", {"source": "subidos:playa.jpg", "w": 400, "x": 40, "y": 300}),
    ("graphics.el.add_qr", {"text": "https://example.com", "size": 150, "x": 900, "y": 900}),
    ("graphics.el.set_font", {"id": "@0", "font": "Georgia", "size": 90}),
    ("graphics.el.set_order", {"id": "@1", "to": "back"}),
    ("graphics.el.set_crop", {"id": "@2", "zoom": 1.4, "fx": 0.3}),
    ("graphics.el.group", {"ids": "@1,@3"}),
    ("graphics.page.add", {}),
    ("graphics.page.background", {"color": "#223344"}),
    ("graphics.el.add_text", {"text": "Segunda", "page": 1}),
    ("graphics.style.apply", {"name": "Terracota"}),
    ("graphics.doc.resize", {"size": "Instagram vertical 4:5"}),
]


def _resolve(params, ids):
    out = {}
    for k, v in params.items():
        if isinstance(v, str) and "@" in v:
            v = ",".join(ids[int(x[1:])] if x.startswith("@") else x for x in v.split(","))
        out[k] = v
    return out


class CoreTest(unittest.TestCase):
    """D-251: las mismas funciones sin ventana, sobre un dict, con un `Ctx`."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        up = os.path.join(self.tmp.name, "cfg", "diseños", "subidos")
        make_photo(up)
        self.ctx = C.Ctx(cfg_dir=os.path.join(self.tmp.name, "cfg"), uploads_dir=up)

    def tearDown(self):
        self.tmp.cleanup()

    def run_seq(self, d):
        ids = []
        for tool, params in SEQ:
            out = C.apply(tool, d, self.ctx, **_resolve(params, ids))
            if tool.startswith("graphics.el.add_"):
                ids.append(out["id"])
        return d

    def test_view_and_function_give_the_same_document(self):
        core = self.run_seq(C.new_design(self.ctx, size="Instagram cuadrado"))
        import graphics
        cfg = self.ctx.cfg_dir
        v = graphics.GraphicsView(cfg)
        try:
            call("graphics.doc.new", size="Instagram cuadrado")
            ids = []
            for tool, params in SEQ:
                out = call(tool, **_resolve(params, ids))
                if tool.startswith("graphics.el.add_"):
                    ids.append(out["id"])
            G.sync_page(v.d)
            self.assertEqual(_bare(v.d), _bare(core))
        finally:
            v.deleteLater()
            APP.processEvents()

    def test_failure_leaves_the_dict_as_it_was(self):
        import json
        d = self.run_seq(C.new_design(self.ctx, size="Instagram cuadrado"))
        before = json.dumps(d, sort_keys=True, default=str)
        eid = d["pages"][0]["elements"][0]["id"]
        for tool, params in (("graphics.el.set_text", {"id": "nada", "text": "x"}),
                             ("graphics.el.set_color", {"id": eid, "color": "rojo"}),
                             ("graphics.el.add_photo", {"source": "subidos:playa.jpg", "w": -3}),
                             ("graphics.el.add_photo", {"source": "subidos:playa.jpg", "into": eid})):
            with self.assertRaises(C.ToolError):
                C.apply(tool, d, self.ctx, **params)
            self.assertEqual(json.dumps(d, sort_keys=True, default=str), before, tool)

    def test_reads_and_window_only(self):
        d = self.run_seq(C.new_design(self.ctx, template="Post de evento"))
        self.assertEqual(C.apply("graphics.doc.selection", d, self.ctx)["ids"], [])    # sin lienzo, nada elegido
        img = C.apply("graphics.page.thumbnail", d, self.ctx, page=0, side=300)["image"]
        self.assertEqual(max(img["w"], img["h"]), 300)
        self.assertIn("counts", C.apply("graphics.doc.check", d, self.ctx))

    def test_reference_is_not_put_in_the_design(self):
        ctx = C.Ctx(cfg_dir=self.ctx.cfg_dir, uploads_dir=self.ctx.uploads_dir,
                    photo=lambda c, s: (_ for _ in ()).throw(C.ToolError("Solo referencia: no se pone.")))
        d = C.new_design(ctx, size="Instagram cuadrado")
        with self.assertRaises(C.ToolError) as e:
            C.apply("graphics.el.add_photo", d, ctx, source="subidos:playa.jpg")
        self.assertIn("referencia", str(e.exception))
        self.assertEqual(d["pages"][0]["elements"], [])

    def test_reference_from_references_board_is_refused(self):
        from unittest import mock
        d = C.new_design(self.ctx, size="Instagram cuadrado")
        with mock.patch.object(C, "is_reference", return_value=True):
            with self.assertRaises(C.ToolError) as e:
                C.apply("graphics.el.add_photo", d, self.ctx, source="subidos:playa.jpg")
            self.assertIn("Solo referencia", str(e.exception))
            self.assertEqual(C.uploads(d, self.ctx)["uploads"], [])

    def test_text_space(self):
        d = C.new_design(self.ctx, size="Instagram cuadrado")
        ph = C.apply("graphics.el.add_photo", d, self.ctx, source="subidos:playa.jpg", x=0, y=0, w=1080,
                     h=1080)["id"]
        out = C.apply("graphics.photo.text_space", d, self.ctx, id=ph)
        names = [z["zone"] for z in out["zones"]]
        self.assertEqual(len(names), len(C.ZONES))
        best = out["zones"][0]
        self.assertFalse(best["covers_subject"])
        self.assertNotEqual(best["zone"], "centro")
        self.assertIn(best["text_color"], ("#FFFFFF", "#05070F"))
        sky = next(z for z in out["zones"] if z["zone"] == "franja de arriba")
        self.assertEqual(sky["text_color"], "#05070F")                     # cielo claro: letra oscura
        with self.assertRaises(C.ToolError):
            C.apply("graphics.photo.text_space", d, self.ctx, id="nada")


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
        self.assertIn("text_contrast", rules)                              # medido sobre la página pintada
        self.assertEqual(rules["text_contrast"]["fix"]["tool"], "graphics.el.set_color")
        call("graphics.el.set_box", id=c, x=600)
        self.assertNotIn("text_outside", {x["rule"] for x in call("graphics.doc.check")["issues"]})


class BackdropTest(Base):
    """Contraste y fondo partido medidos sobre lo que hay de verdad detrás de las letras."""

    def test_text_over_a_photo_edge_and_its_fix(self):
        call("graphics.doc.new", size="Instagram cuadrado")
        call("graphics.el.add_shape", shape="rect", x=0, y=0, w=1080, h=500, fill="#1E3A5F")
        call("graphics.el.add_shape", shape="rect", x=0, y=500, w=1080, h=580, fill="#6B4A2B")
        t = call("graphics.el.add_text", text="Partido por la mitad", y=470, size=50, color="#FFFFFF")["id"]
        out = call("graphics.doc.check")
        split = [x for x in out["issues"] if x["rule"] == "text_split"]
        self.assertEqual([x["element"] for x in split], [t])
        fix = split[0]["fix"]
        self.assertEqual(fix["tool"], "graphics.el.set_box")
        call(fix["tool"], **fix["params"])
        self.assertNotIn("text_split", {x["rule"] for x in call("graphics.doc.check")["issues"]})

    def test_split_fix_keeps_the_order(self):
        call("graphics.doc.new", size="Instagram cuadrado")
        call("graphics.el.add_shape", shape="rect", x=0, y=500, w=1080, h=580, fill="#6B4A2B")
        t = call("graphics.el.add_text", text="Partido por la mitad", y=470, size=50, color="#FFFFFF")["id"]
        u = call("graphics.el.add_text", text="Debajo", y=600, size=40, color="#FFFFFF")["id"]
        for x in call("graphics.doc.check")["issues"]:
            if x["rule"] == "text_split" and x["element"] == t and x.get("fix"):
                call(x["fix"]["tool"], **x["fix"]["params"])
        d = call("graphics.doc.read")["document"]
        box = {e["id"]: e for e in d["pages"][0]["elements"]}
        self.assertLessEqual(box[t]["y"] + box[t]["h"], box[u]["y"] + 1)   # el título no pasa debajo del otro

    def test_contrast_over_a_photo(self):
        call("graphics.doc.new", size="Instagram cuadrado")
        call("graphics.el.add_photo", source="subidos:playa.jpg", x=0, y=0, w=1080, h=1080)
        t = call("graphics.el.add_text", text="Sobre el cielo", y=150, size=60, color="#FFFFFF")["id"]
        bad = {x["element"]: x for x in call("graphics.doc.check")["issues"] if x["rule"] == "text_contrast"}
        self.assertIn(t, bad)                                             # blanco sobre cielo claro
        self.assertEqual(bad[t]["fix"]["params"]["color"], "#05070F")

    def test_gradient_is_not_a_split(self):
        call("graphics.doc.new", size="Instagram cuadrado")
        call("graphics.el.add_photo", source="subidos:playa.jpg", x=0, y=0, w=1080, h=1080)
        call("graphics.el.add_text", text="Un cielo que aclara despacio", x=40, y=60, w=560, max_h=420, size=60,
             color="#05070F", align="left")                              # solo cielo, lejos del sol
        self.assertNotIn("text_split", {x["rule"] for x in call("graphics.doc.check")["issues"]})

    def test_thumbnail_has_no_white_line(self):
        build_card()
        img = call("graphics.page.thumbnail", page=1, side=1024)["image"]
        import base64
        import cv2
        a = cv2.imdecode(np.frombuffer(base64.b64decode(img["base64"]), np.uint8), cv2.IMREAD_COLOR)
        self.assertLess(int(a[-1].max()), 80)                             # la última fila, del fondo oscuro


def make_brand(cfg: str, dark_logo: bool = True, min_mm: float = 20.0, min_px: int = 120) -> dict:
    """Una marca sintética con su logotipo para fondos claros (tinta oscura) y, si se pide, el de fondos oscuros."""
    import brand_core.kit as BK
    import brand_core.model as BM
    import brand_core.store as BS
    import flow_assets as FA
    folder = os.path.join(cfg, "logos_prueba")
    os.makedirs(folder, exist_ok=True)
    b = BS.create(cfg, "Estudio Prueba")
    b["logos"] = []
    for name, ink, bg in (("logo-claro.png", (5, 7, 15), "light"), ("logo-oscuro.png", (255, 255, 255), "dark")):
        if bg == "dark" and not dark_logo:
            continue
        a = np.zeros((360, 1200, 4), np.uint8)                          # grande: 300 ppp en un cartel
        cv2.rectangle(a, (30, 30), (1170, 330), (*ink[::-1], 255), 18)
        cv2.putText(a, "EP", (450, 270), cv2.FONT_HERSHEY_SIMPLEX, 7.2, (*ink[::-1], 255), 24)
        p = os.path.join(folder, name)
        with open(p, "wb") as f:
            f.write(cv2.imencode(".png", a)[1].tobytes())
        lg = BM.new_logo(FA.asset_record(p, "file"), "principal", bg)
        lg["min"] = {"mm": min_mm, "px": min_px}
        b["logos"].append(lg)
    b = BS.save(cfg, b)
    BK.set_active(cfg, b["id"])
    return b


class LogoTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = os.path.join(self.tmp.name, "cfg")
        os.makedirs(self.cfg)

    def tearDown(self):
        self.tmp.cleanup()

    def ctx(self):
        return C.Ctx(cfg_dir=self.cfg)

    def test_lists_variants_with_their_background(self):
        make_brand(self.cfg)
        d = C.new_design(self.ctx(), size="Tarjeta de visita")
        out = C.apply("graphics.brand.logos", d, self.ctx())
        self.assertEqual(sorted(x["background"] for x in out["logos"]), ["dark", "light"])
        self.assertEqual({x["min_w"] for x in out["logos"]}, {20.0})          # en mm, la unidad del documento

    def test_picks_the_variant_for_the_background(self):
        b = make_brand(self.cfg)
        ids = {lg["background"]: lg["id"] for lg in b["logos"]}
        d = C.new_design(self.ctx(), size="Instagram cuadrado")
        out = C.apply("graphics.brand.add_logo", d, self.ctx(), place="top-left")
        self.assertEqual(out["logo"]["id"], ids["light"])
        self.assertEqual(out["background"], "light")
        self.assertGreaterEqual(out["element"]["w"], 120)
        self.assertEqual(out["element"]["source"], "brand:" + ids["light"])
        d2 = C.new_design(self.ctx(), size="Instagram cuadrado", background="#0B1020")
        out = C.apply("graphics.brand.add_logo", d2, self.ctx(), place="bottom-right")
        self.assertEqual(out["logo"]["id"], ids["dark"])
        el = out["element"]
        self.assertGreater(el["x"], 540)                                    # abajo a la derecha
        self.assertGreater(el["y"], 540)
        self.assertGreaterEqual(1080 - (el["x"] + el["w"]), out["clear_space"] - 0.5)   # su aire hasta el borde
        rules = {x["rule"] for x in C.apply("graphics.doc.check", d2, self.ctx())["issues"]}
        self.assertFalse(rules & {"logo_background", "logo_min_size", "logo_clear_space"})

    def test_never_recolors(self):
        import json
        make_brand(self.cfg, dark_logo=False)
        d = C.new_design(self.ctx(), size="Instagram cuadrado", background="#0B1020")
        before = json.dumps(d, sort_keys=True)
        with self.assertRaises(C.ToolError) as e:
            C.apply("graphics.brand.add_logo", d, self.ctx())
        self.assertIn("No se recolorea", str(e.exception))
        self.assertEqual(json.dumps(d, sort_keys=True), before)

    def test_minimum_size_and_no_brand(self):
        make_brand(self.cfg)
        d = C.new_design(self.ctx(), size="Tarjeta de visita")
        with self.assertRaises(C.ToolError) as e:
            C.apply("graphics.brand.add_logo", d, self.ctx(), w=10)
        self.assertIn("20", str(e.exception))
        out = C.apply("graphics.brand.add_logo", d, self.ctx())
        self.assertAlmostEqual(out["element"]["w"], 20.0, delta=0.2)        # el 18 % sería menos: el mínimo
        other = os.path.join(self.tmp.name, "otro")
        os.makedirs(other)
        with self.assertRaises(C.ToolError):
            C.apply("graphics.brand.add_logo", C.new_design(C.Ctx(cfg_dir=other), size="Instagram cuadrado"),
                    C.Ctx(cfg_dir=other))


class StyledTextTest(unittest.TestCase):
    def setUp(self):
        self.ctx = C.Ctx()
        self.d = C.new_design(self.ctx, size="Instagram cuadrado")
        self.t = C.apply("graphics.el.add_text", self.d, self.ctx, text="Gran apertura: 20% en todo", size=60,
                         color="#05070F")["id"]

    def runs(self):
        return [r for r in C.find(self.d, self.t)[1].get("runs") or []]

    def test_by_fragment_not_position(self):
        out = C.apply("graphics.el.style_text", self.d, self.ctx, id=self.t, fragment="20%", bold=True,
                      color="#C2185B", size=90)
        self.assertEqual(C.find(self.d, self.t)[1]["text"], "Gran apertura: 20% en todo")   # el texto no cambia
        styled = out["element"]["styled"]
        self.assertEqual([x["text"] for x in styled], ["20%"])
        self.assertEqual((styled[0]["b"], styled[0]["color"], styled[0]["size"]), (True, "#C2185B", 90.0))
        C.apply("graphics.el.style_text", self.d, self.ctx, id=self.t, fragment="gran apertura", italic=True)
        self.assertEqual([r["t"] for r in self.runs()], ["Gran apertura", ": ", "20%", " en todo"])
        self.assertTrue(self.runs()[0]["i"])

    def test_occurrences_and_errors(self):
        C.apply("graphics.el.set_text", self.d, self.ctx, id=self.t, text="sí, sí y sí")
        C.apply("graphics.el.style_text", self.d, self.ctx, id=self.t, fragment="sí", occurrence=2, bold=True)
        self.assertEqual([r["t"] for r in self.runs()], ["sí, ", "sí", " y sí"])
        for bad in ({"fragment": "no está", "bold": True},            # no está en el texto
                    {"fragment": "sí", "occurrence": 4, "bold": True},  # solo sale tres veces
                    {"fragment": "sí"}):                                # sin ningún estilo
            with self.assertRaises(C.ToolError):
                C.apply("graphics.el.style_text", self.d, self.ctx, id=self.t, **bad)
        C.apply("graphics.el.clear_text_styles", self.d, self.ctx, id=self.t)
        self.assertEqual(self.runs(), [])

    def test_contrast_of_a_styled_piece(self):
        C.apply("graphics.el.style_text", self.d, self.ctx, id=self.t, fragment="20%", color="#F2F2F2")
        bad = [x for x in C.apply("graphics.doc.check", self.d, self.ctx)["issues"] if x["rule"] == "text_contrast"]
        self.assertEqual(len(bad), 1)
        fix = bad[0]["fix"]
        self.assertEqual((fix["tool"], fix["params"]["fragment"]), ("graphics.el.style_text", "20%"))
        C.apply(fix["tool"], self.d, self.ctx, **fix["params"])
        self.assertNotIn("text_contrast", {x["rule"] for x in C.apply("graphics.doc.check", self.d, self.ctx)["issues"]})


class PhotoToolsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        cfg = os.path.join(self.tmp.name, "cfg")
        up = os.path.join(cfg, "diseños", "subidos")
        make_photo(up)
        self.ctx = C.Ctx(cfg_dir=cfg, uploads_dir=up)
        self.d = C.new_design(self.ctx, size="Instagram cuadrado")
        self.ph = C.apply("graphics.el.add_photo", self.d, self.ctx, source="subidos:playa.jpg", x=0, y=0,
                          w=1080, h=1080)["id"]

    def tearDown(self):
        self.tmp.cleanup()

    def el(self, eid):
        return C.find(self.d, eid)[1]

    def test_adjust(self):
        C.apply("graphics.photo.adjust", self.d, self.ctx, id=self.ph, bright=20, sat=-30)
        self.assertEqual(self.el(self.ph)["adj"], {"bright": 20, "sat": -30})
        C.apply("graphics.photo.adjust", self.d, self.ctx, id=self.ph, bright=0)
        self.assertEqual(self.el(self.ph)["adj"], {"sat": -30})
        with self.assertRaises(C.ToolError):
            C.apply("graphics.photo.adjust", self.d, self.ctx, id=self.ph)

    def test_shade_makes_white_text_readable(self):
        t = C.apply("graphics.el.add_text", self.d, self.ctx, text="Sobre el cielo", y=120, size=70,
                    color="#FFFFFF")["id"]
        rules = lambda: {x["rule"] for x in C.apply("graphics.doc.check", self.d, self.ctx)["issues"]
                         if x["element"] == t}
        self.assertIn("text_contrast", rules())
        out = C.apply("graphics.photo.shade", self.d, self.ctx, id=t, kind="gradient", opacity=0.75)
        solid, soft = (self.el(i) for i in out["ids"])                     # liso detrás del texto + fundido
        self.assertNotIn("grad", solid)
        self.assertEqual(soft["grad"]["angle"], 90.0)                       # desde arriba, el borde más cercano
        self.assertTrue(soft["grad"]["c2"].endswith("00"))                   # se funde a transparente
        self.assertEqual(solid["group"], soft["group"])
        tx = self.el(t)
        self.assertLessEqual(solid["y"], tx["y"])
        self.assertGreaterEqual(solid["y"] + solid["h"], tx["y"] + tx["h"])  # el texto, entero sobre lo liso
        els = self.d["pages"][0]["elements"]
        self.assertEqual(els.index(solid) + 1, els.index(tx))              # justo debajo del texto
        self.assertNotIn("text_contrast", rules())
        C.apply("graphics.photo.shade", self.d, self.ctx, id=t, kind="box", color="#FFFFFF", opacity=0.9)

    def test_cut_and_uncut(self):
        sh = C.apply("graphics.el.add_shape", self.d, self.ctx, shape="ellipse", x=140, y=140, w=800, h=800)["id"]
        C.apply("graphics.photo.cut", self.d, self.ctx, id=self.ph, shapes=sh)
        self.assertEqual(len(self.el(self.ph)["cuts"]), 1)
        self.assertNotIn(sh, [e["id"] for e in self.d["pages"][0]["elements"]])
        C.apply("graphics.photo.uncut", self.d, self.ctx, id=self.ph)
        self.assertIn(sh, [e["id"] for e in self.d["pages"][0]["elements"]])
        far = C.apply("graphics.el.add_shape", self.d, self.ctx, shape="rect", x=0, y=0, w=10, h=10)["id"]
        C.apply("graphics.el.set_box", self.d, self.ctx, id=self.ph, x=500, y=500, w=200, h=200)
        with self.assertRaises(C.ToolError):
            C.apply("graphics.photo.cut", self.d, self.ctx, id=self.ph, shapes=far)

    def test_remove_background_and_back(self):
        import masks as M
        logo = np.full((300, 300, 3), 250, np.uint8)
        cv2.circle(logo, (150, 150), 90, (40, 30, 200), -1)
        p = os.path.join(self.ctx.uploads_dir, "taza.png")
        with open(p, "wb") as f:
            f.write(cv2.imencode(".png", logo)[1].tobytes())
        e = C.apply("graphics.el.add_photo", self.d, self.ctx, source="subidos:taza.png")["id"]
        out = C.apply("graphics.photo.remove_background", self.d, self.ctx, id=e)
        self.assertEqual(out["method"], "color")
        el = self.el(e)
        self.assertTrue(el["path"].endswith(".png") and el["path"] != p)
        self.assertEqual(el["orig"], p)                                     # el original no se toca
        self.assertNotIn(os.sep, str(out))                                  # sin rutas en lo que vuelve
        C.apply("graphics.photo.restore_background", self.d, self.ctx, id=e)
        self.assertEqual(self.el(e)["path"], p)
        M.configure(os.path.join(self.tmp.name, "sin_modelos"))
        with self.assertRaises(C.ToolError) as err:
            C.apply("graphics.photo.remove_background", self.d, self.ctx, id=self.ph, method="person")
        self.assertIn("no está en este equipo", str(err.exception))
        self.assertFalse(os.path.exists(os.path.join(self.tmp.name, "sin_modelos", M.SEG_FILE)))   # nada bajado

    def test_logo_is_not_retouched(self):
        el = self.el(self.ph)
        el["brand"] = "logo"
        with self.assertRaises(C.ToolError):
            C.apply("graphics.photo.adjust", self.d, self.ctx, id=self.ph, bright=10)


class TemplateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = os.path.join(self.tmp.name, "cfg")
        up = os.path.join(self.cfg, "diseños", "subidos")
        make_photo(up)
        self.ctx = C.Ctx(cfg_dir=self.cfg, uploads_dir=up)

    def tearDown(self):
        self.tmp.cleanup()

    def test_slots_in_reading_order(self):
        out = C.apply("graphics.templates.slots", None, self.ctx, template="Post de evento")
        self.assertEqual([t["text"] for t in out["texts"]], ["Nombre del evento", "Fecha · Lugar"])
        self.assertEqual(out["texts"][0]["role"], "title")
        self.assertEqual(len(out["photos"]), 1)
        self.assertTrue(out["photos"][0]["empty"])
        with self.assertRaises(C.ToolError):
            C.apply("graphics.templates.slots", None, self.ctx, template="Post de eventos raro")

    def test_use_and_fill(self):
        d = C.new_design(self.ctx, size="Instagram vertical 4:5")
        C.apply("graphics.el.add_text", d, self.ctx, text="Esto se va")
        out = C.apply("graphics.page.use_template", d, self.ctx, template="Post de evento")
        self.assertNotIn("Esto se va", [e.get("text") for e in d["pages"][0]["elements"]])
        self.assertEqual(len(out["texts"]), 2)
        out = C.apply("graphics.page.fill", d, self.ctx, texts="Noche de jazz | Viernes 4 · Sala Azul\\n21:00",
                      photos="subidos:playa.jpg")
        self.assertEqual(out["filled"], 3)
        self.assertEqual([t["text"] for t in out["texts"]], ["Noche de jazz", "Viernes 4 · Sala Azul\n21:00"])
        self.assertFalse(out["photos"][0]["empty"])
        C.apply("graphics.page.fill", d, self.ctx, texts="- | Sábado 5")
        self.assertEqual(out["texts"][0]["text"], "Noche de jazz")

    def texts(self, d):
        return [e.get("text") for e in d["pages"][0]["elements"] if e.get("type") == "text" and not e.get("hidden")]

    def test_pages_asked_must_be_there(self):
        self.assertEqual(C.pages_asked("Un A4 de dos páginas: la primera…"), 2)
        self.assertEqual(C.pages_asked("Una presentación 16:9 de tres diapositivas"), 3)
        self.assertEqual(C.pages_asked("un cartel para el sábado 2"), 0)
        ctx = C.Ctx(cfg_dir=self.cfg, wanted="Un A4 de dos páginas: «Memoria 2026» y el índice.")
        d = C.new_design(ctx, size="A4 vertical")
        pages = [i for i in C.check(d, ctx)["issues"] if i["rule"] == "pages"]
        self.assertEqual([(i["severity"], i["fix"]["tool"]) for i in pages], [("error", "graphics.page.add")])
        C.apply("graphics.page.add", d, ctx)
        self.assertFalse([i for i in C.check(d, ctx)["issues"] if i["rule"] == "pages"])

    def test_painted_background_is_not_a_dpi_error(self):
        # El fondo que pinta PhootFlow (degradado suave) en un cartel A2: el modelo no puede arreglar su resolución
        # y antes paraba el encargo («no consigo dejar el diseño sin errores», 29-12-2026).
        d = C.new_design(self.ctx, size="Póster A2")
        C.apply("graphics.page.use_template", d, self.ctx, template="Equipo de la temporada")
        dpi = [i for i in C.check(d, self.ctx)["issues"] if i["rule"] == "dpi"]
        self.assertTrue(dpi)
        self.assertEqual({i["severity"] for i in dpi}, {"info"})

    def test_write_puts_title_and_every_line(self):
        d = C.new_design(self.ctx, template="Post de evento")             # 2 huecos: título y una línea
        out = C.apply("graphics.page.write", d, self.ctx, title="Noche de jazz",
                      lines="viernes 4 · 21:00\nSala Azul\n5 €")
        self.assertEqual(self.texts(d), ["Noche de jazz", "viernes 4 · 21:00\nSala Azul\n5 €"])
        self.assertEqual([p["text"] for p in out["placed"]][0], "Noche de jazz")
        errors = [i["rule"] for i in C.check(d, self.ctx)["issues"] if i["severity"] == "error"]
        self.assertEqual(errors, [])

    def test_write_hides_the_examples_it_did_not_fill(self):
        d = C.new_design(self.ctx, template="Flyer de servicios")
        out = C.apply("graphics.page.write", d, self.ctx, title="Bicis Cardo")
        self.assertEqual(self.texts(d), ["Bicis Cardo"])
        self.assertTrue(out["hidden"])
        self.assertTrue(all(e.get("hidden") for e in d["pages"][0]["elements"]
                            if e.get("type") == "text" and e.get("text") != "Bicis Cardo"))
        rules = {i["rule"] for i in C.check(d, self.ctx)["issues"]}
        self.assertNotIn("template_text", rules)

    def test_write_without_slots_adds_one_text(self):
        d = C.new_design(self.ctx, size="Instagram cuadrado")
        out = C.apply("graphics.page.write", d, self.ctx, lines="sábado 1\nPlaza Mayor")
        self.assertEqual(self.texts(d), ["sábado 1\nPlaza Mayor"])
        self.assertEqual(len(out["added"]), 1)
        with self.assertRaises(C.ToolError):
            C.apply("graphics.page.write", d, self.ctx)

    def test_fill_errors_change_nothing(self):
        import json
        d = C.new_design(self.ctx, template="Post de evento")
        before = json.dumps(d, sort_keys=True)
        for kw in ({"texts": "a | b | c"}, {"photos": "subidos:playa.jpg, subidos:playa.jpg"},
                   {"texts": "Hola", "photos": "subidos:no-existe.jpg"}, {}):
            with self.assertRaises(C.ToolError):
                C.apply("graphics.page.fill", d, self.ctx, **kw)
            self.assertEqual(json.dumps(d, sort_keys=True), before, kw)

    def test_keeps_the_brand(self):
        import brand_core.store as BS
        import brand_core.model as BM
        b = make_brand(self.cfg)
        b["colors"] = [BM._norm_color({"hex": "#0E7C66", "name": "Verde", "role": "primary"}),
                       BM._norm_color({"hex": "#F4EFE6", "name": "Crema", "role": "neutral"})]
        b.setdefault("typography", {})["families"] = [{"family": "Georgia", "role": "title", "license": "system"},
                                                       {"family": "Segoe UI", "role": "body", "license": "system"}]
        BS.save(self.cfg, b)
        ctx = C.Ctx(cfg_dir=self.cfg, uploads_dir=self.ctx.uploads_dir)
        d = C.new_design(ctx, template="Post de evento")
        fonts = {e["font"] for e in d["pages"][0]["elements"] if e["type"] == "text"}
        self.assertTrue(fonts & {"Georgia", "Segoe UI"}, fonts)
        plain = C.new_design(ctx, template="Post de evento", brand=False)
        self.assertNotEqual([e.get("font") for e in plain["pages"][0]["elements"]],
                            [e.get("font") for e in d["pages"][0]["elements"]])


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
        first = {x["rule"] for x in call("graphics.doc.check")["issues"] if x["element"] == ids["subtitle"]}
        self.assertEqual(first, {"text_split", "text_contrast"})          # el borrador: partido y se lee mal
        self.assertEqual(fix_from_check(), 2)                             # se arregla solo con lo que dice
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
