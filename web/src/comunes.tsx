// Piezas compartidas del panel (lista grande, PR 3): ayudas, diálogos, vacíos, países y formatos.
import React, { useEffect, useId, useRef, useState } from "react";
import { Check, ChevronDown, Info, Plus, X, Users } from "lucide-react";

export const fecha = (v: string) =>
  new Date(v + "T12:00:00").toLocaleDateString("es-CO", {
    day: "numeric",
    month: "long",
  });
export const modos: Record<string, string> = {
  remoto: "Remoto",
  hibrido: "Híbrido",
  presencial: "Presencial",
};
// Sistema de Adaptia: un color por cargo, con su valor en claro y en oscuro (≥4,5:1 sobre su fondo tenue).
export const colores = [1, 2, 3, 4, 5].map((n) => `var(--cargo-${n})`);
export const estadosEjecucion: Record<string, string> = {
  completa: "Completada",
  parcial: "Con faltantes",
  fallida: "Requiere revisión",
  en_curso: "En curso",
};
export const grados: Record<string, string> = {
  exact: "Cargo exacto",
  similar: "Cargo afín",
  close: "Cargo cercano",
};

export function iniciales(nombre: string) {
  return nombre
    .split(" ")
    .filter(Boolean)
    .slice(0, 2)
    .map((x) => x[0])
    .join("")
    .toUpperCase();
}

// Sección 6 (13 nov): explicación a demanda (ⓘ). Se ve al pasar el ratón, al enfocar con teclado o al tocar; Escape la
// cierra. Así las explicaciones no ocupan pantalla todo el tiempo.
export function Ayuda({
  etiqueta,
  children,
}: {
  etiqueta: string;
  children: React.ReactNode;
}) {
  const id = useId();
  return (
    <span className="ayuda">
      <button
        type="button"
        className="ayuda-boton"
        aria-label={"Más información: " + etiqueta}
        aria-describedby={id}
        onKeyDown={(e) => {
          if (e.key === "Escape") {
            e.preventDefault(); // cierra la ayuda, no el diálogo
            e.stopPropagation();
            e.currentTarget.blur();
          }
        }}
      >
        <Info size={15} aria-hidden="true" />
      </button>
      <span role="tooltip" id={id} className="ayuda-texto">
        {children}
      </span>
    </span>
  );
}

// Sección 7a (13 nov): en vez de los desplegables con triángulo, un botón que dice qué muestra y qué oculta.
export function Plegable({
  mostrar,
  ocultar,
  className,
  inicial = false,
  children,
}: {
  mostrar: string;
  ocultar: string;
  className?: string;
  inicial?: boolean;
  children: React.ReactNode;
}) {
  const [abierto, setAbierto] = useState(inicial);
  const id = useId();
  return (
    <div className={"plegable " + (className || "")}>
      <button
        type="button"
        className="plegable-boton"
        aria-expanded={abierto}
        aria-controls={id}
        onClick={() => setAbierto(!abierto)}
      >
        <ChevronDown size={16} className={abierto ? "girado" : ""} />
        {abierto ? ocultar : mostrar}
      </button>
      {abierto && (
        <div id={id} className="plegable-contenido">
          {children}
        </div>
      )}
    </div>
  );
}

export function Dialog({
  titulo,
  subtitulo,
  onClose,
  children,
  ancho = false,
}: {
  titulo: string;
  subtitulo?: string;
  onClose: () => void;
  children: React.ReactNode;
  ancho?: boolean;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    // Al cerrar, el foco vuelve al botón que abrió la ventana (WCAG 2.4.3).
    const origen = document.activeElement as HTMLElement | null;
    const dialogo = ref.current;
    dialogo?.showModal();
    return () => {
      dialogo?.close();
      if (origen && document.contains(origen)) origen.focus();
    };
  }, []);
  return (
    <dialog
      ref={ref}
      className={ancho ? "dialog ancho" : "dialog"}
      onCancel={(e) => {
        e.preventDefault();
        onClose();
      }}
    >
      <div className="dialog-head">
        <div>
          <h2>{titulo}</h2>
          {subtitulo && <p>{subtitulo}</p>}
        </div>
        <button className="icon" aria-label="Cerrar" onClick={onClose}>
          <X size={20} />
        </button>
      </div>
      {children}
    </dialog>
  );
}

