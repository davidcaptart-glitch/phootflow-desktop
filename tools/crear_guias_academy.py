"""Genera las guías incluidas de ACADEMY (`assets/academy/tutoriales/*.json`).

Solo describen funciones que ya existen; cada botón, menú y tecla se comprobó en el código. Al cambiar una
función, cambia aquí su guía y vuelve a ejecutar:  python tools/crear_guias_academy.py
Las pruebas (`tests/test_academy_guides.py`) comprueban que validan contra categorías, entornos y acciones.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from academy import model as M  # noqa: E402

OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "academy", "tutoriales")
CREATED = 1797292800.0   # 15/12/2026: fija, para que regenerar no cambie los archivos

GUIDES = [
    dict(id="events-sesion-completa", title="Editar una sesión de eventos de principio a fin",
         envs=["events"], categories=["fotografia.eventos"], level="inicial", minutes=10,
         techniques=["edición por lotes", "selección", "exportación"], programs=["Lightroom"],
         summary="Abrir la carpeta, decir cómo quieres editarla, analizar, revisar y exportar: el flujo básico de Events.",
         result="Las fotos conservadas en Entrega/Color y Entrega/Blanco y negro, con los descartes apartados.",
         body_md="""## Antes de empezar
Ten la tarjeta copiada en una carpeta del disco. Events **nunca borra ni mueve nada al analizar**: los
originales se quedan donde están.

## 1. Abrir la carpeta
Pulsa **Abrir carpeta…** (Ctrl+O) y elige la carpeta de la sesión. Con una sesión nueva aparece el panel
**¿Cómo quieres editar esta sesión?**: elige el tipo (boda, comunión, fiesta, deporte… o *Automático* para que
la IA lo detecte), el recorte, el B/N y qué exportar. Puedes volver a él cuando quieras con
**¿Cómo editar esta sesión?** de la barra lateral (Ctrl+Mayús+E).

## 2. Analizar
**1 Analizar** hace una pasada rápida (≈1 s por foto): exposición, giro, nitidez, caras, ojos cerrados,
repetidas y el recorte sugerido. Marca descartes, pero **no mueve ni borra nada**.

## 3. Revisar
**2 Revisar** abre la revisión foto a foto (se guarda sola). Lo básico:
- **A** conservar, **R** descartar, **F** favorita (★).
- **C** ajustar el recorte, **B** pasar a blanco y negro, **I** mejorar con IA.
- Flechas izquierda y derecha para moverte.

## 4. Exportar
**3 Exportar** revela a resolución completa las conservadas. El panel de progreso dice cuánto queda y
puedes seguir trabajando. Si lo prefieres, el botón del rayo, **Procesar todo**, hace los tres pasos sin parar.

## Consejo
El trabajo se guarda en `<salida>/.phootflow/`: si cierras a medias, al volver a abrir la carpeta se reanuda.
"""),
    dict(id="events-revision-rapida", title="Revisar rápido con el teclado",
         envs=["events"], categories=["fotografia.eventos"], level="inicial", minutes=5,
         techniques=["selección", "culling"], programs=["Lightroom", "Photo Mechanic"],
         summary="Todas las teclas de la revisión de Events para decidir cientos de fotos sin tocar el ratón.",
         result="La sesión revisada: conservadas, descartadas, favoritas y recortes ajustados.",
         body_md="""## Decidir
| Tecla | Qué hace |
|---|---|
| A | Conservar |
| R | Descartar |
| F | Favorita (★): sale con 5 estrellas en el XMP |
| → / ← | Siguiente / anterior |

## Mirar mejor
| Tecla | Qué hace |
|---|---|
| Z | Zoom al 100 % |
| \\ | Antes y después |
| Y | Cambia la división del antes/después |

