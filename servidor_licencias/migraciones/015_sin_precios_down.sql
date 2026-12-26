-- Deshace la 015: la tarifa 1 de la 012 vuelve a estar publicada (si no hay otra activa) y Photography, Creative y
-- Fashion vuelven a «venta», como los dejó la 012.

begin;

update public.tarifas set activa = true, nota = replace(nota, ' · sin publicar (015)', '')
 where version = 1 and not activa and not exists (select 1 from public.tarifas t where t.activa);

update public.oferta set estado = 'venta'
 where producto in ('PF-PHO', 'PF-CRV', 'PF-FSH') and estado = 'proximamente';

commit;
