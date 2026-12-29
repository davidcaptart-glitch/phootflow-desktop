# Plantillas de GRAPHICS: la biblioteca que las hace (D-434, D-435)

Estado: estilo de la muestra **aprobado** (D-446). Hechas la **tanda 1** (deporte y celebraciones: 78 plantillas para 53
usos distintos, 78 composiciones, 78 estilos), la **primera de Canvix** (D-444: 20 plantillas para 9 usos), la **tanda 2**
(retrato, noche, comida y producto: 18 de cada, 72 composiciones y 72 estilos) y la **tanda 3** (casas, marca y negocio local,
moda y taller, rótulos y DTF: 18 de cada, 90 composiciones y 90 estilos). Juntas, 260 plantillas; las 240 nuestras cubren 109 usos.
El formato del archivo es el de
`docs/graphics_plantillas_formato.md`; los usos, en `docs/graphics_plantillas_usos.md`.

## Cómo se hace una plantilla

`composición` (dónde va cada pieza) + `estilo` (qué letra y qué color es cada papel) + `receta` (uso, espacio y textos de
ejemplo) → un diseño normal de GRAPHICS con sus cuatro medidas. Todo son datos en `assets/graphics/kit/`:

| Archivo | Qué guarda |
|---|---|
| `usos.json` | Los usos, sus campos y en qué espacio se han visto |
| `composiciones.json` | Las piezas y su sitio en post 4:5, cuadrado, historia y A3, en unidades de 1080 de ancho |
| `estilos.json` | Papeles de letra (`display`, `title`, `text`…) y de color (`bg`, `accent`, `ink`…) |
| `recetas.json` | La plantilla: uso + espacio + composición + estilo + textos + foto de ejemplo |

Cada lote añade sus `composiciones_<lote>.json`, `estilos_<lote>.json` y `recetas_<lote>.json`: se leen todos juntos.
En la receta, `photo` es la foto de ejemplo y `logos` = {campo: archivo} sirve para escudos y para varias fotos. Un texto
con papel `free` es adorno y no pasa la prueba de contraste. Una pieza `qr` se escribe con su enlace en `texts`.

- Motor: `template_kit.py` (`build`, `entry`); dibujos propios en curvas editables: `template_art.py`.
- El texto se coloca por la letra, no por la caja, y cada caja dice cuántas líneas admite: más texto baja la letra.
- El A3 sale del post con `pin` (`top`, `mid`, `bottom`, `stretch`) salvo que la pieza diga su sitio.
- Letras: `assets/graphics/fuentes` (28, OFL o Apache, con sus licencias). Un solo grueso cada una: **nunca negrita
  fingida**, que además sale distinta en cada tamaño. Sin «Reserved Font Name», para poder repartir el recorte latino.
- Fotos de ejemplo: sintéticas. `tools/plantillas_figuras.py` = deportistas; `tools/plantillas_fotos.py` = retratos de «barro»,
  platos vistos desde arriba y botes en plató, hechos con números. En la plantilla el hueco va vacío.
- **Escribir un lote**: `tools/plantillas_lote.py`. Se dice el post de 4:5 y las demás medidas salen con reglas, retocables una a
  una (`sq`, `st`, `a3`). Escribe los tres JSON, que son los que mandan.

```
python tools/plantillas.py revisar [lote]     # la revisión, medida por medida
python tools/plantillas.py hoja <lote> <png>  # la hoja de un lote
python tools/plantillas.py cuenta             # usos y plantillas, por separado
python tools/plantillas.py crear [lote]       # el catálogo (un archivo por tanda, `FILES`) y sus miniaturas
python tools/captura_plantillas.py <carpeta>  # la hoja, con el GRAPHICS de verdad
```

## Qué mira la revisión (`template_check.py`)

