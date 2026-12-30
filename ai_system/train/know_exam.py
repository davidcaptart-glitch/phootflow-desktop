"""El examen de «conocer» (D-550): preguntas escritas a mano que **nunca** salen al entrenar, ni casi iguales.

Al menos 4 por módulo y 2 por espacio, más lo que sigue, comparar, lo que llegará, lo que PhootFlow no hace y encargos
de varios pasos propios (no los de `know_teacher.CHAINS`). Todo inventado: sin nombres de clientes, clubes ni personas
reales. `tests/test_ai_train_conocer.py` comprueba que el profesor las lleva a su sitio y que ninguna se parece a una
del entrenamiento.
"""
from __future__ import annotations

WHERE = {
    "library": ["¿dónde guardé las fotos del bautizo de marzo?", "busco el logo que usé en el folleto del gimnasio",
                "quiero tener a mano todo lo del proyecto de la panadería", "¿en qué diseños sale esta foto?"],
    "events": ["me han dado una tarjeta con 900 fotos de una comunión, ¿por dónde empiezo?",
               "quiero que todas las fotos de la fiesta tengan el mismo color",
               "necesito apartar las fotos movidas de la sesión", "quiero entregar la boda en dos tamaños y en blanco y negro"],
    "studio": ["tengo un RAW quemado en el cielo, ¿lo puedo salvar?", "quiero que la foto del paisaje tenga más contraste y color",
               "quiero quitar el ruido de una foto de noche", "quiero aplicar el mismo ajuste a diez retratos parecidos"],
    "edits": ["quiero borrar un poste que sale detrás de la novia", "quiero cambiar el cielo gris por uno azul",
              "quiero poner a la abuela en la foto de grupo, que no estaba", "quiero suavizar la piel sin que parezca plástico"],
    "graphics": ["tengo que hacer un flyer para una clase de yoga", "quiero una felicitación de navidad con una foto de la familia",
                 "necesito una historia de Instagram para anunciar rebajas", "quiero hacer la invitación del cumpleaños de mi hijo"],
    "vector": ["quiero un logotipo sencillo para una floristería", "tengo un dibujo a lápiz escaneado y lo quiero en trazos",
               "quiero diseñar unos iconos para una web", "necesito el escudo en un archivo que no pierda calidad al ampliarlo"],
    "fashion": ["quiero ver una camiseta blanca con un dibujo en el pecho", "quiero diseñar la equipación del equipo del barrio",
                "quiero comparar una sudadera en gris y en azul", "necesito la ficha para que el taller borde el logo"],
    "flow": ["quiero maquetar un libro de recetas", "necesito preparar una pancarta grande para un mitin",
             "quiero un catálogo de pisos con los datos de una hoja de cálculo", "quiero mandar el álbum a la imprenta sin errores"],
    "forms": ["quiero diseñar una caja con tapa que encaje", "necesito una pieza de recambio con medidas exactas",
              "quiero dibujar una estantería con sus medidas reales", "quiero sacar un archivo STEP para un taller"],
    "sculpt": ["quiero esculpir un dragón pequeño", "quiero hacer una figura de un muñeco para imprimir",
               "quiero dar forma a mano a una cara en 3D", "quiero esculpir un busto"],
    "render": ["quiero enseñar un modelo 3D con luz de estudio", "quiero una imagen del reloj como si fuera una foto",
               "quiero ver cómo queda la lámpara con acabado de cobre", "quiero sacar un giro de 360 grados de una botella"],
}
SPACE = {
    "accessory": ["hago carteras y cinturones de cuero", "quiero diseñar una línea de mochilas"],
    "automotive": ["trabajo en un concesionario y hago fotos de coches usados", "fotografío coches para anuncios"],
    "brand": ["quiero ordenar la identidad de una marca: logo, colores y letras", "me han encargado la identidad de una clínica, con su logo y sus colores"],
    "celebration": ["llevo bodas completas: fotos, álbum y entrega", "quiero preparar una comunión de principio a fin"],
    "dtf": ["tengo una impresora DTF y quiero aprovechar el film", "preparo transfers para camisetas"],
    "engraving": ["grabo nombres en llaveros de madera con láser", "tengo una cortadora láser y quiero grabar fotos"],
    "food": ["fotografío los platos de un restaurante", "hago fotos de tartas para una pastelería"],
    "footwear": ["quiero diseñar unas botas", "diseño calzado deportivo"],
    "illustration": ["quiero dibujar los personajes de un cómic", "hago ilustraciones de personajes para un juego"],
    "print3d": ["quiero imprimir en 3D una figura y que no falle", "tengo una impresora de resina y quiero preparar piezas"],
    "interior-design": ["quiero decorar un dormitorio y enseñarlo antes", "hago proyectos de interiorismo para clientes"],
    "jewelry": ["diseño pendientes y colgantes de oro", "quiero hacer una alianza personalizada"],
    "live": ["quiero enseñar las fotos en una pantalla durante la fiesta", "quiero que las fotos salgan al momento en el evento"],
    "nightlife": ["hago fotos de conciertos en salas pequeñas", "fotografío fiestas en discotecas"],
    "portrait": ["hago retratos de familia en mi estudio", "llevo sesiones de book para modelos"],
    "product": ["necesito fotos de mis velas para la tienda online", "hago fotos de productos para Amazon"],
    "real-estate": ["fotografío pisos para alquilar", "quiero que las fotos de las casas en venta se vean mejor"],
    "signage": ["quiero vinilar la furgoneta de reparto", "rotulo camiones de empresa"],
    "sports": ["llevo las fotos de un club de balonmano", "hago fotos de un equipo infantil toda la temporada"],
    "tattoo": ["tatúo y quiero preparar los diseños para la piel", "quiero ver un tatuaje en la pierna antes de hacerlo"],
}
NEXT = [("He acabado de revelar en Studio, ¿qué hago con las fotos ahora?", "Studio"),
        ("Tengo el logo en Vector, ¿a dónde lo llevo?", "Vector"),
        ("Ya está la sesión en Events, ¿qué viene después?", "Events"),
        ("Acabé la pieza en Forms, ¿y luego?", "Forms"),
        ("Terminé el diseño en Graphics, ¿qué más puedo hacer con él?", "Graphics"),
        ("Tengo la camiseta lista en Fashion, ¿y ahora?", "Fashion")]
