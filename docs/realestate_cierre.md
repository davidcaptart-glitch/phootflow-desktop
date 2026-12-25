# REAL ESTATE: cierre

Estado a 26 de diciembre de 2026. Lo que el espacio hace, sus decisiones y fases están en
`docs/real_estate_studio_arquitectura.md`. Aquí va el recorrido de cierre, lo arreglado y lo que **solo dirá un
trabajo real**. Nada de la vivienda se inventa: en el recorrido, los datos los pone la prueba con su fuente.

## Recorrido hecho con la ventana real

`tests/test_realestate_recorrido.py` (RealEstateView de verdad, fotos inventadas de 900×600, Drive simulado) y, a
mano, el mismo con 18 fotos de 3000×2000 en 6 horquillados con hora y exposición en los EXIF:

propiedad nueva con sus datos y su fuente → fotos → selección → HDR de cada serie → perspectiva → luz (cielo
cambiado: composición con su aviso; deshacer y rehacer) → plano a escala → ficha en PDF y folleto → **dossier en FLOW**
(el folleto, que es un diseño de GRAPHICS, y las fotos que van, colocados en un documento de FLOW y a PDF) → entrega →
entrega repetida → compartir con Drive simulado → cerrar y abrir → la carpeta de las fotos movida.

Tiempos del recorrido grande (este PC, 18 fotos de 6 MP):

| Paso | Antes | Ahora |
|---|---|---|
| Analizar las 18 fotos (Selección) | 25 s | 11 s |
| HDR de las 6 series a tamaño completo | 70 s | 52 s |
| Perspectiva + luz | 13 s | 12 s |
| Ficha en PDF + folleto | 5–6 s | 5 s |
| Entrega (6 fotos a portales e imprenta, plano y ficha) | 37–39 s | 39 s |
| Entrega repetida sin cambios | 29–39 s | 39 s |
| Volver a enlazar la carpeta movida | 18 veces a mano | una |

## Arreglado en el recorrido

- **Selección: estancias enteras sin ninguna foto.** Las «gemelas» se juntaban en cadena por el parecido (dHash); en
  un piso cuyas estancias se parecen por fuera (mismo ventanal, mismo techo), el dormitorio y el baño se quedaban
  todo en «No». Ahora dos fotos de estancias distintas nunca son la misma toma.
- **Selección: dos elegidas del mismo horquillado.** Con mucha diferencia de luz, las tomas de una serie no se
  parecían y salían dos. Ahora un horquillado (por la hora y la exposición de los EXIF, guardadas al analizar) es una
  sola toma.
- **Carpeta movida: había que enlazar las fotos una a una.** Ahora, al enlazar una, las demás que estén en la carpeta
  nueva con el mismo nombre, sitio y tamaño se enlazan solas (nunca otra foto con el mismo nombre), y siguen las
  sesiones enlazadas, lo apuntado de las entregas y lo compartido (`photo_delivery.moved`).
- **La entrega decía «6 sin editar todavía: salen con el revelado de partida»** de unos HDR ya acabados. Ahora solo
  cuenta las originales sin acabado.
- **Leer un JPEG** (vista previa, análisis, HDR): una tabla de 256 valores en vez de la cuenta por píxel (el mismo
  número) y, para lo reducido, decodificado ya pequeño. 3 veces más rápido a tamaño completo, 6 en el análisis.

## Lento y no es de este espacio (apuntado, no tocado)

- **La entrega vuelve a revelar cada HDR con Studio** (`workspaces/photo_delivery.render`: un archivo sin ajustes de
  Studio ni de Edits es «base» y pasa por `SE.export` con los valores de partida). El resultado es casi el mismo
  (diferencia media de 1,3 sobre 255), pero cuesta ≈ 3 s por foto y tamaño; con fotos de 24 MP, el cuádruple. Un
  resultado ya acabado podría copiarse y reducirse sin revelar: es de la pieza común, que lleva cambios de otra sesión.
- La **entrega repetida** lo rehace todo, aunque nada haya cambiado (no se mezcla ni se duplica: misma carpeta,
  mismos archivos). Para lo cambiado está «Ponerla al día», que solo rehace esas.
- Al compartir avisa «4 sin ficha en LIBRARY: no se sabe quién sale» (la regla común de privacidad). En una entrega
  de interiores casi siempre no sale nadie; la regla es de COLLABORATION.

## Solo lo dirá un trabajo real

1. **Fotos de cámara**: RAW de 24–26 MP, horquillados de 3, 5 o 7 tomas, trípode y cámara en mano, ventanas muy
   quemadas. Los tiempos se midieron con JPEG de 6 MP; el HDR y la entrega crecerán con el tamaño.
2. **La selección con un piso de verdad**: estancias que se parecen mucho, varias fotos de la misma estancia desde
   sitios distintos (no son gemelas: hay que ver si el parecido las junta), fotos sin hora en los EXIF.
3. **Las estancias de la IA** (CLIP local): solo se han probado los textos incluidos.
4. **Perspectiva y luz** sobre interiores reales: cuándo el aviso de proporciones salta de más o de menos, y cómo queda
   la vista por la ventana traída de la toma oscura.
5. **Planos reales** (PDF de la agencia, DXF de un arquitecto) y la suma de las estancias contra la nota simple.
6. **Lo que pide cada portal** (idealista, Fotocasa, habitaclia, pisos.com): las medidas están con su página oficial,
   fecha y «sin comprobar»; PhootFlow no sube nada.
7. **Drive con cuenta real**: la entrega por enlace de 90 días y los comentarios de una agencia de verdad.
8. **Un folleto impreso** y la ficha de escaparate en A3.
9. **Amueblado virtual y vídeo**: siguen «Próximamente».

## Pantallas que harían falta (apuntadas, no hechas)

- Ninguna para lo de este cierre: lo arreglado usa las páginas que hay (Selección, Fotografías, Entrega).
- El dossier en FLOW funciona colocando el folleto y las fotos en un documento de FLOW a mano. Un «Llevar a FLOW» que
  lo monte solo sería una pantalla (o un paso) nuevo: necesita lámina.
