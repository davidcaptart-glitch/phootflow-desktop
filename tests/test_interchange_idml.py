"""IDML → FLOW (D-431) y la pieza común de lectura segura. Los IDML se escriben aquí, a mano, según la
especificación de Adobe: no se ha probado con archivos exportados por InDesign o Affinity."""
import os
import shutil
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: F401,E402

import numpy as np  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import flow_model as FM  # noqa: E402
import flow_text as FT  # noqa: E402
from interchange import idml_read as IR  # noqa: E402
from interchange import report as R  # noqa: E402
from interchange import safe as S  # noqa: E402

APP = QApplication.instance() or QApplication([])
NS = 'xmlns:idPkg="http://ns.adobe.com/AdobeInDesign/idml/1.0/packaging"'


def _pkg(tag, body):
    return f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<idPkg:{tag} {NS} DOMVersion="18.0">' \
           f'{body}</idPkg:{tag}>'


def _rect_path(l, t, r, b):
    pts = "".join(f'<PathPointType Anchor="{x} {y}" LeftDirection="{x} {y}" RightDirection="{x} {y}"/>'
                  for x, y in ((l, t), (l, b), (r, b), (r, t)))
    return (f'<Properties><PathGeometry><GeometryPathType PathOpen="false"><PathPointArray>{pts}'
            f'</PathPointArray></GeometryPathType></PathGeometry></Properties>')


