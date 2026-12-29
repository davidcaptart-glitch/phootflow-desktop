# SCULPT v1: el motor y su ventana

Motor (§1–5) y ventana, ya en el carril como décimo módulo (§6); §7, del 23/12/2026. 22/12/2026. Alcance decidido por David: D-190 (volumen por capas y
cuatro pinceles; esqueleto y animación, después), D-239 (la IA, segundo paso) y D-193 (gratis y completo). Todo en el
equipo. Diseño general en `PHOOTFLOW_3D_FORMS_SCULPT_RENDER.md` §4.2, §6.9, §7 y §9.2.

## 1. Antes de programar

**La malla.** Cada parte es una malla de triángulos en numpy: puntos en mm (Y arriba, frente a +Z), triángulos y, por
punto, su sitio en el dibujo (de ahí sale la UV). El frente y la espalda son dos «hojas» que nacen de la **misma** red
plana y se cosen por el contorno. Como cada hoja es una altura sobre esa red y la del frente va siempre por delante, una
parte recién hecha sale cerrada y no puede cortarse a sí misma. Los agujeros del dibujo son agujeros de la red.

**Lo que decide el usuario.** Un dibujo plano no dice cuánto sobresale una nariz. El programa **no lo adivina**: pone
valores de partida, siempre los mismos y a la vista (redondo, tan grueso como ancho), y cada parte tiene los suyos:
grosor, inflado, espalda, profundidad, orden, apoyo en lo de detrás, simetría y color. Cambiar una parte rehace esa parte
y las que se apoyan en ella; las demás no se tocan.

**El archivo.** `.pfsculpt` es un JSON con la receta de cada parte, su contorno en mm, el enlace al dibujo y las huellas;
al lado, `mallas/<sha256>.npz` y `tex/<sha256>.png`, una vez aunque se repitan. Va en el almacén común de los espacios
(`workspaces.project_store`): escritura de golpe, autoguardado aparte, versiones y papelera. Si está dañado o a ceros se
aparta, se abre lo último bueno y se dice. (El documento general lo llamaba `.pfmesh`.)

**Qué se reutiliza.**

| De | Qué |
|---|---|
| `render3d` | Escena, materiales, GLB en los dos sentidos, visor, rayo (`pick`), imagen fuera de pantalla, `edges.is_closed`, tangentes |
| `render3d.model_import` | Leer OBJ con sus materiales. **No lee STL ni PLY**: solo GLB y OBJ |
| `forms.export` | Escribir y leer STL (sin el motor de FORMS) |
| `vector_*` | Leer el dibujo, contornos del texto y del trazo, y el pintor, para la textura |

**Dependencias.** Ninguna nueva para la v1: numpy y OpenCV, que ya están. `scipy` está instalado en este PC pero **no**
en `requirements.txt`: no se usa. Desde el 29/12, `manifold3d` (Apache-2.0) une, resta y parte con aristas exactas
(`sculpt/exact.py`). Faltaría, y se pregunta antes: `xatlas` (MIT) para UV de una malla traída de fuera.

## 2. Volumen por capas

`sculpt/outline.py`, `net.py`, `volume.py`, `mesh.py`, `source.py` y `doc.py`. Pruebas en `tests/test_sculpt_volume.py` y
`tests/test_sculpt_doc.py`.

- Cada capa visible es una parte. Una capa recortada sobre otra es pintura de la de debajo. Los trazos cuentan como forma.
- **Inflado.** No sale de la distancia al borde, que deja crestas, sino de una membrana sujeta por el contorno: un círculo da
  una esfera (volumen a menos del 1 %). Con inflado 0, placa con el canto apenas redondeado: una pared del todo vertical
  saldría con triángulos que no se pueden esculpir.
- **Apoyo.** En su plano, posada entera en la parte de detrás o curvada sobre ella. Lo dibujado encima de otra capa nace
  curvado sobre ella; lo demás, en el plano 0. Es una regla de partida, no una lectura del dibujo.
