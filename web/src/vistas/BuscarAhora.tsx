// 18 nov (pedido de Oscar): «Buscar ahora» en el Resumen, para no tener que ir a GitHub el día que GitHub no lanza la
// búsqueda de las 6:30. El servidor la lanza con su propia llave de GitHub (panel/acciones.py); sin esa llave el botón
// no aparece. Mientras hay una en cola o corriendo, o si otra tarea ocupa el turno, el botón no deja lanzar y dice por
// qué (aria-disabled: sigue enfocable y el foco no se pierde al cerrar el diálogo).
// Contrato v49: el mismo botón en el detalle de un cliente (`cliente`): busca solo para sus perfiles que no llegan a
// su meta (o, si hoy aún no hay búsqueda, hace la del día con sus perfiles primero). El servidor decide y guarda los
// perfiles; el navegador solo manda el cliente.
// P-21.11 (decisión de Oscar, 30 nov): en el Resumen, el botón abre un menú con tres opciones explícitas: «Para todos»,
// «Solo los que van bajos (N)» y «Para un perfil…» (buscador con autocompletar, máx. 8 resultados). En el detalle del
// cliente, cada perfil tiene «Buscar solo para este perfil» (`pedirPerfil`). El servidor decide y guarda los perfiles.
import { useCallback, useEffect, useId, useRef, useState } from "react";
import type { KeyboardEvent } from "react";
import { ChevronDown, Loader2, Search } from "lucide-react";
import { api } from "../api";
import { Dialog, horaBogota } from "../comunes";

type Corrida = {
  estado:
    "en_cola" | "corriendo" | "success" | "failure" | "cancelled" | string;
  creada: string;
};
// Contrato v45: qué hará el botón, decidido por el servidor. v49: «pedido» es el de un cliente cuando hoy ya hay lote.
// P-21.11: «todos» (para todos cuando la de hoy ya corrió) y «perfil» (un perfil).
type Plan = {
  tipo: "completa" | "faltantes" | "pedido" | "todos" | "perfil" | "nada";
  motivo: string;
  detalle?: string; // qué pasa después de pedirla (texto del servidor)
  faltan: {
    perfil_id: string;
    cliente: string;
    cargo: string;
    hoy: number;
    meta: number;
  }[];
};
type EstadoBusqueda = {
  disponible: boolean;
  en_curso?: Corrida | null;
  ocupado?: string | null;
  ultima_pedida?: Corrida | null;
  plan: Plan; // siempre viene cuando `disponible`
  opciones?: { todos: Plan; bajos: Plan }; // P-21.11: solo en el Resumen
};
type Sugerido = {
  perfil_id: string;
  cliente: string;
  cargo: string;
  meta: number;
};
// Qué se va a pedir: lo decide el servidor con datos frescos; el navegador solo manda la opción o el perfil.
type Pedido =
  | { tipo: "auto" } // v45/v49: el servidor decide (detalle del cliente)
  | { tipo: "todos" }
  | { tipo: "bajos" }
  | { tipo: "perfil"; id?: string; nombre?: string; plan?: Plan };

const ESPERA_PEDIDA = 180_000; // ms: GitHub tarda unos segundos (o más) en listar la corrida pedida
const TIEMPOS: Record<string, string> = {
  completa:
    "Empieza en unos minutos y tarda alrededor de una hora y media; puedes cerrar el panel.",
  todos: "Tarda unos 45 minutos; puedes cerrar el panel.",
  faltantes: "Tarda unos 30 minutos; puedes cerrar el panel.",
  pedido: "Tarda unos 30 minutos; puedes cerrar el panel.",
  perfil: "Tarda unos 15 a 20 minutos; puedes cerrar el panel.",
};

