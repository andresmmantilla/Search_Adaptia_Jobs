"""Límites del instalador; las transacciones se comprueban además en PostgreSQL real aislado."""
from argparse import Namespace
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
import requests
from psycopg.conninfo import make_conninfo

from buscador import migraciones, preparar, respaldo, supabase


def test_perfil_revierte_y_no_imprime_contexto_privado(capsys):
    from contextlib import nullcontext
    from buscador import diagnostico_migraciones
    class Fallo(diagnostico_migraciones.psycopg.errors.QueryCanceled):
        @property
        def diag(self):
            return SimpleNamespace(context='with recursive aliases DATO-PRIVADO function reconciliar_ofertas() line 6')
    class Conexion:
        transacciones = []
        def transaction(self, **op):
            self.transacciones.append(op)
            return nullcontext()
        def execute(self, sql):
            if sql == 'select public.reconciliar_ofertas()': raise Fallo('DATO-PRIVADO')
            return self
        def fetchall(self): return [('catalogo', 24000)]
        def fetchone(self): return (None,)  # sin SQL 021: se mide la función de una llamada
    c = Conexion()
    assert diagnostico_migraciones.perfilar(c) is False
    salida = capsys.readouterr().out
    assert {'force_rollback': True} in c.transacciones
    assert 'DATO-PRIVADO' not in salida
    assert "'etapa': 'identidades'" in salida and "'linea': 6" in salida


def test_diagnostico_no_da_verde_si_falla_perfil_y_no_hay_reparacion(monkeypatch, capsys):
    from contextlib import nullcontext
    from buscador import diagnostico_migraciones as d
    monkeypatch.setattr(d.migraciones, 'conexion', lambda *a: nullcontext(object()))
    monkeypatch.setattr(d, 'perfilar', lambda c: False)
    monkeypatch.setattr(d, 'identidades', lambda c: {})
    monkeypatch.setattr(d, 'ensayar', lambda c: [])
    with pytest.raises(SystemExit) as error:
        d.main()
    assert error.value.code == 1
    assert '::error::La consolidación instalada' in capsys.readouterr().out


@pytest.fixture(autouse=True)
def sin_archivos_reales_de_actions(monkeypatch):
    for k in ("GITHUB_ENV", "GITHUB_OUTPUT", "GITHUB_STEP_SUMMARY", "GITHUB_ACTIONS", "GITHUB_REF"):
        monkeypatch.delenv(k, raising=False)


def test_migraciones_en_orden_y_hash_del_sql_original():
    versiones = migraciones.descubrir()
    assert [m.version for m in versiones] == ["001", "002", "003", "004", "005", "006", "007", "008", "009", "010", "011", "012", "013", "014", "015", "016", "017", "018", "019", "020", "021", "022", "023", "024", "025", "026", "027"]
    assert all(len(m.digest) == 64 for m in versiones)
    assert "begin;\n" not in versiones[1].cuerpo.lower()
    assert "begin\n" in versiones[1].cuerpo.lower()  # conserva el cuerpo PL/pgSQL


def test_transaccion_externa_se_retira_sin_tocar_funciones():
    texto = "-- explicación\nbegin;\ncreate function f() returns void as $$ begin null; end; $$ language plpgsql;\ncommit;\n"
    cuerpo = migraciones.sin_transaccion_externa(texto)
    assert "$$ begin null; end; $$" in cuerpo
    assert not cuerpo.strip().endswith("commit;")
    with pytest.raises(RuntimeError): migraciones.sin_transaccion_externa("begin;\nselect 1;")


@pytest.mark.parametrize("nombre", ["001_duplicada.sql", "otra.sql", "004_Espacios.sql"])
def test_rechazar_versiones_ambiguas(tmp_path, nombre):
    carpeta = tmp_path / "supabase/migraciones"
    carpeta.mkdir(parents=True)
    (tmp_path / "supabase/esquema.sql").write_text("select 1;", encoding="utf-8")
    (carpeta / nombre).write_text("select 2;", encoding="utf-8")
    with pytest.raises(RuntimeError): migraciones.descubrir(tmp_path)


@pytest.mark.parametrize("host,usuario,puerto", [
    ("db.otro.supabase.co", "postgres", "5432"),
    ("aws-0.pooler.supabase.com", "postgres.otro", "5432"),
    ("aws-0.pooler.supabase.com", "postgres.proyecto", "6543"),
    ("db.proyecto.supabase.co.evil", "postgres", "5432")])
