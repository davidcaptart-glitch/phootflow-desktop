# Estilo común de PhootFlow (guía para módulos y workspaces)

David aprobó un diseño común al estilo de la suite Affinity, módulo a módulo, en el lienzo **«PhootFlow · Estilo común
por módulos»** (https://claude.ai/artifact/JXqfZK5k85zqR5SnJ8iPQJ, privado de David: las sesiones no lo ven; esta guía
recoge lo que hay que saber). Se implanta por fases. Ya están en el código la **fase 1** (el carril) y la **fase 2**
(los menús, las pestañas y los espacios). Si tienes dudas de estilo, pregunta a la sesión del estilo común, la que
escribe esta guía.

## 1. Tokens: siempre de `theme.py`

| Token | Valor | Uso |
|---|---|---|
| `CHROME` | `#07090F` | fondo de la interfaz (azul noche del logo), carril y barras |
| `SURFACE` | `#0D1018` | paneles |
| `SURFACE_2` | `#121622` | campos, bloques, tarjetas |
| `SURFACE_3` | `#1A1F2D` | botones, hover, elemento activo |
| `LINE` | `#1F2534` | bordes y separadores finos (`BORDER` `#05070F` = corte entre barras) |
| `BG` | `#0C0C0E` | lienzo / visor detrás de la foto (neutro, sin tinte) |
| `TEXT` / `TEXT_STRONG` | `#D9DCE6` / `#F5F6FA` | texto / títulos y elemento elegido |
| `MUTED` / `FAINT` / `ICON` | `#8A90A2` / `#555B6E` / `#AEB3C2` | secundario / desactivado / iconos |
| `ACCENT` (+`_HOVER`, `_PRESS`) | `#F50D8A` | magenta PhootFlow: selección, foco, lo activo |
| `VIOLET` | `#7B2FF7` | final del degradado de la acción principal (`ACCENT → VIOLET`) |
| `OK` / `WARN` / `DANGER` | `#4CC38A` / `#E8B04A` / `#E5484D` | estados |

- **Tipografía**: la de la aplicación (`Segoe UI Variable Text`, 9 pt). Para el título de una vista, `h1`; para los
  rótulos de sección, `cardTitle` (en mayúsculas pequeñas, con espaciado); para lo secundario, `meta`, `muted` y `faint`.
  No fijes familias ni tamaños en las vistas.
- **Radios**: 7 px en botones; 13 px en chips (píldora); 10–14 px en tarjetas y paneles flotantes; 6 px en campos.
- **Espaciado**: márgenes de 16–20 px en los paneles y 24–30 px en las pantallas de un workspace. Entre controles, 6–8 px;
  entre bloques, 14–18 px.
- **Color de módulo y de espacio**: solo de `brand_icons`. Los tonos de interfaz están en `BI.ACCENT[módulo]` y los
  degradados en `BI.GRADIENT` / `BI.SPACE_GRADIENT`. Úsalos en acentos pequeños (borde del elemento activo, franja del
  espacio), nunca como fondo grande.

**objectName de QSS** que ya existen en `theme.QSS` (úsalos con `setObjectName`):

| Familia | Nombres |
|---|---|
| botones | `primary` (degradado, una por pantalla), `ghost`, `flat`, `iconBtn`, `chip` (`ui.chip`), `chipAccent`, `seg` + `segBar` (segmentado) |
| estructura | `card` + `cardTitle`, `block` + `blockTitle`, `section` (cabecera plegable, `ui.section`), `banner` (aviso magenta), `sheet` / `sheetHead` (`ui.SideSheet`) |
| texto | `h1`, `meta`, `muted`, `faint`, `small`, `pill` |

**No hagas**:
- colores sueltos en el código (`"#ff0000"`, `QColor(…)` para la interfaz): usa los tokens;
- un `setStyleSheet` largo por vista ni prefijos propios (`ntNav`, `ntBar`…). Si te falta un estilo, pídelo (§3);
- fondos claros, sombras grandes, degradados de colores nuevos, ni otro magenta;
- redibujar la P de PhootFlow: es siempre `assets/mark.png`.

## 2. Estructura de la ventana

```
┌carril┬──────────────────────────── menús ─────────────── Espacio [Tattoo Studio ▾]  Ratón|Lápiz|Táctil ┐
│  P   │ SESIÓN Boda Laura  [🟪 Events ×] [🟧 Foto_0423  Events › Studio ×]                    🔍 ⚙      │
│ mód. ├─ barra de contexto (lo rápido de lo elegido; el detalle en desplegables ▾) ─────────────────────┤
│ ×7   │ herram. │                    lienzo / contenido                      │ panel derecho          │
│      │ (izq.)  │                                                            │ (plegable, contextual) │
│Academy│        │                                                            │                        │
│Export.│        │                                                            │                        │
└──────┴─────────┴────────────────────────────────────────────────────────────┴────────────────────────┘
```

