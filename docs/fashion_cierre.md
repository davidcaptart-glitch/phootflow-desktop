# FASHION: repaso de cierre

Recorrido de punta a punta con la ventana real (`tests/test_fashion_recorrido.py`), todo inventado (club, nombre,
colores y diseño). Pasos:

1. Una camiseta nueva, con texto en el delantero, una forma en la espalda y rayas en una manga.
2. Un diseño de GRAPHICS enlazado como escudo, que luego se cambia en GRAPHICS.
3. Dos combinaciones de color.
4. Dorsal con nombre y número.
5. Pasar el diseño a una sudadera.
6. Una colección con las dos combinaciones y la sudadera.
7. Ficha técnica en PDF.
8. Enviar a DTF, y enviarlo otra vez.
9. GLB.
10. Deshacer y rehacer.
11. Cerrar y volver a abrir.

No se han tocado los cuerpos ni el maniquí.

## Lo que fallaba

Nada de lo recorrido falló:

- el escudo avisa al cambiar en GRAPHICS y «Actualizar» lo pone al día;
- reenviar a DTF no duplica el trabajo;
- el GLB trae una malla por pieza;
- deshacer y rehacer dejan el proyecto exactamente igual;
- al volver a abrir siguen las capas, las combinaciones, el dorsal, el enlace al diseño de GRAPHICS, la colección y la
  copia en la sudadera (con su origen).

## Lo que se ha puesto al día

- Guía de Academy «Una camiseta estampada»: añade **Exportar en 3D (GLB)…** y **Vídeo de la prenda girando…**, que no
  salían en ninguna guía.

## Lo que no se ha podido probar en la prueba automática

- Las fotos de producto necesitan OpenGL 3.3, y las pruebas corren sin pantalla (offscreen). La prueba lo dice y
  sigue.
- Se probaron aparte con la tarjeta gráfica de este equipo: salen frente, perfil y espalda sobre blanco, con el arte.
- El vídeo de la prenda girando, por lo mismo.

## Lo que falta (necesita lámina, sin programar)

- Una capa nueva hecha desde fuera de la ventana (recetas, otro módulo) queda en el (0, 0) de la pieza, que es el bajo,
  y sale cortada. Desde la ventana se coloca bien con «Posición de impresión». Habría que decidir dónde va por
  defecto (el centro del pecho, como hace la ventana) y cómo se dice.

## Lo que solo se sabrá con prendas reales

- Si las medidas de la ficha y las zonas de DTF cuadran con lo que mide el taller en una prenda impresa.
