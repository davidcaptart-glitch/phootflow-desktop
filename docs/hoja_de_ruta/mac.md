# PhootFlow en Mac: qué pasa hoy

Primera pasada en los Mac de GitHub (D-470, D-471), 28-29/12/2026: macOS 26, Apple Silicon, Python 3.12, sin pantalla. Código de
`origin/main` del 26/12 (3f270f2): no incluye lo del 27 y el 28. Se repite a mano: `gh workflow run pruebas_mac.yml` (necesita el
código en `main`), y `python tools/prueba_mac.py resumen <carpeta>` junta los cuatro trozos.

**En corto:** las 18 librerías se instalan, 1158 de 1179 módulos se importan y pasan 7465 de 7627 pruebas (98 %); fallan 162, en 77
de 671 módulos de pruebas. Ninguno se cae ni se queda colgado.

## Qué hay que hacer, por orden

| Causa | Fallos | Qué toca |
|---|---|---|
| Cifrado solo de Windows (`scan.crypt`, DPAPI) | 16 | La llave en el Llavero del Mac, detrás de la misma función. Sin eso no entran las fotos del móvil; mirar también cómo se guardan la sesión y la conexión con Drive (`storage/secrets.py`) |
| Llamadas directas a Windows (`ctypes.windll`: tuberías y avisos del puente de la IA, `WinDLL`) | 16 | Un equivalente en Mac (socket local) aislado en un sitio |
| `sqlcipher3` no está en `requirements.txt` | 13 | Añadirla (falta en la lista también en Windows) y comprobar que tiene versión para Apple Silicon |
| Letras de Windows (Arial, Georgia…) que no están o están en otra carpeta | unos 17 | Buscar las del Mac y un repuesto propio para plantillas y PSD |
| Rutas `C:\…` y `wsl` | 14 | Casi todo es de las pruebas; comprobar `storage_paths` y `errores`, que ocultan el nombre de usuario |
| Otro resultado que en Windows | 78 | Mirar una a una: medidas de texto, encargos de la IA (varias del mismo origen), caras y huellas de imagen |

No son fallos del Mac: los 20 módulos `forms.occt_*` (van en el motor de FORMS aparte, tampoco se importan sueltos en Windows; falta
montar ese motor para Mac) y `graphics_templates` (importado solo falla igual en Windows).

**Antes que nada, y ninguna prueba lo señala:** fuera de Windows `storage/secrets.py` guarda **sin cifrar** la sesión de la cuenta, el
permiso de Drive y las claves (`protect` devuelve lo mismo que recibe). Ninguna versión de Mac sale sin pasarlo al Llavero.

## Lo que esto no dice

Hace falta un Mac de verdad para saber si va fluido, cómo se ve, la tarjeta gráfica (OpenGL y Metal), el lápiz y la tableta, las cámaras
por USB, los permisos de carpetas y el Llavero, abrirlo con doble clic, la firma y el aviso de Apple, y la autoactualización.

## Detalle

### Librerías: 18 de 18 se instalan


### Módulos: 1158 de 1179 se importan

- 20 · `ModuleNotFoundError: No module named 'OCP'`: forms.occt_assembly, forms.occt_exact, forms.occt_export, forms.occt_fit, forms.occt_gear, forms.occt_gems, forms.occt_helpers, forms.occt_import, forms.occt_laser, forms.occt_loft, forms.occt_ops, forms.occt_patch…
- 1 · `AttributeError: partially initialized module 'graphics_templates' has no attribute 'register' (most likely due to a circular import)`: graphics_templates

### Pruebas: 7465 de 7627 pasan

Módulos de pruebas: 594 bien, 77 falla.