- **Simetría.** Se dibuja un brazo y salen los dos; si la forma cruza el eje, queda una sola pieza.
- **Color y dibujo.** Un solo color = material liso. Con más, la capa pintada es la textura, vista de frente; la espalda va
  con el color que más hay (o con el dibujo, si se pide): si no, saldría la cara en la nuca.
- **Lo que cambia y lo que no.** Grosor, inflado o espalda rehacen esa parte y recolocan lo que se apoya en ella. Color y
  profundidad no rehacen nada. Lo esculpido se vuelve a poner sobre la forma nueva y se avisa.
- **Si cambia el dibujo**, nada se actualiza solo. El color pasa si nadie lo cambió aquí; un contorno nuevo rehace la parte
  salvo que esté esculpida: se conserva o se añade otra al lado.

Límites: lo más fino que el detalle lo afina solo hasta ocho veces; si aun así no cabe, lo dice (`lost`). Las partes son
piezas sueltas que se meten unas en otras: para una sola piel, «Unir o restar con otra…».

## 3. Pinceles

`sculpt/brush.py`. Pruebas en `tests/test_sculpt_brush.py`; medidas con `python tools/medir_sculpt.py`.

Inflar (y hundir), suavizar, arrastrar y pellizcar (y abrir), más pintar la máscara. Radio, fuerza, cuatro caídas, simetría y
máscara. Un trazo va por toques repartidos cada 12 % del radio: da igual a qué ritmo lleguen los avisos del ratón. Inflar, suavizar y
pellizcar solo tocan lo que mira hacia donde se pinta, así que inflar el pecho no hunde la espalda.

**Deshacer**: un trazo guarda solo los puntos que tocó, antes y después (52 bytes por punto), y vuelve exacto. Cambiar la receta
también se deshace, y ahí se conserva la malla de antes.

**Tiempo de un toque** (con numpy y un hilo; mediana y, entre paréntesis, el 95 %; con las dos medidas a la vez y otros programas trabajando):

| Puntos tocados | 97.000 triángulos | 502.000 triángulos |
|---|---|---|
| ≈ 700 | 1,0–1,8 ms (4,5) | 1,0–1,6 ms (4,5) |
| ≈ 2.500 (normal) | 3,4–5,0 ms (8,1) | 2,4–4,2 ms (7,2) |
| ≈ 6.000–7.000 | 6,8–11,5 ms (26,8) | 6,5–9,0 ms (11,7) |
| ≈ 16.000–20.000 | 17–24 ms (34) | 16–29 ms (48) |

- **Cumple** los 16 ms con un pincel normal, también con simetría (hasta 10 ms). Cuesta por lo que toca, no por lo grande que sea la malla.
- **No cumple** con pinceles enormes (más de unos 12.000 puntos) ni, con simetría, a partir de unos 6.000 (15–21 ms). Un ratón
  muy rápido pide varios toques por fotograma: la ventana tendrá que repartirlos. No está incluido pintarlo en pantalla.
- **Lo lento es hacer la malla**: 5 s con 97.000 triángulos y 27 s con 502.000, en una sola parte. Las partes corrientes salen con unos miles y
  tardan décimas. Preparar una parte para esculpir: 0,6 y 1,8 s, una vez.
- Si algún día hace falta más: pasar el bucle del toque a código compilado (un módulo propio en C, o `numba`, que es una dependencia grande) o a la
  tarjeta gráfica. Con estas cifras no merece la pena para la v1.

Límites: un pincel mueve puntos, no añade triángulos. Estirar mucho deja triángulos largos, y a mano se puede hacer que la malla se
atraviese; `mesh.self_cuts` lo encuentra. Subir el detalle de una parte ya esculpida conserva lo esculpido, de forma aproximada.

## 4. Guardar, abrir y exportar

`sculpt/store.py`, `scene.py` y `export.py`. Pruebas en `tests/test_sculpt_store.py`.

