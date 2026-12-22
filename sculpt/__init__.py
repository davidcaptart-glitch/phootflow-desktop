"""SCULPT: mallas con volumen a partir de un dibujo por capas, y pinceles para retocarlas. Sin Qt y sin dependencias nuevas.

Diseño y límites en `docs/SCULPT_V1.md` y `docs/PHOOTFLOW_3D_FORMS_SCULPT_RENDER.md` (§7, §9.2). En mm, Y arriba, frente a +Z.

- `outline`: el contorno de una capa (anillos en mm) y el punto suyo más cercano. `net`: ese contorno relleno con una red
  plana de triángulos regulares. `volume`: la red inflada por delante y por detrás = malla cerrada, según la receta.
- `mesh`: vecinos, normales y comprobaciones (cerrada, sin autocortes, silueta).
- `source`: las capas de un `.pfvector` o de un SVG no fiable → contorno, color y textura de cada una.
- `doc`: el documento `.pfsculpt`, sus partes y qué hay que rehacer cuando cambia una receta.
- `brush`: inflar, suavizar, arrastrar, pellizcar y máscara, con deshacer por zonas tocadas.
- `store`: en disco. `export`: GLB, OBJ y STL, releídos. `scene`: la escena de `render3d` para verlo.
"""