## Ajustar sin salir
| Tecla | Qué hace |
|---|---|
| C | Recorte (Intro o Esc para terminar); arrastrar fuera del marco endereza |
| B | Blanco y negro |
| I | Mejorar con IA |
| Ctrl+C / Ctrl+V | Copiar la edición de una foto y pegarla en otra |
| E / Mayús+E | Abrir la foto en Studio / en Edits |

## Consejo
Usa el filtro **Para reparar con IA** para ver solo las fotos en las que la IA sugiere arreglar algo
(cara blanda, foto blanda o con ruido, oscura).
"""),
    dict(id="events-ajustes-guardados", title="Guardar tus ajustes de sesión como perfil",
         envs=["events"], categories=["fotografia.eventos"], level="inicial", minutes=4,
         techniques=["presets", "flujo de trabajo"],
         summary="Convierte tu forma de editar un tipo de evento (LUT, B/N, formatos, qué exportar) en un perfil "
                 "que aplicas a la siguiente sesión con un clic.",
         result="Un perfil propio que aparece al abrir carpetas nuevas.",
         body_md="""## Crear el perfil
1. Deja la sesión como te gusta: tipo, LUT, revelado, B/N, formatos, cómo exportar, nube y calidad.
2. Abre **¿Cómo editar esta sesión?** (Ctrl+Mayús+E) y pulsa **Guardar como perfil…**, o en el panel ⚙
   usa **Guardar como…** junto a los ajustes guardados.

## Usarlo
- Al abrir una carpeta nueva, el panel te ofrece los de la sesión, los últimos usados y tus perfiles.
- En una sesión abierta, elige el perfil y pulsa **Aplicar**.

## Bueno saber
- Hay cinco predefinidos; uno tuyo con el mismo nombre lo sustituye.
- Cada sesión recuerda los suyos en `<salida>/.phootflow/ajustes.json`.
"""),
    dict(id="events-recorte-formatos", title="Recorte inteligente y formatos para redes",
         envs=["events"], categories=["fotografia.eventos", "fotografia.deporte"], level="intermedio", minutes=6,
         techniques=["composición", "recorte", "regla de los tercios"],
         summary="Cómo elige Events el recorte de cada foto (personas, pelota, pareja) y cómo sacar varios "
                 "formatos a la vez.",
         result="Entrega con el recorte sugerido y una carpeta por proporción en Formatos.",
         body_md="""## Qué hace solo
Al analizar, Events detecta personas, caras, la pelota y lo que destaca, y propone un recorte por formato
que contiene lo importante con aire y sin partir a nadie. Según el tipo de sesión:
- **Deporte**: la pelota y los jugadores que la disputan.
- **Boda**: la pareja.
- **El resto**: la persona, el grupo o lo que más destaca.

Lo coloca con tercios, punto áureo, simetría en retratos de frente, aire hacia donde mira la cara y el
horizonte en un tercio.

## Ver por qué
En la revisión, el bloque **Composición** explica qué reglas cumple el recorte; ★ marca el sugerido.

## Cambiarlo
Pulsa **C** en la revisión y arrastra el marco: queda como **Personalizado** y ya no se recalcula.
Para no recortar nada, elige no hacer recorte automático en el panel de la sesión: la entrega queda en
**Original**.

## Formatos
Los formatos elegidos salen en `Formatos/<proporción>/` además de la entrega.
"""),
    dict(id="events-zip-originales", title="Archivar los originales en un ZIP y recuperar una sesión",
         envs=["events"], categories=["fotografia.eventos"], level="intermedio", minutes=5,
         techniques=["archivo", "copias de seguridad"],
         summary="Guarda RAW, JPG gemelo y XMP de las aprobadas en Originales.zip y vuelve a abrir la sesión "
                 "desde él cuando haga falta.",
         result="Un Originales.zip junto a Editadas, con la sesión recuperable.",
         body_md="""## Crear el ZIP
