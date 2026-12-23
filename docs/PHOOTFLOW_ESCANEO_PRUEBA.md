# Primera prueba de escaneo: guion

Preparado el 23/12/2026. Desarrolla el §13 de [`PHOOTFLOW_SCAN_BODY.md`](PHOOTFLOW_SCAN_BODY.md). **Nada está programado ni probado todavía.** Lo que
se quiere saber: si unas fotos normales dan un modelo útil en este PC, cuánto tarda y cuánto se equivoca en las medidas.

## 1. Lo que hace David

### Para las dos sesiones

- Cualquier cámara vale: el móvil o la Sony. Apunta cuál. **Una sola cámara y un solo objetivo por sesión**, sin tocar el zoom.
- JPG a máxima calidad. Sin flash, sin modo retrato, sin gran angular (0,5×) y sin filtros de belleza.
- Luz suave y pareja: junto a una ventana sin sol directo, o a la sombra.
- Fotos quietas y nítidas. Cada foto debe repetir **más de la mitad** de lo que se ve en la anterior.
- **Ubicación apagada** en la cámara.
- Pasa las fotos por cable. WhatsApp las encoge y las estropea.
- Guárdalas en `C:\Escaneos\objeto` y `C:\Escaneos\antebrazo`: fuera de PhootFlow, de Drive y de OneDrive.

### Sesión 1: un objeto (10 minutos)

1. Elige algo **mate, con dibujos o textura y de 10 a 30 cm**: un zapato, un juguete, una caja decorada. Nada de cristal, metal brillante ni blanco liso.
2. Ponlo sobre una hoja de periódico, con una regla al lado. **No se mueve nada**: te mueves tú.
3. Haz tres vueltas completas, de unas 20 fotos cada una: a la altura del objeto, desde unos 45° por encima y casi desde arriba.
4. Haz 5 fotos más de cerca, sin saltos bruscos de distancia.
5. Mide con calibre o cinta **dos distancias** entre puntos fáciles de reconocer, y apúntalas. Una sirve para poner la escala y la otra para comprobar el error.

Total: unas 65 fotos.

### Sesión 2: tu antebrazo (10 minutos)

Solo cuando el objeto haya salido bien.

1. Solo el antebrazo, de la muñeca al codo. Que no salga la cara ni otra persona, ni un espejo detrás.
2. Que haga las fotos **otra persona**: el brazo no se puede mover y con una mano no se da la vuelta.
3. Siéntate y apoya el codo y la mano en dos puntos, con el antebrazo **en el aire** para poder verlo por debajo. Quita reloj y pulseras.
4. La piel lisa casi no tiene puntos en que fijarse. Haz con bolígrafo o rotulador lavable unas **30 marcas pequeñas y distintas** (cruces, letras, puntos),
   repartidas también por detrás. Si tienes un tatuaje ahí, mejor aún.
5. Pega dos trozos de cinta a **100 mm justos** uno de otro.
6. Haz tres vueltas de unas 20 fotos: a la altura del brazo, desde arriba y desde abajo. Rápido: en dos o tres minutos el brazo se mueve.
7. Mide con cinta el **contorno en tres alturas** (muñeca, mitad y parte más ancha) y apunta a cuántos centímetros de la muñeca está cada una.

Estas fotos no salen del PC, no se suben a ningún sitio, no entrenan nada y se borran cuando lo digas. El resultado será **aproximado**, no una copia exacta
del brazo.

## 2. Lo que hacemos nosotros

| Paso | Con qué | ¿Hay que bajar algo? |
|---|---|---|
| Descartar fotos movidas | La nitidez que ya mide PhootFlow | No |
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

## 4. Preguntas para David

1. ¿Con qué cámara lo harás: qué móvil, o la Sony?
2. ¿Hacemos primero solo el objeto? *(Recomendado: sí.)*
3. Si la superficie basta no llega, ¿instalo el compilador de Microsoft y MVE? Se preguntará entonces, con el tamaño exacto. Ahora no hay que decidirlo.
