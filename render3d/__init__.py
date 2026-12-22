"""RENDER 3D común (docs/signage_studio_arquitectura.md §2): lo que comparten los visores 3D de PhootFlow.

- `camera` (sin Qt): matrices y cámara orbital.
- `gl`: utilidades de OpenGL 3.3 core con las clases QOpenGL* de PySide6 (formato, programas, sombras, texturas,
  contexto fuera de pantalla).
- `pick` (sin Qt): rayo contra una malla por piezas (Möller–Trumbore).
- `loaders` (sin Qt): glTF binario (.glb) y OBJ con `json` + numpy, sin dependencias nuevas.
- `surface`: pintor de superficies duras (pintura, vinilo, cromo, cristal, goma, plástico) con entorno de estudio
  procedural, visibilidad, bloqueo y selección múltiple por pieza y arte proyectado por cara.

FASHION usa `camera`, `gl` y `pick` y conserva su pintor de tela (`fashion_gl`).
"""
