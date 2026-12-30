"""GRAPHICS, VECTOR, EDITS y FLOW al pasar de noche a día (D-536): el trabajo y lo que se exporta no cambian, ni las muestras con colores del dibujo,
aunque sean justo los del tema; y lo que se queda dibujado en la ventana se rehace."""
import copy
import json
import os
import tempfile
import types
import unittest

import numpy as np
from PIL import Image
from PySide6.QtGui import QColor as GQColor, QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QTextEdit

import theme as T
import theme_live as TL
from tests.shell_frame_case import FrameCase, pump

# todos los colores del tema, los de noche y los de día: los que se cambian en la ventana
THEME_FIXED = ("COLORS",)
COLORS = sorted({c.upper() for n in T._NAMES for t in T.THEMES for c in [T.of(n, t)] if len(c) == 7})


def pixels(img) -> np.ndarray:
    img = img.convertToFormat(QImage.Format_ARGB32)
    return np.frombuffer(img.constBits(), np.uint8).copy()


class Look(FrameCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.dir = tempfile.mkdtemp()
        cls.photo = os.path.join(cls.dir, "foto.jpg")
        Image.new("RGB", (900, 600), (90, 120, 160)).save(cls.photo)

    def tearDown(self):
        TL.switch(T.NIGHT)
        pump()

    def same(self, doc, draw):
        """El documento y lo que sale de él, antes, de día y de vuelta."""
        was, img = json.dumps(doc(), sort_keys=True, default=str), draw()
        for look in (T.DAY, T.NIGHT):
            TL.switch(look)
            pump()
            self.assertEqual(json.dumps(doc(), sort_keys=True, default=str), was)
            self.assertTrue(np.array_equal(draw(), img), look)

    def test_vector(self):
        import vector_model as VM
        import vector_render as VR
        self.sh.switch("vector")
        v = self.sh.made("vector")
        d = VM.new_document(1200, 600, "Colores")
        for i, c in enumerate(COLORS):
            VM.layers(d)[0]["children"].append(VM.rect(i % 30 * 40, i // 30 * 40, 30, 30, 0, VM.style(fill=c, stroke=COLORS[-i])))
        d["swatches"] = list(COLORS)
        v.set_document(d, os.path.join(self.dir, "colores.pfvector"))
        pump()
        self.same(lambda: [v.doc, v.canvas.current_style], lambda: pixels(VR.render_image(v.doc, None, 1.0)))
        # lo de alrededor de la mesa y las muestras de los pinceles, con el aspecto de ahora
        import vector_studio as VST
        TL.switch(T.DAY)
        v.canvas.repaint()
        pump()
        img = v.canvas.grab().toImage()
        self.assertEqual(img.pixelColor(img.width() - 4, img.height() - 4).name(), T.PASTEBOARD.lower())
        b = v.findChild(VST.BrushPanel)
        fresh = VST.brush_sample(b.VB.PRESETS[b.VB.DEFAULT], 120, 26).toImage()
        self.assertTrue(np.array_equal(pixels(b.list.item(list(b.VB.PRESETS).index(b.VB.DEFAULT)).icon().pixmap(120, 26).toImage()), pixels(fresh)))

    def test_the_lists_do_not_touch_the_drawing(self):
        """Una fila que cambia de icono avisa como si la hubieras tocado: ni pone nombre, ni apaga efectos, ni añade pasos."""
        import vector_effects as VFX
        import vector_effects_ui as VEU
        import vector_model as VM
        self.sh.switch("vector")
        v = self.sh.made("vector")
        d = VM.new_document(400, 400, "Filas")
        kids = VM.layers(d)[0]["children"]
        for i in range(3):
            kids.append(VM.rect(i * 60, 10, 40, 40, 0, VM.style(fill="#FF0000", stroke=None)))
            kids[-1]["name"] = ""
        v.set_document(d, os.path.join(self.dir, "filas.pfvector"))
        v.canvas.set_selection([kids[0]["id"]])
        for k in ("shadow", "blur"):
            v.canvas.do("Efecto", lambda tx, k=k: VFX.add(tx, v.canvas.doc, [kids[0]["id"]], k))
        VFX.effects(VM.find(v.doc, kids[0]["id"])[0])[1]["on"] = False
        v._rebuild_tree()
        fx = v.findChild(VEU.EffectsPanel) or VEU.EffectsPanel(v)
        fx.refresh()
        pump()
        self.assertEqual((v._tree_built, fx.list.count()), (True, 2))
        was, steps = json.dumps(v.doc, sort_keys=True, default=str), len(v.history.undo_stack)
        for look in (T.DAY, T.NIGHT):
            TL.switch(look)
            pump()
            for row in range(2):
                fx.list.item(row).setForeground(GQColor(T.TEXT))
            self.assertEqual((json.dumps(v.doc, sort_keys=True, default=str), len(v.history.undo_stack)), (was, steps))

    def test_graphics(self):
        import graphics_engine as G
        import graphics_style as GS
        self.sh.switch("graphics")
        v = self.sh.made("graphics")
        d = G.design_from_preset("Instagram vertical 4:5")
        G.ensure_pages(d)
        d["elements"][:] = [G.text_el(d, "Hola", "title", color=COLORS[i]) for i in range(len(COLORS))]
        for e, c in zip(d["elements"], COLORS):
            e["fill"] = c
        G.sync_page(d)
        v.load_design(d)
        v.open_editor()
        v.rebuild(select=[d["elements"][0]["id"]])
        pump()
        brand = copy.deepcopy(v.brand)
        self.same(lambda: v.d, lambda: pixels(G.thumbnail(v.d, v.canvas.cache, 300)))
        self.assertEqual(v.brand, brand)
        TL.switch(T.NIGHT)
        made = [GS._swatch_icon(c, 16) for c in COLORS]           # una muestra: el color, el suyo; el borde, el del aspecto
        TL.switch(T.DAY)
        for c, ic in zip(COLORS, made):
            new = TL._again(ic, T.NIGHT).pixmap(16, 16).toImage()
            self.assertEqual((new.pixelColor(8, 8).name().upper(), new.pixelColor(0, 0).name().upper()), (c, T.EDGE_HOVER.upper()))

    def test_the_empty_slot_of_a_template_is_the_same(self):
        """Esa miniatura se guarda en el disco: no puede llevar los colores de la ventana, y su nombre se lee sobre cualquier papel."""
        import graphics_engine as G
        import graphics_versions_ui as GVU
        for paper in ("#FFFFFF", "#F3E6D8", "#101010"):
            d = G.design_from_preset("Instagram vertical 4:5")
            G.ensure_pages(d)
            d["bg"] = paper
            d["elements"].append(G.image_el(d))
            G.sync_page(d)
            shots = []
            for look in (T.NIGHT, T.DAY):
                TL.switch(look)
                shots.append(GVU.thumb(d, 300).toImage())
            self.assertTrue(np.array_equal(pixels(shots[0]), pixels(shots[1])))
            got = [shots[0].pixelColor(x, shots[0].height() // 2).lightness() for x in range(shots[0].width() // 4, shots[0].width() * 3 // 4)]
            self.assertGreater(max(got) - min(got), 90, paper)

    def test_the_elements_panel_is_repainted_without_the_network(self):
        """Iconos de un color, muestras de letra y huecos a la espera: con la tinta de ahora, y sin pedir nada a internet."""
        import graphics_elements as GE
        name = GE.QListWidgetItem(GE.QIcon(GE._name_pixmap("Letra", GE.QFont("Letra"))), "")
        wait = GE.QListWidgetItem(GE._blank(64, 64), "")
        w = GE.QListWidget()
        w.addItem(name)
        w.addItem(wait)
        TL.switch(T.DAY)
        fresh = (GE._name_pixmap("Letra", GE.QFont("Letra")), GE._blank(64, 64).pixmap(64, 64))
        for it, new in zip((name, wait), fresh):
            size = new.deviceIndependentSize().toSize()
            self.assertTrue(np.array_equal(pixels(it.icon().pixmap(size).toImage()), pixels(GE.QIcon(new).pixmap(size).toImage())))
        w.deleteLater()

        asked = []
        panel = types.SimpleNamespace(gen=3, items_by_key={"mdi:home": wait}, _icon_thumbs=lambda g, ids: asked.append((g, ids)))
        wait.setData(GE.Qt.UserRole, {"kind": "icon", "id": "mdi:home"})
        GE.ElementsPanel.theme_changed(panel)
        self.assertEqual(asked, [(3, ["mdi:home"])])

    def test_flow(self):
        import flow_model as FM
        import flow_render as FR
        import flow_store as FS
        import graphics_engine as G
        self.sh.switch("flow")
        v = self.sh.made("flow")
        doc = FM.new_document("Colores", FM.MULTIPAGE, w=300, h=300, unit="mm", pages=2)
        page = doc["pages"][0]
        for i, c in enumerate(COLORS):
            page["elements"].append(G.shape_el({"w": 300, "h": 300}, "rect", x=10 + i % 20 * 50, y=10 + i // 20 * 50, w=40, h=40, fill=c))
        v.load_doc(doc, FS.doc_path(v.cfg_dir, doc["id"]))
        v.set_page(0)
        v.canvas.sel = [page["elements"][0]["id"]]
        v.canvas.selection_changed.emit()
        pump()
        self.same(lambda: v.doc, lambda: pixels(FR.thumbnail(v.doc, 0, v.cache, 400)))
        v._swatch(v.p_fill, COLORS[0])
        css = v.p_fill.styleSheet()
        TL.switch(T.DAY)
        self.assertEqual(v.p_fill.styleSheet(), css)

    def test_flow_without_a_document_says_what_is_missing(self):
        from PySide6.QtWidgets import QMenu
        self.sh.switch("flow")
        v = self.sh.made("flow")
        v.go_home()
        self.on()
        m = QMenu()
        v.mc.fill_more(m)
        for text in ("Otras distribuciones para esta página…", "Abrir esta página en Graphics", "Márgenes y columnas…", "Exportar EPUB…"):
            v.home_hint.setText("")
            next(a for a in m.actions() if a.text() == text).trigger()
            self.assertIn(text.rstrip("…"), v.home_hint.text())
            self.assertIn("necesita un documento", v.home_hint.text())

    def test_edits(self):
        import edits_engine as EE
        self.sh.switch("edits")
        v = self.sh.made("edits")
        v.open_folder(self.dir)
        v.film.setCurrentRow(0)
        for _ in range(200):
            if v.base is not None:
                break
            QTest.qWait(30)
        lay = EE.add_layer(v.doc, "text", text="Hola", size=9, color=T.of("TEXT", T.NIGHT), x=.5, y=.5, anchor="mm")
        v.layer_id = lay["id"]
        v._commit("Texto")
        QTest.qWait(200)
        css = v.txt_color.styleSheet()
        self.assertIn(lay["color"], css)
        self.same(lambda: v.doc, lambda: np.zeros(1))
        TL.switch(T.DAY)
        self.assertEqual(v.txt_color.styleSheet(), css)

    def test_the_text_being_written_keeps_its_colour(self):
        import edits_text_ui as ETU
        import graphics_richtext_ui as GRT
        for c in (T.of("TEXT", T.NIGHT), T.of("INK", T.NIGHT)):
            box = GRT.RichTextBox({"text": "Hola", "color": c})
            other = GRT.RichTextBox({"text": ""})
            ETU._style(other, c)
            for look in (T.DAY, T.NIGHT):
                TL.switch(look)
                for b in (box, other):
                    self.assertIsInstance(b, QTextEdit)
                    self.assertIn(f"color: {c.lower()};", b.styleSheet())
                self.assertIn(T.EDGE_HOVER, box.styleSheet())
                self.assertIn(T.EDGE, other.styleSheet())


if __name__ == "__main__":
    unittest.main()