- **Guardar.** El JSON con las recetas, y aparte cada malla y cada textura con su huella por nombre. Solo se escribe la malla que cambia. El
  personaje de prueba ocupa 1,2 MB; guardarlo entero la primera vez cuesta 1,2 s, después 0,1 s, y abrirlo 0,2 s. Hay autoguardado, versiones, papelera y copia.
- **Archivo dañado o a ceros.** Se aparta con la fecha y se abre lo último bueno, diciendo cuál. Si lo dañado es la malla de una parte, el
  resto sigue como estaba y esa parte vuelve con su última malla buena; si no hay ninguna, recién hecha del dibujo. Un archivo de un PhootFlow más nuevo no se toca.
- **Exportar GLB, OBJ y STL.** Se escribe en una carpeta aparte, se vuelve a leer y se compara: partes, triángulos, mallas cerradas, volumen,
  medidas y, en GLB y OBJ, colores y dibujos. Si algo no cuadra, el archivo que hubiera sigue como estaba. 0,5–0,9 s con 36.000 triángulos. Un OBJ
  no pisa un `.mtl` o un `.png` ajeno que se llame igual.
- **Avisa** si una parte se atraviesa a sí misma, y en STL de que son cuerpos sueltos y no una sola piel.

Límites: un `.pfsculpt` suelto no lleva dentro sus mallas; para pasarlo a otro PC hará falta un paquete. RENDER lee GLB y OBJ, no STL.

## 5. El personaje de prueba y estado

«Brote», un duende inventado para esto (`tests/sculpt_drawing.py`): 15 capas de VECTOR → 15 partes y 45.000 triángulos, retocado con los
cuatro pinceles (25 trazos), guardado, abierto, exportado a los tres formatos y deshecho entero hasta el punto de partida exacto. Las imágenes
no van al repositorio.

Lo que se ve en ellas:
- De frente se reconoce el dibujo. De lado, el dibujo del cuerpo (las rayas) acaba en la costura y la espalda es lisa: es lo elegido, para que no salga la
  cara en la nuca. Con `back_paint` «drawing» las rayas siguen por detrás.
- Los grosores y profundidades de Brote los puso quien hizo la prueba (`RECIPES`). Los de partida dan otra cosa: todo
  redondo, con orejas y hojas gordas (21 mm en vez de 7 y 9), la nariz casi plana (4 mm en vez de 13) y brazos y botas sin adelantar.
- **Anillos muy tenues** en lo redondo: son de las sombras de `render3d`, no de la malla. Salen igual en una esfera exacta y desaparecen al
  quitar las sombras. Sin tocar.

**Hecho:** volumen, pinceles, deshacer, guardar, abrir, exportar, la ventana (§6) y malla, tornear, extruir y traer modelos (§7). **Sin hacer:** paquete para otro PC.

**Sin probar:** abrir lo exportado en Blender o en un laminador; una tableta de verdad con presión; un dibujo real de David.

**Por decidir:** `manifold3d` para una sola piel (lo pide la impresión 3D); cuánto detalle se deja subir por parte, porque hacer una de 500.000 triángulos tarda 27 s.

## 6. La ventana

«Estudio de escultura» (maqueta `Sculpt3DA`): `sculpt_view.py` (qué hace), `sculpt_panels.py` (lo que se ve), `sculpt_canvas.py` (visor y pinceles),
`sculpt/live.py` (qué trozos van a la tarjeta), `sculpt/propose.py` (la profundidad propuesta), `sculpt_actions.py` y `actions/sculpt.py` (51 acciones).
Pruebas: `tests/test_sculpt_view.py`, `test_sculpt_window.py`, `test_sculpt_propose.py` y `test_sculpt_shell.py`.

- **Primero, la profundidad.** Al traer un dibujo se enseña la figura ya con volumen y un panel que recorre las partes: grosor, relieve, adelanto y por detrás.
  Los valores salen del tamaño y el sitio de cada capa, y cada parte dice por qué («Es alargada y va encima de otra: la dejo como un cordón»). Es una
  **propuesta**: con Brote sale bien, pero las reglas se afinaron mirándolo a él. Falta verlas con otros dibujos.
