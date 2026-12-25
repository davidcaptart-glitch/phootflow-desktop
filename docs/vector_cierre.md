# VECTOR: repaso de cierre

Recorrido con la ventana real y el ratón: un logo (texto deformado y anillos entrelazados), una ilustración con pintura, una pieza
técnica en DXF y un dibujo grande. Guardar, reabrir, SVG, PDF y EPS en cada uno. Todo con dibujos sintéticos.

## Lo nuevo

| Qué | Dónde | Se puede cambiar después |
|---|---|---|
| Cuadrícula isométrica con imán | Ver › Cuadrícula isométrica y Opciones de la cuadrícula… | Sí |
| Patrón sin costura como relleno | Objeto › Patrón; los patrones, en Muestras | El motivo: cambian todos sus rellenos |
| Deformar letras y dibujos: 12 formas, malla o la forma de encima | Objeto › Deformar | El texto, el color, la curva y los puntos |
| Entrelazar trazos | Objeto › Entrelazar | Se pincha un cruce para cambiar quién pasa por encima; los dibujos se siguen moviendo |

Todo tiene su acción en Ctrl+K, se deshace, se guarda y sale en SVG, PDF y EPS como dibujo vectorial.

## Lo que fallaba y ya está arreglado

| Qué pasaba | Cómo repetirlo | Ahora |
|---|---|---|
| **El SVG perdía sin avisar las máscaras, los recortes a la capa de abajo y los modos de fusión** | Pintar sobre una forma, «Recortar a la de abajo» y exportar en SVG | Salen, y al reabrir el SVG en VECTOR se siguen pudiendo cambiar |
| **Con miles de objetos, elegirlo todo o cambiar el color tardaba minutos** | 1000 objetos y Ctrl+A: 52 s | Con 3000 objetos: 3 s elegirlo todo y 5 s cambiar el color, con el ordenador cargado |
| Arrastrar un objeto repintaba el dibujo entero en cada paso | Un dibujo de 1000 objetos | Desde 400 objetos solo se repinta lo que se mueve |
| Deshacer lo cambiado en dos copias de un símbolo dejaba una sin volver | Cambiar una copia, luego otra, y Ctrl+Z dos veces | Vuelven todas |
| En una pantalla de 1366, las opciones del pincel y del texto se montaban unas sobre otras | Elegir Pincel o Texto | Conservan su tamaño; «›» o la rueda enseñan el resto |

También se comprobó, y ya iba bien: deshacer todo y rehacer todo da el mismo dibujo; reabrir es igual píxel a píxel; la pieza técnica
va a DXF y vuelve con las mismas medidas.

## Lo que falta

- **Patrón**: solo como relleno, no como trazo.
- **Deformar**: no deforma fotos ni pintura (eso es de EDITS). Los degradados siguen la caja del dibujo, no la curva.
- **Entrelazar**: la separación es del color del papel, no transparente. Un trazo de grosor variable, discontinuo o de pincel no se
  entrelaza consigo mismo (con otros, sí). Mientras se arrastra un trazo se ven los cruces sin hacer; se rehacen al soltar.
- **SVG de otros programas**: sus máscaras y recortes siguen sin leerse.
- **Modos de fusión en SVG**: dependen del programa que lo abra; los navegadores los muestran.
- Con 5000 objetos o más, elegirlo todo y abrir un dibujo todavía tarda varios segundos.

## Lo que solo se sabrá fuera de aquí

- Cómo abren Illustrator, Affinity e Inkscape estos SVG, sobre todo las máscaras y los patrones.
- Si el taller de corte acepta el DXF (R12, en milímetros) y corta a la medida.
- La pintura y el pincel con una tableta de verdad.

## Cómo repetirlo

`python -m unittest tests.test_vector_recorrido` (unos 15 s).
