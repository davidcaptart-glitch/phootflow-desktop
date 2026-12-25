# Packs de diseños: «Jornada de partido» (D-405 B1, D-406)

Cinco piezas (previa, alineación, resultado, mejor jugador y resumen) en tres medidas (post 4:5 1080×1350, historia
9:16 1080×1920 y cartel A3 de imprenta) con los datos del partido escritos una vez. Lámina aprobada
`JornadaPartido` (estilos Grada y Crónica y nueve pantallas).

## Piezas del código

| Pieza | Qué hace |
|---|---|
| `sports/match.py` (sin Qt) | Datos del partido en cada evento (`event["match"]`): alineación por líneas, goleadores o puntos, banquillo, parciales, jugador del partido, escudo del rival y clasificación opcional; el del club en `doc["crest"]`. `check` comprueba las sumas con frase y no corrige nada. `person`/`photo_ok` = **la única puerta de permisos**: sin permiso de publicar, solo el dorsal, y sus fotos no se proponen. Fútbol, fútbol sala y baloncesto (`RULES`). |
| `packs/kinds.py` | Qué piezas tiene cada tipo de pack y qué **huecos con nombre** tiene cada pieza, enlazados a un dato (`bind`). Solo datos. |
| `packs/match_data.py` | Los datos de un partido de SPORTS, planos (`from_sports`) o vacíos para escribirlos a mano (`empty`). |
| `packs/engine.py` (sin Qt) | El pack `.pfpack`: lo que enseña cada hueco (`seen`), lo puesto o movido a mano (`hand`, `box`) que un dato nuevo nunca pisa (`pending` → `apply` → `relink`), lo que falta (`missing`, «Dejarla así» = `leave`), nombres que no caben (`fit`, `long_names`, nombre corto solo para las piezas) y «Guardar como pack» (`as_template`/`save_template`: sin resultados, nombres, dorsales ni fotos). |
| `packs/styles.py` (sin Qt) | El **estilo como datos**, separado de los huecos: paleta, colores del club, letras con alternativas y capas por pieza y medida en 0..1. `problems` con frase; biblioteca con guardar, duplicar, borrar, exportar e importar `.pfestilo` (los tuyos mandan por id). Un estilo nuevo vale para las cinco piezas y las tres medidas sin código. |
| `packs/shapes.py` | Dibujos que cualquier estilo usa con datos: rayos, trama, confeti, la alineación en rejilla (cromos o camisetas) y los personajes de Cantera (dibujos propios del pack, con la camiseta del club y el dorsal; no se deforman en ninguna medida). |
| `packs/roundtrip.py` | Lo retocado en GRAPHICS vuelve al pack: un texto queda «a mano»; otro cambio deja esa pieza en esa medida retocada, con los datos al día en lo que no se tocó. |
| `assets/packs/estilos/` | Grada, Crónica, Retro, Minimalista y Cantera (D-409), JSON. Un estilo puede traer cosas que se encienden con un clic (`optional`): Cantera, marcador, goleadores y clasificación apagados; Retro, fotos en sepia. Letras que ya trae Windows (Impact, Georgia, Arial Black, Segoe UI): no se incluye ningún archivo de letra. |
| `packs/render.py` | Cada pieza en cada medida = un diseño de GRAPHICS con `el["pack"]` (pieza y hueco). Exporta PNG/JPG y el cartel en PDF de imprenta (sangrado y marcas de GRAPHICS), con nombres que no pisan. |
| `packs/photos.py` (sin Qt) | Fotos de las sesiones del evento en el orden de `graphics_magic.session_photos`; no se proponen las de alguien sin permiso (`blocked`), las que tienen caras sin nadie confirmado o sugerencias sin confirmar (`unconfirmed`) ni las descartadas. |
| `packs/view.py` | Ventana: Datos, Fotos, Piezas (retocar, avisos, datos nuevos de SPORTS), Exportar y Guardar como pack; `SourceDialog` = la entrada desde GRAPHICS (estilo y de dónde salen los datos). |

Entradas: SPORTS › Eventos › **Preparar las piezas** (`SportsView.open_packs`) y GRAPHICS › Archivo › **Packs de
diseños…** (`graphics.file.packs`). El pack de cada partido se guarda en `%APPDATA%\PhootFlow\packs\jornadas\`; los
packs guardados, en `packs\`; los estilos del usuario, en `packs\estilos\`.

Decisión tomada al programar: las medidas que un estilo no dibuja usan las capas de «post» a su tamaño (van en 0..1).
`G.reflow` dejaba bandas vacías en la historia y descuadraba el campo de la alineación.

## Pendiente

- Probar el recorte de la figura con una foto de juego de verdad (lo hará David).
- Ventana para crear estilos (lleva su lámina); el motor ya guarda, duplica, importa y exporta.
- «Desde una tabla» (próximamente) y los otros packs (boda, noche, mini sesión).
- Minimalista avisará de las fotos flojas (la lámina lo pide; hoy no hay medida para eso en el pack).
- Cantera: con permiso, poner la foto en lugar del personaje.

## Reglas del pintor (valen para todos los estilos, también los nuevos)

- Fotos encuadradas con el recorte inteligente de EVENTS (caras y personas del análisis, `packs.photos.focus`); sin
  análisis, mirando arriba. Un escudo entra siempre entero y con su proporción.
- Mínimo de lectura por medida (`render.MIN_READ`): 3,2 % del ancho en post e historia, 9 pt a 300 ppp en el cartel.
- Historia: lo que no va a sangre va en la franja que no tapa Instagram (`render.SAFE`); `at` da otra caja en una
  medida y `only` deja una capa solo en algunas.
- El confeti nunca pisa textos, listas, marcadores, alineaciones, figuras, escudos ni fotos.
- Las figuras con `pick` llevan el dorsal de un jugador del partido que se puede publicar; si no hay, sin dorsal.
- `when`/`unless` aceptan un nombre o una lista. Cantera: `kid_photos` (apagado) pone las fotos con permiso en
  lugar de los dibujos; con el marcador apagado, los personajes ocupan el resultado.
- Listas: `us_color` destaca la fila del club propio y `rules` traza una raya fina entre líneas del equipo; textos:
  `line_colors` (un color por línea) y `tfx` (efecto de texto de GRAPHICS, p. ej. el contorno de Cantera).
- Foto blanda (nitidez de EVENTS por debajo del 60 % de la mediana de la sesión, `photos.soft_photos`): aviso al
  exportar.