export function BuscarAhora({
  sinAplicar,
  onAplicar,
  revision,
  cliente,
  pedirPerfil,
  demo,
  onAviso,
  onTermino,
}: {
  sinAplicar: boolean; // hay cambios que la búsqueda no va a usar
  // Contrato v49: aplicar los cambios antes de buscar (true si quedaron en uso).
  onAplicar?: () => Promise<boolean>;
  revision?: number; // versión en uso: al cambiar, se vuelve a pedir el plan
  cliente?: { id: string; nombre: string };
  // P-21.11: «Buscar solo para este perfil» desde el detalle del cliente (`n` cambia en cada clic).
  pedirPerfil?: { id: string; nombre: string; n: number } | null;
  demo: boolean;
  onAviso: (texto: string, error?: boolean) => void;
  onTermino: () => void;
}) {
  const [estado, setEstado] = useState<EstadoBusqueda | null>(null);
  const [pedidaEn, setPedidaEn] = useState<number | null>(null);
  const [pedido, setPedido] = useState<Pedido | null>(null);
  const [menu, setMenu] = useState(false);
  const [enviando, setEnviando] = useState(false);
  const boton = useRef<HTMLButtonElement>(null);
  const corria = useRef(false); // el servidor la vio en cola o corriendo
  const avisada = useRef(""); // corrida cancelada ya avisada
  const callbacks = useRef({ onTermino, onAviso });
  useEffect(() => {
    callbacks.current = { onTermino, onAviso };
  }, [onTermino, onAviso]);
  const clienteId = cliente?.id || "";
  const idMenu = useId();

  const leer = useCallback(() => {
    api<EstadoBusqueda>(
      "/busqueda" +
        (clienteId ? "?cliente_id=" + encodeURIComponent(clienteId) : ""),
    )
      .then((e) => {
        if (e.en_curso) setPedidaEn(null);
        if (corria.current && !e.en_curso) callbacks.current.onTermino();
        corria.current = Boolean(e.en_curso);
        const c = e.ultima_pedida;
        if (
          !e.en_curso &&
          c?.estado === "cancelled" &&
          avisada.current !== c.creada
        ) {
          avisada.current = c.creada;
          callbacks.current.onAviso(
            `GitHub canceló la búsqueda pedida a las ${horaBogota(c.creada)} (otra tarea tomó su turno). Puedes volver a pedirla.`,
            true,
          );
        }
        setEstado(e);
      })
      .catch(() =>
        setEstado(
          (v) =>
            v ?? {
              disponible: false,
              plan: { tipo: "completa", motivo: "", faltan: [] },
            },
        ),
      );
  }, [clienteId]);
  useEffect(leer, [leer]);
  // Al cambiar la versión en uso se vuelve a pedir el plan. 12.5: no cuando llega la primera (el arranque ya lo pidió).
  const revisionVista = useRef(revision);
  useEffect(() => {
    if (revision === revisionVista.current) return;
    const antes = revisionVista.current;
    revisionVista.current = revision;
    if (antes !== undefined) leer();
  }, [revision, leer]);

  // La corrida pedida se muestra «En cola» hasta que GitHub la liste, como mucho ESPERA_PEDIDA.
  useEffect(() => {
    if (pedidaEn === null) return;
    const t = window.setTimeout(() => setPedidaEn(null), ESPERA_PEDIDA);
    return () => window.clearTimeout(t);
  }, [pedidaEn]);
  const esperandoLista = pedidaEn !== null;
  const enCurso: Corrida | null =
    estado?.en_curso ??
    (esperandoLista
      ? { estado: "en_cola", creada: new Date(pedidaEn!).toISOString() }
      : null);
  const activo = Boolean(enCurso);
  useEffect(() => {
    if (!activo) return;
    const t = window.setInterval(leer, demo || esperandoLista ? 5000 : 30000);
    return () => window.clearInterval(t);
  }, [activo, demo, esperandoLista, leer]);

  const ocupadoPor = enCurso
    ? `Ya hay una búsqueda ${enCurso.estado === "en_cola" ? "en cola" : "corriendo"}.`
    : estado?.ocupado || "";

  // P-21.11: el botón de un perfil abre el diálogo con su plan (o dice por qué no se puede ahora).
  // Empieza en el pedido actual: al abrir otro cliente, un pedido viejo no vuelve a abrir el diálogo (Thermos).
  const ultimoPedido = useRef(pedirPerfil?.n ?? 0);
  useEffect(() => {
    if (!pedirPerfil || pedirPerfil.n === ultimoPedido.current) return;
    ultimoPedido.current = pedirPerfil.n;
    if (ocupadoPor) callbacks.current.onAviso(ocupadoPor, true);
    else elegirPerfil(pedirPerfil.id, pedirPerfil.nombre);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pedirPerfil]);

  function elegirPerfil(id: string, nombre: string) {
    setPedido({ tipo: "perfil", id, nombre });
    api<EstadoBusqueda>("/busqueda?perfil_id=" + encodeURIComponent(id))
      .then((e) =>
        setPedido((p) =>
          p?.tipo === "perfil" && p.id === id ? { ...p, plan: e.plan } : p,
        ),
      )
      .catch((e) => {
        setPedido(null);
        onAviso((e as Error).message, true);
      });
  }

  if (!estado?.disponible) return null;

  const opciones = !cliente ? estado.opciones : undefined;
  const bajos = opciones?.bajos;
  const nBajos = bajos?.tipo === "faltantes" ? bajos.faltan.length : 0;
  const plan: Plan | undefined =
    pedido?.tipo === "todos"
      ? opciones?.todos
      : pedido?.tipo === "bajos"
        ? bajos
        : pedido?.tipo === "perfil"
          ? pedido.plan
          : estado.plan;

  async function lanzar(aplicarAntes = false) {
    if (!pedido) return;
    setEnviando(true);
    try {
      if (aplicarAntes && onAplicar && !(await onAplicar())) return;
      const cuerpo =
        pedido.tipo === "perfil"
          ? { perfil_id: pedido.id }
          : pedido.tipo === "todos" || pedido.tipo === "bajos"
            ? { opcion: pedido.tipo }
            : clienteId
              ? { cliente_id: clienteId }
              : {};
      const r = await api<{ tipo: Plan["tipo"] }>("/busqueda", {
        method: "POST",
        body: JSON.stringify(cuerpo),
      });
      setPedido(null);
      setPedidaEn(Date.now());
      const tiempo = TIEMPOS[r.tipo] || TIEMPOS.completa;
      onAviso(
        r.tipo === "faltantes"
          ? `Búsqueda pedida para quienes no llegan a su meta. ${tiempo}`
          : r.tipo === "todos"
            ? `Búsqueda pedida para todos, sin repetir lo de hoy. ${tiempo}`
            : r.tipo === "perfil"
              ? `Búsqueda pedida para ${pedido.tipo === "perfil" ? pedido.nombre : "el perfil"}. ${tiempo}`
              : r.tipo === "pedido"
                ? `Búsqueda pedida para ${cliente?.nombre}. ${tiempo}`
                : "Búsqueda del día pedida" +
                  (pedido.tipo === "perfil"
                    ? `, con ${pedido.nombre} primero`
                    : cliente
                      ? `, con los perfiles de ${cliente.nombre} primero`
                      : "") +
                  `. ${tiempo}`,
      );
    } catch (e) {
      onAviso((e as Error).message, true);
      leer();
    } finally {
      setEnviando(false);
    }
  }

  // Antes de abrir un diálogo, el foco vuelve al botón: al cerrarlo, el diálogo lo devuelve ahí (WCAG 2.4.3).
  function abrir(p: Pedido) {
    boton.current?.focus();
    setMenu(false);
    setPedido(p);
  }

  const bloqueo =
    ocupadoPor ||
    (cliente && estado.plan.tipo === "nada" ? estado.plan.motivo : "");
  const titulo = cliente
    ? `Buscar ahora para ${cliente.nombre}`
    : "Buscar ahora";
  const etiqueta = enCurso
    ? `${enCurso.estado === "en_cola" ? "En cola" : "Buscando"} desde ${horaBogota(enCurso.creada)}`
    : titulo;
  const tituloDialogo =
    pedido?.tipo === "todos"
      ? "Buscar ahora para todos"
      : pedido?.tipo === "bajos"
        ? "Buscar ahora solo para los que van bajos"
        : pedido?.tipo === "perfil"
          ? "Buscar ahora para un perfil"
          : titulo;
  const varios =
    plan &&
    ["faltantes", "pedido", "perfil"].includes(plan.tipo) &&
    plan.faltan.length > 0;
  // Un perfil recién creado aún no está en uso: «Aplicar y buscar» lo aplica y el servidor decide con datos frescos.
  const puedeLanzar =
    plan && plan.tipo !== "nada" && (pedido?.tipo !== "perfil" || !!pedido.id);
  return (
    <>
      <span className="buscar-ahora">
        <button
          ref={boton}
          type="button"
          className="button secondary"
          aria-disabled={Boolean(bloqueo) || enviando}
          aria-haspopup={opciones ? "menu" : undefined}
          aria-expanded={opciones ? menu : undefined}
          aria-controls={opciones && menu ? idMenu : undefined}
          title={
            bloqueo ||
            (cliente
              ? `Busca ahora vacantes para ${cliente.nombre}`
              : "Elige para quién buscar ahora")
          }
          onClick={() => {
            if (bloqueo) onAviso(bloqueo, true);
            else if (enviando) return;
            else if (opciones) setMenu((m) => !m);
            else setPedido({ tipo: "auto" });
          }}
        >
          {enCurso ? (
            <Loader2 size={16} className="spin" />
          ) : (
            <Search size={16} />
          )}
          {etiqueta}
          {opciones && !enCurso && <ChevronDown size={14} aria-hidden="true" />}
        </button>
        {opciones && menu && (
          <MenuOpciones
            id={idMenu}
            todos={opciones.todos}
            nBajos={nBajos}
            motivoBajos={
              bajos?.tipo === "completa"
                ? "Hoy todavía no corre la búsqueda del día: usa «Para todos»."
                : bajos?.motivo || ""
            }
            onElegir={(t) =>
              abrir(t === "perfil" ? { tipo: "perfil" } : { tipo: t })
            }
            onNoDisponible={(m) => onAviso(m, true)}
            onCerrar={(volver) => {
              setMenu(false);
              if (volver) boton.current?.focus();
            }}
          />
        )}
      </span>
      {pedido && (
        <Dialog
          titulo={tituloDialogo}
          subtitulo={
            pedido.tipo === "perfil"
              ? "Busca solo para un perfil, aunque ya haya llegado a su meta."
              : pedido.tipo === "todos"
                ? "Busca para todos los perfiles activos."
                : pedido.tipo === "bajos"
                  ? "Busca solo para quienes hoy no llegan a su meta."
                  : cliente
                    ? "Busca solo lo que le falta hoy a este cliente."
                    : "Revisa si hoy ya corrió la búsqueda y busca lo que haga falta."
          }
          onClose={() => !enviando && setPedido(null)}
        >
          {pedido.tipo === "perfil" && !pedido.id && (
            <BuscarPerfil
              onElegir={(s) =>
                elegirPerfil(s.perfil_id, `${s.cliente} · ${s.cargo}`)
              }
            />
          )}
          {pedido.tipo === "perfil" && pedido.id && (
            <p className="buscar-perfil-elegido">
              <strong>{pedido.nombre}</strong>
            </p>
          )}
          {pedido.tipo === "perfil" && pedido.id && !plan && (
            <p className="helper" role="status">
              <Loader2 size={14} className="spin" /> Revisando qué hará la
              búsqueda…
            </p>
          )}
          {plan && <p className="helper note">{plan.motivo}</p>}
          {varios && plan && (
            <ul
              className="faltan-lista"
              aria-label={
                plan.tipo === "perfil"
                  ? "Lo que lleva hoy"
                  : "Quiénes no llegan a su meta"
              }
            >
              {plan.faltan.slice(0, 8).map((f) => (
                <li key={f.perfil_id}>
                  <span>
                    {cliente || plan.tipo === "perfil"
                      ? f.cargo
                      : `${f.cliente} · ${f.cargo}`}
                  </span>
                  <strong>
                    {f.hoy} de {f.meta}
                  </strong>
                </li>
              ))}
              {plan.faltan.length > 8 && (
                <li>
                  <span>y {plan.faltan.length - 8} más</span>
                </li>
              )}
            </ul>
          )}
          {plan?.detalle && <p className="helper">{plan.detalle}</p>}
          {sinAplicar && (
            <p className="helper note">
              Tienes cambios sin aplicar: la búsqueda usa la configuración en
              uso.
              {onAplicar
                ? " Pulsa «Aplicar y buscar» para que los use."
                : " Si quieres que los use, pulsa antes «Aplicar cambios»."}
            </p>
          )}
          {demo && (
            <p className="demo-inline">
              Demostración: no se lanza ninguna búsqueda real.
            </p>
          )}
          <div className="dialog-actions">
            <button
              type="button"
              className="button secondary"
              disabled={enviando}
              onClick={() => setPedido(null)}
            >
              Cancelar
            </button>
            {sinAplicar &&
              onAplicar &&
              (puedeLanzar || (pedido.tipo === "perfil" && pedido.id)) && (
                <button
                  type="button"
                  className="button secondary"
                  disabled={enviando}
                  onClick={() => lanzar(true)}
                >
                  Aplicar y buscar
                </button>
              )}
            {(pedido.tipo !== "perfil" || pedido.id) && (
              <button
                type="button"
                className="button primary"
                disabled={enviando || !puedeLanzar}
                onClick={() => lanzar()}
              >
                {enviando ? (
                  <Loader2 size={16} className="spin" />
                ) : (
                  <Search size={16} />
                )}
                {sinAplicar && onAplicar
                  ? "Buscar sin aplicar"
                  : pedido.tipo === "perfil"
                    ? "Buscar para este perfil"
                    : "Buscar ahora"}
              </button>
            )}
          </div>
        </Dialog>
      )}
    </>
  );
}

