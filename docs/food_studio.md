# FOOD STUDIO (Comida)

Espacio de fotos de platos para la carta, las redes y la web. Lámina aprobada **D-360** «Comida», seis pantallas.
Irá con PF-PHO y con Completo (PF-ALL), pero **no está dado de alta**: está «en desarrollo», con el derecho reservado
`workspace.food.access` (solo entra quien tiene los siete entornos, `registry.reserved`).

## Reglas (D-360)

- **Nunca se añade comida.** Limpiar solo rellena migas y manchas del plato y la mesa, fuera de la comida; la textura
  realza lo que ya hay; el color se corrige tomando el plato como gris.
- Lo que está pegado a la comida (puede ser una semilla del pan) **se deja**: lo quitas tú.
- Un fondo que no es el tuyo («Claro», «Pizarra», «Crema» o una foto tuya) es un **montaje**: lo dice la ventana y queda
  apuntado en el archivo (EXIF y XMP en los JPG, descripción en el TIFF). «El tuyo» y «Oscuro y borroso» no lo son.
- El original nunca cambia: las fotos van por referencia y el resultado se calcula.
- Lo que acierta todo esto solo se comprobará con **fotos reales**. Las pruebas usan un plato sintético
  (`tests/food_synth.py`).

## Piezas

Sin motores nuevos: se juntan los que ya hay.

| Archivo | Qué hace | Reutiliza |
|---|---|---|
| `food/model.py` | Proyecto `.pffood` (una carta o sesión), fotos por referencia, `plan` de cada foto, niveles, fondos, «qué se ha hecho», «hacer lo mismo en las otras» | — |
| `food/store.py` | Almacén en `%APPDATA%\PhootFlow\comida` | `workspaces.project_store` |
| `food/enhance.py` | Medir (luz, dominante, giro, nitidez, tamaño), separar plato y comida, encontrar migas y manchas, proponer y hacer | `product.cutout` (el plato), `bokeh` (oscuro y borroso), `backdrops` (fondos y sombra), `engine.rotate`/`detect_tilt`/`sharpness`, `cv2.inpaint` (como el corrector de Edits) |
| `food/crops.py` | Un recorte para cada sitio: carta 1:1 (300 ppp), redes 4:5, historia 9:16, web 16:9; si el plato no cabe, lo dice; cm de impresión | — |
| `food/deliver.py` | Los cuatro archivos y las plantillas de GRAPHICS | `workspaces.photo_delivery._write` (JPG sin datos), `realestate.handover.put_notice` (aviso del montaje), `graphics_engine` |
| `food/menu.py` | La carta completa: platos, lista de Excel o CSV, documento de FLOW (A4 o A5), ponerla al día sin pisar lo hecho a mano y PDF | `flow_model`, `flow_text`, `flow_store`, `flow_merge.read_table`, `production` |
| `food/menu_view.py` | «La carta» en el Panel | tabla y ficha de `celebration.view` |
| `food/view.py` | La ventana | `workspaces.view_kit`, `flow_history` |
| `food/workspace.py` | Registro en desarrollo | `workspaces.registry` |

## La ventana (lámina D-360)

1. **De una foto normal…** (Mejorar): antes y después con una línea que se arrastra; a la derecha, lo que propongo con lo
   que he visto («6 migas y una mancha», «Estaba oscura», «Tenía un tono verdoso», «Solo en la comida»…), una casilla
   y su regulador. **Quitar todo**, **Me gusta**.
2. **¿Cuánto?**: Suave, Recomendado o Fuerte, con el aviso de que «Fuerte» puede engañar a quien pide; «Si la foto no
   da para más»: movida (con **Consejos**) o pequeña para imprimir.
3. **Limpiar el plato**: lo encontrado en círculos; tocar uno lo deja, tocar la foto añade otro; «Así queda»,
   recuento y los avisos.
4. **Fondo**: El tuyo, Oscuro y borroso, Claro, Pizarra, Crema o **Poner una foto mía…**; sombra, luz del fondo y
   borroso; **Repasar con pincel** abre la foto en EDITS.
5. **Un recorte para cada sitio** (Entrega): **Mover el recorte**, **Más cerca**, **Dejar sitio para texto**; avisos
   de lo que se corta (**Ver opciones**: centrar en la comida o alejar) y de hasta cuántos cm se imprime la carta.
6. **Entrega**: cómo queda en la carta y en una historia; **Guardar todo** (a `<carpeta de la foto>/Comida/<carta>/`,
   nunca pisa lo que no es suyo, nunca amplía), **Abrir en GRAPHICS** (página de carta A5 e historia con la foto y
   huecos: nombre, precio y alérgenos los escribes tú) y **Hacer lo mismo en las otras N** (quedan «por revisar»).

## La carta completa

`doc["dishes"]` = los platos (sección, nombre, lo que lleva, precio, alérgenos, foto, si sale); `doc["menu"]` = el documento de
FLOW y la huella de los datos con los que se montó (`M.state`: none, current, outdated, missing). `M.update` rehace la carta
entera si nadie la tocó en FLOW (huella de sus páginas); si la tocaste, solo cambia los textos y fotos que siguen como salieron
(`el["food"]["was"]`) y dice lo que queda por mirar; antes guarda una versión. Los alérgenos salen como los escribes: nunca se
rellenan. Al ponerla al día se abre siempre en FLOW, para que la vista no pise lo nuevo con lo que tenía abierto.

Medir y guardar van en segundo plano (`_bg`) y acaban aunque cambies de foto. `FM.saved_state` = none, current, changed o
gone; deshacer o volver a una versión nunca olvida lo guardado ni la carta montada (`_replace`). `FM.relink` = «Decir dónde
están…».

## Pendiente

- Probarlo con fotos reales de platos (las dará David si quiere): umbrales de luz, nitidez (`SHARP_MIN` está medido
  con el plato sintético) y la separación plato/comida.
- «Añadir tamaño» se ve, pero aún no se pulsa.
- El recorte del plato usa IS-Net si está descargado; sin él, el quitar fondo clásico de Graphics.

Pruebas: `tests/test_food.py` (motor), `tests/test_food_menu.py` (la carta), `tests/test_food_view.py` (ventana y registro) y
`tests/test_food_recorrido.py` (el recorrido entero). Repaso de cierre: `docs/food_cierre.md`.