Activa el ZIP en **qué exportar** del panel de la sesión. Al exportar, `Originales.zip` queda junto a
`Editadas` con el RAW, su JPG gemelo y el XMP de cada foto **aprobada**; las descartadas no entran.

## Liberar espacio (opcional)
«Quitar los originales tras el ZIP» está **apagado por defecto**. Encendido, solo los conservados que el ZIP
guarda idénticos (tamaño y CRC) van a la **Papelera**: nunca se borran directamente.

## Recuperar
Al abrir una sesión sin originales, PhootFlow ofrece **Recuperar sesión desde el ZIP**: devuelve los
archivos con su fecha y el análisis sigue valiendo.

## Ojo
«Borrar las descartadas» sí borra para siempre: pide confirmación cada vez y nunca toca una foto conservada.
"""),
    dict(id="studio-presets-lightroom", title="Traer tus presets de Lightroom a Studio",
         envs=["studio"], categories=["fotografia"], level="inicial", minutes=4,
         techniques=["presets", "revelado"], programs=["Lightroom"],
         summary="Importa presets .xmp y .lrtemplate, y LUT .cube, para seguir editando con tu estilo.",
         result="Tus presets en la lista de Studio; los LUT, también en Events.",
         body_md="""## Importar
1. En Studio, junto a los presets, pulsa **⋯**.
2. Elige **Importar presets (Lightroom .xmp, .lrtemplate, PhootFlow .json)…** y selecciona los archivos.
3. Al terminar, un aviso dice cuántos se importaron y qué ajustes se ignoraron.

## Qué se traduce
Solo las claves que trae el preset. Lo que no tiene equivalente en Studio se cuenta como ignorado: revisa
el resultado en una foto de prueba.

## LUT
Los `.cube` van a la biblioteca común: los verás en Studio y como LUT de sesión en Events.

## Tus presets
Con **＋** guardas el revelado actual como preset. Clic derecho sobre uno: renombrar, exportar o borrar.
"""),
    dict(id="studio-color-selectivo", title="Color selectivo: un color sobre blanco y negro",
         envs=["studio"], categories=["fotografia.eventos", "fotografia.retrato"], level="intermedio", minutes=5,
         techniques=["color selectivo", "blanco y negro"],
         summary="Deja en color solo los tonos que elijas (el ramo, un vestido) y pasa el resto a B/N.",
         result="Una foto en blanco y negro con un único elemento en color.",
         body_md="""## Pasos
1. Abre la foto en Studio y pulsa **Color** (tecla **C**).
2. Elige los tonos con el cuentagotas o con los botones de color.
3. Si el color se cuela donde no quieres, limita la zona con una máscara.
4. Marca **Proteger la piel** para que las caras pasen a B/N aunque elijas rojo o naranja.

## Ver la selección
El icono del ojo muestra qué queda en color.

## El B/N del resto
Se usa el estilo de blanco y negro elegido: cambia el estilo y cambia todo lo que no está seleccionado.

## Consejo
Funciona mejor con un color que no esté en la piel ni en el fondo: un ramo rojo sobre un vestido blanco,
una camiseta de un equipo.
"""),
    dict(id="studio-desenfocar-fondo", title="Desenfocar el fondo de un retrato",
         envs=["studio", "events"], categories=["fotografia.retrato", "fotografia.eventos"], level="intermedio",
         minutes=5, techniques=["bokeh", "profundidad de campo"],
         summary="Simula un objetivo más luminoso: el sujeto nítido y el fondo con desenfoque y discos en las luces.",
         result="Un retrato con el fondo separado, como hecho a f/1.8.",
         body_md="""## En una foto (Studio)
1. En **Detalle**, abre **Desenfocar fondo y velocidad**.
2. Sube la cantidad: Suave, Medio, Fuerte o Muy fuerte equivalen más o menos a f/4…f/1.2.
3. El sujeto se detecta solo (persona con IA; si no, lo que más destaca). Si falla, usa una máscara.