def test_conexion_rechaza_proyecto_o_pooler_incorrecto(monkeypatch, host, usuario, puerto):
    monkeypatch.setattr(migraciones.psycopg, "connect", lambda **k: pytest.fail("No contactar un destino incorrecto"))
    dsn = make_conninfo(host=host, user=usuario, port=puerto, password="prueba-privada")
    with pytest.raises(RuntimeError, match="mismo proyecto"):
        migraciones.conexion(dsn, "https://proyecto.supabase.co")


def test_tls_no_se_degrada_por_la_uri(monkeypatch):
    capturadas = {}
    monkeypatch.setattr(migraciones.psycopg, "connect", lambda **k: capturadas.update(k))
    dsn = make_conninfo(host="aws-0.pooler.supabase.com", user="postgres.proyecto", port="5432", password="prueba", sslmode="disable")
    migraciones.conexion(dsn, "https://proyecto.supabase.co")
    assert capturadas["sslmode"] == "verify-full" and capturadas["sslrootcert"]
    assert capturadas["connect_timeout"] == 20 and capturadas["autocommit"]


def test_error_de_conexion_no_expone_contrasena(monkeypatch):
    def fallar(**k): raise migraciones.psycopg.OperationalError("dato privado de conexión")
    monkeypatch.setattr(migraciones.psycopg, "connect", fallar)
    with pytest.raises(RuntimeError) as error:
        migraciones.conexion("host=db.proyecto.supabase.co password=prueba", "https://proyecto.supabase.co")
    assert "dato privado" not in str(error.value)


@pytest.mark.parametrize("valor", ["", "123", "!" * 43])
def test_clave_invalida_no_crea_respaldo(valor):
    with pytest.raises(RuntimeError, match="32 bytes"): respaldo.clave(valor)


def test_sql_aplicado_no_se_reescribe(monkeypatch):
    ms = migraciones.descubrir()
    monkeypatch.setattr(migraciones, "aplicadas", lambda c: {"001": (ms[0].nombre, "0" * 64)})
    with pytest.raises(RuntimeError, match="cambió"): migraciones.pendientes(None, ms)


def test_version_anterior_no_intenta_revertir_schema(monkeypatch):
    monkeypatch.setattr(migraciones, "aplicadas", lambda c: {"999": ("999_futura.sql", "0" * 64)})
    with pytest.raises(RuntimeError, match="anterior"): migraciones.pendientes(None, migraciones.descubrir())


def respuesta(datos, estado=200): return SimpleNamespace(status_code=estado, json=lambda: datos)


def test_marca_antigua_ausente_es_compatible(monkeypatch):
    monkeypatch.setattr(supabase, "credenciales", lambda: ("https://proyecto.supabase.co", "prueba"))
    sesion = SimpleNamespace(get=lambda *a, **k: respuesta({"code": "PGRST205"}, 404))
    assert preparar.marca(sesion) is None


@pytest.mark.parametrize("payload", [{}, {"migraciones": {}}, {"migraciones": {"001": "inválido"}}, None])
def test_marca_corrupta_no_se_confunde_con_instalacion_manual(monkeypatch, payload):
    monkeypatch.setattr(supabase, "credenciales", lambda: ("https://proyecto.supabase.co", "prueba"))
    sesion = SimpleNamespace(get=lambda *a, **k: respuesta([{"payload": payload}]))
    with pytest.raises(RuntimeError, match="sin volver al modo local"): preparar.marca(sesion)


@pytest.mark.parametrize("respuesta_o_error", [respuesta({}, 403), respuesta({}, 500), requests.Timeout()])
def test_marca_desconocida_no_vuelve_al_modo_local(monkeypatch, respuesta_o_error):
    monkeypatch.setattr(supabase, "credenciales", lambda: ("https://proyecto.supabase.co", "prueba"))
    def get(*a, **k):
        if isinstance(respuesta_o_error, Exception): raise respuesta_o_error
        return respuesta_o_error
    with pytest.raises(RuntimeError, match="sin volver al modo local"):
        preparar.marca(SimpleNamespace(get=get))


def args(**op):
    return Namespace(prueba=False, modo="incremental", manual=False, fase="respaldo", instancia_nueva=False,
                     salida="salida", privado="privado", **op)


def test_prueba_no_contacta_base_ni_activa(monkeypatch, tmp_path):
    monkeypatch.setenv("SUPABASE_DB_URL", "conexión privada")
    monkeypatch.setattr(migraciones, "conexion", lambda *a: pytest.fail("No conectar en prueba"))
    archivo = tmp_path / "env"
    monkeypatch.setenv("GITHUB_ENV", str(archivo))
    a = args()
    a.prueba = True
    preparar.correr(a)
    assert archivo.read_text(encoding="utf-8") == "ESTADO_SUPABASE_ACTIVO=false\nCATALOGO_ACTIVO=false\n"


