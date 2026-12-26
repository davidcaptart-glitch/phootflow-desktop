# STUDIO: repaso de cierre

Recorrido con la ventana real y fotos inventadas (JPEG, TIFF de 16 bits, PNG y un DNG sintético): puntuar, revelar, máscaras,
curvas, geometría, lente, presets, copias virtuales, instantáneas, HDR y panorama, encuesta, prueba de color, espacio amplio,
copiar ajustes, exportar, y la ida y vuelta con EVENTS y EDITS.

## Lo que se ve y lo que sale

Se comparó la vista con el archivo exportado, ajuste por ajuste, en JPEG, TIFF y DNG: unos 45 ajustes en cada uno. Ahora
coinciden: la diferencia más grande en una zona es de 7 niveles de 255, en el borde de un giro con recorte. También coincide el
zoom, píxel a píxel. La textura «Fotocopia de flyer» se ve igual de tono pero su trama, muy contrastada, no cae punto por punto en
el mismo sitio en la vista reducida.

## Lo que fallaba y ya está arreglado

| Qué pasaba | Cómo repetirlo | Ahora |
|---|---|---|
| **Al ampliar, la máscara no estaba en su sitio**: se dibujaba dentro del trozo que se veía | Máscara radial y zoom al 100 % | Se ve donde está, igual que al exportar. Vale también para el zoom de la revisión de EVENTS |
| **Al ampliar en B/N, con película, flash o fondo desenfocado se veía otra cosa** que lo exportado | B/N con viñeta y zoom | Es lo mismo |
| **El grano, el velo de película caducada y el polvo salían distintos** en la vista, en el archivo y cada vez que se abría PhootFlow | Grano y exportar dos veces en días distintos | Cada foto tiene siempre los suyos |
| **El desenfoque de fondo podía recortar a otra persona** al exportar que en la vista | Desenfocar fondo y exportar | Usa el mismo sujeto |
| **Puntuar una foto sin abrirla le quitaba su exposición automática** y el aspecto de su cámara | Elegir varias, pulsar 4 y abrir una | Se guardan solo las estrellas. Al abrirla, parte como las demás |
| **Pasar deprisa por las fotos dejaba algunas a exposición cero para siempre** | Flecha derecha varias veces en una carpeta nueva | No se guarda nada hasta que se ha cargado |
| **Copiar ajustes marcaba las demás para entregarse con STUDIO** en EVENTS, y copiaba el enderezado y la cámara | Copiar desde una foto aprobada en EVENTS | Cada foto conserva lo suyo |
| **Ctrl+Z quitaba las estrellas**, y podía sacar la foto de la entrega de EVENTS | Editar, puntuar y Ctrl+Z | No los toca |
| **«Volver sin cambios» sí guardaba los cambios**, y se perdía la edición que ya tuviera en STUDIO | Ir desde la revisión, mover algo y volver sin cambios | Queda como estaba |
| **«Aprobar y volver a Events» aprobaba otra foto** si antes habías mirado otra en la tira | Ir desde la revisión, pinchar otra y aprobar | Aprueba la que se vino a retocar |
| **Con la carpeta movida se creaba otra vacía** con los ajustes nuevos | Mover la carpeta con STUDIO abierto y tocar algo | Avisa de que no se guarda y no crea nada. Si vuelve a su sitio, se guarda lo de la ventana |
| **Lo que hacía otro módulo se perdía** (el recorte de la revisión, la elegida por el cliente) | Recortar en EVENTS con la foto abierta en STUDIO y seguir editando | Se juntan las dos cosas |
| Un archivo de ajustes dañado se perdía al guardar encima | Cortar el JSON de una foto | Se aparta y se dice |
| **Dos fotos con el mismo nombre se exportaban al mismo archivo** | DSC1.ARW y DSC1.NEF | Salen las dos |
| **Las fotos sin abrir no se exportaban, sin decirlo** | Elegir todas y exportar | Salen con su revelado automático |
| **Exportar a 1080 px sustituía a la grande** | Exportar en «Original» y luego a 1080 | La reducida se llama «DSC1-1080». Repetir la misma no duplica |
| Seguir editando mientras exportaba cambiaba lo que salía | Exportar muchas y mover un control | Sale lo que había al pulsar «Exportar» |
| «Ajuste automático» borraba máscaras, geometría y tu recorte; «Restablecer», el espacio de color | Auto con una máscara | Solo cambia la luz y el ruido. Tu recorte se queda |
| La vista podía quedarse parada tras pasar muchas fotos, o enseñar un instante la anterior con el nombre de la nueva | Ir y volver por más de seis fotos | Se vuelve a leer sola |
| Mirar una foto cambiaba la fecha de su archivo de ajustes | Pasar por fotos ya editadas | Solo se guarda si algo cambia |
| La tira no se enteraba de fotos nuevas ni de las descartadas en EVENTS | Añadir una foto y volver a STUDIO | Se pone al día |
| Un preset con el mismo nombre se sustituía sin preguntar | Guardar dos veces «Boda» | Pregunta |
| Errores en inglés y textos con «(s)» | Abrir o combinar una foto dañada | En palabras, y con el nombre de la foto |

También se comprobó, y ya iba bien: HDR y panorama nunca pisan un archivo, los originales no cambian, y las copias virtuales y las
instantáneas son independientes.

## Lo que falta

- **La primera vez que amplías una foto en B/N, con fondo desenfocado, flash o película, tarda**: se revela entera. Con 26 MP
  fueron unos 20 segundos, con el equipo ocupado por otras tareas. Después, moverse es inmediato. Para el B/N se puede
  quitar la espera si `engine.bw_editorial` acepta trabajar por trozos.
- El TIFF y los perfiles de color distintos de sRGB se comprobaron con una foto cada uno.

## Lo que solo se sabrá con fotos reales

- Si el sujeto que encuentra la IA para desenfocar es bueno. Aquí no había personas de verdad.
- La corrección de lente con objetivos reales y sus perfiles.
- Cómo va con una sesión de 2000 RAW.

## Cómo repetirlo

```
python -m unittest tests.test_studio_recorrido tests.test_studio_ver_exportar
```
