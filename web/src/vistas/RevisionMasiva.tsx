// «Por confirmar»: cargar todas las dudosas y la revisión por CSV (sale de PorConfirmar.tsx).
import { ArrowDownToLine, RefreshCw, Upload } from "lucide-react";
import { RevisarConClaude } from "./RevisarConClaude";

export type ResultadoCarga = {
  por_confirmar: number;
  agregadas?: number;
  resueltas_por_regla?: number;
  leidas_del_catalogo?: number;
  fuera_por_idioma?: number;
  ya_claras?: number;
  diagnostico?: {
    catalogo?: number | null;
    por_confirmar?: number | null;
    confianza_baja?: number | null;
  };
};
export type EstadoCarga = {
  estado: "inactivo" | "en_curso" | "listo" | "error";
  avance: { leidas: number; total: number };
  resultado: ResultadoCarga | null;
  error: string;
};

export function avisarResultadoCarga(
  r: ResultadoCarga,
  notify: (s: string, error?: boolean) => void,
) {
  if (!r.por_confirmar) {
    notify(
      `No hay dudosas para revisar: el catálogo tiene ${r.leidas_del_catalogo ?? 0} vacantes con país por confirmar` +
        (r.ya_claras ? `, ${r.ya_claras} ya resueltas o cerradas` : "") +
        (r.fuera_por_idioma
          ? ` y ${r.fuera_por_idioma} quedan fuera por idioma`
          : "") +
        "." +
        (r.diagnostico && Object.keys(r.diagnostico).length
          ? ` Conteo directo en la base: ${r.diagnostico.catalogo ?? "?"} vacantes en total, ${r.diagnostico.por_confirmar ?? "?"} por confirmar, ${r.diagnostico.confianza_baja ?? "?"} con país dudoso.`
          : ""),
      true,
    );
  } else {
    notify(
      `Bandeja lista: ${r.por_confirmar} por confirmar` +
        (r.agregadas ? ` (${r.agregadas} nuevas)` : "") +
        (r.resueltas_por_regla
          ? `, ${r.resueltas_por_regla} resueltas solas por reglas`
          : "") +
        ".",
    );
  }
}

export function RevisionMasiva({
  ocupado,
  avanceCarga,
  cargarTodas,
  subir,
  notify,
  cargar,
}: {
  ocupado: string;
  avanceCarga: string;
  cargarTodas: () => void;
  subir: (archivo: File) => void;
  notify: (s: string, error?: boolean) => void;
  cargar: () => Promise<void>;
}) {
  return (
    <div className="revision-masiva">
      <button
        className="button secondary"
        onClick={cargarTodas}
        disabled={ocupado === "todas"}
      >
        <RefreshCw size={15} />
        {ocupado === "todas"
          ? avanceCarga || "Cargando…"
          : "Cargar todas las dudosas de la base"}
      </button>
      <a className="button secondary" href="/api/revisiones.csv" download>
        <ArrowDownToLine size={15} />
        Descargar todas (CSV)
      </a>
      <label className="button secondary">
        <Upload size={15} />
        Subir revisión
        <input
          type="file"
          accept=".csv,text/csv"
          className="visually-hidden"
          disabled={ocupado === "csv"}
          onChange={(e) => {
            const f = e.target.files?.[0];
            if (f) subir(f);
            e.target.value = "";
          }}
        />
      </label>
      <RevisarConClaude notify={notify} alTerminar={() => cargar()} />
    </div>
  );
}
