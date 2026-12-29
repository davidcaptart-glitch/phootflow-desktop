# Orden de despliegue de LICENSING e IDENTITY (para hacerlo con David)

Estado de la base real (lo dio la coordinación el 29/12/2026): **004, 005, 008, 010–015, 017–019 y 021** aplicadas;
**faltan 016, 020, 022, 023, 024, 025, 026, 027 y 028**. Nada de esto se ha aplicado ni desplegado: cada paso, con el
sí de David en ese momento. Nunca se toca la 003 ni la tabla `ajustes`. Las claves (Stripe, Brevo, secretos) las pone
David en el panel de Supabase: no pasan por ningún mensaje ni registro.

Antes de empezar: una copia de la base (el repo privado de copias o la exportación del panel) y
`list_migrations` / `list_edge_functions` para ver que el punto de partida es ese.

Regla para volver atrás: **primero la función** (volver a desplegar la versión anterior, que Supabase guarda), **luego
la migración** con su `_down.sql`. Cada `_down` se para solo si hay datos que perdería (lo dice abajo).

`verify_jwt` de cada función: `cuenta`, `tienda` y `admin` = **true**; `licencias` y `pagos` = **false** (la app no
lleva clave de Supabase; a `pagos` la llama Stripe y la seguridad es la firma).
`SUPABASE_URL`, `SUPABASE_ANON_KEY` y `SUPABASE_SERVICE_ROLE_KEY` los pone Supabase solo (son reservados: no se
añaden a mano).

## Mañana, paso a paso (30/12/2026)

Solo van **028 → 020 + `cuenta` → 024, 025, 026 + `admin` → la web (cuenta y admin en un ZIP)**; el 5 es opcional.
Ni 023, ni 027, ni 016. «Claude» = la sesión que lo lleva, con el sí de David dicho en ese momento para cada
migración y cada despliegue; «David» = lo que se hace en un panel con su cuenta (secretos, Cloudflare). Parar en
cuanto una comprobación no salga y volver atrás ese paso.

