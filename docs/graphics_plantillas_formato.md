# Plantillas de GRAPHICS: el formato (D-433, D-434/D-435)

Motor: `graphics_mytemplates.py` (sin Qt). Ventanas: `graphics_mytemplates_ui.py`. Versiones: `graphics_versions.py`.
Pruebas que lo fijan: `tests/test_graphics_mytemplates.py` (clase `TestCatalog` = el catálogo).

## Dónde viven

| Qué | Dónde | Se puede cambiar |
|---|---|---|
| Las del catálogo | `assets/graphics/plantillas/` (`GT.CATALOG_DIRS`): `*.pftemplate` sueltas o archivos de datos `*.json` | No: «Copiar a mis plantillas» o «Cambiar la plantilla» hacen una copia |
| Las tuyas | `%APPDATA%\PhootFlow\diseños\plantillas_propias\<id>.pftemplate` | Sí |
| Miniaturas | Las que trae la entrada (`thumb`) o se pintan al verse y se guardan en `plantillas_propias\.miniaturas\` | — |

Una tuya con el mismo `id` que una del catálogo manda (ahí se apunta cuántas veces se usó y qué se hizo con ella).

## Una plantilla (`.pftemplate`, JSON)

```json
{"format": "phootflow-graphics-template", "version": 1,
 "id": "club-jornada-001", "name": "Jornada de liga", "folder": "", "trade": "Clubes deportivos",
 "tags": ["jornada", "fútbol", "partido"], "rev": 1,
 "design": { "...un diseño de GRAPHICS, con sus páginas y, si las tiene, sus versiones..." },
 "fields": [{"key": "title", "label": "Título", "hint": "Hasta 2 líneas; si no cabe, baja la letra",
             "ids": ["<id del elemento>"], "locked": false}],
 "palette": ["#5B2A86", "#FF7A1A", "#05070F"], "club_colors": true,
 "examples": {"photo": "ejemplos/alero.png"}}
```

- **design**: un diseño normal de GRAPHICS (`graphics_engine`). Los textos de dentro son el ejemplo que se ve: cámbialos
  por textos inventados, nunca por nombres reales. Las fotos no van dentro: el elemento `image` sin `path` y con
  `"slot": "photo"` (o `"logo"`) es el hueco; en las miniaturas se ve con su nombre, en lo exportado no sale.
- **Versiones**: `design["versions"]` = lista de `{id, name, w, h, place: {id del elemento: {x, y, w, h, rot, size…}},
  own: {id: {text, runs}}}`. Solo el sitio y el tamaño (`graphics_versions.GEO_KEYS`); lo demás es común a todas.
  Lo más fácil: hacer la principal y crear las versiones con `GV.add(d, "Historia", 1080, 1920,
  placer=graphics_relayout.placer("auto"))` (sin la ventana), que comprueba que nada más cambie (D-426).
- **Papeles**: `graphics_relayout.roles` los deduce (fondo, persona, título, textos de abajo, logo, etiqueta,
  patrocinador, suelto). Para no dejarlo a la suerte, pon `"role"` en el elemento (`bg`, `person`, `title`, `info`,
  `logo`, `badge`, `sponsor`, `free`); `graphics_relayout.doubts(d)` dice cuáles siguen siendo dudosos.
- **fields**: lo que puede cambiar quien la use (`GT.FIELDS`: `title`, `info`, `photo`, `colors`, `sponsor`, `crest`,
  `style`), con los ids de sus elementos y si está bloqueado. Si no se dan, se deducen de los papeles
  (`GT.fields_of`).
- **palette**: los colores de la plantilla, del más usado al menos. Al usarla, «Colores» sustituye cada uno por el de
  la misma posición de la paleta elegida (la de la marca o la del club), en relleno, texto, trazo y degradados.
- **examples**: valores de ejemplo para la vista al usarla (`photo`, `sponsor`, `colors`); rutas relativas al
  archivo de datos.
- **trade** y **tags**: la categoría por oficio del catálogo y las palabras del buscador (sin tildes ni mayúsculas;
  también busca en el nombre).

## Registrar muchas desde un archivo de datos

Un `*.json` en `assets/graphics/plantillas/`:

```json
{"format": "phootflow-graphics-template-catalog", "version": 1, "trade": "Bodas",
 "templates": [
   {"id": "boda-invitacion-001", "name": "Invitación clásica", "design_file": "disenos/boda-001.json",
    "tags": ["invitación", "boda"], "locked": ["style"], "thumb": "miniaturas/boda-001.png",
    "palette": ["#F4EDE4", "#7A5C3E"], "examples": {"photo": "ejemplos/pareja.png"}},
   {"id": "boda-gracias-001", "name": "Gracias", "design": { "...el diseño aquí mismo..." }}
 ]}
```

- `id` es obligatorio y estable (letras, números, `-`, `_`): si cambia, es otra plantilla.
- `design_file` (relativo al archivo de datos) o `design` (dentro). `fields` es opcional; `locked` = las claves que
  van bloqueadas (si falta, se bloquean escudo y estilo, como al guardar una).
- `use` y `use_name` (para qué es: «Partido: previa o cartel»; sale en el filtro por uso y en el buscador), `space`,
  `notice` (un aviso para quien la use, p. ej. la factura) y `origin` = {proyecto, licencia…} son opcionales.
- `examples` admite también `photo2`, `photo3`, `crest` y `photos` = lista, una por hueco. Al crear, las que se dejan
  puestas se copian a `diseños/ejemplos/`: la carpeta del programa cambia al actualizar.
- `trade` del archivo vale para todas; cada entrada puede poner el suyo. `thumb` (opcional) = la miniatura hecha
  antes; si no, se pinta al verse.
- Una entrada mal escrita se salta; las demás se cargan. Se leen una vez por fecha del archivo.
- Comprobar: `python -c "import graphics_mytemplates as GT; print(len(GT.catalog()), GT.trades())"`.

## Con muchas (medido con 1.100 inventadas, 8 oficios)

Primera lectura del catálogo 1,4 s (una vez por fecha del archivo; después 0,001 s) · abrir «Mis plantillas» 0,4 s ·
buscar 0,02 s · cambiar de oficio 0,3 s · desplazarse pintando las miniaturas que aparecen: mediana 0,14 s, peor
0,24 s (solo se pintan las que se ven, de seis en seis, y se guardan en `.miniaturas`). Al teclear en el buscador
se espera a que pares (150 ms). Con miniaturas hechas antes (`thumb` en la entrada) no se pinta nada.

## Lo que pasa al usarla y al cambiarla

- `GT.fill` admite, además de `title`, `info` y `photo`, `texts` {id: texto}, `photos` {id: ruta o ""} y `qr` (enlace; se
  vuelve a dibujar). La ficha enseña cada texto con el nombre de su elemento. En cada medida la letra baja lo justo.
- Una del catálogo ya usada sigue en su oficio (con sus usos contados), no pasa a ser tuya.

- «Nuevo desde…» (`GT.fill`) crea un diseño aparte con `d["from_template"] = {id, rev, free, values}`; la plantilla
  no cambia.
- Cambiar una plantilla sube `rev` y nunca toca lo hecho; «Has cambiado la plantilla» pone al día solo lo que se elige
  (los exportados salen sin marcar y se pueden elegir; los que van por su cuenta, no). Se deshace de una vez.
- «Exportar plantilla» quita fotos, logos, lo hecho con ella y los textos de los campos.
