# Lector y conversor CAD (D-517, D-519, D-521)

`cad_read/` (sin Qt). Abre piezas de SolidWorks y de Parasolid por su forma exacta y las guarda en STEP, IGES o STL.

- `sldprt` (contenedor; una forma grande va en trozos) → `xt` + `xt_schema` (Parasolid XT, según su manual de formato de 2006; binario
  y texto) → `brep` (pieza neutra en mm) → `seam` (costuras) → `solid` y `occt_solid` (construir y comprobar con OCCT en otro proceso).
- `registry`: la única lista de programas y formatos, con **leer** y **escribir** por separado. Escribir en formatos de otros
  programas no existe; todo pasa por `require`.
- `convert` / `convert_many`: entran SolidWorks, Parasolid, STEP e IGES; salen STEP, IGES y STL (`QUALITY`: tres precisiones; son
  triángulos). Escriben con `forms`, releen y comparan antes de entregar. Nunca pisan un archivo.
- `bridge`: el enganche con «Abrir» de FORMS. `look` contesta lo mismo que `forms.importer.look` con un STEP. Se puede cancelar.
- Una pieza vale si OCCT la da por válida y cerrada, con las mismas caras que el archivo y una holgura de 0,02 mm o menos.
- Los cruces y los redondeos de bola se guardan como B-spline con su error medido; lo demás es exacto.
- **El volumen que da OCCT no es de fiar** con contornos complicados: hasta un 0,5 %, y un 24 % en el diente de un engranaje. Planos,
  cilindros y paredes extruidas se calculan aquí por su borde (`_straight`); en lo demás decide una malla fina. Para saber si dos
  piezas son la misma se mide la distancia entre ellas, en los dos sentidos (`apart`), no el volumen.

Pruebas con archivos inventados: `tests/test_cad_read.py`, `test_cad_read_shapes.py`, `test_cad_convert.py` (`tests/xt_maker.py` los escribe).

## Comprobado con piezas de licencia libre (29/12/2026)

322 piezas de SolidWorks de dos proyectos de GitHub, solo en local; no están en el repositorio:
CherryMX (Josh Hinnebusch, MIT) y claude-ile-solidworks (CC BY 4.0).

- Se abren 317. Las otras 5 no traen ningún sólido.
- De las 315 que se pueden comparar con su STEP, 313 cuadran: se separan 0,01 mm como mucho. Las otras 2 guardan otra versión de la pieza.

También se usan los modelos de ensayo del NIST (National Institute of Standards and Technology, EE. UU.). El NIST no avala PhootFlow.

## Lo que no abre

Ensamblajes, archivos con el contenedor antiguo de SolidWorks, redondeos de radio variable y algún cruce de superficies. Se dice por qué.
