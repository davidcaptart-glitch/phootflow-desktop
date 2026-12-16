"""Registro de REAL ESTATE STUDIO como Specialized Workspace (sin Qt: la vista se importa al abrirlo).

Sustituye su entrada planificada de `workspaces.catalog` (mismo id y código). Necesita STUDIO y EDITS; EVENTS
(lotes de la sesión), FLOW (galería y dossier) y GRAPHICS (fichas) se aprovechan si la licencia los tiene.
"""
import derechos as D
from realestate.model import EXT
from workspaces.registry import DEVELOPMENT, Workspace, register

REAL_ESTATE = register(Workspace(
    id="real-estate",
    name="REAL ESTATE STUDIO",
    icon="artboard",
    tip="Fotografía inmobiliaria: propiedades, HDR de horquillados y verticales corregidas",
    grant=D.WS_REAL_ESTATE_ACCESS,
    product="WS-REAL-ESTATE",
    requires=("studio", "edits"),
    view="realestate.view:RealEstateView",
    keywords="inmobiliaria inmueble propiedad piso casa chalet local oficina interior exterior hdr horquillado "
             "verticales perspectiva arquitectura alquiler venta agencia",
    file_ext=EXT,
    description="Fotografía inmobiliaria y presentación de propiedades: la propiedad como proyecto (datos "
                "verificados, fotos por estancia, originales intactos y versiones), fusión HDR y corrección de "
                "perspectiva; después staging virtual señalizado, galería y material comercial.",
    category="photography",
    status=DEVELOPMENT,
    optional_envs=("events", "flow", "graphics"),
    engines=("photo_develop", "layers_retouch", "photo_workflow", "hdr_merge", "perspective", "scene_ai",
             "document_store", "share_review", "document_layout"),
    spec="docs/real_estate_studio_arquitectura.md",
    workflows=(("property", "Propiedades y datos verificados", DEVELOPMENT),
               ("photos", "Fotografías por estancia", DEVELOPMENT),
               ("selection", "Selección y control de calidad", DEVELOPMENT),
               ("hdr", "HDR de horquillados", DEVELOPMENT),
               ("perspective", "Verticales, perspectiva y lente", DEVELOPMENT),
               ("lighting", "Ventanas, color y cielo", DEVELOPMENT),
               ("staging", "Amueblado virtual (señalizado)", "planned"),
               ("exteriors", "Exteriores y cielo", "planned"),
               ("plans", "Planos", "planned"),
               ("marketing", "Fichas y dossier", "planned"),
               ("gallery", "Galería y entrega", "planned")),
))
