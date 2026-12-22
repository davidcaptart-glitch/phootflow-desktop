"""REFERENCIAS DE APOYO (sin Qt): imágenes de referencia de cada proyecto (decisiones R-1…R-6 de David).

- `model`  — el tablero de un proyecto (`<proyecto>/.phootflow/referencias/referencias.json`; sin carpeta propia,
  `%APPDATA%\\PhootFlow\\referencias\\`): fichas de imagen, nota o color con origen, marca «Solo referencia»,
  etiquetas, notas, color de etiqueta, paleta y sitio en el Tablero. Lo pegado o descargado se copia ahí; lo que ya
  está en el disco se enlaza. Índice de tableros en `%APPDATA%\\PhootFlow\\referencias\\tableros.json`.
- `fetch`  — descargar una imagen por URL: solo http(s), con límite de tamaño, solo imágenes reconocidas por su
  cabecera, nada que se ejecute.
- `palette` — paleta dominante (k-medias en Lab) y «Parecidas» (paleta + etiquetas de `library.content`).
- `library_adapter` — LIBRARY: tipo de activo «reference», relación «reference_of» y la entidad «Mis referencias».
"""
