// «Cargos y metas»: lo pedido hoy (suma de metas), una tarjeta por cargo con sus cifras y los archivados.
import type React from "react";
import { useEffect, useId, useRef, useState } from "react";
import {
  Archive,
  BriefcaseBusiness,
  Code2,
  Pencil,
  Plus,
  RotateCcw,
  ShieldCheck,
  Trash2,
  TriangleAlert,
  Users,
} from "lucide-react";
import type {
  Cargo,
  Configuracion,
  Ejecucion,
  EstimacionCargo,
} from "../types";
import { Ayuda, colores, hoyBogota } from "../comunes";
import type { Metas } from "../perfiles";
import type { useVistaPrevia } from "../vistaPrevia";
import { type Archivo } from "./DialogosArchivo";

export function CargosYMetas({
  draft,
  aplicar,
  metas,
  excede,
  cargos,
  clientCount,
  previaCargos,
  runs,
  setEditCargo,
  setBorrarCargo,
  setArchive,
  setModal,
}: {
  draft: Configuracion;
  // P-21.41 (R14): reactivar un cargo se aplica al momento (guarda y deja en uso).
  aplicar: (v: Configuracion, exito: string) => Promise<unknown>;
  metas: Metas;
  excede: boolean;
  cargos: Metas["cargos"];
  clientCount: (id: string) => number;
  previaCargos: ReturnType<typeof useVistaPrevia>;
  runs: Ejecucion[];
  setEditCargo: (c: Cargo | null) => void;
  setBorrarCargo: (c: Cargo) => void;
  setArchive: (a: Archivo) => void;
  setModal: (m: "cargo" | "archivo") => void;
}) {
  return (
    <>
      <div className={"allocation card " + (excede ? "invalid" : "")}>
        {/* P-21.37 (Oscar, 1 dic): ya no hay cupo diario que ajustar; el total del día es la suma de las metas. */}
        <p className="allocation-texto">
          <strong>Lo pedido hoy: {metas.total}</strong> · {metas.reales} para
          clientes
          {metas.comunidad > 0 && ` · Comunidad ${metas.cabe}`}
          {excede &&
            ` · Las metas de los clientes pasan de ${metas.techo} al día, lo máximo que prepara el sistema: baja algunas metas`}
        </p>
        <Ayuda etiqueta="Lo pedido hoy">
          Es la suma de las metas diarias de los perfiles activos. Cada persona
          recibe su meta al día, no más; lo que sobra queda para mañana. El
          grupo «Comunidad» recibe después de los clientes, hasta su meta.
        </Ayuda>
        {/* P-21.41 (R9): «Añadir cargo» es la acción principal de esta sección. */}
        <button
          className="button primary small"
          onClick={() => {
            setEditCargo(null);
            setModal("cargo");
          }}
        >
          <Plus size={16} />
          Añadir cargo
        </button>
      </div>
      <div className="cargos-tablero">
        <div className="role-list">
          {[...cargos]
            .sort((a, b) => b.cupo - a.cupo)
            .map((c, i) => {
              const archivar = () => {
                setArchive({ tipo: "cargo", id: c.id, nombre: c.nombre });
                setModal("archivo");
              };
              const editar = () => {
                setEditCargo(c);
                setModal("cargo");
              };
              return (
                <section
                  className="role-card card"
                  key={c.id}
                  draggable
                  onDragStart={(e) => {
                    e.dataTransfer.setData("text/plain", c.id);
                    e.dataTransfer.effectAllowed = "move";
                    imagenDeArrastre(e);
                  }}
                >
                  <div className="role-top">
                    <div
                      className="role-symbol"
                      style={{
                        color: colores[i % 5],
                        background: `color-mix(in srgb, ${colores[i % 5]} 10%, transparent)`,
                      }}
                    >
                      {c.nombre.toLowerCase().includes("front") ? (
                        <Code2 size={23} />
                      ) : (
                        <BriefcaseBusiness size={23} />
                      )}
                    </div>
                    <div className="role-info">
                      <h3>{c.nombre}</h3>
                      <span>
                        <Users size={13} />
                        {clientCount(c.id)}{" "}
                        {clientCount(c.id) === 1
                          ? "cliente compatible"
                          : "clientes con este cargo"}
                      </span>
                    </div>
                    <RecomendacionCargo
                      cargo={c}
                      clientes={clientCount(c.id)}
                      info={
                        previaCargos.estado === "incompleto"
                          ? undefined
                          : previaCargos.datos?.cargos?.[c.id]
                      }
                      onEditar={editar}
                      onArchivar={archivar}
                    />
                    <button
                      className="icon"
                      aria-label={"Editar " + c.nombre}
                      onClick={editar}
                    >
                      <Pencil size={16} />
                    </button>
                    <button
                      className="icon"
                      aria-label={"Archivar " + c.nombre}
                      onClick={archivar}
                    >
                      <Archive size={16} />
                    </button>
                  </div>
                  <CifrasCargo
                    meta={c.cupo}
                    llegaron={llegaronHoy(runs?.[0], c.nombre)}
                    disponibles={
                      previaCargos.datos?.cargos?.[c.id]?.disponibles
                    }
                  />
                </section>
              );
            })}
        </div>
        <aside
          className="cargos-archivados card"
          aria-label="Cargos archivados"
          onDragOver={(e) => e.preventDefault()}
          onDrop={(e) => {
            e.preventDefault();
            const c = draft.cargos.find(
              (x) => x.id === e.dataTransfer.getData("text/plain"),
            );
            if (c?.activo) {
              setArchive({ tipo: "cargo", id: c.id, nombre: c.nombre });
              setModal("archivo");
            }
          }}
        >
          {/* 18 nov: cuarta columna a la derecha; arriba «Archivados» y debajo una tarjeta por cargo. */}
          <div className="archivados-titulo">
            <Archive size={15} />
            Archivados ({draft.cargos.filter((c) => !c.activo).length})
            <span className="archivados-ayuda">
              Arrastra un cargo aquí para archivarlo.
            </span>
          </div>
          {draft.cargos
            .filter((c) => !c.activo)
            .map((c) => (
              <div className="archivado-ficha" key={c.id}>
                <strong>{c.nombre}</strong>
                <span className="archivado-acciones">
                  <button
                    type="button"
                    className="button secondary"
                    aria-label={"Reactivar " + c.nombre}
                    onClick={() =>
                      aplicar(
                        {
                          ...draft,
                          cargos: draft.cargos.map((x) =>
                            x.id === c.id ? { ...x, activo: true } : x,
                          ),
                        },
                        `«${c.nombre}» reactivado. Cambios aplicados: la próxima búsqueda lo usa.`,
                      )
                    }
                  >
                    <RotateCcw size={14} />
                    Reactivar
                  </button>
                  <button
                    type="button"
                    className="button secondary peligro"
                    aria-label={"Eliminar definitivamente " + c.nombre}
                    onClick={() => setBorrarCargo(c)}
                  >
                    <Trash2 size={14} />
                    Eliminar
                  </button>
                </span>
              </div>
            ))}
        </aside>
      </div>
      {previaCargos.datos?.nota && (
        <p className="helper note">{previaCargos.datos.nota}</p>
      )}
      <div className="info-line bottom-info">
        <ShieldCheck size={18} />
        <p>
          Una vacante compartida con varios clientes cuenta una sola vez en el
          cupo de su cargo. Si no hay suficientes resultados válidos, se
          mostrará el faltante.
        </p>
      </div>
    </>
  );
}