## Efecto velocidad
En la misma sección: barrido direccional con estela detrás del sujeto, con el ángulo automático o a mano.

## En toda una sesión (Events)
En ⚙ › Al exportar, **Desenfocar fondo** aplica un nivel solo a las fotos con un sujeto claro (una o dos
personas; no grupos ni paisajes). En la revisión puedes cambiarlo por foto.

## Consejo
Mejor con algo de distancia entre el sujeto y el fondo: una pared pegada a la espalda se desenfoca menos.
"""),
    dict(id="edits-retrato-un-clic", title="Retoque de retrato en un clic",
         envs=["edits"], categories=["fotografia.retrato"], level="inicial", minutes=5,
         techniques=["retoque de piel", "dodge and burn"], programs=["Photoshop"],
         summary="Piel, ojos, dientes, ojeras e imperfecciones de todas las caras, en capas que puedes ajustar.",
         result="Un retrato retocado con capas separadas y editables.",
         body_md="""## Pasos
1. Abre la foto en Edits.
2. **Filtro › Retoque de retrato en un clic**: crea la capa de retrato en todas las caras (dientes, ojos,
   iris, labios, igualar tono, dodge and burn guiado y ojeras).
3. **Filtro › Quitar imperfecciones (automático)**: busca granos y manchas y los corrige en la capa
   «Imperfecciones (automático)».
4. Ajusta cada regulador en Propiedades o baja la opacidad de la capa.

## Sugerencias
Al abrir una foto aparece una franja con lo que conviene retocar (granos, ojeras, dientes amarillentos).

## En toda la sesión
En Events, el chip **Retocar retratos** aplica el retoque al exportar a las caras de un tamaño suficiente.

## Consejo
Menos es más: la piel debe conservar textura. Compara con la capa apagada.
"""),
    dict(id="edits-fotomontaje", title="Fotomontaje con capas, máscaras y transformación libre",
         envs=["edits"], categories=["fotografia", "diseno_grafico"], level="intermedio", minutes=8,
         techniques=["fotomontaje", "máscaras de capa"], programs=["Photoshop"],
         summary="Combina varias imágenes: colócalas, deforma su perspectiva y funde los bordes.",
         result="Una composición de varias fotos con bordes limpios.",
         body_md="""## Añadir imágenes
Arrastra un archivo desde el Explorador al lienzo: entra como capa de imagen (se copia en `edits/capas/`,
el original no se toca).

## Colocar
- **Transformación libre** (Ctrl+T): mueve las esquinas para ajustar la perspectiva.
- La posición en Capas importa: los ajustes que estén encima también afectan a la imagen.

## Fundir
- Añade una **máscara de capa** y pinta para esconder lo que sobra.
- **Máscara de recorte** (Ctrl+Alt+G): la capa solo se ve dentro de la de debajo.
- **Armonizar** iguala el color de la imagen con el fondo.

## Ordenar
Agrupa capas con Ctrl+G y usa efectos de capa (sombra, resplandor) para integrar los elementos.
"""),
    dict(id="graphics-primer-diseno", title="Tu primer diseño en Graphics",
         envs=["graphics"], categories=["diseno_grafico"], level="inicial", minutes=8,
         techniques=["maquetación", "tipografía"], programs=["Canva", "Illustrator"],
         actions=["graphics.tool.text", "graphics.tool.rect", "graphics.object.group", "graphics.arrange.front",
                  "graphics.view.fit", "graphics.file.export"],
         summary="De una plantilla a un archivo listo para publicar o imprimir, con los atajos que más se usan.",
         result="Un diseño exportado en PNG, JPG o PDF de imprenta.",
         body_md="""## 1. Empezar
Elige una plantilla (bodas, comunión, fiestas, deporte, negocio, redes, impresión…) o un lienzo vacío.

