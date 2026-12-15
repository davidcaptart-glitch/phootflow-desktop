"""DRAWING & ILLUSTRATION ENGINE: motor de dibujo y pintura compartido (sin Qt).

Diseño en `docs/illustration_studio_arquitectura.md`. Fase 1a: entrada de lápiz independiente de la marca
(`input`), puntas (`tips`), reparto de toques a lo largo del trazo (`dabs`), superficie por teselas (`raster`) y el
trazo que pinta en ella con deshacer por teselas (`paint`). `tools/bench_draw.py` mide su velocidad.
"""
