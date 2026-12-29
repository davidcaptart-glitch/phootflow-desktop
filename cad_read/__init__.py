"""Lector propio de archivos CAD de otros programas (D-517). Sin Qt, sin librerías nuevas y sin red.

Prueba de viabilidad con SolidWorks, aún sin enganchar a FORMS:

- `sldprt` saca de un `.sldprt` los flujos con la forma de la pieza (Parasolid XT);
- `xt` lee el flujo: cabecera, esquema incrustado y nodos (formato publicado: «Parasolid XT Format Reference»);
- `brep` pasa los nodos a una pieza neutra (caras, contornos, aristas, vértices y su geometría, en mm);
- `solid` la construye y la comprueba con OCCT, en un proceso aparte (`occt_solid`).

Límites (D-517): solo se leen archivos, nunca se escriben formatos ajenos; no se salta ningún cifrado ni contraseña; el
archivo no es de fiar, así que todo lleva tope; y una pieza que no cuadra se dice, nunca se da por buena.
"""
