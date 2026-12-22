# Cuenta PHOOTFLOW: el recorrido completo, en una página

23-12-2026 · IDENTITY (D-257) · Es una propuesta: no hay nada encendido. Lo encenderá David cuando él diga (§5).
El diseño aprobado está en `PhootFlow Capture Live/docs/15_*` (ID-01…ID-20). Las licencias, la prueba y los pagos son
de `docs/licencias_web.md`. El programa ya está hecho en `cuenta_phootflow.py`.

**Regla de oro.** Nadie que hoy tenga licencia se queda sin entrar. La clave `PF-…` sigue valiendo siempre, con
cuenta o sin ella (ID-04). La cuenta añade cosas (compartir, «Mi cuenta», entrar sin clave), no quita ninguna.

## 1. El camino bueno

| # | Qué hace la persona | Dónde | Qué pasa por dentro |
|---|---|---|---|
| 1 | **Se registra**: correo y contraseña (o «envíame un enlace»), acepta las condiciones y pasa el CAPTCHA | `cuenta.phootflow.com/registro` | Supabase Auth crea el usuario y un perfil `PENDING_VERIFICATION` (ID-03, ID-10, ID-13). Le sale «Te hemos enviado un correo». La respuesta es la misma tanto si el correo ya existía como si no |
| 2 | **Confirma el correo**: abre el enlace | Su correo (Brevo, ID-12) | El perfil pasa a `ACTIVE`. Queda dentro, en «Mi cuenta» |
| 3 | **Entra** las veces siguientes | `cuenta.phootflow.com/entrar` | Con correo y contraseña o con enlace. Con MFA si lo activó |
| 4a | **Ya tenía licencia**: «Añadir una licencia que ya tengo» y pega su clave | Mi cuenta › Licencias | La función `licencias` (acción `vincular`, de LICENSING, migración 005) solo la enlaza si la licencia aún no tiene cuenta. Queda en el historial. Las licencias **no** se enlazan solas por el correo, porque los correos de las licencias antiguas no están verificados |
| 4b | **No tiene licencia**: «Probar 14 días gratis» | Mi cuenta › Licencias (o desde el programa) | `prueba_empezar` (LICENSING, 005): una prueba por cuenta y una por equipo. Sin tarjeta |
| 5 | **Abre PhootFlow** y pulsa «Iniciar sesión con PHOOTFLOW» | El programa: Ajustes › Cuenta, o el diálogo de licencia | Se abre el navegador. Ya tiene la sesión iniciada en la web, así que solo ve «PhootFlow para Windows quiere acceder a tu cuenta» y pulsa **Permitir**. El navegador vuelve al programa por `127.0.0.1` (ID-07, `cuenta_phootflow.sign_in`). En el programa no se escribe ninguna contraseña |
| 6 | Ya está dentro | El programa | El programa da de alta este PC (`registrar_dispositivo`, ID-08) y pide su licencia **con la cuenta** (LICENSING, L4, `licencias` acción `token`). Arranca con sus módulos |
| 7 | **Ve su PC** en «Mis dispositivos» | Mi cuenta › Dispositivos | Ve el nombre del PC, «PhootFlow para Windows», la versión y cuándo se usó por última vez. También qué licencia usa, si la usa. Puede renombrarlo y «Cerrar sesión en este dispositivo» |

**«Mis dispositivos» y «Mis equipos» son una sola lista** (acordado con licencias-web, §4). Cada fila es un
dispositivo de IDENTITY. Si ese PC además ocupa un equipo de la licencia (`equipos.dispositivo_id`, en la 005 de LICENSING), se dice en la
misma fila. Hay dos botones:
- «Cerrar sesión ahí» (IDENTITY): cierra la sesión de ese PC.
- «Liberar el equipo de la licencia» (LICENSING, 3 cada 30 días): además libera el hueco que ocupa en la licencia.

## 2. Los casos feos

