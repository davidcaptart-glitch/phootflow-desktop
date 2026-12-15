"""Registro de PRODUCT STUDIO como Specialized Workspace (sin Qt: la vista se importa al abrirlo).

Sustituye su entrada planificada de `workspaces/catalog.py` (mismo id y código); lo que no se declara aquí
(esquema de configuración, propuesta de productos…) se toma de allí.
"""
import derechos as D
from product.model import EXT
from workspaces.registry import DEVELOPMENT, Workspace, register

PRODUCT = register(Workspace(
    id="product",
    name="PRODUCT STUDIO",
    icon="image",
    tip="Fotografía de producto: proyectos, productos, fotos, revelado y retoque; escenas y ecommerce en camino",
    grant=D.WS_PRODUCT_ACCESS,
    product="WS-PRODUCT",
    requires=("studio", "edits"),
    view="product.view:ProductView",
    keywords="producto catalogo tienda ecommerce bodegon packaging fondo blanco sku variante marca coleccion",
    file_ext=EXT,
    description="Fotografía y producción visual de producto: proyectos con marca, cliente y colección, productos "
                "con variantes y fotos, revelado en Studio y retoque en Edits; escenas, iluminación virtual y "
                "ecommerce en las fases siguientes.",
    category="photography",
    status=DEVELOPMENT,
    optional_envs=("graphics", "flow"),
    engines=("photo_develop", "layers_retouch", "asset_management", "document_store", "bokeh", "ai_enhance",
             "graphics_layout", "export", "product_scene"),
    spec="docs/product_studio_arquitectura.md",
    workflows=(("projects", "Proyectos y productos", DEVELOPMENT), ("photos", "Importar fotos", DEVELOPMENT),
               ("develop", "Revelado y retoque (Studio y Edits)", DEVELOPMENT),
               ("cutout", "Fondo y sombra de catálogo", "planned"), ("scene", "Escenas y fondos", "planned"),
               ("virtual_light", "Iluminación virtual", "planned"),
               ("ecommerce", "Recursos para tienda online", "planned"), ("variants", "Variantes", "planned"),
               ("viewer_3d", "Visualización 3D", "planned"), ("catalogs", "Mockups y catálogos", "planned")),
))