Que el texto cabe y no pisa a otro (el de ejemplo y uno un 60 % más largo), tamaño mínimo, márgenes (en la historia, 250
arriba y 310 abajo), contraste con lo que hay detrás de verdad (4,5; 3 si es grande), cuánto tapa la foto al título,
huecos, letras que faltan (tildes, ñ, ¿, ¡, €), bloqueos y parecido entre plantillas sin contar el color: misma
composición y misma letra = es la misma. **No dice si es bonita**: eso se mira en la hoja.

## Lo que hay y lo que falta, sin adornos

- En las tandas 1 y 2 cada plantilla tiene su composición y su estilo: ninguna es otra con los colores cambiados.
- Nada impreso todavía.

## Las que parten de Canvix (`template_canvix.py`, `tools/canvix.py`)

Canvix es MIT (© 2026 Ashiq Hussain Mir). De 110 plantillas leídas se han elegido 20: 8 documentos A4, 2 diplomas, un vale,
2 cartas, 3 tarjetas de 85 × 55 y 4 presentaciones de 3 o 4 páginas. Cada una tiene **una medida, la suya**, no cuatro.

- `assets/graphics/canvix/original.json`: las piezas elegidas (sitio y texto en inglés). `tools/canvix.py convertir <carpeta>`
  lee los `.ts` como datos, nunca los ejecuta. No guarda emojis ni fotos.
- `cambios.json`: lo nuestro, por pieza («página.número»): textos en español, sitio, letra, color, lo que se quita y lo que
  se añade (dibujos de `template_art.py`, huecos de foto).
- `tools/canvix.py revisar | crear | hoja <png>`. La revisión mira bordes, textos que se pisan, uno un 30 % más largo,
  contraste y letras. El catálogo es `plantillas/canvix.json`; cada plantilla lleva `origin` (de cuál parte).
- Aviso de licencia en `assets/TERCEROS.md` y texto completo en `assets/graphics/canvix/LICENCIA.txt`.
- La factura es un modelo para rellenar: nadie ha comprobado aquí que lleve todo lo que exige Hacienda.
- Faltan por leer dos plantillas (`monthly-calendar`, `real-estate-open`) y dos archivos que no estaban en la copia.

## Dentro de GRAPHICS

- Están en `assets/graphics/plantillas/`, que GRAPHICS lee: Archivo › «Mis plantillas…», o «Ver» en «Catálogo por oficio y
  uso» del panel Plantillas. Van en el paquete (compilar.py copia `assets` entera): 10,2 MB más, 5,9 comprimidos.
- **Letras** (`graphics_fonts.py`): las 28 se cargan una vez, en 15 ms, 1,5 s después de abrir el programa, al abrir GRAPHICS o
  la primera vez que alguien pinta un texto con una de ellas (FLOW, VECTOR, exportar). Si el equipo ya la tiene, manda la suya.
- **Ajuste a lo ancho**: en estas plantillas (textos con `fit_w`) la letra también baja si una palabra sola es más ancha que su caja. Los demás diseños,
  también los ya guardados, se ajustan como siempre, solo por el alto.
- **QR**: al cambiar el enlace en la ficha se vuelve a dibujar. Al escribir dentro del lienzo, no.
- **Colores**: «Colores» sigue sin cambiar los rellenos de dentro de un dibujo (`GT._recolor`): la pista o la ballena se quedan
  con los suyos; se cambian en el lienzo.

```
python tools/probar_plantillas.py [ids con comas]  # las recorre con la ventana de verdad (≈2,5 s cada una; repártelas en varios procesos)
python tools/captura_catalogo.py <png>             # cómo se ven dentro de GRAPHICS
```

`probar_plantillas.py`, con cada una: ficha con otro título, otro texto y otra foto, crear, cada medida en el lienzo, cambiar un
texto, PNG y PDF de cada medida (y que se parezcan), guardar, reabrir y que esté igual. El 26-12-2026: 98 de 98 sin avisos; el
29-12-2026, las 72 de la tanda 2, también.
