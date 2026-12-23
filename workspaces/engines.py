"""Motores que un Specialized Workspace puede declarar como dependencia (sin Qt).

Un workspace no trae motores propios: usa los compartidos. Aquí está la lista de los que hay de verdad, con sus
módulos, y de los que todavía **faltan** (`missing`), para que un workspace pueda declarar que los necesita sin que
nadie crea que existen. `partial` = existe, pero no sirve tal cual a todos (vive dentro de un entorno, solo cubre
un caso…). Las pruebas comprueban que cada módulo listado existe y que los `missing` no listan ninguno.
"""
from __future__ import annotations

from dataclasses import dataclass

EXISTS, PARTIAL, MISSING = "exists", "partial", "missing"
ENGINE_STATES = (EXISTS, PARTIAL, MISSING)


@dataclass(frozen=True)
class Engine:
    id: str
    name: str
    state: str
    modules: tuple = ()
    note: str = ""


ENGINES = {e.id: e for e in (
    # ---------------------------------------------------------------- fotografía
    Engine("photo_workflow", "Flujo de sesiones de fotos (Events)", EXISTS,
           ("engine", "smartcrop", "styles", "session_setup", "session_presets", "dcp", "luts"),
           "Análisis, descarte, tipos de sesión, recorte inteligente, estilos, LUT y exportación por lotes."),
    Engine("people", "Personas (reconocimiento de caras)", EXISTS, ("people",)),
    Engine("scene_ai", "IA de escena y ojos", EXISTS, ("scene_ai", "eyes")),
    Engine("photo_develop", "Revelado no destructivo (Studio)", EXISTS, ("studio_engine", "masks")),
    Engine("layers_retouch", "Capas y retoque (Edits)", EXISTS, ("edits_engine", "edits_adjust"),
           "Incluye retrato automático, pintura, quitar fondo y transformación libre de 4 esquinas."),
    Engine("ai_enhance", "Mejorar y ampliar con IA, efectos", EXISTS, ("fx_engine",)),
    Engine("bokeh", "Desenfocar fondo y velocidad", EXISTS, ("bokeh",)),
    Engine("hdr_merge", "Varias tomas → una: HDR de horquillados y apilado de enfoque", EXISTS, ("stack",),
           "Agrupar series por EXIF, alinear (fase + ECC), radiancia con antifantasmas y tono local, o Mertens."),
    Engine("perspective", "Perspectiva y lente: verticales, horizontales, distorsión", EXISTS, ("perspective",),
           "Cámara virtual (H = K·R·K⁻¹), auto por líneas o guiada, recorte sin bordes y aviso de proporciones."),
    # ---------------------------------------------------------------- diseño
    Engine("graphics_layout", "Composición y plantillas (Graphics)", EXISTS, ("graphics_engine", "graphics_templates")),
    Engine("vector_geometry", "Geometría vectorial (Vector)", EXISTS,
           ("vector_model", "vector_geom", "vector_ops", "vector_bool", "vector_svg", "vector_render")),
    Engine("vector_drawing", "Dibujo: pincel vectorial, simetría, relleno", EXISTS,
           ("vector_brush", "vector_symmetry", "vector_fill")),
    Engine("vectorize", "Vectorizar (AI Core)", EXISTS, ("ai_core.vectorize",)),
    Engine("ai_jobs", "Cola de trabajos de IA (AI Core)", EXISTS, ("ai_core.jobs",)),
    Engine("brand", "Marca (colores, fuentes, logos)", EXISTS, ("brand_core",),
           "Marca única (brand_core): el kit de Graphics y las marcas de Flow la leen; una sola «aplicar marca»."),
    # ---------------------------------------------------------------- documentos, recursos y salida
    Engine("asset_management", "Biblioteca de recursos y vínculos", PARTIAL, ("flow_assets",),
           "Vive dentro de Flow; no escanea Fashion."),
    Engine("document_store", "Guardado, versiones y recuperación", PARTIAL, ("flow_store", "flow_history"),
           "Lo usa Flow; Fashion y Vector tienen el suyo."),
    Engine("document_layout", "Maquetación de documentos (Flow)", EXISTS, ("flow_model", "flow_text", "flow_merge")),
    Engine("share_review", "Galerías y revisión por Google Drive", EXISTS, ("flow_share", "drive"),
           "Sin probar con una cuenta real."),
    Engine("export", "Formatos de salida", EXISTS, ("export_formats",)),
    Engine("production", "Producción e imprenta (preflight, tintas técnicas, ICC)", PARTIAL, ("production",),
           "Trabaja sobre documentos de Flow; falta una orden de producción genérica."),
    # ---------------------------------------------------------------- 3D y prendas
    Engine("fashion_pattern", "Patrones y arte sobre piezas de prenda", EXISTS,
           ("fashion_pattern", "fashion_garments", "fashion_design")),
    Engine("viewer_3d", "Visor 3D (OpenGL)", PARTIAL, ("fashion_gl", "fashion_mesh"),
           "Vive en Fashion y solo muestra mallas de prendas generadas desde el patrón."),
    Engine("material", "Materiales visuales", PARTIAL, ("fashion_materials",), "Solo tejidos de prenda."),
    Engine("cloth_sim", "Caída de la tela", EXISTS, ("fashion_sim",)),
    # ---------------------------------------------------------------- impresión textil
    Engine("white_ink", "Máscara de tinta blanca (DTF)", EXISTS, ("dtf.white",),
           "Máscara aparte; el canal con nombre dentro del archivo espera a probarlo con un RIP."),
    Engine("halftone", "Semitono", EXISTS, ("dither", "dtf.white")),
    Engine("gang_sheet", "Hoja de montaje con colocación automática", EXISTS, ("dtf.sheet", "dtf.export"),
           "Coloca por cajas con giros de 90°, no por la forma del dibujo."),
    # ---------------------------------------------------------------- lo que falta (no hay módulos)
    Engine("warp", "Deformación por perspectiva y malla", MISSING, (),
           "Edits tiene la transformación de 4 esquinas de una capa; no hay motor común."),
    Engine("model_3d_import", "Importar modelos 3D (OBJ/GLB)", MISSING),
    Engine("product_scene", "Escena de producto e iluminación virtual", MISSING),
    Engine("laser_profiles", "Perfiles de material para láser", MISSING),
    Engine("ocr_bib", "Lectura de dorsales", MISSING),
    Engine("image_sales", "Venta de fotos", MISSING),
    Engine("workspace_context", "WORKSPACE CONTEXT ENGINE", MISSING, (),
           "Consumirá workspaces.registry.snapshot()."),
)}


def get(eid: str) -> Engine | None:
    return ENGINES.get(eid)
