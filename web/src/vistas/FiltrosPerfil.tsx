// Filtros de un perfil: salario, contrato, experiencia… (sale de ClienteFormulario.tsx).
import { Plegable, TagInput } from "../comunes";
import type { Restriccion, Perfil } from "../types";

export const MONEDAS = [
  "USD",
  "EUR",
  "COP",
  "MXN",
  "ARS",
  "CLP",
  "PEN",
  "BRL",
  "UYU",
  "DOP",
  "GTQ",
  "CRC",
];
export const TIPOS_CONTRATO: [string, string][] = [
  ["freelance", "Freelance o por proyecto"],
  ["part_time", "Medio tiempo"],
  ["contract", "Temporal o por prestación"],
  ["internship", "Prácticas o pasantía"],
];
export function FiltrosPerfil({
  p,
  i,
  patch,
}: {
  p: Perfil;
  i: number;
  patch: (id: string, v: Partial<Perfil>) => void;
}) {
  const restricciones = p.restricciones || [];
  const cambiar = (n: number, r: Restriccion) =>
    patch(p.id, {
      restricciones: restricciones.map((x, k) => (k === n ? r : x)),
    });
  const quitar = (n: number) =>
    patch(p.id, { restricciones: restricciones.filter((_, k) => k !== n) });
  const nueva = (tipo: string): Restriccion =>
    tipo === "salario_minimo"
      ? { tipo, monto: 0, moneda: "USD", periodo: "month" }
      : tipo === "palabras"
        ? { tipo, palabras: [] }
        : tipo === "otra"
          ? { tipo, texto: "" }
          : { tipo: "contrato", tipos: [] };
  return (
    <div className="filtros-perfil">
      <Plegable
        mostrar={
          "Prioridades (opcional)" +
          ((p.sectores_preferidos?.length || 0) +
          (p.palabras_preferidas?.length || 0)
            ? ` · ${(p.sectores_preferidos?.length || 0) + (p.palabras_preferidas?.length || 0)}`
            : "")
        }
        ocultar="Ocultar prioridades"
      >
        <p className="field-help">
          Solo ordenan: cuando hay más vacantes que la meta, primero las que
          mencionan estos sectores o palabras. Nunca descartan. Déjalas vacías
          si no ayudan (por ejemplo en QA).
        </p>
        <TagInput
          label={"Sectores preferidos del perfil " + (i + 1)}
          values={p.sectores_preferidos || []}
          onChange={(v) => patch(p.id, { sectores_preferidos: v })}
        />
        <TagInput
          label={"Palabras clave preferidas del perfil " + (i + 1)}
          values={p.palabras_preferidas || []}
          onChange={(v) => patch(p.id, { palabras_preferidas: v })}
        />
      </Plegable>
      <fieldset className="restricciones">
        <legend>Este perfil NO acepta…</legend>
        {restricciones.map((r, n) => (
          <div className="restriccion" key={n}>
            {r.tipo === "salario_minimo" && (
              <div className="restriccion-campos">
                <span>Salario menor a</span>
                <input
                  type="number"
                  min={1}
                  aria-label={`Salario mínimo del perfil ${i + 1}`}
                  value={r.monto || ""}
                  onChange={(e) =>
                    cambiar(n, { ...r, monto: Number(e.target.value) || 0 })
                  }
                />
                <select
                  aria-label={`Moneda del salario del perfil ${i + 1}`}
                  value={r.moneda}
                  onChange={(e) => cambiar(n, { ...r, moneda: e.target.value })}
                >
                  {MONEDAS.map((m) => (
                    <option key={m}>{m}</option>
                  ))}
                </select>
                <select
                  aria-label={`Periodo del salario del perfil ${i + 1}`}
                  value={r.periodo}
                  onChange={(e) =>
                    cambiar(n, { ...r, periodo: e.target.value })
                  }
                >
                  <option value="month">al mes</option>
                  <option value="year">al año</option>
                  <option value="hour">por hora</option>
                </select>
              </div>
            )}
            {r.tipo === "palabras" && (
              <TagInput
                label={`Vacantes que mencionan (perfil ${i + 1})`}
                values={r.palabras}
                onChange={(v) => cambiar(n, { ...r, palabras: v })}
              />
            )}
            {r.tipo === "otra" && (
              <div className="restriccion-campos">
                <span>Otra:</span>
                <input
                  aria-label={`Otra restricción del perfil ${i + 1}`}
                  maxLength={80}
                  placeholder="Ej.: agencias de reclutamiento"
                  value={r.texto}
                  onChange={(e) => cambiar(n, { ...r, texto: e.target.value })}
                />
              </div>
            )}
            {r.tipo === "contrato" && (
              <div className="restriccion-campos">
                <span>Contratos de tipo</span>
                {TIPOS_CONTRATO.map(([valor, texto]) => (
                  <label key={valor} className="chip-check">
                    <input
                      type="checkbox"
                      checked={r.tipos.includes(valor)}
                      onChange={(e) =>
                        cambiar(n, {
                          ...r,
                          tipos: e.target.checked
                            ? [...r.tipos, valor]
                            : r.tipos.filter((x) => x !== valor),
                        })
                      }
                    />
                    {texto}
                  </label>
                ))}
              </div>
            )}
            <button
              type="button"
              className="text-button"
              aria-label={`Quitar restricción ${n + 1} del perfil ${i + 1}`}
              onClick={() => quitar(n)}
            >
              Quitar
            </button>
          </div>
        ))}
        {restricciones.length < 10 && (
          <select
            className="nueva-restriccion"
            aria-label={`Añadir restricción al perfil ${i + 1}`}
            value=""
            onChange={(e) =>
              e.target.value &&
              patch(p.id, {
                restricciones: [...restricciones, nueva(e.target.value)],
              })
            }
          >
            <option value="">＋ Añadir restricción…</option>
            <option value="salario_minimo">Salario menor a…</option>
            <option value="palabras">Vacantes que mencionan…</option>
            <option value="contrato">Tipo de contrato…</option>
            <option value="otra">Otra…</option>
          </select>
        )}
        <p className="field-help">
          Nada de esto descarta: si el aviso lo dice claramente, la vacante
          llega después, con una etiqueta. El salario se compara también en
          otras monedas, con un margen del 10 %.
        </p>
      </fieldset>
    </div>
  );
}
