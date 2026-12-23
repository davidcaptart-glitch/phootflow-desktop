# Primera prueba de escaneo: guion

Preparado el 23/12/2026. Desarrolla el §13 de [`PHOOTFLOW_SCAN_BODY.md`](PHOOTFLOW_SCAN_BODY.md). **Nada está programado ni probado todavía.** Lo que
se quiere saber: si unas fotos normales dan un modelo útil en este PC, cuánto tarda y cuánto se equivoca en las medidas.

## 1. Lo que hace David

Las fotos, con su **Pixel 7** y la app de cámara de siempre: [`PHOOTFLOW_ESCANEO_FOTOS.md`](PHOOTFLOW_ESCANEO_FOTOS.md). Se guardan fuera del repositorio, en
`C:\Escaneos\objeto` y `…\antebrazo`.

**Requisito de David (23/12/2026): el escaneo vale con cualquier móvil.** El camino base son fotos normales. No se exige LiDAR, sensor de profundidad ni una marca
concreta; lo que traiga un móvil solo mejora el resultado. Por eso la prueba:

- no usa nada propio del Pixel: ni RAW, ni profundidad, ni su procesado especial;
- toma la escala de la regla o de la cinta, nunca del teléfono;
- acepta igual fotos o un vídeo;
- lee la focal de los datos de la foto si vienen y, si no, la calcula. Se probarán las mismas fotos de las dos maneras.

Las fotos del antebrazo no salen del PC, no entrenan nada y se borran cuando David lo diga. El resultado será **aproximado**, no una copia exacta.

**De dónde salen los ajustes del guion.** Leído en la ayuda de Google: [ubicación](https://support.google.com/pixelcamera/answer/2838995?hl=es),
[Visión nocturna y Más luz](https://support.google.com/pixelcamera/answer/9708795?hl=es), [candado de enfoque y exposición](https://support.google.com/pixelcamera/answer/14106982?hl=es),
[copia de Google Fotos](https://support.google.com/photos/answer/6193313?hl=es) y [cable USB](https://support.google.com/android/answer/9064445?hl=es). Que el Pixel 7 no
tiene macro, que su gran angular es de enfoque fijo y que el 2x es un recorte: [Android Authority](https://www.androidauthority.com/google-pixel-7-camera-features-3214601/).

**Sin confirmar:** esas páginas de Google hablan de la app en general, no del Pixel 7 por su nombre, así que algún menú puede cambiar. No dicen si al volver a activar la
copia se suben las fotos hechas mientras tanto; por eso se borran antes del móvil. Las distancias y el número de fotos son criterio nuestro, y `DCIM\Camera` es la carpeta
habitual, no un dato leído.

## 2. Lo que hacemos nosotros

| Paso | Con qué | ¿Hay que bajar algo? |
|---|---|---|
| Descartar fotos movidas | La nitidez que ya mide PhootFlow | No |
| Sacar las fotos del vídeo | `python -m scan.frames <vídeo> <carpeta vacía>`, ya hecho | No |
| Situar las cámaras | COLMAP 4.2.1, ya bajado | No |
| Superficie **basta** | El mismo COLMAP, a partir de los puntos que ya tiene | No |
| Color | El mismo COLMAP | No |
| Escala | Las medidas de David | No |
| Superficie **fina** | MVE, sin compilar aún | Sí, ver el apartado 3 |

Órdenes de la prueba sin bajar nada más. Se ha comprobado que esos programas y opciones están en el COLMAP bajado, **no** que den buen resultado:

```
colmap feature_extractor    --database_path db.db --image_path fotos --ImageReader.single_camera 1 --FeatureExtraction.use_gpu 0
colmap exhaustive_matcher   --database_path db.db --FeatureMatching.use_gpu 0
colmap mapper               --database_path db.db --image_path fotos --output_path situadas
colmap image_undistorter    --image_path fotos --input_path situadas/0 --output_path plano
colmap delaunay_mesher      --input_path plano/sparse --input_type sparse --output_path basta.ply
colmap mesh_texturer        --workspace_path plano --input_path basta.ply --output_path color
```

**Se sigue adelante si:** se sitúan al menos el 90 % de las fotos, el objeto se reconoce sin explicaciones y la segunda medida falla ≤ 2 %. En el antebrazo:
≥ 90 % de las fotos y contornos con ≤ 3 % de error. Se apuntan también el tiempo y la memoria.

**Fotos contra vídeo:** el mismo objeto, por los mismos pasos, con las mismas dos medidas. Se comparan fotos situadas, error, huecos y tiempo. Hacer solo una de las dos
cosas también vale.

**Lo que se espera:** la superficie basta puede servir para un objeto con mucho dibujo. En la piel saldrá con bultos y huecos, y para colocar un tatuaje
seguramente no baste. Por eso se mide antes de pedir más descargas.

## 3. Lo que falta para una superficie fina con la tarjeta AMD

El paso fino de COLMAP necesita una tarjeta NVIDIA. La versión para AMD existe solo como código, está documentada para Linux, y AMD da la RX 6800 por **no
compatible** con sus herramientas actuales para Windows (7.2). Así que la vía es usar el **procesador**.

| Opción | Qué hay que bajar | Licencia | Opinión |
|---|---|---|---|
| **A. MVE compilado aquí** | Su código ([versión para CMake](https://github.com/andre-schulz/mve/tree/cmake), `9d0b86ca`, unos 3 MB), cuatro librerías de imagen (unos 9,5 MB), CMake y el compilador de Microsoft (**varios GB**; Microsoft da de 2,3 a 60) | BSD, y similares en las librerías | **La recomendada**, solo si la superficie basta no llega |
| B. OpenMVS ya compilado | [22,4 MB](https://github.com/cdcseacave/openMVS/releases/tag/v2.4.0) | **AGPL**, y declara una parte «solo para investigación» | No: SC-03 |
| C. Escribirlo nosotros con el OpenCV que ya usa PhootFlow | Nada | — | Idea sin probar: más trabajo y peor detalle, pero sin licencias ni compilador |
| D. COLMAP para AMD en Windows | Herramientas de AMD y compilador, varios GB | BSD y la de AMD | No: la tarjeta no está admitida |

De la opción A hay que saber que:

- En Windows, sus autores no le dan soporte, y nadie ha comprobado que compile con el compilador actual.
- Lo que se compile no irá firmado: **Smart App Control puede bloquearlo**, como ya hizo con una pieza de PhootFlow.
- El color lo pondría COLMAP, así que `mvs-texturing` **ya no hace falta**.

**Ojo con repartirlo:** la superficie basta de COLMAP usa por dentro CGAL, que es GPL. Para probar aquí no importa; para meterlo dentro de PhootFlow habría que
mirarlo antes.

## 4. Pregunta para David, más adelante

Ya contestado: Pixel 7, y primero el objeto.

1. Si la superficie basta no llega, ¿instalo el compilador de Microsoft y MVE? Se preguntará entonces, con el tamaño exacto. Ahora no hay que decidirlo.