| # | Quién | Qué | Sale bien si |
|---|---|---|---|
| 1 | David | Copia de la base (exportación del panel o el repo privado de copias). | Tiene el archivo con la fecha de hoy. |
| 2 | Claude | `list_migrations` y `list_edge_functions`: punto de partida = 004, 005, 008, 010–015, 017–019, 021; `cuenta` y `licencias` desplegadas. | Coincide. Si no, parar. |
| 3 | Claude | Guardar copia del código desplegado de `cuenta`, `licencias` y, si existe, `admin` (`get_edge_function`), en `copias/funciones/<fecha>/` del repo privado de copias. | Hay un archivo por función. |
| 4 | David | En Cloudflare Pages › `phootflow-cuenta` › Deployments, apuntar cuál es el despliegue en uso (la vuelta atrás de la web es «Rollback» a ese). | Apuntado. |
| 5 | Claude | Aplicar `028_sin_lectura_directa.sql`. | Sin error. La web de hoy sigue enseñando Perfil y Dispositivos. |
| 6 | David | Comprobar (**no regenerar**) que en los secretos de `cuenta` están `CUENTA_SECRETO`, `CUENTA_ORIGENES`, `CUENTA_BAJA_DIAS`, `CUENTA_SIN_CONFIRMAR_DIAS`, `CUENTA_CRON`, y añadir `CUENTA_WEB` (`https://cuenta.phootflow.com`), `BREVO_API_KEY`, `CORREO_REMITENTE` si faltan. Cambiar `CUENTA_SECRETO` reinicia los topes y anularía códigos de recuperación. | Están todos. |
| 7 | Claude | Aplicar `020_limite_ver.sql`. Desplegar `cuenta` (verify_jwt = true). | Sin error; registros de `cuenta` sin 500. |
| 8 | David + Claude | Con la **copia de trabajo** del programa (la v1.01.0 publicada no tiene entrar con contraseña) y una cuenta de pruebas: contraseña mala → «contraseña incorrecta»; buena → dentro. Si la cuenta tiene móvil, pide el código: es lo correcto, aunque no esté la 023. | Las dos cosas. |
| 9 | Claude | Aplicar `024`, `025`, `026`. Desplegar `admin` (verify_jwt = true). | Sin error. |
| 10 | David | Secretos de `admin`: `ADMIN_SECRETO`, `ADMIN_ORIGENES`, `CUENTA_WEB`, `BREVO_API_KEY`, `CORREO_REMITENTE`. | Están. |
| 11 | Claude | Compilar la web de cuenta y la de admin (`npm ci` en la raíz de PhootFlow-Mobile; `npm run build` en `apps/cuenta` y en `apps/admin`), copiar `apps/admin/dist` dentro de `apps/cuenta/dist/admin/` y hacer **un** ZIP de `apps/cuenta/dist`. Subir solo el de admin quitaría la web de cuenta. | ZIP con `index.html` y `admin/index.html`. |
| 12 | David | Subir ese ZIP en Cloudflare Pages (subida directa). Publica también e066ccb, 6950a9d y 9b0faad: con la `cuenta` nueva y sin la 023 funcionan («Verificación en dos pasos» dice «Llegará pronto»). | La web abre. |
| 13 | David + Claude | **La prueba clave**: desde la copia de trabajo, «Entrar con el navegador» → «Permitir»; salir del programa y **otra vez seguidas** (la segunda Auth la aprueba sola). Las dos veces el programa queda dentro. Después, en la web: Perfil y Dispositivos (el PC sale). | Las dos entradas valen. |
| 14 | David | Backoffice (`cuenta.phootflow.com/admin/`) con su código: Inicio, Usuarios (la ficha dice «Verificación en dos pasos · Todavía no está activada», sin rojo), Pagos, Historial. | Se ve todo. |
| 15 | (opcional) Claude | Desplegar `licencias` y aplicar `022` sin tocar `un_entorno`. | Un token de la gratuita igual que hoy. |

**Si algo sale mal** (siempre de abajo arriba): web primero («Rollback» en Cloudflare al despliegue del paso 4),
luego la función (volver a desplegar el código guardado en el paso 3), luego la migración con su `_down`. Con la
`cuenta` vieja y la web nueva, «Permitir» daría 400 (la vieja no tiene `autorizacion`): por eso la web vuelve antes.

## Lo que se puede encender mañana y lo que espera

| Se puede ya (no necesita los dos pasos) | Espera |
|---|---|
| Paso 0 (028) y paso 1 (020 + `cuenta`): entrar con contraseña desde el programa. | Paso 2, los dos pasos (023): hasta que se decida el G6 (aviso de intentos con el código, abajo) y la coordinación dé el visto bueno a la revisión. |
| Paso 4 sin la 027: backoffice con Inicio, Usuarios, Pagos e Historial. | La 027 (ayuda con los dos pasos) necesita la 023: va detrás del paso 2. |
| Paso 5 apagado (la 022 nace apagada; `licencias` nueva vale con y sin ella). | Encender el paso 5: cuando el programa publicado traiga el selector. |
| | Paso 3 (venta): cuando se abra la venta. |

## Paso 0 · Sin lectura directa: 028

| | |
|---|---|
| Qué | Aplicar `028_sin_lectura_directa.sql`: quita a las sesiones la lectura de `perfiles`, `dispositivos` y `eventos_seguridad` por la API de la base (hoy, con solo la contraseña, también en una cuenta con móvil: G8). Nada la usa: todo pasa por `cuenta`. No depende de la 023. |
| Comprobar | La web de cuenta: Perfil, Dispositivos y Seguridad se ven igual (los da `cuenta`). |
| Volver atrás | `028_sin_lectura_directa_down.sql` (sin datos). |
| Probado en local | `tests.test_identidad_028`. |

## Paso 1 · Que entrar con contraseña funcione: 020 y la función `cuenta`

