# EDITS: repaso de cierre

Recorrido de punta a punta con la ventana real (`tests/test_edits_recorrido.py`) sobre una foto inventada de 12 MP
(4000 × 3000, con grano) y 29 capas:

- corrector sobre una mancha;
- «Quitar con un clic» sobre un objeto;
- capa de retrato;
- 24 capas de ajuste, una con máscara;
- texto con formato y en arco;
- un objeto inteligente (imagen enlazada).

Después: deshacer y rehacer, cerrar y volver a abrir, exportar a tamaño completo como el botón de la ventana, y guardar
en PSD y volver a abrirlo. Ninguna foto real.

## Lo que fallaba y ya está arreglado

| Qué pasaba | Cómo repetirlo | Ahora |
|---|---|---|
| **Exportar con muchas capas de ajuste tardaba más de dos minutos** (126 s con 24 capas de curvas a 12 MP) | Añadir unas cuantas capas de ajuste y exportar | 17 s. Las curvas se aplican en float32 sin copias de más (la mitad de tiempo; como mucho 1 de 255 de diferencia, muy rara vez). Las curvas que no cambian nada ya no recorren la foto |

Diferencia entre exportar antes y ahora, medida con 24 capas de curvas que cambian la foto (y con 24 que no cambian
nada), sobre 2000 × 1500:

| | Curvas que cambian | Curvas rectas |
|---|---|---|
| Máximo por píxel en 8 bits | 1 nivel | 1 nivel |
| Máximo por píxel en 16 bits | 1 nivel | 1 nivel |
| Valores distintos en 8 bits | 160 de 9 millones | 156 de 9 millones |
| Máximo en coma flotante | 4·10⁻⁶ | 1,6·10⁻⁶ |

## Lo que se comprobó y ya iba bien

- Lo quitado con un clic ya no está en lo exportado: queda como el fondo de al lado.
- Al cerrar y volver a abrir están todas las capas:
  - el texto, con su formato y su arco;
  - la imagen, con su enlace al original.
- Deshacer y rehacer dejan el documento exactamente igual.
- El PSD de ida y vuelta trae 30 capas (las 29 y la imagen acoplada). Lo que pinta EDITS al reabrirlo se diferencia
  en 0,26 sobre 255 de la imagen que guarda el propio PSD.
- El original no se toca en ningún paso.
- Con 29 capas, editar y componer la vista tarda unos 2 s.

## Lo que falta o no se ha podido probar aquí

- Las pruebas usan un APPDATA aislado, sin los modelos descargados:
  - «Quitar con un clic» se probó con el relleno clásico, no con LaMa;
  - la capa de retrato, sobre una foto sin caras (comprueba que no rompe nada, no cómo retoca).
- Una sola máscara, rectangular. Las máscaras de IA (persona, partes de la cara) no entran en este recorrido.
- El PSD guarda textos, ajustes y retoques como imagen: en Photoshop no se pueden editar como tales (lo dice el
  aviso al guardar).
- Exportar sigue tardando unos segundos por capa de ajuste que sí cambia algo. Si se usan muchas, se nota.

## Lo que solo se sabrá con fotos reales

- Cómo quedan el retrato y «Quitar con un clic» con LaMa en fotos de David: pelo, piel, fondos con textura.
- El tiempo con una foto de 26 MP y las capas que de verdad se usan en una sesión.
