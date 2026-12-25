// Detalle de un cliente desde el Resumen.
import React, { useEffect, useState } from "react";
import {
  BriefcaseBusiness,
  Download,
  MapPin,
  Pencil,
  Search,
} from "lucide-react";
import { api } from "../api";
import type {
  Configuracion,
  Ejecucion,
  Revisiones,
  ResumenClientes,
  Revision,
  Notificar,
} from "../types";
import {
  Dialog,
  LeLlegaBien,
  REGIONES,
  diaCorto,
  fecha,
  nombrePais,
} from "../comunes";
import { TarjetaPorConfirmar } from "./TarjetaPorConfirmar";
import type { ResumenCliente } from "./TarjetasResumen";
import { useDeshacer } from "../deshacer";
import {
  copiarCuandoLlegue,
  pedirMensaje,
  type MensajeWhatsApp,
} from "../whatsapp";
import { bajoSuMeta } from "../perfiles";

// Paso 8 (variante B): el detalle de un cliente desde el Resumen, con sus 7 días, lo que más le corta, su CSV y sus
// «por confirmar» para decidir ahí mismo.
export function ClienteDetalle({
  cliente: c,
  dias,
  ultima,
  notify,
  onCerrar,
  onCambio,
  onVacantes,
  onRevisar,
  onCsv,
  onEditar,
  descargando,
  buscarAhora,
  onBuscarPerfil,
}: {
  cliente: ResumenCliente;
  cfg: Configuracion;
  dias: ResumenClientes["dias"];
  ultima?: Ejecucion;
  notify: Notificar;
  onCerrar: () => void;
  onCambio: () => void;
  // Contrato v48: con `dia`, abre Vacantes en ese día para copiar su mensaje de WhatsApp.
  onVacantes: (dia?: string) => void;
  onRevisar: () => void;
  onCsv: () => void;
  onEditar: () => void;
  descargando: boolean;
  // Contrato v49: «Buscar ahora» para este cliente (no aparece sin la llave de GitHub).
  buscarAhora?: React.ReactNode;
  // P-21.11: «Buscar solo para este perfil» (solo si hay «Buscar ahora»).
  onBuscarPerfil?: (perfilId: string, cargo: string) => void;
}) {
  const [ocupado, setOcupado] = useState("");
  // Contrato v29: sus «por confirmar» se piden al servidor, con su total real.
  const [pendientes, setPendientes] = useState<Revisiones | null>(null);
  function cargarPendientes() {
    api<Revisiones>(
      "/revisiones?pagina=1&por_pagina=8&cliente_id=" +
        encodeURIComponent(c.id),
    )
      .then(setPendientes)
      .catch(() =>
        setPendientes({ pendientes: [], total: 0, ayudan_faltantes: 0 }),
      );
  }
  useEffect(cargarPendientes, [c.id]);
  const serie = dias.map((d) => ({ fecha: d.fecha, n: d.clientes[c.id] || 0 }));
  // P-21.40 (R4, Oscar): al tocar la barra de un día se copia de una vez su mensaje de WhatsApp con las vacantes de ese
  // día (el mismo de «Copiar WhatsApp» en Vacantes; de un día anterior, el servidor comprueba antes los enlaces).
  // Copiar no envía ni marca nada como enviado. Antes había un botón «Ver y copiar las de…» por día.
  const [copiando, setCopiando] = useState<string | null>(null);
  const [copia, setCopia] = useState<{
    dia: string;
    texto: string;
    error?: boolean;
    respaldo?: boolean;
  } | null>(null);
  async function copiarDia(dia: string, n: number) {
    if (copiando) return;
    setCopiando(dia);
    setCopia(null);
    let llego: MensajeWhatsApp | null = null;
    const texto = pedirMensaje(c.id, Math.min(500, Math.max(1, n)), dia).then(
      (r) => {
        if (!r.texto)
          throw new Error(
            r.nota || "Ese día no tiene vacantes con el enlace comprobado.",
          );
        llego = r;
        return r.texto;
      },
    );
    // El resultado se dice dentro del diálogo (Thermos): el aviso general queda detrás del velo del modal.
    try {
      await copiarCuandoLlegue(texto);
      const r = llego as MensajeWhatsApp | null;
      const v = r?.vacantes ?? 0;
      setCopia({
        dia,
        texto:
          `Mensaje del ${fecha(dia)} copiado (${v} ${v === 1 ? "vacante" : "vacantes"}). Pégalo en WhatsApp.` +
          (r?.resumen ? " " + r.resumen : "") +
          (r?.nota ? " " + r.nota : ""),
      });
    } catch (e) {
      setCopia(
        llego
          ? {
              dia,
              error: true,
              respaldo: true,
              texto:
                "El navegador no dejó copiar el mensaje. Ábrelo en Vacantes para copiarlo desde ahí.",
            }
          : { dia, error: true, texto: (e as Error).message },
      );
    } finally {
      setCopiando(null);
    }
  }
  const tope = Math.max(c.meta, 1, ...serie.map((d) => d.n));
  const faltan =
    c.recibidas == null ? c.meta : Math.max(0, c.meta - c.recibidas);
  const cortes = [...new Set(c.perfiles.map((p) => p.cargo))]
    .map((cargo) => ({
      cargo,
      texto: ultima?.resumen.embudo?.[cargo]?.principal_perdida || "",
    }))
    .filter((x) => x.texto);
  const nombreLugar = (codigo: string) =>
    REGIONES.find((r) => r.codigo === codigo)?.nombre || nombrePais(codigo);
  const paisesDe = (r: Revision) =>
    r.funciones
      ? []
      : r.paises_sugeridos?.length
        ? r.paises_sugeridos
        : r.sugerencia[0]
          ? [r.sugerencia[0]]
          : null;
  // P-21.34 (UX A3): «Sirve» y «No sirve» se pueden deshacer durante unos segundos antes de enviarse.
  const [ocultas, setOcultas] = useState<string[]>([]);
  const { programar, aviso } = useDeshacer();
  function decidir(r: Revision, decision: "sirve" | "no_sirve") {
    const mostrar = () =>
      setOcultas((o) => o.filter((x) => x !== r.vacante_id));
    setOcultas((o) => [...o, r.vacante_id]);
    programar({
      clave: r.vacante_id,
      texto: `«${r.titulo}»: ${decision === "sirve" ? "Sirve" : "No sirve"}.`,
      alDeshacer: mostrar,
      enviar: async () => {
        setOcupado(r.vacante_id);
        try {
          const res = await api<{ asignadas: number; comprobando?: number }>(
            "/revisiones/" + encodeURIComponent(r.vacante_id),
            {
              method: "POST",
              body: JSON.stringify({
                decision,
                paises: decision === "sirve" ? paisesDe(r) || [] : [],
                aplicar_a_iguales: false,
              }),
            },
          );
          notify(
            decision === "sirve"
              ? `Confirmada: se asignó a ${res.asignadas} cliente(s).` +
                  (res.comprobando
                    ? " Comprobando el enlace: quedará lista para compartir en unos segundos."
                    : "")
              : "Descartada.",
          );
          onCambio();
          cargarPendientes();
        } catch (e) {
          notify((e as Error).message, true);
          mostrar();
        } finally {
          setOcupado("");
        }
      },
    });
  }
  const visibles = (pendientes?.pendientes || []).filter(
    (x) => !ocultas.includes(x.vacante_id),
  );
  // Solo restan las que esperan y siguen en la lista leída (una ya enviada desaparece al recargar).
  const esperando = ocultas.filter((id) =>
    pendientes?.pendientes.some((x) => x.vacante_id === id),
  ).length;
  const totalPendientes = (pendientes?.total ?? c.porConfirmar) - esperando;
  return (
    <Dialog titulo={c.nombre} subtitulo={c.cargo} onClose={onCerrar} ancho>
      {/* Lista grande del 16 nov: datos a la izquierda y sus «por confirmar» a la derecha, sin salir del detalle. */}
      <div className="detalle-dos-paneles">
        <div className="detalle-izquierda">
          <div className="detalle-cifras">
            <div>
              <b>{c.recibidas ?? "—"}</b>
              <span>
                {c.recibidas == null
                  ? "Sin búsquedas aún"
                  : `recibidas de ${c.meta}`}
              </span>
            </div>
            <div className={c.porConfirmar ? "ambar" : ""}>
              <b>{c.porConfirmar}</b>
              <span>por confirmar</span>
            </div>
            <div>
              <b>{faltan}</b>
              <span>{faltan === 1 ? "falta" : "faltan"} para su meta</span>
            </div>
          </div>

          {serie.length > 0 && (
            <section className="detalle-seccion">
              <h3>Últimos {serie.length} días</h3>
              <div
                className="dias-barras"
                role="group"
                aria-label="Copiar el mensaje de WhatsApp de un día"
              >
                {serie.map((d) => {
                  // WCAG 2.5.3: el nombre accesible incluye lo que se ve («5», «lun 30»); el resto solo se oye.
                  const barra = (
                    <>
                      <span className="sr-only">
                        {d.n > 0
                          ? "Copiar el mensaje de WhatsApp con las "
                          : "Sin vacantes: "}
                      </span>
                      <b>{d.n}</b>
                      <span className="sr-only">
                        {d.n > 0 ? " vacantes del " : " el "}
                      </span>
                      <i
                        className={
                          "barra" + (bajoSuMeta(d.n, c.meta) ? " bajo" : "")
                        }
                        style={{
                          height: Math.max(4, (d.n / tope) * 100) + "%",
                        }}
                      />
                      <span>{diaCorto(d.fecha)}</span>
                    </>
                  );
                  return d.n > 0 ? (
                    <button
                      key={d.fecha}
                      type="button"
                      className="dia-barra"
                      aria-busy={copiando === d.fecha || undefined}
                      aria-disabled={Boolean(copiando) || undefined}
                      title={`Copiar el mensaje de WhatsApp del ${fecha(d.fecha)}`}
                      onClick={() => copiarDia(d.fecha, d.n)}
                    >
                      {barra}
                    </button>
                  ) : (
                    <div key={d.fecha} className="dia-barra">
                      {barra}
                    </div>
                  );
                })}
              </div>
              {serie.some((d) => d.n > 0) && (
                <p
                  className={
                    "field-help" + (copia?.error ? " copia-error" : "")
                  }
                  aria-live="polite"
                >
                  {copiando
                    ? `Preparando el mensaje del ${fecha(copiando)}…`
                    : copia
                      ? copia.texto
                      : "Pulsa la barra de un día para copiar su mensaje de WhatsApp."}
                  {!copiando && copia?.respaldo && (
                    <>
                      {" "}
                      <button
                        type="button"
                        className="text-button"
                        onClick={() => onVacantes(copia.dia)}
                      >
                        Abrir en Vacantes
                      </button>
                    </>
                  )}
                </p>
              )}
            </section>
          )}

          <section className="detalle-seccion">
            <h3>Sus perfiles</h3>
            <ul className="detalle-lista">
              {c.perfiles.map((p, i) => (
                <li key={p.id || i} className="perfil-fila">
                  <span>
                    {p.cargo} · meta de {p.meta} al día
                    {p.leLlegaBien && (
                      <>
                        {" "}
                        <LeLlegaBien />
                      </>
                    )}
                    {p.sinCiudad && (
                      <>
                        {" "}
                        <span className="falta-ciudad">
                          <MapPin size={13} aria-hidden="true" />
                          Falta la ciudad
                        </span>
                      </>
                    )}
                  </span>
                  {buscarAhora && onBuscarPerfil && (
                    <button
                      type="button"
                      className="text-button"
                      aria-label={`Buscar solo para este perfil: ${p.cargo}`}
                      onClick={() => onBuscarPerfil(p.id, p.cargo)}
                    >
                      <Search size={14} aria-hidden="true" />
                      Buscar solo para este perfil
                    </button>
                  )}
                </li>
              ))}
              {!c.perfiles.length && <li>Aún no tiene perfiles activos.</li>}
            </ul>
            {c.perfiles.some((p) => p.sinCiudad) && (
              <p className="field-help">
                Tiene presencial o híbrido sin ciudad: sin ciudad no le llegan
                presenciales ni híbridas. Escríbela en «Editar perfil».
              </p>
            )}
          </section>

          {cortes.length > 0 && (
            <section className="detalle-seccion">
              <h3>Lo que más corta en su cargo</h3>
              <ul className="detalle-lista">
                {cortes.map((x) => (
                  <li key={x.cargo}>
                    <b>{x.cargo}:</b> {x.texto}
                  </li>
                ))}
              </ul>
              <button
                type="button"
                className="button secondary editar-perfil"
                onClick={onEditar}
              >
                <Pencil size={15} />
                Editar perfil
              </button>
              <p className="field-help">
                En el perfil verás cuántas vacantes cumplen hoy y qué ajuste
                añadiría más.
              </p>
            </section>
          )}

          <div className="detalle-acciones">
            <button
              type="button"
              className="button primary"
              onClick={() => onVacantes()}
            >
              <BriefcaseBusiness size={16} />
              Ver sus vacantes
            </button>
            <button
              type="button"
              className="button secondary"
              onClick={onCsv}
              disabled={descargando}
            >
              <Download size={16} />
              {descargando ? "Descargando…" : "Descargar su CSV de hoy"}
            </button>
            {buscarAhora}
            {!cortes.length && (
              <button
                type="button"
                className="button secondary"
                onClick={onEditar}
              >
                <Pencil size={15} />
                Editar perfil
              </button>
            )}
          </div>
        </div>

        <section className="detalle-seccion detalle-derecha">
          <h3>Por confirmar ({totalPendientes})</h3>
          {aviso}
          {pendientes && !totalPendientes && (
            <p className="field-help">Nada pendiente para este cliente.</p>
          )}
          {visibles.map((r) => {
            const paises = paisesDe(r);
            return (
              <TarjetaPorConfirmar
                key={r.vacante_id}
                r={r}
                sugeridos={
                  paises === null
                    ? null
                    : paises.slice(0, 3).map(nombreLugar).join(", ") +
                      (paises.length > 3 ? ` y ${paises.length - 3} más` : "")
                }
                ocupado={ocupado === r.vacante_id}
                onSirve={() => decidir(r, "sirve")}
                onNoSirve={() => decidir(r, "no_sirve")}
                onElegirPais={onRevisar}
              />
            );
          })}
          {totalPendientes > visibles.length && (
            <button type="button" className="text-button" onClick={onRevisar}>
              Ver las {totalPendientes} en Por confirmar
            </button>
          )}
        </section>
      </div>
    </Dialog>
  );
}
