# IDENTITY · lo que tiene que hacer David para encender la cuenta PHOOTFLOW

Estado (22-12-2026): todo está escrito y probado en local, **nada está encendido**. Migración
`servidor_licencias/migraciones/004_identidad.sql` (+ `_down`), función `servidor_licencias/functions/cuenta/`, cliente
del escritorio `cuenta_phootflow.py` + Ajustes › Cuenta (`cuenta_ui.py`; apagado sin `server` en `cuenta.json`), web de
cuenta `PhootFlow-Mobile/apps/cuenta` (maquetas aprobadas, D-261) y recorrido completo probado contra un servidor
simulado (`tests/test_cuenta_e2e.py`, capturas en `docs/maquetas/identity/web/`).

Cada paso lo hace David (o lo autoriza paso a paso). Ninguno toca la 003 ni la tabla `ajustes`.

Precios y límites **comprobados hoy, 22-12-2026**, en las páginas oficiales que se citan. Lo que no se ha podido leer
lo dice.

## Lo que cuesta

| Pieza | Para empezar | Cuándo sube | Fuente |
|---|---|---|---|
| Supabase (proyecto `phootflow`, ya existe) | **0 $** (Free: 50 000 usuarios activos al mes, 500 000 llamadas a funciones, 500 MB de base) | **25 $/mes** (Pro) con el primer cliente de pago (ES-22). Ojo: en Free el proyecto **se pausa tras 1 semana sin uso** | supabase.com/pricing |
| Servidor OAuth de Supabase (entrar desde el programa) | Incluido en todos los planes, **en beta** | — | docs/guides/auth/oauth-server |
| Correo (Brevo, ID-12) | **0 €**: 300 correos al día; transaccional y SMTP incluidos en todos los planes; lleva el sello «Sent with Brevo» | Quitar el sello: **8,10 €/mes**; plan Starter desde **7 €/mes** (5 000 correos al mes) | brevo.com/pricing |
| CAPTCHA (Cloudflare Turnstile) | **0**: sin límite de comprobaciones, hasta 20 widgets | — | developers.cloudflare.com/turnstile/plans |
| Web `cuenta.phootflow.com` (Cloudflare Pages) | **0**: 500 compilaciones al mes, 100 dominios por proyecto | — | developers.cloudflare.com/pages/platform/limits |
| Dominio propio para Supabase Auth | No hace falta | 10 $/mes por dominio, solo en Pro (opcional) | supabase.com/pricing |

**Total para empezar: 0 €/mes** (con el sello de Brevo en los correos) **u 8,10 €/mes** sin él. Con el primer cliente de pago,
25 $/mes más por Supabase Pro, que ya estaba previsto para LICENSING.

## Antes de tocar nada: dos decisiones de David

1. **Plazo de la baja** (ID-11): días entre pedir la baja y borrar. Sin él, «Dar de baja» responde «pendiente» (la
   función lo lee de `CUENTA_BAJA_DIAS`).
2. **Sello de Brevo**: dejarlo (0 €) o quitarlo (8,10 €/mes).

(Las maquetas ya están aprobadas: D-261.) El plazo de la baja tampoco sale en la web hasta que se decida: la constante
`BAJA_DIAS` de `apps/cuenta/src/paginas/micuenta.tsx` está en `null` y la pantalla dice «un tiempo».

## Hecho en el proyecto real (26/12/2026, D-455: sin proyecto de pruebas)

- Pasos 2 (la clave ya era ES256), 3 (la 004), 4 (`identidad` expuesto), 5 (correo confirmado, contraseña de 10, Site URL y
  Redirect URLs) y 8 (servidor OAuth, sin registro automático de aplicaciones, y «PhootFlow para Windows», pública).
- Comprobado contra el servidor: **la dirección de vuelta tiene que ser exacta**; un puerto sin registrar da 400. Por eso el
  programa usa `cuenta_phootflow.PORTS` (47821, 47822 y 47823, los registrados) y el identificador va en `cuenta.json`:
  `"client_id": "1966ab9e-c2b5-4772-b878-20562c98ba73"` (es público, no un secreto).
