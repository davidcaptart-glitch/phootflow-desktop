# LIVE: cierre (26/12/2026)

Recorrido con la ventana real y la cámara simulada. Todo inventado, sin red y sin nada encendido en internet. Un repaso anterior
(24/12/2026) ya probó 500 fotos, la tarjeta quitada, el programa cerrado a la fuerza y la carpeta fuera; aquí se buscó lo que quedaba.

## Qué está dado de alta y qué no

LIVE STUDIO **está registrado como espacio en desarrollo** (la nota antigua que decía que no ya no vale). Solo se abre con la licencia que
trae los siete módulos y **no se vende**: nombre y precio, sin decidir (D-212).

| Ventana | Estado |
|---|---|
| Panel, Evento, En directo, Revisar, Cerrar y entregar, Pantalla del evento | Hechas |
| Invitados «Por la wifi del local» | Hecha: ver y guardar (D-389, D-398). Falta probarla en una wifi real |
| Invitados «Con tu nube» | Hecha para Google Drive (D-395), probada solo con un Drive simulado. OneDrive y Dropbox, sin hacer |
| Invitados con el servidor de PhootFlow | Hecha y **apagada**: sin servidor no se ofrece (D-346) |
| Recibir de la cámara o del móvil | Hecha en el PC. Falta probarla con una cámara y un móvil de verdad |
| «Buscar mis fotos» con un selfie | **Sin hacer**. D-390: al final, solo cifrado y con el texto revisado por un abogado |
| Grupos de caras del evento | Motor hecho y apagado. **Sin ventana**: espera la revisión legal |
| Controlar la cámara desde PhootFlow | «Próximamente». Sin hacer |
| Partido en directo (D-396) | **Espera plan y lámina**, y decidir cómo se protege a los menores |
| Solo cámara y móvil (D-397, D-399) | Espera la prueba con la α6700 y el Pixel 7 |

## Lo que fallaba y ya está arreglado

| Qué pasaba | Cómo repetirlo | Ahora |
|---|---|---|
| **Una foto descartada después de entregar se quedaba en la entrega**, y el panel decía «Entrega lista» | Cerrar, «Seguir en directo», descartar una y volver a cerrar | Pasa a «Retiradas» y se dice. No se borra |
| **Con el disco lleno al entregar, solo se veía una lista de fotos** que «no se han podido revelar» | Disco lleno a mitad de la entrega | Dice que es el disco, para, y «Seguir revelando» acaba |
| **Las fotos de los invitados que no cupieron en el disco no volvían a intentarse** | Llenar el disco con la wifi abierta y luego hacer sitio | Se prueba otra vez sola |
| **Un fallo inesperado dejaba la wifi sin publicar ni quitar más fotos, sin decirlo** | Cualquier error en ese hilo | Se avisa y sigue |
| **Al mover la carpeta del evento se perdían el nombre y el estilo**: se habría revelado todo otra vez con otro aspecto | Mover la carpeta y elegirla en «Evento» | Conserva nombre, estilo y decisiones, y no repite nada. La lista de eventos dice qué hacer |
| Lo retocado en Studio o Edits se entregaba sin que EVENTS supiera de dónde venía | Entregar una foto retocada y quitar luego el retoque | Queda apuntado, como cuando exporta EVENTS |
| Algunos fallos salían en inglés («No space left on device») | Disco lleno, archivo ocupado | En palabras |

## Comprobado

- Dos cámaras con los mismos nombres, RAW con su JPG, archivos rotos y a medias: cada foto entra una vez y los originales no cambian.
- Tras entregar, EVENTS abre la sesión con lo decidido y no encuentra nada que rehacer.
- Quitar una foto la hace desaparecer de los móviles en el acto.

## Horas seguidas

Con la sala encendida, la wifi abierta y seis móviles pidiendo fotos, en un equipo muy ocupado:

| | Fotos | Memoria | Después de parar |
|---|---|---|---|
| Revelado de verdad, fotos pequeñas | 688 | de 0,6 a 1,2 GB, sin subir con las fotos | 0,58 GB |
| Revelado simulado | 2 916 | de 0,56 a 0,64 GB: unos 28 MB más por cada 600 fotos | 0,60 GB |

No quedan hilos ni archivos abiertos de más. Con 2 000 fotos, ninguna orden tarda más de 0,1 s. Metiendo 12 fotos por segundo hubo paros
de hasta 0,8 s. Son horas **simuladas por número de fotos**, no de reloj.

Mientras no paran de llegar fotos, los invitados reciben una nueva cada 8 s como poco: primero va el directo. En cuanto hay un descanso, se
pone al día.

## Lo que falta

- **Decidir** (David): con menos de 2 GB libres el directo espera y no hay botón para seguir de todos modos.
- **Decidir** (David): al cerrar el programa durante una entrega, ¿esperar a las fotos a medias, como ahora, o rehacerlas luego?
- Si se apaga el PC con la wifi abierta, al volver hay que pulsar «Seguir con los mismos códigos». Es a propósito.
- Al mover la carpeta, el evento sale dos veces en la lista hasta que quitas el antiguo.

## Lo que solo se sabrá en un evento real

- La cámara, la tarjeta y el proyector de verdad, con RAW de 26 MP a ritmo de boda durante horas de reloj.
- Cuántos móviles aguanta la wifi del local, y si el cortafuegos de Windows deja pasar.
- Google Drive con una cuenta real.

## Cómo repetirlo

```
python -m unittest tests.test_live_recorrido tests.test_repaso_en_directo
```