| Caso | Qué ve la persona | Qué pasa |
|---|---|---|
| **Correo mal escrito** al registrarse | No llega nada. En «Te hemos enviado un correo» se ve el correo escrito y un enlace «¿Está mal? Vuelve a empezar» | El usuario sin confirmar no puede entrar ni ocupa el correo para siempre: se borra a los 7 días (tarea de la 004). La web avisa antes de enviar si el dominio parece una errata («¿gmial.com?»), sin bloquear |
| **El enlace de confirmación caducó** | «Este enlace ha caducado» y el botón «Enviarme otro» | Se reenvía con el límite de Auth (≈ 1 por minuto). El enlace viejo ya no sirve |
| **Abre el enlace en otro navegador o en el móvil** | «Correo confirmado. Ya puedes entrar» | Confirmar no exige seguir en el mismo navegador |
| **La licencia ya está enlazada a otra cuenta** | «Esta licencia ya pertenece a otra cuenta PHOOTFLOW. Si es tuya, escríbenos» | No se dice a qué cuenta. Pasarla de una cuenta a otra lo hace David desde el backoffice, con motivo y queda auditado (`licencias_web.md` §9.3). La clave sigue funcionando en sus PCs mientras tanto |
| **Clave mal escrita o inventada** | «No encontramos esa licencia» | Igual tanto si no existe como si se ha limitado: tras 20 intentos fallidos por IP en 1 h, 429 sin decirlo (R-24) |
| **Ya tuvo una prueba** (con esta cuenta o en este PC) | «Ya usaste la prueba de 14 días» y el enlace a «Precios» | `prueba_empezar` lo comprueba con bloqueo |
| **Sin conexión** al pulsar «Iniciar sesión» | «No hay conexión con el servidor de cuentas» | El programa sigue como estaba, con su licencia (7 días sin conexión, como hoy). No se pierde nada |
| **Se corta la red con la sesión ya iniciada** | Nada: sigue trabajando | La sesión y la licencia siguen. Se renuevan al volver |
| **Cerrar sesión sin red** | «Has cerrado la sesión en este equipo; se cerrará del todo en el servidor al volver la conexión» | Ya hecho en el programa (`flush_pending`) |
| **Cambio de PC** | En el PC nuevo, «Iniciar sesión». Si la licencia ya llegó a su límite de equipos: «Has llegado al límite de equipos de tu licencia» y el botón «Liberar uno en Mi cuenta» | En «Mis dispositivos» libera el PC viejo. Si el PC viejo ya no existe, se libera desde la web sin él |
| **Formatea el mismo PC** | «Iniciar sesión» otra vez | La huella del equipo no cambia al reinstalar: es el mismo equipo de licencia. Sí es un dispositivo nuevo; el viejo se ve sin usar y se puede quitar |
| **Compró antes de que existieran las cuentas** | Nada cambia. Si quiere, crea su cuenta y hace el paso 4a con su clave | Su licencia de siempre, con su contratación de siempre (las de legado no se tocan). Si perdió la clave: David la busca por su correo antiguo y la enlaza a la cuenta desde el backoffice |
| **Tiene clave y no quiere cuenta** | Nunca se le obliga | «Tengo una clave» sigue en el diálogo de licencia |
| **Entra con la cuenta en un PC que tenía la clave** | «Esta licencia aún no está en tu cuenta: ¿añadirla?» | Si dice que sí, se hace `vincular`. Si dice que no, el PC sigue con la clave |
| **Otra persona en el mismo PC** («Iniciar sesión» con otra cuenta) | Sale de la anterior y entra la nueva | No hereda nada de la anterior (`account_changed`, ya hecho). La licencia sigue la de la cuenta que entra |
| **Olvidó la contraseña** | «Recuperar» en la web y luego un enlace por correo | Tras cambiarla, se cierran las demás sesiones (`tras_recuperacion`) |
| **Cuenta suspendida o en baja** | «Tu cuenta PHOOTFLOW no está activa» | Su licencia con clave sigue funcionando. Lo de la cuenta (compartir, Mi cuenta) no |
| **Robo del PC** | Desde otro sitio, «Mis dispositivos» › «Cerrar sesión ahí» o «Cerrar sesión en todos» | La sesión de ese PC deja de valer en la siguiente renovación (≤ 1 h). Además, liberar el equipo de la licencia |
| **Correo de confirmación en spam** | «¿No te llega? Mira en spam o en promociones» y «Enviarme otro» | Dominio propio con SPF, DKIM y DMARC (anexo de Brevo) |

## 3. Qué es de quién

| Pieza | Dueño | Dónde |
|---|---|---|
| Registro, confirmar, entrar, recuperar, perfil, dispositivos, seguridad, baja | IDENTITY | Supabase Auth + 004 + función `cuenta` + web `cuenta.phootflow.com` |
| Enlazar una clave, prueba de 14 días, licencias, equipos, comprar, facturas | LICENSING (licencias-web) | 005, 008, funciones `licencias` y `tienda` |
| Organizaciones, miembros, asientos | COLLABORATION y LICENSING | 006, 009 |
| Programa: iniciar sesión, este PC, persona activa | IDENTITY | `cuenta_phootflow.py` (hecho) |
| Programa: licencia con la cuenta | LICENSING | `license.py` + `licencias` acción `token` (L4) |

## 4. «Mi cuenta» sin duplicar (propuesta a licencias-web)

Una sola web, `cuenta.phootflow.com`, y cada sección pide sus datos a su dueño:
- **Perfil, Seguridad, Privacidad y baja**: IDENTITY, con la función `cuenta`.
- **Licencias** (las mías, añadir una clave, prueba, cambiar de plan, facturas): LICENSING, con `tienda` y `licencias`.
- **Dispositivos**: lista de IDENTITY. Cada fila dice si ocupa un equipo de licencia, y «Liberar» es de LICENSING
  (`tienda`).

IDENTITY hace el armazón de la web (entrar, menú, estilo) y sus secciones. Licencias-web hace las suyas dentro del
mismo armazón.

## 5. Para encenderlo

Lo que tendrá que hacer David, paso a paso, con lo que cuesta cada cosa: `docs/hoja_de_ruta/identity_encender.md`
(lo escribo al final de esta tanda).
