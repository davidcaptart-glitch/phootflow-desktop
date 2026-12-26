-- 020: leer un contador de límites sin sumarle (lo usa «entrar» de la función `cuenta`, D-466).
-- «entrar» se salta el CAPTCHA (llama a Auth con la clave de servicio). Para que nadie pruebe una contraseña contra
-- muchos correos cambiando de IP, hay un tope de FALLOS para todo el proyecto: antes de probar se mira (sin sumar) y
-- solo los fallos lo suman (con identidad.limite), así que las entradas correctas no lo gastan.
-- Solo la función `cuenta` (rol de servicio) la puede llamar. No cambia ninguna tabla.

begin;

create or replace function identidad.limite_ver(clave text, segundos integer) returns integer
language sql stable security definer set search_path = '' as $$
    select coalesce((select l.n from public.limites l
                      where l.clave = limite_ver.clave
                        and l.ventana = to_timestamp(floor(extract(epoch from now()) / segundos) * segundos)), 0)
$$;

revoke all on function identidad.limite_ver(text, integer) from public, anon, authenticated;
grant execute on function identidad.limite_ver(text, integer) to service_role;

commit;