| | |
|---|---|
| Secretos antes de desplegar | **Comprobar, no regenerar** `CUENTA_SECRETO` (ya puesto; cambiarlo reinicia los topes y anularía los códigos de recuperación), `CUENTA_ORIGENES`, `CUENTA_BAJA_DIAS`, `CUENTA_SIN_CONFIRMAR_DIAS` y `CUENTA_CRON` (también puestos). Añadir `CUENTA_WEB`, `BREVO_API_KEY` y `CORREO_REMITENTE` (los avisos de seguridad y, en el paso 2, los de la retirada; sin ellos no salen correos, no da error). |
| Qué | Aplicar `020_limite_ver.sql`. Después, desplegar `cuenta`. |
| Por qué en este orden | La `cuenta` nueva usa `limite_ver` (020) para los topes de intentos. **Sin la 020 no se rompe**: responde 409 `entrar_no_disponible` y el programa manda al navegador (con CAPTCHA) en lugar de dar «sin conexión». Pero sin la 020 nadie entra con contraseña desde el programa. |
| Topes de intentos | Por correo solo cuentan los fallos (G5): unos pocos intentos con el correo de alguien ya no le dejan fuera (repartidos entre muchas IP, sí hasta una hora; y el tope global cierra la entrada con contraseña a todos un rato: queda el navegador, con CAPTCHA). Estricto por correo + IP (5 en 15 min); por correo desde cualquier IP, alto (50 por hora, 200 al día); por IP, todos los intentos (20 en 15 min); y el tope global de fallos. El vale del código sirve una sola vez (G7). |
| Comprobar | Con la **copia de trabajo** del programa (la v1.01.0 no entra con contraseña): una contraseña mala da «contraseña incorrecta» (401), no «sin conexión»; con la buena, dentro (con móvil puesto, pide el código). Después de publicar la web: entrar por el navegador **dos veces seguidas**. El panel de registros de `cuenta` sin 500. |
| Volver atrás | **Primero la web** (Rollback en Cloudflare: la nueva llama a `autorizacion`, que la `cuenta` anterior no tiene), luego redesplegar la `cuenta` guardada; `020_limite_ver_down.sql` (sin datos que perder: los topes vuelven a contar desde cero). |
| Probado en local | `tests.test_cuenta_funcion` (también `CuentaContraLaBaseReal`: la base de hoy y la de hoy + 020/023), `tests.test_identidad_sql`, `tests.test_cuenta_e2e`. |

## Paso 2 · Dos pasos (023): solo cuando se vaya a encender

| | |
|---|---|
| Antes | Los secretos del correo del paso 1 puestos (`CUENTA_WEB`, `BREVO_API_KEY`, `CORREO_REMITENTE`): la retirada sin móvil manda un correo con «parar», y sin correo nadie se entera. La web de cuenta y el programa con los arreglos de la revisión (abajo). Y el gancho del G6, si se decide. |
| Qué | `023_dos_pasos.sql` nace con `modo` = `con_factor` (solo a quien ya tiene factor; nadie más nota nada). **Si los dos pasos no se van a encender aún, en la misma vez**: `update identidad.dos_pasos_config set v = '"apagado"' where k = 'modo'`. La `cuenta` del paso 1 ya trae lo de la revisión (G1–G5, G7): no hay que redesplegarla. |
| Comprobar | Una cuenta sin factor entra igual que antes; `dos_pasos_estado` da `paso: ok`. Una cuenta de pruebas con factor: pide el código en la web y en el programa; «Permitir» en el navegador una segunda vez no cierra la cuenta en el programa. |
| Volver atrás | Apagar (inmediato): `update identidad.dos_pasos_config set v = '"apagado"' where k = 'modo'`. Del todo: `023_dos_pasos_down.sql`, que se niega si la 027 sigue puesta (`antes_027_down`: primero `027_down`) o si alguien tiene códigos de recuperación, una retirada o una recuperación en marcha (`hay_recuperaciones`); en la práctica, una vez que alguien tiene códigos solo vale apagar. La `cuenta` desplegada sigue valiendo sin la 023. |
| Probado en local | `tests.test_dos_pasos_sql`, `tests.test_dos_pasos_funcion`, `tests.test_cuenta_e2e` (el recorrido del navegador con el servidor falso, que imita la aprobación automática de Auth). |

