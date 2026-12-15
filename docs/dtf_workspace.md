# WS-DTF — Workspace de producción DTF (diseño, diciembre 2026)

Decisión de David: **lo de DTF es un workspace adicional**, no parte de FASHION. Es un Specialized Workspace como
TATTOO STUDIO (`docs/modelo_comercial.md`): se contrata aparte y usa los motores comunes. FASHION se queda con el
diseño de la prenda y le pasa a WS-DTF lo que hay que imprimir («Enviar a DTF»: cada zona de impresión a tamaño real,
con el vínculo al proyecto y a la prenda). El «add-on DTF» de `docs/fashion_arquitectura.md` §8 bis pasa aquí.

Pendiente fuera de este documento: dar de alta `WS-DTF` en el catálogo comercial (`derechos.py`, la migración y
`derechos.ts`, con sus pruebas de paridad), junto con el resto del modelo comercial.

## 1. Referencia: las herramientas de zankstudios.com

Revisadas el 15/12/2026. Las públicas se describen por su propia interfaz; las de pago (Mi Studio PRO) solo
muestran el título, y lo que se dice de ellas es una deducción por el nombre y por los vídeos de su autor.

| Herramienta | Qué hace | Cómo entra en WS-DTF |
|---|---|---|
| **Archivo DTF Studio** | Hoja DTF (o DTF UV): ancho × alto en cm, coste por metro y por imagen, subir, duplicar, borrar y mover diseños, fondo de vista previa; al final 300 ppp, CMYK, sin fondo, **«eliminar semitransparencias» para evitar bordes blancos**; PNG/PDF. | **Hoja DTF** (§8 bis 6b): varias imágenes de varios proyectos, colocación automática con separación mínima, solapes, área usada, IDs y **presupuesto** (precio por metro del perfil). |
| **Transparencias Medidas** | Tamaño en cm con proporción fija; **corregir semitransparencias**: umbral de alfa («nivel 128») y **«comprimir píxel»** (encoger el borde n px). PNG/PDF a 300 ppp. | Paso **«Transparencias»**: umbral de alfa, encoger/expandir el borde en mm (choke/spread) y aviso de píxeles semitransparentes. Es lo que más falla en DTF: bajo un píxel a medias el RIP pone blanco y sale un halo. |
| **Semitonos PRO** | (Visto en vídeo.) Quitar un color con cuentagotas y fuerza, forma del punto, LPI, ángulo, aviso de bordes blancos, goma/recuperar, fondo de vista previa, PPI, PNG/PDF. | Paso **«Semitono»**: degradados y sombras en puntos sólidos que dejan ver la prenda (DTF no imprime transparencias). |
| **Eliminar fondo IA PRO** | Quitar el fondo con IA (solo el título). | Paso **«Quitar fondo»** con lo que ya hay: `masks.segment` (personas), `G.remove_background` y GrabCut. |
| **Mejorar Calidad Imagen PRO** | Ampliar y limpiar (solo el título; en el vídeo de semitonos: «calidad regular → escalar ×2/×4»). | **«Asistente de calidad»**: mide si la imagen da los 300 ppp al tamaño pedido y ofrece ampliar con `fx_engine` (Real-ESRGAN, ya incluido). |
| **Plantillas Editables DTF** | Plantillas (collages de fotos, corazones, luna…) con textos, iconos, PNG, «beso», código de Spotify y filtro B/N; capas, fondo, recortar; PNG/PDF. | Plantillas de **Graphics** a tamaño de impresión en cm. El «código de Spotify» depende de un servicio de Spotify: en su lugar, QR (ya en Graphics) salvo que se integre ese servicio. |
| **Guía de Medidas PRO / Gratis** | Colocar diseños en frente y espalda de playera, sudadera o manga larga, con tallas de mujer, hombre y unisex; tamaño y giro; área impresa en cm² y **coste**; descarga a tamaño real a 300 ppp. | Está en **FASHION** (fase 2: «Colocar en», medidas en cm). WS-DTF añade la **tabla de tamaños recomendados por talla** y el coste del área. |
| **Umbral Pro** | «Limpiador de imágenes» (solo el título): umbral para dejar colores planos sin ruido. | Paso **«Umbral»**: binarizar o reducir a n tintas, quitar motas, para vinilo, serigrafía o texto escaneado. |
| **Viñeta Pro** | (Solo el título.) Viñeta. | Dentro de **«Marcos y viñetas»**. |
| **Marcos para DTF** | Marcos, bordes y viñetas con fuerza, tamaño y posición del marco, goma/recuperar a pincel, fondo de vista previa; 300 ppp. | Paso **«Marco»**: el borde de una foto se deshace hacia la prenda. Como DTF no imprime transparencias, el desvanecido acaba en **semitono**. |
| **Texturas para Diseños DTF** | Texturas «grunge» con fuerza, tamaño y posición, goma/recuperar. | Paso **«Desgaste»**: la textura **quita tinta** (deja ver la prenda), no la añade. Texturas propias o CC0. |
| **Pedrería PRO / Gratis** | Plantilla de pedrería: lienzo en cm, diseño subido o dibujado, **tamaño de piedra SS6/SS10/SS16/SS20 o mm**, relleno lineal, hexagonal, circular o de contorno, separación en mm, **número de piedras y coste por bolsa**; SVG. | Módulo **«Pedrería»**: genera los agujeros y exporta SVG/DXF para el plóter de corte (`export_formats` ya escribe DXF y SVG). |
| **Pedrería sobre DTF** | Diseño DTF + plantillas de pedrería SVG: **recorta en el DTF los huecos de las piedras**; lazo para recortar; PNG/PDF/SVG. | Combinar: el DTF sale con los huecos y la plantilla de piedras alineada, con marcas de registro. |
| **Vinil Reflejante Archivo** | Lienzo en cm, diseños y diseño guía, lazo para recortar zonas, **quitar semitransparencias y forzar bordes sólidos**; PNG/PDF/**SVG vectorial**. | Salida **«Vinilo de corte»**: vectorizar (AI CORE) a trazados limpios, sin semitransparencias, en SVG/DXF/PDF de corte (tintas planas `CutContour` de `production.py`). |
| **Mockup Studio** | Mockup para redes 1:1, 4:5 o 9:16; prendas en fila, diagonal, vertical o libre; color de tela; logo, textos, 80+ pegatinas; fondo propio con desenfoque; diseños en capas. | En **FASHION** (Product Studio, fase 4) y plantillas de **Graphics**: la prenda 3D real en vez de una foto plana. |
| **Mockups Automáticos Studio** | Mockup maestro + **lote de diseños** → ZIP o **vídeo**; perspectiva frente/espalda, formatos, fondo, textos, logo. | **Lote** en FASHION: una prenda × muchos diseños o colores → imágenes y vídeo girando. |
| **Cambio de color Studio** | Cambiar el color de zonas (recuadro o clic en un color) a negro, blanco u otro, para adaptar el diseño al color de la prenda; PNG/PDF. | Paso **«Recolorear»**: elegir un color del diseño y cambiarlo (con tolerancia), con vista previa sobre el color de la prenda. |
| **Conversor de Archivos** | PDF, PNG y SVG entre sí. | Ya está en `export_formats`; en WS-DTF basta con abrir PDF/SVG y exportar a lo que pida el RIP. |

## 2. Cómo se organiza WS-DTF

Su web tiene 20 páginas sueltas; aquí son **tres pantallas** con lo mismo:

1. **Preparar imagen**: una pila de pasos no destructivos (se pueden quitar, reordenar o desactivar): Asistente de
   calidad → Quitar fondo → Recolorear → Umbral → Desgaste → Marco/Viñeta → Semitono → Transparencias. Vista
   previa siempre **sobre el color de la prenda** (de FASHION si viene de allí) y en cm, px y ppp. Aviso de
   bordes blancos y de semitransparencias antes de exportar.
2. **Hoja DTF**: montaje de varias imágenes con colocación automática, perfiles de impresora, RIP y proveedor
   (`%APPDATA%\PhootFlow\dtf\perfiles`), máscara de blanco (si el RIP no la genera), espejo, **preflight** y
   **presupuesto**. Resultado: archivo de impresión, vista previa, ficha técnica y ZIP.
3. **Pedrería y vinilo**: plantillas de piedras y vinilo de corte en SVG/DXF, y su combinación con el DTF.

Reglas que se mantienen (del add-on original): nunca capturas del visor 3D, el diseño original no se toca sin
avisar, no se asume un único formato de RIP ni un perfil para todos, y no se dice «listo para imprimir» sin
preflight.
