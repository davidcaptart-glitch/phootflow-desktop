-- 028 · Sin lectura directa de perfiles, dispositivos y eventos de seguridad (revisión de los dos pasos, G8). SIN APLICAR.
--
-- La 004 dejaba a la persona leer sus filas de public.perfiles, public.dispositivos y public.eventos_seguridad por la
-- API de la base (PostgREST) con cualquier sesión: también con una de solo la contraseña en una cuenta con el segundo
-- paso. Ninguna web ni el programa las leen así (todo pasa por la función `cuenta`, que sí mira el segundo paso), así
-- que se quita esa lectura. Escribir ya estaba denegado. Las reglas (políticas) se quedan: sin el permiso no sirven.
-- No depende de la 023: se puede aplicar sola. No toca la 003 ni `ajustes`. Idempotente.
-- Vuelta atrás: 028_sin_lectura_directa_down.sql.
begin;
revoke select on public.perfiles, public.dispositivos, public.eventos_seguridad from authenticated;
commit;
