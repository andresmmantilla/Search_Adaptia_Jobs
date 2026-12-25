// «Vacantes»: elegir el cliente, copiar su WhatsApp, descargar el CSV y ver la lista del día.
import { useEffect, useId, useRef, useState } from "react";
import {
  ArrowDownToLine,
  BriefcaseBusiness,
  ChevronDown,
  MessageCircle,
  RefreshCw,
  Search,
} from "lucide-react";
import type {
  Cliente,
  EstadoConfig,
  Resultados,
  Sesion,
  Vacante,
} from "../types";
import { Empty, fecha, hoyBogota } from "../comunes";
import { ListaVacantes } from "./Vacantes";
import type { useResultados } from "../resultados";
import type { useWhatsApp } from "../whatsapp";
import type { useDescargaCsv } from "../descargaCsv";

// P-21.35 (#166): recibe los objetos de los hooks de App (resultados, WhatsApp y CSV) en lugar de una prop por valor.
export function SeccionVacantes({
  sesion,
  estado,
  clientes,
  selectedClient,
  setSelectedClient,
  resultDate,
  setResultDate,
  shown,
  search,
  setSearch,
  busy,
  resultados,
  whatsapp,
  csv,
}: {
  sesion: Sesion;
  estado: EstadoConfig | null;
  clientes: Cliente[];
  selectedClient: string;
  setSelectedClient: (id: string) => void;
  resultDate: string;
  setResultDate: (d: string) => void;
  shown: Vacante[];
  search: string;
  setSearch: (s: string) => void;
  busy: boolean;
  resultados: ReturnType<typeof useResultados>;
  whatsapp: ReturnType<typeof useWhatsApp>;
  csv: ReturnType<typeof useDescargaCsv>;
}) {
  const {
    diaResultados,
    results,
    loadingResults,
    errorResultados,
    cargarResultados,
    paraCopiar,
    diaAnterior,
    botonWhatsApp,
  } = resultados;
  const {
    cuantasWhats,
    setCuantasWhats,
    porEmpresaWhats,
    setPorEmpresaWhats,
    abriendoWhatsApp,
    abrirWhatsApp,
  } = whatsapp;
  return (
    <>
      {/* P-21.40 (R7, Oscar): una sola tarjeta a todo lo ancho con el cliente, cuántas hay para copiar, el WhatsApp,
          el CSV (un botón pequeño que abre sus opciones), la búsqueda y el calendario. Sin «Recargar lista»: la lista
          se vuelve a leer sola (ver resultados.ts). */}
      <section
        className="vacantes-panel card"
        aria-label="Vacantes del cliente"
      >
        <div className="vacantes-fila">
          <div className="field vacantes-cliente">
            <label htmlFor="result-cliente">Mostrar oportunidades para</label>
            <select
              id="result-cliente"
              value={selectedClient}
              onChange={(e) => setSelectedClient(e.target.value)}
            >
              {/* Lista grande (17 nov): solo los clientes de hoy; los de configuraciones anteriores (CSV viejo) ya no
                          aparecen con «pendiente». */}
              {clientes.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.nombre}
                </option>
              ))}
            </select>
          </div>
          <div className="results-count">
            <strong>{paraCopiar}</strong>
            {/* P-21.40 (R6): dicho como lo diría el operador. Un día anterior trae vacantes que pudieron cerrar: al
                copiarlas se revisa que sigan publicadas y las cerradas no entran en el mensaje. */}
            <span>
              {diaAnterior
                ? `${paraCopiar === 1 ? "vacante" : "vacantes"} del ${fecha(diaResultados)}. Al copiar revisamos que sigan abiertas`
                : paraCopiar === 1
                  ? "lista para enviar por WhatsApp"
                  : "listas para enviar por WhatsApp"}
            </span>
          </div>
          <label className="cuantas-whatsapp">
            Cuántas
            <input
              type="number"
              min={1}
              max={Math.max(1, paraCopiar || 1)}
              value={cuantasWhats}
              // Thermos (18 nov): el campo se puede vaciar mientras se escribe; vacío vale 10.
              onChange={(e) => setCuantasWhats(e.target.value)}
            />
          </label>
          {/* P-24.5: el máximo por empresa ya no recorta en silencio; 2 por defecto, el operador lo cambia. */}
          <label className="cuantas-whatsapp">
            Máx. por empresa
            <input
              type="number"
              min={1}
              max={50}
              value={porEmpresaWhats}
              onChange={(e) => setPorEmpresaWhats(e.target.value)}
            />
          </label>
          <button
            ref={botonWhatsApp}
            className="button whatsapp"
            disabled={
              !selectedClient ||
              !paraCopiar ||
              busy ||
              loadingResults ||
              abriendoWhatsApp
            }
            aria-busy={abriendoWhatsApp || undefined}
            onClick={abrirWhatsApp}
          >
            <MessageCircle size={18} />
            {abriendoWhatsApp
              ? diaAnterior
                ? "Comprobando enlaces…"
                : "Preparando…"
              : "Copiar WhatsApp"}
          </button>
          <MenuCsv clientes={clientes} csv={csv} />
        </div>
        {/* P-24.5: lo que el CSV dejó fuera queda a la vista (no es un aviso que se va solo). */}
        {csv.avisoCsv && (
          <p className="aviso-busqueda aviso-csv" role="status">
            {csv.avisoCsv}
          </p>
        )}
        <div className="vacantes-fila">
          <div className="search-input">
            <Search size={17} />
            <input
              placeholder="Buscar por cargo o empresa…"
              aria-label="Buscar vacante"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
          </div>
          {/* Contrato v48: cualquier día en un calendario, como en la descarga del CSV. */}
          <label className="fecha-resultados">
            <span className="visually-hidden">Día de la búsqueda</span>
            <input
              type="date"
              aria-label="Día de la búsqueda"
              value={resultDate || diaResultados}
              max={hoyBogota()}
              onChange={(e) => setResultDate(e.target.value)}
            />
          </label>
          {resultDate && results && !loadingResults && !results.ejecucion && (
            <span className="fecha-sin-busqueda" role="status">
              Ese día no hubo búsqueda.
            </span>
          )}
        </div>
      </section>
      {results?.ejecucion && (
        <div className="results-date">
          {sesion.demo ? "Captura simulada" : "Captura del"}{" "}
          {fecha(results.ejecucion.fecha)}
          <span>·</span>Solo se copian enlaces con comprobación vigente
        </div>
      )}
      {!loadingResults && !errorResultados && shown.length > 0 && (
        <ListaVacantes vacantes={shown} />
      )}
      {loadingResults && (
        <p role="status" className="helper">
          Consultando vacantes…
        </p>
      )}
      {/* Auditoría H1: un fallo no se confunde con «no hay vacantes». */}
      {!loadingResults && errorResultados && (
        <Empty
          icon={BriefcaseBusiness}
          title="No se pudieron cargar las vacantes"
          texto="El panel no recibió respuesta del servidor. Revisa tu conexión y vuelve a intentarlo; tu configuración no cambió."
          action={cargarResultados}
          actionIcon={RefreshCw}
          label="Reintentar"
        />
      )}
      {!loadingResults && !errorResultados && !shown.length && (
        <Empty icon={BriefcaseBusiness} {...vacioVacantes(estado, results)} />
      )}
    </>
  );
}