- **Pinceles**: arcilla, dibujar, suavizar, estirar, inflar, aplanar, pellizcar y recortar plano, más la máscara; ratón o lápiz, tamaño a la vista ([ ], Alt + rueda), simetría, Mayús suaviza y Ctrl
  hace lo contrario. A la tarjeta solo van los trozos que cambian.
- **Guardar**: solo, 3 s después de parar (20 s si la figura es grande) y como mucho al minuto si no se para, en un hilo y sobre una copia. Ctrl+S = versión.
- **Historial por acciones**: apunta cada guardado con lo que se hizo («Inflar ×2»), no cada trazo: una malla no cabe en un paso de texto. Trazo a trazo, Ctrl+Z;
  tras reabrir, Ctrl+Z sigue por los guardados. Las mallas que ya no usa la figura se quedan 7 días: más atrás, el historial puede no poder volver a lo esculpido
  y lo dice.
- **Enviar a RENDER**: guarda la figura y la lleva enlazada a su proyecto, con vuelta. Si cambia aquí, allí avisa; nada se actualiza solo. Si la escena ya la
  tiene, se pone al día en vez de llegar otra.
- **Pose** (articular la figura) no está hecha: su botón apagado se quitó el 29/12.

**Del gesto a la imagen** (`python tools/medir_sculpt_ventana.py`, con la tarjeta de este PC; mediana y, entre paréntesis, el 95 %):

| | 97.000 triángulos | 458.000 triángulos |
|---|---|---|
| Un toque, pincel de 48 px | 13–28 ms (17–61), con todos los tamaños | 25–36 ms (28–51) |
| Un toque, pincel de 160 px | | 42–63 ms (51–98) |
| Lo que sube a la tarjeta | 0,2–1,1 MB | 0,5–4,5 MB |
| Deshacer | 18–58 ms | 35–146 ms |
| Hacer la malla, en un hilo y con Cancelar | 2,6 s | 11,1 s |

Con 97.000 va fluido. Con 458.000 y pincel grande se nota a tirones (16–24 imágenes por segundo). La figura normal, como Brote, tiene unos 39.000.

## 7. Malla, tornear, extruir y traer modelos

- **Malla propia** (`own` en la parte: `mesh`, `lathe`, `model`). Una parte subdividida, reducida, remallada, torneada o traída ya no sale de su contorno: se
  guarda tal cual y solo la mueve el adelanto. «Quitar lo esculpido» la devuelve a su dibujo, a su perfil o a como llegó.
- **Subdividir, Reducir y Remallar** (`sculpt/remesh.py`): siempre cerrada, con el color, la textura y la máscara. Remallar pasa la figura a cubos y vuelve a la
  superficie: une lo que se atraviesa, y lo más fino que un triángulo se pierde (se dice). Unos 6 s para 20.000 triángulos. Tope de la figura: 2 millones.
- **Tornear un perfil** (`sculpt/lathe.py`): cada objeto del dibujo, una parte. El eje se propone (izquierda, medio o derecha) y se cambia a la derecha.
  **Extruir un trazo**: cada capa, una parte llana que sigue con sus reguladores. Un trazo de menos de 2 mm se ensancha a 2.
- **El dibujo cambia**: SCULPT mira la fecha del archivo cada 3 s con la ventana a la vista, dice qué ha cambiado y ofrece «Poner al día», «Añadir también las
  nuevas» o «Ahora no» (no vuelve a avisar de lo mismo). Lo esculpido no se toca. Las partes traídas de otro dibujo siguen al suyo.
- **Traer un modelo** (`sculpt/bring.py`): STL, OBJ, GLB, 3MF y PLY. GLB y 3MF dicen sus unidades; con los demás se pregunta, enseñando lo que mediría. Lo cerrado
  llega tal cual; lo abierto se cierra remallando y se dice; una lámina sin grosor se deja fuera y se dice. Una parte por objeto (más de 60, unidos en una). Varios
  materiales se juntan en una textura. **No llegan:** el color por punto de otros programas, las texturas de un 3MF, el brillo o el relieve, ni la animación.