- Baja: 30 días (D-457): `BAJA_DIAS` de la web ya está; falta el secreto `CUENTA_BAJA_DIAS=30` al desplegar la función.
- DNS de phootflow.com (DonDominio): MX, DKIM y verificación de Zoho; SPF `v=spf1 include:zohomail.eu
  include:spf.dondominio.com ~all`. **Al añadir Brevo no se crea otro SPF**: se cambia ese. Remitente: `cuenta@phootflow.com`.
- 6 hecho: Brevo (dominio autenticado, SMTP guardado) y los cuatro correos en español, aprobados por David
  (`PhootFlow-Mobile/apps/cuenta/correos`). **Envío real probado el 26/12/2026.** Brevo exige verificar un teléfono
  para crear la clave SMTP y se ha quitado el bloqueo de IP para SMTP (Supabase no tiene IP fija). **La clave SMTP caduca el
  26/12/2027:** antes hay que crear otra y guardarla en Supabase, o dejan de salir los correos.
- 7: widget «PhootFlow cuenta» creado en la cuenta de Cloudflare de David (clave pública `0x4AAAAAAHCWuht8aJZmk6Os`) y
  código de la web hecho: Supabase pide el CAPTCHA también al entrar, recuperar, reenviar y en el enlace mágico.
  Clave secreta guardada por David; comprobado que el servidor rechaza lo que llega sin CAPTCHA.
- 9: función `cuenta` desplegada (v1) con `CUENTA_ORIGENES`, `CUENTA_BAJA_DIAS=30` y `CUENTA_SIN_CONFIRMAR_DIAS=7`.
  `CUENTA_SECRETO` y `CUENTA_CRON`, puestos por David (`python tools/claves_cuenta.py` las crea y las copia).
  `verify_jwt` deja pasar peticiones con solo la clave pública, así que la función comprueba ella la firma
  (`Deps.verificar`). **`tienda` y `admin` leen el token sin comprobarlo: ponerles lo mismo antes de desplegarlas.**
- 11: web publicada en Cloudflare Pages, proyecto `phootflow-cuenta`, por **subida directa** (ZIP de `dist`; cada cambio
  hay que volver a subirlo) y CNAME `cuenta` → `phootflow-cuenta.pages.dev` en DonDominio.
- 12, a medias: primera cuenta real creada y confirmada en la web. El programa se conecta en un PC con
  `python tools/conectar_cuenta.py` (`cuenta.json` lleva `server`, `client_id`, `web` y `anon`, la clave pública que
  Supabase pide en `/user` y `/logout`; el servidor simulado no la pedía).
- 10: tarea `phootflow-limpiar-cuentas` creada (pg_cron + pg_net, cada hora al minuto 17). Lee el secreto `cuenta_cron` de
  Vault; sin él no llama a nada. Lo pega David (`python tools/claves_cuenta.py --cron`). Para quitarla:
  `select cron.unschedule('phootflow-limpiar-cuentas')`.
- Falta: el botón en phootflow.com, las páginas `phootflow.com/condiciones` y `/privacidad` (el registro las enlaza y hoy
  dan 404: hacen falta antes de abrir el registro a otros), 12 (prueba entera) y 13 (publicar).

## Riesgo encontrado al comprobar, antes de encender

**Supabase exige que la dirección de vuelta coincida exacta, sin comodines**. El programa vuelve a
`http://127.0.0.1:<puerto libre>/callback` (RFC 8252: el puerto cambia cada vez). Hay que comprobar en el proyecto de
pruebas si Supabase acepta cualquier puerto en 127.0.0.1. Si no lo acepta, el cliente pasa a un puerto fijo de una
lista corta (los tres registrados) y se cambia en `cuenta_phootflow.py`. Es un cambio pequeño y no hay que tocar la base.
Además, Supabase **genera** el identificador del cliente: el que dé va en `cuenta.json` (`client_id`), no el
`phootflow-desktop` fijo de ahora.

## Paso a paso

Hacerlo primero en un proyecto de pruebas (`phootflow-pruebas`, el que ya prevé licencias-web para L2) y luego en
`phootflow`.