// P-21.40 (R7): «Descargar CSV» como botón pequeño que abre sus opciones de siempre (fecha, clientes, toda la base).
// Es un desplegable con campos (no un menú de opciones): el foco entra al primer campo; Escape o un clic fuera lo
// cierran (también salir con Tab) y Escape devuelve el foco al botón.
function MenuCsv({
  clientes,
  csv,
}: {
  clientes: Cliente[];
  csv: ReturnType<typeof useDescargaCsv>;
}) {
  const {
    csvFecha,
    setCsvFecha,
    csvTodo,
    setCsvTodo,
    csvCliente,
    setCsvCliente,
    descargandoBase,
    descargarBase,
    descargandoEnlaces,
    descargarEnlaces,
  } = csv;
  const [abierto, setAbierto] = useState(false);
  const caja = useRef<HTMLDivElement>(null);
  const boton = useRef<HTMLButtonElement>(null);
  const idPanel = useId();
  useEffect(() => {
    if (!abierto) return;
    caja.current
      ?.querySelector<HTMLElement>(
        ".menu-csv-panel input:not(:disabled), .menu-csv-panel select",
      )
      ?.focus();
    const fuera = (e: MouseEvent) => {
      if (caja.current && !caja.current.contains(e.target as Node))
        setAbierto(false);
    };
    const tecla = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      e.preventDefault();
      setAbierto(false);
      boton.current?.focus();
    };
    // Salir con Tab también lo cierra (el foco fue a otra parte de la página).
    const foco = (e: FocusEvent) => {
      if (caja.current && !caja.current.contains(e.target as Node))
        setAbierto(false);
    };
    document.addEventListener("mousedown", fuera);
    document.addEventListener("keydown", tecla);
    document.addEventListener("focusin", foco);
    return () => {
      document.removeEventListener("mousedown", fuera);
      document.removeEventListener("keydown", tecla);
      document.removeEventListener("focusin", foco);
    };
  }, [abierto]);
  return (
    <div className="menu-csv" ref={caja}>
      <button
        ref={boton}
        type="button"
        className="button secondary boton-csv"
        aria-expanded={abierto}
        aria-controls={abierto ? idPanel : undefined}
        onClick={() => setAbierto((v) => !v)}
      >
        <ArrowDownToLine size={15} aria-hidden="true" />
        Descargar CSV
        <ChevronDown size={14} aria-hidden="true" />
      </button>
      {abierto && (
        <div
          id={idPanel}
          className="menu-csv-panel"
          role="group"
          aria-label="Opciones del CSV"
        >
          <p className="menu-csv-ayuda">
            Columnas del contrato, listas para subir a la plataforma de los
            candidatos. Una fila por vacante. Los posts, las de país sin
            confirmar y las sin enlace comprobado no entran: se cuentan al
            descargar y están en «Todos los enlaces».
          </p>
          <div className="field">
            <label htmlFor="csv-fecha">Fecha</label>
            <input
              id="csv-fecha"
              type="date"
              value={csvFecha}
              max={hoyBogota()}
              disabled={csvTodo}
              onChange={(e) => setCsvFecha(e.target.value || hoyBogota())}
            />
          </div>
          <div className="field">
            <label htmlFor="csv-cliente">Clientes</label>
            <select
              id="csv-cliente"
              value={csvCliente}
              onChange={(e) => setCsvCliente(e.target.value)}
            >
              <option value="">Todos los clientes</option>
              {clientes.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.nombre}
                </option>
              ))}
            </select>
          </div>
          <label className="csv-todo">
            <input
              type="checkbox"
              checked={csvTodo}
              onChange={(e) => setCsvTodo(e.target.checked)}
            />
            Toda la base
          </label>
          <button
            type="button"
            className="button primary"
            onClick={() => descargarBase()}
            disabled={descargandoBase}
          >
            <ArrowDownToLine size={16} aria-hidden="true" />
            {descargandoBase ? "Descargando…" : "Descargar"}
          </button>
          {/* P-24.5: archivo aparte y sencillo con todo lo asignado (título, empresa, enlace y estado). */}
          <button
            type="button"
            className="button secondary"
            onClick={() => descargarEnlaces()}
            disabled={descargandoEnlaces}
          >
            <ArrowDownToLine size={16} aria-hidden="true" />
            {descargandoEnlaces ? "Descargando…" : "Todos los enlaces"}
          </button>
        </div>
      )}
    </div>
  );
}

// Por qué no hay vacantes: sin configuración, a la espera de la primera búsqueda o sin coincidencias.
function vacioVacantes(estado: EstadoConfig | null, r: Resultados | null) {
  if (!estado?.publicada)
    return {
      title: "Aplica la configuración para empezar",
      texto:
        "Las vacantes de cada cliente aparecen después de la primera búsqueda (6:30 a. m.) con su configuración. Revisa «Clientes» y «Cargos y metas» y pulsa «Aplicar cambios».",
    };
  const desde = estado.publicada.vigente_desde;
  if (!r?.ejecucion || r.ejecucion.fecha < desde)
    return {
      title: "Aún no hay búsqueda para este cliente",
      texto:
        "La primera búsqueda con tu configuración será el " +
        fecha(desde) +
        " a las 6:30 a. m. (hora Colombia). Después aparecerán aquí sus vacantes.",
    };
  return {
    title: "La búsqueda no encontró vacantes para este cliente",
    texto:
      "La búsqueda del " +
      fecha(r.ejecucion.fecha) +
      " no trajo vacantes que cumplan los filtros de este cliente. Revisa sus filtros en «Clientes» con la estimación.",
  };
}
