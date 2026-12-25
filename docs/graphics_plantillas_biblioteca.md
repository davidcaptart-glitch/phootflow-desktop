# Plantillas de GRAPHICS: la biblioteca que las hace (D-434, D-435)

Estado: **muestra de seis, pendiente de que David apruebe el estilo**. No hay tanda 1. El formato del archivo es el de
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

- Motor: `template_kit.py` (`build`, `entry`); dibujos propios en curvas editables: `template_art.py`.
- El texto se coloca por la letra, no por la caja, y cada caja dice cuántas líneas admite: más texto baja la letra.
- El A3 sale del post con `pin` (`top`, `mid`, `bottom`, `stretch`) salvo que la pieza diga su sitio.
- Letras: `assets/graphics/fuentes` (13, OFL o Apache, con sus licencias). Un solo grueso cada una: **nunca negrita
  fingida**, que además sale distinta en cada tamaño. Sin «Reserved Font Name», para poder repartir el recorte latino.
- Fotos de ejemplo: sintéticas (`python tools/plantillas_figuras.py`). En la plantilla el hueco va vacío.

```
python tools/plantillas.py revisar            # la revisión, medida por medida
python tools/plantillas.py crear              # muestra.json y sus miniaturas
python tools/captura_plantillas.py <carpeta>  # la hoja, con el GRAPHICS de verdad
```

## Qué mira la revisión (`template_check.py`)

Que el texto cabe y no pisa a otro (el de ejemplo y uno un 60 % más largo), tamaño mínimo, márgenes (en la historia, 250
arriba y 310 abajo), contraste con lo que hay detrás de verdad (4,5; 3 si es grande), cuánto tapa la foto al título,
huecos, letras que faltan (tildes, ñ, ¿, ¡, €), bloqueos y parecido entre plantillas sin contar el color: misma
composición y misma letra = es la misma. **No dice si es bonita**: eso se mira en la hoja.

## Lo que hay y lo que falta, sin adornos

- Hay 6 composiciones, 6 estilos y 12 dibujos. Con eso no salen 1.100 plantillas distintas: cruzarlos da 36 como mucho,
  y no todos los cruces valen.
- Para la meta, a unos 3,4 diseños por pareja de espacio y uso, hará falta del orden de 40-60 composiciones y 15-20
  estilos, además de fotos de ejemplo por oficio. Es una estimación, no una medida: se afina con la tanda 1.
- La muestra está en `assets/graphics/plantillas_muestra/`, que GRAPHICS **no lee**. Al aprobarla se pasa a
  `assets/graphics/plantillas/`.

## Lo que necesita GRAPHICS (sesión product)

1. **Letras**: al abrir GRAPHICS, cargar las de `assets/graphics/fuentes` (`template_kit.register_fonts()`). Sin esto las
   plantillas salen con otra letra. Es lo único imprescindible antes de publicarlas.
2. **Campos con nombre**: hoy hay «Título» y una lista «Datos»; un marcador o una pareja piden «Tantos de casa», «Nombre 2».
   Los elementos ya llevan ese nombre.
3. **Colores**: «Colores» no cambia los rellenos de dentro de un dibujo vectorial (`GT._recolor`): la pista o la ballena se
   quedan con los suyos.
4. **Ajuste a lo ancho**: `G.fit_text` baja la letra si no cabe en alto; una sola palabra más ancha que su caja se sale.
