"""SQL 027 (P-24.8): «completar con posts» lee los posts activos de la ventana por páginas ordenadas por `id`. En
PostgreSQL real comprueba que esa lectura (como la pide PostgREST, con los valores como parámetros y también con un plan
genérico) usa el índice `catalogo_tipo_id` en vez de recorrer todo el catálogo, y que `paginar` trae todos los posts
de la ventana sin perder ni repetir ninguno. Solo PostgreSQL local aislado y datos ficticios."""
import json
import os
from uuid import uuid4

import psycopg
from psycopg import sql

from buscador import migraciones
from panel.repositorio import paginar

INDICE = "catalogo_tipo_id"
VACANTES, CADA_POST = 20_000, 25  # 800 posts entre 20.000 vacantes (las demás sin `tipo`, como en el catálogo real)
CONSULTA = ("select id, datos, description_full, observed_at from public.catalogo_vacantes "
            "where status = %s and datos->>'tipo' = %s and observed_at >= %s::timestamptz "
            "and (%s::text is null or id > %s::text) order by id limit %s")


def _pedir_sql(c):
    """Lo mínimo de PostgREST para la lectura de `_posts`: `eq.`, `gte.`, `gt.` sobre `id`, `order=id` y `limit`."""
    def pedir(metodo, ruta, params):
        assert metodo == "GET" and ruta == "catalogo_vacantes" and params["order"] == "id"
        assert params["status"] == "eq.active" and params["datos->>tipo"] == "eq.post"
        desde = params.get("id", "").removeprefix("gt.") or None
        filas = c.execute(CONSULTA, ("active", "post", params["observed_at"].removeprefix("gte."), desde, desde,
                                     params["limit"])).fetchall()
        return [{"id": i, "datos": d, "description_full": t, "observed_at": o.isoformat()} for i, d, t, o in filas]
    return pedir


def main():
    if os.environ.get("ADAPTIA_PRUEBA_SQL") != "true" or os.environ.get("PGHOST", "127.0.0.1") not in {"127.0.0.1", "localhost"}:
        raise SystemExit("Solo PostgreSQL local aislado")

    def conectar(db="postgres"):
        return psycopg.connect(host="127.0.0.1", port=os.environ.get("PGPORT", "5432"), user="postgres",
            password=os.environ.get("PGPASSWORD", "prueba-migraciones"), dbname=db, autocommit=True)
    nombre = "adaptia_posts_" + uuid4().hex
    with conectar() as c:
        for rol in ("anon", "authenticated", "service_role"):
            if not c.execute("select 1 from pg_roles where rolname=%s", (rol,)).fetchone():
                c.execute(sql.SQL("create role {} {}").format(sql.Identifier(rol),
                    sql.SQL("bypassrls") if rol == "service_role" else sql.SQL("")))
        c.execute(sql.SQL("create database {}").format(sql.Identifier(nombre)))
    try:
        with conectar(nombre) as c:
            with c.transaction():
                migraciones.aplicar(c, migraciones.descubrir())
            assert c.execute("select to_regclass(%s)", ("public." + INDICE,)).fetchone()[0], "Falta el índice de 027"
            # Datos ficticios: 1 de cada 25 es un post (las vacantes no llevan `tipo`, como en el catálogo real); la mitad de los posts dentro de la ventana de 30 días.
            c.execute("""
                insert into public.catalogo_vacantes(id, datos, description_full, observed_at, status)
                select lpad(to_hex(g), 16, '0'),
                       jsonb_build_object('titulo', 'Cargo ficticio ' || g, 'relleno', repeat('x', 3000))
                       || case when g %% %s = 0 then '{"tipo": "post"}'::jsonb else '{}'::jsonb end,
                       repeat('descripción ficticia ', 50),
                       now() - make_interval(days => (g / %s) %% 60),
                       case when g %% 7 = 0 then 'closed' else 'active' end
                from generate_series(1, %s) g""", (CADA_POST, CADA_POST, VACANTES))
            c.execute("analyze public.catalogo_vacantes")
            desde = c.execute("select (now() - interval '30 days')::date::text").fetchone()[0]
            esperados = c.execute("select count(*) from public.catalogo_vacantes where status = 'active' and "
                                  "datos->>'tipo' = 'post' and observed_at >= %s::timestamptz", (desde,)).fetchone()[0]
            assert esperados > 100, esperados
            # 1) El plan de la primera página y de una siguiente usa el índice, también con un plan genérico.
            #    Como PostgREST: los valores van como parámetros de una sentencia preparada.
            c.execute("prepare primera(text, text, timestamptz, int) as select id, datos, description_full, "
                      "observed_at from public.catalogo_vacantes where status = $1 and datos->>'tipo' = $2 and "
                      "observed_at >= $3 order by id limit $4")
            c.execute("prepare siguiente(text, text, timestamptz, text, int) as select id, datos, description_full, "
                      "observed_at from public.catalogo_vacantes where status = $1 and datos->>'tipo' = $2 and "
                      "observed_at >= $3 and id > $4 order by id limit $5")
            for modo in ("auto", "force_generic_plan"):
                c.execute(sql.SQL("set plan_cache_mode = {}").format(sql.Literal(modo)))
                for ejecutar in (sql.SQL("execute primera('active', 'post', {}, 500)").format(sql.Literal(desde)),
                                 sql.SQL("execute siguiente('active', 'post', {}, '00000000000003e8', 500)")
                                 .format(sql.Literal(desde))):
                    plan = json.dumps(c.execute(sql.SQL("explain (format json) ") + ejecutar).fetchone()[0])
                    assert INDICE in plan, f"La lectura de posts ({modo}) no usa el índice de 027: " + plan[:400]
            c.execute("reset plan_cache_mode")
            # 2) Keyset sobre PostgreSQL real, como `_posts`: todos los de la ventana, sin perder ni repetir.
            filas = list(paginar(_pedir_sql(c), "catalogo_vacantes", "id",
                                 {"status": "eq.active", "datos->>tipo": "eq.post", "observed_at": f"gte.{desde}",
                                  "select": "id,datos,description_full,observed_at"}, 100))
            ids = [f["id"] for f in filas]
            assert len(ids) == esperados == len(set(ids)), (len(ids), esperados)
            assert all(f["datos"]["tipo"] == "post" for f in filas)
        print(f"SQL 027: la lectura de posts usa el índice por tipo (también con plan genérico) y trae los {esperados} "
              f"posts de la ventana entre {VACANTES} vacantes, sin perder ni repetir: aprobado.")
    finally:
        with conectar() as c:
            c.execute(sql.SQL("drop database {} with (force)").format(sql.Identifier(nombre)))


if __name__ == "__main__":
    main()