// P-21.41 (R11): al arrastrar, la imagen es una copia de la tarjeta de su mismo tamaño (con una sombra corta). Sin
// esto, Chrome en Windows pintaba una sombra que cubría casi toda la pantalla.
function imagenDeArrastre(e: React.DragEvent<HTMLElement>) {
  const tarjeta = e.currentTarget;
  const caja = tarjeta.getBoundingClientRect();
  const copia = tarjeta.cloneNode(true) as HTMLElement;
  copia.classList.add("role-card-arrastre");
  copia.style.width = caja.width + "px";
  copia.style.height = caja.height + "px";
  document.body.appendChild(copia);
  e.dataTransfer.setDragImage(
    copia,
    e.clientX - caja.left,
    e.clientY - caja.top,
  );
  setTimeout(() => copia.remove(), 0);
}

// P-21.41 (R10): un nombre comparado sin mayúsculas, tildes, guiones ni espacios de más («Growth-Marketing» =
// «growth marketing»).
function clave(x: string) {
  return x
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .replace(/[-_/]+/g, " ")
    .split(/\s+/)
    .filter(Boolean)
    .join(" ");
}

// P-21.41 (R10): el cargo solo se busca con su propio nombre. Antes se miraban solo los «similares», así que un cargo
// con nombres exactos o cercanos (Growth Marketing) recibía igual el consejo de sumar nombres que ya tenía.
function soloSuNombre(c: Cargo) {
  const propio = clave(c.nombre);
  return ![
    ...c.terminos_exactos,
    ...c.terminos_similares,
    ...(c.terminos_cercanos || []),
  ].some((t) => clave(t) && clave(t) !== propio);
}

type Recomendacion = {
  clave: string;
  texto: string;
  accion?: "editar" | "archivar";
};

