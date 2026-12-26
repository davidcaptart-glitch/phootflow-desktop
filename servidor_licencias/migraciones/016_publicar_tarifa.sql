-- 016 · LICENSING: abrir la venta con la tarifa confirmada (D-465: 12,95 € al mes por familia, 4,95 € por espacio,
-- 43 € la suite completa; descuentos 2 = −10 %, 3 = −30 %, anual = 10 meses, prueba de 30 días y 2 PC, D-273/D-274).
-- Necesita la 015. No toca la 003 ni `ajustes`. Idempotente. Reversible con 016_publicar_tarifa_down.sql.
-- NO APLICADA: se aplica el día que se abra la venta (o en un proyecto de pruebas para la compra de prueba), con el sí
-- de David. Antes de comprar hace falta además «Preparar los precios de la tarifa» en el backoffice (crea los productos
-- y precios de Stripe de cada cesta).
--
-- La tarifa 1 de la 012 ya tiene esos números: se vuelve a publicar. Si alguien la hubiera cambiado, no se publica
-- nada y la migración falla (`tarifa_distinta`): los importes se comprueban aquí, no se suponen.
-- Lo que se pone a la venta es lo mismo que dejó la 012: Photography, Creative y Fashion. 3D Design, Completo y los
-- espacios siguen «Próximamente» (cambiarlos es otra decisión).

begin;

do $$
declare t public.tarifas;
begin
    select * into t from public.tarifas where version = 1;
    if not found or t.moneda <> 'EUR' or t.familia_cent <> 1295 or t.espacio_cent <> 495 or t.completo_cent <> 4300
       or t.descuentos <> '{"2": 10, "3": 30}'::jsonb or t.meses_anual <> 10 or t.prueba_dias <> 30 or t.pcs <> 2 then
        raise exception 'tarifa_distinta';
    end if;
    if exists (select 1 from public.tarifas x where x.activa and x.version <> 1) then
        raise exception 'otra_tarifa_activa';
    end if;
end $$;

update public.tarifas set activa = true, nota = replace(nota, ' · sin publicar (015)', '') || ' · publicada (016, D-465)'
 where version = 1 and not activa;

update public.oferta set estado = 'venta'
 where producto in ('PF-PHO', 'PF-CRV', 'PF-FSH') and estado = 'proximamente';

commit;