## 2. Texto y formas
- **T** crea un texto; doble clic en el lienzo para escribir dentro.
- **R** o **M** dibuja un rectángulo, **C** o **L** una elipse.
- La barra de encima del lienzo cambia según lo elegido: fuente, tamaño, color, efectos, posición.

## 3. Ordenar
- Ctrl+G agrupa; Ctrl+Mayús+] trae al frente.
- Alt+arrastrar duplica; las flechas mueven 1 px y con Mayús 10 px.

## 4. Exportar
Ctrl+E abre la exportación: imagen, PDF de imprenta con sangrado y marcas, vídeo o GIF animado.

## Consejo
Pulsa **?** para ver todos los atajos. Las herramientas de esta guía se pueden lanzar desde la ficha.
"""),
    dict(id="graphics-fotos-sesion", title="Diseñar con las fotos de una sesión de Events",
         envs=["graphics", "events"], categories=["diseno_grafico", "fotografia.eventos"], level="inicial",
         minutes=5, techniques=["álbum", "carrusel"],
         summary="Carruseles, álbumes y plantillas rellenas automáticamente con las mejores fotos de la sesión.",
         result="Varias propuestas de diseño con tus fotos, listas para retocar.",
         body_md="""## Pasos
1. Analiza la sesión en Events (y, si quieres, expórtala).
2. En Graphics pulsa **Diseñar con las fotos de la sesión…**.
3. Elige la sesión: PhootFlow ordena las fotos por nitidez, ojos abiertos y caras, deja las descartadas
   al final y aparta las repetidas.
4. Elige entre las propuestas (carrusel, álbumes, plantillas) y ábrela para editarla.

## Qué foto usa
Si existe la editada en `Entrega/Color`, usa esa; si no, el original.

## Consejo
Marca favoritas (F) en la revisión de Events antes: así sabes cuáles quieres ver primero.
"""),
    dict(id="vector-pluma-buscatrazos", title="Formas con la pluma y el Buscatrazos",
         envs=["vector"], categories=["diseno_vectorial", "branding"], level="intermedio", minutes=10,
         techniques=["curvas Bézier", "operaciones booleanas"], programs=["Illustrator", "Affinity Designer",
                                                                        "Inkscape"],
         summary="Dibuja curvas con la pluma y combina formas simples para construir un logotipo.",
         result="Una forma compleja limpia, hecha a partir de formas simples.",
         body_md="""## Pluma (P)
- Clic: esquina. Arrastrar: curva.
- Clic en el primer nodo: cerrar la forma. Intro o Esc: terminar.
- **A** (selección directa) mueve nodos y manejadores.

## Formas básicas
**M** rectángulo, **L** elipse. Con el imán (Ver) se pegan a nodos, guías y mesas.

## Buscatrazos
Elige dos o más formas y usa los botones:
- **Unir**: una sola forma.
- **Menos frente**: a la de abajo se le quitan las de encima.
- **Intersecar**: solo lo común.
- **Excluir**: todo menos lo que se solapa.

## Generador de formas (Mayús+M)
Con varias formas elegidas, arrastra sobre las zonas para unirlas; con Alt, bórralas.

## Consejo
Ctrl+8 crea un trazado compuesto (los huecos se respetan) y Ctrl+Mayús+O convierte texto a contornos para
imprenta.
"""),
    dict(id="vector-pincel-relleno", title="Ilustrar con el pincel y rellenar con el bote",
         envs=["vector"], categories=["ilustracion", "tatuaje"], level="intermedio", minutes=10,
         techniques=["entintado", "coloreado"], programs=["Procreate", "Illustrator"],
         summary="Entinta con presión de tableta, corrige grosores y colorea las zonas con un clic.",
         result="Una ilustración vectorial entintada y coloreada, editable.",
         body_md="""## Entintar (B)
- Dibuja con la tableta (presión) o con el ratón (la velocidad adelgaza).
- **[** y **]** cambian el tamaño; el estabilizador suaviza el pulso.
- El color es el del relleno.