def make_idml(path, links_dir=None, extra_spread="", stories=None, doctype=False, link_uri=None, extra_stories=None):
    """IDML de dos páginas enfrentadas A4 (595,276 × 841,89 pt): maestra con número de página, título y texto
    enlazado en dos marcos (uno por página), un rectángulo de color, una foto enlazada y una sombra."""
    W, H = 595.276, 841.89
    graphic = _pkg("Graphic",
                   '<Color Self="Color/Black" Model="Process" Space="CMYK" ColorValue="0 0 0 100" Name="Black"/>'
                   '<Color Self="Color/Paper" Model="Process" Space="CMYK" ColorValue="0 0 0 0" Name="Paper"/>'
                   '<Color Self="Color/Rojo" Model="Process" Space="RGB" ColorValue="200 30 40" Name="Rojo"/>'
                   '<Color Self="Color/Azul" Model="Spot" Space="CMYK" ColorValue="100 60 0 0" Name="Azul"/>'
                   '<Tint Self="Tint/Rojo50" BaseColor="Color/Rojo" TintValue="50"/>')
    styles = _pkg("Styles",
                  '<RootParagraphStyleGroup Self="u1">'
                  '<ParagraphStyle Self="ParagraphStyle/$ID/[No paragraph style]" Name="$ID/[No paragraph style]" '
                  'PointSize="12" Justification="LeftAlign"><Properties><AppliedFont type="string">Arial'
                  '</AppliedFont><Leading type="unit">14.4</Leading></Properties></ParagraphStyle>'
                  '<ParagraphStyle Self="ParagraphStyle/Cuerpo" Name="Cuerpo" PointSize="10" '
                  'Justification="LeftJustified" FillColor="Color/Black" SpaceAfter="6"><Properties>'
                  '<BasedOn type="object">ParagraphStyle/$ID/[No paragraph style]</BasedOn>'
                  '<AppliedFont type="string">Georgia</AppliedFont><Leading type="unit">13</Leading>'
                  '</Properties></ParagraphStyle>'
                  '<ParagraphStyle Self="ParagraphStyle/Titulo" Name="Título" PointSize="28" FontStyle="Bold" '
                  'FillColor="Color/Rojo" Justification="CenterAlign"><Properties>'
                  '<BasedOn type="object">ParagraphStyle/Cuerpo</BasedOn></Properties></ParagraphStyle>'
                  '</RootParagraphStyleGroup>'
                  '<RootCharacterStyleGroup Self="u2">'
                  '<CharacterStyle Self="CharacterStyle/$ID/[No character style]" Name="$ID/[No character style]"/>'
                  '<CharacterStyle Self="CharacterStyle/Destacado" Name="Destacado" FontStyle="Bold Italic" '
                  'FillColor="Color/Azul"/>'
                  '</RootCharacterStyleGroup>')
    prefs = _pkg("Preferences",
                 f'<DocumentPreference PageWidth="{W}" PageHeight="{H}" FacingPages="true" '
                 'DocumentBleedTopOffset="8.504" DocumentBleedBottomOffset="8.504" '
                 'DocumentBleedInsideOrLeftOffset="8.504" DocumentBleedOutsideOrRightOffset="8.504"/>'
                 '<MarginPreference ColumnCount="2" ColumnGutter="14.173" Top="56.693" Bottom="56.693" '
                 'Left="42.52" Right="42.52"/>')
    fonts = _pkg("Fonts", '<FontFamily Self="f1" Name="Georgia"><Font FontFamily="Georgia" Status="Installed"/>'
                          '</FontFamily><FontFamily Self="f2" Name="Fuente Rara">'
                          '<Font FontFamily="Fuente Rara" Status="NotAvailable"/></FontFamily>')
    # maestra: dos páginas (izquierda en x<0, derecha en x>0), número de página abajo en la derecha
    master = _pkg("MasterSpread",
                  '<MasterSpread Self="ms1" NamePrefix="A" BaseName="Maestra" ItemTransform="1 0 0 1 0 0">'
                  f'<Page Self="mp1" GeometricBounds="0 0 {H} {W}" ItemTransform="1 0 0 1 -{W} -{H / 2}"/>'
                  f'<Page Self="mp2" GeometricBounds="0 0 {H} {W}" ItemTransform="1 0 0 1 0 -{H / 2}"/>'
                  '<TextFrame Self="mtf" ParentStory="uNum" PreviousTextFrame="n" NextTextFrame="n" '
                  f'ItemTransform="1 0 0 1 0 0">{_rect_path(500, 380, 560, 400)}</TextFrame>'
                  '</MasterSpread>')
    s1 = _pkg("Spread",
              '<Spread Self="sp1" ItemTransform="1 0 0 1 0 0">'
              f'<Page Self="p1" AppliedMaster="ms1" GeometricBounds="0 0 {H} {W}" '
              f'ItemTransform="1 0 0 1 0 -{H / 2}"/>'
              '<TextFrame Self="tfT" ParentStory="uT" PreviousTextFrame="n" NextTextFrame="n" '
              f'ItemTransform="1 0 0 1 0 0">{_rect_path(42.52, -364, 552.76, -300)}</TextFrame>'
              '<TextFrame Self="tfA" ParentStory="uB" PreviousTextFrame="n" NextTextFrame="tfB" '
              f'ItemTransform="1 0 0 1 0 0">{_rect_path(42.52, -280, 552.76, -100)}</TextFrame>'
              '<Rectangle Self="r1" FillColor="Tint/Rojo50" StrokeColor="Swatch/None" StrokeWeight="0" '
              f'ItemTransform="1 0 0 1 0 0">{_rect_path(42.52, 0, 300, 200)}'
              '<Properties/><TransparencySetting><BlendingSetting Opacity="60"/>'
              '<DropShadowSetting Mode="Drop"/></TransparencySetting></Rectangle>'
              '<Rectangle Self="r2" ItemTransform="1 0 0 1 0 0" StrokeColor="Swatch/None">'
              f'{_rect_path(320, 0, 552.76, 200)}'
              '<Image Self="img1" ItemTransform="1 0 0 1 320 0">'
              f'<Link Self="lk1" LinkResourceURI="{link_uri or "file:/C:/Proyecto/Links/foto.png"}"/>'
              '</Image></Rectangle>'
              '<Oval Self="o1" FillColor="Color/Azul" StrokeColor="Color/Black" StrokeWeight="2" '
              f'ItemTransform="0.70710678 0.70710678 -0.70710678 0.70710678 200 300">'
              f'{_rect_path(-20, -10, 20, 10)}</Oval>'
              f'{extra_spread}'
              '</Spread>')
    s2 = _pkg("Spread",
              '<Spread Self="sp2" ItemTransform="1 0 0 1 0 0">'
              f'<Page Self="p2" AppliedMaster="ms1" GeometricBounds="0 0 {H} {W}" '
              f'ItemTransform="1 0 0 1 -{W} -{H / 2}"/>'
              f'<Page Self="p3" AppliedMaster="ms1" GeometricBounds="0 0 {H} {W}" '
              f'ItemTransform="1 0 0 1 0 -{H / 2}"/>'
              '<TextFrame Self="tfB" ParentStory="uB" PreviousTextFrame="tfA" NextTextFrame="n" '
              f'ItemTransform="1 0 0 1 0 0">{_rect_path(-552.76, -364, -42.52, 300)}</TextFrame>'
              '</Spread>')
    long_text = " ".join(["Texto de prueba que sigue en la página siguiente."] * 60)
    stories = stories or {
        "uT": '<Story Self="uT"><ParagraphStyleRange AppliedParagraphStyle="ParagraphStyle/Titulo">'
              '<CharacterStyleRange AppliedCharacterStyle="CharacterStyle/$ID/[No character style]">'
              '<Content>Revista de prueba</Content></CharacterStyleRange></ParagraphStyleRange></Story>',
        "uB": '<Story Self="uB"><ParagraphStyleRange AppliedParagraphStyle="ParagraphStyle/Cuerpo">'
              '<CharacterStyleRange AppliedCharacterStyle="CharacterStyle/$ID/[No character style]">'
              '<Content>Empieza aquí con </Content></CharacterStyleRange>'
              '<CharacterStyleRange AppliedCharacterStyle="CharacterStyle/Destacado">'
              '<Content>algo destacado</Content></CharacterStyleRange>'
              '<CharacterStyleRange AppliedCharacterStyle="CharacterStyle/$ID/[No character style]" '
              'PointSize="14"><Content> y más grande.</Content><Br/>'
              f'<Content>{long_text}</Content></CharacterStyleRange>'
              '<CharacterStyleRange AppliedCharacterStyle="CharacterStyle/$ID/[No character style]">'
              '<Properties><AppliedFont type="string">Fuente Rara</AppliedFont></Properties>'
              '<Content> Final.</Content></CharacterStyleRange></ParagraphStyleRange></Story>',
        "uNum": '<Story Self="uNum"><ParagraphStyleRange AppliedParagraphStyle="ParagraphStyle/Cuerpo">'
                '<CharacterStyleRange AppliedCharacterStyle="CharacterStyle/$ID/[No character style]">'
                '<Content><?ACE 18?></Content></CharacterStyleRange></ParagraphStyleRange></Story>',
    }
    stories = dict(stories, **(extra_stories or {}))
    head = '<!DOCTYPE x [<!ENTITY a "aaaa">]>' if doctype else ""
    dm = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>' + head +
          '<Document xmlns:idPkg="http://ns.adobe.com/AdobeInDesign/idml/1.0/packaging" DOMVersion="18.0" '
          'Self="d"><Layer Self="ly1" Name="Capa 1" Visible="true"/>'
          '<idPkg:Graphic src="Resources/Graphic.xml"/><idPkg:Fonts src="Resources/Fonts.xml"/>'
          '<idPkg:Styles src="Resources/Styles.xml"/><idPkg:Preferences src="Resources/Preferences.xml"/>'
          '<idPkg:MasterSpread src="MasterSpreads/MasterSpread_ms1.xml"/>'
          '<idPkg:Spread src="Spreads/Spread_sp1.xml"/><idPkg:Spread src="Spreads/Spread_sp2.xml"/>'
          + "".join(f'<idPkg:Story src="Stories/Story_{k}.xml"/>' for k in stories) + '</Document>')
    with zipfile.ZipFile(path, "w") as z:
        z.writestr(zipfile.ZipInfo("mimetype"), "application/vnd.adobe.indesign-idml-package")
        z.writestr("designmap.xml", dm)
        z.writestr("Resources/Graphic.xml", graphic)
        z.writestr("Resources/Fonts.xml", fonts)
        z.writestr("Resources/Styles.xml", styles)
        z.writestr("Resources/Preferences.xml", prefs)
        z.writestr("MasterSpreads/MasterSpread_ms1.xml", master)
        z.writestr("Spreads/Spread_sp1.xml", s1)
        z.writestr("Spreads/Spread_sp2.xml", s2)
        for k, v in stories.items():
            z.writestr(f"Stories/Story_{k}.xml", _pkg("Story", v))
    return path


class IdmlReadTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.tmp, "Links"))
        import cv2
        cv2.imwrite(os.path.join(self.tmp, "Links", "foto.png"), np.full((40, 60, 3), 128, np.uint8))
        self.path = make_idml(os.path.join(self.tmp, "revista.idml"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def read(self, **kw):
        return IR.read(self.path, **kw)

    def test_pages_sizes_and_layout(self):
        with open(self.path, "rb") as f:
            before = f.read()
        doc, rep = self.read()
        with open(self.path, "rb") as f:
            self.assertEqual(f.read(), before)          # el original no se toca
        FM.normalize(doc)
        self.assertEqual(len(doc["pages"]), 3)
        self.assertAlmostEqual(doc["w"] / doc["dpi"] * 25.4, 210.0, places=1)
        self.assertAlmostEqual(doc["h"] / doc["dpi"] * 25.4, 297.0, places=1)
        lay = doc["layout"]
        self.assertTrue(lay["spreads"])
        self.assertTrue(lay["first_right"])
        self.assertEqual(lay["columns"], 2)
        self.assertAlmostEqual(lay["bleed"] / doc["dpi"] * 25.4, 3.0, places=1)
        self.assertAlmostEqual(lay["margins"][0] / doc["dpi"] * 25.4, 20.0, places=1)
        self.assertEqual(doc["interchange"]["from"], "idml")

    def test_masters_and_page_number(self):
        doc, rep = self.read()
        self.assertEqual([m["name"] for m in doc["masters"]], ["A-Maestra · izquierda", "A-Maestra · derecha"])
        right = doc["masters"][1]
        num = [e for e in right["elements"] if e.get("type") == "text"]
        self.assertEqual(len(num), 1)
        self.assertIn("{pagina}", num[0]["text"])
        # la 1 es derecha (libro que empieza a la derecha), la 2 izquierda, la 3 derecha
        ids = [m["id"] for m in doc["masters"]]
        self.assertEqual([p["master"] for p in doc["pages"]], [ids[1], ids[0], ids[1]])
        self.assertIn("Número de página automático", [e.what for e in rep.entries(R.KEPT)])

    def test_threaded_story_and_styles(self):
        doc, rep = self.read()
        body = [s for s in doc["stories"].values() if s["text"].startswith("Empieza")]
        self.assertEqual(len(body), 1)
        s = body[0]
        self.assertEqual(len(s["frames"]), 2)
        pages = {i for i, pg in enumerate(doc["pages"]) for e in pg["elements"] if e["id"] in s["frames"]}
        self.assertEqual(pages, {0, 1})
        names = {p["name"] for p in FT.styles(doc)["para"]}
        self.assertTrue({"Cuerpo", "Título"} <= names)
        self.assertEqual(FT.para_style(doc, s["pstyle"])["name"], "Cuerpo")
        tit = next(p for p in FT.styles(doc)["para"] if p["name"] == "Título")
        cue = next(p for p in FT.styles(doc)["para"] if p["name"] == "Cuerpo")
        self.assertEqual(tit["based_on"], cue["id"])
        r = FT.resolve_para(doc, tit["id"])
        self.assertTrue(r["bold"])
        self.assertEqual(r["align"], "center")
        self.assertEqual(r["font"], "Georgia")                       # heredada de Cuerpo
        self.assertAlmostEqual(r["size"], 28 * doc["dpi"] / 72, delta=0.2)
        self.assertEqual(cue["align"], "justify")
        runs = s["runs"]
        dest = next(x for x in runs if x["t"] == "algo destacado")
        self.assertTrue(dest.get("b") and dest.get("i"))
        cs = FT.char_style(doc, dest["cs"])
        self.assertEqual(cs["name"], "Destacado")
        big = next(x for x in runs if x["t"].startswith(" y más grande"))
        self.assertAlmostEqual(big["k"], 1.4, places=3)
        self.assertEqual("".join(x["t"] for x in runs), s["text"])
        self.assertIn("Marcos de texto enlazados", [e.what for e in rep.entries(R.KEPT)])
        changed = {e.what for e in rep.entries(R.CHANGED)}
        self.assertIn("Sangrías y espacio entre párrafos", changed)
        self.assertIn("Tramos con otra fuente", changed)

    def test_without_root_paragraph_style(self):
        """Hay IDML (SimpleIDML, InDesign Server) sin el «[No paragraph style]» en Styles.xml: se abren igual."""
        import re
        import zipfile
        out = os.path.join(self.tmp, "sin_raiz.idml")
        with zipfile.ZipFile(self.path) as zi, zipfile.ZipFile(out, "w") as zo:
            for info in zi.infolist():
                data = zi.read(info.filename)
                if info.filename == "Resources/Styles.xml":
                    data = re.sub(rb'<ParagraphStyle Self="ParagraphStyle/\$ID/\[No paragraph style\]".*?</ParagraphStyle>',
                                  b"", data, flags=re.S)
                    self.assertNotIn(b"[No paragraph style]\" Name", data)
                zo.writestr(info, data)
        doc, rep = IR.read(out)
        names = {p["name"] for p in FT.styles(doc)["para"]}
        self.assertTrue({"[Sin estilo de párrafo]", "Cuerpo", "Título"} <= names)
        cue = next(p for p in FT.styles(doc)["para"] if p["name"] == "Cuerpo")
        tit = next(p for p in FT.styles(doc)["para"] if p["name"] == "Título")
        self.assertEqual(tit["based_on"], cue["id"])
        self.assertTrue(any(s["text"].startswith("Empieza") for s in doc["stories"].values()))

    def test_open_path_keeps_its_fill(self):
        """InDesign rellena los trazados abiertos (idml-to-pdf, open_path.idml): con relleno y sin trazo no desaparecen."""
        pts = "".join(f'<PathPointType Anchor="{x} {y}" LeftDirection="{x} {y}" RightDirection="{x} {y}"/>'
                      for x, y in ((0, 0), (100, 0), (100, 80)))
        geo = (f'<Properties><PathGeometry><GeometryPathType PathOpen="true"><PathPointArray>{pts}'
               f'</PathPointArray></GeometryPathType></PathGeometry></Properties>')
        extra = (f'<Polygon Self="op1" Name="Abierto" ItemTransform="1 0 0 1 -200 -300" FillColor="Color/Rojo" '
                 f'StrokeColor="Swatch/None" StrokeWeight="0">{geo}</Polygon>')
        self.path = make_idml(os.path.join(self.tmp, "abierto.idml"), extra_spread=extra)
        doc, rep = self.read()
        e = next(e for pg in doc["pages"] for e in pg["elements"] if e.get("name") == "Abierto")
        self.assertEqual(e["type"], "vector")
        self.assertEqual(e["paths"][0]["fill"].upper()[:7], "#C81E28")
        self.assertEqual(e["paths"][0]["stroke_w"], 0.0)

    def test_caps_frame_fill_and_pasted_inside(self):
        """Lo visto con basic_shapes y textframe (idml-to-pdf): mayúsculas y centrado del tramo y del párrafo, el fondo y
        el borde del marco de texto, y un grupo pegado dentro de un rectángulo."""
        story = ('<Story Self="uC"><ParagraphStyleRange AppliedParagraphStyle="ParagraphStyle/Cuerpo" '
                 'Justification="CenterAlign"><CharacterStyleRange AppliedCharacterStyle="CharacterStyle/$ID/'
                 '[No character style]" PointSize="18" Capitalization="AllCaps"><Content>Formas unidas</Content>'
                 '<Br/><Content>(segunda línea)</Content></CharacterStyleRange></ParagraphStyleRange></Story>')
        oval = f'<Oval Self="ov2" FillColor="Color/Azul" ItemTransform="1 0 0 1 0 0">{_rect_path(0, 0, 40, 40)}</Oval>'
        extra = (f'<TextFrame Self="tfC" ParentStory="uC" PreviousTextFrame="n" NextTextFrame="n" FillColor="Color/Rojo" '
                 f'StrokeColor="Color/Azul" StrokeWeight="4" ItemTransform="1 0 0 1 0 0">'
                 f'{_rect_path(42.52, 220, 300, 300)}</TextFrame>'
                 f'<Rectangle Self="rIn" StrokeColor="Swatch/None" ItemTransform="1 0 0 1 0 0">'
                 f'{_rect_path(320, 220, 400, 300)}<Group Self="gIn" ItemTransform="1 0 0 1 330 230">{oval}</Group>'
                 f'</Rectangle>')
        self.path = make_idml(os.path.join(self.tmp, "c.idml"), extra_spread=extra, extra_stories={"uC": story})
        doc, rep = self.read()
        s = next(s for s in doc["stories"].values() if s["text"].startswith("Formas"))
        self.assertEqual(s["text"], "Formas unidas\n(segunda línea)")
        self.assertTrue(s["over"].get("upper"))
        self.assertEqual(s["over"].get("align"), "center")
        self.assertAlmostEqual(s["over"]["size"], 18 * doc["dpi"] / 72, delta=0.2)
        self.assertFalse(any("k" in r for r in s.get("runs") or []))
        els = doc["pages"][0]["elements"]
        frame = next(e for e in els if e["id"] in s["frames"])
        self.assertTrue(frame["upper"])
        back = els[els.index(frame) - 1]                       # el fondo, justo debajo del texto
        self.assertEqual(back["type"], "shape")
        self.assertEqual(back["fill"].upper()[:7], "#C81E28")
        self.assertGreater(back["stroke_w"], 0)
        self.assertTrue(any(e.get("type") == "shape" and e.get("shape") == "ellipse" and e.get("group")
                            and abs(e["x"] / doc["dpi"] * 72 - 330) < 2 for e in els))
        self.assertIn("Objetos pegados dentro de un marco", {e.what for e in rep.entries(R.CHANGED)})

    def test_colors_shapes_and_effects(self):
        doc, rep = self.read()
        els = doc["pages"][0]["elements"]
        rect = next(e for e in els if e.get("type") == "shape" and e.get("shape") == "rect")
        self.assertEqual(rect["fill"], "#E48E94")          # rojo al 50 %
        self.assertAlmostEqual(rect["opacity"], 0.6)
        oval = next(e for e in els if e.get("shape") == "ellipse")
        self.assertAlmostEqual(oval["rot"], 45.0, places=2)
        k = doc["dpi"] / 72
        self.assertAlmostEqual(oval["w"], 40 * k, delta=0.5)
        self.assertAlmostEqual(oval["x"] + oval["w"] / 2, (200 - 0) * k, delta=0.5)
        self.assertAlmostEqual(oval["y"] + oval["h"] / 2, (300 + 841.89 / 2) * k, delta=0.5)
        self.assertEqual(doc["interchange"]["colors"]["Color/Azul"]["space"], "CMYK")
        failed = {e.what for e in rep.entries(R.FAILED)}
        self.assertIn("Sombras y efectos", failed)
        changed = {e.what for e in rep.entries(R.CHANGED)}
        self.assertIn("Tintas planas", changed)
        self.assertIn("Colores CMYK", changed)

    def test_linked_image_only_inside_folder(self):
        doc, rep = self.read()
        img = next(e for e in doc["pages"][0]["elements"] if e.get("type") == "image")
        self.assertTrue(img["path"].endswith("foto.png"))
        self.assertIn(img["asset"], doc["assets"])
        self.assertIn("Fotos enlazadas", [e.what for e in rep.entries(R.KEPT)])
        for uri in ("https://example.com/foto.png", "file:/C:/Windows/win.ini"):
            p = make_idml(os.path.join(self.tmp, "otra.idml"), link_uri=uri)
            doc, rep = IR.read(p)
            img = next(e for e in doc["pages"][0]["elements"] if e.get("type") == "image")
            self.assertEqual(img["path"], "")
            self.assertIn("Fotos que no están", [e.what for e in rep.entries(R.FAILED)])

    def test_missing_fonts(self):
        doc, rep = self.read(fonts={"Arial", "Georgia"})
        miss = next(e for e in rep.entries(R.CHANGED) if e.what == "Fuentes que faltan en este equipo")
        self.assertIn("Fuente Rara", miss.where)
        doc, rep = self.read()                                     # sin lista: lo que dice el IDML
        miss = next(e for e in rep.entries(R.CHANGED) if e.what == "Fuentes que faltan en este equipo")
        self.assertEqual(miss.where, ["Fuente Rara"])

    def test_report_text_and_note(self):
        doc, rep = self.read()
        txt = "\n".join(rep.lines())
        self.assertIn("CONSERVADO", txt)
        self.assertIn("NO SE HA PODIDO", txt)
        self.assertIn(IR.NOT_TESTED, rep.notes)
        d = rep.to_dict()
        self.assertEqual(d["format"], "IDML")
        self.assertGreater(d["counts"]["kept"], 0)
        self.assertFalse(rep.clean)

    def test_rejects_doctype_and_bad_zip(self):
        p = make_idml(os.path.join(self.tmp, "mala.idml"), doctype=True)
        with self.assertRaises(S.UnsafeFile):
            IR.read(p)
        bad = os.path.join(self.tmp, "no.idml")
        with open(bad, "wb") as f:
            f.write(b"esto no es un zip")
        with self.assertRaises(S.UnsafeFile):
            IR.read(bad)
        evil = os.path.join(self.tmp, "fuera.idml")
        with zipfile.ZipFile(evil, "w") as z:
            z.writestr("../fuera.txt", "x")
            z.writestr("designmap.xml", "<Document/>")
        with self.assertRaises(S.UnsafeFile):
            IR.read(evil)

    def test_flow_can_render_it(self):
        import flow_render as FR
        import graphics_engine as G
        doc, rep = self.read()
        FM.normalize(doc)
        cache = G.ImageCache()
        for i in range(len(doc["pages"])):
            out = os.path.join(self.tmp, f"p{i}.png")
            FR.export_raster(doc, i, out, cache, scale=0.1)
            self.assertTrue(os.path.getsize(out) > 0)


class FlowViewTest(unittest.TestCase):
    def test_open_idml_in_flow(self):
        import flow
        import flow_store as FS
        tmp = tempfile.mkdtemp()
        try:
            cfg = os.path.join(tmp, "cfg")
            os.makedirs(cfg)
            src = make_idml(os.path.join(tmp, "revista.idml"))
            v = flow.FlowView(cfg)
            seen = []
            doc = v.import_idml(src, show=seen.append)
            self.assertIs(v.doc, doc)
            self.assertEqual(len(doc["pages"]), 3)
            self.assertTrue(v.path.endswith(".pfflow") and os.path.exists(v.path))
            self.assertEqual(FS.read(v.path)["id"], doc["id"])
            self.assertEqual(seen[0].fmt, "IDML")
            self.assertTrue(os.path.exists(src))
            v.deleteLater()
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class SafeTest(unittest.TestCase):
    def test_entity_bomb_rejected(self):
        with self.assertRaises(S.UnsafeFile):
            S.parse_xml(b'<?xml version="1.0"?><!DOCTYPE l [<!ENTITY a "x">]><l>&a;</l>')

    def test_size_caps(self):
        tmp = tempfile.mkdtemp()
        try:
            p = os.path.join(tmp, "b.zip")
            with zipfile.ZipFile(p, "w", zipfile.ZIP_DEFLATED) as z:
                z.writestr("a.xml", b"0" * (S.MAX_ENTRY + 10))
            with S.SafeZip(p) as z, self.assertRaises(S.UnsafeFile):
                z.read("a.xml")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_report_groups(self):
        rep = R.Report("x", "IDML")
        rep.changed("Sombras", "sin ellas", where="página 1")
        rep.changed("Sombras", "sin ellas", where="página 2")
        rep.kept("Páginas", 3)
        es = rep.entries(R.CHANGED)
        self.assertEqual((es[0].count, es[0].where), (2, ["página 1", "página 2"]))
        self.assertEqual(rep.counts(), {"kept": 3, "changed": 2, "failed": 0})


if __name__ == "__main__":
    unittest.main()