def test_marca_activa_sin_variables_habilita_captura(monkeypatch, tmp_path):
    monkeypatch.delenv("SUPABASE_DB_URL", raising=False)
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    monkeypatch.delenv("ESTADO_SUPABASE_ACTIVO", raising=False)
    monkeypatch.delenv("CAPTURA_HORARIA_ACTIVA", raising=False)
    monkeypatch.setattr(preparar, "marca", lambda: {"migraciones": {m.version: m.digest for m in migraciones.descubrir()}})
    salida = tmp_path / "outputs"
    monkeypatch.setenv("GITHUB_OUTPUT", str(salida))
    preparar.correr(args())
    assert "ejecutar=true" in salida.read_text(encoding="utf-8")


def test_actualizacion_pendiente_exige_acceso_administrativo(monkeypatch):
    monkeypatch.delenv("SUPABASE_DB_URL", raising=False)
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    monkeypatch.setattr(preparar, "marca", lambda: {"migraciones": {"001": "hash antiguo"}})
    with pytest.raises(RuntimeError, match="pendiente"): preparar.correr(args())


def test_desactivar_horario_manual_sigue_respetandose(monkeypatch, tmp_path):
    monkeypatch.delenv("SUPABASE_DB_URL", raising=False)
    monkeypatch.setenv("CAPTURA_HORARIA_ACTIVA", "false")
    monkeypatch.setenv("ESTADO_SUPABASE_ACTIVO", "true")
    monkeypatch.setattr(preparar, "marca", lambda: None)
    salida = tmp_path / "outputs"
    monkeypatch.setenv("GITHUB_OUTPUT", str(salida))
    preparar.correr(args())
    assert "ejecutar=false" in salida.read_text(encoding="utf-8")


def test_acceso_sin_clave_de_cifrado_no_contacta_base(monkeypatch):
    monkeypatch.setenv("SUPABASE_DB_URL", "conexión de ensayo")
    monkeypatch.delenv("SUPABASE_BACKUP_KEY", raising=False)
    monkeypatch.setattr(migraciones, "conexion", lambda *a: pytest.fail("No contactar sin poder respaldar"))
    with pytest.raises(RuntimeError, match="BACKUP_KEY"): preparar.correr(args())


def test_rest_sin_confirmar_no_activa_captura(monkeypatch, tmp_path):
    import secrets
    from contextlib import nullcontext
    monkeypatch.setenv("SUPABASE_DB_URL", "conexión de ensayo")
    monkeypatch.setenv("SUPABASE_BACKUP_KEY", secrets.token_urlsafe(32))
    monkeypatch.setattr(supabase, "credenciales", lambda: ("https://proyecto.supabase.co", "prueba"))
    monkeypatch.setattr(migraciones, "conexion", lambda *a: nullcontext(None))
    monkeypatch.setattr(preparar.traspaso, "trasladada", lambda conn: None)  # base no trasladada
    monkeypatch.setattr(migraciones, "preparar", lambda *a, **k: {"aplicadas": [], "vigentes": 3, "presupuesto": {"mes": "2026-11", "reservas": {}}})
    def sin_confirmar(*a): raise RuntimeError("REST no confirmó")
    monkeypatch.setattr(preparar, "comprobar_rest", sin_confirmar)
    privado = tmp_path / "privado"
    privado.mkdir()
    (privado / "plan.json").write_text(json.dumps({}), encoding="utf-8")
    a = args()
    a.fase, a.privado, a.salida = "aplicar", str(privado), str(tmp_path / "salida")
    entorno = tmp_path / "env"
    monkeypatch.setenv("GITHUB_ENV", str(entorno))
    with pytest.raises(RuntimeError, match="REST no confirmó"): preparar.correr(a)
    assert not entorno.exists()
    assert not (tmp_path / "salida/trabajo/apify_presupuesto.json").exists()


def test_respaldo_se_sube_antes_de_aplicar_sql():
    texto = (migraciones.RAIZ / ".github/actions/preparar-supabase/action.yml").read_text(encoding="utf-8")
    # 9.5 (P-21.28): la copia va al bucket privado (sin artefacto público) antes de aplicar el SQL.
    assert texto.index("--fase respaldo") < texto.index("almacen_respaldos subir --tipo instalacion") < texto.index("--fase aplicar")
    assert "continue-on-error" not in texto


