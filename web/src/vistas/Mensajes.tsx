// Mensajes de WhatsApp del día (contratos v10 y v31): nada se envía solo. P-21.42: vista de chat y plantilla.
import { useEffect, useRef, useState } from "react";
import {
  ArrowLeft,
  Check,
  Copy,
  Loader2,
  MessageCircle,
  PencilLine,
  RefreshCw,
  Send,
  Undo2,
} from "lucide-react";
import { api } from "../api";
import { Ayuda, Empty, origenMensaje } from "../comunes";
import type { Cliente, Borrador, Notificar } from "../types";
import { EditarPlantilla } from "./EditarPlantilla";

export const estadosMensaje: Record<Borrador["estado"], string> = {
  pendiente: "Por enviar",
  abierto: "Abierto en WhatsApp",
  enviado: "Enviado",
  descartado: "Descartado",
};

export function Mensajes({
  clientes,
  notify,
}: {
  clientes: Cliente[];
  notify: Notificar;
}) {
  const [lista, setLista] = useState<Borrador[] | null>(null);
  const [soloPendientes, setSoloPendientes] = useState(true);
  const [ocupado, setOcupado] = useState(false);
  const [plantilla, setPlantilla] = useState(false);
  // P-21.42 (R16): como un chat. La persona elegida y, en el celular, qué pantalla se ve (lista o mensaje).
  const [elegido, setElegido] = useState<string | null>(null);
  const [vistaMovil, setVistaMovil] = useState<"lista" | "mensaje">("lista");
  const tituloMensaje = useRef<HTMLHeadingElement>(null);
  // Sube cuando el servidor ya guardó un cambio: «Mandarme todos» se rehace con lo guardado (no antes).
  const [guardados, setGuardados] = useState(0);
  // Sube con cada lectura del servidor: el texto del mensaje se rehace solo entonces (no si falla un cambio, para no
  // perder lo que el operador escribió).
  const [lectura, setLectura] = useState(0);
  async function cargar() {
    try {
      const r = await api<{ borradores: Borrador[] }>("/borradores");
      setLista(r.borradores);
      setLectura((n) => n + 1);
    } catch (e) {
      notify((e as Error).message, true);
      setLista([]);
    }
  }
  useEffect(() => {
    cargar();
  }, []);
  // Contrato v31: el cambio se ve al momento; si el servidor lo rechaza, se deshace y se avisa.
  async function cambiar(b: Borrador, cambios: Partial<Borrador>) {
    const poner = (datos: Partial<Borrador>) =>
      setLista((l) =>
        (l || []).map((x) => (x.id === b.id ? { ...x, ...datos } : x)),
      );
    poner(cambios);
    try {
      const r = await api<Borrador>("/borradores/" + b.id, {
        method: "PATCH",
        body: JSON.stringify(cambios),
      });
      // El enlace de WhatsApp lo calcula la lista; la respuesta del cambio no lo trae.
      poner({ ...r, enlace: b.enlace, pocas: b.pocas });
      setGuardados((n) => n + 1);
    } catch (e) {
      poner(b);
      notify((e as Error).message, true);
    }
  }
  async function generar() {
    setOcupado(true);
    try {
      const r = await api<{
        generados: number;
        conservados: number;
        sin_vacantes?: number;
        sin_contacto?: number;
        por_recomprobar?: number;
        clientes_activos?: number;
      }>("/borradores/generar", { method: "POST" });
      // Contrato v10: explicar por qué no salió nada, en lugar de un aviso genérico (13 nov).
      const razones: string[] = [];
      if (r.sin_contacto)
        razones.push(
          `${r.sin_contacto} de ${r.clientes_activos ?? r.sin_contacto} clientes sin WhatsApp o sin consentimiento (agrégalos en «Editar cliente»)`,
        );
      if (r.sin_vacantes)
        razones.push(
          `${r.sin_vacantes} clientes sin vacantes listas hoy` +
            (r.por_recomprobar
              ? ` (${r.por_recomprobar} esperan que se recompruebe su enlace; vuelve a intentarlo en una hora)`
              : ""),
        );
      if (r.conservados)
        razones.push(
          `${r.conservados} mensajes ya abiertos, enviados o editados no se tocaron`,
        );
      notify(
        r.generados
          ? `${r.generados} mensajes preparados.` +
              (razones.length ? " " + razones.join(". ") + "." : "")
          : "No se preparó ningún mensaje: " +
              (razones.join(". ") || "no hay vacantes listas nuevas") +
              ".",
        !r.generados,
      );
      await cargar();
    } catch (e) {
      notify((e as Error).message, true);
    } finally {
      setOcupado(false);
    }
  }
  const nombre = (id: string) =>
    clientes.find((c) => c.id === id)?.nombre || "Cliente";
  // La persona elegida sigue en la lista aunque se marque enviada o descartada con «Solo pendientes»: así un doble
  // clic en «Marcar como enviado» no marca a la siguiente sin verla (revisión Thermos).
  const visibles = (lista || []).filter(
    (b) =>
      !soloPendientes ||
      b.estado === "pendiente" ||
      b.estado === "abierto" ||
      b.id === elegido,
  );
  const actual = visibles.find((b) => b.id === elegido) || visibles[0];
  const creados = (lista || []).filter((b) => b.estado !== "descartado");
  const enviados = creados.filter((b) => b.estado === "enviado").length;
  function elegir(b: Borrador) {
    setElegido(b.id);
    setVistaMovil("mensaje");
    // En el celular el mensaje ocupa la pantalla: el foco va a su título para leerlo y volver con un toque.
    if (window.matchMedia("(max-width: 720px)").matches)
      requestAnimationFrame(() => tituloMensaje.current?.focus());
  }
  async function copiar(b: Borrador) {
    // Regla de no enviar dos veces: un mensaje ya enviado no se vuelve a copiar desde aquí.
    if (b.estado === "enviado")
      return notify(
        `El mensaje de ${nombre(b.cliente_id)} ya está marcado como enviado. Si no lo enviaste, pulsa «No lo envié».`,
        true,
      );
    try {
      await navigator.clipboard.writeText(b.texto);
      notify(`Mensaje de ${nombre(b.cliente_id)} copiado: pégalo en WhatsApp.`);
    } catch {
      notify("No se pudo copiar; selecciona el texto.", true);
    }
  }
  return (
    <section className="card activity mensajes">
      <div className="section-title">
        <h2>
          Mensajes de hoy{" "}
          <Ayuda etiqueta="mensajes">
            Para que una persona reciba su mensaje, en «Clientes» añade su
            WhatsApp y marca que aceptó recibir vacantes. Nada se envía solo:
            elige a la persona en la lista, revisa su mensaje y pulsa «Abrir en
            WhatsApp» (o copia el mensaje y pégalo). Después, «Marcar como
            enviado».
          </Ayuda>
        </h2>
        <div className="alerts-actions">
          <label className="check-line">
            <input
              type="checkbox"
              checked={soloPendientes}
              onChange={(e) => setSoloPendientes(e.target.checked)}
            />
            Solo pendientes
          </label>
          <button
            type="button"
            className="button secondary"
            onClick={() => setPlantilla(true)}
          >
            <PencilLine size={14} /> Editar plantilla
          </button>
          <button
            type="button"
            className="button secondary"
            disabled={ocupado}
            onClick={generar}
          >
            <RefreshCw size={14} /> Preparar mensajes
          </button>
        </div>
      </div>
      <ParaMi
        notify={notify}
        cambios={
          guardados + ":" + (lista || []).map((b) => b.id + b.estado).join()
        }
      />
      {!!creados.length && (
        <p className="mensajes-cuenta" role="status">
          Enviados hoy: {enviados} de {creados.length}
        </p>
      )}
      {lista === null ? (
        <p className="muted">
          <Loader2 size={14} className="spin" /> Cargando mensajes…
        </p>
      ) : !actual ? (
        <Empty
          icon={MessageCircle}
          title="No hay mensajes por enviar"
          texto="Los mensajes se preparan solos cada mañana tras la búsqueda. También puedes pulsar «Preparar mensajes»."
        />
      ) : (
        <div className="chat" data-vista={vistaMovil}>
          <ul className="chat-lista" aria-label="Personas con mensaje">
            {visibles.map((b) => (
              <li
                key={b.id}
                className={
                  "chat-persona" + (b.id === actual.id ? " elegida" : "")
                }
              >
                <button
                  type="button"
                  className="chat-elegir"
                  aria-current={b.id === actual.id ? "true" : undefined}
                  onClick={() => elegir(b)}
                >
                  <strong>{nombre(b.cliente_id)}</strong>
                  <span className="muted">
                    {b.cargos.join(" · ") || "Sin cargo"}
                  </span>
                  <span
                    className={
                      "pill " + (b.estado === "enviado" ? "green" : "amber")
                    }
                  >
                    {estadosMensaje[b.estado]}
                  </span>
                </button>
                <button
                  type="button"
                  className="icon chat-copiar"
                  aria-label={`Copiar el mensaje de ${nombre(b.cliente_id)} para WhatsApp`}
                  title="Copiar para WhatsApp"
                  aria-disabled={b.estado === "enviado" || undefined}
                  onClick={() => copiar(b)}
                >
                  <Copy size={16} />
                </button>
              </li>
            ))}
          </ul>
          <article className="chat-panel mensaje" aria-labelledby="chat-titulo">
            <button
              type="button"
              className="text-button chat-volver"
              onClick={() => {
                setVistaMovil("lista");
                // El foco vuelve a la persona que se estaba viendo.
                requestAnimationFrame(() =>
                  document
                    .querySelector<HTMLButtonElement>(
                      ".chat-persona.elegida .chat-elegir",
                    )
                    ?.focus(),
                );
              }}
            >
              <ArrowLeft size={14} /> Volver a la lista
            </button>
            <div className="mensaje-top">
              <div>
                <h3 id="chat-titulo" ref={tituloMensaje} tabIndex={-1}>
                  {nombre(actual.cliente_id)}
                </h3>
                <p className="muted">
                  {actual.cargos.join(" · ")} · {actual.vacantes.length}{" "}
                  {actual.vacantes.length === 1 ? "vacante" : "vacantes"}
                  {/* Contrato v46: de qué día son (caso Juan: «0 de 10» en el Resumen y 7 aquí). */}
                  {origenMensaje(actual) && ` · ${origenMensaje(actual)}`}
                  {actual.pocas &&
                    !actual.anteriores &&
                    " · hoy hubo menos de 5"}
                </p>
              </div>
              <span
                className={
                  "pill " + (actual.estado === "enviado" ? "green" : "amber")
                }
              >
                {estadosMensaje[actual.estado]}
              </span>
            </div>
            <label className="sr-only" htmlFor={"texto-" + actual.id}>
              Mensaje para {nombre(actual.cliente_id)}
            </label>
            <textarea
              // Se rehace si el servidor cambia el texto (p. ej. al aplicar una plantilla nueva).
              key={actual.id + ":" + lectura}
              id={"texto-" + actual.id}
              defaultValue={actual.texto}
              rows={14}
              readOnly={actual.estado === "enviado"}
              onBlur={(e) =>
                e.target.value !== actual.texto &&
                cambiar(actual, { texto: e.target.value })
              }
            />
            <div className="alerts-actions">
              {actual.estado === "enviado" ? (
                // Ya enviado: no se ofrece abrirlo ni copiarlo otra vez (no enviar dos veces).
                <button
                  type="button"
                  className="text-button"
                  onClick={() => cambiar(actual, { estado: "abierto" })}
                >
                  <Undo2 size={14} /> No lo envié
                </button>
              ) : actual.estado === "descartado" ? (
                <button
                  type="button"
                  className="text-button"
                  onClick={() => cambiar(actual, { estado: "pendiente" })}
                >
                  <Undo2 size={14} /> Recuperar
                </button>
              ) : (
                <>
                  <button
                    type="button"
                    className="text-button"
                    onClick={() => {
                      setElegido(actual.id);
                      cambiar(actual, { estado: "descartado" });
                    }}
                  >
                    Descartar
                  </button>
                  <button
                    type="button"
                    className="button secondary"
                    onClick={() => copiar(actual)}
                  >
                    <Copy size={14} /> Copiar
                  </button>
                  <button
                    type="button"
                    className="button secondary"
                    onClick={() => {
                      setElegido(actual.id);
                      cambiar(actual, { estado: "enviado" });
                    }}
                  >
                    <Check size={14} /> Marcar como enviado
                  </button>
                  {actual.enlace && (
                    <a
                      className="button primary"
                      href={actual.enlace}
                      target="_blank"
                      rel="noreferrer"
                      onClick={() =>
                        actual.estado === "pendiente" &&
                        cambiar(actual, { estado: "abierto" })
                      }
                    >
                      <MessageCircle size={14} /> Abrir en WhatsApp
                    </a>
                  )}
                </>
              )}
            </div>
          </article>
        </div>
      )}
      {plantilla && (
        <EditarPlantilla
          mensajesHoy={creados.length}
          notify={notify}
          onClose={() => setPlantilla(false)}
          onGuardada={cargar}
        />
      )}
    </section>
  );
}

