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
    dict(id="brand-marca-en-todo", title="Tu marca en todo PhootFlow: panel, Mi marca y mockups",
         envs=["graphics", "flow", "vector"], workspaces=["brand"], categories=["branding", "diseno_grafico"],
         level="inicial", minutes=8, techniques=["identidad de marca", "maquetas"], programs=["Canva", "Illustrator"],
         actions=["graphics.brand.panel", "graphics.brand.apply_palette", "graphics.brand.apply_fonts",
                  "graphics.brand.check"],
         summary="Una sola marca para Graphics, Flow y Vector: ponerla en un documento, saber cuándo ha cambiado y "
                 "enseñarla en maquetas antes de imprimir nada.",
         result="El documento con los colores, las letras y el logotipo de tu marca, y unas maquetas para el cliente.",
         body_md="""## Una marca, en todas partes
La marca es la misma en Graphics, Flow y Vector: la pestaña **Marca** de cada uno enseña sus colores, sus letras y
sus logotipos. Aquí no se edita: se edita en Brand Studio o, si no lo tienes, en **Mi marca**.

## 1. Ponerla en un documento
Abre un diseño y elige la marca arriba del panel. Marca **Colores** y **Letras** (o solo una) y pulsa
**Poner la marca**. Con **Solo esta página** cambias solo la página que ves; en Vector, **Solo lo elegido**.
Arrastra un logotipo al lienzo o haz doble clic en él para colocarlo.

## 2. Cuando la marca cambia
Si alguien cambia un color o las letras, el panel lo dice con el antes y el después. **Actualizar** la vuelve a
poner (Ctrl+Z lo deshace) y **Dejarlo así** no toca nada. Nada se actualiza solo.

## 3. Comprobar
**Comprobar** busca colores de fuera de la paleta, letras que no son de la marca, logotipos sobre un fondo en el
que no se leen y textos con poco contraste. Te dice dónde y cómo arreglarlo; no corrige nada solo.

## 4. Enseñarla en maquetas (Brand Studio)
En la sección **Mockups** ves tu marca sobre una tarjeta, una taza, una bolsa, una camiseta, un cartel y un
portátil. Pulsa una para cambiar el logotipo, el color o el tamaño; si el logotipo no se ve, te propone
**Usar el negativo** u otro color. Marca varias y pulsa **Hacer una lámina** para la presentación, o
**Seguir en GRAPHICS** para retocarla como un diseño normal.

Las maquetas llevan el rótulo «Simulación, no válida para producción»: enseñan la idea, no sustituyen a una
prueba de imprenta. Al guardar una imagen con **Guardar imagen…** puedes quitar el rótulo.
"""),
    dict(id="brand-marca-completa", title="Brand Studio: la marca de un cliente, de los colores al enlace",
         envs=["graphics", "flow"], workspaces=["brand"], categories=["branding"], level="intermedio", minutes=12,
         techniques=["identidad de marca", "manual de marca", "papelería"], programs=["Illustrator", "Canva"], actions=[],
         summary="Crear la marca, hacer su manual y sus piezas, compartirla y ponerlo todo al día cuando cambia.",
         result="La marca con su manual, sus piezas y un enlace para que otros la usen sin PhootFlow.",
         body_md="""## 1. Crea la marca
Pulsa **Nueva marca** y ponle nombre. En **Logotipos**, **Añadir archivo…** trae los que ya tienes; se quedan donde están. En
**Color** y **Tipografía** eliges los colores y las letras. El Panel te dice qué falta.

Si mueves un logotipo de carpeta, sale **Decir dónde está…**. Encuentra también los demás que estén en esa carpeta.

## 2. Una marca que depende de otra
Para una línea o un evento del mismo cliente, usa **Nueva submarca o línea de producto…**, en el menú de arriba. Toma los
colores, las letras y los logotipos de la principal, y cambia con ella. Lo que cambies en la submarca pasa a ser suyo.

## 3. El manual y las piezas
**Crear manual** hace un documento de Flow con todo. En **Aplicaciones** haces la tarjeta, la carta, el cartel o las
publicaciones: son diseños de Graphics y los terminas allí.

En **Coherencia**, **Comprobar documentos** mira si los que usan la marca la respetan. Avisa; no corrige nada solo.

## 4. Compártela
En **Portal**, **Preparar paquete** junta logotipos, colores, manual y lo que tengas aprobado. **Compartir el paquete…** lo sube
a tu Google Drive y te da un enlace para ver y descargar. Mientras sube puedes seguir trabajando.

La fecha de **Caduca el** es un recordatorio: el enlace solo se cierra con **Dejar de compartir…**.

## 5. Cuando la marca cambia
Nada cambia solo. El Panel dice qué se ha quedado atrás. En **Aplicaciones**, **Actualizar todas…** pone al día las piezas de una
vez; en **Manual de marca**, **Actualizar…** hace lo mismo con el manual. Lo que cambiaste a mano se conserva.

Una pieza aprobada no se toca: se hace una copia nueva en borrador.

Después prepara otro paquete, elige el enlace y pulsa **Poner al día**. Quien ya tiene el enlace verá lo nuevo.

Ctrl+Z deshace los cambios de la marca, pero no los manuales, las piezas ni los enlaces que ya has hecho.
"""),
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

Si después cambias un recorte, un estilo o descartas una foto, vuelve a pulsar **3 Exportar**: rehace solo esas, y las
descartadas salen de la entrega a la carpeta `Retiradas` (no se borran). Si lo que cambias es un ajuste de toda la sesión,
antes te pregunta. Puedes mover la carpeta de sitio: al abrirla allí sigue todo hecho.

