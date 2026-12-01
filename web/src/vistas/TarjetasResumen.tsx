// Resumen del panel: las tarjetas de inicio, la dona de las metas del día y los datos de cada
// cliente que muestran las tarjetas y su detalle.
import {
  ArrowRight,
  BriefcaseBusiness,
  Clock3,
  Plus,
  SlidersHorizontal,
  Users,
} from "lucide-react";
import type {
  Borrador,
  Cargo,
  Configuracion,
  Ejecucion,
  ResumenClientes,
} from "../types";
import {
  colores,
  estadosEjecucion,
  fecha,
  horaBogota,
  hoyBogota,
  origenMensaje,
  DistintivoComunidad,
  LeLlegaBien,
} from "../comunes";
import { bajoSuMeta, conMetas, perfilSinCiudad } from "../perfiles";

// Resumen con jerarquía (13 nov, pedido de Oscar): Clientes y Cargos y cupos mandan; Vacantes, Por confirmar y
// Mensajes acompañan; Actividad es una franja tipo «entrada de evento» con la próxima búsqueda. La rejilla no es
// uniforme a propósito: tamaños distintos y una franja desplazada guían la mirada de lo más usado a lo demás.
function proximaBusqueda(ahora = new Date()) {
  // 6:30 a. m. de Bogotá (UTC−5, sin horario de verano) = 11:30 UTC.
  const hoy = new Date(
    Date.UTC(
      ahora.getUTCFullYear(),
      ahora.getUTCMonth(),
      ahora.getUTCDate(),
      11,
      30,
    ),
  );
  if (ahora >= hoy) hoy.setUTCDate(hoy.getUTCDate() + 1);
  return hoy;
}

export type ResumenCliente = {
  id: string;
  nombre: string;
  cargo: string;
  meta: number;
  recibidas: number | null;
  porConfirmar: number;
  comunidad: boolean;
  perfiles: {
    id: string;
    cargo: string;
    meta: number;
    sinCiudad: boolean;
    leLlegaBien: boolean;
  }[];
};
// Paso 8: los datos de cada tarjeta de cliente (meta = suma de las metas de sus perfiles activos, como el servidor).
export function resumenDeClientes(
  cfg: Configuracion,
  conteo: ResumenClientes | null,
  pendientes: Record<string, number>,
): ResumenCliente[] {
  const m = conMetas(cfg);
  const cargosActivos = new Map(
    cfg.cargos.filter((c) => c.activo).map((c) => [c.id, c.nombre]),
  );
  const ultimo = conteo?.dias.at(-1);
  const lista = cfg.clientes
    .filter((c) => c.activo)
    .map((c) => {
      const ps = cfg.perfiles.filter(
        (p) =>
          p.activo && p.cliente_id === c.id && cargosActivos.has(p.cargo_id),
      );
      const perfiles = ps.map((p) => ({
        id: p.id,
        cargo: cargosActivos.get(p.cargo_id) || "",
        meta: m.metaDe(p),
        sinCiudad: perfilSinCiudad(p),
        leLlegaBien: !!conteo?.perfiles?.[p.id]?.le_llega_bien,
      }));
      const nombres = [...new Set(perfiles.map((p) => p.cargo))];
      return {
        id: c.id,
        nombre: c.nombre,
        cargo: nombres.length
          ? nombres.length > 2
            ? "Varios cargos"
            : nombres.join(" · ")
          : "Sin perfil",
        meta: perfiles.reduce((s, p) => s + p.meta, 0),
        recibidas: ultimo ? ultimo.clientes[c.id] || 0 : null,
        porConfirmar: pendientes[c.id] || 0,
        comunidad: !!c.comunidad,
        perfiles,
      };
    });
  // Primero los que van peor; Comunidad siempre al final.
  const avance = (c: ResumenCliente) =>
    c.recibidas == null || !c.meta ? 1 : c.recibidas / c.meta;
  return lista.sort(
    (a, b) =>
      Number(a.comunidad) - Number(b.comunidad) ||
      avance(a) - avance(b) ||
      a.nombre.localeCompare(b.nombre, "es"),
  );
}
// P-21.37 (UX A4): la misma regla en todo el panel: bajo su meta = recibió hoy menos que su meta.
const bajoMeta = (c: ResumenCliente) => bajoSuMeta(c.recibidas, c.meta);
// «Le llega bien» (Oscar, 1 dic): la tarjeta del cliente lo muestra si se cumple en todos sus perfiles; si hoy va bajo
// su meta, manda «bajo su meta» y no se muestra.
export const llegaBien = (c: ResumenCliente) =>
  c.perfiles.length > 0 &&
  c.perfiles.every((p) => p.leLlegaBien) &&
  !bajoMeta(c);
