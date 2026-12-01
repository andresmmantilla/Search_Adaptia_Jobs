// «Por confirmar»: el panel de la derecha con la decisión y el aviso completo (sale de PorConfirmar.tsx).
import type React from "react";
import { ArrowLeft, Check, CheckCheck, ExternalLink, X } from "lucide-react";
import {
  ETIQUETA_SUGERIDA,
  IdVacante,
  REGIONES,
  SelectorPaises,
  iniciales,
} from "../comunes";
import type { Revision, Sesion } from "../types";
import { DatosAviso, Descripcion } from "./FichaVacante";

export function DecisionRevision({
  r,
  panel,
  ocupado,
  pais,
  paises,
  nombre,
  decidir,
  onVolver,
  onPais,
  extras,
  onExtras,
  igual,
  onIgual,
}: {
  r: Revision;
  panel: React.RefObject<HTMLElement | null>;
  ocupado: string;
  pais: string;
  paises: Sesion["paises"];
  nombre: (codigo: string) => string;
  decidir: (r: Revision, decision: string, codigos?: string[]) => void;
  onVolver: () => void;
  onPais: (v: string) => void;
  extras: string[];
  onExtras: (v: string[]) => void;
  igual: boolean;
  onIgual: (v: boolean) => void;
}) {
  return (
    <>
      {/* Atajos de teclado de la bandeja (1–4, Enter): el panel recibe el foco a propósito. */}
      {/* eslint-disable-next-line jsx-a11y/no-noninteractive-element-interactions */}
      <article
        className="card revision ficha"
        ref={panel}
        // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex
        tabIndex={0}
        aria-label={`${r.titulo} en ${r.empresa}`}
        onKeyDown={(e) => {
          if ((e.target as HTMLElement).tagName === "SELECT") return;
          if ((e.target as HTMLElement).tagName === "INPUT") return;
          if (
            e.key === "Enter" &&
            e.target === e.currentTarget &&
            r.sugerida &&
            !ocupado
          ) {
            e.preventDefault();
            decidir(r, r.sugerida, r.paises_sugeridos);
            return;
          }
          // P-21.34 (UX A3): sin tecla que descarte; «No sirve» y «Otro país», con su botón.
          const accion = { "1": "sirve", "4": "saltar" }[e.key];
          if (accion && !ocupado) {
            e.preventDefault();
            decidir(r, accion);
          }
        }}
      >
        <button
          type="button"
          className="text-button solo-movil"
          onClick={onVolver}
        >
          <ArrowLeft size={15} />
          Volver a la lista
        </button>
        <div className="vacancy-top">
          <span className="company-avatar">{iniciales(r.empresa)}</span>
          <div>
            <span className="company-name">
              {r.empresa}
              <IdVacante numero={r.numero} />
            </span>
            <h2>{r.titulo}</h2>
          </div>
          {r.ayuda_faltantes && (
            <span className="pill amber">Ayuda a clientes con faltantes</span>
          )}
        </div>
        {r.por_que && (
          <div className={"revision-sugerencia " + (r.sugerida || "leer")}>
            <p>
              <strong>
                {r.sugerida
                  ? `Sugerencia: ${ETIQUETA_SUGERIDA[r.sugerida]}`
                  : "Para leer"}
              </strong>{" "}
              — {r.por_que}
            </p>
          </div>
        )}
        <DatosAviso
          ubicacion={r.ubicacion}
          ubicacionPortal={r.ubicacion_portal}
          modalidad={r.modalidad}
          salario={r.salario}
          publicada={r.publicada}
          idioma={r.idioma}
        />
        {(r.paises || []).length > 0 && (
          <p className="revision-paises-leidos">
            <span className="helper">Países que leyó el sistema:</span>
            {(r.paises || []).map((c) => (
              <span key={c} className="pill neutral pais-leido">
                {nombre(c)}
              </span>
            ))}
          </p>
        )}
        {(r.frase ?? r.pista) && (
          <blockquote className="revision-pista">
            {r.frase ?? r.pista}
          </blockquote>
        )}
        <p className="helper">Le serviría a: {r.clientes.join(", ") || "—"}</p>
        {r.funciones && !r.otro_oficio && (
          <p className="revision-funciones">
            <span className="pill">Coincide por funciones</span> El título es
            otro, pero la descripción coincide con las funciones del cargo. Si
            sirve, desde mañana este título entra solo.
          </p>
        )}
        {r.otro_oficio && (
          <p className="revision-funciones">
            <span className="pill">Funciones de otro oficio</span> El título
            coincide con el cargo, pero la descripción no nombra sus funciones y
            parece otro oficio. Si sirve, desde mañana este título entra solo;
            si no, no se le ofrece más a ese cargo.
          </p>
        )}
        <div className="revision-acciones">
          {!r.funciones && (
            <>
              <label className="revision-pais">
                País
                <select
                  aria-label={`País de ${r.titulo} en ${r.empresa}`}
                  value={pais}
                  onChange={(e) => onPais(e.target.value)}
                >
                  <option value="">Elige…</option>
                  <optgroup label="Regiones">
                    {REGIONES.map((g) => (
                      <option key={g.codigo} value={g.codigo}>
                        {g.nombre}
                      </option>
                    ))}
                  </optgroup>
                  <optgroup label="Países">
                    {paises.map((p) => (
                      <option key={p.codigo} value={p.codigo}>
                        {p.nombre}
                      </option>
                    ))}
                  </optgroup>
                </select>
              </label>
              <div className="revision-extras">
                <SelectorPaises
                  etiqueta={`Otras etiquetas de ${r.titulo}`}
                  valores={extras}
                  onChange={onExtras}
                  excluir={[pais]}
                  extra={REGIONES}
                />
              </div>
            </>
          )}
        </div>
        {/* Sesión de prueba (17 nov): las decisiones juntas, con ✓ y ✗ parejos. */}
        <div className="revision-decisiones">
          {r.sugerida && (
            <button
              type="button"
              className="button primary"
              disabled={ocupado === r.vacante_id}
              onClick={() =>
                decidir(r, r.sugerida as string, r.paises_sugeridos)
              }
            >
              <CheckCheck size={15} />
              Aceptar sugerencia
            </button>
          )}
          <button
            type="button"
            className={r.sugerida ? "button secondary" : "button primary"}
            disabled={ocupado === r.vacante_id}
            onClick={() => decidir(r, "sirve")}
          >
            <Check size={15} />
            {pais ? `Sirve para ${nombre(pais)}` : "Sirve"}
          </button>
          <button
            type="button"
            className="button secondary"
            disabled={ocupado === r.vacante_id}
            onClick={() => decidir(r, "no_sirve")}
          >
            <X size={15} />
            No sirve
          </button>
          {!r.funciones && (
            <button
              type="button"
              className="button secondary"
              disabled={ocupado === r.vacante_id}
              onClick={() => decidir(r, "otro_pais")}
            >
              <X size={15} />
              Solo para otro país
            </button>
          )}
          <button
            type="button"
            className="text-button"
            disabled={ocupado === r.vacante_id}
            onClick={() => decidir(r, "saltar")}
          >
            Saltar
          </button>
        </div>
        <div className="revision-pie">
          {r.iguales > 0 && (
            <label className="check-line">
              <input
                type="checkbox"
                checked={igual}
                onChange={(e) => onIgual(e.target.checked)}
              />
              Aplicar a las {r.iguales} con esta misma ubicación
            </label>
          )}
          {r.enlace.startsWith("http") && (
            <a
              href={r.enlace}
              target="_blank"
              rel="noopener noreferrer"
              className="text-button"
            >
              Abrir aviso
              <ExternalLink size={14} />
            </a>
          )}
        </div>
        <section className="ficha-seccion">
          <h3>Descripción del aviso</h3>
          <Descripcion id={r.vacante_id} enlace={r.enlace} />
        </section>
      </article>
    </>
  );
}
