-- 015 · LICENSING: encender sin cobrar (26/12/2026). David: «Sin precios aún». Necesita la 012.
-- La tarifa de la 012 lleva importes provisionales: aquí deja de estar publicada (`activa = false`) y todo lo de
-- `oferta` pasa a «Próximamente». Con eso `licencia.tarifa()` da null (la página dice que los precios no están
-- disponibles), `presupuesto` responde no_existe y no se puede comprar (además, sin planes ni Stripe).
-- La prueba gratuita y las licencias nuevas siguen igual: sin tarifa activa usan 30 días y 2 PC (los `coalesce` de
-- la 012 y la 014). No toca la 003 ni `ajustes`. Idempotente. Reversible con 015_sin_precios_down.sql.
-- Para vender: una tarifa nueva con los precios definitivos (admin `tarifa_preparar`) y `oferta` a «venta».

begin;

update public.tarifas set activa = false, nota = nota || ' · sin publicar (015)'
 where version = 1 and activa;

update public.oferta set estado = 'proximamente'
 where producto in ('PF-PHO', 'PF-CRV', 'PF-FSH') and estado = 'venta';

commit;