// P-21.41 (R10): las recomendaciones reales del cargo, de la más urgente a la menos. Vacío = la tarjeta no muestra
// el ícono.
function recomendaciones(
  c: Cargo,
  clientes: number,
  info?: EstimacionCargo,
): Recomendacion[] {
  if (!clientes)
    return [
      {
        clave: "sin-perfiles",
        texto:
          "Ningún cliente tiene este cargo, así que no se busca. Si ya no lo necesitas, archívalo.",
        accion: "archivar",
      },
    ];
  const lista: Recomendacion[] = [];
  const solo = soloSuNombre(c);
  if (solo)
    lista.push({
      clave: "solo-nombre",
      texto: `Solo se busca «${c.nombre}». Para recibir más vacantes, en «Editar» pulsa «Buscar denominaciones afines»: suma nombres en inglés y parecidos que este cargo aún no tiene.`,
      accion: "editar",
    });
  if (info && info.cupo > 0 && info.disponibles < info.cupo)
    lista.push({
      clave: "faltan",
      texto:
        `Para mañana faltan ${info.cupo - info.disponibles} de su meta de ${info.cupo}.` +
        (solo
          ? ""
          : " En «Editar», «Buscar denominaciones afines» muestra solo los nombres que este cargo aún no tiene: súmalos si sirven a sus clientes.") +
        (info.solapes?.length
          ? ` Comparte vacantes con ${info.solapes.map((s) => "«" + s.cargo + "»").join(", ")}: mejor un solo cargo con varios perfiles.`
          : ""),
      accion: solo ? undefined : "editar",
    });
  return lista;
}

// P-21.41 (R10): el triángulo de aviso de la tarjeta. Se abre con un clic (o Enter) y se cierra con Escape, con otro
// clic o al tocar fuera; flota sobre la tarjeta, así que no cambia su tamaño.
function RecomendacionCargo({
  cargo,
  clientes,
  info,
  onEditar,
  onArchivar,
}: {
  cargo: Cargo;
  clientes: number;
  info?: EstimacionCargo;
  onEditar: () => void;
  onArchivar: () => void;
}) {
  const [abierta, setAbierta] = useState(false);
  const id = useId();
  const caja = useRef<HTMLSpanElement>(null);
  const boton = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (!abierta) return;
    const fuera = (e: PointerEvent) => {
      if (!caja.current?.contains(e.target as Node)) setAbierta(false);
    };
    // Escape cierra el globo y devuelve el foco al triángulo (sin cerrar otra ventana abierta).
    const tecla = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      e.stopPropagation();
      setAbierta(false);
      boton.current?.focus();
    };
    document.addEventListener("pointerdown", fuera);
    document.addEventListener("keydown", tecla);
    return () => {
      document.removeEventListener("pointerdown", fuera);
      document.removeEventListener("keydown", tecla);
    };
  }, [abierta]);
  const lista = recomendaciones(cargo, clientes, info);
  if (!lista.length) return null;
  return (
    <span className="recomendacion-cargo" ref={caja}>
      <button
        ref={boton}
        type="button"
        className="icon aviso-cargo"
        aria-label={"Recomendación para " + cargo.nombre}
        aria-expanded={abierta}
        aria-controls={id}
        onClick={() => setAbierta(!abierta)}
      >
        <TriangleAlert size={18} aria-hidden="true" />
      </button>
      {abierta && (
        <span
          className="recomendacion-texto"
          id={id}
          role="region"
          aria-label={"Recomendación para " + cargo.nombre}
        >
          {lista.map((r) => (
            <span className="recomendacion-item" key={r.clave}>
              {r.texto}
              {r.accion && (
                <button
                  type="button"
                  className="text-button"
                  onClick={() => {
                    setAbierta(false);
                    if (r.accion === "editar") onEditar();
                    else onArchivar();
                  }}
                >
                  {r.accion === "editar" ? "Editar el cargo" : "Archivarlo"}
                </button>
              )}
            </span>
          ))}
        </span>
      )}
    </span>
  );
}

// «3:32 p. m.» en hora de Colombia, de la hora en que terminó la última búsqueda.

function llegaronHoy(ultima: Ejecucion | undefined, cargo: string) {
  if (!ultima || ultima.fecha !== hoyBogota()) return undefined;
  return ultima.resumen?.embudo?.[cargo]?.entregadas;
}

// Lista grande del 16 nov: tres cifras por cargo, con su explicación a mano.
function CifrasCargo({
  meta,
  llegaron,
  disponibles,
}: {
  meta: number;
  llegaron?: number;
  disponibles?: number;
}) {
  return (
    <dl className="cifras-cargo">
      <div>
        <dt>
          Meta del día
          <Ayuda etiqueta="Meta del día">
            Suma de las metas diarias de los perfiles de este cargo.
          </Ayuda>
        </dt>
        <dd>{meta}</dd>
      </div>
      <div>
        <dt>
          Llegaron hoy
          <Ayuda etiqueta="Llegaron hoy">
            Vacantes de este cargo que entregó la búsqueda de hoy. Antes de las
            6:30 a. m. aparece «—».
          </Ayuda>
        </dt>
        <dd>{llegaron ?? "—"}</dd>
      </div>
      <div>
        <dt>
          Para mañana
          <Ayuda etiqueta="Disponibles para mañana">
            Estimación: vacantes ya guardadas, aún no entregadas, que cumplen
            algún perfil de este cargo. La búsqueda de mañana suma otras nuevas.
          </Ayuda>
        </dt>
        <dd>{disponibles ?? "—"}</dd>
      </div>
    </dl>
  );
}
