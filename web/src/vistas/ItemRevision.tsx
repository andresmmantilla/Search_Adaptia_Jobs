// «Por confirmar»: una vacante de la lista de la izquierda (sale de PorConfirmar.tsx).
import type React from "react";
import { MapPin } from "lucide-react";
import { ETIQUETA_SUGERIDA, IdVacante, fecha, modos } from "../comunes";
import type { Revision } from "../types";

export function ItemRevision({
  x,
  elegida,
  nombre,
  onElegir,
  onKeyDown,
}: {
  x: Revision;
  elegida: boolean;
  nombre: (codigo: string) => string;
  onElegir: () => void;
  onKeyDown: (e: React.KeyboardEvent<HTMLButtonElement>) => void;
}) {
  return (
    <button
      type="button"
      data-id={x.vacante_id}
      className={"item-vacante item-revision" + (elegida ? " elegida" : "")}
      aria-current={elegida ? "true" : undefined}
      onClick={onElegir}
      onKeyDown={onKeyDown}
    >
      <span className="item-titulo">{x.titulo}</span>
      <span className="item-empresa">
        {x.empresa}
        <IdVacante numero={x.numero} />
      </span>
      <span className="item-lugar">
        <MapPin size={12} />
        {[
          x.ubicacion || "Ubicación no informada",
          modos[x.modalidad] || x.modalidad,
          x.publicada ? fecha(x.publicada) : "",
        ]
          .filter(Boolean)
          .join(" · ")}
      </span>
      <span className="item-etiquetas">
        {(x.paises || []).slice(0, 2).map((c) => (
          <span key={c} className="pill neutral pais-leido">
            {nombre(c)}
          </span>
        ))}
        {(x.paises || []).length > 2 && (
          <span className="pill neutral pais-leido">
            +{(x.paises || []).length - 2}
          </span>
        )}
        {x.mas_util && <span className="pill green">Más útil hoy</span>}
        {x.ayuda_faltantes && (
          <span className="pill amber">Ayuda a faltantes</span>
        )}
        {x.funciones && (
          <span className="pill">
            {x.otro_oficio ? "Otro oficio" : "Por funciones"}
          </span>
        )}
        {x.sugerida && (
          <span className="item-sugerencia">
            Sugerencia: {ETIQUETA_SUGERIDA[x.sugerida]}
          </span>
        )}
      </span>
    </button>
  );
}