// Contrato v19: regiones que se eligen de una vez (el servidor las convierte en sus países).
// Contrato v23: todos los países (llegan con la sesión). Se guardan aquí para no pasarlos por cada componente.
let MUNDO: { codigo: string; nombre: string }[] = [];
export function fijarMundo(lista: { codigo: string; nombre: string }[]) {
  MUNDO = lista;
}
export const paisesMundo = () => MUNDO;
// PR 3 de la sesión de prueba (17 nov): ciudades principales por país y la hora de cada país (llegan con la sesión).
let CIUDADES: Record<string, string[]> = {};
let UTC: Record<string, number> = {};
export function fijarLugares(
  ciudades: Record<string, string[]> = {},
  utc: Record<string, number> = {},
) {
  CIUDADES = ciudades;
  UTC = utc;
}
export const ciudadesDe = (paises: string[]) =>
  Array.from(new Set(paises.flatMap((p) => CIUDADES[p] || [])));
export const utcDe = (pais: string) =>
  pais in UTC ? UTC[pais] : (null as number | null);
export const nombrePais = (codigo: string) =>
  MUNDO.find((p) => p.codigo === codigo)?.nombre || codigo;
export const sinTildes = (t: string) =>
  t
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .trim();
// P-21.41 (R10): un nombre de cargo comparado sin mayúsculas, tildes, guiones ni espacios de más
// («Growth-Marketing» = «growth marketing»).
export const claveNombre = (t: string) =>
  sinTildes(t)
    .toLowerCase()
    .replace(/[-_/]+/g, " ")
    .split(/\s+/)
    .filter(Boolean)
    .join(" ");
export function SelectorPaises({
  etiqueta,
  valores,
  onChange,
  excluir = [],
  extra = [],
  visible,
  placeholder = "Escribe un país y pulsa Enter",
}: {
  etiqueta: string;
  valores: string[];
  onChange: (v: string[]) => void;
  excluir?: string[];
  extra?: { codigo: string; nombre: string }[];
  // Texto corto a la vista; `etiqueta` queda para lectores de pantalla (contrato v30, filas de ubicación).
  visible?: string;
  placeholder?: string;
}) {
  const [texto, setTexto] = useState("");
  const id = useId();
  const opciones = [...extra, ...MUNDO].filter(
    (o) => !valores.includes(o.codigo) && !excluir.includes(o.codigo),
  );
  const nombre = (c: string) =>
    extra.find((o) => o.codigo === c)?.nombre || nombrePais(c);
  function agregar(valor: string) {
    const t = sinTildes(valor);
    if (!t) return false;
    const o =
      opciones.find((x) => sinTildes(x.nombre) === t) ||
      opciones.find((x) => sinTildes(x.nombre).startsWith(t));
    if (!o) return false;
    onChange([...valores, o.codigo]);
    setTexto("");
    return true;
  }
  return (
    <div className="field">
      <label htmlFor={id}>
        {visible ? (
          <>
            <span aria-hidden="true">{visible}</span>
            <span className="visually-hidden">{etiqueta}</span>
          </>
        ) : (
          etiqueta
        )}
      </label>
      <div className="tagbox">
        {valores.map((c) => (
          <span className="term" key={c}>
            {nombre(c)}
            <button
              type="button"
              aria-label={"Quitar " + nombre(c)}
              onClick={() => onChange(valores.filter((x) => x !== c))}
            >
              <X size={12} />
            </button>
          </span>
        ))}
        <input
          id={id}
          list={id + "-lista"}
          placeholder={placeholder}
          value={texto}
          onChange={(e) => {
            // Elegir de la lista desplegable lo añade al momento.
            if (
              opciones.some(
                (o) => sinTildes(o.nombre) === sinTildes(e.target.value),
              )
            )
              agregar(e.target.value);
            else setTexto(e.target.value);
          }}
          onKeyDown={(e) => {
            if (e.key === "Enter") {
              e.preventDefault();
              agregar(texto);
            }
          }}
        />
        <datalist id={id + "-lista"}>
          {opciones.map((o) => (
            <option key={o.codigo} value={o.nombre} />
          ))}
        </datalist>
      </div>
    </div>
  );
}
export const REGIONES: { codigo: string; nombre: string }[] = [
  { codigo: "LATAM", nombre: "LATAM (todos los países)" },
  { codigo: "SUD_CENTRO_MX", nombre: "Sudamérica, Centroamérica y México" },
  { codigo: "SUDAMERICA", nombre: "Sudamérica" },
  { codigo: "CENTROAMERICA", nombre: "Centroamérica" },
  { codigo: "LATAM_ES", nombre: "LATAM y España" },
  { codigo: "MUNDO", nombre: "Mundo (remoto en cualquier lugar)" },
];
export const ETIQUETA_SUGERIDA: Record<string, string> = {
  sirve: "sirve",
  otro_pais: "solo para otro país",
  no_sirve: "no sirve",
};