- **Carril** (`shell_rail.ModuleRail`, 76 px). Lleva la P, los 7 módulos con su logo, **Academy** y **Exportar** (el
  exportar del módulo, `Shell.export_current`). Es del Shell: las vistas no añaden nada al carril.
- **Menús** (`shell_bars.MenuStrip`): Archivo, Ver, Espacios y Ayuda; a la derecha, el selector de espacio y
  Ratón/Lápiz/Táctil. Con Lápiz y Táctil todo lo pulsable crece (mínimo 36 y 44 px): **no fijes alturas pequeñas**,
  usa `setMinimumHeight` o deja que mande el tema.
- **Pestañas de la sesión** (`shell_bars.SessionTabs`): una por módulo usado en la sesión. Muestran el nombre de lo
  abierto y el recorrido.
- **Dentro de un módulo**, de arriba abajo:
  - una barra de contexto de una línea con lo rápido de lo elegido;
  - las herramientas a la izquierda, en una columna estrecha;
  - el lienzo en el centro, sobre `BG`;
  - los paneles a la derecha, plegables, que se abren al tocar algo y se quedan abiertos con «Fijar».
  - **Sin controles duplicados**: lo que está en la barra de contexto no se repite en un panel.
- **Un workspace** es una vista que entra por el selector de espacio o por la pantalla de espacios. Se compone así:
  - a la izquierda, una navegación vertical con sus páginas: **Panel** (resumen, estado, siguientes pasos), luego las
    suyas (Proyecto, Diseños…);
  - en el centro, la página en tarjetas (`SURFACE_2`, radio 12–14 px) con un `h1` y una línea `muted` de explicación;
  - una acción `primary` por página como mucho;
  - las secciones que aún no existen se ven en la navegación con 🔒 y el texto «Próximamente» en `faint`: se ven pero
    no se pulsan;
  - para editar un diseño se usa la vista del módulo prestada (`Shell.borrow_view`), con una banda fina arriba del
    color del espacio que lleva «Volver» y sus opciones. No hagas una copia del módulo.

## 3. Componentes que se reutilizan

- `ui.py`:
  - `chip(texto, icono)` / `as_chip` y `ComboChips` (chips ligados a un QComboBox);
  - `FlowLayout` / `flow(widgets)` (se reparten en líneas);
  - `section(título)` (bloque plegable) y `SideSheet` (panel lateral ⚙);
  - `icon_button(nombre, tip)` y `CommandPalette` (Ctrl+K: añade tus acciones al registro `actions/`, no un atajo suelto).
- `icons.icon(nombre, tamaño)`: los iconos de línea de la interfaz. Si falta uno, añádelo en `icons.py` con el mismo trazo.
- `brand_icons` (de la sesión del estilo):
  - **módulos**: `BI.pixmap("vector", 24)`, `BI.qicon(...)`, `BI.svg(...)`;
  - **espacios** (familia aprobada C: círculo con su degradado y, en la esquina, el logo del módulo sobre el que
    trabaja): `BI.pixmap("tattoo", 24)`;
  - **un workspace nuevo necesita su entrada** en `SPACE_GRADIENT`, `SPACE_BASE` y `_SPACE_GLYPH`. Si no, el selector
    pinta dos letras y `tests/test_shell_bars.py` falla. Pídela.
- `shell_spaces.badge(w)` y `nice_name(w)`: el logo y el nombre de un workspace, en mayúsculas y minúsculas.
- **Pedir algo nuevo** (un objectName, un color, un logo, un sitio en las barras): escribe a la sesión del estilo
  común. No lo añadas tú en `theme.py` ni en `brand_icons.py`.

## 4. Archivos de la sesión del estilo (los demás no los tocan)

`theme.py`, `brand_icons.py`, `shell_rail.py`, `shell_bars.py`, `shell_spaces.py`, `shell_wiring.py`,
`tests/test_shell_rail.py`, `tests/test_shell_bars.py`, esta guía y, en `app.py`, la parte del `Shell` que monta la
ventana: carril, menús, pestañas, selector y pantalla de espacios, `switch`/`_start_env`/`export_current`,
`_workspace_button`/`_fill_workspace_menu` y `_folder_chip`. Si necesitas un gancho ahí (por ejemplo, el título
de tu documento en la pestaña: hoy sale de `shell_wiring._doc_title`), pídelo.

