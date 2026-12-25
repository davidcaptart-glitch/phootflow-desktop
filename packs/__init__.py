"""Packs de diseños (D-405 B1, D-406): varias piezas con los mismos datos, en varias medidas, y un estilo aparte.

- `engine`  — el pack (sin Qt): piezas con **huecos con nombre** enlazados a un dato, marca de «a mano», tres medidas,
  qué cambia si cambia un dato (sin pisar lo retocado) y qué hacer si falta un dato o un nombre no cabe.
- `kinds`   — qué piezas tiene cada tipo de pack y qué huecos tiene cada pieza (como datos). El primero, «Jornada de
  partido».
- `match_data` — los datos de un partido de SPORTS, planos, para los huecos.
- `styles`  — el ESTILO como datos, separado de los huecos: biblioteca con guardar, duplicar, importar y exportar.
- `render`  — cada pieza en cada medida como diseño de GRAPHICS (las capas van en 0..1: valen en las tres
  medidas) y exportar todo. Estilos de fábrica: Grada y Crónica (`assets/packs/estilos`).
"""
