-- 026 · Backoffice ampliado, pieza 3 (D-492): Inicio. Lo que pide atención, arriba, y «así va», en una sola consulta.
-- Solo lee. La función `admin` quita las partes que el papel de quien mira no puede ver.
-- `avisos_stripe` = cuántos avisos de Stripe han llegado y el último: con 0, la función `pagos` aún no recibe nada y los
-- recuentos de pagos no son reales (la pantalla lo dice en lugar de enseñar un cero).
-- Necesita la 003, 004, 008, 011 y 025. No toca la 003 ni `ajustes`. Idempotente.
-- Reversible con 026_backoffice_inicio_down.sql. NO APLICADA: la aplica David cuando él lo diga.

begin;

create or replace function licencia.admin_inicio() returns jsonb
language sql stable security definer set search_path = '' as $$
    with pagos as (select * from licencia.admin_pagos_base())
    select jsonb_build_object(
        'impagos', (select jsonb_build_object('n', count(*), 'primero', min(gracia_hasta))
                      from pagos where vista = 'impago'),
        'disputas', (select jsonb_build_object('n', count(*), 'desde', min(disputa))
                       from pagos where disputa is not null and estado not in ('canceled', 'incomplete_expired')),
        -- avisos que no se han podido procesar (o llevan más de una hora esperando)
        'avisos_atascados', (select jsonb_build_object('n', count(*), 'desde', min(recibido))
                               from public.pagos_eventos
                              where procesado is null and (error is not null or recibido < now() - interval '1 hour')),
        'avisos_stripe', (select jsonb_build_object('n', count(*), 'ultimo', max(recibido)) from public.pagos_eventos),
        -- cuentas que han pedido borrarse: se borran solas en `baja_efectiva` (la persona puede pararlo hasta entonces)
        'borrados', (select jsonb_build_object('n', count(*), 'primero', min(baja_efectiva))
                       from public.perfiles where estado = 'DEACTIVATION_PENDING'),
        'invitaciones', (select jsonb_build_object('n', count(*), 'primera', min(caduca))
                           from public.founder_invitaciones
                          where estado = 'pendiente' and caduca > now() and caduca < now() + interval '7 days'),
        'asi_va', jsonb_build_object(
            'cuentas', (select count(*) from auth.users),
            'de_pago', (select count(distinct licencia) from pagos where vista in ('al_dia', 'impago')
                                                                     or (vista = 'cancelado' and periodo_fin > now())),
            'nuevas_7', (select count(*) from auth.users where created_at > now() - interval '7 days'),
            'al_dia', (select count(*) from pagos where vista = 'al_dia'),
            'impago', (select count(*) from pagos where vista = 'impago'),
            'se_van', (select count(*) from pagos where cancelar_al_final and estado in ('active', 'trialing')
                                                  and coalesce(devuelto_cent, 0) = 0)))
$$;

revoke all on function licencia.admin_inicio() from public, anon, authenticated;
grant execute on function licencia.admin_inicio() to service_role;

commit;
