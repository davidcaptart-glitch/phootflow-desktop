"""Impresión 3D: la parte interna, sin ventanas (D-352). Plan en docs/impresion3d_studio_arquitectura.md.

    piece     traer una pieza (FORMS, SCULPT o archivo) y ponerla en su sitio
    check     avisos antes de imprimir, y arreglar la malla
    layers    la pieza capa a capa: islas, ventosas y huecos cerrados
    hollow    vaciar dejando una pared, con refuerzo por dentro y agujeros de salida (`drill`)
    orient    tres posturas para imprimirla, cada una con su razón
    plate     repartir piezas y copias en bandejas o cubas: una propuesta
    tower     aprovechar la altura: unas sobre otras, en el hueco de otra y en torres. También propuestas
    clash     si se pisan, van muy juntas o no se podrían separar, por su forma
    cards     las fichas de impresora y de material del usuario
    estimate  material, tiempo de resina y coste: calculados, nunca medidos

Una pieza es (puntos, triángulos) en mm, **de pie sobre Z**, con la cama en z = 0. Nada de aquí habla con una impresora, escribe órdenes
para ella ni cambia el original. Lo que no se sabe (una medida, un precio, un límite) no se supone: se dice.
"""