@pytest.mark.parametrize('codigo,categoria', [('23505','identidad_unica'),('23503','referencia_pendiente'),('57014','tiempo_consulta'),('55P03','bloqueo'),('42501','permisos')])
def test_error_sql_explica_categoria_sin_revelar_datos(codigo, categoria):
    class ErrorPrivado(Exception):
        sqlstate = codigo
    mensaje = migraciones.error_sql(ErrorPrivado('URI privada; fila privada; contraseña privada'))
    assert codigo in mensaje and categoria in mensaje and 'privada' not in mensaje


def test_ensayo_de_migracion_revierte_transaccion_tambien_al_fallar(monkeypatch):
    from buscador import diagnostico_migraciones
    from contextlib import contextmanager
    transacciones = []
    class Conexion:
        @contextmanager
        def transaction(self, **op):
            transacciones.append(op)
            try: yield
            finally: transacciones.append('salida')
        def execute(self, consulta): pass
    monkeypatch.setattr(migraciones, 'pendientes', lambda *a: [])
    def fallo(*a): raise RuntimeError('fallo controlado')
    monkeypatch.setattr(migraciones, 'aplicar', fallo)
    with pytest.raises(RuntimeError): diagnostico_migraciones.ensayar(Conexion())
    assert transacciones == [{'force_rollback': True}, 'salida']


def test_ciclos_solo_aliases_y_no_referencias_explicitas():
    assert migraciones.ciclos_aliases([('a',None,['a','b']),('b',None,['a','b'])]) == [('a','b')]
    assert not migraciones.ciclos_aliases([('a','b',['a','b']),('b','a',['a','b'])])
    assert not migraciones.ciclos_aliases([('a',None,['a','b']),('b',None,['b'])])
    assert not migraciones.ciclos_aliases([('a',None,['a','c']),('b',None,['b','c']),('c',None,['c'])])


# ---------------------------------------------------------------- P-23.2: preparar con la versión anterior
def _args(modo):
    a = args()
    a.modo = modo
    return a


def _en_actions(monkeypatch, ref):
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("GITHUB_REF", ref)


@pytest.mark.parametrize("ref, anterior", [("refs/heads/main", False), ("refs/tags/ultima-buena", True)])
def test_version_anterior_por_ref(monkeypatch, ref, anterior):
    _en_actions(monkeypatch, ref)
    assert preparar.version_anterior() is anterior


@pytest.mark.parametrize("ref", ["refs/heads/fix/otra", "refs/tags/otra", "refs/heads/ultima-buena", "", None])
def test_otra_rama_o_etiqueta_sigue_rechazada(monkeypatch, ref):
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    if ref is not None: monkeypatch.setenv("GITHUB_REF", ref)
    monkeypatch.setenv("SUPABASE_DB_URL", "conexión de ensayo")
    monkeypatch.setattr(migraciones, "conexion", lambda *a: pytest.fail("No contactar desde otra rama"))
    with pytest.raises(RuntimeError, match="solo se ejecuta desde main"): preparar.correr(_args("diario"))


def test_fuera_de_actions_es_como_main(monkeypatch):
    monkeypatch.setenv("GITHUB_REF", "refs/tags/ultima-buena")  # sin GITHUB_ACTIONS no cuenta
    assert preparar.version_anterior() is False


def _correr_con_base(monkeypatch, tmp_path, ref, fase="respaldo", modo="diario"):
    import secrets
    from contextlib import nullcontext
    _en_actions(monkeypatch, ref)
    monkeypatch.setenv("SUPABASE_DB_URL", "conexión de ensayo")
    monkeypatch.setenv("SUPABASE_BACKUP_KEY", secrets.token_urlsafe(32))
    monkeypatch.setattr(supabase, "credenciales", lambda: ("https://proyecto.supabase.co", "prueba"))
    monkeypatch.setattr(migraciones, "conexion", lambda *a: nullcontext(None))
    monkeypatch.setattr(preparar.traspaso, "trasladada", lambda conn: None)
    llamadas = {}
    def planificar(conn, trabajo, copia, llave, **k):
        llamadas["planificar"] = k
        return {"necesaria": False}
    def preparar_base(conn, trabajo, plan, **k):
        llamadas["preparar"] = k
        return {"aplicadas": [], "vigentes": 3, "presupuesto": {"mes": "2026-12", "reservas": {}}}
    monkeypatch.setattr(migraciones, "planificar", planificar)
    monkeypatch.setattr(migraciones, "preparar", preparar_base)
    monkeypatch.setattr(preparar, "comprobar_rest", lambda huellas: None)
    privado = tmp_path / "privado"
    privado.mkdir(exist_ok=True)
    (privado / "plan.json").write_text(json.dumps({"necesaria": False}), encoding="utf-8")
    salida = tmp_path / "outputs"
    monkeypatch.setenv("GITHUB_OUTPUT", str(salida))
    a = _args(modo)
    a.fase, a.privado, a.salida, a.instancia_nueva = fase, str(privado), str(tmp_path / "salida"), True
    preparar.correr(a)
    return llamadas, salida.read_text(encoding="utf-8")


