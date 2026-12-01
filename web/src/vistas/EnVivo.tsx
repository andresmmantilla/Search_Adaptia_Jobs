// Estimación con búsqueda en vivo de un perfil (sale de ClienteFormulario.tsx).
import { useState } from "react";
import { Loader2, Search, Target } from "lucide-react";
import { api, ErrorAPI } from "../api";
import type { Configuracion, Perfil, EstimacionEnVivo } from "../types";
import { ajustesSinDato } from "./PreviewPerfil";

// Por qué falló la petición, para que el operador sepa si esperar, volver a entrar o revisar el registro (13 nov).
export function motivoFalloEnVivo(e: unknown) {
  if (e instanceof DOMException && e.name === "TimeoutError")
    return "La búsqueda tardó más de un minuto y se canceló. Inténtalo de nuevo en un rato.";
  if (e instanceof ErrorAPI) {
    if (e.status === 401)
      return "Tu sesión se cerró: vuelve a entrar al panel.";
    if (e.status === 403)
      return "El panel rechazó la petición. Recarga la página y vuelve a intentarlo.";
    if (e.status === 422) return "Aún no se puede buscar: " + e.message;
    if (e.status >= 502)
      return "El servidor del panel no respondió a tiempo (puede estar despertando). Espera un minuto y vuelve a intentarlo.";
    return "La búsqueda falló por un error del servidor. Inténtalo de nuevo en un minuto.";
  }
  return "No hubo conexión con el panel. Revisa tu internet y vuelve a intentarlo.";
}

export function EnVivo({
  config,
  perfilId,
  onAjustar,
}: {
  config: Configuracion;
  perfilId: string;
  onAjustar: (cambio: Partial<Perfil>) => void;
}) {
  const [r, setR] = useState<EstimacionEnVivo | null>(null);
  const [cargando, setCargando] = useState(false);
  const [error, setError] = useState("");
  async function estimar() {
    setCargando(true);
    setError("");
    try {
      const x = await api<EstimacionEnVivo>("/estimacion-en-vivo", {
        method: "POST",
        body: JSON.stringify({ configuracion: config, perfil_id: perfilId }),
        signal: AbortSignal.timeout(75000),
      });
      if (x.incompleto)
        setError(
          "Aún no se puede buscar: " +
            (x.motivo || "revisa los campos del perfil."),
        );
      else if (x.ocupado || x.espera || x.error)
        setError(x.nota || x.error || "");
      else setR(x);
    } catch (e) {
      setError(motivoFalloEnVivo(e));
    } finally {
      setCargando(false);
    }
  }
  const fallo =
    r?.fuentes &&
    Object.entries(r.fuentes)
      .filter(([, f]) => f.error || (f.busquedas && f.fallidas === f.busquedas))
      .map(([n]) => n);
  return (
    <div className="live">
      <button
        type="button"
        className="button secondary small"
        disabled={cargando}
        onClick={estimar}
      >
        {cargando ? (
          <Loader2 size={14} className="spin" />
        ) : (
          <Search size={14} />
        )}
        {cargando
          ? "Buscando en LinkedIn y Get on Board… (hasta 30 s)"
          : r
            ? "Volver a buscar en internet"
            : "Buscar en internet ahora"}
      </button>
      {!cargando && (
        <span className="live-gratis">
          No gasta Apify: solo LinkedIn público y Get on Board, sin cuentas.
        </span>
      )}
      {error && (
        <p className="live-note" role="status">
          {error}
        </p>
      )}
      {r && !cargando && r.compatibles === 0 && (
        <p className="live-note" role="status">
          La búsqueda rápida revisó {r.avisos} avisos de hoy y ninguno nuevo
          cumple todo. Es solo una muestra: la cifra de los últimos 30 días, de
          arriba, es la que dice cuántas llegan.
        </p>
      )}
      {r && !cargando && (r.compatibles ?? 0) > 0 && (
        <div className="live-result" role="status" aria-live="polite">
          <p className="preview-main">
            <Target size={15} />
            <span>
              <strong>≈ {r.compatibles}</strong>{" "}
              {r.compatibles === 1
                ? "encontrada ahora en las fuentes cumple"
                : "encontradas ahora en las fuentes cumplen"}{" "}
              este perfil
              <span className="preview-sub">
                {" "}
                · {r.nuevas} aún no guardadas · {r.del_cargo} del cargo en{" "}
                {r.avisos} avisos revisados
                {r.ya_entregadas ? ` · ${r.ya_entregadas} ya entregadas` : ""}
              </span>
            </span>
          </p>
          {!!r.limitantes?.length && (
            <ul className="preview-tips">
              {r.limitantes.slice(0, 2).map((l) => (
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
          {!!fallo?.length && (
            <p className="live-note">
              {fallo.join(" y ")} no respondió esta vez; el número puede quedar
              corto.
            </p>
          )}
          <p className="live-note">{r.nota}</p>
        </div>
      )}
    </div>
  );
}