// Desde 9 clientes las tarjetas pasan a dos columnas (decisión de Oscar, 14 nov).
const CLIENTES_EN_GRILLA = 9;
// P-21.37: la dona muestra cuánto de lo pedido hoy (la suma de las metas) ya recibieron los clientes. Antes era el
// «cupo diario» manual repartido por cargo.
function DonaMetas({
  recibidas,
  total,
}: {
  recibidas: number | null;
  total: number;
}) {
  const r = 42;
  const largo = 2 * Math.PI * r;
  const tramo =
    recibidas == null
      ? 0
      : (largo * Math.min(recibidas, total)) / Math.max(1, total);
  return (
    <svg
      className="dona-techo"
      viewBox="0 0 104 104"
      // P-21.40 (R1): la dona va a la derecha, después del texto; lo que dice ya lo dice «N de M recibidas hoy…» en
      // la tarjeta, así que el lector de pantalla no la repite (y el nombre del botón sigue terminando en su acción).
      aria-hidden="true"
      focusable="false"
    >
      <circle cx="52" cy="52" r={r} className="dona-fondo" />
      {tramo > 0 && (
        <circle
          cx="52"
          cy="52"
          r={r}
          stroke={colores[0]}
          strokeDasharray={`${Math.max(0, tramo - 2)} ${largo}`}
          transform="rotate(-90 52 52)"
        />
      )}
      <text x="52" y="55" textAnchor="middle" className="dona-cifra">
        {recibidas ?? total}
      </text>
      <text x="52" y="70" textAnchor="middle" className="dona-sub">
        {recibidas == null ? "pedidas" : `de ${total}`}
      </text>
    </svg>
  );
}