## 5. Subir la entrega al cliente
Si subes la entrega a Google Drive y alguna foto no se puede publicar (alguien sin permiso, por ejemplo), antes de
subir te dice cuáles y por qué: **Quitarlas** o **Entregarlas igual**, porque es una entrega privada. Lo que eliges
queda apuntado. Las fotos de un menor sin quién firme y las retiradas a petición de alguien no se suben nunca. Con
**Procesar todo** no se para a preguntar: sube lo demás, aparta esas y te lo dice al final. En el disco no cambia nada.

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
    dict(id="events-entregame-120", title="Entregar un número exacto de fotos: «Entrégame 120»",
         envs=["events"], categories=["fotografia.eventos", "fotografia.deporte"], level="inicial", minutes=6,
         techniques=["selección", "entrega"], programs=["Lightroom", "Photo Mechanic"],
         actions=["events.session.pick_exact", "events.session.review"],
         summary="Dices cuántas fotos quieres entregar y PhootFlow te propone cuáles, sin que falte nadie. Tú tienes la "
                 "última palabra.",
         result="Una entrega con nombre, con el número justo de fotos, y su carpeta aparte.",
         body_md="""## Antes de empezar
La sesión tiene que estar **analizada**. Si quieres que cuente las personas, el reconocimiento de caras tiene que estar
encendido; sin él, reparte por momentos y por equipos.

## 1. Pide el número
Pulsa **Entrégame…** en la barra de revisión (o Ctrl+K y escribe «entrégame»). Pon el número, cuántas veces tiene que
salir cada persona y cada equipo, y si quieres **Una sola por ráfaga**. A la derecha ves cómo se reparten entre los
momentos: **Según lo que hubo**, **Por igual** o **A mano**. Puedes cambiar el nombre de un momento o juntarlo con el
siguiente. Las descartadas nunca entran: si quieres una, recupérala en la revisión.

## 2. Mira la propuesta
Debajo de cada foto está el motivo. Con **X** la quitas y entra otra, con **C** eliges tú cuál entra y con **F** la
fijas para que no salga. El número no cambia. **Ctrl+Z** deshace cada paso.

## 3. Las caras, en grande
Con Intro o doble clic ves la foto con las caras de su ráfaga ampliadas. En las de grupo salen **Todas las caras**, y
puedes **Poner esta en su lugar** si la siguiente está mejor. En **Quién sale poco** ves a cada persona, de menos a más.

## 4. Si no cuadra
Si lo que pides no cabe, te dice por qué y qué puede ceder. Si no hay bastantes fotos buenas, no rellena con dudosas: te
las enseña de mejor a peor y marcas las que aceptes.

## 5. Aceptar
**Aceptar** guarda la entrega con su nombre y, si quieres, exporta solo esas a la carpeta **Entregas**, junto a las
editadas. No se borra ni se marca nada, y puedes hacer **Otra selección aparte**, por ejemplo 20 para el club."""),
    dict(id="events-adelanto", title="Un adelanto hoy mismo: 24 fotos mientras preparas el resto",
         envs=["events"], categories=["fotografia.eventos"], level="inicial", minutes=4,
         techniques=["selección", "entrega"], programs=["Lightroom", "Pic-Time"],
         actions=["events.session.adelanto", "events.session.export"],
         summary="PhootFlow te propone 24 fotos variadas, edita solo esas y te las deja en una carpeta o en un enlace. "
                 "El resto de la sesión sigue igual.",
         result="Un puñado de fotos editadas para mandar hoy, sin que cuenten como entregadas.",
         body_md="""## Antes de empezar
La sesión tiene que estar **analizada**. No hace falta haberla revisado entera.

## 1. Elegir
Pulsa **Adelanto…** en «Exportar lo que ves», en el menú Sesión o en Ctrl+K. Salen 24 fotos por momentos: nítidas, con los
ojos abiertos y sin repetidas. Arriba puedes pasar a 20 o a 30. Toca una y a la derecha tienes otras buenas de ese mismo
momento: toca la que quieras poner. Con **X** entra otra, con **F** la fijas y con Ctrl+Z deshaces.

Las fotos de alguien que ha dicho que no se publiquen **no entran**, ni se ofrecen para cambiar.

## 2. Entregar
Elige el tamaño (**Para móvil y redes** o **Entero**) y, si quieres, **Marca pequeña** con tu nombre en una esquina. Luego,
**En una carpeta** o **Con un enlace**: el enlace se crea en tu Google Drive, caduca a los 30 días si no lo cambias y lleva
solo esas fotos. PhootFlow no se lo manda a nadie: copia el mensaje con el enlace y lo mandas tú.

Si hay personas que aún no han contestado si se las puede publicar, te lo dice, con **Ver cuáles** y **Cambiarlas**.

## Bueno saber
- Las del adelanto **no cuentan como entregadas**: cuando exportes la sesión, saldrán con las demás.
- Si cambias alguna y lo repites, el enlace es el mismo. La que quitas pasa a **Retiradas**, no se borra."""),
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
    dict(id="graphics-plantillas-catalogo", title="Empezar con una plantilla: cartel, invitación o currículum",
         envs=["graphics"], categories=["diseno_grafico"], level="inicial", minutes=6,
         techniques=["plantillas", "varias medidas"], programs=["Canva"],
         actions=["graphics.file.my_templates", "graphics.file.save_template"],
         summary="Buscar una plantilla por oficio y uso, cambiar sus textos, su foto y sus colores, y sacarla en todas "
                 "sus medidas.",
         result="Tu cartel, tu invitación o tu currículum, listo para publicar o imprimir.",
         body_md="""## 1. Buscarla
En GRAPHICS, Archivo › **Mis plantillas…** (o **Ver** junto a «Catálogo por oficio y uso», en el panel Plantillas). A la
izquierda están tus carpetas y, debajo, el catálogo por oficio: Deporte, Celebraciones, Marca y negocio local… Arriba eliges
el uso en **Todos los usos** (partido, invitación, currículum, carta…) o escribes en **Buscar…**.

## 2. Rellenarla
Doble clic en la que te guste. A la izquierda sale cada texto con su nombre; a la derecha se ve al momento, también en
sus otras medidas o páginas. En las fotos, **Elegir…** pone la tuya y **Quitar** deja el hueco vacío. En Colores puedes
poner los de tu marca. Si un texto es más largo, la letra baja para que quepa.

## 3. Cambiar lo que quieras
**Crear** hace un diseño aparte: la plantilla no cambia. En el lienzo no hay nada bloqueado; mueve, borra o añade lo que
haga falta. Muchas traen cuadrado, historia y cartel A3 en la tira **VERSIONES**: lo que escribes vale para todas, y el
sitio de cada cosa es de cada una.

## 4. Sacarla
**Exportar** saca la medida que estás viendo; **Exportar todas…**, en la tira de versiones, saca todas a una carpeta.
Los currículums, facturas y cartas están en A4 y salen en PDF. La factura es un modelo para rellenar: antes de enviarla,
comprueba que lleva todo lo que te pide Hacienda.

## 5. Hacerla tuya
Clic derecho en una del catálogo › **Copiar a mis plantillas**. Y cualquier diseño tuyo se guarda con Archivo ›
**Guardar como plantilla…**.
"""),
    dict(id="graphics-cartel-por-equipo", title="Un cartel por equipo: la serie y su estilo",
         envs=["graphics"], categories=["diseno_grafico", "fotografia.deporte"], level="inicial", minutes=10,
         techniques=["carteles en serie", "estilo común"], programs=["Canva"],
         actions=["graphics.file.team_series", "graphics.file.series_apply_all", "graphics.file.series_back",
                  "graphics.object.team_retouch"],
         summary="Un cartel por cada equipo del club con la misma plantilla: el estilo de todos, lo propio de cada "
                 "equipo, retocar uno y llevarlo a todos sin perder lo tocado a mano, y guardar el estilo.",
         result="Todos los carteles de la temporada con el mismo estilo, cada uno con su equipo y su categoría.",
         body_md="""## 1. Hacer la serie
En GRAPHICS, Archivo › **Un cartel por equipo…**. Arriba eliges la cancha, la temporada, el texto grande y la
medida; abajo, una fila por equipo con su foto recortada y su categoría (la escribes tú). **Añadir equipo…** recorta
una foto de grupo y **Recortar varias…** hace varias seguidas. **Poner al día los carteles** los monta todos.

## 2. Retocar uno
**Retocar** abre ese cartel en GRAPHICS. Cambia la letra, el color o el efecto de la palabra como en cualquier
diseño. Encima del lienzo sale una banda: «Este cartel es de una serie» y lo que has cambiado.
- **Solo en este**: el cambio se queda solo en este cartel.
- **Volver a la serie**: este cartel vuelve al estilo de todos (Ctrl+Z lo deshace).
- **Aplicar a todos…**: ver los demás antes y después.

## 3. Aplicar a todos
Ves cada cartel antes → después. A la izquierda, **QUÉ SE LLEVA**: la letra, el tamaño, el color, el efecto y la
forma. El sitio de la palabra va sin marcar: cada equipo tapa la palabra de una forma distinta. Lo que dice cada
cartel, la foto, el escudo y lo que añadiste a mano no se llevan nunca.

Si otro cartel tiene algo retocado a mano, lo verás marcado. Elige **Dejarlo como está** (no cambia nada) o
**Igualarlo**. Nada cambia hasta que pulsas **Cambiar los carteles**; se hace en segundo plano y puedes cancelar a
mitad sin que cambie nada.

## 4. El estilo de todos, sin abrir ningún cartel
En la ventana de la serie, pestaña **Estilo de todos**: letra, alto, ancho, separación, color (los del club) y
**Degradado**, efecto, forma (**Recta**, **Arco**, **Valle** y su curva) y sitio. Se ve al momento en el equipo
elegido y en la tira de abajo; los carteles no cambian hasta **Ver y aplicar a todos…**. **Volver al de antes** olvida
lo que no has aplicado.

## 5. Lo propio de cada equipo
En la pestaña **Equipos**, cada fila tiene su **Letra ×**, **Alto %**, **Hueco** y **Mover %**. Lo que pones ahí es
de ese equipo y se respeta aunque cambies el estilo de todos. La columna **Estilo** lo dice: «Propio · mover» en
violeta, «El color, a mano» en ámbar (retocado en el cartel) o «El de todos». **Volver al de todos** se lo quita.

## 6. Guardar el estilo
**Guardar este estilo…** le pone nombre. Con **Los del club que lo use**, en otro club la letra y el contorno toman
sus colores; con **Siempre estos**, no. Ves cómo quedaría en otro club y tus estilos guardados y los de fábrica;
**Usar este** lo trae a la pestaña. **Estilos guardados ▾** los tiene a mano.

## 7. Después
«La serie, igualada» dice cuántos han cambiado. **Deshacer todo** los devuelve todos como estaban. Si en alguno la
palabra no cabe o pisa el escudo, te lo dice con su salida: **Bajar el alto** o **Bajarla un poco** (solo en ese
equipo), o **Dejarla**.
"""),
    dict(id="graphics-cartel-plano", title="Convertir un cartel en JPG en un diseño que puedes cambiar",
         envs=["graphics"], categories=["diseno_grafico"], level="inicial", minutes=6,
         techniques=["leer textos", "rehacer el fondo"], programs=["Canva", "Photoshop"],
         actions=["graphics.file.open_flat"],
         summary="Tienes el cartel del año pasado en una imagen y solo quieres cambiar la fecha: PhootFlow lee los "
                 "textos, los repasas y salen editables sobre el fondo limpio.",
         result="Un diseño nuevo con los textos que puedes cambiar. La imagen original no se toca.",
         body_md="""## 1. Abrir el cartel
En GRAPHICS, Archivo › **Convertir un cartel en diseño…** y elige el JPG o el PNG. También puedes soltarlo en un diseño:
se pone como una imagen, igual que siempre, y si parece un cartel sale abajo **Convertir en diseño**.

La imagen no sale de tu equipo y el archivo original no cambia.

## 2. Si es una foto del cartel
Verás cuatro puntos. Pon cada uno en una esquina del cartel y pulsa **Enderezar y leer**. Si ya está recto, **Leer tal cual**.

## 3. Repasar
A la derecha está cada texto con su color y su letra. PhootFlow lo lee dos veces: lo que no sale igual, o huele a mal
leído, va en ámbar. Pulsa **Siguiente** para ir de uno a otro.
- Mira el recorte y corrige lo que pone. Si te pregunta «¿Es 8,50 €?», un botón lo cambia por ti.
- Elige una de las tres letras más parecidas. En el diseño podrás poner cualquier otra.
- **Está bien** lo da por bueno. **Dejar en la imagen** lo deja pintado en el fondo, como un logotipo: no se podrá cambiar.

**Puede haber fallos sin marcar.** Repasa siempre fechas, horas y precios antes de imprimir nada.

## 4. Si falta un texto
Pulsa **Marcar un texto**, dibuja un recuadro encima y escribe lo que pone. Pasa sobre todo con letras de rótulo muy adornadas.

## 5. Ver cómo queda
Arriba, **Cómo quedará** enseña el resultado y **Cartel original**, el de partida. Sobre un color liso o un degradado el fondo
queda limpio. Encima de una foto puede notarse: con el relleno bueno, que se baja una vez, queda mejor.

## 6. Crear el diseño
**Crear el diseño** abre un diseño nuevo: el fondo, bloqueado, y encima los textos. Cambia la fecha y expórtalo.

## En Mac
Todavía no lee los textos solo. Los marcas a mano, los escribes, y lo demás es igual.

## Consejo
Usa carteles tuyos o de quien te haya dado permiso: que se pueda cambiar no quiere decir que sea tuyo.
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
                  "fashion.file.save_image", "fashion.file.export_glb", "fashion.file.turntable"],
         summary="Lleva un logo de Graphics a una prenda, colócalo en el pecho o la espalda, elige la técnica de "
                 "cada arte y saca la ficha para el taller y los archivos para DTF.",
         result="La prenda en 3D con su arte, la ficha técnica en PDF y las zonas listas para imprimir en DTF.",
         body_md="""## 1. El diseño, desde Graphics
En Graphics, Archivo › **Llevar a una prenda…** guarda el diseño y lo abre en Fashion como arte **enlazado**: si
lo cambias luego en Graphics, Fashion avisa y **Actualizar desde el original** lo vuelve a poner al día. Si la
página es solo formas y textos, entra como vector; con fotos, como imagen a 300 ppp. El fondo de la página no se
estampa. Un dibujo de Vector hace lo mismo: suéltalo sobre el patrón o tráelo con **Subir**.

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
- **Exportar en 3D (GLB)…**: la prenda ya caída, con su color y su arte, para una tienda o un visor 3D.
- **Vídeo de la prenda girando…**: una vuelta completa en MP4.

## Consejo
Ctrl+K busca cualquier acción de Fashion (añadir rayas, ribete, quitar una capa…) y Ctrl+S guarda una versión. No hace
falta para no perder nada: el proyecto se guarda solo mientras trabajas.
"""),
    dict(id="fashion-tallas-coleccion", title="Fashion: tallas, combinaciones de color y una colección",
         envs=["fashion"], categories=["moda"], level="medio", minutes=10,
         techniques=["tallas", "colección", "combinaciones de color"], programs=["CLO 3D"],
         actions=["fashion.art.to_garments", "fashion.window.collections", "fashion.file.techpack"],
         summary="Comprueba el estampado en cada talla, llévalo a otras prendas y prepara la hoja de la colección.",
         result="Varias prendas con el mismo arte, sus combinaciones de color y una hoja para enseñarlas.",
         body_md="""## 1. Mira el arte en cada talla
En el grupo **Tallas** eliges la talla y ves sus medidas. El estampado conserva su tamaño en milímetros y su
**distancia al cuello**, como se mide en el taller (en las mangas, la distancia al hombro). En una talla pequeña puede
quedar más cerca del bajo: revisa la talla más pequeña y la más grande antes de mandarlo.

## 2. Cómo cae
En las opciones del 3D, **Colgada de una percha** y las demás posturas cambian cómo se ve la prenda, y **Arrugas** las
suaviza o las marca. El patrón y la impresión no cambian. La primera vez que ves una talla tarda unos segundos; luego
queda guardada.

## 3. El mismo arte en otras prendas
Con Ctrl+K busca «Arte: llevar a otras prendas del proyecto…». Va a la misma distancia del cuello, y lo que no cabe en una
prenda se dice. Si repites la orden, la copia se pone al día en lugar de duplicarse.

## 4. La colección
Ventana › **Colecciones** abre la tabla. Pulsa **Nueva**, añade prendas con **Añadir prenda ▾** o trae las de la prenda
abierta con **Añadir todas sus combinaciones**. **Solo lo que cambia** enseña en qué se diferencian. Arrastra las
miniaturas para ordenarlas y usa **Exportar hoja** para enseñarla.

## 5. Al taller
Saca la **Ficha técnica…** de cada prenda en la talla que tengas puesta. Las medidas del estampado son de esa talla.
"""),
    dict(id="tattoo-del-dibujo-a-la-piel", title="Tattoo: del dibujo a la piel y a la hoja del stencil",
         envs=["vector"], workspaces=["tattoo"], categories=["tatuaje", "ilustracion"], level="inicial", minutes=12,
         techniques=["tatuaje", "stencil", "prueba en 3D"], programs=["Procreate"],
         summary="Enlaza un dibujo, pruébalo a su tamaño real sobre un cuerpo en 3D, retócalo al lado y saca la hoja "
                 "con varias medidas.",
         result="El tatuaje visto en su sitio y en varias posturas, y una hoja a tamaño real para el stencil.",
         body_md="""## 1. El proyecto y el dibujo
En TATTOO STUDIO crea un proyecto para cada cliente. En **Diseños** pulsa **Nuevo diseño en Vector…** para
dibujarlo o **Añadir archivos…** si ya lo tienes. Se enlazan: el archivo sigue donde está.

Con doble clic en el diseño se abre en Vector para retocarlo, y **Volver al proyecto** lo guarda. Si es un SVG, retocas una copia y el tuyo no cambia.
En **Ancho real** y **Alto real** va lo que mide el papel entero del dibujo. Si no coincide con el dibujo, sale **Usar la medida del dibujo**.

Si mueves la carpeta, pulsa **Buscar el archivo…** en uno. Los demás de esa carpeta se encuentran solos.

## 2. Pruébalo en 3D
Elige el diseño y pulsa **Probar en 3D**. En **¿Dónde lo probamos?** hay cuatro opciones:
- **Cuerpo**: hombre o mujer, con su altura y su postura.
- **Escaneo**: el brazo o la pierna de verdad. Es privado y no sale de este PC. Tiene que ser de una persona adulta.
- **Personaje**: una figura hecha en SCULPT.
- **Objeto**: una prótesis o piel de práctica.

Mueve el ratón hasta el sitio y haz clic para dejarlo. Si ahí no cabe, sigue en tu mano: llévalo a otro sitio.

## 3. Ajústalo
Arrástralo para moverlo y usa las asas para cambiarlo de tamaño o girarlo, o escribe el **Ancho** en milímetros. El ancho es el de lo dibujado, no el del papel o la
mesa de VECTOR donde está: el papel en blanco alrededor no cuenta. Al lado del tatuaje ves su medida.
**Ver la deformación en colores** señala dónde se estira: se pulsa arriba, donde dice cómo se adapta a la piel. En **Mover el cuerpo** eliges una postura rápida o agarras un punto y
arrastras: el tatuaje no se mueve de su sitio. **Volver a la postura normal** lo deja como estaba.

El cuerpo lleva ropa interior: en **Prendas** eliges cuál, arriba y abajo por separado.

## 4. Retoca el dibujo al lado
Arriba, **2D + 3D** abre el dibujo junto al cuerpo, y **Dibujo** lo pone a pantalla completa. Cada trazo se ve en la piel al terminarlo. Ctrl+Z deshace en el lado
que has tocado el último. Con una tableta, la punta de atrás del lápiz borra mientras usas el pincel.

Si el diseño es una imagen, pulsa antes **Convertir en vector…**: queda en el mismo sitio y con el mismo tamaño, y la imagen no cambia.

## 5. La hoja para el stencil
**Hoja para el stencil…** pone el dibujo en varios anchos, cada uno con su letra, su nombre y su medida. Quita los que
sobren o usa **Añadir un ancho**. **En espejo** le da la vuelta, para calcar por contacto. Te avisa si una línea queda
demasiado fina.

Usa **Imprimir…** (la impresora de Windows «Microsoft Print to PDF» lo deja en un PDF) o **Guardar PNG…**. Imprime
siempre al 100 % y mide la regla: si no da 50 mm, esa hoja no vale.

## 6. Guarda y vuelve atrás
Todo se guarda solo. Con Ctrl+S le pones nombre a una versión, y **Volver a una versión…** recupera los diseños que había, sus
medidas y sus notas. Los dibujos se quedan como están ahora: para probar otro camino, usa antes **Duplicar este proyecto**.

## Antes de tatuar
La prueba en 3D es una ayuda, no una medida exacta de esa persona. Comprueba el tamaño con la hoja sobre la piel.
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
    dict(id="tu-usuario", title="Tu usuario: licencia, nube y copias de un vistazo",
         envs=["shell"], categories=["fotografia.eventos", "diseno_grafico"], level="inicial", minutes=2,
         techniques=["cuenta", "copias", "nube"], programs=["Google Drive"],
         actions=["shell.user.menu", "shell.settings.storage", "shell.settings.account"],
         summary="Arriba a la derecha está tu inicial. Un punto de color dice cómo van tus copias y, al pulsarla, ves "
                 "tu licencia, tu nube y lo que falta por copiar.",
         result="Sabes de un vistazo si tu trabajo está copiado y dónde cambiar tu nube o tu licencia.",
         body_md="""## El punto de color
Tu inicial está siempre arriba a la derecha. El punto es **verde** si todo está copiado, **ámbar** si falta algo o
hay que mirar tu licencia o tu nube, y **gris** si no hay copias o no hay conexión. Si sale una silueta, pulsa y
elige **Pon tu nombre…**.

## El menú
1. Pulsa tu inicial (o busca «Tu usuario» con Ctrl+K).
2. Mira las líneas de arriba: tu licencia, tu nube y tus copias.
3. Si falta algo por copiar, **Ver ›** dice qué archivos y por qué. Se copian solos: puedes seguir trabajando.
4. **Almacenamiento y nube…** cambia dónde trabajas y qué se copia. **Ya uso PhootFlow en otro equipo…** te lleva a
   conectar la misma nube para seguir aquí con ese trabajo.

## Sin conexión
Puedes seguir trabajando. Todo se guarda en este equipo y se copia al volver internet.
"""),
    dict(id="library-nube", title="Library: dónde está cada archivo, liberar espacio y conflictos",
         envs=["shell"], categories=["fotografia.eventos", "diseno_grafico"], level="inicial", minutes=5,
         techniques=["almacenamiento", "nube", "copias"], programs=["Google Drive", "Lightroom"],
         actions=["library.open", "library.explore"],
         summary="Con una carpeta en modo híbrido, Library dice de cada archivo si está aquí, en la nube o en los "
                 "dos sitios, libera espacio sin perder nada y te deja decidir cuando hay dos versiones.",
         result="Sabes dónde está cada archivo, has liberado espacio con la copia de la nube comprobada y has "
                "resuelto un conflicto sin perder ninguna versión.",
         body_md="""## Antes de empezar
Esto solo se ve si en Ajustes › Almacenamiento alguna carpeta trabaja en modo **Híbrido**: la copia buena
aquí y otra en la nube. Conectar Drive no sube nada por sí solo.

## Dónde está cada archivo
En **Explorar**, la columna **DÓNDE ESTÁ** cuenta los archivos de cada estado: **Aquí y en la nube**,
**Solo aquí**, **Solo en la nube**, **Subiendo**, **Bajando**, **Conflicto** y **No encontrado**. Pulsa uno
para ver solo esos, o usa los filtros de encima de las fotos. Cada ficha dice su estado debajo del nombre.
Lo que se sube va por detrás: puedes seguir trabajando, y **Parar** lo detiene.

## Un archivo
A la derecha, **DÓNDE ESTÁ** dice en qué carpeta de la nube está y cuándo se subió. **Traer a este equipo**,
**Liberar espacio** y **Subir a la nube** dicen debajo por qué no se puede, cuando no se puede.

## Liberar espacio
**Liberar espacio…** enseña antes qué se puede quitar de aquí (la nube tiene la misma versión) y qué se queda:
los originales nunca se quitan desde aquí, lo que no está subido tampoco y lo que tiene un conflicto, menos.
Van a la Papelera de Windows, no se borran, y justo antes se comprueba otra vez la copia de la nube.

## Dos versiones
Si un archivo cambió aquí y en la nube a la vez, no se pisa nada. **Ver las dos versiones…** las pone lado a
lado. De entrada está marcado **Quedarme con las dos**; también puedes elegir **Vale la de este equipo** o
**Vale la de la nube**, y pulsar **Hacerlo**. La otra siempre queda en «Versiones anteriores». PhootFlow nunca
elige por la fecha. **Decidir luego** lo deja como está.
"""),
    dict(id="flow-primer-album", title="Tu primer álbum con las fotos de una sesión",
         envs=["flow", "events"], categories=["fotografia.eventos", "diseno_grafico"], level="inicial", minutes=10,
         techniques=["maquetación", "álbum", "storytelling"], programs=["InDesign", "Smart Albums"],
         actions=["flow.file.template", "flow.design.auto_layout", "flow.file.export"],
         summary="De la sesión ya editada en Events a un álbum maquetado en FLOW: plantilla, fotos por capítulos y "
                 "PDF para la imprenta.",
         result="Un álbum de páginas con las mejores fotos ordenadas por momentos, listo para exportar.",
         body_md="""## Antes de empezar
Edita la sesión en Events (analizar, revisar y exportar). FLOW usa esas fotos sin copiarlas: las enlaza.

## 1. Un documento nuevo
Entra en FLOW con su logo del carril. En la portada pulsa **Desde plantilla…** y elige **Álbum de boda** (o
cualquier otra). Verás el álbum con sus páginas en blanco y marcos de foto vacíos.

## 2. Traer las fotos
En la pestaña **Biblioteca** pulsa **Leer la sesión**: aparecen las fotos de Events de la carpeta abierta (también
las retocadas en Studio y Edits). Ordénalas con **Mejores (Events)** y elige las que quieres (Ctrl o Mayús para
varias; sin elegir ninguna, valen las que se ven).

## 3. Maquetar solo
En la pestaña **Páginas** pulsa **Maquetar con fotos…**. Decide fotos por página, cuántas van a página completa y
si quieres **Capítulos por momento (IA)** (ceremonia, banquete, baile…). Pulsa **Maquetar**: rellena antes los
marcos vacíos, usa las páginas en blanco que siguen y añade las que falten, con la plantilla que menos recorta cada
foto. Si el álbum ya tiene sus páginas, **Repartir en las páginas en blanco** elige cuántas fotos van en cada una
para llenarlas sin añadir más.

## 4. Retocar a mano
Elige un marco y haz doble clic en una foto de la biblioteca para ponerla ahí. Ctrl+Z deshace cualquier paso.

## 5. Exportar
**Exportar…** (Ctrl+E) da el PDF para la imprenta con sangrado y marcas, o imágenes para enseñarlo.

## Consejo
Si cambias una foto en Studio, el álbum lo sabe: avisa del vínculo cambiado y **Actualizar el vínculo** la pone
al día sin volver a maquetar.
"""),
    dict(id="flow-album-laboratorio", title="Álbum de laboratorio y presupuesto",
         envs=["flow"], categories=["fotografia.eventos", "diseno_grafico"], level="inicial", minutes=8,
         techniques=["álbum", "presupuesto", "imprenta"], programs=["InDesign", "Smart Albums"],
         actions=["flow.file.new_album", "flow.file.quote", "flow.design.auto_layout"],
         summary="Apunta los álbumes de tu laboratorio con sus medidas y precios, crea el álbum con su medida y "
                 "saca el presupuesto por páginas y tirada.",
         result="Un álbum con la medida exacta de tu laboratorio y un presupuesto para copiar al cliente.",
         body_md="""## Antes de empezar
PhootFlow no trae medidas ni precios de ningún laboratorio: los escribes tú con lo que te diga el tuyo. Lo que dejes
vacío no se supone.

## 1. Tu laboratorio
En FLOW, en el bloque Imprenta, pulsa **Fabricantes…** y crea un perfil con **Nuevo perfil** (sangrado, zona segura,
papel y lomo de tu laboratorio). Baja hasta Álbumes y presupuesto y pulsa **Añadir álbum…**: nombre, medida de la
página cerrada, páginas mínimo, máximo y de cuántas en cuántas, grosor de hoja para el lomo y los precios (base con
las páginas que incluye y cada tramo de páginas más). Añade los extras que cobre (caja, estuche…), la moneda, el
impuesto, el envío y los descuentos por cantidad. **Guardar perfil**.

## 2. El álbum
En el inicio de FLOW pulsa **Álbum de laboratorio**, elige el álbum y las páginas. El documento sale con la medida,
las páginas enfrentadas y el sangrado del perfil.

## 3. Las fotos
Elige las fotos en la biblioteca y pulsa **Maquetar con fotos…** con **Repartir en las páginas en blanco**: llena las
páginas del álbum sin añadir otras.

## 4. El presupuesto
**Presupuesto…** (bloque Imprenta) calcula con tus precios: páginas (sube al mínimo y al múltiplo, y lo dice),
tirada, extras, descuento, envío e impuesto. Si falta un precio no da total y dice cuál. **Copiar** lo deja listo
para pegarlo en un correo.

## Consejo
Los precios no salen de tu equipo. Si el laboratorio cambia una tarifa, cámbiala en su perfil y los presupuestos
nuevos ya la usan.
"""),
    dict(id="flow-catalogo-csv", title="Un catálogo con datos (CSV)",
         envs=["flow"], categories=["diseno_grafico", "fotografia.producto"], level="intermedio", minutes=8,
         techniques=["combinar datos", "catálogo", "maquetación"], programs=["InDesign"],
         actions=["flow.design.merge", "flow.file.template"],
         summary="Una hoja de cálculo con productos (nombre, precio, foto) genera las páginas del catálogo solas.",
         result="Un documento nuevo con una ficha por fila de la hoja, con su texto y su foto.",
         body_md="""## Qué necesitas
Una hoja **CSV o Excel** con una fila por producto y una columna por dato, por ejemplo `Nombre`, `Precio` y
`Foto` (la ruta o el nombre del archivo de la foto). La primera fila son los nombres de las columnas.

## 1. Diseña una ficha
En un documento de FLOW haz **una** página modelo: un marco de foto y unos textos. Donde vaya un dato, escribe su
columna entre llaves dobles: `{{Nombre}}`, `{{Precio}} €`.

## 2. Di qué foto va en cada marco
Elige el marco de foto y en sus propiedades escribe el nombre de la columna en **Campo de foto (combinar datos)**:
por ejemplo `Foto`.

## 3. Combinar
En la pestaña **Elementos** pulsa **Combinar datos…** (o, en **Páginas**,
clic derecho › **Combinar datos desde una hoja…**). Pulsa **Elegir hoja…** y decide cuántos **Registros por página** caben (2 × 3
para un catálogo, 1 para fichas grandes). **Crear documento** hace uno nuevo: tu modelo no se toca.

## 4. Revisar
Al terminar, FLOW avisa de lo que no encontró (una foto que no está, una columna vacía). Arréglalo en la hoja y
vuelve a combinar: sale otro documento.

## Consejo
**Desde plantilla…** trae dos modelos ya preparados para combinar datos: **Credenciales (combinar datos)** y
**Diploma (combinar datos)**.
"""),
    dict(id="flow-revision-cliente", title="Enviar a revisión y recoger comentarios",
         envs=["flow"], categories=["diseno_grafico", "fotografia.eventos"], level="inicial", minutes=7,
         techniques=["revisión", "aprobación", "cliente"], programs=["Pixieset", "Frame.io"],
         summary="Comparte las páginas de un documento por Google Drive, el cliente comenta cada una y tú respondes "
                 "y resuelves desde FLOW.",
         result="Un enlace de revisión enviado, los comentarios del cliente en FLOW y un informe en PDF.",
         body_md="""## Antes de empezar
Necesitas una cuenta de Google. La revisión se sube a **tu** Drive en una carpeta con enlace: el cliente ve sin
cuenta; para comentar inicia sesión con Google.

## 1. Conectar Drive
En la pestaña **Compartir** pulsa **Conectar**: se abre el navegador para dar permiso. Solo la primera vez.

## 2. Crear la revisión
**Nueva** › **Revisión de las páginas del documento**. Escribe qué páginas (vacío = todas) y elige la
protección: por defecto, copias reducidas y con marca de agua.

## 3. Publicar y enviar
**Publicar / actualizar** sube las páginas y copia el enlace: pégalo en un correo o un mensaje al cliente. Si
cambias algo, vuelve a pulsarlo: sube solo lo que cambió y conserva el enlace y los comentarios.

## 4. Recoger los comentarios
**Comentarios** trae lo que el cliente escribió. Cada página dice su estado (pendiente, cambios, aprobada). Elige
un comentario, escribe la respuesta en **Responder al comentario elegido…**, marca **Resolver** si ya está hecho
y pulsa **Responder**. Doble clic en un archivo te lleva a su página.

## 5. Cerrar
En **Más**: **Informe de revisión en PDF…** (cada página con sus comentarios), **Protección y caducidad…** y
**Dejar de compartir** cuando termine (quita el enlace, no borra nada).

## Consejo
Las referencias marcadas «Solo referencia» nunca se comparten: FLOW avisa de cuántas se quedan fuera.
"""),
    dict(id="flow-carteleria", title="Cartelería y rotulación: de un cartel a la lona en paños",
         envs=["flow"], categories=["diseno_grafico"], level="intermedio", minutes=10,
         techniques=["gran formato", "rotulación", "paños", "preflight"], programs=["Affinity Publisher",
                                                                                     "Adobe Illustrator"],
         summary="Crea un cartel o una lona a su medida, compruébalo a la distancia a la que se mira, añade "
                 "acabados y sácalo en paños o en otras medidas de la misma campaña.",
         result="Un cartel listo para el taller, sus otras medidas y la lona partida en paños numerados.",
         body_md="""## 1. Crear
En el inicio de FLOW pulsa **Cartelería** (pósters y mupis) o **Rotulación y gran formato** (lonas, vallas,
roll-ups, vinilos). Elige el producto. Si su **Medida** es orientativa (una lona, un mupi), pon la de tu taller;
las de norma (A2, 50×70) no se tocan. En **Se mira a** escribe a cuántos metros se verá. También tienes
plantillas en **Desde plantilla…**.

## 2. Comprobar a su distancia
El preflight avisa de las fotos y los textos que no aguantan esa distancia y dice de dónde sale cada cifra
(agudeza visual y la regla habitual de rotulación). Son cifras de partida: manda tu taller. Puedes cambiarla
con **Distancia de lectura…**.

## 3. Acabados
En las capas técnicas: **Dobladillo…**, **Ojales…** (uno en cada esquina y repartidos), **Troquel redondeado**
y **Espejo (vinilo por dentro)** para el vinilo que se pega por dentro del cristal. Los valores de partida y el
nombre de cada tinta (por ejemplo «CutContour») los pones en **Editar perfiles de fabricante…**.

## 4. Otras medidas
En **Otras medidas…** marca las medidas de la campaña: cada una es un documento propio, recolocado; revísalo.
Si luego cambias el cartel, cada medida lo avisa y ofrece **Abrir el original**; nunca se rehace sola.

## 5. En paños
Al exportar elige **Paños de gran formato (PDF, un paño por página)…**. Con el ancho útil del rollo, el solape
y si el solape lleva imagen en los dos paños o solo en el de encima (lo dice tu taller), cada paño sale en su
página, numerado y con las marcas fuera de lo que se imprime.
"""),
    dict(id="dtf-primera-plancha", title="DTF: de un dibujo a la plancha para el taller",
         envs=["graphics"], workspaces=["dtf"], categories=["produccion.dtf", "moda"], level="inicial", minutes=12,
         techniques=["DTF", "tinta blanca", "plancha", "corte", "preflight"], programs=["Adobe Photoshop"],
         summary="Prepara los diseños, ponles su tinta blanca, colócalos en el film, revisa y exporta la plancha a "
                 "tamaño real.",
         result="Una carpeta con la plancha en color, su máscara de blanco, el corte y una ficha para el taller.",
         body_md="""## 1. El trabajo y el taller
En DTF PRODUCTION pulsa **Nuevo trabajo**. En **Valores de DTF…** escribe lo que te diga tu taller: ancho del film,
resolución, separación, quién hace el espejo y cómo quiere el blanco. Lo que dejes en blanco se usa como punto de
partida y PhootFlow te lo recuerda: pregúntalo.

## 2. Los diseños
Si vienes de FASHION, **Enviar a DTF…** trae cada zona de la prenda a su tamaño. Si luego cambias la prenda y la
vuelves a enviar al mismo trabajo, se pone al día sin duplicarse.

En **Diseños** añade los archivos, escribe el ancho en milímetros y cuántas copias quieres. En **Preparar** quita el
fondo, recorta lo transparente y limpia los bordes. Tu archivo original no se toca.

## 3. La tinta blanca
En **Tinta blanca** se ve sobre el color de la prenda. Si el dibujo tiene sombras o degradados, decide si pasan a
sólido o a puntos: con blanco a medias saldría un halo.

## 4. La plancha
En **Planchas** pulsa **Colocar automáticamente**. Puedes mover, girar (R), duplicar (Ctrl+D), y copiar y pegar de una
plancha a otra (Ctrl+C y Ctrl+V). Lo rojo se pisa o se sale. Si el film tiene largo fijo y no caben todas, te ofrece
crear las planchas que hagan falta.

## 5. El corte, si lo lleva
En **Corte** marca **Lleva corte** y elige la distancia al dibujo. Los avisos señalan los trozos demasiado finos.
Después vuelve a pulsar **Colocar automáticamente**: deja sitio para que dos cortes no se pisen.

## 6. Revisar y exportar
En **Preflight** pulsa **Revisar el trabajo**: cada aviso dice qué pasa y dónde se arregla. Después, en **Exportar**,
elige los archivos y pulsa **Exportar plancha**.

## Antes de imprimir el pedido
PhootFlow no ha comprobado estos archivos con ningún RIP ni impresora. Haz con tu taller una prueba pequeña.
"""),
    dict(id="engraving-primer-grabado", title="Tu primer grabado: de la pieza al SVG en milímetros",
         envs=["vector"], workspaces=["engraving"], categories=["produccion.grabado"], level="inicial", minutes=12,
         techniques=["grabado láser", "tramado de fotos", "prueba de material"], programs=["LightBurn", "Inkscape"],
         summary="Elige la pieza, dibuja en VECTOR, prepara una foto, busca los valores de tu material y saca el SVG.",
         result="Un SVG a tamaño real con la foto ya tramada y una tabla con los valores de cada color.",
         body_md="""## 1. La pieza
En ENGRAVING STUDIO crea un trabajo y, en **Pieza**, elige una plantilla o escribe tus medidas en milímetros. La guía
que ves en el dibujo es solo para ti: no se graba ni se exporta.

## 2. El diseño
En **Diseño** pulsa **Crear el diseño**: se abre VECTOR con la mesa a la medida de la pieza. Al volver, lo dibujado
está en el trabajo. También puedes importar un SVG o una foto, o usar un dibujo que ya tengas: se hace una copia y el tuyo
no se cambia.

Cada color será una operación, así que usa un color distinto para lo que quieras grabar de otra forma.

## 3. La foto
En **Imagen**, la foto se convierte en puntos a su tamaño real. Cambia los ajustes y mira el resultado; la foto original
no se toca.

## 4. El material y su prueba
En **Material** crea el tuyo. PhootFlow no trae potencias ni velocidades: rellena la prueba con valores de tu
láser y crea la rejilla. Es otro trabajo; grábalo en un trozo que te sobre, vuelve a **Material** y pulsa el
cuadro que mejor quedó. Ese valor se guarda en el material.

## 5. Las operaciones
Vuelve a tu trabajo, usa el material y abre **Operaciones**. Cada color trae los valores de la prueba, y lo que
falte sale vacío para que lo pongas tú.

## 6. Exportar
En **Exportar** pulsa **Exportar SVG a tamaño real…**. Si dejas marcada la tabla, se guarda al lado con la potencia, la velocidad
y las pasadas de cada color. En tu programa de láser, comprueba el ancho y el alto antes de grabar.

## Si algo se estropea
El trabajo guarda copias de su dibujo. Si un archivo se daña o se pierde, al abrirlo te ofrece volver a la última copia
buena, y el archivo dañado se queda aparte.
"""),
    dict(id="engraving-archivo-laser", title="Grabar con láser: de tu diseño al archivo de la máquina",
         envs=["vector"], workspaces=["engraving"], categories=["produccion.grabado"], level="inicial", minutes=10,
         techniques=["grabado láser", "corte láser", "GRBL"], programs=["LightBurn", "LaserGRBL"],
         summary="Mira cómo quedará la pieza, por dónde pasa el láser, revísalo y guarda el archivo para tu máquina.",
         result="Un archivo comprobado para un láser de diodo con GRBL, que abres con el programa de tu láser.",
         body_md="""## 1. La potencia y la velocidad
En ENGRAVING STUDIO, cada color del diseño es una operación. En **Operaciones** pones su potencia y su velocidad.
PhootFlow no trae valores de fábrica: sácalos de una prueba en tu material, en **Material**.

## 2. Cómo va a quedar
**Vista previa** enseña la pieza quemada, el orden y el tiempo. Pulsa en la pieza para mirar ese sitio de cerca. El
tono es orientativo; lo exacto es dónde se quema y dónde no.

Con **Recorrido** ves pasar el láser: en rojo lo que ya está grabado y en gris lo que falta. El corte va siempre el
último, para que la pieza no se mueva.

## 3. La revisión
Pulsa **Revisar ›**. Lo rojo impide seguir y lo amarillo avisa: por ejemplo, algo que queda muy cerca del corte y
cuyo canto se puede oscurecer. Cada aviso tiene un botón que te lleva a arreglarlo.

## 4. Los datos de tu láser
Pulsa **Preparar el archivo ›**. La primera vez, los datos de la máquina están vacíos: la mesa, la velocidad y la
potencia máximas, la aceleración y si tiene el modo láser. Cópialos del manual o del programa de tu láser. Se quedan
guardados para la próxima vez.

Di también dónde pones la pieza en la mesa, o pulsa **Centrarla**.

## 5. Guardar
Elige **Un archivo con todo** o **Uno por operación** y pulsa **Guardar…**. PhootFlow comprueba que empieza y acaba
con el láser apagado; si algo no cuadra, no lo guarda.

Guardar no pone nada en marcha: es solo un archivo. Lo abres con el programa de tu láser o lo llevas en una tarjeta.

## Antes de grabar la pieza buena
Estos archivos aún no se han probado en ninguna máquina. La primera prueba, en un trozo que te sobre: con las gafas
de tu láser, la extracción en marcha y sin irte de delante.
"""),
    dict(id="ilustracion-primer-personaje", title="Tu primer personaje: de la guía a la hoja",
         envs=["vector"], workspaces=["illustration"], categories=["ilustracion"], level="inicial", minutes=12,
         techniques=["diseño de personajes", "proporciones", "calco", "entintado"], programs=["Procreate", "Clip Studio Paint"],
         summary="Empieza con un personaje hecho por piezas, cámbiale medidas, postura, cara y manos, píntalo y saca su hoja.",
         result="Un personaje tuyo con su hoja en PDF y una imagen sin fondo para ponerla en otro diseño.",
         body_md="""## 1. Elige con qué empiezas
En ILLUSTRATION STUDIO, **Personajes** tiene varios para empezar y la **Hoja en blanco**. En **Estilo** eliges
**Sencillo** o **Cómic**, con línea de tinta, dos tonos por color y fondo de puntos. Todos van por piezas: en
**Pelo, ropa y lo que lleva** cambias el peinado, la ropa y los complementos, y con un clic en cada color, el color.

Si prefieres dibujar tú encima de un muñeco, marca **Solo la guía, para calcar** o **Un modelo 3D, para calcar**.
Pulsa **Empezar**.

## 2. Las medidas
En **Medidas** eliges una edad y la ajustas a tu gusto, con los reguladores o arrastrando un punto azul. La cabeza es
la medida: cuanto más pequeña respecto al cuerpo, más adulto parece.

El muñeco de líneas azules es la guía. Solo se ve en la pantalla: nunca sale en la imagen final.

## 3. La postura
En **Posturas** hay ocho para empezar. Arrastra la muñeca, el codo o la rodilla: la línea de puntos dice hasta dónde
llega sin forzarse. Si te pasas, avisa, pero puedes dejarlo así. **Darle la vuelta** la pone mirando al otro lado y
**Guardar la mía** la deja en tu lista.

Cambia la postura antes de pintar: lo pintado a mano no se mueve solo.

## 4. Cara y manos
En **Cara y manos**, elige hacia dónde mira y qué siente. Abajo tienes seis manos, para la **Izquierda** o la
**Derecha**, que siguen el giro del brazo.

## 5. Colores
En **Colores** ves cómo estaba y cómo queda. En el cómic cada color lleva al lado su sombra: sale sola, y también
puedes cambiarla. **Grosor de la línea** y **Cuánta sombra** cambian el dibujo entero.

## 6. Un modelo 3D para calcar, si quieres
En **Modelo 3D** eliges un cuerpo adulto y su postura: la de tu personaje, una de la lista o la que hagas tirando de
los puntos. En **Proporciones**, el modelo mide lo que tu dibujo (**De mi personaje**) o lo que una persona
(**De persona**). Arrastra el papel para verlo desde otro lado. En **Luz** ves la misma postura con cuatro luces. En
**Calco** decides si se ve suave, entero o en **Solo líneas**. Queda debajo de tu dibujo y nunca sale en la imagen.

## 7. Pintar
En **Pintar** los pinceles van por lo que quieres hacer. Al elegir uno pasas también a su capa: el lápiz a Boceto, la
tinta a Tinta. **Pulso firme** tranquiliza la línea, **Simetría** repite lo que dibujas al otro lado y **Girar hoja**
la pone cómoda para tu mano. En **Herramientas** está todo lo demás de VECTOR.

**Difuminar** trabaja en la capa donde estás: elígela antes. Con un lápiz de tableta, apretar engorda la línea y la goma
del otro extremo borra.

Lo pintado va dentro de la carpeta de tu personaje. Para llevártelo a otro ordenador, copia la carpeta entera y usa
**Abrir un archivo…**. Si algo se daña, te lo dice y te ofrece volver a la última copia buena.

## 8. La hoja del personaje
**Hoja del personaje** junta sus posturas, sus caras y sus colores. En **Añadir** pones o quitas. Elige qué guardar,
**Imagen sin fondo (PNG)**, **Hoja del personaje (PDF)** o **Líneas (SVG)**, y pulsa **Guardar…**.

También puedes llevarlo a GRAPHICS, a FLOW o a una prenda de FASHION. Queda enlazado: si luego lo cambias aquí, te
avisa allí.
"""),
    dict(id="referencias-tablero-calco", title="Referencias: guardar, ordenar en un tablero y calcar en Vector",
         envs=["studio", "vector"], categories=["ilustracion", "diseno_vectorial", "fotografia.retrato"],
         level="inicial", minutes=6, techniques=["moodboard", "referencias", "calco"],
         programs=["PureRef", "Milanote", "Pinterest"],
         actions=["references.open", "references.add_file", "references.view_board", "references.float",
                  "references.calco"],
         summary="Junta imágenes de apoyo por proyecto, míralas en lista o en un tablero libre y dibuja encima de "
                 "una sin que entre en tu diseño.",
         result="Un tablero de referencias del proyecto y un dibujo hecho sobre un calco que no se exporta.",
         body_md="""## Qué son
Imágenes, notas y colores para mirar mientras trabajas. Se guardan con el proyecto y aparecen en LIBRARY dentro
de **Mis referencias**. Por defecto llevan la marca **Solo referencia**: no se exportan ni se comparten.

## 1. Abrir el panel
El panel **Referencias** está plegado a la derecha del lienzo en los siete módulos (en Events, junto a la ficha)
(pulsa su pestaña o Ctrl+K › «Referencias: ver el panel»). Cada sesión tiene su tablero. Vacío, te dice qué
hacer.

## 2. Añadir
Con **Añadir**: **Archivo… (Ctrl+Mayús+R)**, pegar una captura con Ctrl+V, arrastrar imágenes desde el navegador
o el Explorador, **Desde una URL…** (se guarda de dónde viene) o **De otros proyectos…** (las de LIBRARY; se
enlazan, no se copian). También notas y colores.

## 3. Lista o Tablero
**Lista** enseña la ficha de cada una: origen, nota, etiquetas y su paleta (clic en un color lo copia; el
cuentagotas toma cualquiera de la imagen). **Tablero** es libre: arrastra para colocarlas, Ctrl+rueda para el
zoom, doble clic para abrirla flotante. **Parecidas** busca las de paleta o contenido parecido.

## 4. Siempre encima
**Flotante** abre la referencia en una ventana que se queda encima de todo, con opacidad y ‹ › para pasar. Con
Alt pulsado, el clic la atraviesa y llega al lienzo.

## 5. Calcar en Vector
En Vector (o en Graphics) elige la referencia y pulsa **Calco** en su ficha: queda semitransparente debajo del
dibujo. Si en cambio arrastras al lienzo una imagen marcada «Solo referencia», PhootFlow pregunta:
**Ponerla como calco** (semitransparente debajo de todo), **Es mía: usarla en el diseño** o **No ponerla**. El
calco sale en Capas con su candado: **Opacidad del calco**, **Ajustar a la página** y **Quitar calco**. No se
elige, no se exporta y no sale en el PDF.

## Consejo
«Es mía» quita la marca «Solo referencia» y queda anotado: úsalo solo con imágenes tuyas o con permiso.
"""),
    dict(id="vector-abrir-pdf-ai", title="Abrir un PDF o un archivo de Illustrator y seguir con él",
         envs=["vector", "graphics", "flow"], categories=["diseno_vectorial"], level="basico", minutes=5,
         techniques=["abrir PDF", "abrir AI", "textos a contornos"], programs=["Illustrator", "InDesign", "Affinity Designer"],
         actions=["vector.file.open_pdf", "graphics.file.place_pdf"],
         summary="El logo o el cartel que te mandan en PDF o en AI, como dibujo de VECTOR que se puede cambiar.",
         result="Un dibujo nuevo con una mesa por página, y el archivo que te mandaron tal como estaba.",
         body_md="""## 1. Abrirlo
En VECTOR, menú de archivo › **Abrir PDF o Illustrator (AI)…**, o suelta el archivo en un dibujo vacío. Se abre como
dibujo nuevo: el archivo que te mandaron no se toca.

## 2. Elegir las páginas
Si tiene varias, marca las que quieras o escríbelas (por ejemplo, 1-3, 5). Cada una será una mesa. Si tiene
contraseña, te la pide.

## 3. Los textos
Si tienes la fuente, los textos entran editables. Si no la tienes, puedes traerlos **como contornos** (se ven igual,
pero no se pueden escribir) o editables con otra fuente parecida.

## 4. Lee el informe
Al acabar, una ventana dice qué se ha conservado, qué ha cambiado, qué no se ha podido traer y cuánto se parece a la
página del PDF. Repásalo antes de mandar nada a la imprenta.

## 5. Ponerlo en un diseño
Suelta el PDF en GRAPHICS o en FLOW, o usa en GRAPHICS **Colocar una página de PDF o Illustrator…**. Eliges la página
y se coloca como dibujo de VECTOR.

## Si no se abre
Un AI guardado sin PDF dentro no se puede leer. En Illustrator, al guardar, marca «Crear archivo compatible con PDF».
Un EPS, ábrelo en su programa y guárdalo como PDF.
"""),
    dict(id="vector-texto-trazado-simbolos", title="Texto que sigue una curva y símbolos que se repiten",
         envs=["vector"], categories=["diseno_vectorial", "branding"], level="intermedio", minutes=7,
         techniques=["texto en trazado", "símbolos", "logotipo"], programs=["Illustrator", "Affinity Designer"],
         actions=["vector.text.on_path", "vector.text.on_path_options", "vector.object.symbol_create"],
         summary="Escribe sobre un círculo para un sello o un logo, y convierte un dibujo en símbolo: cambias una "
                 "copia y cambian todas.",
         result="Un sello con el texto en círculo y varias copias de un icono que se editan a la vez.",
         body_md="""## 1. La curva
Dibuja un círculo con la herramienta Elipse (**L**) manteniendo Mayús. Vale cualquier forma o trazado de la pluma.

## 2. Texto en trazado
Con el círculo elegido (**V**), abre el botón **Objeto** › **Texto en trazado** › **Texto en trazado**. Aparece
«Texto» centrado arriba del círculo, listo para escribir encima. El círculo se queda: puedes ocultarlo o borrarlo
después y el texto sigue curvado.

## 3. Ajustarlo
Con el texto elegido, **Objeto** › **Texto en trazado** › **Opciones de texto en trazado…**: dónde empieza,
por qué lado va (dentro o fuera) y la separación. **Soltar texto del trazado** lo devuelve a una línea recta.

## 4. Un símbolo
Dibuja un icono (una estrella, por ejemplo), elígelo y abre **Objeto** › **Símbolos** › **Crear símbolo**. Ya es
la primera copia.

## 5. Copias enlazadas
En el panel **Símbolos** (Ver › **Paneles**) pulsa **Colocar** para poner más copias, o duplícalas con Ctrl+D.
Elige una copia y cámbiale el color de relleno: **todas** cambian a la vez. Cada copia guarda su tamaño, giro y
opacidad.

## 6. Una distinta
**Objeto** › **Símbolos** › **Desvincular del símbolo** convierte esa copia en un grupo normal que ya no se
actualiza.

## Consejo
Ctrl+Z deshace también los cambios que se propagaron a las demás copias, en un solo paso.
"""),
    dict(id="vector-deformar-patron-entrelazar", title="Letras curvadas, anillos entrelazados y patrones",
         envs=["vector"], categories=["diseno_vectorial", "branding"], level="intermedio", minutes=10,
         techniques=["deformar", "patrón", "entrelazar", "isométrico"], programs=["Illustrator", "Affinity Designer"],
         actions=["vector.warp.arch", "vector.warp.mesh", "vector.warp.edit", "vector.weave.create", "vector.pattern.create",
                  "vector.pattern.edit", "vector.view.grid_iso"],
         summary="Dobla un texto sin perderlo, cruza trazos por encima y por debajo, repite un motivo como relleno y dibuja "
                 "sobre una cuadrícula isométrica.",
         result="Un logo con letras curvadas y anillos entrelazados, y un estampado que se cambia desde su motivo.",
         body_md="""## 1. Curvar unas letras
Escribe un texto, elígelo y abre **Objeto** › **Deformar** › **Deformar: puente**. Hay doce formas. En
**Opciones de deformar…** eliges cuánto se curva y le das perspectiva.

## 2. Cambiar el texto después
Doble clic en las letras: vuelve el texto original. Escríbelo de nuevo y pulsa **Objeto** › **Deformar** ›
**Terminar de editar**. La curva se conserva.

## 3. A tu gusto, con la malla
**Deformar con una malla** pone puntos sobre el dibujo. Arrástralos; con Mayús eliges varios. Si dibujas una forma encima
y eliges las dos cosas, **Deformar con la forma de encima** la usa de molde.

## 4. Entrelazar anillos
Dibuja dos círculos con trazo grueso y sin relleno que se crucen. Elígelos y pulsa **Objeto** › **Entrelazar** ›
**Entrelazar**. Pincha un punto para cambiar quién pasa por encima. Puedes seguir moviendo los círculos: los cruces se
rehacen al soltar. En **Opciones de entrelazar…** está la separación; ponle el color del fondo.

## 5. Un patrón
Dibuja un motivo pequeño, elígelo y pulsa **Objeto** › **Patrón** › **Crear patrón con lo elegido**. Elige después otra forma y
pulsa **Rellenar con el patrón**. Si cambias el motivo, cambian todos sus rellenos. **Opciones del patrón…** lo coloca
como ladrillos, lo gira o lo agranda.

## 6. Dibujo isométrico
En el menú Ver, **Cuadrícula isométrica** pone las líneas a 30 grados y el imán se pega a sus cruces. El tamaño y el ángulo
están en **Opciones de la cuadrícula…**.

## Consejo
Todo se deshace con Ctrl+Z. Las fotos y la pintura no se deforman aquí: para eso está EDITS.
"""),
    dict(id="historial-ramas", title="El historial: volver atrás, probar otra versión y comparar",
         envs=["shell", "graphics", "flow", "fashion"], categories=["diseno_grafico", "moda"], level="inicial",
         minutes=6, techniques=["historial", "versiones", "ramas"], programs=["Photoshop", "Figma"],
         actions=["shell.history.toggle"],
         summary="Cada cambio con nombre queda en el historial del archivo, incluso después de cerrar: vuelve a "
                 "cualquier punto, sigue por otro camino y compara.",
         result="Saber volver a un paso de ayer, probar una alternativa sin perder la buena y marcar hitos.",
         body_md="""## Dónde está
Abajo del todo, en los módulos que lo tienen (Graphics, Flow, Fashion y más), una barra fina dice la rama y la
última acción. El botón **Historial ▴** (Ctrl+Alt+Z) abre la tira encima del lienzo.

## 1. Mirar
La tira enseña las acciones con su miniatura, agrupadas **Por sesión**, **Por hora** o **Todas**. Lo deshecho
sale atenuado. Ctrl+Z y Ctrl+Y siguen funcionando tras cerrar y volver a abrir el archivo.

## 2. Volver aquí
Clic en una acción y **Volver aquí**: el archivo queda como estaba entonces. No se pierde nada de lo posterior.

## 3. Probar otro camino
Si deshaces y haces algo nuevo, PhootFlow abre solo una rama privada («Alternativa 1»). También puedes elegir
una acción y pulsar **Rama desde aquí**. Las ramas salen arriba como chips; clic en una para cambiar.

## 4. Comparar
**Comparar con ahora** pone una cortina entre aquel momento y lo de ahora: arrástrala para ver la diferencia.

## 5. Hitos y nombres
**Marcar hito** guarda un momento importante («Versión que vio el cliente»). En el chip de una rama, clic derecho:
**Cambiar el nombre…** (con nombre la ve el equipo), **Hacer principal**, **Archivar** o **Eliminar…** (lo
aprobado, lo compartido y los hitos se quedan siempre).

## Consejo
El espacio que ocupa cada archivo y el total están en Ajustes: lo antiguo se va resumiendo solo, pero nunca los
hitos ni lo aprobado.
"""),
    dict(id="atajos-pantalla-preparada", title="Tus atajos: vuelve a tu pantalla preparada con un clic",
         envs=["shell", "vector", "flow"], workspaces=["tattoo", "jewelry"], categories=["diseno_grafico"], level="inicial", minutes=3,
         techniques=["atajos", "organización"], actions=["shell.shortcuts.save", "shell.shortcuts.show", "shell.back"],
         summary="Guarda una pantalla tal como te gusta tenerla (un tatuaje en 2D y 3D a la vez, un anillo solitario nuevo) y vuelve a ella "
                 "desde el inicio o desde cualquier módulo.",
         result="Un botón propio que te lleva al sitio, con la pantalla repartida como quieres y lo que quieres empezar.",
         body_md="""## 1. Prepara la pantalla
Ve al sitio y ponlo como te gusta: el dibujo y la piel a la vez en Tattoo, o Vector y Flow en vista **Dividida**.

## 2. Guárdala
Menú **Espacios** › **Guardar esta pantalla como atajo…**. Pon un nombre, elige un icono y di con qué empieza:
- **Algo nuevo**: un documento nuevo cada vez. Los que ya tenías no cambian.
- **Lo último que tuviera abierto**.
- **Siempre este trabajo**: abre ese mismo.
- **Una copia de este trabajo**: parte del tuyo, con tus medidas, sin tocar el original.

## 3. Úsalo
En modo **Manual**, tus atajos son lo primero de la pantalla de inicio, con un **＋** al final. En cualquier modo y desde cualquier sitio, el
botón **Atajos ▴** de abajo a la derecha saca la lista. Con Ctrl+K, escribe su nombre.

Antes de llevarte, PhootFlow guarda lo que tengas abierto. Para regresar, abre otra vez **Atajos ▴**: la primera línea es **Volver a…**.

## 4. Ordénalos
En la lista, arrastra del asa de la izquierda. En **⋯** puedes cambiarlo o quitarlo; quitar un atajo no borra ningún trabajo.

## Consejo
Si el archivo de un atajo se ha movido o borrado, PhootFlow lo dice y te deja en el sitio. En **⋯** › **Cambiar nombre, icono o cómo empieza…**
puedes elegirlo de nuevo.
"""),
    dict(id="ultimos-trabajos", title="Últimos trabajos: sigue donde lo dejaste",
         envs=["shell"], categories=["diseno_grafico"], level="inicial", minutes=2,
         techniques=["organización"], actions=["shell.works.show"],
         summary="Encuentra lo último que has hecho en cualquier módulo o espacio, por su nombre o por el día, y ábrelo con un clic.",
         result="Vuelves a cualquier trabajo sin acordarte de dónde lo guardaste.",
         body_md="""## 1. Abre la lista
En la barra de abajo pulsa **Últimos trabajos ▴**, al lado de **Atajos ▴**. Salen por días: hoy, ayer, esta semana y antes. Los
últimos están también en la pantalla de inicio; con **Ver todos ›** se abre la lista entera.

## 2. Busca
Escribe parte del nombre: da igual con tildes o sin ellas. Debajo puedes dejar solo los de **Hoy**, **Esta semana**, **Este mes** o **Entre
dos fechas**. El nombre y la fecha se combinan.

## 3. Ábrelo
Un clic te lleva a su módulo o a su espacio. Antes, PhootFlow guarda lo que tengas abierto. Para regresar, abre otra vez la lista: arriba
sale **Volver a…**.

## Lo que verás
- La fecha es la de cuándo trabajaste en ello, no la de copiar el archivo.
- Si pone **No se encuentra**, se ha movido o borrado, o está en un disco sin conectar. PhootFlow no lo quita de la lista.
- El candado indica que tu licencia no incluye ese sitio.
- Las sesiones de fotos salen desde que las abres en Events con esta versión.
"""),
    dict(id="render-primera-imagen", title="Render: de un modelo 3D a una foto de producto",
         envs=["render"], categories=["fotografia.producto"], level="inicial", minutes=8,
         techniques=["render", "iluminación", "materiales"], programs=["KeyShot", "Blender"],
         actions=["render.file.import", "render.file.garment", "render.file.piece", "render.file.figure", "render.material.apply", "render.view.live",
                  "render.view.compare", "render.output.image", "render.output.turntable"],
         summary="Trae un modelo, elige una escena ya preparada, cambia el material y la luz y saca la imagen.",
         result="Una imagen realista del objeto y, si quieres, un giro de 360°.",
         body_md="""## 1. Trae el objeto
Suelta un GLB o un OBJ sobre la ventana de Render, o usa **Importar un modelo 3D**. Las prendas de Fashion, los vehículos de
Signage, las piezas y ensamblajes de Forms, las figuras de Sculpt y los mockups de Brand entran **enlazados**: si cambian allí,
Render avisa y tú decides si traer lo nuevo.

Puedes juntar varios en la misma escena: cada uno llega al lado de los demás. La cámara se abre para que quepan todos, salvo que ya
la hayas movido tú.

## 2. Empieza por una escena lista
En **Escena lista** hay cuatro: **Joyería sobre arena**, **Producto blanco**, **Mesa de madera** y **Fondo negro**. Ponen la
luz, el fondo y la cámara; el modelo no cambia.

## 3. Materiales y luz
- En **Materiales**, elige uno y toca la pieza (tecla B). Con la I copias el de otra pieza.
- En **Luz**, arrastra una luz en el visor: se mueve alrededor del objeto sin dejar de mirarlo.
- Al parar, la **Vista en vivo** enseña cómo va a quedar.

## 4. Encuadra
En **Cámara** eliges la proporción, la focal y dónde enfocar.

## 5. Saca la imagen
Abajo, elige **Imagen**, **Giro 360°** o **Vídeo** y pulsa F12. Prueba primero en borrador: tarda menos. Las imágenes quedan en
**Resultado**; desde ahí se comparan con la anterior, se guardan o vuelven a la escena con la que se hicieron.

La casilla **Simulación** escribe en la imagen guardada que no vale para producción. Déjala puesta si la vas a enseñar como idea,
y quítala si quieres la imagen limpia.

Si cierras a mitad de un render largo, al volver lo encuentras pendiente y puedes seguir. Las imágenes ya hechas se quedan; un
vídeo a medias empieza otra vez.

## Si cambia la marca
Cuando un objeto lleva tu marca y cambias en Brand su logo o sus colores, Render te lo dice al abrir la escena. Con
**Traer los cambios** se pone al día y se queda donde estaba. Si ya le habías puesto otro material, se respeta.
"""),
    dict(id="forms-pieza-soldada", title="Forms: un bastidor soldado, con su lista de corte",
         envs=["forms"], categories=["produccion"], level="intermedio", minutes=15,
         techniques=["modelado 3D", "soldadura", "estructuras", "CAD"], programs=["SolidWorks", "Fusion 360", "Inventor"],
         actions=["forms.file.new_weld", "forms.weld.rect", "forms.weld.line", "forms.weld.member", "forms.weld.corner", "forms.weld.gusset",
                  "forms.weld.end", "forms.weld.bead", "forms.weld.list"],
         summary="Dibuja las líneas de un bastidor, elige el tubo, suéldalo y saca la lista de corte con el reparto en barras.",
         result="Un bastidor de 1200 × 600 mm con patas de 760, y su lista en PDF para el taller.",
         body_md="""## Antes de empezar
Forms necesita su motor de piezas. PhootFlow **no calcula si aguanta**: ni la soldadura ni los perfiles. Eso lo decide quien
fabrica la pieza o quien la calcula.

## 1. Dibuja las líneas
En el inicio de Forms elige **Una pieza soldada**. Con **Rectángulo de líneas**, pulsa en el suelo, mueve el ratón, escribe
1200x600 y pulsa Intro. Con **Línea en 3D**, pulsa en una esquina, baja el ratón, escribe 760 y pulsa Intro: es una pata. Esc
acaba la línea. Cada línea será un trozo de tubo.

## 2. Elige con qué se hace
En **Trozos** toca las líneas que llevan el mismo perfil, o pulsa **Todas**. Elige el tipo, la medida y el espesor. En **Más
perfiles…** están todos, los que tienes en tu taller con el largo de su barra, y puedes añadir los tuyos.

Con **Que las líneas sean la medida de fuera**, el bastidor mide por fuera lo que has dibujado. Si luego cambias de perfil, esa
medida se mantiene.

## 3. Mira las esquinas
En **Esquinas** se elige cómo se encuentra cada una: **A inglete**, a tope o **Adaptado** para tubo redondo. El cambio puede ir a
todas las iguales.

## 4. Cartelas y pies
Con **Cartela** y **Tapa, pie o placa** salen círculos donde se puede poner una. Tócalos y pulsa el botón de abajo.

## 5. Suelda
En **Soldar**, las líneas verdes son los sitios donde se tocan dos trozos. Toca una, o usa **Soldar todo lo que se toca…**: antes
te dice cuántos son. Si dos trozos no llegan a tocarse, te dice cuánto falta y ofrece **Alargar hasta tocar**.

## 6. Saca la lista
En **Lista** están los trozos con su largo y sus cortes, y cómo salen de las barras. Pon el largo de tus barras y lo que se come
la sierra. **Guardar la lista…** la deja en PDF para el taller o en CSV para una hoja de cálculo.
"""),
    dict(id="forms-pieza-roscada", title="Forms: de un boceto a una pieza con agujero roscado",
         envs=["forms"], categories=["produccion"], level="inicial", minutes=10,
         techniques=["modelado 3D", "croquis", "roscas", "impresión 3D", "CAD"], programs=["SolidWorks", "Fusion 360", "SketchUp"],
         actions=["forms.sketch.new", "forms.draw.rect", "forms.volume.push", "forms.finish.hole", "forms.finish.chamfer", "forms.file.save_version",
                  "forms.file.export"],
         summary="Dibuja un rectángulo con su medida, dale grueso, ponle un agujero para un tornillo M6 y guárdala en STEP y en STL.",
         result="Una placa de 60 × 40 × 12 mm con un agujero roscado, en STEP para el taller y en STL para imprimirla en 3D.",
         body_md="""## Antes de empezar
Forms necesita su motor de piezas, que se instala una vez. Si no está en este equipo, la pantalla lo dice al entrar: pulsa
**Instalar el motor** y lo descarga, lo comprueba y lo deja listo.

## 1. Dibuja el contorno
Pulsa **Croquis** y elige **Suelo**: la vista se pone de frente para dibujar. Con **Rectángulo** (R), pulsa donde quieras una esquina, mueve el
ratón hacia donde va la pieza, escribe 60x40 y pulsa Intro. **Salir del croquis** te devuelve a la vista de antes. Escribir la medida vale siempre: no hace falta acertar con el ratón.

## 2. Dale grueso
Elige **Empujar / tirar** (P), toca el rectángulo, escribe 12 y pulsa Intro. Ya es un sólido. Para mirarlo por todos los lados,
arrastra con el botón central (o con el derecho, si tu ratón no tiene). Con Ctrl la mueves y con Mayús te acercas; la rueda acerca
donde está el cursor. La barra espaciadora abre las vistas y F lo encaja todo. Es el manejo de SolidWorks.

## 3. Pon el agujero roscado
Elige **Agujero**. A la derecha sale la tarjeta del próximo agujero:
- Pulsa **Con rosca** y deja la **Medida** en M6.
- En **Hecha**, elige **Modelada** si la vas a imprimir en 3D: lleva la hélice de verdad. Con **Para el taller** solo se hace el
  agujero de la broca, y la rosca queda apuntada.
- Con **Modelada** aparece la **Holgura**, lo que se ensancha para que el tornillo entre. Depende de tu impresora: haz antes una
  prueba pequeña.

Después toca la cara de arriba, en el sitio del agujero.

## 4. Afina con números
Todo queda en el árbol de la derecha y se puede cambiar después:
- En el croquis del agujero, **Centro** X e Y lo llevan a su sitio exacto.
- En la extrusión, **Distancia** es el grueso de la placa.
- Al tocar el agujero se cambian la rosca, el **Fondo de rosca** o la **Cabeza** del tornillo.

La pieza se rehace entera, y Ctrl+Z deshace. Si algo no se puede hacer, dice por qué y lo demás no se toca.

## 5. Quita los cantos vivos
Elige **Chaflán** (Mayús+C), toca las aristas de arriba, escribe 1 y pulsa Intro.

## 6. Guárdala
La pieza se guarda sola en PhootFlow; Ctrl+S guarda además una versión a la que puedes volver. Si el disco se llena, lo dice, no
pierde lo que llevas y lo intenta otra vez solo. Para tenerla en una carpeta
tuya o llevarla a otro ordenador, usa **Guardar en una carpeta…** (Ctrl+Mayús+S). Para otro programa, pulsa **Exportar…** (Ctrl+E) y
elige el tipo de archivo; allí llega terminada, sin los pasos:
- **STEP** para el taller o para otro programa de CAD: la geometría exacta.
- **STL** para imprimir en 3D: la pieza hecha de triángulos.

Son dos archivos, así que exporta dos veces. Forms vuelve a leer cada uno, comprueba que el volumen coincide y te dice qué roscas
van dentro.

## Si la vas a imprimir
En la tarjeta del agujero, **Inserto** pone la medida para meter en caliente una rosca de latón, que aguanta más que la de plástico. En **Cabeza** están
además **Hueco de tuerca** y **Alojamiento de rodamiento**: eliges la medida y no dibujas nada. La holgura es un punto de partida: haz antes una prueba.

## Consejo
Si la rosca es **Para el taller**, su hélice no va en el archivo: dile al taller qué rosca lleva cada agujero.
"""),
    dict(id="forms-barrido", title="Forms: un barrido, de un pasamanos a un asa",
         envs=["forms"], categories=["produccion"], level="inicial", minutes=8,
         techniques=["modelado 3D", "croquis", "barrido", "CAD"], programs=["SolidWorks", "Fusion 360"],
         actions=["forms.sketch.new", "forms.draw.circle", "forms.draw.line", "forms.volume.sweep", "forms.edit.undo", "forms.file.save_version"],
         summary="Una forma que viaja por un recorrido: dibuja las dos cosas, tócalas en orden y elige qué pasa en las esquinas y al final.",
         result="Una pieza que sigue tu recorrido, con las esquinas redondas o en pico, y que se puede cambiar cuando quieras.",
         body_md="""## 1. Dibuja la forma y el recorrido
Cada cosa va en su croquis: pulsa **Croquis**, elige una cara o un plano, dibuja y pulsa **Salir del croquis**.

La forma es un contorno cerrado: con **Círculo** (C) tienes un tubo macizo. El recorrido es una línea suelta: con **Línea** (L), en otro
plano que salga de la forma. También vale una arista de la pieza.

## 2. Tócalas en orden
Elige **Barrido**. Primero toca la forma y después el recorrido: la tarjeta los numera, **1 · La forma** y **2 · El recorrido**. La pieza
se ve antes de hacerla. Los puntos blancos del recorrido se arrastran y el barrido cambia con ellos.

## 3. Las esquinas y el final
- **En las esquinas**: **Redondas**, con su radio, o **En pico**.
- **Al llegar al final**: la forma puede acabar más grande o más pequeña de como empezó.
- **Girar por el camino**: los grados que gira de una punta a la otra. Vale más de una vuelta.

## 4. Si no se puede hacer, lo dice
Cuando la forma no cabe en una curva o se cruza consigo misma, la tarjeta dice dónde y por qué, y no la hace: sería una pieza que no se
puede fabricar. Haz el radio más grande o la forma más pequeña.

## 5. Cámbialo después
El barrido queda en el árbol de la derecha. Tócalo y pulsa **Cambiar el barrido** para volver a la tarjeta con lo que tenía. Ctrl+Z
deshace y Ctrl+S guarda además una versión a la que puedes volver.

## Consejo
Si una casilla de la herramienta no cabe arriba, baja sola a una segunda fila: con la ventana estrecha no se esconde nada.
"""),
    dict(id="forms-transicion", title="Forms: de una forma a otra, un jarrón en tres croquis",
         envs=["forms"], categories=["produccion"], level="inicial", minutes=8,
         techniques=["modelado 3D", "croquis", "transición", "CAD"], programs=["SolidWorks", "Fusion 360"],
         actions=["forms.sketch.new", "forms.draw.rect", "forms.draw.circle", "forms.draw.helper", "forms.volume.loft", "forms.edit.undo"],
         summary="Una pieza que empieza cuadrada y acaba redonda: pon cada forma a su altura y Forms las une.",
         result="Un jarrón, una tolva o un embudo que se puede cambiar cuando quieras.",
         body_md="""## 1. Una forma a cada altura
Con **Croquis**, dibuja la de abajo en el **Suelo**. Para las demás, pon un **Plano, eje o punto auxiliar** a la altura que quieras y dibuja en él. Cada una es un
contorno cerrado; la primera o la última también puede ser un punto suelto, y la pieza acaba en punta.

## 2. Únelas
Elige **Transición**. Si las formas están a distinta altura, ya van puestas y en orden, y la pieza se ve antes de hacerla. En la lista,
arrastra una para cambiar el orden, quítala con la × o pulsa **Añadir otra forma…** y tócala en el lienzo.

## 3. Suave o recta
- **Suave**: una sola curva que pasa por todas.
- **Recta**: con caras rectas de una a la siguiente.

## 4. Si se retuerce
Cada forma tiene un punto blanco, y la pieza une unos con otros. Arrástralos por su borde para girarla. Si no se miran, la tarjeta lo dice:
**Enderezar solo** pone cada uno enfrente del anterior.

## 5. Cámbiala después
Queda en el árbol de la derecha: tócala y cambia allí las formas o la manera de pasar. Con **Verla con sus puntos…** vuelves a girarlos.
"""),
    dict(id="forms-reconocer", title="Forms: cambia los agujeros y los redondeos de una pieza de SolidWorks",
         envs=["forms"], categories=["produccion"], level="inicial", minutes=5,
         techniques=["modelado 3D", "CAD"], programs=["SolidWorks", "Fusion 360", "Inventor"],
         actions=["forms.file.import", "forms.piece.recognize", "forms.piece.unrecognize", "forms.edit.undo"],
         summary="Trae una pieza de otro programa y convierte sus detalles en operaciones que se pueden cambiar.",
         result="La misma pieza, con sus extrusiones, revoluciones, cortes, agujeros y redondeos en el árbol, cada uno con su medida.",
         body_md="""## 1. Trae la pieza
**Importar de otro programa…** (Ctrl+I) lee piezas de SolidWorks, STEP, IGES y otros. El archivo original no se toca.

## 2. Di que sí
Si la pieza tiene extrusiones, agujeros, chaflanes o redondeos, Forms te pregunta si los pone como operaciones. También puedes pedirlo después: toca la pieza
traída en el árbol y pulsa **Reconocer operaciones**.

Es una propuesta de PhootFlow a partir de la forma, no la historia original del archivo. Si al rehacerla no sale exactamente la misma pieza,
no se cambia nada. Lo que no se reconoce se queda como forma.

## 3. Cambia lo que quieras
Toca un agujero en el árbol y escribe otro diámetro. Su croquis tiene los centros con sus cotas, para moverlos.

Si la pieza está hecha de bloques y vaciados rectos, cada uno sale como una extrusión o un corte con su croquis acotado: abre el croquis y cambia
una medida. Las cotas y relaciones son las que Forms propone; puedes quitarlas o poner otras.

- **Torneada**: una revolución con su perfil. Cambia un diámetro o un largo en el croquis.
- **Hueca, con la pared igual**: un vaciado. Cambia el grosor de la pared.
- **Repetida** en línea, en filas o en círculo, o igual a los dos lados: se dibuja una vez y se repite. Cambia cuántas hay o su separación.
- **Un tubo doblado** o una barra que va siempre igual: su forma y su recorrido. Cambia el diámetro, la pared o un codo.
- **De una forma a otra**, como una tolva: una transición, con un croquis en cada punta.

## 4. Vuelve atrás
- **Dejarla como venía**, en una operación, devuelve solo esa a la forma.
- **Quitar lo reconocido**, en la pieza traída, la deja tal como llegó.
"""),
    dict(id="forms-partir", title="Forms: parte en dos lo que no cabe en tu impresora",
         envs=["forms"], categories=["produccion"], level="inicial", minutes=8,
         techniques=["modelado 3D", "impresión 3D", "encajes", "CAD"], programs=["SolidWorks", "Fusion 360"],
         actions=["forms.combine.split", "forms.edit.undo", "forms.file.save_version"],
         summary="Mueve el corte, elige pasadores o cola de milano y lleva las dos piezas a Impresión 3D.",
         result="Dos piezas que encajan, con su nombre, y un trozo de prueba para acertar con la holgura.",
         body_md="""## 1. Por dónde
Elige **Partir**. El plano sale por la mitad del lado más largo: arrástralo o escribe la medida. También puedes cortar **A lo ancho**,
**A lo alto** o por un plano auxiliar. Si el corte pasa por un agujero o un saliente, la tarjeta lo dice y **Esquivarlo** lo aparta lo justo.

## 2. Cómo encajan
- **Pasadores**: unos salientes en una pieza y sus huecos en la otra.
- **Cola de milano**: entra deslizando y no se suelta al tirar.
- Pulsa otra vez el elegido para dejar un corte liso, de los que se pegan.

Las casillas vacías usan lo que Forms propone según lo que cabe. La **Holgura** es el hueco por lado, y depende de tu impresora.

## 3. Las dos piezas
Al pulsar **Partir en dos** se ven una al lado de la otra, con su nombre. Si ya tienes tu impresora en Impresión 3D, también verás si caben.

## 4. Prueba antes la holgura
**Imprimir un trozo de prueba del encaje** lleva a Impresión 3D solo lo de al lado del corte. Imprímelo, junta las dos partes y, si no
entran, sube un poco la holgura.

## 5. Llévalas a imprimir
**Llevar las dos a IMPRESIÓN 3D** abre un trabajo nuevo con ellas. Siguen unidas a la pieza: si la cambias en Forms, allí te avisa. Para mover el
corte, haz doble clic en «Partir 1» en el árbol.
"""),
    dict(id="forms-medidas-con-nombre", title="Forms: medidas con nombre, cambia una y cambia todo",
         envs=["forms"], categories=["produccion"], level="inicial", minutes=8,
         techniques=["modelado 3D", "croquis", "parámetros", "CAD"], programs=["SolidWorks", "Fusion 360"],
         actions=["forms.sketch.new", "forms.draw.rect", "forms.volume.push", "forms.finish.hole", "forms.edit.undo"],
         summary="Ponle nombre a las medidas, haz que unas dependan de otras y cambia la pieza entera escribiendo un solo número.",
         result="Una placa con un agujero que se queda en el centro, mida lo que mida.",
         body_md="""## 1. Una placa con su agujero
Pulsa **Croquis** y elige **Suelo**. Con **Rectángulo** (R), pulsa una esquina, escribe 80x40 y pulsa Intro. Con **Empujar / tirar** (P), toca el rectángulo y escribe 6.
Después elige **Agujero**, escribe 10 en **Diámetro** y toca la cara de arriba, donde sea.

## 2. Ponle nombre a las medidas
Elige la pieza, la primera línea del árbol de la derecha, y baja hasta **PARÁMETROS**. Escribe un nombre y su valor, y pulsa Intro. Haz estos tres:
- largo: 80
- ancho: largo / 2
- grueso: 6

El segundo no es un número, es una cuenta: el ancho será siempre la mitad del largo.

## 3. Úsalos en la pieza
Donde se escribe una medida vale también un nombre o una cuenta:
- En el croquis de la placa: **Ancho** es largo y **Alto** es ancho.
- En la extrusión: **Distancia** es grueso.
- En el croquis del agujero: Centro X es largo / 2 y Centro Y es ancho / 2.

La pieza no cambia: mide lo mismo que antes, pero ahora sabe por qué.

## 4. Cambia una sola
Vuelve a **PARÁMETROS** y escribe 120 en largo. La placa pasa a 120 × 60 y el agujero sigue en el centro. Ctrl+Z lo deshace.

## 5. Ponle límites
Al lado de largo, pulsa **Límites** y escribe 40 en **Desde** y 200 en **Hasta**. Sale un deslizador: tira de él y mira cómo cambia la placa. Una medida
fuera de los límites no se acepta, así nadie rompe la pieza sin querer. Hasta dónde aguanta lo decides tú.

## Si algo no vale
Con un nombre que no existe, lo dice y no cambia nada. Con una medida imposible, como un largo de 0, el árbol marca qué operación falla.
"""),
    dict(id="forms-pomo-torneado", title="Forms: un pomo torneado con su rosca",
         envs=["forms"], categories=["produccion"], level="inicial", minutes=8,
         techniques=["modelado 3D", "croquis", "revolución", "roscas", "CAD"], programs=["SolidWorks", "Fusion 360"],
         actions=["forms.sketch.new", "forms.draw.line", "forms.volume.revolve", "forms.finish.fillet", "forms.finish.hole"],
         summary="Dibuja la mitad del perfil, gíralo como en un torno, redondea el canto y ponle una rosca M6 por debajo.",
         result="Un pomo de 30 mm de diámetro y 30 de alto, con un agujero roscado M6.",
         body_md="""## 1. Media silueta, de frente
Pulsa **Croquis** y elige **Frente**. Lo que gira es medio perfil: un lado va sobre el eje y todo lo demás queda a su derecha.

Elige **Línea** (L) y pulsa en el origen, donde se cruzan los ejes. Para cada tramo, lleva el ratón hacia donde va, escribe el largo y pulsa Intro:
- a la derecha, 6
- hacia arriba, 12
- a la derecha, 9
- hacia arriba, 18
- a la izquierda, 15

Pulsa otra vez en el origen y el contorno se cierra.

## 2. Al torno
Elige **Revolución** (Mayús+R). Arriba deja **Eje** en **Vertical del croquis** y el ángulo en 360, y toca el contorno. Si el dibujo se pasa al otro
lado del eje, no se puede girar y lo dice.

## 3. Quita el canto
En la vista **Iso**, elige **Redondeo** (Mayús+F), toca la arista de arriba, escribe 5 y pulsa Intro.

## 4. La rosca, por debajo
Pulsa la barra espaciadora y elige **Planta inferior**. Con **Agujero**, pulsa **Con rosca**, deja la **Medida** en M6 y escribe 10 en
**Fondo de rosca**. Toca el centro de la base: el imán lo encuentra.

Para que lo rosque un taller, déjala en **Para el taller**. Si lo vas a imprimir en 3D, elige **Modelada**.

## 5. Cámbialo después
Todo queda en el árbol: con doble clic en el croquis vuelves al perfil, y al tocar el redondeo cambias su radio.
"""),
    dict(id="forms-nombre-en-redondo", title="Forms: un nombre en una pieza redonda",
         envs=["forms"], categories=["produccion"], level="inicial", minutes=6,
         techniques=["modelado 3D", "texto", "grabado", "impresión 3D"], programs=["SolidWorks", "Fusion 360"],
         actions=["forms.sketch.new", "forms.draw.circle", "forms.volume.push", "forms.finish.relief"],
         summary="Graba un nombre que rodea un bote, hundido o en relieve, sin que las letras se deformen.",
         result="Un cilindro con un nombre grabado que sigue la curva.",
         body_md="""## 1. La pieza
Pulsa **Croquis** y elige **Suelo**. Con **Círculo** (C), pulsa en el origen, escribe 50 y pulsa Intro. Con **Empujar / tirar** (P), tócalo y escribe 70. Pulsa **Alzado** para verlo de frente.

## 2. Escribe
Elige **Grabar y relieve** (Mayús+X), toca la pared del cilindro y escribe el nombre en la tarjeta. Se ve en la pieza antes de hacerlo. Debajo
eliges la letra y su grosor.

## 3. Que siga la curva
En **EN UNA CARA CURVA**:
- **Envolver**: el texto rodea la pieza y conserva sus medidas.
- **Recto**: va plano, como un sello, y a los lados se estira.

## 4. Hundido o en relieve
Elige **Hundido** o **Relieve** y escribe cuánto. Arrastra el marco para moverlo, tira de una esquina para el tamaño o usa **Alto de la letra**.

## 5. Mira lo que dice
Si pone **Cabe y aguanta**, está bien. Si no, dice qué pasa y te ofrece el arreglo. En **TUS MÍNIMOS** puedes escribir el trazo más fino que hace
tu máquina y la pared que quieres dejar: sin ellos, de eso no avisa.

Pulsa **Grabar**. Queda en el árbol con su nombre: tócalo y cambia el texto cuando quieras.
"""),
    dict(id="forms-chapa-a-dxf", title="Forms: de una chapa doblada al DXF para cortarla",
         envs=["forms"], categories=["produccion"], level="inicial", minutes=8,
         techniques=["modelado 3D", "chapa", "plegado", "corte láser", "CAD"], programs=["SolidWorks", "Fusion 360"],
         actions=["forms.sketch.new", "forms.draw.rect", "forms.volume.push", "forms.sheet.flange", "forms.sheet.unfold"],
         summary="Dobla dos pestañas en una base, ábrela y guarda en DXF el corte y los pliegues, en milímetros.",
         result="Un DXF a tamaño real, con el corte y los pliegues en capas distintas.",
         body_md="""## 1. La base
Pulsa **Croquis** y elige **Suelo**. Con **Rectángulo** (R) dibuja 120x80. Con **Empujar / tirar** (P) dale el espesor de la chapa: 1,5.

## 2. Las pestañas
Elige **Pestaña** y toca las aristas de arriba de dos lados. En la tarjeta están el **Largo por fuera**, el **Ángulo** y el **Radio interior**. Se ven
antes de hacerlas; pulsa Intro.

Si quieres una con otra medida, hazla aparte.

## 3. Ábrela
Pulsa **Desplegar**. A un lado sigue la pieza doblada y al otro sale plana, con su medida y cada pliegue numerado. Si pone **Sale exacto**, cierra
bien y nada se pisa. Si no, en **Por revisar** está cada aviso, con su sitio y, cuando se puede, su arreglo.

## 4. Lo que se alarga al doblar
Al doblar, la chapa se estira, y eso cambia la medida abierta. Lo dice el **Factor K** o el **Descuento**, y depende del material y de la plegadora. El
que viene puesto es orientativo: pide el suyo a tu taller y escríbelo, o haz antes una prueba.

## 5. El archivo
**Guardar DXF…** guarda el corte y los pliegues en capas separadas y en milímetros. Con **Llevar a VECTOR** los tienes como dibujo, a tamaño real.

## Consejo
Dile al taller qué capa se corta y cuál solo se dobla. La lista de pliegues lleva el ángulo, el radio y hacia dónde va cada uno.
"""),
    dict(id="forms-pieza-a-medida", title="Forms: haz una pieza a la medida de otra",
         envs=["forms"], categories=["produccion"], level="intermedio", minutes=10,
         techniques=["modelado 3D", "ensamblajes", "encajes", "CAD"], programs=["SolidWorks", "Fusion 360"],
         actions=["forms.file.new_assembly", "forms.asm.add", "forms.asm.edit", "forms.draw.circle", "forms.volume.push", "forms.asm.project",
                  "forms.asm.finish"],
         summary="Abre una tapa dentro del ensamblaje y hazle el agujero justo donde pasa el tubo, sin medir ni apuntar nada.",
         result="Una tapa con el agujero en su sitio, y el ensamblaje sin choques.",
         body_md="""## 1. Las dos piezas, juntas
En el menú del nombre, elige **Nuevo ensamblaje** y trae las piezas con **Añadir**: por ejemplo, una tapa y un tubo de 12 mm que la atraviesa. Colócalas
como van a ir.

## 2. Entra en la que quieres cambiar
Haz doble clic en la tapa, o elígela y pulsa **Editar aquí**. Las demás se quedan a la vista, más apagadas. Si hay varias copias iguales, pregunta si
cambias todas o solo esa.

## 3. Dibuja apoyándote en la otra
Pulsa **Croquis** y toca la cara de arriba. Con **Círculo** (C) sale **Imán a las otras piezas**, ya puesto. Acerca el ratón al centro del tubo: el imán se pega y dice de qué pieza es. Pulsa,
escribe 12,4 y pulsa Intro.

Esos 0,4 mm de más son el hueco para que entre. Es un punto de partida: depende de cómo lo fabriques.

## 4. Corta
Con **Empujar / tirar** (P), toca el círculo y escribe el grueso de la tapa en negativo: -5 si mide 5.

## 5. Vuelve
Pulsa **✓ Terminar**. El cambio llega al ensamblaje en un paso y se revisan las uniones y los choques. **Cancelar** lo deja como estaba.

## Si la otra no es redonda
**Proyectar arista** copia en tu cara el borde de la otra pieza, como línea de apoyo: toca tu cara y luego la arista. Es una copia: si después mueves
la otra pieza, no se mueve sola.
"""),
    dict(id="forms-maceta", title="Forms: una maceta hueca, lista para imprimir",
         envs=["forms"], categories=["produccion"], level="inicial", minutes=8,
         techniques=["modelado 3D", "transición", "vaciado", "impresión 3D"], programs=["SolidWorks", "Fusion 360"],
         actions=["forms.sketch.new", "forms.draw.circle", "forms.draw.helper", "forms.volume.loft", "forms.finish.shell", "forms.finish.hole"],
         summary="Dos círculos a distinta altura, una transición, un vaciado y el agujero del agua.",
         result="Una maceta de 90 mm de alto con la pared de 3 mm y su desagüe.",
         body_md="""## 1. La base
Pulsa **Croquis** y elige **Suelo**. Con **Círculo** (C), pulsa en el origen, escribe 70 y pulsa Intro.

## 2. La boca, más arriba
Elige **Plano, eje o punto auxiliar** y deja **A una distancia**. Escribe 90 en **Distancia**, toca el suelo y pulsa
**Crear el plano**. Con F se encaja todo a la vista.

El plano queda elegido, así que **Croquis** entra en él: con **Círculo**, pulsa en su centro y escribe 110.

## 3. Une las dos
Elige **Transición**. Las dos formas ya van puestas y en orden. Pulsa **Hacer la transición**.

## 4. Vacíala
Elige **Vaciado**, toca la cara de arriba, que es la que queda abierta, escribe 3 y pulsa Intro. El fondo tiene el mismo grueso que la pared.

## 5. El desagüe
Pulsa **Planta** para mirar desde arriba. Con **Agujero**, escribe 8 en **Diámetro** y toca el centro del fondo.

## 6. Cambia la forma
En el árbol, el plano guarda la altura y cada croquis su diámetro. Cambia uno y la pared y el desagüe se rehacen. Para una boca cuadrada, dibuja
arriba un rectángulo en vez de un círculo.
"""),
    dict(id="forms-botella", title="Forms: una botella tirando de un tubo",
         envs=["forms"], categories=["produccion"], level="inicial", minutes=5,
         techniques=["modelado 3D", "superficies", "grosor", "impresión 3D"], programs=["Fusion 360", "Rhino", "SolidWorks"],
         actions=["forms.surface.stretch", "forms.surface.wall", "forms.surface.solid", "forms.file.export"],
         summary="Un tubo, tres tirones con el ratón y una pared de 2 mm. Sin dibujar nada.",
         result="Una botella de unos 205 mm de alto, cerrada y comprobada, lista para guardar en STEP o imprimir.",
         body_md="""## 1. Un tubo para empezar
Arriba, elige **Superficies**. En **Nueva superficie**, pulsa **Tubo**. Tiene fondo y está abierto por arriba.

## 2. El cuello
Con **Estirar**, coge el borde de arriba y arrastra hacia dentro: la boca se cierra por igual. Vuelve a cogerlo y arrastra hacia arriba para hacer
el cuello. Si quieres una medida justa, escríbela en **Cuánto**.

## 3. La cintura
Coge un punto del costado y arrastra hacia dentro. **Lo de alrededor** dice cuánto acompaña el resto: hacia **Solo esto**, un pellizco; hacia
**Acompaña mucho**, una curva larga. En **Simetría**, **Alrededor** hace lo mismo en toda la vuelta.

## 4. Dale pared
Pulsa **Grosor**. Pone 2 mm hacia dentro; cámbialo si hace falta. Si no cabe, Forms dice el máximo. Cuando pone **Cerrada y comprobada**, ya pesa y se
puede fabricar. **Maciza** la rellena entera.

## 5. Sigue cambiándola
Vuelve a **Estirar** cuando quieras: la pared se rehace sola. Sin grosor ni relleno, la forma es solo una piel: ni pesa ni se imprime, y Forms te
dice qué le falta.

Para llevártela, **Exportar**: STEP para otro programa de diseño, o STL y 3MF para imprimir.
"""),
    dict(id="forms-bote-con-tapa", title="Forms: un bote con su tapa de rosca",
         envs=["forms"], categories=["produccion"], level="inicial", minutes=10,
         techniques=["modelado 3D", "rosca", "impresión 3D"], programs=["SolidWorks", "Fusion 360"],
         actions=["forms.sketch.new", "forms.draw.circle", "forms.volume.push", "forms.finish.thread", "forms.edit.move", "forms.file.export"],
         summary="Tres círculos hacen el bote; la rosca del cuello y su tapa salen juntas, con la holgura para imprimirlas.",
         result="Un bote de 60 mm con el cuello M48 × 3 y su tapa, que se enrosca.",
         body_md="""## 1. El cuerpo
Pulsa **Croquis** y elige **Suelo**. Con **Círculo** (C), pulsa en el origen, escribe 60 y pulsa Intro. Con **Empujar / tirar** (P), toca el círculo, escribe 40 y pulsa Intro.

## 2. El cuello
Pulsa **Croquis**, toca la cara de arriba y dibuja en su centro otro círculo, de 48. Con **Empujar / tirar**, súbelo 14.

Dibuja el cuello con el diámetro de su rosca: 48 mm para una M48.

## 3. El hueco
Otro croquis en lo alto del cuello, con un círculo de 40, y, con **Empujar / tirar**, -51: hacia dentro. El bote mide 54, así que quedan 3 mm de fondo.

## 4. La rosca y su tapa
Elige **Rosca por fuera** y toca la pared del cuello. La medida sale sola: M48. En **Paso** elige 3 mm, que muerde menos la pared y se imprime bien.

Pulsa **Con su tapa**: aparece enroscada en su sitio. **Pared** y **Techo** dicen lo gruesa que es. Pulsa **Poner la rosca**.

## 5. La holgura
Es lo que se separan la rosca y la tapa por cada lado. Vacía, usa la que hayas probado en tu impresora o, si no, 0,2 mm. Es un punto de partida:
imprime antes un cuello corto con su tapa y, si va dura, súbela.

## 6. Mírala por dentro
Con **Mover** (M), toca la tapa y escribe 90 en X: queda al lado. En **Roscas**, elige **Detalladas** para ver la hélice de verdad; tarda unos segundos.

## 7. A la impresora
**Exportar…** y elige STL o 3MF: la hélice va dentro, la veas o no. Imprime la tapa con el techo hacia abajo.

## Si algo no cuadra
Doble clic en la rosca o en la tapa, en el árbol, y se abre otra vez su tarjeta. Al cambiar la rosca, la tapa cambia con ella.
"""),
    dict(id="forms-dos-engranajes", title="Forms: dos engranajes que giran juntos",
         envs=["forms"], categories=["produccion"], level="inicial", minutes=8,
         techniques=["modelado 3D", "engranajes", "ensamblajes", "impresión 3D"], programs=["SolidWorks", "Fusion 360"],
         actions=["forms.volume.gear", "forms.edit.rotate", "forms.asm.clash", "forms.asm.gears", "forms.file.export"],
         summary="Una pareja que engrana a la distancia que necesitas: cada rueda es una pieza, y al girar una gira la otra.",
         result="Un ensamblaje con dos ruedas de 16 y 32 dientes y los ejes a 48 mm: la pequeña da dos vueltas por cada una de la grande.",
         body_md="""## 1. La pareja
En una pieza nueva, elige **Engranajes**. Ya hay una pareja a la vista: en **Dientes** escribe 16 y en **Sus dientes**, 32.

## 2. La distancia que tienes
En **Entre ejes** escribe 48. Cambia el **Módulo**, que es el tamaño del diente, y no los dientes. Las dos ruedas llevan siempre el mismo.

## 3. Los ejes
Escribe 5,4 en **Agujero** y en **Su agujero**: para una varilla o un tornillo de 5 mm, con un poco de sitio para que giren.

Debajo se lee cuánto miden y cuántas vueltas da una por cada una de la otra. Pulsa **Hacer la pareja**.

## 4. Dos piezas, un ensamblaje
Se abre un ensamblaje con las dos ruedas, cada una con su nombre, y una unión **Engrane** entre ellas: los ejes a su distancia, en el mismo plano y con
los dientes encajados. Cada rueda es una pieza de Forms: puedes darle su material, abrirla sola o usarla en otro sitio.

## 5. Gíralas
Toca la rueda pequeña, elige **Girar** y tira del aro. La grande gira a la vez, la mitad y al revés, porque tiene el doble de dientes. Para un giro exacto,
suelta el aro, escribe 45 y pulsa Intro. Con **Choques** compruebas que los dientes no se meten unos en otros.

## 6. Cambia los dientes
Elige una rueda y, en la unión **Engrane**, pulsa **Cambiar**. Con 48 en **Sus dientes**, la rueda se rehace y se coloca sola a su nueva distancia: 64 mm.

## 7. A la impresora
Abre cada rueda con **Abrir en FORMS** y guárdala con **Exportar…** en STL o 3MF. La **Holgura** entre dientes es un punto de partida: si van duras,
súbela y vuelve a imprimir.

## Si te falta otra rueda
En el ensamblaje, elige una rueda y abre **Engranajes**: la nueva engrana con ella, con su mismo módulo. Si ya tienes las dos ruedas sueltas, únelas con
**Engrane**.

## Si tu pareja es de antes
Las parejas que hiciste dentro de una sola pieza siguen igual. Para separarlas, elige una en la lista y pulsa **Pasar a un ensamblaje**.
"""),
    dict(id="forms-ver-por-dentro", title="Forms: mira una pieza o un montaje por dentro",
         envs=["forms"], categories=["produccion"], level="inicial", minutes=5,
         techniques=["modelado 3D", "ensamblajes", "vista en sección"], programs=["SolidWorks", "Fusion 360", "Inventor"],
         actions=["forms.view.section", "forms.asm.section", "forms.asm.see", "forms.measure.tape"],
         summary="Abre la pieza por un plano que mueves con el ratón, deja enteros los ejes y haz transparente lo que tapa.",
         result="Un montaje abierto por la mitad, con el eje entero y la tapa transparente, sin haber cambiado ninguna pieza.",
         body_md="""## 1. Abre la pieza
Elige **Sección**. La pieza se corta por la mitad y lo cortado se ve macizo, de su color y rayado en la vista **Técnico**. Con **Suelo**, **Frente** y
**Lado** cambias de plano.

## 2. Lleva el corte a su sitio
Tira de la flecha: la pieza se va cortando mientras la mueves. Con los dos aros se gira. El imán va a medidas redondas; con Ctrl, sin imán. Para una medida
exacta, escríbela, por ejemplo 12,5, y pulsa Intro. **Invertir** quita el otro lado.

## 3. Por una cara
Toca antes una cara plana, elige **Sección** y pulsa **Por la cara elegida**. El corte pasa justo por ella, y desde ahí lo mueves.

## 4. En un ensamblaje
Es la misma herramienta. En **Se quedan enteras** marca lo que no quieras cortar, como un eje o un tornillo: se ve entero dentro del resto abierto.

## 5. Transparente, en lugar de cortado
Elige **Transparencia**, toca la pieza que tapa y pulsa **Transparente**, o ajústala con el regulador. Con Ctrl eliges varias. Al tocar a través de ella se
elige lo de detrás. **Opaca** la deja como estaba.

## 6. Déjalo como estaba
Con **Ver el corte** se quita y se pone sin perder su sitio. Ctrl+Z deshace cada paso. Se guarda con el documento, pero es solo una forma de mirar: ni la
pieza, ni su peso, ni lo que exportas cambian.
"""),
    dict(id="forms-conjunto-peso-render", title="Forms: de un STEP a un conjunto que pesa y se ve en Render",
         envs=["forms", "render"], categories=["produccion", "fotografia.producto"], level="intermedio", minutes=12,
         techniques=["ensamblajes", "modelado 3D", "CAD", "render"], programs=["SolidWorks", "Fusion 360", "Inventor"],
         actions=["forms.file.new_assembly", "forms.asm.add", "forms.asm.axes", "forms.asm.faces", "forms.asm.clash", "forms.asm.list",
                  "forms.asm.mass", "forms.file.to_render"],
         summary="Trae piezas de un STEP o de Forms, móntalas, mira si chocan y cuánto pesan, y llévalas a Render.",
         result="Un conjunto montado, con su lista de materiales y su peso, y una imagen realista.",
         body_md="""## 1. Trae la pieza que te han pasado
En el botón con el nombre de la pieza está **Importar de otro programa…** (Ctrl+I); también puedes soltar el archivo.
Abre STEP, IGES, Parasolid y piezas sueltas de SolidWorks; un ensamblaje de SolidWorks, no. Forms te enseña qué trae y eliges el cuerpo que entra. Lo que llegue abierto, sin cerrar del todo, solo sirve de referencia, y te lo dice.

Una pieza con miles de agujeros puede tardar un minuto. Mientras tanto se ve el avance y puedes cancelar sin que cambie nada.

## 2. Ponle material
Con **Material**, en la barra de la izquierda, eliges de qué está hecha. Con él, Forms sabe cuánto pesa y Render cómo se ve. Es la misma
biblioteca en los dos.

## 3. Empieza un ensamblaje
En el inicio elige **Un ensamblaje**. Con **Añadir pieza** traes las tuyas de Forms o un STEP; **Otra copia** repite la elegida. La
primera se queda quieta y las demás se montan sobre ella.

## 4. Únelas
- **Eje con eje**: un tornillo en su agujero. Toca lo redondo de una y lo redondo de la otra.
- **Cara con cara**: dos caras que se tocan, o a la distancia que escribas.
- **Fija**: dos piezas que van siempre juntas.

Al elegir una pieza te dice qué le queda libre: si aún puede girar o deslizarse.

## 5. Compruébalo
- **Choques** busca las piezas que se meten una en otra y te lleva a cada sitio.
- **Lista de materiales** sale sola: una fila por pieza, con todas sus copias.
- **Peso y centro** suma lo que pesa todo. Si a una pieza le falta el material, el total sale como parcial.

## 6. Hazle la foto
En el botón con el nombre del ensamblaje elige **Llevar a RENDER**. Llega entero y con sus materiales. Si después cambias una pieza,
Render te avisa y decides si traer el cambio.

## Consejo
Forms no calcula si aguanta: eso lo decide quien fabrica la pieza o quien la calcula.
"""),
    dict(id="motion-rotulo-en-tu-video", title="Un rótulo animado encima de tu vídeo",
         envs=["motion", "video"], categories=["fotografia"], level="inicial", minutes=8,
         techniques=["animación", "rótulos", "montaje de vídeo"], programs=["After Effects", "CapCut", "Canva"],
         actions=["motion.shape.rect", "motion.text.add", "motion.in.slide", "motion.in.letters", "motion.panel.keys", "motion.file.add", "motion.file.to_editor",
                  "video.clip.motion", "motion.export.mov"],
         summary="Un título con su banda, que entra, se queda y se va, puesto encima de tu vídeo.",
         result="El rótulo en tu vídeo, y la animación guardada para cambiarla cuando quieras.",
         body_md="""## Lo que vamos a hacer
Una banda de color que entra desde un lado y, encima, el nombre del sitio escrito letra a letra. El ejemplo lo haces tú aquí
mismo: no hace falta ningún archivo.

## 1. La banda
En Motion, pulsa **Forma** y elige **Rectángulo**. Arrástralo abajo a la izquierda y tira de una esquina para darle su tamaño.

## 2. El nombre
Pulsa **Texto** (T) y escribe «Marea Alta», o el nombre de tu sitio. Arrástralo encima de la banda.

## 3. Que se mueva
Elige la banda y pulsa **Movimiento**. En **Entrada**, elige **Deslizar**. Elige el texto y ponle **Letra a letra**.
En **Salida** puedes elegir cómo se van. Espacio lo reproduce.

Para que el texto empiece un poco después, arrastra su barra en la línea de tiempo.

## 4. Afinar, si quieres
**Puntos** sirve para que algo cambie de sitio, de tamaño, de giro o de opacidad cuando tú digas. **Curva** cambia cómo llega:
**Recta**, **Suave** o **Rebote**.

## 5. Tu logo
**Añadir** (Ctrl+I) trae un dibujo de Vector o un diseño de Graphics por capas. Sigue enlazado: si lo cambias allí, Motion te avisa
y tú decides cuándo actualizarlo.

## 6. Al vídeo
Pulsa **Al Editor** y **Llevar al Editor**. Se pone encima del vídeo que tienes abierto, donde está el cursor, con el fondo
transparente. Allí se mueve, se agranda por las esquinas y se acorta como cualquier otro trozo.

Para cambiarla, haz doble clic en ella o pulsa **Editar en Motion**: se abre con tu vídeo detrás, solo para guiarte. Al volver, ya está
cambiada.

## 7. O sola
**Exportar** la saca en MP4, en un vídeo MOV con transparencia para otro programa, o en imágenes PNG sueltas.

## Consejo
Un rótulo se lee mejor si está quieto al menos dos segundos. Haz que entre y salga deprisa, y déjalo descansar en medio.
"""),
    dict(id="cinematics-anuncio-de-producto", title="Rueda tu producto en 3D",
         envs=["render"], workspaces=["cinematics"], categories=["fotografia.producto"], level="inicial", minutes=8,
         techniques=["cámara", "animación 3D", "vídeo de producto"], programs=["Blender", "Cinema 4D", "KeyShot"],
         actions=["cinematics.bring.scene", "cinematics.camera.around", "cinematics.camera.in", "cinematics.shot.add", "cinematics.view.through",
                  "cinematics.camera.key", "cinematics.panel.anim", "cinematics.anim.turn", "cinematics.panel.lights", "cinematics.light.on", "cinematics.file.export"],
         summary="De una escena de Render a un vídeo corto con varios planos de cámara.",
         result="Un MP4 con tus planos, y el rodaje guardado para cambiarlo cuando quieras.",
         body_md="""## Antes de empezar
Necesitas algo en 3D: una escena de Render, una pieza de Forms, una figura de Sculpt, una prenda de Fashion o un archivo GLB, OBJ, STL, PLY o 3MF.

## 1. Tráelo
En Cinematics, pulsa **Una escena de Render** y elige la tuya. Llega con sus luces, y cada cámara que tenía es ya un plano. Con lo demás
tienes un primer plano hecho.

Todo sigue enlazado: si cambias el original, Cinematics te avisa y tú decides cuándo actualizarlo.

## 2. Mueve la cámara
Pulsa **Cámara** y elige cómo se mueve: **Quieta**, **Acercar**, **De lado**, **Rodear** o **Seguir**. En la escena ves por dónde pasa, y en el
recuadro de abajo, lo que ve. Espacio lo reproduce.

**Objetivo** cambia cuánto entra en la imagen, **Duración** lo que dura el plano y **Desenfoque del fondo** deja nítido solo lo que tú digas.

## 3. A tu manera
Elige **Por la cámara** (C) y mueve la vista como siempre: la cámara se queda como la dejas. Lleva el cursor a otra hora, muévela otra vez y
va de un sitio al otro. Cada sitio es un rombo en la línea de tiempo: se arrastra para que llegue antes o después, y Supr lo quita.

## 4. Más planos
Desde fuera, busca un buen sitio y pulsa **Planos** y **Plano nuevo desde lo que se ve** (N). Arrastra los planos en la línea de tiempo para
cambiar el orden, o su borde para que duren más.

## 5. Que algo se mueva
Toca un objeto y pulsa **Movimiento**: **Girar**, **Desplazar**, **Subir** o **Aparecer** duran lo que el plano. Otro toque en lo mismo coge
solo una de sus partes, como el tapón de un frasco. Aparece una fila con su nombre en la línea de tiempo, con sus rombos. Con el cursor en
otra hora, colócalo donde quieras y se pone otro punto solo.

## 6. La luz
**Luces** cambia la fuerza y el color de cada una, y con **Encender aquí** o **Apagar aquí** lo hace a la hora del cursor. **Entorno** cambia
el fondo.

## 7. Míralo y guárdalo
**Vista previa** lo enseña entero por la cámara. Con **Exportar** eliges **Borrador**, para verlo pronto, o **Normal**, y te dice cuánto tardará.
Puedes seguir trabajando mientras se hace. Si cierras a medias, al volver te ofrece seguir donde estaba.

## Consejo
Un movimiento lento y corto queda mejor que uno grande. Entre tres y cinco segundos por plano suele bastar.
"""),
    dict(id="cinematics-planos-a-video", title="Lleva tus planos 3D a Video",
         envs=["video"], workspaces=["cinematics"], categories=["fotografia.producto"], level="inicial", minutes=4,
         techniques=["montaje de vídeo", "animación 3D"], programs=["Blender", "Premiere", "DaVinci Resolve"],
         actions=["cinematics.file.to_video", "video.file.export"],
         summary="Los planos de Cinematics, en orden, dentro del vídeo que estás montando.",
         result="Un montaje en Video con tus planos enlazados.",
         body_md="""## 1. Hazlos
En Cinematics, pulsa **A Video**. Elige **Todos** o **Este plano** y la calidad: **Borrador** para montar pronto, **Normal** para el final. Te
dice cuánto tardará, y puedes seguir trabajando mientras se hacen.

## 2. Ponlos
Cuando acaba, pulsa **Ponerlos en Video**. Entran detrás de lo que ya tengas, en el mismo orden. Ahí les añades música, títulos y color.

## 3. Cambia lo que quieras
Si luego cambias un plano en Cinematics, Video te avisa y sigue enseñando el de antes. Con **Actualizar** se hace otra vez solo ese plano. Al
llevarlo, cambia en su sitio. Si no te convence, deshacer vuelve al anterior.

Para ir al rodaje desde Video, elige el trozo y pulsa **Editar en Cinematics**.
"""),
    dict(id="engineering-mecanismo", title="Pon en marcha un mecanismo",
         envs=["forms"], workspaces=["engineering"], categories=["produccion"], level="intermedio", minutes=6,
         techniques=["mecanismos", "ensamblajes"], programs=["SolidWorks", "Fusion", "Blender"],
         actions=["engineering.bring.part", "engineering.panel.motor", "engineering.motor.add", "engineering.panel.clash", "engineering.panel.joints",
                  "engineering.panel.limits", "engineering.panel.trace", "engineering.panel.measure"],
         summary="Tu ensamblaje de Forms, moviéndose de verdad: das vueltas a una pieza y las demás la siguen.",
         result="Sabes cómo se mueven tus engranajes, bisagras o bielas, si algo choca y cuánto hueco queda.",
         body_md="""## 1. Tráelo
En Forms, monta el ensamblaje con sus uniones y déjale libre lo que tenga que moverse. En Engineering, pulsa **Proyecto nuevo**, usa **Traer** y
elígelo.

## 2. Pon el motor
Pulsa **Motor**. Elige la pieza en la lista, o tócala en la escena, y pulsa **Poner el motor**.

## 3. Ajústalo
Cambia la **Velocidad** y el **Sentido**. En **Lo que mueve** ves cada pieza que va con él y a qué velocidad: la reducción sale de los dientes. Si
una unión tiene tope, se para ahí y te dice a qué hora.

En la línea de tiempo, arrastra la barra del motor para que empiece antes o después, o sus extremos para que dure más.

## 4. Mira si algo choca
Con un motor puesto, los choques se buscan solos. **Choques** te dice qué piezas se tocan y a qué hora, y en la línea de tiempo sale en rojo.
**Ver** te lleva a ese momento; **Parar ahí** detiene el motor justo antes. Si no lo paras, el movimiento sigue: tú decides.

## 5. Compruébalo
- **Uniones** enseña cómo van unidas las piezas. Se cambian en Forms.
- **Límites** acorta hasta dónde llega una pieza, solo en este proyecto.
- **Recorrido** dibuja por dónde pasa la punta de una pieza.
- **Medir** te da el hueco entre dos piezas, ahora y en el momento en que más se acercan.

## 6. Grábalo
En **Más**, **Rodarlo en Cinematics** lo abre allí con sus motores, para ponerle cámara y luces.

Es solo movimiento: no calcula fuerzas ni si la pieza aguanta.
"""),
    dict(id="video-primer-video", title="Tu primer vídeo",
         envs=["video"], categories=["fotografia"], level="inicial", minutes=10,
         techniques=["montaje de vídeo", "títulos", "color"], programs=["CapCut", "Premiere", "DaVinci Resolve"],
         actions=["video.file.session", "video.file.add", "video.edit.split", "video.panel.clip", "video.panel.step", "video.text.add", "video.file.music",
                  "video.panel.sound", "video.panel.color", "video.format.tall", "video.file.export"],
         summary="De unas fotos y unos vídeos a un vídeo con títulos y música, listo para enseñar.",
         result="Un MP4 en tu equipo, y el montaje guardado para cambiarlo cuando quieras.",
         body_md="""## Antes de empezar
Tus fotos y tus vídeos no se copian ni se cambian: el montaje solo apunta a ellos. No los muevas de carpeta mientras trabajas. Si
los mueves, Video te avisa y los vuelves a enlazar.

## 1. Trae el material
Pulsa **Añadir fotos y vídeos** (Ctrl+I), o suéltalos en la ventana. Para que salga ya montado, empieza por
**Desde una sesión de Events** o **Desde Library**: marcas lo que quieras en orden, eliges cuánto dura y la forma, y pulsas
**Hacer el vídeo**.

## 2. Ordena y corta
Abajo está la línea de tiempo. Arrastra un trozo para cambiarlo de sitio, o sus bordes para que dure más o menos.
- **Partir** (S) corta por el cursor.
- **Quitar** (Supr) saca del vídeo lo elegido. El archivo sigue en tu equipo.
- **Trozo** tiene la duración y el encuadre. También puedes mover y ampliar la imagen tocándola.
- **Paso** cambia cómo se pasa del trozo anterior a este: corte, suave o por negro.

Espacio reproduce y para. Las flechas van imagen a imagen, y F lo enseña a pantalla completa.

## 3. Escribe un título
Pulsa **Texto** y escribe. Arrástralo en la propia imagen y agrándalo por las esquinas.

## 4. Pon música
Pulsa **Música** y elige una canción que puedas usar. En **Volumen** cambias cuánto suena lo elegido. Si alguien habla en un vídeo,
elige ese trozo y marca **Aquí se habla**: la música baja sola mientras dura.

Arriba, **Sonido** cambia las tareas de abajo por las del sonido:
- **Grabar** abre el micrófono y graba tu voz viendo el vídeo. Puedes hacer varias tomas y quedarte con una. Mientras está abierto, lo
  ves en rojo arriba.
- **Pistas** tiene el volumen y el lado de cada pista. **Mudo** la calla y **Solo** deja oír solo esa.
- **Limpiar** quita ruido y graves. **Arreglar la voz** lo hace todo de una vez, y **Oír el antes** te deja comparar.
- **Nivel** elige con qué volumen sale el vídeo entero: para redes, para voz o para televisión.

Para que un sonido suba o baje poco a poco, elígelo y haz doble clic sobre su onda: cada punto se arrastra. Con el botón derecho se quita.

## 5. Ajusta el color
Con un trozo elegido, **Color** cambia la luz, la temperatura y el contraste, y tiene varios estilos.

## 6. Elige la forma
**Formato** cambia entre horizontal, vertical y cuadrado. Cada forma recuerda su encuadre, así que puedes sacar el mismo vídeo en
las tres.

## 7. Sácalo
Pulsa **Exportar** (Ctrl+E) y elige dónde guardarlo. Sale en MP4, hasta 1080p. Si ya hay un vídeo con ese nombre, el nuevo se guarda
con un número al lado.

## Si te equivocas
Ctrl+Z deshace. En **Historial**, abajo, ves cada paso con su imagen y puedes volver a cualquiera, también otro día.
"""),
    dict(id="render-tres-luces", title="Render: tres luces, una a una",
         envs=["render"], categories=["fotografia.producto"], level="inicial", minutes=10,
         techniques=["iluminación", "render"], programs=["KeyShot", "Blender"],
         actions=["render.view.live"],
         summary="Qué hace cada luz de un esquema clásico: la principal, el relleno y el contorno.",
         result="Un objeto con volumen, sombras que se ven por dentro y un borde que lo separa del fondo.",
         body_md="""## 1. Empieza a oscuras
Trae un objeto y elige la escena **Fondo negro**. Quita sus luces: clic derecho en cada una, en la lista de la escena, y **Quitar**.
En **Luz**, baja la **Intensidad** del entorno casi a cero.

Ahora, en **Cámara**, quita la marca de **Medir la luz sola**. Con ella puesta, Render compensa cada cambio y no se nota qué hace cada
luz.

## 2. La principal
Con el **＋** de la lista de la escena, añade una luz de área y arrástrala en el visor: a un lado de la cámara y algo más alta que el objeto. Es la que dice de
dónde viene la luz, así que la mitad del objeto queda a oscuras. Está bien.

## 3. El relleno
Añade otra luz de área al lado contrario, baja y con mucha **Suavidad**. Con la **Potencia** en −3 EV empieza a verse lo oscuro. Si se
notan dos sombras igual de fuertes, sobra relleno.

## 4. El contorno
La tercera va detrás del objeto, alta. Dibuja un borde claro que lo despega del fondo. Ponla algo más fría que las otras: 7500 K en
**Color**.

Si ilumina demasiado el suelo, bájale la potencia o súbela más.

## 5. Comprueba cada una
Elige una luz y pulsa **Ver solo esta luz**. La escena no cambia: solo la ves por separado. Si una luz sola no aporta nada, quítala.

## 6. Si estropea una sola pieza
A veces la luz está bien, pero deja un brillo feo en el cristal. No la muevas: abre **A qué piezas da** y, en la fila de esa pieza, quita
**Brillo**. También puedes quitarle la **Sombra**, o la **Luz** entera. Las demás piezas siguen igual.

## Consejo
Si quieres un brillo en un sitio concreto, pulsa **Brillo donde toques** y toca ahí el objeto: la luz se coloca sola.
Para ahorrarte todo esto, la luz preparada **Estudio** ya trae las tres.
"""),
    dict(id="render-sol-ventana-hojas", title="Render: sol por la ventana y entre hojas",
         envs=["render"], categories=["fotografia.producto"], level="inicial", minutes=8,
         techniques=["iluminación", "sombras", "ambiente"], programs=["KeyShot", "Blender"],
         actions=["render.view.live"],
         summary="La sombra de una ventana o de unas hojas sobre el producto, y cómo hacer que parezca real.",
         result="Una imagen cálida, con la luz de una tarde, sin montar nada alrededor.",
         body_md="""## 1. El sol
Elige la escena **Producto blanco**, quita sus luces y añade un **Sol** con el **＋** de la lista. En el visor, llévalo a un lado y bajo: cuanto más bajo, más
largas las sombras. Ponle 4200 K en **Color**.

Baja la **Intensidad** del entorno a 0,25. Si el entorno ilumina mucho, tapa la sombra.

## 2. Lo que hay delante
En **Sombra de**, elige:
- **Ventana**: un rectángulo de luz, muy limpio.
- **Persiana**: líneas.
- **Hojas**, **Palmera** o **Ramas**: manchas de luz, como al lado de un árbol.
- **Tu imagen…**: lo que tú quieras, por ejemplo tu logotipo. Lo oscuro de la imagen hace sombra.

La sombra cae sobre el objeto y sobre el fondo a la vez. Mueve el sol hasta que la parte importante quede iluminada.

## 3. Que parezca de verdad
Recién puesta queda dura, como recortada. Dos cambios:
- **Fuerza** al 55 %: por la sombra también llega algo de luz.
- **Suavidad** al 40 %: las hojas de verdad están lejos, y su sombra se difumina.

## 4. Lo mismo, en un clic
En las luces preparadas están **Ventana**, **Persiana** y **Entre hojas**. Sirven para probar si la idea te gusta antes de
ajustarla.

## Consejo
Un fondo liso y claro es donde mejor se ven. Con mucho dibujo en el producto, usa una sombra sencilla, como la ventana.
"""),
    dict(id="render-encuadre-enfoque", title="Render: encuadre, objetivo y enfoque",
         envs=["render"], categories=["fotografia.producto"], level="inicial", minutes=8,
         techniques=["encuadre", "profundidad de campo", "render"], programs=["KeyShot", "Lightroom"],
         actions=["render.view.live", "render.output.image"],
         summary="La cámara de Render funciona como la tuya: focal, distancia, altura y diafragma.",
         result="Una foto limpia de producto, con el tamaño que necesitas y lo importante enfocado.",
         body_md="""## 1. Primero, el tamaño
En **Cámara**, elige la proporción según dónde vaya la imagen. Cambiarla al final obliga a encuadrar otra vez.

Con **Guías de tercios** ves las líneas en el visor. No salen en la imagen.

## 2. El objetivo
Cambia el **Objetivo** y mira la forma, no el tamaño: el objeto se queda igual de grande.
- 24 mm: lo de delante crece y las líneas se abren. Sirve para algo monumental, y deforma un producto pequeño.
- 85 a 105 mm: las proporciones se ven como son. Es lo normal en producto.

Si algo se sale, **Encuadrar** mete todo dentro.

## 3. La altura
Baja la **Altura** hasta mirar el objeto casi de frente, un poco desde arriba. Si se ve mucho la parte de arriba, pierde presencia.

## 4. El enfoque
Por defecto está en **Todo nítido**, que es lo que pide una tienda. Para algo más fotográfico:
1. Pulsa **Tocar dónde enfocar** y toca la parte que importa.
2. Ajusta el **Diafragma**. A f/2.8 lo de detrás se ablanda un poco; a f/1.4, mucho.

Mira que la parte enfocada sea de verdad la importante: con un diafragma muy abierto, el propio producto queda borroso por detrás.

## 5. Que no se mueva
Cuando te guste, marca **Bloquear la cámara**. Puedes girar la vista para mirar otra cosa sin perder el encuadre. Y con
**Por la cámara** vuelves a él.

## Consejo
Haz una cámara para cada imagen: la general, el detalle y la vertical. Todas comparten la misma luz.
"""),
    dict(id="render-metal", title="Render: metal que parece metal",
         envs=["render"], categories=["fotografia.producto"], level="intermedio", minutes=10,
         techniques=["materiales", "reflejos", "iluminación"], programs=["KeyShot", "Blender"],
         actions=["render.material.apply", "render.view.live"],
         summary="Un metal casi no tiene color propio: enseña lo que hay alrededor. Se arregla con el entorno y no con el material.",
         result="Acero, oro o latón con reflejos claros y bordes que se leen.",
         body_md="""## Por qué sale negro
Pon **Acero** en un objeto con la escena **Fondo negro**: sale casi negro. El material está bien. Un metal refleja lo que tiene
alrededor, y ahí no hay nada que reflejar.

## 1. Dale algo que reflejar
Elige **Producto blanco**. El mismo acero ya parece acero, porque refleja el fondo claro. En **Luz de** puedes cambiar lo que hay
alrededor:
- **Exposición**: una sala con luces. Es la que más contraste da, y el oro sale con color.
- **Caja de luz**: todo claro y suave. El acero sale limpio y el oro, más apagado.
- **Estudio**: término medio.

Con el **Giro** del entorno mueves los reflejos sin mover el objeto.

## 2. Coloca un reflejo
Elige una luz de área y pulsa **Brillo donde toques**. Toca un borde de la pieza: ahí aparece su reflejo. Las luces grandes y
suaves hacen reflejos anchos; las pequeñas, un punto.

Lo que hace que un metal se lea es el salto de claro a oscuro. Si todo el objeto brilla por igual, quita una luz.

## 3. Ajusta el material
- **Rugosidad** cerca de 0: espejo. Se ve todo lo que hay alrededor, también lo que no quieres.
- Entre 0,15 y 0,3: metal pulido de verdad.
- **Acero cepillado**: con sus líneas. Va bien en piezas grandes y planas.

Deja marcado **Metálico**. A medias no existe ningún metal.

## 4. Que se refleje en el suelo
En **Exposición** sube **Reflejo**: la pieza se ve también debajo, como sobre un cristal. **Difuminado** lo deja
nítido o suave. Sobre fondo negro, con poco basta.

## Consejo
Para joyas, empieza por **Joyería sobre arena**: ya trae los destellos puestos.
"""),
    dict(id="render-textura-tamano-real", title="Render: una textura a su tamaño real",
         envs=["render"], categories=["fotografia.producto"], level="intermedio", minutes=7,
         techniques=["materiales", "texturas"], programs=["KeyShot", "Blender"],
         actions=["render.material.apply"],
         summary="Las maderas, las telas y las piedras de Render miden lo que miden en la realidad. Cómo aprovecharlo y guardar la tuya.",
         result="Un material a escala, con la veta hacia donde quieres, guardado para otras escenas.",
         body_md="""## 1. Comprueba lo que mide el objeto
Si el modelo mide 7 cm, la madera saldrá como un taco de 7 cm, con la veta grande. Si llegó en otra unidad y mide 7 metros,
parecerá un tablero lleno de vetas finas.

Cuando una textura sale rara, casi siempre es esto. Mira la **Escala** del objeto antes de tocar el material.

## 2. Ponla
En **Materiales**, elige una madera y toca la pieza. El **Dibujo** está al 100 %, que es su tamaño de verdad.

## 3. La veta
Con **Giro** le das la vuelta. En una tabla, la veta va a lo largo; en una caja, de lado a lado. Es el detalle que más delata a una
madera falsa.

## 4. Si quieres saltarte la escala
Sube el **Dibujo** para verlo más grande y bájalo para verlo más pequeño. En una pieza diminuta puede quedar mejor algo menor que el
real.

## 5. Hazla tuya
Puedes partir de una foto tuya con **Con tus fotos…**, o cambiar una de las que hay.

Cambia el **Color** para teñirla: tiñe la veta, no la tapa. Un toque de **Barniz** le da brillo por encima.

Después pulsa **Guardar en mis materiales** y ponle un nombre. Se guarda con su color, su giro y su tamaño, y aparece en todas tus
escenas.

## Consejo
Si varias piezas comparten el material, cambiarlo las cambia todas. Pulsa antes **Duplicar y cambiar** para tocar solo una.
"""),
    dict(id="render-foto-detras", title="Render: tu producto dentro de una foto tuya",
         envs=["render"], categories=["fotografia.producto"], level="intermedio", minutes=10,
         techniques=["fotomontaje", "sombras", "render"], programs=["KeyShot", "Photoshop"],
         actions=["render.scene.plate", "render.output.image"],
         summary="El objeto 3D encima de tu mesa, con su sombra. Y cómo sacar solo el objeto y la sombra para montarlos tú.",
         result="Una imagen en la que el producto parece estar en tu foto, o un PNG transparente que ya lleva su sombra.",
         body_md="""## 1. La foto
Haz una foto del sitio vacío, a la altura desde la que quieres ver el producto. Cuanto más lisa sea la superficie, mejor se verá la
sombra.

En **Cámara**, en **Tu foto detrás**, pulsa **Elegir la foto…**. Se copia en la escena, sin sus datos. La tuya no se toca.

## 2. Cuadra la mesa
Aparece una rejilla en el suelo. Gira y acerca la cámara hasta que siga la superficie de tu foto: es lo que hace que el producto se
apoye y no flote. Con **Tamaño**, **A lo ancho** y **A lo alto** eliges qué parte de la foto se ve.

## 3. La misma luz
Mira de dónde viene la luz en tu foto y pon ahí la luz principal. Si la ventana está a la izquierda, la sombra tiene que caer a la
derecha. Copia también si es cálida o fría, con **Color**.

**Su sombra** dice cuánto oscurece la foto. Compárala con la de otra cosa que salga en ella.

## 4. Sácala
Pulsa **Renderizar · F12**. Cada cámara lleva su foto, así que puedes tener varias en la misma escena.

## 5. Solo el objeto y su sombra
Si prefieres montarlo tú, marca **Fondo transparente** y sube **Su sombra**. El PNG sale con el producto y una sombra suave alrededor,
lista para poner encima de lo que quieras en Edits o en Graphics.

## Consejo
Lo que delata un montaje casi nunca es el objeto: es la sombra, demasiado negra o hacia el lado contrario.
"""),
    dict(id="render-tus-materiales", title="Render: un material hecho con tus fotos",
         envs=["render"], categories=["fotografia.producto"], level="intermedio", minutes=8,
         techniques=["materiales", "texturas"], programs=["KeyShot", "Blender"],
         actions=["render.material.photos", "render.material.apply"],
         summary="Fotografía una tela, una madera o un papel y ponlos en tu producto a su tamaño real.",
         result="Tu propio material, a escala, guardado para otras escenas.",
         body_md="""## 1. La foto
De frente, con luz suave y sin brillos. Mide el trozo que sale: te hará falta. Si es una tela de 20 cm de ancho, apunta 200 mm.

## 2. Conviértela en material
En **Materiales**, pulsa **Con tus fotos…** y elígela. Render la prepara para que se repita sin juntas y le saca un relieve
aproximado.

¿Tienes una textura comprada o descargada, con varias imágenes? Elige una cualquiera: el color, el relieve y la rugosidad vienen
juntos si están en la misma carpeta con el mismo nombre.

## 3. Su tamaño
En **Mide**, escribe el ancho real de lo que fotografiaste. Así los hilos de la tela salen como son, y no como cuerdas.

Con **Relieve** subes o bajas la profundidad. Sale de las luces y sombras de la foto, así que es una aproximación: si tu foto tiene
manchas oscuras, bájalo.

## 4. Remátalo
Una tela apenas brilla: sube la **Rugosidad**. Una madera barnizada lleva un poco de **Barniz**. Con **Giro** pones la veta o el hilo en
su dirección.

**Guardar en mis materiales** lo deja listo para otras escenas.

## Consejo
Usa fotos tuyas o con permiso. Que una imagen esté en internet no quiere decir que se pueda usar.
"""),
    dict(id="render-por-dentro", title="Render: enseña cómo está hecho",
         envs=["render"], categories=["fotografia.producto"], level="intermedio", minutes=10,
         techniques=["despiece", "corte", "render"], programs=["KeyShot", "Blender", "Cinema 4D"],
         actions=["render.camera.explode", "render.camera.cut", "render.output.turntable"],
         summary="Las piezas separadas en el aire, o el producto cortado para ver el interior.",
         result="Una imagen de despiece, otra de corte y un vídeo que lo abre y lo cierra.",
         body_md="""## Antes
El modelo tiene que venir en piezas. Si todo es una sola malla, no hay nada que separar; cortarla sí se puede.

## 1. Una cámara para esto
Añade otra cámara. El despiece y el corte son de cada una: la foto normal sigue como estaba y el modelo no cambia.

## 2. Separa las piezas
En **Cámara**, sube **Separar**. **Hacia dónde** elige entre ponerlas en fila o llevar cada una desde el centro hacia fuera. En fila se entiende
mejor el orden de montaje.

Aléjate un poco: separadas ocupan más.

## 3. O córtalo
Pon **Separar** a cero y sube **Cortar**. **Se corta** dice por dónde. Lo macizo sale macizo y lo hueco, hueco.

- **Dejar entera la pieza elegida**: un eje o un tornillo que quieres ver completo dentro de la caja cortada.
- **Pintar el corte**: la cara cortada, de un color que se distinga.

## 4. En movimiento
En la salida elige **Giro 360°** y marca **Abrir y cerrar**: el producto se abre a media vuelta y se vuelve a montar.

Para que se abra sin girar, haz dos cámaras iguales, una montada y otra separada, y saca el **Vídeo** entre ellas.

## Consejo
Un despiece con todo separado al máximo no se entiende. Baja hasta que cada pieza parezca que va a volver a su sitio.
"""),
    dict(id="render-acabados-web", title="Render: todos los colores de un producto, y uno que gira en tu web",
         envs=["render"], categories=["fotografia.producto"], level="inicial", minutes=8,
         techniques=["variantes", "tienda", "render"], programs=["KeyShot", "Blender"],
         actions=["render.materials.finish", "render.output.finishes", "render.output.web"],
         summary="Guarda cada versión con su nombre, sácalas todas de una vez y haz una página que se gira con el dedo.",
         result="Una foto igual de cada color y un archivo para tu tienda.",
         body_md="""## 1. Guarda los acabados
Pon los materiales de la primera versión. En **Materiales**, pulsa **Guardar este acabado** y dale un nombre, como «Azul y marrón».

Cambia los colores o los materiales y guarda el siguiente. Un clic en la lista vuelve a cualquiera de ellos. Con el botón derecho puedes
guardar ahí lo de ahora, cambiarle el nombre o quitarlo.

La luz y las cámaras son las mismas para todos: así las fotos de la tienda salen iguales.

## 2. Sácalos todos
Elige en la salida qué quieres: una **Imagen**, un giro o un vídeo. Vuelve a **Materiales** y pulsa **Renderizar todos**. Sale un archivo por
acabado, con su nombre.

## 3. El giro para la web
En la salida elige **Giro 360°** y, en la lista, **Página web**. Sale un solo archivo .html de 1 o 2 MB con 36 fotos dentro. Se gira con el
dedo, con el ratón o con las flechas, y no pide nada a internet.

Ábrelo con doble clic para probarlo. Para ponerlo en tu página, súbelo a tu web e insértalo en un marco (iframe). Algunas tiendas no dejan
subir archivos .html: ahí sirven las **36 fotos** sueltas con el visor de la propia tienda.

## Consejo
Usa un fondo claro y liso. Lo que sobra alrededor de las fotos se rellena con el color de su esquina.
"""),
    dict(id="render-a-studio-cine", title="Render: del render a Studio, halo y color de cine",
         envs=["render", "studio"], categories=["fotografia.producto"], level="intermedio", minutes=10,
         techniques=["halo", "color", "render"], programs=["Lightroom", "Blender"],
         actions=["render.output.image"],
         summary="El brillo alrededor de un neón se hace en Render; el color final, en Studio. Por qué en ese orden.",
         result="Una imagen de noche con su resplandor y su color, sin tocar el modelo.",
         body_md="""## 1. Una escena que lo pida
Hace falta algo que dé luz: un rótulo, una pantalla o una bombilla. En **Materiales**, ponle **Neón** y ajusta **Brilla**.

Usa la escena **Fondo negro** y baja la **Potencia** de sus luces unos 3 EV. En **Cámara**, quita **Medir la luz sola**: si no, Render
aclara la escena entera y el neón sale blanco.

## 2. El halo
En **Cámara**, sube el **Halo** a un 45 %. Cada tubo suelta un resplandor de su propio color. **Alcance** dice hasta dónde llega: corto
para un rótulo pequeño, largo para una calle con niebla.

Hazlo aquí y no después: Render sabe qué brilla más que el blanco. En una foto ya acabada, un fondo blanco y un neón son iguales.

## 3. Sácala
Pulsa **Renderizar · F12**. Guarda en PNG o en TIFF, sin pérdida: vas a seguir editando.

En el resultado, pulsa **Retocar en STUDIO**.

## 4. El color
La primera vez que se abre una imagen, Studio le propone una **Exposición**. En una escena de noche puede sobrar: ponla a 0.

En **Presets**, elige **Noche** y pasa el ratón por la lista: cada uno se ve antes de aplicarlo. Uno que funciona con casi todo es el de
azules en las sombras y naranjas en las luces. Baja después lo que se pase.

En **Flash, grano y película** hay un poco de grano. Un render es demasiado limpio, y el grano lo acerca a una foto.

## 5. Si quieres cambiar la escena
Pulsa **Volver a RENDER**, cambia lo que haga falta y saca otra imagen. Es un archivo nuevo: lo que retocaste en Studio sigue en el
anterior. Puedes copiar los ajustes de una a otra.

## Consejo
Deja el halo por debajo de lo que te pide el cuerpo. Si se nota antes que el producto, sobra.
"""),
    dict(id="sculpt-dibujo-a-figura", title="Sculpt: de tu dibujo a una figura 3D",
         envs=["sculpt"], categories=["ilustracion", "produccion"], level="inicial", minutes=15,
         techniques=["escultura digital", "modelado 3D", "impresión 3D"], programs=["ZBrush", "Blender", "Nomad Sculpt"],
         actions=["sculpt.file.vector", "sculpt.part.depth", "sculpt.brush.symmetry", "sculpt.mesh.subdivide", "sculpt.mesh.remesh",
                  "sculpt.file.save_version", "sculpt.file.export", "sculpt.file.to_render"],
         summary="Trae un personaje dibujado por capas, dale profundidad a cada parte, esculpe los detalles y llévalo a Render o a un archivo 3D.",
         result="Tu dibujo convertido en una figura que se puede mirar por todos los lados, guardada en GLB, OBJ, 3MF o STL.",
         body_md="""## Antes de empezar
Prepara el dibujo en Vector, o en un SVG, con **cada cosa en su capa**: la cabeza, los ojos, el cuerpo, los brazos. Cada capa será
una parte de la figura. Las capas de delante se apoyan en las de detrás.

¿Sin dibujo? También puedes empezar con una **Esfera** u otra forma: tienes una guía para eso.

## 1. Trae el dibujo
Pulsa **Traer un dibujo de VECTOR o un SVG…** (Ctrl+I), o suéltalo en la ventana. Sculpt le da volumen a cada parte y te propone
una profundidad. Tu dibujo no cambia.

## 2. Dale profundidad a cada parte
Un dibujo plano no dice cuánto sobresale cada cosa: eso lo decides tú. Pulsa **De lado** para verlo mejor y ajusta, a la derecha:
- **Grosor**: lo gorda que es la parte.
- **Relieve**: plana como una galleta o redonda.
- **Adelanto**: lo que sale hacia delante.

Con **Siguiente ›** pasas a la otra parte. Al acabar, pulsa **Así está bien: a esculpir**. Puedes volver con **Profundidad**.

## 3. Esculpe
Elige un pincel a la izquierda y arrastra sobre la figura. Para girarla, arrastra fuera de ella o con el botón central (o el
derecho); con Ctrl la mueves y con Mayús te acercas. Se trabaja en una parte cada vez:
- **Arcilla** añade material y **Dibujar** saca un cordón.
- **Estirar** lleva una zona con el ratón, e **Inflar** le da volumen.
- **Suavizar** quita bultos. Con Mayús, cualquier pincel suaviza.
- **Aplanar**, **Pellizcar** y **Recortar plano** marcan planos y aristas.
- **Textura** deja escamas, poros o el relieve de una foto tuya.

Casi todos hacen lo contrario con Ctrl. Con [ y ] cambias el tamaño. **Simetría X** (X) repite cada trazo al otro lado, y lo
que pintas con **Máscara** no se mueve.

## 4. Si te falta detalle
En la pestaña **Malla**, **Subdividir** (Mayús+D) parte cada triángulo en cuatro. Si has estirado mucho una zona y se ve basta,
**Remallar** (Ctrl+R) reparte los triángulos por igual. **Reducir** deja menos. Los tres se deshacen con Ctrl+Z.

## 5. Añade otras piezas
Están en la pestaña **Crear**, dentro de **Más**:
- **Tornear un perfil…** gira una línea alrededor de un eje: un jarrón, una seta, un sombrero.
- **Extruir un trazo…** le da grosor a una línea.
- **Traer un modelo 3D…** abre un STL, OBJ, GLB, 3MF o PLY para seguir esculpiéndolo. Si el archivo no dice en qué unidades está,
  Sculpt te pregunta cuánto mide.

## 6. Pinta
En la pestaña **Color** (B) eliges un color y pintas sobre la figura; tu dibujo sigue debajo. Con Alt + clic coges un color de ella,
**Rellenar** cambia una zona entera y **Borrar lo pintado** la deja como estaba.

## 7. Si cambias el dibujo
Sigue en Vector cuando quieras. Al volver, Sculpt te dice qué ha cambiado, y con **Poner al día** lo recoge. Lo que ya has
esculpido no se toca.

## 8. Llévala fuera
La figura se guarda sola; Ctrl+S guarda además una versión a la que puedes volver.
- **Enviar a RENDER** la pone en una escena con luz. Si luego la cambias aquí, Render te avisa.
- **Exportar…** (Ctrl+E) la saca en GLB, OBJ o 3MF, con su color, o en STL, solo la forma. El 3MF y el STL salen de pie, listos para
  imprimir. Si hay partes sueltas o que se cortan, te lo dice al acabar.
- En Impresión 3D, tráela desde allí: aparece en la lista con las piezas de Forms.

Si copias una figura a otro equipo, lleva su carpeta entera: lo esculpido va en archivos aparte, al lado del principal.

## Consejo
Para imprimir en 3D a color, usa 3MF; para un solo color, vale STL. Los dos van en milímetros: pon antes en Sculpt la altura que
quieres. Las partes salen como cuerpos sueltos que se tocan. Para unirlas, llévala a Impresión 3D: allí se hace una sola piel.
"""),
    dict(id="sculpt-cabeza-volumenes", title="Sculpt: una cabeza por volúmenes",
         envs=["sculpt"], categories=["ilustracion"], level="inicial", minutes=15,
         techniques=["escultura digital", "proporciones"], programs=["ZBrush", "Nomad Sculpt", "Blender"],
         actions=["sculpt.file.vector", "sculpt.part.depth", "sculpt.brush.symmetry", "sculpt.brush.clay", "sculpt.view.style_shape"],
         summary="Empieza por cinco formas sencillas y no por la cara: cráneo, mandíbula, cuello, nariz y orejas.",
         result="Una cabeza bien proporcionada, vista de frente y de lado, lista para ponerle los ojos y la boca.",
         body_md="""## 1. Dibuja las formas
En Vector, pon cada cosa en su capa, de atrás hacia delante: cuello, una sola oreja, cráneo, mandíbula y nariz. Bastan formas
redondas. El cráneo es casi un círculo; la mandíbula empieza a media altura del cráneo y se estrecha hacia la barbilla.

Tráelo a Sculpt con Ctrl+I.

## 2. Mírala de lado
De frente todo parece bien. Pulsa **De lado** y ajusta cada parte, pasando de una a otra con **Siguiente ›**:
- El cráneo es casi tan hondo como ancho: sube su **Grosor**.
- La mandíbula puede salir montada encima del cráneo, como una máscara. Elige **En su plano, sin apoyarse** y dale algo de
  **Adelanto**.
- La oreja va fina, también en su plano, y con **Igual al otro lado** marcado.
- La nariz se queda apoyada en la cara, y sale poco.

## 3. Comprueba la silueta
En **Estilo**, elige **Silueta**: la cabeza entera en negro. Gírala. Si no se reconoce una cabeza así, los detalles no la van a
arreglar. Vuelve a **Mate** para seguir.

## 4. Las cuencas y los pómulos
Pulsa **Así está bien: a esculpir** y comprueba que **Simetría X** está puesta. Usa un pincel grande, con poca fuerza:
- **Arcilla** con Ctrl hunde las dos cuencas de los ojos.
- **Inflar** saca los pómulos, y un toque de **Dibujar** la barbilla.
- **Suavizar** une unas zonas con otras.

Cada trazo afecta a una sola parte, la que tocas primero.

## Consejo
Gira la cabeza cada poco. Si solo trabajas de frente, los pómulos acaban saliendo como dos bolas, y no se nota hasta el final.
"""),
    dict(id="sculpt-color-vida", title="Sculpt: color que da vida",
         envs=["sculpt"], categories=["ilustracion"], level="inicial", minutes=12,
         techniques=["pintura de figuras", "color"], programs=["ZBrush", "Nomad Sculpt"],
         actions=["sculpt.color.paint", "sculpt.color.fill", "sculpt.color.pick", "sculpt.color.erase", "sculpt.color.edges", "sculpt.mesh.subdivide"],
         summary="Ojos con brillo, mejillas suaves y volúmenes que se leen mejor, pintando encima del dibujo.",
         result="La misma figura, con mirada y con los relieves marcados. El color de tu dibujo sigue debajo.",
         body_md="""## 1. Un ojo en tres toques
Abre la pestaña **Color** (B) y acércate a un ojo. Con la **Simetría X** puesta, el otro se pinta solo. Pon el **Borde** bajo,
para que el pincel corte limpio, y da tres toques, cada uno más pequeño:
1. El iris, del color que quieras.
2. La pupila, casi negra.
3. Un punto blanco arriba, a un lado del centro. Es lo que más vida le da.

## 2. Mejillas y sombras suaves
Sube el **Borde** al 100 % y baja la **Fuerza** a un 35 %. Con un color algo más cálido que la piel, da dos pasadas en las mejillas.
Con uno más oscuro del mismo tono, pasa por debajo del labio y de la barbilla.

Alt + clic coge un color de la figura.

## 3. Marca los relieves
Si la parte tiene pliegues, bordes o surcos, elígela y baja hasta **Aristas y huecos**:
- **Aclarar aristas** aclara lo que asoma.
- **Oscurecer huecos** oscurece lo hundido.
- **Ancho** dice lo grande que es el detalle que busca.

Empieza por un 50 %. Una parte lisa se queda igual, porque no tiene nada que marcar.

## 4. Si no te gusta
**Borrar lo pintado** quita solo donde pasas, y **Quitar todo lo pintado** deja la parte con su color de antes.

## Consejo
Mírala de lejos. Si los ojos se leen en pequeño, están bien.
"""),
    dict(id="sculpt-formas-basicas", title="Sculpt: un muñeco con formas básicas, sin dibujo",
         envs=["sculpt"], categories=["ilustracion"], level="inicial", minutes=12,
         techniques=["escultura digital", "proporciones"], programs=["Nomad Sculpt", "Blender", "ZBrush"],
         actions=["sculpt.edit.move", "sculpt.edit.rotate", "sculpt.edit.scale", "sculpt.part.duplicate", "sculpt.part.mirror", "sculpt.brush.symmetry"],
         summary="Empieza con una esfera, añade otras formas, colócalas y esculpe encima. No hace falta dibujar nada.",
         result="Un muñeco de nieve con cabeza, nariz y brazos, listo para darle detalle.",
         body_md="""## 1. La primera forma
Abre Sculpt sin ninguna figura. Donde pone **O empieza con una forma**, pulsa **Esfera**: es el cuerpo. Mide 60 mm; si quieres otra
medida, escríbela en **Alto**.

## 2. La cabeza
Añade otra esfera con **Forma básica** (en el diseño nuevo, en **Formas**). Las siguientes salen delante de la figura, más pequeñas y con
el asa puesta. Arrastra la flecha que sube hasta que se apoye en el cuerpo.

¿Necesitas una medida exacta? Arrastra un poco, escribe los milímetros y pulsa Intro.

## 3. La nariz
Añade un **Cono**. Sale de pie:
1. Con **Girar**, túmbalo hacia delante. Va de 15 en 15 grados; con Ctrl, libre.
2. Con **Escalar**, hazlo pequeño. Por un solo eje, se estira.
3. Con **Mover**, ponlo en la cara, un poco metido para que no quede flotando.

## 4. Los brazos
Añade una **Cápsula**, gírala y llévala a un lado. **Al otro lado** hace el segundo brazo, reflejado. **Duplicar** hace una copia igual:
sirve para los botones.

## 5. A esculpir
Elige una parte y un pincel, como en cualquier figura. **Estirar** saca una mejilla; **Suavizar** quita un bulto. Cada parte es
independiente, así que puedes seguir moviéndolas después.

## Qué cambia al girar
Si una parte viene de un dibujo, moverla no la separa de él. Al girarla o cambiarle el tamaño se queda con su propia malla: ya no
le afectan el grosor ni el relieve. Lo esculpido y lo pintado van con ella.

## Consejo
Mete siempre un poco una forma dentro de otra. Si solo se rozan, al girar la figura se ve la rendija, y al imprimirla se suelta.
"""),
    dict(id="sculpt-textura", title="Sculpt: escamas, poros o una foto tuya en relieve",
         envs=["sculpt"], categories=["ilustracion"], level="intermedio", minutes=10,
         techniques=["texturas", "detalle"], programs=["ZBrush", "Nomad Sculpt", "Blender"],
         actions=["sculpt.brush.texture", "sculpt.brush.texture_photo", "sculpt.brush.mask", "sculpt.mesh.subdivide"],
         summary="Un pincel que deja un dibujo en relieve: seis ya hechos o el que saques de una imagen.",
         result="Una piel con escamas que casan entre sí y un motivo tuyo estampado donde quieras.",
         body_md="""## 1. Primero, la malla
El relieve se hace moviendo puntos: si la parte tiene pocos, las escamas salen borrosas. Cuando pasa, la ficha del pincel te lo dice
y ofrece **Subdividir esta parte**. Deja la textura para el final, con la forma ya decidida.

## 2. Elige el dibujo
Coge el pincel **Textura** (T). Trae **Escamas**, **Poros**, **Cuero**, **Corteza**, **Piedra** y **Tejido**. Debajo:
- **Mide**: lo grande que es una escama o un poro.
- **Sale**: cuánto asoma.
- **Giro**: hacia dónde mira.

## 3. Llena una zona
Con **Al pasar**, el dibujo queda por donde pasas. Insistir no lo engorda, y dos trazos seguidos casan sin que se note la unión. Si
cambias un ajuste, empieza otra capa encima de la anterior.

Con Ctrl, el dibujo se hunde. Con **Máscara**, tapa antes los ojos o las uñas.

## 4. Una foto tuya
Pulsa **Una foto tuya…** y elige una imagen. Lo claro sale y lo oscuro se hunde. Se guarda solo el relieve, en este equipo.

Van mejor las que tienen luz de lado y un solo asunto: una corteza, un encaje, un logotipo en blanco y negro. Una foto con mucho color
y poca sombra apenas da relieve.

## 5. Un motivo, una sola vez
Con **Estampa**, cada clic pone el dibujo entero, tan grande como el pincel. Sin soltar, arrastra para girarlo. Es lo que quieres para
un escudo o un botón.

## Consejo
Menos es más: si **Sale** se pasa de la mitad de lo que **Mide**, deja de parecer piel. Aléjate y mírala en **Mate**.
"""),
    dict(id="sculpt-malla", title="Sculpt: subdividir, remallar o reducir",
         envs=["sculpt"], categories=["ilustracion", "produccion"], level="inicial", minutes=6,
         techniques=["malla", "escultura digital"], programs=["ZBrush", "Blender", "Nomad Sculpt"],
         actions=["sculpt.mesh.subdivide", "sculpt.mesh.remesh", "sculpt.mesh.reduce"],
         summary="Tres botones que cambian los triángulos de una parte. Para qué sirve cada uno y qué se pierde.",
         result="Sabrás cuál toca en cada momento, y cómo mirar si hace falta.",
         body_md="""## Primero, mira la malla
En **Estilo**, elige **Alambre**: verás los triángulos. Abajo, al lado, pone cuántos hay. Los tres botones están en la
pestaña **Malla** y cambian solo la parte elegida.

## Subdividir: me falta detalle
**Subdividir** (Mayús+D) parte cada triángulo en cuatro. La forma no cambia, y caben detalles más pequeños. Úsalo justo antes de
hacer párpados, uñas o costuras.

Cuesta: dos veces seguidas son 16 veces más triángulos. Hazlo solo en la parte que lo necesita.

## Remallar: he estirado mucho
Si con **Estirar** sacas un cuerno o un ala de sombrero, ahí los triángulos quedan largos y el pincel deja marcas.
**Remallar** (Ctrl+R) los reparte por igual. Con **Los mismos** basta casi siempre.

Qué se pierde: las puntas y los bordes muy finos se redondean un poco. Si pasa, Sculpt te lo dice. Deshaz y elige **El doble**.

## Reducir: pesa demasiado
**Reducir** quita triángulos y conserva la forma. Va bien al acabar, antes de compartir o de llevar la figura a otro programa.
Qué se pierde: los detalles más pequeños. Lo que tapes antes con **Máscara** no cambia.

## Un orden que funciona
1. Forma general, con pocos triángulos.
2. **Remallar** si has estirado.
3. **Subdividir** donde vayan los detalles.
4. **Reducir** al final, solo si hace falta.

Los tres se deshacen con Ctrl+Z.
"""),
    dict(id="sculpt-a-impresora", title="Sculpt: de la figura a la impresora 3D",
         envs=["sculpt"], workspaces=["print3d"], categories=["produccion"], level="inicial", minutes=10,
         techniques=["impresión 3D", "revisión de mallas"], programs=["Bambu Studio", "PrusaSlicer", "Cura"],
         actions=["sculpt.file.to_print", "sculpt.file.export"],
         summary="Ponle su medida, llévala a Impresión 3D, únela en una sola piel y mira qué puede fallar.",
         result="Una figura revisada y unida, lista para tu programa de impresión.",
         body_md="""## 1. Ponle su medida
En Sculpt, escribe la altura que quieres en **Alto**. La figura entera cambia con ella. Hazlo antes de salir: así ves si un dedo o una
oreja se quedan demasiado finos.

## 2. Llévala
Pulsa **Llevar a IMPRESIÓN 3D**. La figura entera llega como una sola pieza a un trabajo nuevo. Queda enlazada: si la cambias en
Sculpt, allí te avisa.

## 3. Únela
Pulsa **Revisar ›**. Una figura hecha por partes da siempre dos avisos: que la superficie se atraviesa a sí misma y que son varios
cuerpos sueltos. Es normal, porque la cabeza se mete en el cuello y los brazos en el cuerpo.

Pulsa **Una sola piel**. Los une y quita lo que quedaba dentro. Al acabar, gira la figura y mira las zonas finas: ojos,
cejas y dedos son lo que más puede cambiar. Tu figura de Sculpt no se toca.

## 4. Lo que queda
- Si alguna zona empieza en el aire, hará falta un soporte. **Ir al sitio** te la enseña.
- Si apoya poco, puede volcar a media impresión. En **Ver posturas** hay otras maneras de ponerla.
- **Completar la ficha…** pide los datos de tu impresora. Sin ellos no puede decirte si cabe, ni si las paredes son demasiado finas.

## 5. Guárdala
En **Bandeja**, colócala y guarda el archivo, o ábrelo en tu programa de impresión.

## Consejo
Que no salga ningún aviso no asegura que salga bien. Si la figura es grande, imprime antes una pequeña.
"""),
    dict(id="sculpt-cara", title="Sculpt: ojos, nariz, boca y orejas",
         envs=["sculpt"], categories=["ilustracion"], level="intermedio", minutes=25,
         techniques=["escultura digital", "rostro"], programs=["ZBrush", "Nomad Sculpt", "Blender"],
         actions=["sculpt.part.depth", "sculpt.mesh.subdivide", "sculpt.brush.inflate", "sculpt.brush.draw", "sculpt.brush.symmetry"],
         summary="Los rasgos se dibujan como partes y se rematan con dos pinceles. Sigue a la guía de la cabeza por volúmenes.",
         result="Una cara propia, con párpados, labios, aletas en la nariz y orejas con su hueco.",
         body_md="""## 1. Dibuja los rasgos
Vuelve al dibujo de tu cabeza y añade capas por delante. Con dibujar un solo ojo vale:
- El ojo: el blanco con forma de almendra, el iris y la pupila, los tres en la misma capa.
- Párpado de arriba y párpado de abajo: dos líneas gruesas del color de la piel, cada una en su capa.
- Labio de arriba y labio de abajo: dos formas, en dos capas.

El iris va algo tapado por el párpado de arriba. Si se ve entero, la mirada parece asustada.

Guarda el dibujo, vuelve a Sculpt y pulsa **Añadir también las nuevas**. Lo que ya habías esculpido no se toca.

## 2. Que se apoyen en la cara
Cada rasgo tiene que ir en **Sobre otra, siguiendo su curva**; en la lista de debajo, elige la mandíbula. Marca **Igual al otro lado** en el ojo y en los
párpados. Dale al párpado de arriba más **Grosor** que al de abajo.

## 3. La nariz
Elige la nariz y **Subdividir**: es una parte pequeña y viene con pocos triángulos.
- Con **Inflar**, un toque a cada lado de la punta: las aletas.
- Desde abajo, **Dibujar** con Ctrl y un pincel pequeño: los agujeros.

## 4. Las orejas
**Subdividir** también. Ponte de tres cuartos y, con **Dibujar** y Ctrl, haz un surco que siga el borde de la oreja por dentro. Un
**Suavizar** corto y ya parece una oreja.

## 5. La expresión
Con **Estirar** y poca fuerza, sube o baja las comisuras y los párpados. Medio milímetro cambia la cara entera.

## Consejo
**Simetría X** ayuda hasta aquí. Para el último toque, quítala: ninguna cara es igual por los dos lados.
"""),
    dict(id="sculpt-manga-pliegues", title="Sculpt: tela y pliegues a mano, una manga",
         envs=["sculpt"], categories=["ilustracion", "moda"], level="intermedio", minutes=20,
         techniques=["pliegues", "escultura digital"], programs=["ZBrush", "Nomad Sculpt"],
         actions=["sculpt.mesh.subdivide", "sculpt.brush.draw", "sculpt.brush.pinch", "sculpt.brush.smooth", "sculpt.color.edges"],
         summary="Dónde nacen los pliegues de una manga y cómo hacerlos con un cordón, un surco y un pellizco.",
         result="Una manga con pliegues creíbles en el codo, en el puño y en el hombro.",
         body_md="""## Dónde salen
La tela se arruga donde sobra y tira de donde está sujeta. En una manga son tres sitios: por dentro del codo, encima del puño
y debajo del hombro. En lo demás, casi nada: una manga arrugada por todas partes no parece tela.

## 1. La manga
Dibuja en Vector la manga, el puño y la mano, cada uno en su capa. Que la manga doble un poco por el codo.

En Sculpt, si te sale otra manga al otro lado, quita la marca de **Igual al otro lado** en cada parte. Pon el puño y la mano
**En su plano, sin apoyarse**. Después elige la manga y pulsa **Subdividir**.

## 2. Los cordones
Con **Dibujar**, haz tres trazos en el codo. Empiezan juntos en la parte de dentro y se abren hacia fuera, como un abanico. Que no
midan todos lo mismo.

## 3. Los surcos
Con **Dibujar** y Ctrl, pasa entre un cordón y otro con un pincel más pequeño. Aquí es donde empieza a parecer tela.

## 4. Los lomos
**Pellizcar** por encima de cada cordón lo afina. Hazlo solo en la parte de dentro del codo: hacia fuera, el pliegue se deshace.

## 5. Puño y hombro
Encima del puño, dos pliegues cortos y casi rectos. En el hombro, dos largos y suaves, con menos fuerza. Con **Suavizar**, borra
el final de cada uno: un pliegue nunca acaba de golpe.

## 6. Márcalos con color
En **Color**, un poco de **Aclarar aristas** y de **Oscurecer huecos** los hace más claros a la vista sin tocar la forma.

## Consejo
Si te pasas, no los borres: suavízalos. Lo que queda debajo suele ser un pliegue mejor.
"""),
    dict(id="sculpt-pelo-mechones", title="Sculpt: pelo en mechones macizos",
         envs=["sculpt"], categories=["ilustracion"], level="intermedio", minutes=15,
         techniques=["pelo", "personajes"], programs=["ZBrush", "Blender", "Nomad Sculpt"],
         actions=["sculpt.line.lock", "sculpt.line.braid", "sculpt.line.apart", "sculpt.brush.draw"],
         summary="Un peinado de personaje con pocas piezas grandes: el casco y unos mechones que se dibujan de un trazo.",
         result="Un peinado que se entiende desde todos los lados y que también se puede imprimir.",
         body_md="""## La idea
No se hace pelo a pelo. Se hace una masa y, encima, unos cuantos mechones gordos con su dirección.

## 1. La masa
Añade una **Esfera** algo mayor que el cráneo, o dibuja en Vector el contorno del peinado con el hueco de la cara. Que tape también por
detrás: es lo que más se olvida.

## 2. Los mechones
Elige **Mechón** y dibuja sobre la figura desde la raíz hasta la punta. Puedes salirte: lo que queda fuera cuelga. Con Alt y la rueda, más
gordo.

Haz que nazcan todos cerca de la raya. Los siguientes se juntan en la misma parte.

## 3. Ajústalos
En la ficha de la parte, **Grosor**, **Arranque** y **Punta** cambian su forma; **Alto** los aplasta contra la cabeza, **Vueltas** los
retuerce y **Despegue** los separa. Cambian todos los de esa parte a la vez.

Para otro color u otro grosor, marca **La próxima, en otra parte** antes de dibujar. Con dos tonos parecidos, los mechones se separan solos.

## 4. Lo demás, igual
- **Trenza**: tres mechones que se cruzan a lo largo de la línea.
- **Cuerda** y **Tubo**: cordones, cables o el ribete de una prenda.
- **Cuentas**: un collar, unos remaches o unos botones.

## 5. El último detalle
Con **Dibujar** y Ctrl, haz un surco largo en alguno; con **Estirar**, saca una punta. Un mechón que se escapa hace más natural el peinado.
Hazlo al final: cuando ya está esculpido, el grosor y la punta no se cambian.

## Consejo
Pon la **Silueta** antes de hacer los surcos. Si el peinado se entiende en negro, funciona.
"""),
    dict(id="sculpt-separar-doblar-restar", title="Sculpt: sacar una prenda, doblar un brazo y hacer un agujero",
         envs=["sculpt"], categories=["ilustracion", "produccion"], level="intermedio", minutes=12,
         techniques=["máscaras", "postura", "impresión 3D"], programs=["ZBrush", "Nomad Sculpt", "Blender"],
         actions=["sculpt.mask.peel", "sculpt.mask.split", "sculpt.part.join"],
         summary="Tres cosas que se piden siempre: una pieza puesta encima, otra postura y un hueco con su forma.",
         result="Una figura con su chaleco aparte, el brazo doblado y un agujero que encaja con lo que lleva.",
         body_md="""## 1. Una prenda, de lo que ya tienes
Elige la parte y, con **Máscara**, pinta la zona que cubriría la prenda. Pulsa **Sacar con grosor…** y escribe los milímetros. Sale una parte
nueva puesta encima; el cuerpo no cambia.

**Separar la zona** hace otra cosa: corta. Lo tapado pasa a ser otra parte, y las dos quedan cerradas y encajan. Sirve para imprimir una
figura en trozos o para pintar cada uno aparte.

## 2. Doblar
Elige **Doblar**, toca el codo y arrastra. Se ven los grados. **Zona** dice cuánto alrededor se curva: poca para un codo, mucha para una cola.
Si se mueve el lado que no era, **Que se mueva el otro lado**.

**Retorcer** gira un extremo respecto al otro: un cuello que mira a un lado o una columna salomónica.

Lo que la parte lleva encima se dobla con ella. Con **Toda la figura**, se dobla todo.

## 3. Un agujero
Añade un **Cilindro** y mételo en la figura con **Mover**. Elige la figura y pulsa **Unir o restar con otra…**: una línea marca el corte.
**Restar** quita lo que ocupa el cilindro. **Unir** las deja en una sola piel, y **Lo común** se queda con lo que comparten.

**Partir** da los dos trozos, que encajan: la figura con su hueco y, aparte, lo que ocupaba el cilindro. Sirve para imprimir una figura en
piezas con su espiga.

Marca **Conservar también la otra parte** para hacer varios agujeros con el mismo cilindro.

## Consejo
Deja marcado **Aristas exactas**: el canto sale vivo y lo demás no cambia. Quítalo solo si vas a esculpir justo encima del corte, porque
entonces la malla se rehace con triángulos parejos.
"""),
    dict(id="sculpt-unas-dientes-mascara", title="Sculpt: uñas, dientes y manos con la máscara",
         envs=["sculpt"], categories=["ilustracion"], level="intermedio", minutes=15,
         techniques=["máscaras", "detalle"], programs=["ZBrush", "Nomad Sculpt", "Blender"],
         actions=["sculpt.brush.mask", "sculpt.mesh.subdivide", "sculpt.brush.inflate", "sculpt.brush.draw"],
         summary="La máscara protege lo que no quieres mover. Con ella salen bordes limpios, como el de una uña.",
         result="Una mano con sus uñas y una boca con sus dientes, sin estropear lo de alrededor.",
         body_md="""## 1. La mano, por piezas
Dibuja en Vector la palma, cada dedo en su capa y el puño de la manga. En Sculpt, ponlos todos **En su plano, sin apoyarse** y quita
**Igual al otro lado** en el pulgar: una mano tiene uno.

## 2. Una uña
Elige un dedo y pulsa **Subdividir** dos veces: el borde de la uña necesita triángulos pequeños.
1. Con **Máscara**, pinta la forma de la uña. Si te sales, Ctrl la borra.
2. En la pestaña **Malla**, pulsa **Invertir la máscara**. Ahora está protegido todo el dedo menos la uña.
3. Con **Inflar**, un pincel mayor que la uña y poca fuerza, dale una pasada. Sube solo la uña, con el borde limpio.
4. **Quitar la máscara**.

Repítelo en los demás dedos. El pincel mide lo que ves en pantalla: acércate siempre lo mismo y te saldrán iguales.

## 3. Los dientes
No hace falta hacerlos uno a uno. Dibuja el hueco de la boca, oscuro, y encima una sola banda blanca, cada cosa en su capa.
Deja la banda plana: **Relieve** al 30 %.

**Subdividir** dos veces y, con **Simetría X**, haz surcos finos con **Dibujar** y Ctrl: uno en el centro y los demás hacia los
lados, cada vez más juntos. Los dientes se estrechan al alejarse.

## 4. Otras cosas para la máscara
- Tapa los ojos antes de suavizar la cara.
- Tapa media boca para mover solo un labio.
- Tapa lo que ya está bien antes de **Reducir**: no pierde detalle.

## Consejo
Si un pincel no hace nada, mira si te has dejado una máscara puesta. Se ve porque la zona está teñida.
"""),
    dict(id="portrait-sesion-completa", title="Portrait: una sesión de retrato, de la idea a la entrega",
         envs=["events", "studio", "edits"], workspaces=["portrait"], categories=["fotografia.retrato"], level="inicial",
         minutes=12, techniques=["retrato", "selección", "retoque de piel", "entrega", "consentimiento"],
         programs=["Lightroom", "Photoshop", "Pixieset"],
         summary="Planificar, elegir, retocar, dejar que el cliente elija y entregar, con sus permisos anotados.",
         result="Las fotos acabadas en una carpeta o en un enlace que caduca, y el registro de lo que autorizó el cliente.",
         body_md="""## Antes de empezar
Portrait junta en un sitio lo que ya haces en Events, Studio y Edits. Tus fotos originales no se tocan en ningún paso.

## 1. Crea la sesión
En el **Panel**, pulsa **Nueva sesión de retrato** y di de qué tipo es: corporativo, moda, familia… Según el tipo, ya vienen
puestas una lista de tomas, unas luces de partida y los formatos de salida. Cámbialo todo en **Planificación**. En el Panel,
**Lo siguiente** dice qué toca ahora y si hay algo que revisar.

## 2. Trae las fotos y elige
En **Fotos**, **Importar fotos…** las copia desde la tarjeta. Si ya las tienes en una carpeta, enlázala. Analízalas en Events para
que Portrait sepa cuáles son nítidas y tienen los ojos abiertos.

En **Selección** decides tú: de 0 a 5 estrellas, P para las elegidas y X para las que no. Las sugerencias solo proponen. Con **Comparar**
ves de dos a cuatro a la vez. En **Asistente**, **Revisar las fotos** propone qué hacer en cada una; nada cambia hasta que aceptas.

## 3. Retoca con medida
En **Retoque** eliges la intensidad y pulsas **Aplicar el retoque**. Son capas de Edits: las puedes ajustar o quitar después. La
piel conserva su textura y la cara no cambia de forma. Si eliges fotos en la lista, va solo a esas; si no eliges ninguna, a todas.

En **Luz, color y fondo** puedes leer la luz de una foto, igualar el tono de la piel en toda la sesión o poner un fondo de estudio.

## 4. Anota los permisos
En **Privacidad** marcas para qué ha dado permiso el cliente: tu portfolio, redes, su empresa… Portrait no saca las copias
de un uso que no esté marcado. El papel firmado lo guardas tú.

## 5. Que elija el cliente
En **Entrega**, **Enviar para elegir…** sube a tu Google Drive copias pequeñas con marca de agua y te da el enlace. Cuando el
cliente comente, pulsa **Buscar respuestas**: tú confirmas cuáles son las elegidas.

## 6. Entrega
**Preparar en una carpeta** saca las fotos acabadas en los formatos que marques. **Compartir la entrega…** las sube sin marca, con
fecha de caducidad. **Quitar el acceso** cierra el enlace cuando quieras.

Si después editas o rechazas una foto que ya habías enviado, Entrega te lo dice. Al prepararla otra vez, cada foto conserva su
número y te ofrece quitar de la carpeta las que ya no van.

En un book de actor o modelo tienes también **Crear la comp card**: una tarjeta de dos caras que terminas en Graphics.

## 7. Si es una sesión íntima
Marca **Sesión sensible** en **Privacidad** (en boudoir ya viene marcada). Desde ahí, las fotos no salen en Library ni en
«Recientes», y la galería se envía solo al correo de quien tú digas, siempre con marca.

## Si el cliente cambia de idea
Desmarca el permiso: Portrait te enseña lo que ya habías compartido y te ofrece cerrarlo. Con **Ver y borrar las copias…** eliges qué
copias van a la Papelera, con la lista delante. Quien ya descargó una foto la conserva.

## Si mueves la carpeta de las fotos
Portrait dice que no la encuentra y, mientras tanto, no envía ni entrega nada. En **Fotos**, elígela en la tabla y pulsa
**Decir dónde está…**. Sigue todo igual: lo elegido, el retoque, lo enviado y lo que contestó el cliente.
"""),
    dict(id="celebration-boda-completa", title="Celebration: una boda, de las fotos al álbum y la entrega",
         envs=["events", "flow"], workspaces=["celebration"], categories=["fotografia.eventos"], level="inicial",
         minutes=12, techniques=["selección", "álbum", "entrega"], programs=["Lightroom", "Pixieset", "SmartAlbums"],
         actions=[],
         summary="Bodas, comuniones y cumpleaños: ordenar las fotos por momentos, elegir, hacer el álbum y que el cliente "
                 "conteste.",
         result="Un álbum listo para la imprenta, una galería para que elijan y la carpeta con las fotos acabadas.",
         body_md="""## Antes de empezar
Celebration no sustituye a Events: pone en orden lo que haces allí. Tus fotos originales no se tocan en ningún paso.

## 1. Crea la celebración
En **Panel**, pulsa **Nueva celebración** y di qué es: una boda, una comunión, un cumpleaños… Según el tipo, ya vienen
puestos los momentos del día. Cámbialos en **Cronología** y pon las horas: con ellas se reparten las fotos.

## 2. Trae las fotos
Edita antes la sesión en Events, como siempre. Luego, en **Fotos**, pulsa **Enlazar sesión de Events…**. No se copia nada:
Celebration lee lo que ya hay. Si erais dos fotógrafos, enlaza las dos carpetas.

Cada foto cae sola en su momento, por la hora. Si alguna está mal, márcala y usa **Pasar a un momento…**.

¿Una cámara tenía la hora mal? **Sincronizar dos cámaras…** la corrige con una foto de cada una del mismo instante.

¿Has movido una carpeta o le has cambiado el nombre? No la quites: elígela en la tabla y pulsa **Decir dónde está…**. Así
sigue todo lo que ya habías elegido.

## 3. Elige
En **Selección** ves los momentos a la izquierda y, en cada uno, las fotos que se proponen. **Elegir** la añade y
**Dejar fuera** la aparta. Nada se elige solo, y Ctrl+Z deshace.

Pulsa **Ver la historia** para ver lo elegido seguido, como lo verán ellos.

## 4. Haz el álbum
En **Álbum**, pulsa **Crear el álbum**. Se maqueta solo, con tus fotos y en el orden de tu historia. Después cambias lo que
quieras: pulsa una doble página para ver otras formas o cambiar una foto. **Retocar en FLOW** lo abre para colocar
cada cosa a mano.

Cuando esté, **PDF para imprenta…** lo revisa y lo guarda. Pide a tu imprenta la medida y el sangrado antes de mandarlo.

## 5. Que lo vea el cliente
En **Galería**, **Enviar la galería…** sube a tu Google Drive copias pequeñas con marca de agua. Cuando comenten, pulsa
**Buscar respuestas**: tú confirmas cuáles son las elegidas.

## 6. Dales las fotos
En **Entrega** eliges qué fotos van y qué lleva: la copia para el móvil, el álbum en PDF, un ZIP. A la derecha ves cómo
quedan las carpetas, una por momento. Pulsa **Preparar la entrega** y sigue trabajando: si la paras, no queda nada a medias.

¿Has cambiado alguna foto después? Vuelve a **Entrega**: te enseña cuáles y **Ponerla al día** solo rehace esas.

Para mandarla, **Subir y copiar el enlace…** la sube a tu Google Drive a tamaño completo y sin marca. Si se corta, pulsa
**Seguir** y continúa por donde iba.

## Si alguien no quiere salir
Apúntalo en **Privacidad**, con **Editar consentimiento…**. Si puede estar en alguna foto, ni la galería ni el enlace de la
entrega salen hasta que mires en cuáles aparece. PhootFlow no reconoce a nadie: lo miras tú.

Con un menor hace falta la firma de quien responde por él o ella. Mientras no conste **quién** firma, cuenta como un no.

¿Alguien cambia de idea cuando ya has compartido las fotos? Apúntalo igual. PhootFlow te dice en qué enlaces están; vuelve
a subirlos y esas fotos se quitan. Si no puede esperar, corta el acceso en **Enlaces compartidos**.

## Si cierras a mitad
No pasa nada. Todo se guarda solo y al volver sigues donde estabas.
"""),
    dict(id="nightlife-noche-completa", title="Nightlife: una noche de discoteca, de la tarjeta al artista",
         envs=["events", "studio"], workspaces=["nightlife"], categories=["fotografia.eventos"], level="inicial",
         minutes=9, techniques=["selección", "entrega", "privacidad"], programs=["Lightroom", "Pixieset"], actions=[],
         summary="Fiestas, clubes y conciertos: el horario de la noche, un descarte que entiende la noche y una galería "
                 "para cada artista.",
         result="Las fotos de la noche revisadas y una entrega a su medida para cada persona.",
         body_md="""## Antes de empezar
De noche, el movimiento, el grano o el contraluz se hacen a propósito. Nightlife lo tiene en cuenta: no propone tirar una
foto solo por eso.

## 1. Crea el evento
En **Panel**, pulsa **Nuevo evento**. En **Evento** pon el local, los artistas y a qué hora actúa cada uno. Con el horario,
Nightlife sabe qué fotos son de cada actuación, también pasada la medianoche.

## 2. Trae las fotos
En **Fotos**, **Importar fotos…** las copia desde la tarjeta, sin borrar nada de ella. Si ya están en el disco, usa
**Enlazar una carpeta…**. Después, analízalas en Events.

¿Has movido la carpeta de sitio? Elígela en la tabla y pulsa **Decir dónde está…**. No la quites: así sigue todo lo que ya
habías decidido.

## 3. Revisa el descarte
En **Descarte** ves lo que se propone quitar y lo que se queda porque es de noche. Con **Ver las dudosas** decides tú, una a
una: **Se queda** o **Descartar**.

Hasta que no pulsas **Aceptar la propuesta…** no cambia nada en Events. Y aun así no se borra ninguna foto:
**Deshacer lo aceptado** lo deja como estaba.

## 4. Una galería para cada uno
En **Galería**, elige a la izquierda para quién es: el artista, la sala, el promotor. **Enviar la galería…** sube copias
pequeñas a tu Google Drive y te da el enlace. Luego, **Buscar respuestas** trae lo que han contestado.

## 5. La entrega
En **Entrega** dices cuáles y para qué son: redes, prensa… **Preparar en una carpeta** las saca a esa medida.
**Compartir la entrega…** las sube, si quieres mandar un enlace.

Si luego quitas una foto o cambias su edición, prepárala otra vez en la misma carpeta: se rehace lo que ha cambiado y las
copias que ya no van acaban en la Papelera.

## Si alguien pide que quites sus fotos
En **Privacidad**, **Marcar en qué fotos salen…** te deja señalarlas a mano. **Quitarlas de todo…** las saca de las galerías y
las entregas, y queda apuntado qué se hizo. Tus originales siguen en su sitio.

## El look de la noche
En **Fotos**, elige una sesión y pulsa **Presets de noche…**. Se abre la biblioteca de presets de Events con tus fotos: ves el
antes y el después, eliges la intensidad y lo pones en todas o solo en unas. Después, exporta desde Events.
"""),
    dict(id="live-evento-en-directo", title="Live: un evento en directo, de la cámara a la entrega",
         envs=["events", "studio"], workspaces=["live"], categories=["fotografia.eventos"], level="inicial",
         minutes=9, techniques=["en directo", "selección", "entrega"], programs=["Lightroom", "Capture One"], actions=[],
         summary="Las fotos se revelan solas según llegan: decides cuáles valen, las enseñas en la sala y, al acabar, las "
                 "entregas.",
         result="Un evento cerrado, con las fotos a tamaño completo en su carpeta de entrega.",
         body_md="""## Qué necesitas
Una carpeta donde vayan cayendo las fotos: la del programa de tu cámara o la de tu tarjeta con wifi. También puedes copiarlas
desde una tarjeta mientras trabajas.

## 1. Empieza
En **Evento**, pulsa **Elegir…** y busca la carpeta. Ponle nombre, elige un estilo y pulsa **Empezar a recibir fotos**.

¿Usas tarjeta? **Copiar también desde una tarjeta…** trae las que haya y las que vayas haciendo. De la tarjeta no se borra nada.

## 2. Decide mientras llegan
En **En directo**, cada foto aparece ya revelada. Con el teclado vas rápido: **P** la conserva, **X** la descarta, **F** la marca
favorita y **Espacio** hace una pausa. ¿Te has equivocado? **Deshacer**.

Descartar no borra nada: tus originales se quedan en su sitio. Si has dejado alguna sin mirar, está en **Revisar**.

## 3. Enséñalas en la sala
En **Pantalla del evento**, elige la pantalla o el proyector y pulsa **Encender**. De entrada salen solo las que conservas.

Si alguien pide que quites la suya, **Quitar esta foto** la saca en el acto, sin descartarla. **Negro** apaga la imagen un momento.

## 4. Dáselas a los invitados
En **Invitados** eliges si las ven por la wifi del local o con tu nube, y pulsas **Abrir para los invitados**. Ellos leen el
código con el móvil y se guardan copias pequeñas con tu marca.

Las que descartes o quites dejan de verse. Las que ya se hayan guardado, las conservan.

## 5. Cierra y entrega
En **Panel**, pulsa **Cerrar el evento…**. Verás cuántas se entregan y cuáles cambian un poco de aspecto. Con **Aceptar todo y
cerrar** empiezan a revelarse a tamaño completo.

Puedes parar y seguir otro día: lo hecho no se repite. Cuando termine, **Abrir en Events** te deja seguir con ellas.

## Si algo cambia
- **¿Has cambiado de idea después de cerrar?** Decide otra vez y vuelve a cerrar. La que descartes sale de la entrega y se queda
  en la carpeta «Retiradas».
- **¿Has movido la carpeta?** Elígela otra vez en **Evento**: conserva el nombre, el estilo y lo que decidiste.
- **¿El disco está casi lleno?** PhootFlow espera y te lo dice. Haz sitio y sigue solo; si estaba entregando, pulsa
  **Seguir revelando**.
- **¿Se ha apagado el ordenador?** En **Panel**, pulsa **Seguir** en tu evento. Si las enseñabas por la wifi, mira también en
  **Invitados**: hay que volver a ponerlo en marcha.
"""),
    dict(id="sports-club-y-partidos", title="Sports: un club, sus partidos y las fotos de cada jugador",
         envs=["events"], workspaces=["sports"], categories=["fotografia.deporte"], level="inicial", minutes=10,
         techniques=["clasificar fotos", "plantillas", "consentimiento"], programs=["Lightroom", "Excel"], actions=[],
         summary="Apuntar el club y su plantilla, clasificar un partido y sacar en una carpeta las fotos de un jugador.",
         result="Las fotos de cada partido con su equipo y su jugador, y una carpeta por deportista.",
         body_md="""## Antes de empezar
Un archivo es un club. Los clubes no se mezclan entre ellos.

## 1. Apunta el club
En **Panel**, pulsa **Nuevo club** y pon su deporte. En **Equipos**, añade los equipos y escribe el color de su camiseta:
sirve para reconocer de qué equipo es cada foto.

En **Deportistas**, **Importar plantilla…** lee la lista del club en Excel o CSV. Antes de guardar te enseña cómo queda.

## 2. Apunta el partido y trae las fotos
En **Eventos**, añade el partido con sus equipos y el color del rival. Con el partido elegido, pulsa **Importar fotos…**
para copiarlas de la tarjeta o **Enlazar una sesión…** si ya las tienes. Analízalas en Events.

## 3. Clasifica
En **Clasificar**, elige el partido y pulsa **Clasificar fotos**. Se fija en el color de la camiseta y, si descargas el lector,
en el dorsal. Son propuestas: tú dices sí o no a cada una.

## 4. Las fotos de un jugador
En **Buscar fotos** escribe el nombre o el dorsal. Salen sus fotos de todos los partidos del club. Las que están
**Por confirmar** se miran de una en una.

**Copiar sus fotos…** crea una carpeta con las que ya has exportado en Events. Son copias: tus fotos no se tocan. Si faltan
algunas por exportar, te lo dice. No copia las que has descartado en Events ni aquellas donde también sale alguien que ha dicho
que no.

Puedes repetirlo cuando quieras: las que ya están no se duplican, y las que has vuelto a exportar se cambian por la nueva.

## 5. Los permisos
En **Privacidad** apuntas quién ha dado permiso. Si el jugador es menor, hace falta decir quién firma: su padre, su madre o su
tutor.

Si alguien lo retira después, Sports te dice qué copias hay hechas y las puede mandar a la Papelera. En **Preparar las piezas**,
su foto y su nombre dejan de salir. Lo que ya hayas entregado o publicado tienes que retirarlo tú.

## 6. Reconocer por la cara
Viene encendido. En **Clasificar**, pulsa **Agrupar por caras…** y luego **Buscar las caras**: junta las fotos de cada persona
y tú le pones nombre. En los demás partidos, Sports propone quién es y tú dices sí o no. La primera vez baja lo que necesita
(39 MB).

Las caras se analizan solo en este equipo y se guardan cifradas hasta que acaba la temporada. Tener el permiso de las personas
que salen es cosa de quien usa el programa. Si lo tienes por escrito, puedes apuntarlo en **Privacidad**, con doble clic en la
persona; no hace falta para que funcione.

Si alguien no quiere, pulsa **No reconocer** en su fila: se borra lo que haya de su cara y no se le vuelve a proponer. Para
apagarlo del todo, ve a Ajustes › Privacidad.

## Si una carpeta ha cambiado de sitio
Aparece un aviso. En **Eventos**, elige la sesión y pulsa **Decir dónde está…**. No la quites y la vuelvas a enlazar: así no se
pierde nada de lo que has hecho.
"""),
    dict(id="signage-rotular-una-furgoneta", title="Signage: rotular una furgoneta, de la propuesta al taller",
         envs=["graphics"], workspaces=["signage"], categories=["rotulacion"], level="inicial", minutes=15,
         techniques=["rotulación de vehículos", "vinilo de corte", "partir en paños"], programs=["Illustrator", "CorelDRAW"], actions=[],
         summary="Poner el rótulo, verlo en 3D, enseñárselo al cliente, medir el vehículo y sacar los archivos para el taller.",
         result="Una propuesta aprobada por el cliente y una carpeta con los paños, el vinilo de corte y la hoja para colocarlo.",
         body_md="""## Antes de empezar
Los modelos del catálogo son **genéricos**: sirven para diseñar y para enseñar. Para fabricar hay que medir el vehículo de verdad.

## 1. Elige el vehículo y pon el rótulo
En **Vehículo**, escoge el que más se parece y pulsa **Usar en este proyecto**. En **Diseño**, **Crear la lámina** hace un dibujo
por lado, a tamaño real. Con **Editar en Graphics** pones los textos, el logotipo y las franjas.

## 2. Míralo y muévelo
En **Vista 3D** se ve puesto en el vehículo. En **Mover** lo arrastras en el 3D o en la lámina, y se mueve en los dos. Si algo cruza la
junta de una puerta o pisa una manilla, te avisa.

Las imágenes en 3D son para enseñar. Nada de lo que se fabrica sale de ahí.

## 3. Enséñaselo al cliente
En **Enseñar** están todas las propuestas vistas desde el mismo sitio. Se mandan por enlace o en un PDF. La que apruebe queda
bloqueada, para que no cambie sin querer.

Para cambiarla, en **Proyecto** pulsa **Desbloquear**, o **Duplicar** y sigue en la copia. Si cambias el dibujo, hay que aprobarla
otra vez. Al aprobar se guarda una versión con sus láminas: en el menú de proyectos, **Volver a una versión…** la trae tal como era.

## 4. Mide el vehículo
En **Medir**, pulsa **Imprimir la hoja para medir** y llévatela con una cinta métrica. Las primeras medidas ya estiran la plantilla a su
tamaño; el rótulo se queda en su sitio. Escríbelas y pulsa **Usar estas medidas**.

Para fabricar hacen falta algunas más de cada lado: están en la misma lista, debajo. También la diferencia que acepta tu taller y
que alguien confirme que las ha tomado. No hace falta medir los lados que no llevan rótulo.

## 5. Pártelo en paños
En **Producción**, escribe el ancho útil del rollo, el solape y lo que se deja de más. Te lo dice tu taller: PhootFlow no pone
ninguna medida de fábrica. Verás dónde cae cada unión y si corta algún texto. El sentido se elige lado a lado.

## 6. Revisa y guarda
En **Revisión y archivos**, lo rojo impide fabricar y lo amarillo conviene mirarlo. Cada aviso tiene un botón que te lleva al sitio.

- **Guardar la prueba** hace un PDF pequeño para enseñar. Lleva «No apta para producción» en cada hoja.
- **Guardar para el taller** crea una carpeta con los paños numerados, el vinilo de corte y la hoja para quien lo coloca. Solo se
  puede pulsar cuando no queda nada en rojo.

Antes de imprimirlo todo, imprime un trozo y pruébalo en el vehículo. PhootFlow no sabe cuánto se estira el vinilo en las curvas de la
chapa.

## Si algo falta
- Una foto o un logotipo que has movido: en **Diseño**, pulsa **Decir dónde están…** y elige la carpeta. Mientras falte, no se puede
  aprobar ni enviar.
- Una cara dañada: en **Diseño**, pulsa **Recuperar la cara dañada**. Vuelve la última copia buena y te dice de cuándo es.
- Para llevar el proyecto a otro ordenador, copia su carpeta entera, no solo el archivo. El dibujo de cada cara va en «laminas».
"""),
    dict(id="product-fotos-para-la-tienda", title="Product: de la foto del producto a tu tienda online",
         envs=["studio", "edits"], workspaces=["product"], categories=["fotografia.producto"], level="inicial",
         minutes=10, techniques=["quitar el fondo", "fondo blanco", "tamaños para tienda"],
         programs=["Photoshop", "remove.bg", "Canva"], actions=[],
         summary="Quitar el fondo, poner el producto en una escena y sacar las fotos a la medida de cada tienda.",
         result="Una carpeta por tienda, con las fotos a su medida y con el nombre que tú digas.",
         body_md="""## Antes de empezar
El producto sale tal cual en la foto: Product no lo inventa ni lo retoca. Y no sube nada a ninguna tienda: los archivos los
subes tú.

## 1. Crea el proyecto
En **Panel**, pulsa **Nuevo proyecto** y elige su carpeta. En **Productos**, añade uno, pon su referencia y pulsa
**Importar fotos…**. Las copia dentro de la carpeta del proyecto; las de la tarjeta se quedan como están.

El producto que eliges en la tira de la izquierda es el mismo en todos los pasos.

## 2. Quita el fondo
En **Recorte** ves el producto sobre cuadros: es la parte transparente. Si falta o sobra un trozo, píntalo con el pincel.
**Fondo blanco** te enseña cómo queda. Pulsa **Guardar recorte**.

**Recortar las que faltan** hace las demás fotos del proyecto con los mismos ajustes. Luego míralas una a una.

Si después cambias la foto en Studio o Edits, Recorte te avisa: guárdalo otra vez y saldrá con el cambio.

## 3. Ponlo en una escena, si quieres
En **Escena** eliges fondo, luz y sombra. **Usar en todos** pone la misma en los demás productos, para que la tienda se vea
igual; si alguno ya tiene la suya, te pregunta antes. Pulsa **Guardar escena**.

**Abrir en Edits** es para el último retoque: la tienda usa la escena como la dejes allí.

## 4. Sácalas para la tienda
En **Tienda** marca dónde las vas a poner y qué fotos quieres. Cada tarjeta dice qué medida pide esa tienda y si está
comprobada. Si la tuya no está, usa **Otra tienda o medida…**.

Pulsa **Revisar y guardar ›** y míralas una a una. Si una avisa de que el producto se sale del cuadro, **Encajarlo** deja más
fondo alrededor. Las que tienen un fallo no se guardan.

## 5. Muchos productos
**Todos los productos** enseña lo que le falta a cada uno. **Hacer todas** las prepara de una vez; se puede parar y seguir
luego, también si cierras el programa. Si cambias una foto, un recorte o una escena, **Rehacer** pone al día lo guardado.

**Catálogo en FLOW** hace un documento con todos los productos, para terminarlo allí.

## Los nombres
Con **Cambiar los nombres…** decides cómo se llaman los archivos: con la referencia, el producto o la tienda. Ves un ejemplo
antes de aceptar.

## Si mueves la carpeta
En **Panel**, pulsa **Decir dónde está…** y elige la carpeta nueva. Los recortes, las escenas y las fotos de la tienda siguen
donde estaban dentro de ella, y no se repiten.
"""),
    dict(id="inmobiliaria-fotos-hdr-luz", title="Real Estate: de las fotos de la visita al HDR, las verticales y la luz",
         envs=["studio"], workspaces=["real-estate"], categories=["fotografia.inmobiliaria"],
         level="inicial", minutes=10, techniques=["horquillado", "HDR", "verticales", "ventanas"],
         programs=["Lightroom", "Photomatix"], actions=[],
         summary="Crear la propiedad con sus datos comprobados, añadir las fotos, elegir una por estancia y sacar el "
                 "HDR, las verticales rectas y la luz de las ventanas.",
         result="Una foto acabada por estancia, lista para el plano, la ficha y la entrega.",
         body_md="""## 1. La propiedad
Pulsa **Nueva propiedad** y, en **Propiedad**, escribe solo lo que te han dado: cada dato con su fuente (nota simple,
cliente, catastro). Nada se saca de las fotos.

## 2. Las fotos
En **Fotografías**, **Añadir archivos…** o **Enlazar sesión de Events…**. Se usan donde están: los originales nunca se
tocan, y lo que se genera (HDR, perspectiva, luz) se añade aparte como resultado. Pon a cada foto su estancia.

## 3. La selección
En **Selección**, pulsa **Analizar fotos** y luego **Aplicar la propuesta**: propone una por toma. Las tres
exposiciones de un horquillado cuentan como una sola, y dos estancias distintas nunca se toman por la misma foto
aunque se parezcan. Descartar solo la aparta de la entrega: el archivo no se mueve. La decisión es tuya.

## 4. El HDR
En **HDR**, **Buscar series** encuentra los horquillados por la hora y la exposición de la cámara. Revisa la vista
previa y pulsa **Crear HDR a tamaño completo**: sale un archivo nuevo de 16 bits.

## 5. Las verticales
En **Perspectiva**, elige el HDR y ajusta **Verticales** (o usa las guías). Si las proporciones dejan de ser
fiables, te avisa. **Guardar la corrección** añade otro resultado.

## 6. La luz
En **Luz**, **Recuperar las ventanas** trae la vista de la toma más oscura de la serie. Si cambias el **Cielo**, la
foto pasa a ser una composición y lleva su aviso en la ficha, el folleto y la entrega. **Guardar el resultado**.

## Si mueves la carpeta de las fotos
Al abrir la propiedad faltarán. Elige una y pulsa **Volver a enlazar…**: las demás que estén en la carpeta nueva se
enlazan solas, y lo que habías compartido la sigue.

Lo siguiente, el plano, la ficha y la entrega, está en la guía «Real Estate: el plano a escala, la ficha, el folleto
y la entrega».
"""),
    dict(id="inmobiliaria-plano-ficha-entrega", title="Real Estate: el plano a escala, la ficha, el folleto y la entrega",
         envs=["studio", "graphics"], workspaces=["real-estate"], categories=["fotografia.inmobiliaria"],
         level="inicial", minutes=10, techniques=["plano", "ficha", "folleto", "entrega"], programs=["CubiCasa"],
         actions=[],
         summary="Poner el plano a escala, marcar las estancias, hacer la ficha y el folleto con los datos comprobados y "
                 "entregar a la agencia.",
         result="El plano, la ficha y el folleto en PDF, y las fotos para portales e imprenta.",
         body_md="""## 1. El plano a escala
En **Planos**, abre el plano: una foto, un PDF, un SVG o un DXF. El archivo de partida no se toca.

Traza una pared de punta a punta y escribe lo que mide. Luego traza otra y escribe también su medida: si las dos
cuadran, el plano está a escala. Abajo queda de dónde sale la medida y quién la tomó.

## 2. Las estancias
Pulsa **Marcar las estancias ›** y arrastra de esquina a esquina sobre cada cuarto. Tú le pones el nombre y el uso:
nada se adivina mirando el plano. Las esquinas se pueden mover después.

La suma es la de dentro, sin paredes; la terraza va aparte. Si no cuadra con el documento, el folleto lleva la del
documento y la suma solo como «superficie aproximada».

## 3. La ficha
En **Ficha y folleto**, cada dato dice de dónde sale: la nota simple, el cliente, el catastro. Lo que falta dice
«Falta»; pulsa **Ponerlo** y escribe también su fuente. Un dato sin fuente no sale en la ficha.

Elige qué dirección se enseña: solo la zona, la calle o completa. Si falta la etiqueta energética, te avisa
(**Añadirla**), pero puedes seguir.

Elige el estilo, **Clara**, **Con plano** o **Escaparate**, y pulsa **Guardar en PDF…**. Con **Abrir en GRAPHICS**
la retocas.

## 4. El folleto
Son cuatro páginas: portada, por dentro, plano y datos. El texto de «Por dentro» lo escribes tú, con
**Texto de «Por dentro»…**: no se redacta nada solo.

Una foto cambiada (por ejemplo, el cielo) lleva su aviso al pie, y no se puede quitar mientras la foto sea esa. Si
cambias el precio después de hacerlo, te lo dice. **Ponerlos al día** hace uno nuevo; **Dejarlos** lo deja como está.

## 5. La entrega
En **Entrega**, arrastra las fotos para ordenarlas: los portales las reciben numeradas en ese orden. Elige a qué
tamaño (portales, imprenta, redes, escaparate), qué le llega a la agencia y si la recibe en una carpeta o con un
enlace de Drive. PhootFlow no sube nada a los portales: los archivos los subes tú.

Si en una foto se lee un documento o se ve el número del portal, márcalo con el clic derecho: nada lo busca solo.

## 6. Revisa y prepara
Pulsa **Revisar y preparar ›**. Un documento que se lee impide preparar hasta taparlo (**Abrir en EDITS**) o cambiar
la foto. Lo demás avisa. El aviso de una foto modificada va dentro de la foto y en los datos del archivo, y la
ubicación de la cámara no va.

Repasa **Compruébalo tú** y pulsa **Preparar la entrega**. Si cambias fotos después, **Ponerla al día** rehace solo
esas. Si la propiedad se vende, **Quitar el enlace**.
"""),
    dict(id="comida-foto-de-carta", title="Comida: de una foto normal de un plato a la carta, las redes y la web",
         envs=["studio", "edits", "graphics"], workspaces=["food"], categories=["fotografia.gastronomia"],
         level="inicial", minutes=8, techniques=["limpiar el plato", "fondo", "recortes", "entrega"],
         programs=["Lightroom", "Photoshop"], actions=[],
         summary="Mejorar la foto de un plato sin cambiar la comida, elegir el fondo, un recorte para cada sitio y "
                 "guardarlo todo.",
         result="Cada plato en cuatro tamaños (carta para imprenta, redes, historia y web) y las plantillas en GRAPHICS.",
         body_md="""## 1. Las fotos
Crea una **Nueva carta** y, en **Fotos**, pulsa **Añadir fotos…**. Se usan donde están: el original nunca cambia.

## 2. Lo que propongo
En **Mejorar** ves la foto con antes y después: arrastra la línea para comparar. A la derecha está lo que propongo
(limpiar el plato, luz, color, textura, fondo y enderezar) con lo que he visto en cada cosa. Quita la casilla de lo
que no quieras o mueve su regulador. **Quitar todo** la deja como la hiciste.

## 3. ¿Cuánto?
Con **¿Cuánto? ›** eliges entre **Suave**, **Recomendado** y **Fuerte**. «Fuerte» puede engañar a quien pide: si el
plato llega distinto de la foto, reclaman. Abajo se dice si la foto no da para más (movida, o pequeña para imprimir);
**Consejos** dice cómo repetirla.

## 4. Limpiar el plato
En «Limpiar el plato» pulsa **Ver ›**. Cada miga o mancha está en un círculo: toca uno para dejarlo, o la foto para
añadir otro. Lo que está pegado a la comida (puede ser una semilla del pan) se deja: lo quitas tú. La comida no se
toca: nunca se añade ni se cambia nada de comer. **Cancelar** lo deja como estaba.

## 5. El fondo
En «Fondo» pulsa **Ver ›**. **El tuyo** y **Oscuro y borroso** son tu mesa. **Claro**, **Pizarra**, **Crema** o
**Poner una foto mía…** son un montaje, y queda apuntado en el archivo: para la carta está bien; para un concurso o
la prensa, dilo. Si el borde del plato no queda bien, **Repasar con pincel** lo abre en EDITS. Pulsa **Usar este**.

## 6. Un recorte para cada sitio
Pulsa **Me gusta**. En **Entrega** salen la carta (1:1, para imprenta), redes (4:5), historia (9:16) y web (16:9),
buscando que el plato salga entero. Si en alguno no cabe, te lo dice: **Ver opciones** lo centra en la comida.
Elige uno y usa **Mover el recorte**, **Más cerca** o **Dejar sitio para texto**. También te dice hasta cuántos cm
se puede imprimir la carta.

## 7. Guardar
Pulsa **Entrega ›** y **Guardar todo**: los cuatro archivos van a la carpeta «Comida» junto a la foto, sin los datos
de la cámara ni del sitio. **Abrir en GRAPHICS** crea la página de la carta y la historia con la foto; el nombre, el
precio y los alérgenos los escribes tú. Con **Hacer lo mismo en las otras** las demás fotos toman los mismos ajustes
y quedan «por revisar»: mira cada una antes de guardarla. **Guardar todas las fotos** guarda de una vez las que faltan, y
**Parar** lo corta sin perder lo guardado. Si cambias una foto ya guardada, te dice que la guardes otra vez.

## 8. La carta completa
En el **Panel**, en «La carta», apunta los platos con **Añadir plato**. Si son muchos, en «Traer los platos» elige
**Guardar una lista para rellenar en Excel…**, rellénala y tráela. Los alérgenos los pones tú: PhootFlow avisa de los platos
que no los tienen, pero nunca los adivina.

**Montar la carta** la crea en FLOW, en A4 o A5, con sus secciones, precios y fotos. Allí cambias la letra y los colores. Si
luego cambia un precio, cámbialo en el Panel y pulsa **Ponerla al día**: lo que tocaste a mano en FLOW se queda.
**PDF para la imprenta…** la revisa antes y te dice qué mirar.

## 9. Si mueves la carpeta de las fotos
En **Fotos** pulsa **Decir dónde están…** y elige la carpeta nueva. Sigue todo: lo mejorado, lo guardado y la carta.
"""),
    dict(id="packs-jornada-de-partido", title="Jornada de partido: cinco piezas en tres medidas con los datos de SPORTS",
         envs=["graphics"], workspaces=["sports"], categories=["fotografia.deporte"], level="inicial", minutes=7,
         techniques=["packs", "redes", "cartel", "estilos"], programs=["Canva", "Photoshop"],
         actions=["graphics.file.packs"],
         summary="Previa, alineación, resultado, mejor jugador y resumen del partido, en post, historia y cartel, sin "
                 "escribir dos veces lo mismo.",
         result="Quince archivos listos (post 4:5, historia 9:16 y cartel A3 para imprenta) y un pack para la próxima "
                "jornada.",
         body_md="""## 1. Entrar
Desde SPORTS: en **Eventos**, elige el partido y pulsa **Preparar las piezas**. Los equipos, la fecha, el campo, la
competición, la alineación, los goleadores (o los puntos, en baloncesto) y el resultado ya vienen puestos. Desde
GRAPHICS: Archivo › **Packs de diseños…**, eliges un estilo (**Grada**, **Crónica**, **Retro**, **Minimalista** o
**Cantera**) y de dónde salen los datos: de
un partido de SPORTS o **Los escribo yo**, que también funciona sin SPORTS.

## 2. Los datos
En **Datos** se comprueban las sumas: si los goles no dan el resultado, o los puntos y el banquillo no suman lo que
dice el marcador, se avisa con la cuenta. El escudo se pone una vez (**Cambiar**); sin escudo salen sus iniciales.
Quien no puede publicarse sale solo con su dorsal: así consta en SPORTS. **Los colores cambian con el club** pone en
el estilo los colores de tu club.

## 3. Las fotos
En **Fotos** cada pieza trae una foto propuesta de la sesión de EVENTS; toca otra para cambiarla, o elige
**Otra foto del disco…**. No se proponen las fotos en las que sale alguien que no puede publicarse, ni las que aún no tienen
confirmado quién sale en SPORTS. **Recortar la figura** quita el fondo en tu equipo, sin tocar la foto.

## 4. Las piezas
En **Piezas** ves las cinco en las tres medidas. Cambia el estilo arriba cuando quieras: los datos no se tocan. Si
falta un dato (la hora, por ejemplo), lo pones o eliges **Dejarla así**: sale el hueco limpio. Algunos estilos dejan
encender o apagar cosas con un clic: Cantera, pensado para los pequeños, trae apagados el marcador, los goleadores y
la clasificación, y Retro vira las fotos a sepia. Si un nombre no cabe,
se encoge y, si aun así no se lee, te pide un nombre corto que solo se usa en las piezas. Escribe en una pieza para
cambiar un texto a mano: ese texto ya no lo cambia SPORTS, y **Volver a enlazar** lo devuelve. Si después cambia el
resultado en SPORTS, se dice qué cambia y en qué piezas: **Cambiar en estas**, **Una por una** o **Ahora no**. Doble
clic en una pieza la abre en GRAPHICS para retocarla.

## 5. Exportar
En **Exportar** eliges las medidas, PNG o JPG para redes y el sangrado del cartel. Los archivos se llaman solos
(01_previa_post.png…) y nunca se pisa uno que ya exista. Nada se publica en redes por ti. **Guardar como pack…** lo
deja en «Mis packs» para la próxima jornada, con el estilo, los colores y tus retoques; no se guardan resultados,
nombres, dorsales ni fotos de nadie.
"""),
    dict(id="studio-revelar-serie", title="Studio: revelar una foto y pasarlo a toda la serie",
         envs=["studio"], categories=["fotografia"], level="inicial", minutes=6,
         actions=["studio.edit.copy_settings", "studio.edit.paste_settings", "studio.photo.virtual_copy",
                  "studio.photo.snapshot", "studio.view.survey"],
         techniques=["revelado", "edición por lotes"], programs=["Lightroom"],
         summary="Revela una, copia sus ajustes a las parecidas y guarda versiones sin miedo a perder nada.",
         result="Una serie con el mismo revelado, y cada foto con su recorte, su enderezado y sus estrellas.",
         body_md="""## 1. Puntúa
Con la foto elegida en la tira de abajo, pulsa de 0 a 5 para las estrellas, P para elegirla y X para rechazarla. Con varias
elegidas vale para todas. Ctrl+Z no quita las estrellas.

## 2. Revela una
Al abrir una foto ya trae su exposición automática. Mueve los controles de la derecha; el original no cambia. Se guarda solo.

Al ampliar ves lo mismo que saldrá al exportar, también el grano y las máscaras. La primera vez que amplías una foto en blanco
y negro o con el fondo desenfocado tarda unos segundos, porque se revela entera.

## 3. Pásalo a las demás
Pulsa Ctrl+Mayús+C para copiar los ajustes. Elige las otras fotos en la tira y pulsa Ctrl+Mayús+V.

No se copian el recorte, el enderezado ni las estrellas: son de cada foto.

## 4. Prueba otra versión
- **Copia virtual** (Ctrl+'): otra edición de la misma foto, sin duplicar el archivo.
- **Instantáneas**: guarda cómo está ahora con un nombre y vuelve con un clic.
- **Encuesta** (N): varias fotos a la vez para quedarte con la mejor.

## 5. Si vienes de EVENTS
**Aprobar y volver a Events** hace que esa foto se entregue con esta edición. **Volver sin cambios** la deja como estaba.

## Si mueves la carpeta
Studio te avisa de que no puede guardar. Vuelve a ponerla en su sitio, o ábrela en el nuevo: los ajustes viajan dentro de ella.
"""),
    dict(id="studio-exportar-fotos", title="Studio: exportar fotos y elegir tamaño y formato",
         envs=["studio"], categories=["fotografia"], level="inicial", minutes=4,
         actions=["studio.file.export"], techniques=["exportación"], programs=["Lightroom"],
         summary="Qué poner en la ventana de exportar de Studio según para qué sea la foto.",
         result="Las fotos acabadas en la carpeta «Studio» de la sesión.",
         body_md="""## 1. Elige las fotos
En la tira de abajo, pulsa una foto o varias con Ctrl. Luego, **Exportar** (Ctrl+E). La ventana dice cuántas van a salir.

## 2. Tamaño
- **Original**: para imprimir o para guardar.
- **2048 px lado largo**: para enviar por correo o ver en pantalla.
- **1080 px lado largo**: para redes.

## 3. Formato
- **JPG** vale para casi todo. Con **Calidad JPG** entre 90 y 95 no se nota diferencia.
- **TIFF de 16 bits (sin pérdida)** pesa mucho más. Úsalo si vas a seguir retocando en otro programa.

## 4. Exporta
Pulsa **Exportar**. Salen con tus ajustes, en la carpeta «Studio» de la sesión. El original no se toca.

Al acabar te dice cuántas han salido. Si alguna no se ha podido, te da su nombre. Las que no habías abierto salen con su
revelado automático.

Las reducidas llevan su medida en el nombre (DSC1-2048.jpg), así que no sustituyen a la grande. Si repites con el mismo tamaño
y formato, la nueva sustituye a la anterior.

## El espacio de color
Déjalo en sRGB si no te han pedido otra cosa: es el que se ve bien en móviles y en la web.
"""),
    dict(id="papelera-recuperar", title="He eliminado algo sin querer: cómo recuperarlo",
         envs=["events", "studio", "graphics"], categories=["fotografia", "diseno_grafico"], level="inicial", minutes=3,
         actions=[], techniques=["recuperar", "papelera"], programs=[],
         summary="Lo que creas en PhootFlow y eliminas no se pierde: dónde está y cómo traerlo de vuelta.",
         result="El diseño, el ajuste o el proyecto otra vez en su sitio.",
         body_md="""## Diseños, ajustes, pinceles y plantillas tuyas
Van a la Papelera de Windows. Ábrela en el escritorio, busca el archivo y elige *Restaurar*. Cierra y abre PhootFlow si no
aparece al momento.

## Proyectos de los espacios
Una boda, un club o una sesión de retrato se recuperan desde el propio programa. Entra en el espacio y abre el menú de la
carpeta, arriba a la izquierda. La última línea recupera los eliminados: por ejemplo,
**Recuperar una celebración eliminada…** o **Recuperar un club eliminado…**.

## Tus fotos
PhootFlow no borra tus originales por su cuenta. Las descartadas de Events se quedan en su sitio o pasan a la carpeta
«Descartadas», según lo que elijas al exportar.

## Lo que no se puede recuperar
- **Borrar las descartadas**, en Events: borra para siempre esas fotos. Está apagado y pregunta cada vez.
- Lo que vacíes tú de la Papelera de Windows.
"""),
    dict(id="print3d-primera-bandeja", title="Impresión 3D: de la pieza a la bandeja",
         envs=["forms", "sculpt"], workspaces=["print3d"], categories=["produccion"], level="inicial", minutes=12,
         techniques=["impresión 3D", "resina", "filamento", "vaciado"], programs=["Chitubox", "OrcaSlicer", "Cura"],
         summary="Trae una pieza, mira qué puede fallar, elige la postura, ahorra material y prepara la bandeja para tu programa.",
         result="Un archivo 3MF con las piezas colocadas, que abres en el programa de tu impresora.",
         body_md="""## Antes de empezar
PhootFlow prepara la bandeja. No enciende la impresora ni habla con ella. Las capas y los soportes los pone, por ahora,
tu programa de siempre.

## 1. Tu impresora y tu material
En Impresión 3D, pulsa **Elige tu impresora** arriba a la derecha y añade la tuya. Copia los datos de su manual y los
del bote. Lo que no sepas, déjalo vacío: PhootFlow no se inventa nada, y lo que dependa de ese dato te lo dice.

A la derecha queda apuntado quién dio cada dato: tú, el fabricante o tu prueba. Con **Buscar la mía…** se rellenan las
medidas de unas pocas máquinas, leídas en la web de su fabricante. Al acabar, **Guardar**.

La primera vez que eliges una de resina salen cuatro avisos de seguridad. Léelos: la resina líquida no se toca.

## 2. Trae las piezas
Pulsa **+** en la tira de piezas: de un archivo STL, 3MF, OBJ, PLY, GLB o STEP, de FORMS o de SCULPT. También puedes
soltar el archivo encima. Tu pieza original no cambia nunca.

Una joya se trae con el archivo para imprimir que guardas en JOYERÍA: se reconoce sola, no se pregunta la medida y no
deja vaciarla, porque la cera es para fundir. Si después cambias la pieza original, aquí sale
**El original ha cambiado**: quítala y vuelve a añadirla.

## 3. Mira qué puede fallar
Pulsa **Revisar ›**. Cada aviso lleva un número, que es el del sitio en la pieza: **Ir al sitio** te lleva. Lo rojo grave
no deja guardar; lo demás lo decides tú con **Seguir así**.

Que no haya avisos no asegura que salga bien: es lo que PhootFlow sabe mirar.

## 4. Elige la postura
**Ver posturas ›** propone hasta tres: la que menos soportes pide, la más rápida y, si señalas una cara, la que no la
marca. Los datos son calculados. Si prefieres otra, pulsa **Girarla a mano** y toca la cara que quieres apoyar.

## 5. Ahorra material
Con resina, en **Ahorrar** ves la pieza cortada por la mitad: maciza, hueca y hueca con refuerzo. Mueve la pared y los
agujeros, y pulsa **Usar este**. Si queda resina dentro no te deja: pon otro agujero o deja ese hueco macizo.

Con filamento la pieza no se vacía: eliges paredes y relleno para calcular, y los pones igual en tu programa.

Elige antes la postura: al girar una pieza vaciada, el vaciado se quita, porque sus agujeros eran para la de antes.

## 6. La bandeja
En **Bandeja** las piezas se colocan solas. Es una propuesta: arrastra la que quieras, y con **No mover** se queda
en su sitio. Abajo tienes el material, el coste y, con resina, el tiempo; todo calculado y sin soportes.

- **Girar** y **Subir**: arrastra un aro o la flecha, o escribe los grados con − y +.
- **Meter en un hueco**: busca piezas que quepan dentro de otra entrando por arriba.
- **Apilar**: torres de iguales. Prueba con dos primero: si la separación es poca, se quedan pegadas.
- **Colocar solas** compara ponerlas en una planta y aprovechar la altura, con lo que ganas y lo que cuesta. Llenarla no
  siempre compensa: lo que va en el aire pide soportes.

Si dos piezas se tocan, sale en rojo dónde. Tu trabajo se guarda igual, pero no se puede mandar a imprimir hasta que
pulses **Separarlas** o las muevas.

**Abrir en mi programa ›** guarda la bandeja y la abre con el programa que Windows use para los archivos 3MF. Si no
hay ninguno, te dice dónde está el archivo.

## 7. El resultado
Con resina, en **Resultado** mueves la barra y ves crecer las piezas capa a capa. **Guardar las capas como imágenes** hace
un .zip con una imagen por capa. No es el formato de tu impresora y no lleva soportes. Si no sabes si tu máquina pide la
imagen en espejo, **Preparar la prueba** (en su ficha) hace una letra F para comprobarlo.

Con filamento, abre la bandeja en tu programa, copia aquí las horas y los gramos que te diga y pulsa **Guardar el
el coste se calcula con esos datos.

## Lo que falta comprobar
Estos archivos aún no se han impreso en ninguna máquina. Prueba primero con una pieza pequeña.
"""),
    dict(id="joyeria-primer-anillo", title="Tu primer anillo: del dibujo al taller",
         envs=["forms"], workspaces=["jewelry"], categories=["produccion"], level="inicial", minutes=10,
         techniques=["anillo", "engaste", "fundición a la cera perdida"], programs=["Rhino", "MatrixGold"],
         summary="Diseña un solitario eligiendo dibujos, arregla lo que tu taller no puede hacer y prepara fotos, coste y fichas.",
         result="Un anillo revisado con los límites de tu taller, con su archivo para imprimir y sus dos fichas.",
         body_md="""## Antes de empezar
Casi todas las joyas de oro se hacen así: se imprime el anillo en cera, se rodea de yeso, se quema la cera y se echa el
metal en el hueco. Después se pule y se pone la piedra. No hace falta que sepas hacerlo, pero sí que lo sepa el dibujo.

## 1. Elige con qué empiezas
En Joyería, elige una tarjeta: solitarios, chatón o alianzas. Pon la talla si la sabes y pulsa **Empezar**. Si no la
sabes, sigue: se cambia cuando quieras.

## 2. Diseña
A la derecha tienes la talla, el aro, el engaste, la piedra y el metal, todo con su dibujo. El anillo cambia mientras
mueves cada mando. El peso tarda unos segundos más: lo calcula el motor de FORMS con la pieza de verdad.

Ctrl+Z deshace. En **Seguir a mano**, **Diseño libre: añadir formas y piedras…** la abre para pegarle bolas, corazones u
otro diseño tuyo y engastar piedras donde toques. **En FORMS, con medidas…** la lleva allí y
te la devuelve aquí con lo que añadas. En ese mismo menú, **Grabar un nombre o un dibujo…** la abre allí con la herramienta de
grabar en la mano: toca la cara y escribe. Los colgantes, pendientes y pulseras se hacen con estos mismos pasos.

## 3. Por qué hay tres medidas
Pulsa **¿Por qué tres?**. La **Terminada** es la que lleva el cliente, y es la única que cambias. La **Fundida** lleva
el metal que se irá al pulir. La de **Para imprimir** es la fundida, agrandada lo que encoge ese metal al enfriarse.

Si mandas la terminada a fundir, el anillo sale delgado y de otra talla. Es el error más caro.

## 4. Los números de tu taller
Arriba a la derecha, **Taller** y luego **Mi taller…**. Ahí van los límites de quien va a fundir: cuánto encoge, lo
mínimo que acepta en el aro o en la garra. Empieza vacío: PhootFlow no pone números por su cuenta.

- **Copiar las** preguntas que faltan te prepara el texto para enviárselo.
- **Copiar orientativos…** trae los que publican otras empresas, con su nombre. Quedan **Sin confirmar** hasta que tu
  taller te diga que sí.

## 5. Revisa
En **Revisar**, el anillo se pinta: rojo es que así no sale, y naranja, que preguntes a tu taller. **Ir al sitio** te
lleva a la parte y te enseña por qué importa. Puedes arreglarlo con un botón, o **Dejarlo y anotarlo**.

## 6. Lo que te cuesta
En **Peso y coste** ves el mismo anillo en cada metal. Lo que falta sale como un botón: púlsalo y escribe el número. Si
falta algo, el total dice **Incompleto**, y no una cifra a medias. **En qué se va el dinero ›** lo reparte entre piedra,
metal y trabajo. Es lo que te cuesta a ti: el precio de venta lo pones tú.

## 7. Las fotos
En **Fotos** eliges metales y piedras y salen todas a la vez, con la misma luz. Pulsa una para verla en grande, de cerca
o dando la vuelta en vídeo. Todas llevan el aviso **Imagen de diseño**, porque la joya aún no existe.
Un colgante, unos pendientes o una pulsera se pueden ver además puestos, a su tamaño real, en **Verla puesta**.

## 8. Entrega
**Entregar** prepara tres cosas: el **Archivo para imprimir**, que ya lleva lo que encoge el metal (no lo agrandes otra
vez), la **Ficha del taller**, con medidas y avisos, y la **Ficha del cliente**, sin costes ni avisos.
**Guardar los tres juntos** los deja en una carpeta.

## Si algo va mal
La joya se guarda sola. Si el disco se llena, lo dice y lo intenta otra vez solo. Una joya dañada sigue en **Los míos**: ábrela y te
ofrece su última versión buena.

## Lo que falta comprobar
Todavía no se ha fundido ningún anillo hecho aquí. Empieza con uno de plata, y que lo mire quien lo vaya a fundir.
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