// P-21.11: menú del botón (patrón «menu button» de WAI-ARIA): flechas, Inicio/Fin, Escape y Tab.
function MenuOpciones({
  id,
  todos,
  nBajos,
  motivoBajos,
  onElegir,
  onNoDisponible,
  onCerrar,
}: {
  id: string;
  todos: Plan;
  nBajos: number;
  motivoBajos: string;
  onElegir: (t: "todos" | "bajos" | "perfil") => void;
  onNoDisponible: (motivo: string) => void;
  onCerrar: (volverAlBoton: boolean) => void;
}) {
  const ref = useRef<HTMLUListElement>(null);
  const items = () =>
    Array.from(
      ref.current?.querySelectorAll<HTMLElement>('[role="menuitem"]') || [],
    );
  useEffect(() => {
    items()[0]?.focus();
    const fuera = (e: MouseEvent) => {
      const caja = ref.current?.parentElement;
      if (caja && !caja.contains(e.target as Node)) onCerrar(false);
    };
    document.addEventListener("mousedown", fuera);
    return () => document.removeEventListener("mousedown", fuera);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  function teclado(e: KeyboardEvent) {
    const lista = items();
    const i = lista.indexOf(document.activeElement as HTMLElement);
    const ir = (k: number) => lista[(k + lista.length) % lista.length]?.focus();
    if (e.key === "ArrowDown") ir(i + 1);
    else if (e.key === "ArrowUp") ir(i - 1);
    else if (e.key === "Home") ir(0);
    else if (e.key === "End") ir(lista.length - 1);
    else if (e.key === "Escape") onCerrar(true);
    else if (e.key === "Tab") return onCerrar(false);
    else return;
    e.preventDefault();
  }
  const sinBajos = nBajos === 0;
  return (
    <ul
      ref={ref}
      id={id}
      role="menu"
      aria-label="Para quién buscar ahora"
      className="menu-buscar"
      onKeyDown={teclado}
    >
      <li role="none">
        <button
          type="button"
          role="menuitem"
          tabIndex={-1}
          onClick={() => onElegir("todos")}
        >
          <span>Para todos</span>
          <small>
            {todos.tipo === "todos"
              ? "Ya corrió hoy: repasa sin repetir · ~45 min"
              : "Búsqueda completa del día · ~1 h 30"}
          </small>
        </button>
      </li>
      <li role="none">
        <button
          type="button"
          role="menuitem"
          tabIndex={-1}
          aria-disabled={sinBajos}
          onClick={() =>
            sinBajos
              ? onNoDisponible(motivoBajos || "Nadie va bajo su meta.")
              : onElegir("bajos")
          }
        >
          <span>Solo los que van bajos ({nBajos})</span>
          <small>
            {sinBajos
              ? "Nadie va bajo su meta ahora"
              : "Solo quienes no llegan a su meta · ~30 min"}
          </small>
        </button>
      </li>
      <li role="none">
        <button
          type="button"
          role="menuitem"
          tabIndex={-1}
          onClick={() => onElegir("perfil")}
        >
          <span>Para un perfil…</span>
          <small>Busca por nombre o cargo · ~15–20 min</small>
        </button>
      </li>
    </ul>
  );
}

// P-21.11: buscador con autocompletar (patrón «combobox» de WAI-ARIA). El servidor devuelve como mucho 8 perfiles.
function BuscarPerfil({ onElegir }: { onElegir: (s: Sugerido) => void }) {
  const [texto, setTexto] = useState("");
  const [respuesta, setLista] = useState<Sugerido[]>([]);
  const [total, setTotal] = useState(0);
  const [activa, setActiva] = useState(-1);
  const [buscando, setBuscando] = useState(false);
  const base = useId();
  const idLista = base + "-lista";
  const campo = useRef<HTMLInputElement>(null);
  // El diálogo (showModal) pone el foco en «Cerrar» después de montar el campo: se lo devolvemos al campo.
  useEffect(() => {
    const t = window.requestAnimationFrame(() => campo.current?.focus());
    return () => window.cancelAnimationFrame(t);
  }, []);
  useEffect(() => {
    const q = texto.trim();
    if (!q) return;
    let vigente = true;
    const t = window.setTimeout(() => {
      api<{ perfiles: Sugerido[]; total: number }>(
        "/busqueda/perfiles?q=" + encodeURIComponent(q),
      )
        .then((r) => {
          if (!vigente) return;
          setLista(r.perfiles);
          setTotal(r.total);
          setActiva(r.perfiles.length ? 0 : -1);
        })
        .catch(() => vigente && setLista([]))
        .finally(() => vigente && setBuscando(false));
    }, 200);
    return () => {
      vigente = false;
      window.clearTimeout(t);
    };
  }, [texto]);
  const lista = texto.trim() ? respuesta : []; // sin texto, nunca una lista
  const abierta = lista.length > 0;
  const estadoTexto = !texto.trim()
    ? ""
    : buscando
      ? "Buscando…"
      : !lista.length
        ? "Ningún perfil activo coincide."
        : total > lista.length
          ? `${lista.length} de ${total} perfiles: escribe más para afinar.`
          : `${lista.length} ${lista.length === 1 ? "perfil" : "perfiles"}.`;
  return (
    <div className="buscar-perfil">
      <label htmlFor={base}>Nombre de la persona o cargo</label>
      <input
        id={base}
        type="text"
        role="combobox"
        ref={campo}
        autoComplete="off"
        placeholder="Ej.: Ana o Product Designer"
        aria-expanded={abierta}
        aria-controls={idLista}
        aria-autocomplete="list"
        aria-activedescendant={
          abierta && activa >= 0 ? `${base}-op-${activa}` : undefined
        }
        value={texto}
        onChange={(e) => {
          setTexto(e.target.value);
          setBuscando(Boolean(e.target.value.trim()));
        }}
        onKeyDown={(e) => {
          if (e.key === "ArrowDown" && abierta) {
            setActiva((a) => (a + 1) % lista.length);
          } else if (e.key === "ArrowUp" && abierta) {
            setActiva((a) => (a - 1 + lista.length) % lista.length);
          } else if (e.key === "Enter" && abierta && activa >= 0) {
            onElegir(lista[activa]);
          } else if (e.key === "Escape" && texto) {
            setTexto(""); // la primera Escape borra; la siguiente cierra el diálogo
          } else return;
          e.preventDefault();
        }}
      />
      <ul
        id={idLista}
        role="listbox"
        aria-label="Perfiles que coinciden"
        className="buscar-perfil-lista"
        hidden={!abierta}
      >
        {lista.map((s, i) => (
          // El teclado va en el campo (aria-activedescendant): flechas y Enter eligen la opción.
          // eslint-disable-next-line jsx-a11y/click-events-have-key-events
          <li
            key={s.perfil_id}
            id={`${base}-op-${i}`}
            role="option"
            aria-selected={i === activa}
            onMouseDown={(e) => e.preventDefault()}
            onMouseEnter={() => setActiva(i)}
            onClick={() => onElegir(s)}
          >
            <strong>{s.cliente}</strong>
            <span>
              {s.cargo} · meta {s.meta}
            </span>
          </li>
        ))}
      </ul>
      <p className="field-help" role="status" aria-live="polite">
        {estadoTexto}
      </p>
    </div>
  );
}
