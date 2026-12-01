// Vista previa de un perfil del formulario del cliente: cuántas cumplirían hoy (sale de ClienteFormulario.tsx).
import { Loader2, Target } from "lucide-react";
import type { Perfil, EstimacionPerfil } from "../types";
import type { EstadoPrevia } from "../vistaPrevia";

// Desde v27 solo descartan la ubicación y el idioma; el único ajuste que se aplica con un clic es el idioma.
export const ajustesSinDato: Record<string, Partial<Perfil>> = {
  "idioma del aviso diferente": { idiomas: ["es", "en"] },
};

export function PreviewPerfil({
  info,
  estado,
  motivo,
  pendiente,
  onAjustar,
}: {
  info?: EstimacionPerfil;
  estado: EstadoPrevia;
  motivo?: string;
  pendiente?: string;
  onAjustar: (cambio: Partial<Perfil>) => void;
}) {
  if (pendiente)
    return (
      <p className="preview muted-preview" role="status">
        Aún no se puede estimar este perfil: {pendiente}
      </p>
    );
  if (estado === "incompleto")
    return (
      <p className="preview muted-preview" role="status">
        Aún no se puede estimar: {motivo || "revisa los campos del perfil."}
      </p>
    );
  if (!info)
    return (
      <p className="preview muted-preview" role="status">
        {estado === "error" ? (
          "No se pudo estimar en este momento."
        ) : estado === "listo" ? (
          "Sin estimación para este perfil."
        ) : (
          <>
            <Loader2 size={13} className="spin" /> Calculando vacantes
            disponibles…
          </>
        )}
      </p>
    );
  const mes = info.ultimos_30 ?? info.compatibles;
  const porDia = info.por_dia ?? Math.round((mes / 30) * 10) / 10;
  return (
    <div
      className={
        "preview" +
        (mes === 0 ? " warn" : "") +
        (estado === "cargando" ? " stale" : "")
      }
      role="status"
      aria-live="polite"
    >
      {/* Contrato v35: la cifra principal son las que cumplieron el perfil en 30 días, con su promedio diario. */}
      <p className="preview-main">
        <Target size={15} />
        <span>
          <strong>{mes}</strong>{" "}
          {mes === 1 ? "vacante cumplió" : "vacantes cumplieron"} este perfil en
          los últimos 30 días{" "}
          <strong>· ≈ {String(porDia).replace(".", ",")} al día</strong>
          <span className="preview-sub">
            {" "}
            · {info.compatibles} aún sin entregar
            {info.compatibles < 5 && !!info.ampliables && (
              <> · +{info.ampliables} con ampliación hasta llegar a 5</>
            )}
          </span>
        </span>
      </p>
      {mes === 0 && (
        // Sesión de prueba (17 nov): un 0 asustaba («¿escribí mal Bogotá?»). Se dice por qué y qué hacer.
        <p className="preview-cero">
          No es un error de escritura: las tildes y las mayúsculas no importan.{" "}
          {info.del_cargo === 0
            ? "Aún no hay vacantes guardadas de este cargo: o es nuevo y la próxima búsqueda lo incluye, o se busca con pocos nombres (en «Cargos y metas», «Buscar denominaciones afines» suma más)."
            : `Hay ${info.del_cargo} vacantes del cargo, pero ninguna acepta su ubicación o su idioma.` +
              (info.limitantes.length
                ? " Abajo, lo que más sumaría:"
                : " Prueba con otra modalidad u otra ciudad.")}
        </p>
      )}
      {info.limitantes.length > 0 && (
        <ul className="preview-tips">
          {info.limitantes.slice(0, 2).map((l) => (
            <li key={l.motivo}>
              <span>
                {l.sugerencia}: <strong>+{l.vacantes}</strong>
              </span>
              {ajustesSinDato[l.motivo] && (
                <button
                  type="button"
                  className="text-button"
                  onClick={() => onAjustar(ajustesSinDato[l.motivo])}
                >
                  Aplicar
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
