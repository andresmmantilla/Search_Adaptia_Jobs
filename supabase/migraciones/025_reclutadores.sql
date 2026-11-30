-- 29 nov (P-20.3, decisión de Oscar): registro PRIVADO de los reclutadores y las empresas que publicaron ofertas
-- válidas en LinkedIn, para seguir sus posts cada día (`buscador/reclutadores.py`). Por autor solo se guarda el enlace
-- público del perfil o de la página de empresa (sin parámetros), el tipo, fechas y cifras: nada del texto del post, ni
-- nombre, ni foto, ni titular. Solo `service_role` (RLS sin políticas): nunca llega al panel ni al navegador, al
-- repositorio, a `trabajo/`, a la rama `publicado` ni a los registros de Actions. Se puede vaciar entera sin romper
-- nada: las búsquedas de posts vuelven a descubrir autores. Aditiva: no toca otras tablas, funciones ni datos.
-- `estado`: 'candidato' (una oferta válida, todavía no se sigue), 'seguido' (se siguen sus posts) o 'baja' (30 días sin
-- ofertas válidas: no se sigue). `por_dia`: {"AAAA-MM-DD": [ofertas válidas, aptas para algún perfil]} de los últimos
-- 30 días. `familias`, `idiomas` y `regiones`: de esas ofertas (ids del mapa de cargos, es/en, «LATAM» o códigos ISO).
begin;
create table if not exists public.reclutadores (
  enlace text primary key check (enlace ~ '^https://www\.linkedin\.com/(in|company)/[^/?#[:space:]]{1,200}/$'),
  tipo text not null check (tipo in ('persona','empresa')),
  estado text not null default 'candidato' check (estado in ('candidato','seguido','baja')),
  alta date not null,
  ultima_oferta date not null,
  seguido_en date,
  por_dia jsonb not null default '{}'::jsonb check (jsonb_typeof(por_dia) = 'object'),
  familias text[] not null default '{}' check (cardinality(familias) <= 10),
  idiomas text[] not null default '{}' check (idiomas <@ array['es','en']::text[]),
  regiones text[] not null default '{}' check (cardinality(regiones) <= 10),
  actualizado_en timestamptz not null default now(),
  check ((tipo = 'empresa') = (enlace like 'https://www.linkedin.com/company/%')),
  check (ultima_oferta >= alta)
);
alter table public.reclutadores enable row level security;
revoke all on public.reclutadores from public, anon, authenticated, service_role;
grant select, insert, update, delete on public.reclutadores to service_role;
-- La API REST ve la tabla nueva sin esperar a que Supabase recargue el esquema por su cuenta.
notify pgrst,'reload schema';
commit;