## 5. Qué tablero del lienzo es la referencia de cada módulo

| Módulo / pieza | Tablero aprobado | En pocas palabras |
|---|---|---|
| Marco común | página Events · «B + C» (MezclaUna, MezclaDividida) | carril, menús, pestañas con recorrido, vista Una/Dividida/Cuatro, «Exportar lo que ves» flotante |
| Events | MezclaUna / MezclaDividida | lupa, tira de fotos, panel derecho |
| Studio | StudioMezcla | lápiz primero (barras grandes, ajustar arrastrando sobre la foto) y máscaras con referencia |
| Edits | EditsMezcla | lápiz primero con las fotos de la sesión a la izquierda |
| Graphics | GraphicsMezcla | tipo Canva: categorías a la izquierda, barra de texto arriba, paneles que se abren al tocar, sin barra derecha fija |
| Vector | VectorMezcla | dibujo con lápiz, tarjeta de apariencia al tocar, menús desplegables y precisión (reglas, guías, medidas) |
| Flow | FlowMezcla | páginas a la izquierda, álbum en el centro, foto y producción a la derecha |
| Fashion | FashionMezcla | la prenda 3D en el centro (girar, zoom, puntos), patrón a escala a la derecha, archivos de la sesión a la izquierda |
| Logos | MarcaC (módulos) y EspLogoC (espacios) | degradado + pictograma blanco + muesca de la P |
| Academy | AcademyA | escaparate: «Sigue donde lo dejaste», «Para lo que tienes abierto», novedades, disciplinas a la izquierda |
| Espacios | EspaciosB + EspaciosC | selector arriba con «Ver todos los espacios…» y pantalla de espacios por oficio |

## 6. Qué propuesta es la referencia de cada espacio

Lienzo «PhootFlow · Espacios de trabajo: ventanas y 3 propuestas» (https://claude.ai/artifact/XZCYizZRuapKgR4tr9y7Jp):
una página por espacio con sus ventanas de hoy y las propuestas A, B y C. David eligió el 16/12/2026:

- **A**: secciones en una barra a la izquierda (el logo del espacio arriba y lo pendiente con 🔒 debajo), tarjetas en
  el centro.
- **B**: el espacio sobre el lienzo de su módulo, con las secciones en una banda del color del espacio y el «panel
  del espacio» a la derecha.
- **C**: recorrido numerado arriba, tira de elementos a la izquierda, zona de trabajo con herramientas en chips y
  propiedades a la derecha con el siguiente paso.

| Espacio | Elegido | En pocas palabras |
|---|---|---|
| DTF | C | recorrido arriba, diseños en la tira, propiedades a la derecha |
| Product | C | ídem, con los productos en la tira |
| Celebration | barra izquierda de A + entorno de C | secciones a la izquierda; momentos en la tira, trabajo y propiedades de C |
| Brand | barra izquierda de A + entorno de C | ídem, con los logotipos en la tira |
| Portrait | barra izquierda de A + entorno de C | ídem, con la shot list en la tira |
| Nightlife | barra izquierda de A + entorno de C | ídem, con el horario en la tira (David confirmó que «barra derecha» era la izquierda de A) |
| Real Estate | barra izquierda de A + entorno de B | secciones a la izquierda; lienzo de Studio y panel del espacio a la derecha (ídem) |
| Signage | D (como Tattoo) | menú izquierdo como Graphics (Canva: categorías + panel), lámina 2D a escala y vehículo 3D interactivos a la vez, capas con propiedades a la derecha |
| Tattoo | D | menú izquierdo como Graphics (Canva: categorías + panel), diseño 2D y brazo 3D interactivos a la vez, capas con propiedades a la derecha |
| Engraving | barra izquierda de A + entorno de C | secciones a la izquierda; capas en la tira, trabajo y propiedades de C |
| Sports | barra izquierda de A + entorno de B | secciones a la izquierda; lienzo de Events y panel del espacio a la derecha |

La pieza común está en `workspaces/view_layout.py` y se pide desde `view_kit.WorkspaceFrame` (`layout="route"`,
`strip`, `props`, `set_done`); un espacio que no la pide queda como estaba.

Pendiente de implantar (fases siguientes, de la sesión del estilo):
- vistas Una/Dividida/Cuatro;
- la ventana «Exportar lo que ves»;
- los paneles plegables comunes;
- la distribución de cada módulo;
- Academy A en `academy/ui/library.py`.
