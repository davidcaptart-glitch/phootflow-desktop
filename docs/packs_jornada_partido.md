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
| `assets/packs/estilos/` | Grada y Crónica, JSON. Letras que ya trae Windows (Impact, Georgia, Arial Black, Segoe UI): no se incluye ningún archivo de letra. |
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
- Lo retocado dentro de GRAPHICS (doble clic en una pieza) no vuelve al pack: se guarda como diseño suyo.
- Los estilos Retro, Minimalista y Cantera (D-407), cada uno dibujado antes.
