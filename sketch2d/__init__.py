"""sketch2d — motor de croquis exacto común de VECTOR (capa técnica) y FORMS (D-191, D-197; documento 3D §6.10).

Sin Qt y sin dependencias. Todo en la unidad del croquis (mm por defecto) y en doble precisión; las tolerancias, con
nombre, en `tol`. Piezas:
- `model`: el documento («phootflow-sketch» 1) con entidades exactas (punto, línea, círculo, arco, elipse, B-spline),
  restricciones y cotas como datos (aún sin resolver) e ids estables.
- `geom`: cada entidad como curva exacta (punto y tangente en t, longitud, caja, punto más cercano).

VECTOR sigue pintando Bézier: la entidad exacta es el dato y la Bézier, su dibujo.
"""
