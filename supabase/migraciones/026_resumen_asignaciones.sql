-- 1 dic (P-21.34, 12.12 = E-REN V5): «Vacantes» rápida también la 1.ª vez. Cada asignación guarda un resumen de lo
-- que el panel calcula leyendo la descripción (etiquetas de idioma, inglés, años y salario, avisos de funciones, inglés
-- exigido, tipo de contrato y largo del texto) con la huella de la descripción y de las reglas con que se calculó. El
-- panel lee las asignaciones sin `description_full` y usa el resumen solo si la huella sigue igual; si no, lee la
-- descripción y lo calcula como siempre. Aditiva e idempotente:
-- - una columna nueva y opcional (`resumen`, nula por defecto: no reescribe la tabla ni cambia filas existentes);
-- - `huella_descripcion`: campo calculado de PostgREST (md5 de la descripción del catálogo) para comparar sin traerla;
-- - `panel_guardar_resumenes`: guarda varios resúmenes en una sola llamada (solo la columna `resumen`).
-- Las dos funciones son solo para la credencial de servicio; no toca permisos de tablas ni otras funciones.
begin;
alter table public.panel_asignaciones add column if not exists resumen jsonb;

create or replace function public.huella_descripcion(public.catalogo_vacantes) returns text
language sql stable set search_path = '' as $$
  select md5(coalesce($1.description_full, ''))
$$;
revoke all on function public.huella_descripcion(public.catalogo_vacantes) from public, anon, authenticated;
grant execute on function public.huella_descripcion(public.catalogo_vacantes) to service_role;

create or replace function public.panel_guardar_resumenes(p_filas jsonb) returns integer
language sql volatile set search_path = '' as $$
  with nuevas as (
    select x.id, x.resumen from jsonb_to_recordset(coalesce(p_filas, '[]'::jsonb)) as x(id uuid, resumen jsonb)
    where x.id is not null and jsonb_typeof(x.resumen) = 'object'
  ), cambiadas as (
    update public.panel_asignaciones a set resumen = n.resumen from nuevas n
    where a.id = n.id and a.resumen is distinct from n.resumen
    returning 1
  )
  select count(*)::integer from cambiadas
$$;
revoke all on function public.panel_guardar_resumenes(jsonb) from public, anon, authenticated;
grant execute on function public.panel_guardar_resumenes(jsonb) to service_role;

notify pgrst, 'reload schema';
commit;
