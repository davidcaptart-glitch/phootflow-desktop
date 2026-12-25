# FLOW: cierre (D-432)

Estado a 25 de diciembre de 2026. Lo que FLOW hace está en `docs/flow.md` (secciones 1–16). Aquí va lo que se
comprobó en el recorrido de cierre, lo que se arregló y lo que **solo se sabrá con trabajo real**.

## Recorrido hecho con la ventana real

`tests/test_flow_recorrido.py` (FlowView de verdad, fotos sintéticas, Drive simulado) y, a mano con fotos de
3000×2000 px, el mismo recorrido más grande. Los cuatro trabajos:

| Trabajo | Qué se recorre | Resultado |
|---|---|---|
| Álbum de laboratorio, 40 páginas | perfil del laboratorio con su álbum y precios, «Álbum de laboratorio», STORY con 60 fotos, cubierta con lomo, deshacer/rehacer, revisión previa, PDF, presupuesto, cerrar y reabrir, compartir una revisión | 40 páginas llenas salvo 5 (sin añadir), PDF de 41 páginas, presupuesto con los precios puestos |
| Catálogo con CSV | plantilla con `{{Campo}}` y marco de foto con campo, combinar 48 filas a 2×3, PDF | 8 páginas, sin avisos |
| Revista | artículo largo en marcos enlazados, 3 notas al pie, deshacer, cerrar y reabrir | 8 páginas sin desbordar, notas en su sitio y ninguna huérfana tras reabrir |
| Lona 300×100 | producto a 1:10, foto, dobladillo y ojales, revisión previa, PDF | la revisión previa avisa de la foto a 17 ppp (correcto) |

Tiempos del recorrido grande (este PC, 60 fotos de 3000×2000):

| Paso | Antes | Ahora |
|---|---|---|
| Deshacer o rehacer en el álbum de 40 páginas | 0,8 s por paso | 0,01–0,06 s |
| STORY con 60 fotos | 2,4 s | 2,0 s |
| PDF de imprenta del álbum (41 páginas) | 13–17 s | 7–14 s |
| Compartir: preparar y subir 41 vistas (Drive simulado) | 24–30 s | 8 s |
| PDF del catálogo (8 páginas, 48 fotos) | 12 s | 8–10 s |

## Arreglado en el recorrido

- **STORY no usaba las páginas en blanco del álbum**: añadía páginas detrás y dejaba las 39 en blanco. Ahora las
  usa antes de añadir (`reuse_blank`) y «Repartir en las páginas en blanco» (densidad `fit`, preseleccionada si hay
  dos o más) elige cuántas fotos por página para llenarlas sin añadir más.
- **Con todas las fotos igual de buenas, cada una iba sola en su página** (el corte de las destacadas cogía todas
  las que empataban). Ahora solo hasta la cuenta pedida.
- **Deshacer volvía a pintar las miniaturas de todas las páginas** y a abrir sus fotos. Ahora solo la que cambió.
- Colores de la interfaz escritos a mano en `flow.py` → `theme.py`.

## Queda lento y no es de FLOW

- El PDF con muchas fotos grandes gasta la mayor parte en `graphics_engine.load_rgb`: reducir cada foto con
  LANCZOS (≈ 0,1 s por foto de 6 MP) y pintarla. Es de GRAPHICS; FLOW lo reutiliza. Con fotos de 24–26 MP será
  más. Si molesta, lo mejor es que GRAPHICS reduzca primero con `draft` + un reductor más barato hasta el doble del
  tamaño final.
- Preparar las vistas al compartir va en el hilo de la ventana, con su diálogo de progreso (≈ 0,2 s por página).
  Con 200 páginas son unos 40 s de ventana ocupada; pasarlo a un hilo sería lo siguiente si se nota.

## Solo se sabrá con trabajo real

1. **Laboratorio de verdad.** Los perfiles, álbumes, extras y precios los rellena el usuario: no hay datos de
   ningún laboratorio. Falta comprobar con el PDF que pida uno real (medida con o sin sangrado, lomo, si quiere
   las dobles páginas separadas o juntas, perfil ICC) y con su tarifa real (si el presupuesto cuadra con lo que
   cobra: tramos de páginas, descuentos, envío, impuesto).
2. **Presupuestos en línea** (Annex B): pedir el precio al servicio del laboratorio. Necesita que cada laboratorio
   tenga uno; no se ha hecho nada.
3. **Drive con cuenta real (FLW-12).** Compartir y leer comentarios solo se ha probado con el Drive simulado:
   permisos, cuotas, límites de subida, lo que tarda con 200 vistas y los comentarios de un cliente real.
4. **STORY con sesiones reales**: el reparto en las páginas en blanco se probó con fotos sintéticas. Con fotos de
   verdad (verticales y horizontales mezcladas, destacadas de Events, capítulos por la hora) pueden quedar más
   páginas en blanco o más fotos recortadas. Ver cuántas quedan en blanco en un álbum de boda real.
5. **IDML de InDesign y Affinity**: el lector pasa sus pruebas con archivos hechos por nosotros; ningún IDML real
   (`interchange/idml_read.py` lo dice en `NOT_TESTED`). Guardar IDML y el resto de formatos ajenos van más
   adelante (D-432).
6. **Tiempos con fotos de cámara** (24–26 MP, RAW revelados): el recorrido se midió con fotos de 6 MP.
7. **Imprenta**: un PDF de lona o de álbum impreso de verdad, para ver el sangrado, las marcas y el color.

## Pantallas que harían falta (apuntadas, no hechas)

- Ninguna nueva para lo de D-432: perfiles de laboratorio y presupuesto usan la ventana de perfiles y un diálogo.
  Si el presupuesto se convierte en documento para el cliente (con su logo, varias opciones, aceptar), eso sí sería
  una pantalla nueva.