## Simetría en vivo
El botón de simetría de la barra la pone en la capa activa (vertical, horizontal, radial o caleidoscopio):
lo que dibujes se repite al momento.

## Corregir
- **E** borrador: por zona, la línea entera o hasta el cruce.
- **W** corrige el grosor de un trazo (Alt adelgaza).
- Ctrl+Alt+L simplifica.

## Colorear (K)
Clic dentro de una zona rodeada de líneas: se rellena con el color de relleno aunque haya pequeños huecos
(**Cerrar huecos** en la barra). Clic de nuevo en un relleno para cambiarle el color.
"""),
    dict(id="convertir-foto-vector", title="Convertir una foto en ilustración vectorial",
         envs=["vector", "studio", "graphics"], categories=["diseno_vectorial", "ilustracion"], level="inicial",
         minutes=5, techniques=["vectorizado"], programs=["Illustrator"],
         summary="Calca una foto o un dibujo a vectores con el vectorizador local, y elige el perfil que mejor "
                 "le va.",
         result="Un grupo vectorial editable encima de la imagen o en su lugar.",
         body_md="""## Dónde
- **Vector**: Archivo › Convertir la imagen en vector… (Ctrl+Mayús+T).
- **Studio**: botón **Versión ilustrada** junto a Exportar.
- **Graphics**: con una foto elegida, **Vectorizar** en la barra de encima del lienzo (o Objeto › Vectorizar imagen…).
- **Events**: Ctrl+K › Convertir la foto en vector…

## Pasos
1. Elige un perfil: cada uno es una estrategia distinta (fiel, simplificado, plano, cómic, línea, silueta,
   logotipo o icono, mucho detalle).
2. Compara antes y después con la línea divisoria o **Lado a lado**.
3. Inserta encima de la imagen o sustitúyela (Ctrl+Z la devuelve).

## Bueno saber
Todo se hace en tu equipo, sin subir nada. Los trabajos se guardan y se limpian a los 14 días.
"""),
    dict(id="fashion-prenda-estampada", title="Una camiseta estampada: del diseño de Graphics al taller",
         envs=["fashion", "graphics"], categories=["moda", "diseno_grafico"], level="inicial", minutes=10,
         techniques=["estampado", "DTF", "serigrafía", "bordado", "ficha técnica"], programs=["CLO 3D", "Illustrator"],
         actions=["graphics.file.to_garment", "fashion.art.image", "fashion.art.jersey", "fashion.layer.to_back",
                  "fashion.layer.update", "fashion.view.split", "fashion.file.techpack", "fashion.file.send_dtf",
                  "fashion.file.save_image"],
         summary="Lleva un logo de Graphics a una prenda, colócalo en el pecho o la espalda, elige la técnica de "
                 "cada arte y saca la ficha para el taller y los archivos para DTF.",
         result="La prenda en 3D con su arte, la ficha técnica en PDF y las zonas listas para imprimir en DTF.",
         body_md="""## 1. El diseño, desde Graphics
En Graphics, Archivo › **Llevar a una prenda…** guarda el diseño y lo abre en Fashion como arte **enlazado**: si
lo cambias luego en Graphics, Fashion avisa y **Actualizar desde el original** lo vuelve a poner al día. Si la
página es solo formas y textos, entra como vector; con fotos, como imagen a 300 ppp. El fondo de la página no se
estampa.

## 2. Colocarlo en la prenda
En el grupo **Estampado**, **Archivos de la sesión** lista lo hecho en Graphics, Vector y las fotos de la sesión:
tocar uno lo coloca en la pieza elegida. **Añadir desde** trae fotos, elementos, texto o un archivo (**Subir**).
También puedes soltar el archivo sobre el patrón. Para una equipación, **Nombre y número** pone el nombre en arco y
el dorsal. **Copiar a la espalda** repite el arte detrás.

