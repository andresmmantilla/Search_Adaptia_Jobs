"""SQL 026 (P-21.34): en PostgreSQL real comprueba que 1) `huella_descripcion` da la misma huella que Python
(`resumen_asignacion.huella_texto`, también con tildes y sin descripción); 2) `panel_guardar_resumenes` guarda solo la
columna `resumen` de las filas pedidas, ignora lo que no es un objeto y cuenta solo lo que cambió; 3) las dos funciones
no son ejecutables por `anon` ni `authenticated`; 4) volver a aplicar el cuerpo de 026 no cambia nada (idempotente).
Solo PostgreSQL local aislado y datos ficticios."""
import json
import os
from uuid import uuid4

import psycopg
from psycopg import sql

from buscador import migraciones
from panel.resumen_asignacion import huella_texto

TEXTOS = ["Diseñador de producto en Bogotá — remoto", "", None, "x" * 20000]


def main():
    if os.environ.get("ADAPTIA_PRUEBA_SQL") != "true" or os.environ.get("PGHOST", "127.0.0.1") not in {"127.0.0.1", "localhost"}:
        raise SystemExit("Solo PostgreSQL local aislado")

    def conectar(db="postgres"):
        return psycopg.connect(host="127.0.0.1", port=os.environ.get("PGPORT", "5432"), user="postgres",
            password=os.environ.get("PGPASSWORD", "prueba-migraciones"), dbname=db, autocommit=True)
    nombre = "adaptia_resumen_" + uuid4().hex
    with conectar() as c:
        for rol in ("anon", "authenticated", "service_role"):
            if not c.execute("select 1 from pg_roles where rolname=%s", (rol,)).fetchone():
                c.execute(sql.SQL("create role {} {}").format(sql.Identifier(rol),
                    sql.SQL("bypassrls") if rol == "service_role" else sql.SQL("")))
        c.execute(sql.SQL("create database {}").format(sql.Identifier(nombre)))
    try:
        with conectar(nombre) as c:
            versiones = migraciones.descubrir()
            with c.transaction():
                migraciones.aplicar(c, versiones)
            assert c.execute("select 1 from information_schema.columns where table_schema='public' and "
                             "table_name='panel_asignaciones' and column_name='resumen'").fetchone(), "Falta la columna"
            # 1) Huella igual a la de Python.
            ids = []
            for i, texto in enumerate(TEXTOS):
                vid = f"{i + 1:016x}"
                ids.append(vid)
                c.execute("insert into public.catalogo_vacantes(id, datos, description_full, observed_at, status) "
                          "values (%s, '{}'::jsonb, %s, now(), 'active')", (vid, texto))
                huella = c.execute("select public.huella_descripcion(v) from public.catalogo_vacantes v where id=%s",
                                   (vid,)).fetchone()[0]
                assert huella == huella_texto(texto), (i, huella)
            # 2) Guardar resúmenes.
            c.execute("insert into public.panel_versiones(revision, vigente_desde, configuracion) "
                      "values (1, current_date, '{}')")
            ejecucion = c.execute("insert into public.panel_ejecuciones(fecha, revision) values (current_date, 1) "
                                  "returning id").fetchone()[0]
            filas = [c.execute("""insert into public.panel_asignaciones(ejecucion_id, cliente_id, perfil_id, cargo_id,
                     vacante_id, match_grade, explicacion, filtros, cargo_configuracion)
                     values (%s, gen_random_uuid(), gen_random_uuid(), gen_random_uuid(), %s, 'exact', '[]', '{}', '{}')
                     returning id::text""", (ejecucion, vid)).fetchone()[0] for vid in ids]
            antes = c.execute("select id::text, explicacion, filtros from public.panel_asignaciones order by id").fetchall()
            c.execute("set role service_role")
            pedido = [{"id": filas[0], "resumen": {"v": 1}}, {"id": filas[1], "resumen": {"v": 1}},
                      {"id": filas[2], "resumen": "no es objeto"}, {"id": str(uuid4()), "resumen": {"v": 1}}]
            n = c.execute("select public.panel_guardar_resumenes(%s::jsonb)", (json.dumps(pedido),)).fetchone()[0]
            assert n == 2, n
            assert c.execute("select public.panel_guardar_resumenes(%s::jsonb)", (json.dumps(pedido),)).fetchone()[0] == 0
            c.execute("reset role")
            guardados = dict(c.execute("select id::text, resumen from public.panel_asignaciones").fetchall())
            assert guardados[filas[0]] == {"v": 1} and guardados[filas[2]] is None and guardados[filas[3]] is None
            assert c.execute("select id::text, explicacion, filtros from public.panel_asignaciones order by id"
                             ).fetchall() == antes  # nada más cambió
            # 3) Sin permisos públicos.
            for rol in ("anon", "authenticated"):
                for firma in ("public.huella_descripcion(public.catalogo_vacantes)", "public.panel_guardar_resumenes(jsonb)"):
                    assert not c.execute("select has_function_privilege(%s, %s, 'EXECUTE')", (rol, firma)).fetchone()[0], \
                        (rol, firma)
            # 4) Idempotente: el cuerpo de 026 otra vez no cambia los datos.
            cuerpo = next(m.cuerpo for m in versiones if m.version == "026")
            with c.transaction():
                c.execute(cuerpo, prepare=False)
            assert dict(c.execute("select id::text, resumen from public.panel_asignaciones").fetchall()) == guardados
        print("SQL 026: huella igual a la de Python, resúmenes guardados solo en su columna, sin permisos públicos e "
              "idempotente: aprobado.")
    finally:
        with conectar() as c:
            c.execute(sql.SQL("drop database {} with (force)").format(sql.Identifier(nombre)))


if __name__ == "__main__":
    main()
