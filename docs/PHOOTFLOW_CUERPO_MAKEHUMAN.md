# El cuerpo 3D: qué hay que bajar de MakeHuman

Preparado el 23/12/2026 para las decisiones D-207 (un cuerpo común), D-208 (MakeHuman, hombre y mujer), D-209 (FASHION prueba prendas en
él) y D-245 (ningún cuerpo de niño en TATTOO). La lista sale del índice público
del repositorio.

> **Hecho el 23/12/2026 (D-303, opción A).** Bajados los 453 archivos a `%APPDATA%\PhootFlow\modelos\makehuman\a8bc2d54ff0a`: los 453
> coinciden en tamaño y huella, y las 444 formas dicen dentro que son CC0. Ninguno se ha apartado. Los baja y comprueba
> `body3d/source.py`. El motor es `body3d/` y se explica al final.

## La petición, en una frase

Bajar **453 archivos, 45,1 MB en total**, del repositorio oficial de MakeHuman, todos con licencia **CC0** (se pueden usar, cambiar y
vender dentro de PhootFlow sin pagar ni citar). No se instala nada y no se ejecuta nada de ellos.

| Qué | Archivos | Tamaño | Para qué |
|---|---|---|---|
| Malla base | 1 | 1,7 MB | El cuerpo: 19 158 puntos, con el mapa para las texturas |
| Esqueleto, pesos y una pose | 3 | 1,1 MB | Doblar brazos y piernas |
| Cómo se combinan las formas | 1 | 0,02 MB | La tabla de MakeHuman |
| Formas generales de adulto | 96 | 30,4 MB | Hombre y mujer, altura, peso, músculo, proporciones y origen |
| Formas del cuerpo | 264 | 10,1 MB | Brazos, piernas, torso, cadera, cuello y medidas |
| Formas del pecho, de adulta | 84 | 1,0 MB | Lo mismo, para el pecho |
| Ojos | 4 | 0,8 MB | Para que la cara no salga hueca |

- **Página de origen:** <https://github.com/makehumancommunity/makehuman>
- **Versión fija:** `a8bc2d54ff0ac92e78ff71431b1023eda42bf482` (26/06/2024, la última). La última numerada es la v1.3.0.
- **Lista exacta, con el tamaño y la huella de cada uno:** [`makehuman_archivos.tsv`](makehuman_archivos.tsv). Cada archivo se baja de
  `https://raw.githubusercontent.com/makehumancommunity/makehuman/<versión>/makehuman/data/<ruta>` y se rechaza si su huella no coincide.
- **Dónde irían:** a la carpeta de modelos de PhootFlow en el PC. No al repositorio.

## La licencia

