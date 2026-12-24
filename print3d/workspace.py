"""Registro de IMPRESIÓN 3D como espacio en desarrollo (D-359), sin Qt. Sin alta comercial: su derecho está reservado."""
from workspaces.registry import DEVELOPMENT, PLANNED, Workspace, register

PRINT3D = register(Workspace(
    id="print3d",
    name="IMPRESIÓN 3D",
    icon="part3d",
    tip="Preparar piezas para imprimir en 3D: revisarlas, elegir la postura, ahorrar material y llenar la bandeja",
    grant="workspace.print3d.access",
    product="WS-PRINT3D",
    requires=(),
    view="print3d.view:Print3DView",
    keywords="impresion 3d imprimir impresora resina filamento stl 3mf bandeja cuba soportes vaciar hueco pla laminador",
    file_ext=".pfprint",
    description="Las piezas de FORMS, SCULPT o un archivo, listas para la impresora: qué puede fallar y dónde, tres posturas para "
                "elegir, vaciado con salida para la resina, y la bandeja colocada para abrirla en tu programa.",
    category="design_production",
    status=DEVELOPMENT,
    engines=("viewer_3d", "gang_sheet", "document_store"),
    spec="docs/impresion3d_studio_arquitectura.md",
    workflows=(("review", "Revisar y elegir la postura", DEVELOPMENT), ("save", "Ahorrar material", DEVELOPMENT),
               ("tray", "Bandeja y archivo para tu programa", DEVELOPMENT), ("result", "Resultado", PLANNED)),
    config_schema={"gap_mm": {"type": "float", "label": "Separación entre piezas (mm)", "default": 5.0}},
))