## 3. Ver y elegir la técnica
La vista **Dividida** enseña el patrón y la prenda 3D a la vez. En **Patrón a escala**, debajo, eliges la técnica
de cada arte: **DTF**, **Serigrafía** o **Bordado**.

## 4. Al taller
- **Ficha técnica…**: PDF con medidas por talla, una página por zona acotada y los avisos de cada técnica.
- **Enviar a DTF**: las zonas a tamaño real; las de serigrafía o bordado salen sin marcar.
- **Foto de producto**: la prenda en grande o fotos sobre blanco (frente, perfil y espalda).

## Consejo
Ctrl+K busca cualquier acción de Fashion (añadir rayas, ribete, quitar una capa…) y Ctrl+S guarda una versión.
"""),
    dict(id="library-todo-junto", title="Library: tus sesiones, diseños y clientes en un solo sitio",
         envs=["shell", "events"], categories=["fotografia.eventos", "diseno_grafico"], level="inicial", minutes=6,
         techniques=["organización", "catálogo", "archivo"], programs=["Lightroom", "Bridge"],
         actions=["library.open", "library.explore", "library.pending", "library.add_folder",
                  "library.duplicates", "library.refresh"],
         summary="Library reúne lo que hacen los siete módulos sin copiar nada: cada sesión por sus fotos "
                 "editadas, los diseños, los documentos y a quién pertenece cada cosa.",
         result="Tus sesiones y diseños localizados, abiertos en su módulo y con los originales archivados a mano.",
         body_md="""## Qué es
Library no guarda copias: apunta a los archivos donde ya están y deduce de qué sesión, diseño o cliente es
cada uno. Lo que hagas en Events, Studio, Edits, Graphics, Vector, Flow o Fashion aparece solo.
Ábrela con el botón **Library** del carril o con Ctrl+K › Library: abrir.

## Una sesión se ve por lo editado
Al elegir una sesión de fotos salen delante las fotos de Entrega en color (**Editadas**); en sus chips, las de
**Blanco y negro** y, si siguen en la carpeta, los **Originales** conservados. Las descartadas no se muestran.

## Originales archivados
Si Events guardó los RAW en Originales.zip, la ficha dice cuántos hay y cuánto ocupa. **Recuperar originales**
devuelve a la carpeta los que faltan, con su fecha de antes, sin pisar nada: el análisis y los retoques
vuelven a valer.

## Buscar y añadir
- **Entidades**: clientes, marcas, clubes y sesiones, con todo lo suyo.
- **Explorar**: busca en todos los archivos. Su botón **Añadir** lee **Una carpeta…** (con sus sesiones de Events)
  o **Archivos sueltos…**.
- **Por decidir**: lo que Library sugiere relacionar; nada se confirma solo.

## Llevar un archivo a su módulo
Doble clic lo abre donde se edita (una foto en Studio, o en Edits si tiene capas; un diseño en Graphics). El
botón **▾** junto a **Abrir** da las demás opciones, también «En su sesión de Events». También puedes
arrastrar las miniaturas a cualquier lienzo.
"""),
]


def build() -> list[dict]:
    out = []
    for g in GUIDES:
        t = M.new_tutorial(g.pop("title"), origin="incluida", author="PhootFlow", created=CREATED,
                           modified=CREATED, **g)
        out.append(t)
    return out


def main():
    os.makedirs(OUT, exist_ok=True)
    keep = set()
    for t in build():
        keep.add(t["id"] + ".json")
        with open(os.path.join(OUT, t["id"] + ".json"), "w", encoding="utf-8", newline="\n") as f:
            json.dump(t, f, ensure_ascii=False, indent=1)
            f.write("\n")
    for name in os.listdir(OUT):
        if name.endswith(".json") and name not in keep:
            os.remove(os.path.join(OUT, name))
    print(f"{len(keep)} guías en {OUT}")


if __name__ == "__main__":
    main()
