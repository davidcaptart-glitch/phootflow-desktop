# Orden de despliegue de LICENSING e IDENTITY (para hacerlo con David)

Estado de la base real (lo dio la coordinación el 29/12/2026): **004, 005, 008, 010–015, 017–019 y 021** aplicadas;
**faltan 016, 020, 022, 023, 024, 025, 026 y 027**. Nada de esto se ha aplicado ni desplegado: cada paso, con el sí
de David en ese momento. Nunca se toca la 003 ni la tabla `ajustes`. Las claves (Stripe, Brevo, secretos) las pone
David en el panel de Supabase: no pasan por ningún mensaje ni registro.

Antes de empezar: una copia de la base (el repo privado de copias o la exportación del panel) y
`list_migrations` / `list_edge_functions` para ver que el punto de partida es ese.

Regla para volver atrás: **primero la función** (volver a desplegar la versión anterior, que Supabase guarda), **luego
la migración** con su `_down.sql`. Cada `_down` se para solo si hay datos que perdería (lo dice abajo).

## Paso 1 · Que entrar con contraseña funcione: 020 y la función `cuenta`

| | |
|---|---|
| Qué | Aplicar `020_limite_ver.sql`. Después, desplegar `cuenta` y poner `SUPABASE_ANON_KEY` en sus secretos. |
| Por qué en este orden | La `cuenta` nueva usa `limite_ver` (020) para el tope de intentos. **Sin la 020 ya no se rompe**: responde 409 `entrar_no_disponible` y el programa manda al navegador (con CAPTCHA) en lugar de dar «sin conexión». Pero sin la 020 nadie entra con contraseña desde el programa. |
| Comprobar | Entrar en el programa con una cuenta de pruebas y una contraseña mala: «contraseña incorrecta» (401), no «sin conexión». Con la buena, dentro. El panel de registros de `cuenta` sin 500. |
| Volver atrás | Redesplegar la `cuenta` anterior; `020_limite_ver_down.sql` (sin datos que perder: el tope vuelve a contar desde cero). |
| Probado en local | `tests.test_cuenta_funcion.CuentaContraLaBaseReal` (la base de hoy y la de hoy + 020/023) y `tests.test_identidad_sql`. |

## Paso 2 · Dos pasos (23) y su ayuda (27): solo cuando se vaya a encender

| | |
|---|---|
| Qué | `023_dos_pasos.sql` (nace con `modo` = `con_factor`: solo a quien ya tiene factor; nadie más nota nada). La 027 necesita la 023 **y la 024** (permisos del backoffice): va en el paso 4. |
| Comprobar | Una cuenta sin factor entra igual que antes. `dos_pasos_estado` da `paso: ok`. Una cuenta de pruebas con factor: pide el código. |
| Volver atrás | `023_dos_pasos_down.sql`: se para si hay recuperaciones (retiradas) en marcha (`hay_recuperaciones`). La `cuenta` desplegada sigue valiendo sin la 023 (todo como antes). |

## Paso 3 · Precios y venta: 016, `tienda`, `pagos` y el webhook

| | |
|---|---|
| Qué | `016_publicar_tarifa.sql` **solo si** se abre la venta (se niega con `tarifa_distinta` si los importes no son los de D-465). Desplegar `tienda` (la acción `prueba` ya responde 410 `sin_prueba`, D-486) y `pagos`; secretos `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET`, `TIENDA_SECRETO`, `TIENDA_WEB`, `TIENDA_ORIGENES`, `TIENDA_AVISO`; en Stripe, el webhook a `/functions/v1/pagos` (lo da de alta David). Publicar la web de cuenta (commit 9b0faad del repo móvil quita «Pruébalo todo 30 días»). |
| Comprobar | Modo de pruebas de Stripe primero: comprar con la tarjeta de prueba, el aviso llega una vez aunque se repita, aparece en «Mis licencias». `accion: prueba` = 410. Las pruebas en marcha siguen hasta su fin. |
| Volver atrás | Redesplegar `tienda` anterior; `016_publicar_tarifa_down.sql` (vuelve a «Próximamente»; lo comprado se queda). Quitar el webhook en Stripe. |

## Paso 4 · Backoffice: 024, 025, 026, 027, `admin` y la web de admin

| | |
|---|---|
| Qué | `024`, `025`, `026` y (con la 023 ya puesta) `027`, **antes** de desplegar `admin`: la `admin` nueva llama a sus funciones y sin ellas daría 500 en Usuarios, Pagos, Inicio y Ayuda con los dos pasos. Secretos `ADMIN_SECRETO`, `ADMIN_ORIGENES`, `BREVO_API_KEY`, `CORREO_REMITENTE`. Publicar la web de admin. |
| Comprobar | Entrar con el rol de dueño: Inicio, Usuarios (ficha sin claves), Pagos, Historial. Ayuda con los dos pasos: proponer con una persona y aprobar con **otra** (la misma da `misma_persona`); llega el correo con «parar». |
| Volver atrás | Redesplegar `admin` anterior y luego, en orden inverso, `027_down` (se para si hay retiradas ayudadas en marcha), `026_down`, `025_down`, `024_down`. |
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

- Programa: publicar una versión con `license.choose_environment`, sin pedir la prueba (5962d73), y con la IA que no
  trabaja en módulos cerrados (8626881). Los programas antiguos siguen funcionando: piden la prueba y no la reciben.
- Enganches que hace la sesión de diseño (no se tocan aquí): `entorno_gratuito_ui.pick` en `shell_frame._pick_env`,
  y `cuenta_codigo_ui.attach(self)` al final de `cuenta_entrar_ui.LoginForm.__init__` (el código de los dos pasos).
- La web de cuenta aún dice en «Gratis o de pago» que la gratuita trae todos los módulos: cambiarla al encender el
  paso 5, no antes (con la 022 apagada sigue siendo verdad).