type ParaOperador = { texto: string; enlace: string; clientes: number };

// Contrato v46 (decisión de Oscar, 18 nov): «Mandarme todos a mi WhatsApp» es UN mensaje a su propio chat, con un
// enlace corto por cliente, y un solo clic. El enlace se prepara solo al abrir Mensajes y cada vez que cambian los
// mensajes, así el botón es un enlace de verdad (sin ventanas bloqueadas). Nada se envía solo.
function ParaMi({
  notify,
  cambios,
}: {
  notify: Notificar;
  cambios: string; // cambia cuando cambian los mensajes del día
}) {
  const [numero, setNumero] = useState("");
  const [guardado, setGuardado] = useState("");
  const [paraMi, setParaMi] = useState<ParaOperador | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    api<{ telefono: string }>("/ajustes/operador")
      .then((r) => {
        // Si ya se escribió algo mientras cargaba, se respeta.
        setNumero((actual) => actual || r.telefono);
        setGuardado(r.telefono);
      })
      .catch(() => undefined);
  }, []);
  useEffect(() => {
    if (!guardado) return;
    let vigente = true;
    api<ParaOperador>("/borradores/para-mi")
      .then((r) => {
        if (!vigente) return;
        setParaMi(r);
        setError("");
      })
      .catch((e) => {
        if (!vigente) return;
        setParaMi(null); // sin enlace viejo: dice por qué
        setError((e as Error).message);
      });
    return () => {
      vigente = false;
    };
  }, [guardado, cambios]);
  async function guardar() {
    try {
      const r = await api<{ telefono: string }>("/ajustes/operador", {
        method: "PUT",
        body: JSON.stringify({ telefono: numero }),
      });
      setNumero(r.telefono);
      setGuardado(r.telefono);
      if (!r.telefono) setParaMi(null);
      notify(r.telefono ? "Tu número quedó guardado." : "Número borrado.");
    } catch (e) {
      notify((e as Error).message, true);
    }
  }
  const listo = Boolean(guardado && paraMi?.enlace);
  const motivo = !guardado
    ? "Guarda primero tu número."
    : error ||
      (paraMi && !paraMi.clientes
        ? "No hay mensajes por enviar con WhatsApp del cliente."
        : "Preparando…");
  return (
    <div className="para-mi">
      <div className="field">
        <label htmlFor="operador-telefono">Mi número</label>
        <div className="para-mi-numero">
          <input
            id="operador-telefono"
            type="tel"
            inputMode="tel"
            autoComplete="off"
            placeholder="+57 300 123 4567"
            value={numero}
            onChange={(e) => setNumero(e.target.value)}
          />
          <button
            type="button"
            className="button secondary"
            disabled={numero === guardado}
            onClick={guardar}
          >
            Guardar
          </button>
        </div>
      </div>
      {listo ? (
        <a
          className="button primary"
          href={paraMi!.enlace}
          target="_blank"
          rel="noreferrer"
        >
          <Send size={15} />
          Mandarme todos a mi WhatsApp
        </a>
      ) : (
        <button
          type="button"
          className="button primary"
          aria-disabled="true"
          onClick={() => notify(motivo, true)}
        >
          <Send size={15} />
          Mandarme todos a mi WhatsApp
        </button>
      )}
      {/* 18 nov (Oscar): copiar el mismo mensaje, con sus saltos de línea y espacios, para pegarlo donde quiera. */}
      <button
        type="button"
        className="button secondary"
        aria-disabled={!listo}
        onClick={async () => {
          if (!listo) return notify(motivo, true);
          try {
            await navigator.clipboard.writeText(paraMi!.texto);
            notify("Mensaje copiado: pégalo donde quieras.");
          } catch {
            notify("No se pudo copiar el mensaje.", true);
          }
        }}
      >
        <Copy size={15} />
        Copiar mensaje
      </button>
      {listo && (
        <span className="muted para-mi-cuantos">
          Un solo mensaje con {paraMi!.clientes}{" "}
          {paraMi!.clientes === 1 ? "cliente" : "clientes"}
        </span>
      )}
      <Ayuda etiqueta="mandarme todos">
        Abre tu propio WhatsApp con un solo mensaje listo: un enlace corto por
        cliente. Lo envías, y desde el teléfono tocas cada enlace: se abre el
        chat del cliente con su mensaje y lo envías. Los enlaces valen solo hoy
        y mientras el mensaje no esté enviado.
      </Ayuda>
    </div>
  );
}
