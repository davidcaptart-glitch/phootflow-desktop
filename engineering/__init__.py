"""ENGINEERING (D-542): lo que se calcula de un diseño 3D. Orientativo: nada de lo que sale de aquí es un certificado. Apagado de fábrica (`cinematics_shell`).

Mechanics, sin ventana: `mech` (uniones, topes y engranes de FORMS, y dónde queda cada pieza), `clash` (qué se toca al moverse) y `mech_tools` (uniones,
límites, recorrido y distancias). Es **el único motor de mecanismos**: CINEMATICS mueve los suyos con él. La ventana: `mech_view`, `view` y `space`.
El proyecto es el mismo `.pfcinema` de CINEMATICS (`cinematics.home` dice en cuál de los dos espacios se abre): pasar de uno a otro no convierte ni pierde nada."""