def test_etiqueta_solo_comprueba_y_no_prepara_respaldo(monkeypatch, tmp_path):
    llamadas, salida = _correr_con_base(monkeypatch, tmp_path, "refs/tags/ultima-buena")
    assert llamadas["planificar"] == {"solo_comprobar": True}
    assert "respaldo=\n" in salida  # sin copia: el paso de Storage ni corre


def test_etiqueta_aplica_sin_migrar_ni_instancia_nueva(monkeypatch, tmp_path):
    llamadas, salida = _correr_con_base(monkeypatch, tmp_path, "refs/tags/ultima-buena", fase="aplicar")
    assert llamadas["preparar"] == {"instancia_nueva": False, "solo_comprobar": True}
    assert "ejecutar=true" in salida


def test_main_igual_que_hoy(monkeypatch, tmp_path):
    llamadas, _ = _correr_con_base(monkeypatch, tmp_path, "refs/heads/main")
    assert llamadas["planificar"] == {"solo_comprobar": False}
    llamadas, _ = _correr_con_base(monkeypatch, tmp_path, "refs/heads/main", fase="aplicar")
    assert llamadas["preparar"] == {"instancia_nueva": True, "solo_comprobar": False}


def test_etiqueta_no_instala(monkeypatch, tmp_path):
    with pytest.raises(RuntimeError, match="no instala"):
        _correr_con_base(monkeypatch, tmp_path, "refs/tags/ultima-buena", modo="instalar")


def test_etiqueta_sin_acceso_directo_compara_la_marca(monkeypatch):
    _en_actions(monkeypatch, "refs/tags/ultima-buena")
    monkeypatch.delenv("SUPABASE_DB_URL", raising=False)
    monkeypatch.setattr(preparar, "trasladada_rest", lambda: False)
    monkeypatch.setattr(preparar, "marca", lambda: {"migraciones": {"001": "hash de otra versión"}})
    with pytest.raises(RuntimeError, match="no coinciden"): preparar.correr(_args("diario"))


def _base_falsa(monkeypatch, corte):
    from contextlib import nullcontext
    monkeypatch.setattr(migraciones, "bloqueo", lambda conn: nullcontext())
    monkeypatch.setattr(migraciones, "corte", corte)
    monkeypatch.setattr(migraciones, "aplicar", lambda *a: pytest.fail("Con la versión anterior no se migra"))
    monkeypatch.setattr(respaldo, "crear", lambda *a: pytest.fail("Con la versión anterior no se crea respaldo"))


def _faltan(conn, versiones):
    return {"historial": {}, "marca": None, "versiones": {}, "necesaria": True}


def _codigo_anterior(conn, versiones):
    raise RuntimeError("Una migración aplicada cambió o el código es anterior al esquema.")


@pytest.mark.parametrize("corte", [_faltan, _codigo_anterior])
def test_solo_comprobar_detiene_si_las_migraciones_difieren(monkeypatch, tmp_path, corte):
    _base_falsa(monkeypatch, corte)
    with pytest.raises(RuntimeError, match="no coinciden") as error:
        migraciones.planificar(None, tmp_path, tmp_path / "copia.enc", "llave", solo_comprobar=True)
    assert str(error.value) == migraciones.DIFIERE
    with pytest.raises(RuntimeError, match="no coinciden"):
        migraciones.preparar(None, tmp_path, {}, solo_comprobar=True)


def test_sin_solo_comprobar_la_falta_sigue_pidiendo_respaldo(monkeypatch, tmp_path):
    _base_falsa(monkeypatch, _faltan)
    creados = []
    def crear(conn, trabajo, copia, llave):
        creados.append(copia)
        Path(copia).write_bytes(b"copia cifrada de ensayo")
    monkeypatch.setattr(respaldo, "crear", crear)
    plan = migraciones.planificar(None, tmp_path, tmp_path / "copia.enc", "llave")  # main, como siempre
    assert plan["necesaria"] and creados == [tmp_path / "copia.enc"]