#### 78 · Da otro resultado que en Windows
- 8× `AssertionError: 'asking' != 'awaiting_validation'`
- 6× `AssertionError: False is not true`
- 2× `AssertionError: False is not true : ['no terminó: asking', 'la comprobación tiene 3 errores']`
- 2× `AssertionError: 0 != 3`
- 2× `AssertionError: 1299 not less than or equal to 1290`
- 2× `AssertionError: 0 != 1`
- En: test_ai_errand (4), test_ai_train (4), test_ai_errand_data (3), test_graphics_ai (3), test_bateria (2), test_fashion_layout (2), test_graphics_stretch (2), test_sports_groups (2), test_edits_heal_opacity (2), test_temporales (2), test_ai_exam_retouch (2), test_sports_faces_ui (2), test_ai_flow_errand (1), test_ai_order_ui (1), test_all (1)…

#### 16 · CryptError
- 16× `scan.crypt.CryptError: Cifrar solo está disponible en Windows.`
- En: test_live_phone (6), test_scan_receive (6), test_scan_ui (3), test_tattoo_stage (1)

#### 15 · AttributeError
- 11× `AttributeError: 'NoneType' object has no attribute 'CreateEventW'`
- 1× `AttributeError: 'NoneType' object has no attribute 'OpenProcessToken'`
- 1× `AttributeError: 'NoneType' object has no attribute 'CreateFileW'`
- 1× `AttributeError: 'NoneType' object has no attribute 'ConvertStringSecurityDescriptorToSecurityDescriptorW'`
- 1× `AttributeError: 'NoneType' object has no attribute 'address'`
- En: test_ai_bridge (13), test_ai_bridge_ui (1), test_live_guests_view (1)

#### 14 · Rutas o archivos distintos en Mac
- 2× `FileNotFoundError: [Errno 2] No such file or directory: 'wsl'`
- 1× `AssertionError: 'se quedó en flow.py:77 ask (esperando en x.py:9 exec)' not found in ['iba por test_a', 'se quedó en flow.py:77 ask (esperando en C:\\`
- 1× `AssertionError: None != ('C:\\a\\b', 'D:\\c')`
- 1× `AssertionError: '<usuario>\\…\\*.py' != 'studio_engine.py'`
- 1× `AssertionError: '<ruta>' != '<datos>\\estilos\\*.json'`
- 1× `FileNotFoundError: [Errno 2] No such file or directory: 'C:\\Windows/Fonts/arial.ttf'`
- En: test_storage_paths (5), test_licencias_sql (2), test_errores (2), test_bateria (1), test_realestate_recorrido (1), test_storage_users (1), test_academy_ui (1), test_storage_mirror (1)

#### 13 · OSError
- 10× `OSError: cannot open resource`
- 2× `OSError: [Errno 49] Can't assign requested address`
- 1× `OSError: [Errno 22] Invalid argument`
- En: test_psd_window (5), test_live_ftp (3), test_graphics_psd (3), test_psd_open (2)

#### 13 · Falta la librería o el módulo «sqlcipher3»
- 13× `ModuleNotFoundError: No module named 'sqlcipher3'`
- En: test_storage_vault_convert (8), test_storage_door (5)

#### 7 · ToolError
- 4× `edits_ai_core.ToolError: font: «Arial» no está en este equipo. Mira edits.fonts.list.`
- 2× `edits_ai_core.ToolError: font: «Georgia» no está en este equipo. Mira edits.fonts.list.`
- 1× `edits_ai_core.ToolError: font: «arial» no está en este equipo. Mira edits.fonts.list.`
- En: test_edits_ai_view (4), test_edits_ai (3)

#### 3 · Otra
- 3× ``
- En: test_storage_originals (1), test_storage_providers (1), test_live_wifi (1)

#### 1 · ValueError
- 1× `ValueError: No hay nada esperando validación.`
- En: test_ai_errand (1)

#### 1 · KeyError
- 1× `KeyError: 'H0.ARW#0'`
- En: test_people (1)

#### 1 · Usa algo que solo existe en Windows
- 1× `AttributeError: module 'ctypes' has no attribute 'WinDLL'`
- En: test_scan_ui (1)
