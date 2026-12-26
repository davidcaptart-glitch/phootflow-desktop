# ILUSTRACIÓN (ILLUSTRATION STUDIO): repaso de cierre

Recorrido con las ventanas reales del espacio y de VECTOR: empezar un personaje, los 15 pinceles de «Pintar», pinceles de fuera, pintura
húmeda, tableta simulada, capas, máscara, fusión, hoja girada, texto y símbolos, guardar, versiones, exportar, cerrar y abrir, copiar la
carpeta a otro sitio y romper archivos. Personajes siempre vestidos, sin fotos reales.

## Lo que fallaba y ya está arreglado

| Qué pasaba | Cómo repetirlo | Ahora |
|---|---|---|
| **Al copiar la carpeta a otro sitio se perdía lo pintado**, sin decirlo: se guardaba en la carpeta común de VECTOR | Copiar el proyecto a un USB y abrirlo allí | Lo pintado va dentro del proyecto. Los dibujos de antes se traen al abrirlos en «Pintar», y lo de antes no se toca |
| **Un archivo de pintura vacío impedía abrir** el dibujo | Un `.png` de `pintura` con 0 bytes | Abre, dice qué capa tiene una parte dañada y se ve todo lo demás |
| Un archivo de pintura cortado, o su carpeta perdida, **se veía en blanco sin avisar** | Cortar el archivo o quitar la carpeta | Lo dice. Al pintar encima, el dañado se aparta: no se pisa |
| **Con el dibujo dañado**, «Pintar» no dejaba entrar y la hoja daba un error que no se veía | Un `.pfvector` cortado | Ofrece volver a la última copia buena, la de la última vez que se abrió en «Pintar» |
| Un personaje dañado **desaparecía de «Mis personajes»** | Estropear su `.pfillustration` | Sale con ⚠ y, al abrirlo, vuelve a su última versión buena |
| **«Difuminar» no hacía nada**: saltaba a la capa Sombras, vacía | Pintar con tinta y elegir Difuminar | Se queda en la capa donde estás |
| Un dibujo grande **tardaba mucho en guardarse** | La tabla de abajo | Unas cinco veces menos |

Ya iba bien: la presión y la goma del lápiz, deshacer y rehacer, pintar con la hoja girada, los pinceles de GIMP, Photoshop y Procreate
(archivos inventados), la máscara, la fusión, el texto y los símbolos al reabrir, duplicar, recuperar tras un cierre inesperado y exportar
PNG, PDF y SVG.

## Un A3 a 300 ppp (3508 × 4961)

Capas llenas de dibujo, el peor caso, con el PC ocupado en otras cosas.

| | 4 capas, antes | 4 capas, ahora | 10 capas, antes | 10 capas, ahora |
|---|---|---|---|---|
| Memoria con el dibujo a la vista | 879 MB | 582 MB | 1777 MB | 1030 MB |
| Guardar todo por primera vez | 14,5 s | 2,6 s | sin medir | 7,9 s |
| Cada paso del pincel, de media | 13 ms | 16 ms | 16 ms | 20 ms |

Abrir 4 capas tarda 2,9 s. No hay una cifra de antes que valga: la que se tomó, 18,5 s, incluía una comprobación nueva que luego se cambió.
La diferencia en los pasos del pincel cabe en lo que varía de una vez a otra. Los archivos guardados son iguales byte a byte.
Después del primer guardado solo se escribe lo que cambia.

## Lo que falta

- **Viñetas y páginas de cómic**: necesitan lámina de David. Hoy «Cómic» es un estilo de dibujo, no una página.
- **«Volver a una versión» trae el personaje, no lo pintado.** Guardar la pintura en cada versión llenaría el disco: hay que decidirlo.
- El modelo 3D va con su ropa interior fija; vestirlo con prendas de FASHION sigue en «Próximamente».
- Sin probar: una tableta de verdad, pinceles comprados y un A3 en un PC con 8 GB de memoria.
