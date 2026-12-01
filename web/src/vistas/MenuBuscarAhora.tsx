// P-21.11: el menú de «Buscar ahora» y el buscador de un perfil (salen de BuscarAhora.tsx).
import { useEffect, useId, useRef, useState } from "react";
import type { KeyboardEvent } from "react";
import { api } from "../api";
import type { Plan, Sugerido } from "./BuscarAhora";

// P-21.11: menú del botón (patrón «menu button» de WAI-ARIA): flechas, Inicio/Fin, Escape y Tab.
export function MenuOpciones({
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
export function BuscarPerfil({
  onElegir,
}: {
  onElegir: (s: Sugerido) => void;
}) {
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
