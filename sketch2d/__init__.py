"""sketch2d — motor de croquis exacto común de VECTOR (capa técnica) y FORMS (D-191, D-197; documento 3D §6.10).

Sin Qt y sin dependencias. Todo en la unidad del croquis (mm por defecto) y en doble precisión; las tolerancias, con
nombre, en `tol`. Piezas:
- `model`: el documento («phootflow-sketch» 1) con entidades exactas (punto, línea, círculo, arco, elipse, B-spline),
  restricciones y cotas como datos (aún sin resolver) e ids estables.
- `geom`: cada entidad como curva exacta (punto y tangente en t, longitud, caja, punto más cercano).
- `intersect` y `snap`: cruces exactos y enganches; `edit`: recortar, alargar, empalmar y partir.
- `profile`: lazos y regiones para extruir, con sus incidencias.
- `vector_bridge`: ida y vuelta con los nodos de VECTOR; `dxf`: leer y escribir DXF.

VECTOR sigue pintando Bézier: la entidad exacta es el dato y la Bézier, su dibujo.

**Antes de usar un croquis, quien lo importa, extruye o exporta llama a `model.problems(sk)`** (y `model.issues`
para lo que se puede enseñar en el dibujo). El croquis guarda tal cual lo que se le da: un arco cuyo fin no está a su
radio (manda el centro y el inicio), referencias rotas o valores no válidos solo se avisan ahí; nada se corrige solo.
`profile.profiles` ya no cierra lazos con esos arcos y `dxf.write` copia los problemas en su informe, pero lo demás
(FORMS al extruir, quien importe un croquis de fuera) tiene que preguntarlo y decirlo antes de seguir.
"""
