-- Deshace la 016: vuelve a como la dejó la 015 (sin tarifa publicada ni nada a la venta). Lo ya comprado no cambia:
-- las contrataciones guardan su composición y su plan.

begin;

update public.tarifas set activa = false,
       nota = replace(nota, ' · publicada (016, D-465)', '') || ' · sin publicar (015)'
 where version = 1 and activa;

update public.oferta set estado = 'proximamente'
 where producto in ('PF-PHO', 'PF-CRV', 'PF-FSH') and estado = 'venta';

commit;
