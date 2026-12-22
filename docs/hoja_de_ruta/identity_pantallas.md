# IDENTITY · Lo que hace falta en pantalla (lista para la sesión de diseño)

22-12-2026. IDENTITY I3, punto 3. **Sin programar ventanas**: esto es lo que la sesión de diseño tiene que maquetar
para que David lo apruebe. El motor ya existe: `cuenta_phootflow.py` (`Account`, `active_person`). Diseño en
`PhootFlow Capture Live/docs/15_PHOOTFLOW_IDENTITY.md`. Estilo: `docs/estilo_comun.md` y los tokens de `theme.py`.

**Regla de todo lo que sigue:** con la cuenta apagada (sin dirección de servidor) **no se ve nada** de esta lista, y
sin sesión PhootFlow funciona igual que hoy con su licencia. Nunca hay un campo de contraseña en el escritorio.

## 1. Pantallas y piezas

| # | Dónde | Qué se ve | Estados que hay que dibujar | Motor |
|---|---|---|---|---|
| P1 | Ajustes › nueva sección «Cuenta» (`app_settings.SECTIONS`) | Sin sesión: una frase de para qué sirve la cuenta (compartir, trabajar en equipo, la nube), que **no** hace falta para usar PhootFlow y que la licencia va aparte; botón «Iniciar sesión con PHOOTFLOW». Con sesión: avatar o inicial, nombre, correo con «verificado» o «sin verificar», «Gestionar mi cuenta ›» (abre la web), «Cerrar sesión», «Cerrar sesión en todos mis dispositivos…» | sin sesión · esperando al navegador · con sesión · sin conexión (datos guardados, «Sin conexión») · sesión que ya no vale · salida pendiente de cerrar en el servidor (`PENDING_TEXT`) · cuenta no activa · correo sin verificar | `status()`, `person()`, `sign_in`, `sign_out`, `sign_out_everywhere` |
| P2 | Ventana pequeña mientras se espera al navegador | «Sigue en tu navegador» + qué ha abierto + «Volver a abrir el navegador» + «Cancelar»; cuenta atrás discreta (4 min) | esperando · se acabó el tiempo · cancelado · el navegador no se abrió (enlace para copiar) · acceso denegado | `sign_in(timeout, cancel)` → `Cancelled`, `AccountError` |
| P3 | Página que ve el navegador al volver (127.0.0.1) | Ya existe en texto plano: «PhootFlow: ya puedes cerrar esta pestaña». Proponer una versión con la marca (HTML fijo, sin nada de la petición, sin recursos externos) | vuelta correcta · enlace no válido | `CALLBACK_PAGE`, `BAD_PAGE` |
| P4 | Indicador de la persona activa en la barra del Shell (junto al modo de IA y Espacio) | Inicial o avatar; clic = menú con nombre, correo, «Cuenta…» (P1), «Cerrar sesión». Sin sesión y cuenta encendida: «Iniciar sesión» discreto o nada (a decidir) | con sesión · sin conexión · sesión que ya no vale (punto de aviso) · cambio de persona (`account_changed`) | `active_person`, `listeners` |
| P5 | Aviso «Tu sesión ya no es válida» | En `NoticeBar` (`settings_link.notices`) con «Volver a iniciar sesión ›» y una línea de por qué (`revoked_reason`: se cerró en otro sitio o caducó, o se cortó la conexión al renovar); **nunca acusa de robo** y nunca bloquea el trabajo | una vez, hasta que se vuelve a entrar o se descarta | evento `revoked` |
| P6 | Confirmación de «Cerrar sesión en todos mis dispositivos» | Qué pasa (todos los equipos y móviles tendrán que volver a entrar; tu licencia y tus archivos no cambian) y que hace falta conexión | confirmar · sin conexión (no se hace nada) · hecho | `sign_out_everywhere` → `Offline` |
| P7 | Ajustes › Cuenta › «Este equipo» | Nombre del equipo para la cuenta y si está dado de alta; «Dispositivos y sesiones» abre la web de la cuenta (la lista y revocar son de la web, ID-08) | registrado · pendiente (sin conexión) | `device()` |
| P8 | Ajustes › Cuenta › «Servidor» (avanzado, para pruebas y el servidor de la empresa, ID-18) | Dirección del servidor de cuentas; vacía = cuenta apagada. Solo https | vacía · válida · no válida (mensaje de `check_server`) | `write_config`, `check_server` |

## 2. Textos que tienen que salir tal cual del motor

Los mensajes de error de `cuenta_phootflow` ya están escritos para enseñarse (sin datos del servidor ni secretos):
«No hay conexión con el servidor de cuentas», «Has cancelado el inicio de sesión», «Se acabó el tiempo para iniciar
sesión en el navegador», «No se completó el inicio de sesión (acceso denegado)», los dos de `REVOKED_TEXT`
(sesión que ya no vale; conexión cortada al renovar), `PENDING_TEXT` (salir sin red), «Tu cuenta PHOOTFLOW no está activa», «El servidor de cuentas tiene que usar
https». La sesión de diseño puede proponer otros; se cambian en el motor, no en la ventana.

## 3. Lo que no va en el escritorio

- Contraseña, alta, recuperar contraseña, MFA, perfil completo, foto, lista de dispositivos y revocar, eventos de
  seguridad, exportar y baja: todo en la **web de la cuenta** (`cuenta-web`, ID-07). El escritorio solo abre el
  enlace.
- Licencias y asientos (LICENSING) y organizaciones y miembros (COLLABORATION): sus pantallas son suyas.

## 4. Preguntas para David (con propuesta)

1. P4 sin sesión: ¿se enseña «Iniciar sesión» en la barra o solo en Ajustes? Propuesta: solo en Ajustes hasta que
   haya algo de Cloud que la necesite.
2. ¿«Gestionar mi cuenta» abre el navegador o una vista dentro? Propuesta: el navegador (ahí está la contraseña y el
   MFA; dentro de PhootFlow no se escribe nunca).