COMPARE = [("¿Para retocar una foto uso Studio o Edits?", "Studio Edits"),
           ("¿Un cartel lo hago en Graphics o en Flow?", "Graphics Flow"),
           ("¿El logo, mejor en Vector o en Graphics?", "Vector Graphics"),
           ("¿Una pieza con medidas va en Forms o en Sculpt?", "Forms Sculpt")]
COMING = ["¿puedo editar el vídeo de la comunión con PhootFlow?", "quiero grabar un podcast y quitar el ruido",
          "quiero componer una canción para el vídeo", "quiero animar el logo para la intro del canal"]
OUT = ["¿me lo publicas en Facebook?", "hazme una imagen de un paisaje que no existe con IA",
       "tradúceme el menú al inglés", "¿me puedes imprimir y mandar 200 flyers?"]
# Encargos de varios pasos propios del examen: [(petición, [(qué, dónde)])].
CHAINS = [
    ("Diseña el logo del gimnasio y haz con él un cartel para la puerta.",
     [("diseñar el logo", "vector"), ("un cartel para la puerta", "graphics")]),
    ("Edita las fotos de la comunión y haz un álbum con las mejores.",
     [("editar las fotos de la comunión", "events"), ("maquetar un álbum", "flow")]),
    ("Haz el diseño del tatuaje y prepara el stencil.",
     [("hacer el dibujo en vectores", "vector"), ("preparar el stencil", "ws:tattoo")]),
    ("Diseña una caja y sácame una imagen realista de cómo queda.",
     [("diseñar una caja con sus medidas", "forms"), ("una imagen realista", "render")]),
]
