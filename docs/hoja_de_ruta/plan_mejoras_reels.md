# Plan de mejoras desde los estudios de reels (D-405)

Validado por David punto a punto el 25/12/2026. Sale de 568 fichas de reels. Lo que «hay» y «falta» se buscó en el código por
lectura: **antes de programar cada punto se confirma** y, si cambia lo que se ve, primero va su lámina.
Norma común: el programa propone, el usuario confirma con un clic y lo corrige a mano si quiere.

## Tandas

| Tanda | Puntos | Depende de |
|---|---|---|
| **1. Se ve enseguida** | C1 persona que sale del marco · C2 texto detrás de la persona · C3 copiar el estilo de un elemento · C4 guardar como plantilla · B1 packs · B8 datos del partido · C5 adelanto | Láminas |
| **2. Foto** | B4 igualar la piel · B5 fundir según luces y sombras · C9 cristal ondulado y reflejo en el agua · C8 diseño sobre pared u objeto · B13 segunda copia de las tarjetas · mejoras de A1–A4, A6 y A7 | — |
| **3. Dibujo y vídeo** | C6 palabra dentro de una silueta · C7 estampado sin costura · C17 rejilla isométrica y fundir formas · C18 entrelazar · B2 vídeo con música · B3 carrusel continuo · mejoras de A8, A10 y A11 | B2: prueba de H.264, su licencia y una subida real |
| **4. Espacios** | B6 día a atardecer · B7 carta del restaurante · B9 medidas sobre el plano · B10 orden del grabado · B11 revisión DTF · B12 estado de la entrega · B14 viñetas · C10 líneas de pelado · C11 plantilla de colocación · C12 foto en la pared · mejoras de A13, A14, A18, A19 y A21 | — |
| **5. Grandes** | C13 cámara conectada · C14 ampliar el fondo · B15 ruido con IA · C15 doblar un dibujo · C16 animación · C19 presupuesto en línea · C20 clips y subtítulos · C21 interiorismo | C13: prueba con la α6700. C14 y B15: elegir modelo, licencia y descarga, con el sí de David. C19: sin cobro ni firma legal; servidor |

## «Ya está, pero quiero mejorarlo»

David no dejó notas: esto es la propuesta que sale de las fichas, y se concreta con él antes de hacerla.

| Punto | Propuesta |
|---|---|
| A1 EVENTS, elegir fotos | Pasadas rápidas, ráfagas agrupadas con la mejor delante y filtro por ojos enfocados |
| A2 EVENTS, sesión entera | Juntar varias cámaras y fotógrafos por la hora, y ver cuánto queda por decidir |
| A3 STUDIO, máscaras | Recetas de máscara de un clic: cielo solo por arriba, sujeto más luz, piel |
| A4 STUDIO, revelado | Apilado de enfoque y recetas de exportación por destino (redes, copia, web) |
| A6 EDITS, retoque | Ropa sin arrugas con su textura, barba, y vista de control al aclarar y oscurecer |
| A7 EDITS, quitar | Limpiar el fondo de estudio y el equipo que asoma; sombras y reflejos |
| A8 GRAPHICS, texto | Sombra larga, tinta corrida, puntos de imprenta y periódico, en un clic |
| A10 VECTOR | Limpiar nodos de un logo calcado, guías para monogramas y pincel hecho con un objeto |
| A11 FLOW | Medidas de álbum de tu laboratorio, rejilla que se ajusta sola y tríptico |
| A13 FASHION | Equipaciones por piezas y presentación de la colección |
| A14 DTF | Ajustes de punto por color de prenda y vista previa sobre la tela |
| A18 REAL ESTATE | Quitar sombras y reflejos, luces mezcladas y casa entera desde una foto base |
| A19 PRODUCT | Blanco sobre blanco, prenda sin maniquí, zapato que flota y etiqueta en lata o tarro |
| A21 ILUSTRACIÓN | Relleno que llega bajo la línea, color desde grises, hoja de expresiones y giro del personaje |

## Se quedan como están

A5, A9, A12, A15, A16, A17, A20 y A22: se usan tal cual, con guía en Academy donde cueste encontrarlos.

## No se hace

D1, D2, D3, D4, D5, D6, D7, D9, D10 y D11. **D8** (apilar fotos de estrellas), más tarde.

**D12, sí:** estudiar qué partes del oficio (luces, flash, colocar vinilo, planchar, dibujar) pueden ser una ayuda dentro del
programa y no solo una guía. Primero, propuesta corta.

## Derechos

Nada copiado de los reels ni de las plantillas estudiadas: solo la técnica. Fichas y capturas no van al repositorio.

## C5 · Adelanto, hecho (29/12/2026)

`events_adelanto.py` (sin Qt) y `events_adelanto_ui.py`, sobre `events_pick` («Entrégame») y `export_state`. Se abre desde
«Exportar lo que ves», el menú Sesión, Ctrl+K y, en el marco nuevo, Entregar › Adelanto. 24 fotos, 20 y 30 a un clic.

- **No cuentan como entregadas**: se revelan en `<salida>/.phootflow/adelanto`, con su propio registro, y quedan en
  `<salida>/Adelanto/`. Lo que ya no va pasa a «Retiradas».
- **Quien ha dicho que no, no entra** (`module_share.plan`, al proponer y otra vez al subir). Si los permisos no se pueden leer, no
  hay enlace. De quien no ha contestado se avisa: solo se sabe si la carpeta está en un proyecto de CELEBRATION.
- **Con enlace, también en la carpeta**: así hay copia aunque el enlace caduque. 30 días de fábrica; repetirlo usa el mismo enlace.
- La marca es el perfil `basic` de `protection`, con «Tu nombre» de Ajustes, apagada de fábrica.
- Se revelan los dos tamaños a la vez: cambiar de tamaño no vuelve a editar, y una foto de menos de 2048 px también sale.

Pruebas: `tests/test_events_adelanto.py`. Capturas: `python tools/captura_adelanto.py <carpeta> [marco]`. Sin probar: un Drive de
verdad.
