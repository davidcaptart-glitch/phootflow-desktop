# SCULPT v1: el motor

Prueba de concepto, sin ventana y fuera del carril (22/12/2026). Alcance decidido por David: D-190 (volumen por capas y
cuatro pinceles; esqueleto y animación, después), D-239 (la IA, segundo paso) y D-193 (gratis y completo). Todo en el
equipo. Diseño general en `PHOOTFLOW_3D_FORMS_SCULPT_RENDER.md` §4.2, §6.9, §7 y §9.2.

## 1. Antes de programar

**La malla.** Cada parte es una malla de triángulos en numpy: puntos en mm (Y arriba, frente a +Z), triángulos y, por
punto, su sitio en el dibujo (de ahí sale la UV). El frente y la espalda son dos «hojas» que nacen de la **misma** red
plana y se cosen por el contorno. Como cada hoja es una altura sobre esa red y la del frente va siempre por delante, una
parte recién hecha sale cerrada y no puede cortarse a sí misma. Los agujeros del dibujo son agujeros de la red.

**Lo que decide el usuario.** Un dibujo plano no dice cuánto sobresale una nariz. El programa **no lo adivina**: pone
valores de partida, siempre los mismos y a la vista (redondo, tan grueso como ancho), y cada parte tiene los suyos:
grosor, inflado, espalda, profundidad, orden, apoyo en lo de detrás, simetría y color. Cambiar una parte rehace esa parte
y las que se apoyan en ella; las demás no se tocan.

**El archivo.** `.pfsculpt` es un JSON con la receta de cada parte, su contorno en mm, el enlace al dibujo y las huellas;
al lado, `mallas/<sha256>.npz` y `tex/<sha256>.png`, una vez aunque se repitan. Va en el almacén común de los espacios
(`workspaces.project_store`): escritura de golpe, autoguardado aparte, versiones y papelera. Si está dañado o a ceros se
aparta, se abre lo último bueno y se dice. (El documento general lo llamaba `.pfmesh`.)

**Qué se reutiliza.**

| De | Qué |
|---|---|
| `render3d` | Escena, materiales, GLB en los dos sentidos, visor, rayo (`pick`), imagen fuera de pantalla, `edges.is_closed`, tangentes |
| `render3d.model_import` | Leer OBJ con sus materiales. **No lee STL ni PLY**: solo GLB y OBJ |
| `forms.export` | Escribir y leer STL (sin el motor de FORMS) |
| `vector_*` | Leer el dibujo, contornos del texto y del trazo, y el pintor, para la textura |

**Dependencias.** Ninguna nueva para la v1: numpy y OpenCV, que ya están. `scipy` está instalado en este PC pero **no**
en `requirements.txt`: no se usa. Faltarían, y se pregunta antes: `manifold3d` (Apache-2.0) para unir las partes en un
solo cuerpo, que es lo que pide una impresora 3D; `xatlas` (MIT) para UV de una malla traída de fuera.

## 2. Volumen por capas

`sculpt/outline.py`, `net.py`, `volume.py`, `mesh.py`, `source.py` y `doc.py`. Pruebas en `tests/test_sculpt_volume.py` y
`tests/test_sculpt_doc.py`.

- Cada capa visible es una parte. Una capa recortada sobre otra es pintura de la de debajo. Los trazos cuentan como forma.
- **Inflado.** No sale de la distancia al borde, que deja crestas, sino de una membrana sujeta por el contorno: un círculo da
  una esfera (volumen a menos del 1 %). Con inflado 0, placa con el canto apenas redondeado: una pared del todo vertical
  saldría con triángulos que no se pueden esculpir.
- **Apoyo.** En su plano, posada entera en la parte de detrás o curvada sobre ella. Lo dibujado encima de otra capa nace
  curvado sobre ella; lo demás, en el plano 0. Es una regla de partida, no una lectura del dibujo.
- **Simetría.** Se dibuja un brazo y salen los dos; si la forma cruza el eje, queda una sola pieza.
- **Color y dibujo.** Un solo color = material liso. Con más, la capa pintada es la textura, vista de frente; la espalda va
  con el color que más hay (o con el dibujo, si se pide): si no, saldría la cara en la nuca.
- **Lo que cambia y lo que no.** Grosor, inflado o espalda rehacen esa parte y recolocan lo que se apoya en ella. Color y
  profundidad no rehacen nada. Lo esculpido se vuelve a poner sobre la forma nueva y se avisa.
- **Si cambia el dibujo**, nada se actualiza solo. El color pasa si nadie lo cambió aquí; un contorno nuevo rehace la parte
  salvo que esté esculpida: se conserva o se añade otra al lado.

Límites: lo más fino que el detalle lo afina solo hasta ocho veces; si aun así no cabe, lo dice (`lost`). Las partes son
piezas sueltas que se meten unas en otras: para una sola piel hace falta `manifold3d`.