export function Empty({
  icon: Icon,
  title,
  texto,
  action,
  label,
  actionIcon: ActionIcon = Plus,
}: {
  icon: React.ComponentType<{ size: number }>;
  title: string;
  texto: string;
  action?: () => void;
  label?: string;
  actionIcon?: React.ComponentType<{ size: number }>;
}) {
  return (
    <div className="empty">
      <span>
        <Icon size={27} />
      </span>
      <h3>{title}</h3>
      <p>{texto}</p>
      {action && (
        <button className="button primary" onClick={action}>
          <ActionIcon size={16} />
          {label}
        </button>
      )}
    </div>
  );
}

export const SEPARADORES = /[,;\n]/;
export function TagInput({
  label,
  values,
  onChange,
  visible,
  placeholder = "Añade un término y pulsa Enter",
  sugerencias = [],
  error = "",
}: {
  label: string;
  values: string[];
  onChange: (v: string[]) => void;
  visible?: string;
  placeholder?: string;
  // Opciones que aparecen al escribir; elegir una la añade sin pulsar Enter.
  sugerencias?: string[];
  // Contrato v49: un error junto al campo (p. ej. falta la ciudad en una fila presencial o híbrida).
  error?: string;
}) {
  const id = useId();
  const [text, setText] = useState("");
  // Reunión del 14 nov: escribir o pegar «A, B; C» guardaba una sola cadena. Ahora cada parte es un término.
  function sumar(partes: string[]) {
    const salida = [...values];
    for (const bruto of partes) {
      const t = bruto.trim();
      if (t && !salida.some((x) => x.toLowerCase() === t.toLowerCase()))
        salida.push(t);
    }
    if (salida.length !== values.length) onChange(salida);
  }
  function add() {
    sumar(text.split(SEPARADORES));
    setText("");
  }
  return (
    <div className="field">
      <label htmlFor={id}>{visible || label}</label>
      <div className="tagbox">
        {values.map((t) => (
          <span className="term" key={t}>
            {t}
            <button
              type="button"
              aria-label={"Quitar " + t}
              onClick={() => onChange(values.filter((x) => x !== t))}
            >
              <X size={12} />
            </button>
          </span>
        ))}
        <input
          id={id}
          aria-label={label}
          aria-invalid={error ? true : undefined}
          aria-describedby={error ? id + "-error" : undefined}
          placeholder={placeholder}
          value={text}
          list={sugerencias.length ? id + "-sugerencias" : undefined}
          onChange={(e) => {
            const elegida = sugerencias.find(
              (x) => x.toLowerCase() === e.target.value.trim().toLowerCase(),
            );
            // Elegir de la lista (no escribir letra a letra) la añade de una vez.
            const ev = e.nativeEvent as InputEvent;
            if (
              elegida &&
              (!(ev instanceof InputEvent) ||
                ev.inputType === "insertReplacementText")
            ) {
              sumar([elegida]);
              setText("");
              return;
            }
            const partes = e.target.value.split(SEPARADORES);
            if (partes.length > 1) {
              // Lo que va antes de la última coma ya es un término; lo último sigue escribiéndose.
              sumar(partes.slice(0, -1));
              setText(partes[partes.length - 1].trimStart());
            } else setText(e.target.value);
          }}
          onKeyDown={(e) => {
            if (e.key === "Enter") {
              e.preventDefault();
              add();
            }
          }}
          onBlur={add}
        />
        {sugerencias.length > 0 && (
          <datalist id={id + "-sugerencias"}>
            {sugerencias
              .filter(
                (x) => !values.some((v) => v.toLowerCase() === x.toLowerCase()),
              )
              .map((x) => (
                <option key={x} value={x} />
              ))}
          </datalist>
        )}
      </div>
      {error && (
        <p className="form-error campo-error" id={id + "-error"}>
          {error}
        </p>
      )}
    </div>
  );
}

