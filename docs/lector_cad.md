# Lector y conversor CAD (D-517, D-519)

`cad_read/` (sin Qt; aún sin enganchar a FORMS). Abre piezas de SolidWorks por su forma exacta y las guarda en STEP o IGES.

- `sldprt` (contenedor) → `xt` + `xt_schema` (Parasolid XT, según su manual de formato de 2006) → `brep` (pieza neutra en mm) → `seam`
  (costuras) → `solid` y `occt_solid` (construir y comprobar con OCCT en un proceso aparte).
- `registry`: la única lista de programas, con **leer** y **escribir** por separado. Escribir en formatos de otros programas no existe;
  todo pasa por `require`.
- `convert` / `convert_many`: escriben con `forms.out`, releen y comparan antes de entregar. Nunca pisan un archivo.
- Una pieza vale si OCCT la da por válida y cerrada, con las mismas caras que el archivo y una holgura de 0,01 mm o menos.
- Los cruces y los redondeos de bola se guardan como B-spline con su error medido; lo demás es exacto.
- El volumen se mide sin pedir precisión a OCCT: el modo que la pide se desvía 2e-5 en superficies de giro.

Pruebas con archivos inventados: `tests/test_cad_read.py`, `test_cad_read_shapes.py`, `test_cad_convert.py` (`tests/xt_maker.py` los escribe).

La comprobación con piezas de verdad se hizo con los modelos de ensayo que publica el NIST (National Institute of Standards and
Technology, EE. UU.), solo en local; no están en el repositorio. El NIST no avala PhootFlow. Solo se ha probado SolidWorks 2018.