Antes de encender, además: `MINIMA_DOS_PASOS` (`licencias/logica.ts`, hoy «1.02.0») = la versión publicada que trae
la entrada con el código; un programa más antiguo recibe «Necesitas PhootFlow 1.02.0 o posterior» (P1). `apagado` abre
también «Permitir» (P2). Una retirada pedida desde una sesión perdida se puede volver a pedir cuando esa sesión lleva un
día sin renovarse (`identidad._sesion_viva`, con `auth.sessions.updated_at`: comprobar en el ensayo que Auth la mueve al
renovar) (P4).

### G6 · Avisar de los intentos con el código (diseñado, sin hacer: lo decide David)

Auth no frena bien a quien prueba códigos del móvil (acepta el de antes y el de después y no recuerda los usados).
Supabase ofrece un gancho, **«MFA verification attempt»** (Auth › Hooks), que recibe cada intento con `user_id`,
`factor_id`, `valid` y la hora, pero **no** la sesión. Propuesta:

1. Una función de Postgres `identidad.mfa_intento(evento jsonb) returns jsonb` (migración nueva, la 029) que cuenta los
   fallos por persona en `public.limites` (como `limite`), apunta `codigo_fallo` en `eventos_seguridad` y, desde el
   quinto fallo en 15 minutos, devuelve `{"decision": "reject", "message": "demasiados intentos"}`. Ojo: un «reject»
   cierra **todas** las sesiones de la persona, también las buenas; por eso solo actúa con fallos seguidos, y se avisa
   por correo (el aviso, desde `cuenta` con `CUENTA_CRON`, que lee los eventos nuevos).
2. David: en el panel, Auth › Hooks › «MFA verification attempt» → tipo Postgres → `identidad.mfa_intento`, y dar
   `execute` a `supabase_auth_admin`. Volver atrás: quitar el gancho en el panel (inmediato) y la 029 con su `_down`.
3. Sin el gancho los dos pasos funcionan; lo que falta es el aviso y el freno en la web a quien ya sabe la contraseña
   (en el programa ya hay tope: 5 intentos cada 5 minutos en `entrar_codigo`).

## Paso 3 · Precios y venta: 016, `tienda`, `pagos` y el webhook

| | |
|---|---|
| Qué | `016_publicar_tarifa.sql` **solo si** se abre la venta (se niega con `tarifa_distinta` si los importes no son los de D-465). Desplegar `tienda` (la acción `prueba` ya responde 410 `sin_prueba`, D-486) y `pagos`; secretos `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET`, `TIENDA_SECRETO`, `TIENDA_WEB`, `TIENDA_ORIGENES`, `TIENDA_AVISO`; en Stripe, el webhook a `/functions/v1/pagos` (lo da de alta David). Publicar la web de cuenta (commit 9b0faad del repo móvil quita «Pruébalo todo 30 días»). |
| Comprobar | Modo de pruebas de Stripe primero: comprar con la tarjeta de prueba, el aviso llega una vez aunque se repita, aparece en «Mis licencias». `accion: prueba` = 410. Las pruebas en marcha siguen hasta su fin. |
| Volver atrás | Redesplegar `tienda` anterior; `016_publicar_tarifa_down.sql` (vuelve a «Próximamente»; lo comprado se queda). Quitar el webhook en Stripe. |

## Paso 4 · Backoffice: 024, 025, 026, `admin` y la web de admin (la 027, después del paso 2)