// Contrato v48: el número corto de la vacante, el mismo «(ID 1234)» de los mensajes de WhatsApp y del CSV.
export function IdVacante({ numero }: { numero?: number | null }) {
  return numero ? <span className="id-vacante">ID {numero}</span> : null;
}

// Día corto («sáb 15») para las barras y los botones de los últimos días.
export function diaCorto(dia: string) {
  return new Date(dia + "T12:00:00")
    .toLocaleDateString("es-CO", { weekday: "short", day: "numeric" })
    .replace(/[.,]/g, "");
}

// Fecha y hora de Bogotá (el horario de la búsqueda); compartidas por el Resumen y «Buscar ahora».
export function hoyBogota() {
  return new Intl.DateTimeFormat("en-CA", {
    timeZone: "America/Bogota",
  }).format(new Date());
}
export function horaBogota(iso: string) {
  try {
    return new Date(iso).toLocaleTimeString("es-CO", {
      hour: "numeric",
      minute: "2-digit",
      timeZone: "America/Bogota",
    });
  } catch {
    return "";
  }
}

// Contrato v46: de qué día son las vacantes del mensaje de un cliente (la misma frase en Resumen y Mensajes).
export function origenMensaje(b: { de_hoy: number; anteriores: number }) {
  if (!b.anteriores) return "";
  return b.de_hoy
    ? `${b.de_hoy} de hoy y ${b.anteriores} de días anteriores`
    : "de días anteriores";
}

// Contrato v27: el cliente «Comunidad» lleva un distintivo discreto para reconocerlo sin que llame toda la atención.
export function DistintivoComunidad() {
  return (
    <span
      className="distintivo-comunidad"
      title="Grupo de WhatsApp: recibe hasta su meta, después de los clientes"
    >
      <Users size={11} aria-hidden="true" />
      Comunidad
    </span>
  );
}

// «Le llega bien» (Oscar, 1 dic): la marca verde de un perfil que llegó a su meta 6 o más de sus últimos 7 días con
// búsqueda (la regla está en el servidor, `panel/cobertura.py`). El texto se ve: no depende solo del color.
export const TITULO_LLEGA_BIEN =
  "Llegó a su meta 6 o más de sus últimos 7 días";
export function LeLlegaBien({ oculto = false }: { oculto?: boolean }) {
  return (
    <span
      className="le-llega-bien"
      title={TITULO_LLEGA_BIEN}
      aria-hidden={oculto || undefined}
    >
      <Check size={12} strokeWidth={3} aria-hidden="true" />
      Le llega bien
    </span>
  );
}
