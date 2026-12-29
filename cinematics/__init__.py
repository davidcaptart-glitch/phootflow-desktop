"""CINEMATICS (D-476, D-482, D-515): rodar lo que ya está hecho en 3D. Apagado de fábrica (`cinematics_shell`).

Sin ventana: `model` (el proyecto `.pfcinema`), `camera` (por dónde va la cámara y qué ve en cada instante), `ops` (todo cambio), `bring` (traer
enlazado de Render, Forms, Sculpt, Fashion o un archivo), `store` (en el disco) y `film` (el vídeo). La ventana: `view`, `stage` y `lanes`.
No repite nada: la escena, las luces, los objetivos y el dibujo son de `render3d`; las curvas, de `motion.moves`; los tiempos, de `video.model`."""
