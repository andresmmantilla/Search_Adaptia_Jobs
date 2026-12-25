-- 24 dic (P-24.8): «completar con posts» lee de `catalogo_vacantes` los posts activos de la ventana por páginas
-- ordenadas por `id` (`status=eq.active`, `datos->>tipo=eq.post`, `observed_at=gte.…`, `id=gt.…`, `limit 500`). Sin
-- índice para `datos->>'tipo'`, PostgreSQL recorre todo el catálogo por la clave primaria y abre el `datos` de cada fila
-- para descartar las que no son posts; la última página (la vacía que cierra la lectura) lo recorre entero. Con el
-- catálogo actual roza el tope de ~8 s que Supabase da a cada consulta de la API: los fallos llegan a 8–9 s de
-- empezar la lectura, sin reintento de red («ErrorRepositorio» en `ejecutor:334`, 13 de 42 búsquedas del 4 al 24 dic)
-- y ese día nadie recibe posts.
-- Este índice por (tipo, id) deja leer solo los posts y ya en el orden de `id`. Es de expresión y no parcial a
-- propósito: PostgREST manda los valores como parámetros, y un índice parcial solo sirve si el planificador puede
-- probar su condición con esos valores (en un plan genérico no puede); `(datos->>'tipo')` coincide siempre.
-- Solo añade un índice: no toca tablas, columnas, datos, permisos ni funciones.
begin;
create index if not exists catalogo_tipo_id on public.catalogo_vacantes((datos->>'tipo'), id);
analyze public.catalogo_vacantes;
commit;
