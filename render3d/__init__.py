"""RENDER 3D común (docs/signage_studio_arquitectura.md §2): lo que comparten los visores 3D de PhootFlow.

- `camera` (sin Qt): matrices y cámara orbital.
- `gl`: utilidades de OpenGL 3.3 core con las clases QOpenGL* de PySide6 (formato, programas, sombras, texturas,
  contexto fuera de pantalla).
- `pick` (sin Qt): rayo contra una malla por piezas (Möller–Trumbore).
- `glb` (sin Qt): el único lector y escritor de glTF binario; lo usan FASHION, los cargadores y las escenas.
- `loaders` (sin Qt): glTF binario (.glb) y OBJ a una malla por piezas.
- `surface`: pintor de superficies duras (pintura, vinilo, cromo, cristal, goma, plástico) con entorno de estudio
  procedural, visibilidad, bloqueo y selección múltiple por pieza y arte proyectado por cara. Es el de SIGNAGE.

Escenas (RENDER, FORMS y SCULPT; docs/PHOOTFLOW_3D_FORMS_SCULPT_RENDER.md):
- `scene` (sin Qt): materiales PBR, luces, cámaras y objetos en mm. `uv` (sin Qt): coordenadas de textura y tangentes.
  `scene_glb` (sin Qt): ida y vuelta a GLB. `edges` (sin Qt): aristas vivas, caras y si una pieza es cerrada.
- `views` (sin Qt): cámara con ortográfica, vistas con nombre y reparto «Solo 3D» / «Cuatro vistas».
- `glsl`: sombreado y entornos comunes de `surface` y `pbr`. `pbr`: pintor de escenas, en pantalla o fuera de ella.
- `viewer`: el visor (Qt) que junta todo; la ventana de cada módulo le pone sus menús.

FASHION usa `camera`, `gl` y `pick` y conserva su pintor de tela (`fashion_gl`).
"""