1. **Copia de seguridad.** Panel de Supabase › Database › Backups (en Free no hay copias diarias: exportar a mano con
   `pg_dump` o desde el panel). La copia de la clave de firma de `ajustes` la guarda David a mano, como siempre.
2. **Claves de firma asimétricas.** Authentication › JWT Keys (Signing Keys): pasar a una clave asimétrica (ES256 o
   RS256). La necesita el servidor OAuth para dar tokens de identidad (con HS256 falla, dice la documentación).
   Comprobar después que la función `licencias` sigue respondiendo (es `verify_jwt = false`, no le afecta).
3. **Aplicar la 004.** SQL Editor › pegar `004_identidad.sql` › Run. Es una transacción: o entra entera o no entra.
   Para deshacer, `004_identidad_down.sql` (borra perfiles, dispositivos y eventos; no toca usuarios ni licencias).
4. **Exponer el esquema `identidad`** a la API: Settings › API › Exposed schemas › añadir `identidad`. Solo puede
   ejecutar sus funciones la clave de servicio (salvo `activa` y `perfil_publico`): lo fijan los `grant` de la 004.
5. **Auth, ajustes generales** (Authentication › Sign In / Providers y URL Configuration):
   - Correo y contraseña activado, **confirmar el correo** activado, contraseña de al menos 10 caracteres.
   - Site URL: `https://cuenta.phootflow.com`. Redirect URLs: `https://cuenta.phootflow.com/**`.
   - Google y Apple: apagados (ID-03).
6. **Correo con Brevo**:
   1. Crear la cuenta de Brevo (gratis) con un correo de PhootFlow.
   2. Autenticar el dominio `phootflow.com` en Brevo: los registros DNS (SPF, DKIM y DMARC) que muestre Brevo se añaden
      donde esté el DNS de `phootflow.com`. **Cambiar el DNS de phootflow.com lo decide David.** No he podido abrir
      hoy la ayuda de Brevo (responde 403 a la consulta automática): los registros exactos, los que diga su panel.
   3. Brevo › SMTP & API: crear una clave SMTP. Servidor y puerto, los de esa pantalla (no los he podido confirmar hoy).
   4. Supabase › Authentication › Emails › SMTP Settings: activar el SMTP propio con servidor, puerto, usuario, esa
      clave y remitente `cuenta@phootflow.com` (o el que elija David). Al activarlo, Supabase permite 30 correos por
      hora (sin SMTP propio, solo 2). Se puede subir en Authentication › Rate Limits.
   5. Plantillas de correo (confirmar, enlace mágico, recuperar, cambio de correo) en español, con los textos de
      `15_IDENTITY_EMAIL_PROVIDERS.md`.
7. **CAPTCHA**: crear un widget de Turnstile en Cloudflare (gratis) para `cuenta.phootflow.com`; en Supabase ›
   Authentication › Bot and Abuse Protection › Enable CAPTCHA protection › Turnstile › clave secreta. La clave pública
   va en la web (`VITE_TURNSTILE_SITE`). **Falta código**: hoy la web deja el hueco del CAPTCHA y manda un testigo de
   relleno; con Turnstile activado en Supabase, el registro fallaría hasta poner el widget (cargar su script de
   `challenges.cloudflare.com` en la página de registro, sin paquete npm). Hacerlo justo antes de este paso.
8. **Servidor OAuth** (entrar desde el programa): Authentication › OAuth Server › activar; ruta de autorización
   `/oauth/consent` (la pantalla «Permitir» de la web). Authentication › OAuth Apps › Add a new client:
   «PhootFlow para Windows», **público** (sin secreto), dirección de vuelta `http://127.0.0.1/callback` (ver el riesgo de
   arriba). Apuntar el identificador que dé Supabase.
9. **Desplegar la función `cuenta`** con `verify_jwt = true` (desde el panel, Edge Functions › Deploy, o con la CLI de
   Supabase). Secretos (Edge Functions › Secrets; nunca en el repositorio ni en el chat):
   - `CUENTA_SECRETO`: 32 bytes al azar en hexadecimal (se puede generar con
     `python -c "import secrets; print(secrets.token_hex(32))"`).
   - `CUENTA_ORIGENES`: `https://cuenta.phootflow.com`
   - `CUENTA_BAJA_DIAS`: el plazo de la decisión 1.
   - `CUENTA_CRON`: otros 32 bytes al azar.
   - `CUENTA_SIN_CONFIRMAR_DIAS`: `7`.
