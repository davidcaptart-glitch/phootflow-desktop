"""Registro de JOYERÍA como espacio en desarrollo (D-355, D-358, D-366, D-368), sin Qt. Sin alta comercial: su derecho está reservado."""
from workspaces.registry import DEVELOPMENT, Workspace, register

JEWELRY = register(Workspace(
    id="jewelry",
    name="JOYERÍA",
    icon="crown",
    tip="Diseñar un anillo, revisar que se pueda fundir y preparar lo que necesita tu taller",
    grant="workspace.jewelry.access",
    product="WS-JEWELRY",
    requires=(),                 # usa FORMS y RENDER, que son de la versión gratuita y no necesitan derecho
    view="jewelry.view:JewelryView",
    keywords="joya joyeria anillo solitario alianza compromiso oro plata platino diamante piedra engaste garras chaton talla fundir",
    file_ext=".pfjewel",
    description="Un anillo eligiendo dibujos: talla, aro, engaste, piedra y metal. Avisa de lo que tu taller no puede hacer y dónde, "
                "y prepara las tres medidas, lo que cuesta en cada metal, las fotos y las fichas del taller y del cliente.",
    category="jewelry",
    status=DEVELOPMENT,
    spec="docs/joyeria_studio_arquitectura.md",
    workflows=(("design", "Diseño del anillo", DEVELOPMENT), ("check", "Revisar con los límites de tu taller", DEVELOPMENT),
               ("stones", "Piedras", DEVELOPMENT), ("cost", "Peso y coste", DEVELOPMENT), ("photos", "Fotos y vuelta en vídeo", DEVELOPMENT),
               ("deliver", "Entregar: cera y fichas", DEVELOPMENT)),
))