| Archivos | Licencia | Dónde lo dice |
|---|---|---|
| Malla y ojos | CC0 1.0 | [LICENSE.md](https://github.com/makehumancommunity/makehuman/blob/a8bc2d54ff0ac92e78ff71431b1023eda42bf482/LICENSE.md): «base mesh and proxies»; además, dentro de `base.obj` y de `high-poly.mhclo` |
| Formas (`.target`) | CC0 1.0 | LICENSE.md: «Targets and modifiers»; además, en la cabecera de cada carpeta mirada |
| Esqueleto y pesos | CC0 | Dentro de los dos archivos |
| Pose y tabla de combinación | CC0 1.0 | LICENSE.md; dentro no lo repiten |

De los `.target` se ha leído **uno por carpeta en cinco carpetas**, no los 444, antes de bajarlos. Al bajarlos se comprobó la línea
CC0 de cada uno: la tienen todos.

**No se toca:** el programa de MakeHuman y sus imágenes de botones y deslizadores (AGPL), ni los paquetes CC BY de su comunidad. La forma de
combinar las formas se escribe de nuevo en PhootFlow, sin copiar su código.

## Solo adultos

- La lista no lleva ninguno de los 228 archivos `baby` y `child`. Tampoco se podrán generar esos cuerpos a partir de lo bajado.
- En MakeHuman, «young» son **25 años**; por debajo mezcla con las formas de niño. Sin ellas, **la edad mínima del cuerpo es 25**.
- Las formas de persona mayor (hasta 90 años) son otros 168 archivos y 30,4 MB. No hacen falta para empezar.

## Lo que se pedirá más adelante, aparte

- **Piel con fotos:** los paquetes oficiales [skins01](https://static.makehumancommunity.org/assets/assetpacks/skins01.html) (mujer, 104 MB) y
  [skins02](https://static.makehumancommunity.org/assets/assetpacks/skins02.html) (hombre, 76 MB), CC0 según su página. De momento, la piel es la que ya
  calcula PhootFlow. No se ha mirado su contenido; algunas llevan genitales.
- **Otra fuente posible:** [MPFB2](https://github.com/makehumancommunity/mpfb2), del mismo equipo y más activa, con las formas comprimidas (unas tres veces
  menos). No se propone: los originales se pueden leer y comprobar uno a uno.

## Pregunta para David

> **¿Bajo el cuerpo 3D de MakeHuman?** 453 archivos, 45,1 MB, de su repositorio oficial de GitHub, licencia CC0, hombre y mujer, solo adultos
> desde 25 años.
>
> A) Sí (recomendado) · B) Sí, y también las formas de persona mayor (75,5 MB en total) · C) Todavía no

## El motor (`body3d/`)

Uno para TATTOO, FASHION, SCULPT, RENDER y Personajes. Hoy lo usa solo TATTOO (`tattoo/body.py`); FASHION no ha cambiado.

| Pieza | Qué hace |
|---|---|
| `figure.py` | Hombre o mujer, altura exacta de 140 a 215 cm, peso, músculo, proporciones y 16 reguladores por zonas; `measures()` da altura, contornos y largos |
| `pose.py` | 16 mandos en grados con los topes de una persona: brazos, codos, antebrazos, muñecas, dedos, piernas, rodillas, tobillos, torso y cabeza |
| `wear.py` | Malla fina de unos 100 000 triángulos, ojos y **prenda base opaca siempre puesta**: pantalón corto y, en la mujer, también top |

- La piel que tapa la prenda **no está en la escena**: no hay nada que enseñar aunque se quite la prenda.
- Los triángulos son los mismos en cualquier complexión y postura del mismo sexo: un tatuaje no se mueve de su sitio.
- Preparar un cuerpo tarda alrededor de 1 s la primera vez y unas décimas después.

**Tatuajes, medidos en el hombre de 177 cm** (contando solo la tinta; deformación = la peor del 99 % de la tinta):

| Tatuaje | En el dibujo | Sobre la piel | Deformación al colocarlo | Con el codo a 110° |
|---|---|---|---|---|
| Tira del brazo entero | 120 × 479 mm | 119 × 480 mm | 5 % | Se estira hasta un 46 % en el codo; 10 cm² en el pliegue |
| Manga que da la vuelta | 314 × 417 mm | 315 × 420 mm | 8 % | Se estira hasta un 73 % en el codo; 15 cm² en el pliegue |
| Espalda | 300 × 360 mm | 300 × 356 mm | 5 % | Se estira hasta un 7 % |
| Brazalete de 30 mm | 215,8 × 30 mm | 215,7 × 30,2 mm | 11 % | Los cabos siguen a menos de 1 mm |

**Límites.** Con el codo o la rodilla muy doblados, las dos partes del miembro se atraviesan un poco en vez de aplastarse. No hay arrugas finas, ni
pelo, ni manos que se cierren. Preparar la tinta de tres tatuajes grandes tarda de 10 a 20 s; después, cambiar la postura es inmediato. El
estirón del codo sale del esqueleto, no se ha comparado con piel real. Es un cuerpo de ejemplo, nunca la réplica de una persona.