10. **Limpieza diaria**: Integrations › Cron › nueva tarea diaria que haga POST a `/functions/v1/cuenta` con
    `{"accion": "limpiar"}` y la cabecera `X-Cron-Secreto: <CUENTA_CRON>`. Borra los registros sin confirmar tras 7 días y las cuentas cuya baja venció, y vacía la cola de archivos de Storage que dejan (`identidad.archivos_por_borrar`, 200 por vuelta; lo que Storage no quita se reintenta). Conviene cada hora.
    Incluido en el plan.
11. **Web de cuenta** (`PhootFlow-Mobile/apps/cuenta`, hecha): proyecto de Cloudflare Pages conectado a
    `PhootFlow-Mobile` (gratis), directorio raíz `apps/cuenta`, orden `npm run build` (en el monorepo: `npm ci` en la
    raíz antes), salida `dist`. Variables de compilación (no son secretas, van en el JavaScript): `VITE_CUENTA_SERVER` =
    `https://<proyecto>.supabase.co`, `VITE_CUENTA_ANON` = la clave publicable (anon) del proyecto, `VITE_TURNSTILE_SITE`
    = la clave pública de Turnstile. `public/_redirects` ya hace que todas las rutas sirvan la página y `public/_headers`
    impide meterla en un marco. Dominio `cuenta.phootflow.com` (un registro CNAME en el DNS de `phootflow.com`: lo
    decide David). En Supabase › Authentication › URL Configuration: Site URL `https://cuenta.phootflow.com` y, en
    Redirect URLs, `https://cuenta.phootflow.com/**` (vuelta de confirmar, enlace mágico y recuperar).
    En el programa, `cuenta.json` lleva además `web` = `https://cuenta.phootflow.com` (los enlaces «Crear una cuenta» y
    «Mi cuenta» de Ajustes).
12. **Prueba de punta a punta** en el proyecto de pruebas: registrarse, confirmar, entrar en la web, entrar desde el
    programa (`%APPDATA%\PhootFlow\cuenta.json` con `server` y `client_id`), ver el PC en «Dispositivos», cerrarle la
    sesión desde la web y comprobar que el programa lo nota. Luego, los pasos 1–11 en `phootflow`.
13. **Encender en el programa**: hasta que se publique una versión que traiga `server` por defecto, la cuenta sigue
    apagada para todos. Esa publicación también la decide David.

## Qué se ha probado y qué no

- Probado en local, de punta a punta: la web compilada en Edge sin ventana + el programa de verdad contra un servidor
  simulado con la forma de Supabase Auth, `cuenta` y `tienda` (`tests/test_cuenta_e2e.py`: registro, confirmar, salir y
  entrar, recuperar, «Permitir», ver el PC en Dispositivos, cerrarle la sesión y que el programa lo note; también el
  teclado). Licencias y los equipos de la licencia, con datos simulados: lo de verdad es de licencias-web (su 005).
- Probado en local: la 004 sobre Postgres 16 en Docker (WSL) con un sustituto mínimo de `auth` (13 pruebas: aplicar dos
  veces, deshacer sin tocar `ajustes` ni `licencias`, disparadores, RLS, dispositivos, límites, baja); la lógica de la
  función con Node (14 pruebas) y la función llamando de verdad a la 004 (1); el cliente del escritorio contra un
  servidor falso (68 pruebas, con dos procesos de verdad).
- No se puede probar así: el Supabase de verdad (GoTrue, su `auth.sessions` y los tokens de renovación reales, el
  servidor OAuth en beta, si acepta cualquier puerto en 127.0.0.1), `verify_jwt` de la plataforma, el entorno de Deno,
  los correos de Brevo, Turnstile y PostgREST. Eso es la prueba del paso 12.
- Pendiente aparte: sanear la foto de perfil (quitar EXIF) necesita una librería de imágenes en la función. Antes de
  instalar nada, preguntar con nombre, licencia y tamaño.