| | |
|---|---|
| Qué | `024`, `025` y `026` **antes** de desplegar `admin`: la `admin` nueva llama a sus funciones y sin ellas daría 500 en Usuarios, Pagos e Inicio. Secretos `ADMIN_SECRETO`, `ADMIN_ORIGENES`, `CUENTA_WEB`, `BREVO_API_KEY`, `CORREO_REMITENTE`. La web de admin vive en `cuenta.phootflow.com/admin/`: se compilan las dos y se sube **un** ZIP con admin dentro de `/admin/` (paso 11 de arriba). **Sin la 023, la 027 no se aplica**: la ficha dice «Verificación en dos pasos · Todavía no está activada» (sin aviso rojo). |
| La 027 | Cuando la 023 esté (paso 2) y con la 024: aplicar `027_dos_pasos_ayuda.sql`. |
| Comprobar | Entrar con el rol de dueño: Inicio, Usuarios (ficha sin claves), Pagos, Historial. Con la 027: proponer una ayuda con una persona y aprobar con **otra** (la misma da `misma_persona`); llega el correo con «parar». |
| Volver atrás | Rollback de la web, redesplegar `admin` anterior (o quitarla si no había) y luego, en orden inverso, `027_down` (se para si hay retiradas ayudadas en marcha; borra el historial de ayudas), `026_down`, `025_down`, `024_down`. |
| Probado en local | `tests.test_backoffice_funcion` (con la base, el recorrido de la ayuda y su vuelta atrás). |

## Paso 5 · Un solo entorno gratuito: 022 y `licencias` (apagado hasta tener el selector)

| | |
|---|---|
| Qué | Desplegar `licencias` (sin la 022 va como siempre; ya no da la prueba aunque un programa antiguo la pida). Aplicar `022_turnos_gratuitos.sql`: **nace apagada** (`licencias_config.un_entorno` = 0), así que no cambia nada. |
| Encenderlo | Solo cuando el programa publicado traiga el selector enganchado (`entorno_gratuito_ui.pick` en `shell_frame._pick_env`) y `choose_environment`: `update licencias_config set v = '1' where k = 'un_entorno'`. Desde ese momento el token de la gratuita lleva el entorno elegido; quien no ha elegido ve sus módulos cerrados hasta elegir. |
| Comprobar | Apagado: un token de la gratuita igual que hoy (sin `regla`). Encendido, con una cuenta de pruebas: `accion: entorno` PF-PHO → Events abierto en gratuita, Graphics cerrado; un segundo cambio antes de 30 días = 409 `pronto` con la fecha; pagando, ningún gratuito al lado. |
| Volver atrás | Apagar con `un_entorno` = 0 (inmediato, sin perder los turnos). Del todo: `022_turnos_gratuitos_down.sql`, que se para si ya hay turnos (`hay_turnos`). Redesplegar `licencias` anterior solo si hiciera falta (la nueva vale con y sin la 022). |
| Probado en local | `tests.test_licencias_funcion` (sin la 022, apagada y encendida), `tests.test_licencias_sql.TurnosGratuitos022`, `tests.test_pagos_tienda`. |

## Lo que no es de este despliegue

- Programa: publicar una versión con `license.choose_environment`, sin pedir la prueba (5962d73), con la IA que no
  trabaja en módulos cerrados (8626881) y con `programa_vincular` al entrar por el navegador (G2, 6d06ab7). **Antes de encender
  los dos pasos** esa versión tiene que estar publicada y en manos de quien tenga móvil: un programa sin ella no sale
  volviendo a entrar (recibe el aviso de actualizar). Los programas antiguos
  siguen funcionando: piden la prueba y no la reciben.
- Web de cuenta: se publica mañana con el ZIP (lleva e066ccb, 6950a9d y 9b0faad).
- Enganche que hace la sesión de diseño (no se toca aquí): `entorno_gratuito_ui.pick` en `shell_frame._pick_env`
  (`cuenta_codigo_ui.attach` ya está, cuenta_entrar_ui.py:129).
- La web de cuenta aún dice en «Gratis o de pago» que la gratuita trae todos los módulos: cambiarla al encender el
  paso 5, no antes (con la 022 apagada sigue siendo verdad).