export function TarjetasResumen({
  clientes,
  diaConteo,
  recibidasDia,
  onCliente,
  perfiles,
  cargos,
  total,
  reales,
  comunidad,
  ultima,
  porConfirmar,
  borradores,
  go,
  onNuevoCliente,
}: {
  clientes: ResumenCliente[];
  diaConteo?: string;
  recibidasDia?: number;
  onCliente: (id: string) => void;
  perfiles: number;
  cargos: Cargo[];
  total: number;
  reales: number;
  comunidad: number;
  ultima?: Ejecucion;
  porConfirmar: number;
  borradores: Borrador[] | null;
  go: (t: string) => void;
  onNuevoCliente: () => void;
}) {
  const r = ultima?.resumen || {};
  const vivos = (borradores || []).filter((b) => b.estado !== "descartado");
  const enviados = vivos.filter((b) => b.estado === "enviado").length;
  const proxima = proximaBusqueda();
  const dia = proxima.toLocaleDateString("es-CO", {
    day: "numeric",
    timeZone: "America/Bogota",
  });
  const mes = proxima
    .toLocaleDateString("es-CO", { month: "short", timeZone: "America/Bogota" })
    .replace(".", "");
  const semana = proxima.toLocaleDateString("es-CO", {
    weekday: "long",
    timeZone: "America/Bogota",
  });
  const conCupo = cargos.filter((c) => c.cupo > 0);
  const bajos = clientes.filter(bajoMeta).length;
  const grilla = clientes.length >= CLIENTES_EN_GRILLA;
  const deHoy = diaConteo === hoyBogota();
  // P-21.37: lo recibido hoy de lo pedido (la suma de las metas, también la de Comunidad). La cifra la suma el
  // servidor (`recibidas` del día); si un servidor anterior no la trae, se suma aquí cliente por cliente.
  const recibidasHoy = deHoy
    ? (recibidasDia ?? clientes.reduce((s, c) => s + (c.recibidas || 0), 0))
    : null;
  return (
    <section className="resumen-grid resumen-b" aria-label="Resumen del panel">
      <div className="resumen-arriba">
        <button
          type="button"
          className={
            "tarjeta-resumen tarjeta-cupos " +
            (recibidasHoy == null || recibidasHoy >= total ? "green" : "amber")
          }
          onClick={() => go("Cargos y metas")}
        >
          {/* P-21.40 (R1, Oscar): el título arriba en una línea; debajo, los textos a la izquierda y la dona, grande
              y legible, a la derecha. P-21.37: sin cupo manual; lo pedido hoy es la suma de las metas. */}
          <span className="tarjeta-cabeza cupos-cabeza">
            <SlidersHorizontal size={17} />
            Metas del día
            <span className="cupos-cifras">
              {"· "}
              <b>{reales}</b> para clientes
              {comunidad > 0 && (
                <>
                  {" "}
                  · Comunidad <b>{comunidad}</b>
                </>
              )}
            </span>
          </span>
          <span className="cupos-texto">
            <span className="tarjeta-detalle">
              {recibidasHoy == null
                ? `Lo pedido hoy (suma de las metas): ${total}`
                : `${recibidasHoy} de ${total} recibidas hoy de lo pedido (suma de las metas)`}
            </span>
            <span className="cupos-leyenda">
              {/* Lo pedido por cargo (la suma de las metas de sus perfiles). */}
              {conCupo.map((c) => (
                <span key={c.id} title={c.nombre}>
                  <span className="nombre">{c.nombre}</span> <b>{c.cupo}</b>
                </span>
              ))}
            </span>
            <span className="tarjeta-accion">
              Editar cargos y metas
              <ArrowRight size={15} />
            </span>
          </span>
          <DonaMetas recibidas={recibidasHoy} total={total} />
        </button>

        <button
          type="button"
          className="tarjeta-resumen tarjeta-chica tarjeta-vacantes"
          onClick={() => go("Vacantes")}
        >
          <span className="tarjeta-cabeza">
            <BriefcaseBusiness size={16} />
            Vacantes
          </span>
          {/* Oscar (1 dic): la cifra grande es lo que LLEGÓ hoy a los clientes de la meta del día (la misma suma que la
              dona); lo que la búsqueda eligió por cargo queda en una línea chica. Antes decía «140 / 140» (lo elegido)
              cuando a las personas les llegaron 108. */}
          <strong className="tarjeta-numero">
            {recibidasHoy ?? "—"}
            <small> / {total}</small>
          </strong>
          <span className="tarjeta-detalle">
            {recibidasHoy != null
              ? `Llegaron hoy a tus clientes (meta del día: ${total})`
              : `La búsqueda de hoy aún no corre (meta del día: ${total})`}
          </span>
          {ultima && (
            <span className="tarjeta-detalle tarjeta-eligio">
              {`La búsqueda eligió ${r.vacantes_vigentes ?? r.vacantes ?? 0} por cargo, el ${fecha(ultima.fecha)}` +
                (ultima.terminada_en
                  ? ` · actualizada ${horaBogota(ultima.terminada_en)}`
                  : "")}
            </span>
          )}
          {ultima && (r.vacantes_anteriores ?? 0) > 0 && (
            <span className="tarjeta-detalle">
              +{r.vacantes_anteriores} de cargos que ya cambiaste hoy
            </span>
          )}
          <span className="tarjeta-accion">
            Ver vacantes
            <ArrowRight size={14} />
          </span>
        </button>

        <button
          type="button"
          className="tarjeta-resumen tarjeta-actividad"
          onClick={() => go("Historial")}
        >
          <span className="evento-fecha" aria-hidden="true">
            <b>{dia}</b>
            <span>{mes}</span>
          </span>
          <span className="evento-texto">
            <span className="tarjeta-cabeza">
              <Clock3 size={15} />
              Historial
            </span>
            <span className="evento-titulo">
              Próxima búsqueda: {semana} {dia} de {mes} · 6:30 a. m.
            </span>
            <span className="tarjeta-detalle">
              {ultima
                ? `Última, del ${fecha(ultima.fecha)}: ${r.vacantes_vigentes ?? r.vacantes ?? 0} vacantes` +
                  (diaConteo && bajos
                    ? ` · ${bajos} ${bajos === 1 ? "cliente" : "clientes"} bajo su meta`
                    : "")
                : "Aún no hay búsquedas registradas"}
            </span>
          </span>
          {ultima && (
            <span
              className={
                "pill " + (ultima.estado === "completa" ? "green" : "amber")
              }
            >
              {estadosEjecucion[ultima.estado] || ultima.estado}
            </span>
          )}
          <span className="tarjeta-accion">
            Ver historial
            <ArrowRight size={14} />
          </span>
        </button>
        {/* 18 nov: los 3 pasos del día, uno sobre otro, a la derecha del historial. */}
        <ol className="pasos-dia" aria-label="Tu día en 3 pasos">
          <li>
            <button
              type="button"
              className={"paso-dia" + (porConfirmar ? " pendiente" : "")}
              onClick={() => go("Por confirmar")}
            >
              <span className="paso-numero" aria-hidden="true">
                1
              </span>
              <span className="paso-texto">
                <strong>Revisa las dudosas</strong>
                <span>
                  {porConfirmar
                    ? `${porConfirmar} por confirmar`
                    : "Nada por confirmar"}
                </span>
              </span>
            </button>
          </li>
          <li>
            <button
              type="button"
              className={
                "paso-dia" +
                (vivos.length && enviados < vivos.length ? " pendiente" : "")
              }
              onClick={() => go("Mensajes")}
            >
              <span className="paso-numero" aria-hidden="true">
                2
              </span>
              <span className="paso-texto">
                <strong>Envía los mensajes</strong>
                <span>
                  {!borradores
                    ? "Ábrelos para prepararlos"
                    : vivos.length
                      ? `${vivos.length - enviados} de ${vivos.length} ${vivos.length === 1 ? "mensaje listo" : "mensajes listos"} para enviar por WhatsApp`
                      : "Aún no hay mensajes de hoy"}
                </span>
              </span>
            </button>
          </li>
          <li>
            <button
              type="button"
              className={"paso-dia" + (bajos ? " pendiente" : "")}
              onClick={() => go("Clientes")}
            >
              <span className="paso-numero" aria-hidden="true">
                3
              </span>
              <span className="paso-texto">
                <strong>Ajusta clientes y cargos</strong>
                <span>
                  {diaConteo && bajos
                    ? `${bajos} ${bajos === 1 ? "cliente bajo su meta" : "clientes bajo su meta"}`
                    : "Solo cuando haga falta"}
                </span>
              </span>
            </button>
          </li>
        </ol>
      </div>
      <div className="tarjeta-resumen tarjeta-clientes">
        <span className="tarjeta-cabeza clientes-cabeza">
          <span>
            <Users size={18} />
            Clientes
          </span>
          <button
            type="button"
            className="button secondary nuevo-cliente"
            onClick={onNuevoCliente}
          >
            <Plus size={16} />
            Nuevo cliente
          </button>
        </span>
        <strong className="tarjeta-numero">
          {clientes.length}
          <small>
            {" "}
            {clientes.length === 1 ? "activo" : "activos"}
            {diaConteo
              ? ` · ${bajos} bajo su meta`
              : ` · ${perfiles} ${perfiles === 1 ? "perfil" : "perfiles"}`}
          </small>
        </strong>
        {diaConteo && (
          <span className="tarjeta-detalle">
            {deHoy
              ? "Recibidas hoy de su meta del día"
              : `Recibidas en la búsqueda del ${fecha(diaConteo)} (la de hoy aún no corre)`}
          </span>
        )}
        {clientes.length > 0 && (
          <ul
            className={"clientes-lista" + (grilla ? " en-grilla" : "")}
            aria-label="Clientes y su avance"
          >
            {clientes.map((c) => {
              const pct =
                c.recibidas == null || !c.meta
                  ? 0
                  : Math.min(100, Math.round((c.recibidas / c.meta) * 100));
              const cifra =
                c.recibidas == null
                  ? `— de ${c.meta}`
                  : `${c.recibidas} de ${c.meta}`;
              const pendiente = `${c.porConfirmar} por confirmar`;
              // 18 nov (caso Juan: «0 de 10» y 7 en Mensajes): su mensaje de hoy puede llevar vacantes de días
              // anteriores que nunca recibió; la tarjeta lo dice para que las dos pantallas cuadren.
              const borrador = (borradores || []).find(
                (b) =>
                  b.cliente_id === c.id &&
                  (b.estado === "pendiente" || b.estado === "abierto"),
              );
              const porEnviar = borrador?.vacantes.length || 0;
              const origen = borrador ? origenMensaje(borrador) : "";
              return (
                <li key={c.id}>
                  <button
                    type="button"
                    className={
                      "cliente-mini" +
                      (bajoMeta(c) ? " bajo" : "") +
                      (c.comunidad ? " es-comunidad" : "")
                    }
                    // WCAG 2.5.3 (axe 4.14): sin aria-label; el nombre accesible sale del texto visible, con las
                    // partes que solo oye el lector de pantalla en .sr-only (control por voz: se dice lo que se ve).
                    // Se oye: «Ana (Comunidad): Product Designer, 3 de 17, 1 por confirmar, bajo su meta. Ver detalle».
                    onClick={() => onCliente(c.id)}
                  >
                    {/* 18 nov: la cifra grande arriba a la derecha; «por confirmar» como alerta con su número. */}
                    <span className="cliente-arriba">
                      <span className="cliente-texto">
                        <strong>
                          {c.nombre}
                          {c.porConfirmar > 0 && (
                            <span
                              className="cliente-alerta"
                              title={pendiente}
                              aria-hidden="true"
                            >
                              {c.porConfirmar}
                            </span>
                          )}
                          {c.comunidad && (
                            <>
                              <span className="sr-only"> (</span>
                              <DistintivoComunidad />
                              <span className="sr-only">)</span>
                            </>
                          )}
                        </strong>
                        <span className="sr-only">: </span>
                        <span>{c.cargo}</span>
                      </span>
                      <span className="sr-only">, </span>
                      {c.recibidas == null ? (
                        <>
                          <span className="cliente-cifra" aria-hidden="true">
                            {cifra}
                          </span>
                          <span className="sr-only">meta de {c.meta}</span>
                        </>
                      ) : (
                        <span className="cliente-cifra">{cifra}</span>
                      )}
                      <span className="sr-only">
                        {`, ${pendiente}${bajoMeta(c) ? ", bajo su meta" : ""}${llegaBien(c) ? ", le llega bien" : ""}. Ver detalle`}
                      </span>
                    </span>
                    <span className="cliente-barra" aria-hidden="true">
                      <span style={{ width: pct + "%" }} />
                    </span>
                    {/* El nombre accesible ya lo dice en .sr-only (como «bajo su meta»); la marca visible no se repite. */}
                    {llegaBien(c) && <LeLlegaBien oculto />}
                    {porEnviar > 0 && (
                      <span className="cliente-por-enviar">
                        <span className="sr-only">, </span>
                        {porEnviar} {porEnviar === 1 ? "lista" : "listas"} para
                        enviar por WhatsApp
                        {origen && ` (${origen})`}
                      </span>
                    )}
                  </button>
                </li>
              );
            })}
          </ul>
        )}
        <button
          type="button"
          className="ver-todos"
          onClick={() => go("Clientes")}
        >
          {clientes.length === 1
            ? "Ver el cliente"
            : `Ver los ${clientes.length} clientes`}
          <ArrowRight size={15} />
        </button>
      </div>
    </section>
  );
}