**Límites:** una parte con malla propia solo se mueve hacia delante o hacia atrás; un modelo traído a una figura que ya existe llega justo delante de ella.
Un modelo con pocos triángulos se esculpe basto: subdivídelo antes. **Sin probar** con modelos reales de otros programas: las pruebas usan archivos hechos aquí.

**Por dónde sigue** (nada de esto está empezado): `manifold3d` para una sola piel (se pregunta), mover y girar partes, y esqueleto.

## 8. Crear en 3D con IA y pintar color (D-279, lámina D-283)

**Motor de la IA** (`sculpt/ai.py`, `ai_core/triposr.py`, `ai_core/onnx_graph.py`). Una imagen → TripoSR (MIT) en este equipo → figura cerrada de 118.000
triángulos, derecha y de 100 mm. El modelo (`triposr.ckpt`, 1,68 GB, de Hugging Face `stabilityai/TripoSR`) se baja solo al pedirlo, comprobando su huella.

- `make` da las cuatro combinaciones de una vez: **tu dibujo en el frente** (la imagen proyectada, ajustada a la figura) o los colores de la IA, y **alisada** o
  no. `layer(got, front, smooth)` = lo elegido. Si la silueta no se parece bastante a la imagen (`FITS`), van los colores de la IA y se dice.
- Medido: de 50 a 66 s con el PC compartido y 2,5 GB de memoria libre. No son los 40 s de la lámina: la ventana dice «alrededor de un minuto».
- **Es una base para esculpir.** En la mascota de prueba solo se veía el 36 %: el resto se lo inventa. La nuca le sale más oscura y a franjas; se arregla pintando.

**Ventana** (`sculpt_ai_ui.py`). `Create` lleva el orden con su propio hilo: elegir imagen → crearla → mirarla (`Look`: por delante y por detrás, giran juntas) →
«Quedármela y esculpir». Hasta ahí no toca el documento; al quedársela es un solo paso de Ctrl+Z. Mientras se crea se puede seguir esculpiendo o cambiar de
módulo: junto a las pestañas se ve «Creando tu figura · 40 % · Ver» y, al acabar, «Tu figura ya está hecha · Verla». Se dicen: descarga, sin figura, poca memoria, nada que valga y «¿Dónde la pongo?».

**Pintar** (`sculpt/skin.py`, `sculpt_color_ui.py`, pestaña Color). El color va en una **textura**, no en los puntos: con 118.000 triángulos, el borde de una
pincelada por puntos sale dentado (unos 0,6 mm) y en textura, limpio. Pincel de color, cuentagotas (o Alt + clic), rellenar, borrar lo pintado y quitarlo todo;
con simetría, máscara, presión y deshacer. Preparar una parte la primera vez: 3,3 s; cada movimiento, unos 6 ms; rellenar, 0,23 s. Al pintar y al mirar la
figura no hay sombra propia: el color se ve como es. Llega igual a RENDER, GLB, OBJ y **3MF**; STL no lleva color.

**Límites**

- Sale en una sola pieza: el pelo y la camiseta no se mueven por separado.
- **Modelos de fuera.** Comprobados un GLB real con textura y otros hechos aquí al estilo de Tripo (960.000 triángulos, JPEG y WebP, con agujeros) y su OBJ: llegan con su
  color. **Sin probar con un archivo de Tripo de verdad.** No entran los GLB comprimidos con meshopt (se dice), y el color por punto de otros programas se pierde (se avisa).
- **Al cerrar** (`SculptView.shutdown`): se cancela lo que esté en marcha, se espera a que pare (de 0,2 a 3,3 s medidos, 10 como mucho) y se guarda. Las ventanas 3D
  pendientes de borrar se borran antes que la aplicación (`sculpt_canvas._tidy_exit`); si no, Qt aborta con 0xC0000409. Pruebas en `tests/test_sculpt_close.py`.
- Sin probar: la descarga real de 1,68 GB desde la ventana y el lápiz físico al pintar.
