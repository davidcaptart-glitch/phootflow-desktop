"""ACADEMY B4: las guías incluidas validan, están al día con su generador y solo citan lo que existe."""
import json
import os
import re
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

from academy import model as M  # noqa: E402
from academy import store as S  # noqa: E402
import crear_guias_academy as G  # noqa: E402

DIR = os.path.join(ROOT, "assets", "academy", "tutoriales")


class Guides(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = tempfile.mkdtemp()
        cls.store = S.Store(os.path.join(cls.d, "cfg"))
        cls.guides = [t for t in cls.store.tutorials() if cls.store.is_builtin(t["id"])]

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.d, ignore_errors=True)

    def test_count_and_no_problems(self):
        self.assertGreaterEqual(len(self.guides), 10)
        for t in self.guides:
            self.assertEqual(self.store.problems(t), [], t["id"])
            self.assertEqual(t["origin"], "incluida")
            self.assertTrue(t["summary"] and t["body_md"] and t["result"] and t["minutes"], t["id"])
            self.assertFalse(t["premium"])

    def test_files_match_generator(self):
        want = {t["id"]: t for t in G.build()}
        have = {}
        for name in os.listdir(DIR):
            with open(os.path.join(DIR, name), encoding="utf-8") as f:
                have[name[:-5]] = json.load(f)
        self.assertEqual(set(have), set(want), "ejecuta python tools/crear_guias_academy.py")
        for tid, t in want.items():
            self.assertEqual(have[tid], json.loads(json.dumps(t)), tid)

    def test_every_env_and_discipline_covered(self):
        envs = {e for t in self.guides for e in t["envs"]}
        self.assertTrue({"events", "studio", "edits", "graphics", "vector"} <= envs)
        self.assertTrue(M.search(self.guides, text="lightroom"))
        self.assertTrue(M.search(self.guides, text="retrato"))

    def test_graphics_keys_in_text_match_registry(self):
        """Las teclas que la guía de Graphics escribe son las del registro (si cambian, la guía miente)."""
        from actions import registry as R
        R.load_builtin()
        t = next(g for g in self.guides if g["id"] == "graphics-primer-diseno")
        for aid in t["actions"]:
            self.assertIsNotNone(R.get(aid), aid)
        body = t["body_md"]
        for aid, shown in (("graphics.tool.text", "**T**"), ("graphics.object.group", "Ctrl+G"),
                           ("graphics.arrange.front", "Ctrl+Mayús+]"), ("graphics.file.export", "Ctrl+E")):
            self.assertIn(shown, body)
            key = shown.strip("*").replace("Mayús", "Shift")
            self.assertIn(key, R.get(aid).keys, aid)

    def test_labels_exist_in_code(self):
        """Los nombres de menú y botón entre negritas que más se citan existen en el código."""
        src = ""
        for name in ("app.py", "review.py", "studio.py", "edits.py", "graphics.py", "vector.py",
                     "vector_canvas.py", "session_setup_ui.py", os.path.join("actions", "events.py")):
            with open(os.path.join(ROOT, name), encoding="utf-8") as f:
                src += f.read()
        for label in ("Abrir carpeta…", "¿Cómo editar esta sesión?", "Analizar", "Revisar", "Exportar",
                      "Procesar todo", "Guardar como perfil", "Recuperar sesión desde el ZIP", "Para reparar con IA",
                      "Proteger la piel", "Desenfocar fondo y velocidad", "Retoque de retrato en un clic",
                      "Quitar imperfecciones (automático)", "Transformación libre", "Armonizar",
                      "Diseñar con las fotos de la sesión…", "Versión ilustrada", "Retocar retratos",
                      "Cerrar huecos", "Generador de formas", "Unir", "Menos frente", "Intersecar", "Excluir"):
            self.assertIn(label, src, label)
        all_bold = {b for t in self.guides for b in re.findall(r"\*\*([^*]+)\*\*", t["body_md"])}
        self.assertIn("Proteger la piel", all_bold)

    def test_library_guide(self):
        """La guía de Library cita acciones registradas y botones que existen en `library_ui.py`."""
        from actions import registry as R
        R.load_builtin()
        t = next(g for g in self.guides if g["id"] == "library-todo-junto")
        for aid in t["actions"]:
            self.assertIsNotNone(R.get(aid), aid)
        with open(os.path.join(ROOT, "library_ui.py"), encoding="utf-8") as f:
            src = f.read()
        for label in re.findall(r"\*\*([^*]+)\*\*", t["body_md"]):
            self.assertIn(label, src, label)


    def test_fashion_guide(self):
        """La guía de Fashion cita acciones registradas (con su tecla) y botones que existen."""
        from actions import registry as R
        R.load_builtin()
        t = next(g for g in self.guides if g["id"] == "fashion-prenda-estampada")
        for aid in t["actions"]:
            self.assertIsNotNone(R.get(aid), aid)
        self.assertIn("Ctrl+S", R.get("fashion.file.save_version").keys)
        src = ""
        for name in ("fashion.py", "fashion_layout.py", "fashion_kit_ui.py", "graphics.py"):
            with open(os.path.join(ROOT, name), encoding="utf-8") as f:
                src += f.read()
        for label in re.findall(r"\*\*([^*]+)\*\*", t["body_md"]):
            if label != "enlazado":
                self.assertIn(label, src, label)
    def _check_guide(self, gid, files, skip=()):
        """Acciones registradas y cada negrita en el código de su módulo."""
        from actions import registry as R
        R.load_builtin()
        t = next(g for g in self.guides if g["id"] == gid)
        for aid in t["actions"]:
            self.assertIsNotNone(R.get(aid), aid)
        src = ""
        for name in files:
            with open(os.path.join(ROOT, name), encoding="utf-8") as f:
                src += f.read()
        for label in re.findall(r"\*\*([^*]+)\*\*", t["body_md"]):
            if label not in skip:
                self.assertIn(label, src, f"{gid}: {label}")

    def test_render_guide(self):
        files = ["render_view.py", "render_panels.py", os.path.join("actions", "render.py")]
        self._check_guide("render-primera-imagen", files)
        files += [os.path.join("render3d", "lights.py"), os.path.join("render3d", "glsl.py"), os.path.join("assets", "render3d", "luces.json"),
                  os.path.join("assets", "render3d", "materiales.json"), "studio.py"]
        for gid in ("tres-luces", "sol-ventana-hojas", "encuadre-enfoque", "metal", "textura-tamano-real", "a-studio-cine", "foto-detras", "tus-materiales", "por-dentro", "acabados-web"):
            self._check_guide("render-" + gid, files, skip=("Volver a RENDER",))      # el nombre del módulo lo pone Studio

    def test_forms_guides(self):
        """Los botones de las guías de FORMS que se han hecho en el programa (`tests/test_forms_guides.py`)."""
        files = [f for f in os.listdir(ROOT) if f.startswith("forms_") and f.endswith(".py")] + [os.path.join("render3d", "views.py"), os.path.join("actions", "forms.py")]
        for gid in ("medidas-con-nombre", "pomo-torneado", "nombre-en-redondo", "chapa-a-dxf", "pieza-a-medida", "maceta", "bote-con-tapa", "dos-engranajes"):
            self._check_guide("forms-" + gid, files)

    def test_dtf_guide(self):
        self._check_guide("dtf-primera-plancha", [os.path.join("dtf", f) for f in (
            "view.py", "prep_ui.py", "white_ui.py", "sheet_ui.py", "cut_ui.py", "preflight_ui.py", "export_ui.py")] + ["fashion.py"])

    def test_engraving_guide(self):
        self._check_guide("engraving-archivo-laser", [os.path.join("engraving", f) for f in ("view.py", "laser_page.py")])

    def test_illustration_guide(self):
        self._check_guide("ilustracion-primer-personaje", [os.path.join("illustration", f) for f in ("view.py", "paint_page.py", "figure.py", "model_page.py", "tracing.py")])

    def test_print3d_guide(self):
        self._check_guide("print3d-primera-bandeja", [os.path.join("print3d", f) for f in ("view.py", "pages.py", "tray_ui.py", "result_ui.py", "cards_ui.py")])

    def test_jewelry_guide(self):
        self._check_guide("joyeria-primer-anillo", [os.path.join("jewelry", f) for f in ("view.py", "pages.py", "shop.py", "cost_page.py", "photos_page.py", "photos.py", "deliver_page.py", "hand_page.py")])

    def test_tattoo_guide(self):
        self._check_guide("tattoo-del-dibujo-a-la-piel", [os.path.join("tattoo", f) for f in ("view.py", "designer.py", "try3d.py", "model_ui.py", "sheet_ui.py")])
        body = next(g for g in self.guides if g["id"] == "tattoo-del-dibujo-a-la-piel")["body_md"]
        self.assertIn("persona adulta", body)
        self.assertIn("privado", body)

    def test_fashion_sizes_guide(self):
        self._check_guide("fashion-tallas-coleccion", ("fashion.py", "fashion_layout.py", "fashion_collection_ui.py"),
                          skip=("más lejos del cuello",))

    def test_brand_guide(self):
        self._check_guide("brand-marca-en-todo", ["brand_panel.py", "brand_mine_ui.py", "graphics.py",
                                                  os.path.join("brand_studio", "mockups_ui.py"),
                                                  os.path.join("brand_studio", "view.py"),
                                                  os.path.join("brand_core", "mockups.py")])

    def test_portrait_guide(self):
        self._check_guide("portrait-sesion-completa", [os.path.join("portrait", f) for f in (
            "view.py", "delivery_view.py", "privacy_view.py")])

    def test_signage_guide(self):
        """El recorrido entero se sigue de verdad en `tests/test_signage_pages.py` (clase `Revision`)."""
        self._check_guide("signage-rotular-una-furgoneta", [os.path.join("signage", f) for f in os.listdir(os.path.join(ROOT, "signage"))
                                                            if f.endswith(".py")])

    def test_photo_space_guides(self):
        """Los espacios de foto: cada negrita es un botón o una sección de verdad, y ninguna propone usar caras salvo
        SPORTS (D-348), que dice que viene encendido, que todo queda en el equipo y cómo decir que no a alguien."""
        for gid, folder, extra in (("celebration-boda-completa", "celebration", ()),
                                   ("nightlife-noche-completa", "nightlife", ()),
                                   ("sports-club-y-partidos", "sports", ()),
                                   ("product-fotos-para-la-tienda", "product", ()),
                                   ("inmobiliaria-plano-ficha-entrega", "realestate", ()),
                                   ("inmobiliaria-fotos-hdr-luz", "realestate", ()),
                                   ("comida-foto-de-carta", "food", ())):
            self._check_guide(gid, [os.path.join(folder, f) for f in os.listdir(os.path.join(ROOT, folder))
                                    if f.endswith(".py")] + list(extra))
            body = next(g for g in self.guides if g["id"] == gid)["body_md"].lower()
            if folder == "sports":
                for x in ("viene encendido", "solo en este equipo", "**no reconocer**"):
                    self.assertIn(x, body)
            else:
                self.assertNotIn("caras", body, gid)
        self._check_guide("papelera-recuperar", ("app.py", os.path.join("celebration", "view.py"),
                                                 os.path.join("sports", "view.py")))

    def test_team_series_guide(self):
        """La guía de la serie cita los botones que existen en la banda y en «Aplicar a todos»."""
        g = next(t for t in self.guides if t["id"] == "graphics-cartel-por-equipo")
        with open(os.path.join(ROOT, "team_series_style_ui.py"), encoding="utf-8") as f:
            src = f.read()
        with open(os.path.join(ROOT, "team_series_ui.py"), encoding="utf-8") as f:
            src += f.read()
        for label in ("Solo en este", "Volver a la serie", "Aplicar a todos…", "Dejarlo como está", "Igualarlo",
                      "Deshacer todo", "Bajar el alto", "Bajarla un poco", "Dejarla", "QUÉ SE LLEVA",
                      "Añadir equipo…", "Recortar varias…", "Poner al día los carteles", "Estilo de todos",
                      "Degradado", "Ver y aplicar a todos…", "Volver al de antes", "Volver al de todos",
                      "Guardar este estilo…", "Los del club que lo use", "Siempre estos", "Usar este",
                      "Estilos guardados ▾", "Letra ×", "Alto %", "Hueco", "Mover %"):
            self.assertIn(label, src, label)
            self.assertIn(label, g["body_md"], label)

    def test_packs_guide(self):
        """Jornada de partido (D-406): cada negrita existe y dice lo del dorsal y que nada se publica solo."""
        self._check_guide("packs-jornada-de-partido", [os.path.join("packs", "view.py"),
                                                        os.path.join("sports", "view.py"), "graphics.py"],
                          skip=("Grada", "Crónica", "Retro", "Minimalista", "Cantera"))
        body = next(g for g in self.guides if g["id"] == "packs-jornada-de-partido")["body_md"]
        for x in ("solo con su dorsal", "Nada se publica en redes por ti", "nunca se pisa"):
            self.assertIn(x, body)

    def test_studio_export_guide(self):
        from actions import registry as R
        self._check_guide("studio-exportar-fotos", ("studio.py",))
        self.assertIn("Ctrl+E", R.get("studio.file.export").keys)

    def test_forms_guide(self):
        """Los pasos se siguen de verdad en `tests/test_forms_view.py` (`test_the_academy_guide_can_be_followed`)."""
        from actions import registry as R
        self._check_guide("forms-pieza-roscada", ("forms_panels.py", "forms_hole_card.py", "forms_view.py", "forms_sketch_start.py", "forms_sketch_card.py"))
        for aid, key in (("draw.rect", "R"), ("volume.push", "P"), ("finish.chamfer", "Shift+C"), ("file.save_version", "Ctrl+S"),
                         ("file.export", "Ctrl+E"), ("edit.undo", "Ctrl+Z")):
            self.assertIn(key, R.get("forms." + aid).keys, aid)

    def test_sculpt_guide(self):
        """Los pasos se siguen de verdad en `tests/test_sculpt_view.py` (`test_la_guia_de_academy_se_puede_seguir`)."""
        from actions import registry as R
        self._check_guide("forms-conjunto-peso-render", ("forms_panels.py", "forms_assembly_panels.py", "forms_materials_ui.py", "forms_open.py", "render_panels.py"))
        self._check_guide("sculpt-dibujo-a-figura", ("sculpt_panels.py", "sculpt_view.py", os.path.join("sculpt", "shapes.py")), skip=("cada cosa en su capa",))
        for gid in ("cabeza-volumenes", "color-vida", "malla", "a-impresora", "cara", "manga-pliegues", "pelo-mechones", "unas-dientes-mascara", "formas-basicas", "textura", "separar-doblar-restar"):
            self._check_guide("sculpt-" + gid, ("sculpt_texture_card.py", "sculpt_line_card.py", "sculpt_warp_card.py", "sculpt_join_card.py", os.path.join("sculpt", "shapes.py"), os.path.join("sculpt", "texture.py"), "sculpt_panels.py", "sculpt_view.py", "sculpt_color_ui.py", os.path.join("actions", "sculpt.py"),
                                                *(os.path.join("print3d", f) for f in ("view.py", "pages.py", "tray_ui.py"))),
                              skip=("Aristas y huecos",))     # en pantalla, en mayúsculas en el marco de siempre
        for aid, key in (("file.vector", "Ctrl+I"), ("brush.symmetry", "X"), ("mesh.subdivide", "Shift+D"), ("mesh.remesh", "Ctrl+R"),
                         ("brush.bigger", "]"), ("brush.smaller", "["), ("file.save_version", "Ctrl+S"), ("file.export", "Ctrl+E"),
                         ("edit.undo", "Ctrl+Z")):
            self.assertIn(key, R.get("sculpt." + aid).keys, aid)

    def test_flow_guides(self):
        files = ("flow.py", "flow_story_ui.py", "flow_story.py", "flow_extras.py", "flow_layout.py",
                 "flow_templates.py", "flow_share.py", "flow_albums_ui.py", os.path.join("actions", "flow.py"))
        self._check_guide("flow-primer-album", files)
        self._check_guide("flow-album-laboratorio", files)
        self._check_guide("flow-catalogo-csv", files, skip=("CSV o Excel", "una"))
        self._check_guide("flow-revision-cliente", files, skip=("tu",))
        self._check_guide("flow-carteleria", files + ("flow_panels_ui.py",))
        self.assertIn("Ctrl+E", __import__("actions.registry", fromlist=["x"]).get("flow.file.export").keys)

    def test_references_guide(self):
        self._check_guide("referencias-tablero-calco", ("references_ui.py", "references_calco.py", "library_ui.py",
                                                       os.path.join("assets", "library", "tipos_entidad.json")),
                          skip=("todas",))

    def test_vector_textpath_symbols_guide(self):
        from actions import registry as R
        R.load_builtin()
        self.assertIn("L", R.get("vector.tool.ellipse").keys)
        self.assertIn("V", R.get("vector.tool.select").keys)
        self.assertIn("Ctrl+D", R.get("vector.edit.duplicate").keys)
        self._check_guide("vector-texto-trazado-simbolos",
                          ("vector.py", "vector_hooks.py", "vector_symbols_ui.py", os.path.join("actions", "vector.py")),
                          skip=("L", "V", "todas"))

    def test_vector_warp_weave_pattern_guide(self):
        self._check_guide("vector-deformar-patron-entrelazar",
                          ("vector.py", "vector_hooks.py", "vector_warp_ui.py", os.path.join("actions", "vector.py")))

    def test_history_guide(self):
        from actions import registry as R
        R.load_builtin()
        self.assertIn("Ctrl+Alt+Z", R.get("shell.history.toggle").keys)
        self._check_guide("historial-ramas", ("history_ui.py",))

    def test_shortcuts_guide(self):
        self._check_guide("atajos-pantalla-preparada", ("shell_shortcuts_ui.py", "shell_shortcuts.py", "shell_wiring.py", "shell_bars.py", "app.py",
                                                       "ai_mode.py", "shell_panes.py"), skip=("Volver a…",))


if __name__ == "__main__":
    unittest.main()
